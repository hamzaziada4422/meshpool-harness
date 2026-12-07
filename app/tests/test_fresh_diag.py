"""Third repeat of a failing check: a read-only sub-agent with a fresh context diagnoses it (delegate.run_readonly).
The sub-agent run is replaced by a canned report in every test: no model, no network."""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest  # noqa: E402

from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent import delegate as DG  # noqa: E402
from meshpool_harness.agent import stuck as ST  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402

RUN = "python3 -m pytest -q -p no:cacheprovider tests"
REPORT = "The cause is a.py:2: f() returns a constant. Next step: make f compute 99."


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_LEAN_WORK", "0")
    monkeypatch.setenv("MH_PRE_CI_REVIEW", "0")
    monkeypatch.setattr(core, "_subagents_on", lambda: True)
    for v in ("MH_MAX_STEPS", "MH_MODEL", "MH_PROFILE", "MH_CI_WAIT", "MH_ESCALATE_MODEL", "MH_STUCK_NOTE",
              "MH_ATTEMPT_LOG", "MH_FRESH_DIAG"):
        monkeypatch.delenv(v, raising=False)


@pytest.fixture
def calls(monkeypatch):
    got = []

    def fake(parent, goal, context="", **kw):
        got.append({"goal": goal, "context": context, "kw": kw})
        return REPORT
    monkeypatch.setattr(DG, "run_readonly", fake)
    return got


def _repo(tmp_path):
    r = tmp_path / "proj"
    (r / "tests").mkdir(parents=True)
    (r / "a.py").write_text("def f():\n    return 1\n")
    (r / "tests" / "test_a.py").write_text("from a import f\n\ndef test_f():\n    assert f() == 99\n")
    subprocess.run(["git", "-C", str(r), "init", "-q"], check=True, capture_output=True)
    return r


def _call(name, i, **args):
    return {"content": "", "tool_calls": [{"id": f"c{i}", "type": "function",
                                           "function": {"name": name, "arguments": json.dumps(args)}}]}


def _write(i, n):
    return _call("write_file", i, path="a.py", content=f"def f():\n    return 1  # try {n}\n")


def _agent(root):
    a = Agent(str(root), mode="auto", profile="code", emit=lambda e: None)
    queue = [_call("bash", 0, command=RUN), _write(1, 2), _call("bash", 2, command=RUN), _write(3, 3),
             _call("bash", 4, command=RUN), {"content": "It still fails."}]

    def post(base, key, body, stream):
        return {"choices": [{"message": queue.pop(0) if queue else {"content": "done"},
                             "finish_reason": "stop"}], "usage": {}}, False
    a._post = post
    return a


def _tools(a):
    return [str(m.get("content")) for m in a.messages if m["role"] == "tool"]


def _third(a):
    return [t for t in _tools(a) if ST.THIRD_NOTE in t or ST.ESCALATED_NOTE in t]


def test_the_third_repeat_gets_the_third_note_and_the_report(tmp_path, calls):
    a = _agent(_repo(tmp_path))
    events = []
    a.emit = events.append
    a.send("fix f so that the test passes")
    hit = _third(a)
    assert len(hit) == 1 and ST.THIRD_NOTE in hit[0]
    assert hit[0].endswith(ST.FRESH_HEAD + "\n" + REPORT)
    assert len(calls) == 1
    c = calls[0]
    assert c["goal"] == ST.FRESH_GOAL and "Do not edit files" in c["goal"]
    assert "assert 1 == 99" in c["context"] and RUN in c["context"] and "changed a.py" in c["context"]
    assert any(e.get("type") == "status" and e.get("text") == ST.FRESH_STATUS for e in events)


def test_the_report_runs_with_the_delegate_machinery_read_only_and_without_network(monkeypatch):
    seen = {}

    class FakeDelegation:
        def __init__(self, parent, rows, cfg, depth, defs=None):
            seen.update(cfg=cfg, rows=rows, depth=depth)
            self.id = "deleg_x"

        def run(self, cancelled=lambda: False):
            return {"results": [{"status": "completed", "exit_reason": "completed", "summary": "X" * 5000}]}

    class Parent:
        _stop = False

    monkeypatch.setattr(DG, "Delegation", FakeDelegation)
    out = DG.run_readonly(Parent(), ST.FRESH_GOAL, "ctx")
    assert out == "X" * 2500
    assert seen["cfg"]["access"] == "read" and seen["cfg"]["parallel"] == 1
    assert {"web_search", "fetch_url", "ask_user"} <= set(seen["cfg"]["deny"])
    assert seen["rows"][0]["goal"] == ST.FRESH_GOAL and seen["cfg"]["steps"] <= 15 and seen["cfg"]["minutes"] <= 5


def test_a_sub_agent_that_did_not_finish_gives_no_report(monkeypatch):
    class FakeDelegation:
        def __init__(self, *a, **k):
            self.id = "deleg_y"

        def run(self, cancelled=lambda: False):
            return {"results": [{"status": "interrupted", "exit_reason": "interrupted", "summary": "half"}]}

    class Parent:
        _stop = False

    monkeypatch.setattr(DG, "Delegation", FakeDelegation)
    assert DG.run_readonly(Parent(), ST.FRESH_GOAL, "ctx") == ""


def test_the_switch_leaves_the_third_note_alone(tmp_path, monkeypatch, calls):
    monkeypatch.setenv("MH_FRESH_DIAG", "0")
    a = _agent(_repo(tmp_path))
    a.send("fix f so that the test passes")
    hit = _third(a)
    assert len(hit) == 1 and hit[0].endswith(ST.THIRD_NOTE) and not calls


def test_a_failing_sub_agent_leaves_the_third_note_alone(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("endpoint down")
    monkeypatch.setattr(DG, "run_readonly", boom)
    a = _agent(_repo(tmp_path))
    a.send("fix f so that the test passes")
    hit = _third(a)
    assert len(hit) == 1 and hit[0].endswith(ST.THIRD_NOTE)


def test_a_stronger_model_keeps_its_own_path_and_no_sub_agent_runs(tmp_path, monkeypatch, calls):
    monkeypatch.setenv("MH_ESCALATE_MODEL", "big-model-x")
    a = _agent(_repo(tmp_path))
    a.send("fix f so that the test passes")
    hit = _third(a)
    assert len(hit) == 1 and hit[0].endswith(ST.ESCALATED_NOTE) and not calls


def test_inside_a_delegate_there_is_no_sub_agent(tmp_path, calls):
    a = _agent(_repo(tmp_path))
    a._delegate_depth = 1
    a.send("fix f so that the test passes")
    assert not calls and len(_third(a)) == 1


def test_sub_agents_off_run_none(tmp_path, monkeypatch, calls):
    monkeypatch.setattr(core, "_subagents_on", lambda: False)
    a = _agent(_repo(tmp_path))
    a.send("fix f so that the test passes")
    assert not calls and len(_third(a)) == 1


def test_at_most_twice_per_chat(tmp_path, calls):
    a = _agent(_repo(tmp_path))
    a._fresh_diag_n = ST.MAX_FRESH_PER_CHAT
    a.send("fix f so that the test passes")
    assert not calls and len(_third(a)) == 1
