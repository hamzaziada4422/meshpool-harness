"""The same check failing the same way after an edit: a note on the tool result, then (optionally) a stronger model.
The model is a script: no network."""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest  # noqa: E402

from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent import stuck as ST  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402

PYTEST_A = """============ test session starts ============
tests/test_a.py F                                                         [100%]
============ FAILURES ============
    def test_f():
>       assert f() == 99
E       assert 1 == 99
tests/test_a.py:4: AssertionError
FAILED tests/test_a.py::test_f - assert 1 == 99
============ 1 failed in 0.12s ============
"""
PYTEST_B = PYTEST_A.replace("0.12s", "3.40s").replace("test_a.py:4", "test_a.py:7")


def test_same_failure_with_other_timings_has_the_same_sig():
    cmd = "python -m pytest -q"
    assert ST.failure_sig(cmd, PYTEST_A) == ST.failure_sig("python  -m pytest -q", PYTEST_B) != ""


def test_a_different_failing_test_has_a_different_sig():
    other = PYTEST_A.replace("test_f", "test_g")
    assert ST.failure_sig("pytest", PYTEST_A) != ST.failure_sig("pytest", other)


def test_passing_output_has_no_sig():
    assert ST.failure_sig("pytest", "1 passed in 0.01s\n") == ""


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_LEAN_WORK", "0")
    monkeypatch.setenv("MH_PRE_CI_REVIEW", "0")
    monkeypatch.setenv("MH_FRESH_DIAG", "0")        # the third repeat would start a real sub-agent (a model call)
    for v in ("MH_MAX_STEPS", "MH_MODEL", "MH_PROFILE", "MH_CI_WAIT", "MH_ESCALATE_MODEL", "MH_STUCK_NOTE"):
        monkeypatch.delenv(v, raising=False)


def _repo(tmp_path):
    r = tmp_path / "proj"
    (r / "tests").mkdir(parents=True)
    (r / "a.py").write_text("def f():\n    return 1\n")
    (r / "tests" / "test_a.py").write_text("from a import f\n\ndef test_f():\n    assert f() == 99\n")
    subprocess.run(["git", "-C", str(r), "init", "-q"], check=True, capture_output=True)
    return r


def _scripted(root, script):
    a = Agent(str(root), mode="auto", profile="code", emit=lambda e: None)
    bodies = []

    def fake(base, key, body, stream):
        bodies.append(body)
        return {"choices": [{"message": script(len(bodies) - 1, body), "finish_reason": "stop"}], "usage": {}}, False
    a._post = fake
    a.bodies = bodies
    return a


def _bash(i, cmd):
    return {"content": "", "tool_calls": [{"id": f"c{i}", "type": "function",
                                           "function": {"name": "bash", "arguments": json.dumps({"command": cmd})}}]}


def _write(i, n):
    return {"content": "", "tool_calls": [{"id": f"w{i}", "type": "function", "function": {
        "name": "write_file", "arguments": json.dumps({"path": "a.py",       # an edit that misses the cause: f()
                                                       "content": f"def f():\n    return 1  # try {n}\n"})}}]}


RUN = "python3 -m pytest -q -p no:cacheprovider tests"


def _tool_texts(a):
    return [str(m.get("content")) for m in a.messages if m["role"] == "tool"]


def test_the_second_identical_failure_after_an_edit_gets_the_note(tmp_path):
    r = _repo(tmp_path)
    replies = {0: _bash(0, RUN), 1: _write(1, 2), 2: _bash(2, RUN), 3: {"content": "It still fails: the test wants 99."}}
    a = _scripted(r, lambda n, body: replies[n])
    a.send("fix f so that the test passes")
    runs = [t for t in _tool_texts(a) if "1 failed" in t]
    assert len(runs) == 2
    assert ST.REPEAT_NOTE not in runs[0] and ST.REPEAT_NOTE in runs[1]


def test_no_edit_between_the_runs_no_note(tmp_path):
    r = _repo(tmp_path)
    replies = {0: _bash(0, RUN), 1: _bash(1, RUN), 2: {"content": "It still fails: the test wants 99."}}
    a = _scripted(r, lambda n, body: replies[n])
    a.send("fix f so that the test passes")
    assert not any(ST.REPEAT_NOTE in t for t in _tool_texts(a))


def test_the_switch_turns_the_note_off(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_STUCK_NOTE", "0")
    r = _repo(tmp_path)
    replies = {0: _bash(0, RUN), 1: _write(1, 2), 2: _bash(2, RUN), 3: {"content": "It still fails."}}
    a = _scripted(r, lambda n, body: replies[n])
    a.send("fix f so that the test passes")
    assert not any(ST.REPEAT_NOTE in t for t in _tool_texts(a))


def test_three_repeats_without_a_stronger_model_say_to_stop_and_think(tmp_path):
    r = _repo(tmp_path)
    replies = {0: _bash(0, RUN), 1: _write(1, 2), 2: _bash(2, RUN), 3: _write(3, 3), 4: _bash(4, RUN),
               5: {"content": "It still fails: the test wants 99."}}
    a = _scripted(r, lambda n, body: replies[n])
    a.send("fix f so that the test passes")
    assert any(ST.THIRD_NOTE in t for t in _tool_texts(a))


def test_three_repeats_switch_the_model_for_the_rest_of_the_turn_only(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_ESCALATE_MODEL", "big-model-x")
    r = _repo(tmp_path)
    replies = {0: _bash(0, RUN), 1: _write(1, 2), 2: _bash(2, RUN), 3: _write(3, 3), 4: _bash(4, RUN),
               5: {"content": "It still fails: the test wants 99."}, 6: {"content": "ok"}}
    events = []
    a = _scripted(r, lambda n, body: replies[n])
    a.emit = events.append
    a.send("fix f so that the test passes")
    models = [b["model"] for b in a.bodies]
    assert models[:5] == [models[0]] * 5 and models[0] != "big-model-x"
    assert models[5] == "big-model-x"
    assert any(ST.ESCALATED_NOTE in t for t in _tool_texts(a))
    assert any(e.get("type") == "status" and "switching to big-model-x" in e.get("text", "") for e in events)
    a.send("thanks")
    assert a.bodies[-1]["model"] == models[0]


def test_a_changed_assertion_value_is_a_different_failure():
    """The change reached the cause when 'assert 1 == 99' became 'assert 2 == 99': not 'the same way'."""
    assert ST.failure_sig("pytest", PYTEST_A) != ST.failure_sig("pytest", PYTEST_A.replace("assert 1 ==", "assert 2 =="))
