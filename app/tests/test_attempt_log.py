"""The per-chat attempt record (agent/stuck.py): what was changed between two runs of the same failing check survives
the turn, rides on the next user message and counts towards the third repeat. The model is a script: no network."""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest  # noqa: E402

from meshpool_harness.agent import compaction  # noqa: E402
from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent import stuck as ST  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402

FAIL = """============ FAILURES ============
>       assert f() == 99
E       assert 1 == 99
FAILED tests/test_a.py::test_f - assert 1 == 99
============ 1 failed in 0.12s ============
"""
RUN = "python3 -m pytest -q -p no:cacheprovider tests"


# ---------- the record ----------------------------------------------------------------------------------------------
def test_a_try_is_added_when_an_edit_happened_between_two_runs():
    att = {}
    sig = ST.failure_sig("pytest", FAIL)
    ST.record_failure(att, sig, "pytest", FAIL, 1, [], 0)
    assert att[sig]["tries"] == [] and att[sig]["first_line"].startswith("FAILED tests/test_a.py")
    ST.record_failure(att, sig, "pytest", FAIL, 1, [], 0)          # no edit in between: nothing to record
    assert att[sig]["tries"] == []
    ST.record_failure(att, sig, "pytest", FAIL, 2, ["a.py", "b.py"], 3)
    assert att[sig]["tries"] == [{"turn": 2, "files": ["a.py", "b.py"], "result": "same"}]


def test_files_are_capped_at_six_and_tries_at_six():
    att = {}
    ST.record_failure(att, "s", "pytest", FAIL, 1, [], 0)
    for i in range(1, 10):
        ST.record_failure(att, "s", "pytest", FAIL, i, [f"f{k}.py" for k in range(9)], i)
    assert len(att["s"]["tries"]) == 6 and all(len(t["files"]) == 6 for t in att["s"]["tries"])


def test_at_most_eight_failures_are_kept_and_the_oldest_goes():
    att = {}
    for i in range(10):
        ST.record_failure(att, f"s{i}", f"cmd{i}", FAIL, 1, [], 0)
    assert len(att) == 8 and "s0" not in att and "s1" not in att and "s9" in att


def test_a_pass_marks_every_failure_of_that_command_and_stops_reporting_it():
    att = {}
    ST.record_failure(att, "s", "pytest -q", FAIL, 1, [], 0)
    ST.record_failure(att, "s", "pytest -q", FAIL, 1, ["a.py"], 1)
    assert ST.attempts_summary(att, 2)
    assert ST.record_pass(att, "pytest  -q")
    assert att["s"]["tries"][-1]["result"] == "passed" and ST.attempts_summary(att, 2) == ""


def test_a_different_failure_after_an_edit_closes_the_earlier_one():
    att = {}
    ST.record_failure(att, "a", "pytest", FAIL, 1, [], 0)
    ST.record_failure(att, "b", "pytest", FAIL.replace("99", "98"), 1, ["x.py"], 1)
    assert att["a"]["tries"][-1]["result"] == "different" and not att["a"]["live"] and att["b"]["live"]


def test_the_summary_names_files_is_short_and_skips_old_failures():
    att = {}
    ST.record_failure(att, "s", "pytest", FAIL, 1, [], 0)
    ST.record_failure(att, "s", "pytest", FAIL, 1, ["a.py", "b.py"], 1)
    ST.record_failure(att, "s", "pytest", FAIL, 2, ["c.py"], 2)
    t = ST.attempts_summary(att, 3)
    assert t.startswith("[meshpool] Still failing from earlier in this chat: pytest: FAILED")
    assert "(1) changed a.py, b.py: same failure; (2) changed c.py: same failure" in t and len(t) <= 600
    assert ST.attempts_summary(att, 6) == ""                       # last run more than 3 turns ago
    assert ST.attempts_summary(att, 6, recent=0)                   # compaction asks for any age


class _NoClient:
    def chat(self, **kw):
        raise RuntimeError("no model")


def test_compaction_carries_the_attempt_summary():
    msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "task"}]
    for i in range(24):
        msgs.append({"role": "assistant" if i % 2 == 0 else "user", "content": f"m{i}"})
    note = "[meshpool] Still failing from earlier in this chat: pytest: x."
    r = compaction.compact_history(msgs, client=_NoClient(), attempts=note)
    assert r and any(note in str(m["content"]) for m in msgs)


