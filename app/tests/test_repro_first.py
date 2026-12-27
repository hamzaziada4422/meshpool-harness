"""Plan J: a bug report is reproduced first. A hidden note at the start of the turn, and one nudge at the finish when
source changed and no check failed before the fix and passed after it. The model is a script: no network."""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest  # noqa: E402

from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent import critic as CR  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402

BUG = [
    "fix the bug where parse() crashes on empty input",
    "The app crashes when I click save",
    "login is broken after the last release",
    "the export fails with a timeout",
    "I get an error when the file has no header",
    "there is an exception in the scheduler when two jobs overlap",
    "Traceback (most recent call last):\n  File \"a.py\", line 3, in f\nValueError: bad\nplease fix",
    "this is a regression, it worked yesterday",
    "total returns 5 instead of 6 for three items",
    "the report shows the wrong result for leap years",
    "sorting doesn't work with unicode names",
    "the build does not work on windows",
    "why does f crash on None?",
    "fix the crash in the importer",
    "The server hangs when the queue is empty",
    "  File \"/srv/app/main.py\", line 12, in run\n    boom()\nfix this",
]
NOT_BUG = [
    "add a docstring to f",
    "what does this function do?",
    "explain how the parser works",
    "rename the helper to load_rows",
    "implement a cache for the lookup",
    "summarize the README",
    "write a script that lists the files",
    "show me the project layout",
    "review the diff for style",
    "describe the error handling in this module",
    "why is CI failing on main?",
    "fix the build on github actions",
    "tell me about the test suite",
    "refactor the parser into two functions",
    "update the version number to 2.0",
    "fix the two failing tests",
    "make the failing build pass",
]


@pytest.mark.parametrize("text", BUG)
def test_bug_reports_are_found(text):
    assert CR.is_bug_report(text)


@pytest.mark.parametrize("text", NOT_BUG)
def test_other_requests_are_not_bug_reports(text):
    assert not CR.is_bug_report(text)


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_LEAN_WORK", "0")
    monkeypatch.setenv("MH_PRE_CI_REVIEW", "0")
    for v in ("MH_MAX_STEPS", "MH_MODEL", "MH_PROFILE", "MH_CI_WAIT", "MH_NUDGE_BUDGET", "MH_REPRO_FIRST"):
        monkeypatch.delenv(v, raising=False)


def _repo(tmp_path):
    r = tmp_path / "proj"
    (r / "tests").mkdir(parents=True)
    (r / "a.py").write_text("def f():\n    return 1\n")
    (r / "tests" / "test_ok.py").write_text("from a import f\n\ndef test_ok():\n    assert f() in (1, 2)\n")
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


def _write(i, path, content):
    return {"content": "", "tool_calls": [{"id": f"w{i}", "type": "function", "function": {
        "name": "write_file", "arguments": json.dumps({"path": path, "content": content})}}]}


NEW_TEST = "from a import f\n\ndef test_bug():\n    assert f() == 2\n"
FIXED = "def f():\n    return 2\n"
RUN_NEW = "python3 -m pytest -q -p no:cacheprovider tests/test_bug.py"
RUN_ALL = "python3 -m pytest -q -p no:cacheprovider tests"
ASK = "fix the bug where f returns 1 instead of 2"


def _users(a):
    return [str(m.get("content")) for m in a.messages if m["role"] == "user"]


def _noted(a):
    return any(CR.REPRO_NOTE in u for u in _users(a))


def _nudges(a):
    return [u for u in _users(a) if "without showing it fail first" in u]


def test_a_folder_without_a_program_has_no_bug_to_reproduce(tmp_path):
    """A credit analyst: "how far can EBITDA fall before they break the covenant" got "write a test that fails"."""
    (tmp_path / "chat").mkdir()
    (tmp_path / "chat" / "loan.txt").write_text("Leverage may not exceed 4.25x.")
    a = _scripted(tmp_path / "chat", lambda i, b: _write(i, "headroom.py", "print(1.7)\n") if i == 0 else {"content": "1.7%."})
    a.send("Say how much EBITDA can fall before they break the covenant.")
    assert not _noted(a) and not _nudges(a) and len(a.bodies) == 2


def test_a_bug_report_gets_the_hidden_note(tmp_path):
    a = _scripted(_repo(tmp_path), lambda n, body: {"content": "ok"})
    a.send(ASK)
    assert _noted(a)
    assert CR.REPRO_NOTE.startswith("[meshpool] ")


def test_another_request_gets_no_note(tmp_path):
    a = _scripted(_repo(tmp_path), lambda n, body: {"content": "ok"})
    a.send("add a docstring to f")
    assert not _noted(a)


def test_a_question_about_a_bug_gets_the_note_but_no_nudge_without_a_change(tmp_path):
    a = _scripted(_repo(tmp_path), lambda n, body: {"content": "It returns 1 because the body says so."})
    a.send("why does f return 1 instead of 2?")
    assert _noted(a)
    assert not _nudges(a) and len(a.bodies) == 1


def test_test_first_then_fix_ends_without_a_nudge(tmp_path):
    r = _repo(tmp_path)
    replies = {0: _write(0, "tests/test_bug.py", NEW_TEST), 1: _bash(1, RUN_NEW), 2: _write(2, "a.py", FIXED),
               3: _bash(3, RUN_NEW), 4: {"content": "Fixed."}}
    a = _scripted(r, lambda n, body: replies[n])
    a.send(ASK)
    assert not _nudges(a)
    assert len(a.bodies) == 5


def test_a_fix_checked_only_by_the_old_suite_is_nudged_once(tmp_path):
    r = _repo(tmp_path)
    replies = {0: _write(0, "a.py", FIXED), 1: _bash(1, RUN_ALL), 2: {"content": "Fixed."},
               3: {"content": "Fixed."}}
    a = _scripted(r, lambda n, body: replies[n])
    a.send(ASK)
    assert len(_nudges(a)) == 1
    assert len(a.bodies) == 4


def test_saying_it_could_not_be_reproduced_ends_without_a_nudge(tmp_path):
    r = _repo(tmp_path)
    replies = {0: _write(0, "a.py", FIXED), 1: _bash(1, RUN_ALL),
               2: {"content": "I could not reproduce it here, so I changed f by reading the code."}}
    a = _scripted(r, lambda n, body: replies[n])
    a.send(ASK)
    assert not _nudges(a)


def test_the_switch_turns_the_note_and_the_nudge_off(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_REPRO_FIRST", "0")
    r = _repo(tmp_path)
    replies = {0: _write(0, "a.py", FIXED), 1: _bash(1, RUN_ALL), 2: {"content": "Fixed."}}
    a = _scripted(r, lambda n, body: replies[n])
    a.send(ASK)
    assert not _noted(a) and not _nudges(a)


def test_the_nudge_budget_does_not_skip_it(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_NUDGE_BUDGET", "1")
    r = _repo(tmp_path)
    replies = {0: _write(0, "a.py", FIXED), 1: _bash(1, RUN_ALL),
               2: {"content": "Shall I proceed with the rest?"},         # a soft nudge spends the budget
               3: {"content": "Fixed."}, 4: {"content": "Fixed."}}
    a = _scripted(r, lambda n, body: replies[n])
    a.send(ASK)
    assert len(_nudges(a)) == 1
