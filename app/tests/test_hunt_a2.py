"""Faults found by using the app as a customer would, round 2 (fixer A). Each test failed before its fix."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_side_call_limit import _agent, env, serve  # noqa: E402,F401 - fixtures


# ---------- a model on the person's own computer, without a key ----------------------------------------------------------
@pytest.fixture
def local(serve, tmp_path, monkeypatch):  # noqa: F811
    """A chat on a model server of this computer that needs no key: (agent, server)."""
    from meshpool_harness import providers as PV
    srv = serve()
    monkeypatch.setenv("MESHPOOL_API_KEY", "")
    monkeypatch.delenv("MH_WIRE", raising=False)
    assert PV.endpoint("key") == (srv.base, "") and PV.keyless_ok()
    return _agent(tmp_path), srv


def test_a_local_model_without_a_key_answers_side_questions(local):
    a, srv = local
    assert a.side_question("which slide is next?") == "ok"
    assert a._aux_complete("s", "u", {}, source="look") == "ok" and srv.chats == 2      # the slides against each other


def test_the_judge_of_commands_still_needs_a_key_and_so_does_a_remote_server(local, monkeypatch):
    from meshpool_harness import providers as PV
    from meshpool_harness.agent import cmd_judge as CJ
    a, srv = local
    ok, why = CJ.judge(["mkdir build"], str(a.root), lambda s, u: a._aux_complete(s, u, {}, source="command-judge"))
    assert not ok and why == "check failed: RuntimeError" and srv.chats == 0
    monkeypatch.setattr(PV, "endpoint", lambda prov: ("https://api.example.com/v1", ""))
    with pytest.raises(RuntimeError, match="no plain chat endpoint"):
        a._aux_complete("s", "u", {})


# ---------- "None of the steps worked" -----------------------------------------------------------------------------------
UNITTEST = ("F..\n======\nFAIL: test_discount (tests.test_prices.Prices.test_discount)\nTraceback (most recent call last):\n"
            "AssertionError: 589 != 590\nRan 3 tests in 0.003s\n\nFAILED (failures=1)")
NO_MODULE = ('Traceback (most recent call last):\n  File "<frozen runpy>", line 198, in _run\n'
             "ModuleNotFoundError: No module named 'openpyxl'\n")


def _ended(*steps, more=()):
    """A code chat's turn as the page keeps it, each step (command, exit code, what it printed), then its end."""
    import threading
    from meshpool_harness.core.tools import exec_result
    from meshpool_harness.ui import agent_api as A
    s = object.__new__(A.Session)
    s.lock, s.incognito, s._ck_run, out = threading.RLock(), False, "", []
    s.events = [{"type": "user", "text": "go"}]
    for i, (cmd, code, said) in enumerate(steps):
        text = said if said.startswith("[exit") else exec_result(said, code, 0.4)
        s.events += [{"type": "tool_start", "id": i, "name": "exec_command", "summary": cmd},
                     {"type": "tool_end", "id": i, "name": "exec_command", "ok": code == 0, "output": text}]
    s.events += [*more, {"type": "assistant", "text": "Here is the answer."}, {"type": "turn_end"}]
    s.emit = out.append
    A.Session._turn_finish(s)
    return [e for e in out if e["type"] == "steps_failed"]


@pytest.mark.parametrize("cmd, code, said, why", [
    ("grep -rn brioche tests; python3 -m orders.cli baguette:1", 1, "python3: No module named orders.cli\n",
     "python3: No module named orders.cli"),
    ("python3 build.py", 1, NO_MODULE, "ModuleNotFoundError: No module named 'openpyxl'"),
    ("cp report.txt tests/", 1, "cp: cannot stat 'report.txt'", "cp: cannot stat 'report.txt'"),
    ("pytest -q", 127, "bash: pytest: command not found", "bash: pytest: command not found"),
    ("make all", 2, "make: no rule\n" + "x" * 60_000, "make: no rule"),
    ("python3 build.py", 1, "[exit 1]\nno input file", "no input file"),
    ("false", 1, "", ""),
])
def test_the_reason_over_failed_steps_is_what_the_command_printed(cmd, code, said, why):
    got = _ended((cmd, code, said))
    assert [e["why"] for e in got] == [why]


@pytest.mark.parametrize("steps", [
    [("python3 -m unittest tests/test_prices.py", 1, UNITTEST)],
    [("cd shop && pytest -q", 1, "1 failed, 2 passed in 0.03s")],
    [("./run tests", 1, "3 failed, 9 passed in 2.1s")],
    [("npm test", 1, "[exit 1]\n1 failing")],
    [("grep -rn brioche .", 1, "")],
    [("rg brioche src", 1, "[exit 1]\n(no output)")],
    [("cat missing.txt", 1, "cat: missing.txt: No such file"), ("pytest", 1, "1 failed in 0.1s")],
])
def test_a_failing_test_or_an_empty_search_is_an_answer_not_a_failed_step(steps):
    assert _ended(*steps) == []


def test_a_turn_the_person_stopped_gets_no_warning_over_its_steps():
    step = ("for i in $(seq 1 70); do sleep 1; done", 130, "[stopped by the user]")
    assert _ended(step, more=[{"type": "interrupted", "text": "Stopped. Send a message to continue."}]) == []
    assert len(_ended(step)) == 1