# ---------- a scripted agent ----------------------------------------------------------------------------------------
@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_LEAN_WORK", "0")
    monkeypatch.setenv("MH_PRE_CI_REVIEW", "0")
    monkeypatch.setenv("MH_FRESH_DIAG", "0")
    for v in ("MH_MAX_STEPS", "MH_MODEL", "MH_PROFILE", "MH_CI_WAIT", "MH_ESCALATE_MODEL", "MH_STUCK_NOTE",
              "MH_ATTEMPT_LOG"):
        monkeypatch.delenv(v, raising=False)


def _repo(tmp_path):
    r = tmp_path / "proj"
    (r / "tests").mkdir(parents=True)
    (r / "a.py").write_text("def f():\n    return 1\n")
    (r / "tests" / "test_a.py").write_text("from a import f\n\ndef test_f():\n    assert f() == 99\n")
    subprocess.run(["git", "-C", str(r), "init", "-q"], check=True, capture_output=True)
    return r


def _scripted(root, *turns):
    """One list of model replies per send(); a turn that runs out of replies answers "done" (nudges after the last
    scripted reply must not eat the next turn's script)."""
    a = Agent(str(root), mode="auto", profile="code", emit=lambda e: None)
    bodies, queue = [], []

    def fake(base, key, body, stream):
        bodies.append(body)
        return {"choices": [{"message": queue.pop(0) if queue else {"content": "done"}, "finish_reason": "stop"}],
                "usage": {}}, False
    a._post = fake
    a.bodies = bodies
    turns = list(turns)
    send = a.send

    def send_next(text, *args, **kw):
        queue[:] = turns.pop(0) if turns else []
        return send(text, *args, **kw)
    a.send = send_next
    return a


def _call(name, i, **args):
    return {"content": "", "tool_calls": [{"id": f"c{i}", "type": "function",
                                           "function": {"name": name, "arguments": json.dumps(args)}}]}


def _bash(i):
    return _call("bash", i, command=RUN)


def _write(i, n, path="a.py"):
    return _call("write_file", i, path=path, content=f"def f():\n    return 1  # try {n}\n")


def _tool_texts(a):
    return [str(m.get("content")) for m in a.messages if m["role"] == "tool"]


def _last_user(a):
    return [m for m in a.messages if m["role"] == "user"][-1]["content"]


def test_a_failure_from_turn_one_is_reported_at_the_start_of_turn_two(tmp_path):
    r = _repo(tmp_path)
    a = _scripted(r, [_bash(0), _write(1, 2), _bash(2), {"content": "Still fails."}], [{"content": "ok"}])
    a.send("fix f so that the test passes")
    assert not any("Still failing from earlier" in str(m.get("content")) for m in a.messages if m["role"] == "user")
    a.send("it is still broken")
    note = _last_user(a)
    assert "[meshpool] Still failing from earlier in this chat" in note and "changed a.py: same failure" in note
    assert "FAILED tests/test_a.py::test_f" in note and "​" in note


def test_the_repeat_count_spans_turns_so_turn_two_gets_the_third_note(tmp_path):
    r = _repo(tmp_path)
    a = _scripted(r, [_bash(0), _write(1, 2), _bash(2), {"content": "Still fails."}],
                  [_write(4, 3), _bash(5), {"content": "Still fails."}])
    a.send("fix f so that the test passes")
    assert not any(ST.THIRD_NOTE in t for t in _tool_texts(a))
    a.send("it is still broken")
    assert any(ST.THIRD_NOTE in t for t in _tool_texts(a))


def test_after_the_check_passes_the_next_turn_has_no_note(tmp_path):
    r = _repo(tmp_path)
    fix = _call("write_file", 4, path="a.py", content="def f():\n    return 99\n")
    a = _scripted(r, [_bash(0), _write(1, 2), _bash(2), {"content": "Still fails."}],
                  [fix, _bash(5), {"content": "Fixed."}], [{"content": "It is a one line function."}])
    a.send("fix f so that the test passes")
    a.send("it is still broken")
    assert any("1 passed" in t for t in _tool_texts(a))
    a.send("thanks, now explain it")
    assert "Still failing from earlier" not in _last_user(a)


def test_the_switch_turns_the_record_off(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_ATTEMPT_LOG", "0")
    r = _repo(tmp_path)
    a = _scripted(r, [_bash(0), _write(1, 2), _bash(2), {"content": "Still fails."}],
                  [_write(4, 3), _bash(5), {"content": "Still fails."}])
    a.send("fix f so that the test passes")
    a.send("it is still broken")
    assert "Still failing from earlier" not in _last_user(a)
    assert not any(ST.THIRD_NOTE in t for t in _tool_texts(a))           # today's behavior: counts reset per turn
