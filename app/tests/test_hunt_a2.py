"""Faults found by using the app as a customer would, round 2 (fixer A). Each test failed before its fix."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_side_call_limit import _agent, env, serve  # noqa: E402,F401 - fixtures
from test_ui_bugs018 import _fake_chat, app, page  # noqa: E402,F401 - fixtures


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


# ---------- Undo and a file it can't bring back ---------------------------------------------------------------------------
def _undone(tmp_path, monkeypatch, mode="journal"):
    """A turn deleted four files Undo has no copy of and changed two; the person then edited one and deleted another.
    (what the dialog is told, what Undo answers)."""
    from meshpool_harness import checkpoints as CP
    monkeypatch.setattr(CP, "MAX_BIG", 2_500_000)
    d = tmp_path / "work"
    d.mkdir()
    for name in ("a.py", "notes.md", "plan.md"):
        (d / name).write_text("before\n")
    (d / ".gitignore").write_text("*.log\n")
    (d / "scratch.log").write_text("notes")
    (d / "film.mov").write_bytes(b"\0" * 3_000_000)
    (d / "latest").symlink_to("a.py")
    cp = CP.Checkpoints(str(d), tmp_path / "store", mode=mode)
    cp.begin_turn("clean up", 1, 0)
    with cp.tool("exec_command", {"cmd": "rm scratch.log film.mov latest; touch a.py"}) if mode == "journal" else cp._lk:
        for name in ("scratch.log", "film.mov", "latest"):
            (d / name).unlink()
        for name in ("a.py", "notes.md", "plan.md"):
            (d / name).write_text("after\n")
    cp.end_turn()
    (d / "notes.md").write_text("mine\n")
    (d / "plan.md").unlink()
    plan = cp.revert_to_before(1, dry=True)
    return plan, cp.revert_to_before(1), d


@pytest.mark.parametrize("mode", ["journal", "scan"])
def test_undo_says_which_files_cannot_come_back_and_why(tmp_path, monkeypatch, mode):
    from meshpool_harness.ui import agent_api as A
    plan, r, d = _undone(tmp_path, monkeypatch, mode)
    assert r["restored"] == plan["restore"] == ["a.py"] and (d / "notes.md").read_text() == "mine\n"
    assert A.undo_words(plan) == A.undo_words(r) == {"scratch.log": "lost_ignored", "film.mov": "lost_big", "latest": "lost_link",
                                                     "notes.md": "stays", "plan.md": "lost_after"}
    msg, detail = A.undo_message(r)
    assert "Not brought back: film.mov, latest, plan.md, scratch.log (see details for why)." in msg, msg
    assert "Kept as it is: notes.md, because it changed after the agent's edit." in msg, msg
    for line in detail.splitlines():
        assert line.startswith("notes.md") or "left it as is" not in line and "left as is" not in line, line
    note = A.undo_note(r)
    assert "gone and could not be brought back: film.mov, latest, plan.md, scratch.log" in note and "as they are now: notes.md" in note


def test_undo_names_the_reason_when_one_file_is_gone(tmp_path):
    from meshpool_harness.ui import agent_api as A
    r = {"restored": ["a.py"], "kept": ["scratch.log"], "gone": ["scratch.log"],
         "notes": ["scratch.log: your .gitignore left it out, so Undo kept no earlier version"]}
    assert A.undo_message(r)[0] == ("Undone. Restored 1 file (a.py). Not brought back: scratch.log, because your .gitignore "
                                    "left it out.")


def test_the_undo_dialog_gives_the_true_reason_for_each_file(page, tmp_path, monkeypatch):  # noqa: F811
    from meshpool_harness.ui import agent_api as A
    plan, _, _ = _undone(tmp_path, monkeypatch)
    _fake_chat(page)
    plan = {**plan, "words": getattr(A, "undo_words", lambda p: {})(plan)}
    page.route("**/undo_plan", lambda r: r.fulfill(json=plan))
    page.evaluate("() => { undoTurn(1); }")
    page.wait_for_selector("text=Undo this reply?")
    said = page.evaluate("document.body.innerText.replace(/[\\u2066-\\u2069\\u200e\\u200f]/g, '')")
    assert "scratch.log can't be brought back, because your .gitignore leaves it out" in said
    assert "film.mov can't be brought back, because it was too large to keep a copy of" in said
    assert "notes.md stays as it is, because it changed after this reply" in said
    assert said.count("changed after this reply") == 1 and page.errors == []
