"""A code task that changed source does not end with "done" until a check ran after the last edit, and a failing last
check is sent back once (also on the c171 lane and with no route). The model is a script: no network."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest  # noqa: E402

from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent import critic as CR  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402

NUDGE = "have not run anything that checks them"
FAILED = "The last check after your change failed"


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_LEAN_WORK", "0")
    monkeypatch.setenv("MH_PRE_CI_REVIEW", "0")
    for v in ("MH_MAX_STEPS", "MH_MODEL", "MH_PROFILE", "MH_CI_WAIT", "MH_VERIFY_FINISH"):
        monkeypatch.delenv(v, raising=False)


def _repo(tmp_path, with_tests=True):
    r = tmp_path / "proj"
    r.mkdir()
    (r / "a.py").write_text("def f():\n    return 1\n")
    if with_tests:
        (r / "tests").mkdir()
        (r / "tests" / "test_a.py").write_text("from a import f\n\ndef test_f():\n    assert f() in (1, 2)\n")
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


def _write(i):
    return {"content": "", "tool_calls": [{"id": f"w{i}", "type": "function", "function": {
        "name": "write_file", "arguments": json.dumps({"path": "a.py", "content": "def f():\n    return 2\n"})}}]}


EDIT = "sed -i 's/return 1/return 2/' a.py"
PASS = "python3 -m pytest -q -p no:cacheprovider tests"


def _users(a):
    return [str(m.get("content")) for m in a.messages if m["role"] == "user"]


def test_has_check(tmp_path):
    assert not CR.has_check(tmp_path)
    (tmp_path / "Makefile").write_text("build:\n\ttrue\n")
    assert not CR.has_check(tmp_path)
    (tmp_path / "Makefile").write_text("test:\n\ttrue\n")
    assert CR.has_check(tmp_path)


def test_source_edited_and_no_check_run_is_sent_back_once(tmp_path):
    r = _repo(tmp_path)
    replies = {0: _bash(0, EDIT), 1: {"content": "Done."}, 2: _bash(2, PASS), 3: {"content": "Done, tests pass."}}
    a = _scripted(r, lambda n, body: replies[n])
    out = a.send("fix f so that it returns 2")
    assert out.endswith("Done, tests pass.")
    assert len(a.bodies) == 4
    assert sum(NUDGE in u for u in _users(a)) == 1


def test_no_check_in_the_project_no_nudge(tmp_path):
    r = _repo(tmp_path, with_tests=False)
    replies = {0: _bash(0, EDIT), 1: {"content": "Done."}}
    a = _scripted(r, lambda n, body: replies[n])
    a.send("fix f so that it returns 2")
    assert len(a.bodies) == 2 and not any(NUDGE in u for u in _users(a))


def test_a_failed_last_check_is_sent_back_and_an_honest_reply_ends(tmp_path):
    r = _repo(tmp_path)
    (r / "tests" / "test_a.py").write_text("from a import f\n\ndef test_f():\n    assert f() == 99\n")
    replies = {0: _write(0), 1: _bash(1, PASS), 2: {"content": "Done, all fixed."},
               3: {"content": "It still fails because the test expects 99."}}
    a = _scripted(r, lambda n, body: replies[n])
    out = a.send("fix f so that it returns 2")
    assert out.endswith("expects 99.")
    assert sum(FAILED in u for u in _users(a)) == 1 and not any(NUDGE in u for u in _users(a))
    assert len(a.bodies) == 4


def test_a_change_is_checked_whatever_the_request_sounds_like(tmp_path):
    """"look at f and tell me" sounded like a report, so the code that was changed all the same went out unchecked."""
    r = _repo(tmp_path)
    replies = {0: _bash(0, EDIT), 1: {"content": "Here is what I found."}}
    a = _scripted(r, lambda n, body: replies[n])
    a.send("look at f in a.py and tell me what it does")
    assert any(NUDGE in u for u in _users(a))


def test_a_report_that_changed_nothing_is_not_sent_back(tmp_path):
    r = _repo(tmp_path)
    for f in r.rglob("*.py"):
        os.utime(f, (time.time() - 60,) * 2)                      # written well before the turn
    replies = {0: _bash(0, "cat a.py"), 1: {"content": "It returns 1."}}
    a = _scripted(r, lambda n, body: replies[n])
    assert a.send("look at f in a.py and tell me what it does") == "It returns 1."
    assert not any(NUDGE in u or FAILED in u for u in _users(a))


def test_the_switch_turns_it_off(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_VERIFY_FINISH", "0")
    r = _repo(tmp_path)
    replies = {0: _bash(0, EDIT), 1: {"content": "Done."}}
    a = _scripted(r, lambda n, body: replies[n])
    a.send("fix f so that it returns 2")
    assert len(a.bodies) == 2 and not any(NUDGE in u for u in _users(a))
