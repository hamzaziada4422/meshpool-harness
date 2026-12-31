"""Faults found by using the app as a customer would, round 2 (fixer A). Each test failed before its fix."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_side_call_limit import _agent, env, serve  # noqa: E402,F401 - fixtures
from test_one_answer_0052 import _live, _reopened  # noqa: E402
from test_ui_bugs018 import _fake_chat, app, page  # noqa: E402,F401 - fixtures
from test_ws09_turns import A, mk  # noqa: E402,F401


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
    ("python3 build.py", 1, "Loading\n" + NO_MODULE, "ModuleNotFoundError: No module named 'openpyxl'"),
    ("cp report.txt tests/", 1, "cp: cannot stat 'report.txt'", "cp: cannot stat 'report.txt'"),
    ("pytest -q", 127, "bash: pytest: command not found", "bash: pytest: command not found"),
    ("make all", 2, "make: no rule\n" + "x" * 60_000, "make: no rule"),
    ("python3 build.py", 1, "[exit 1]\nno input file", "no input file"),
    ("false", 1, "", ""),
    ("python3 -m pytest -q", 1, "/usr/bin/python3: No module named pytest", "/usr/bin/python3: No module named pytest"),
    ("npm test", 1, 'npm error Missing script: "test"', 'npm error Missing script: "test"'),
    ("make test", 2, "make: *** No rule to make target 'test'.  Stop.", "make: *** No rule to make target 'test'.  Stop."),
    ("pytest tests/none.py", 4, "ERROR: file or directory not found: tests/none.py", "file or directory not found: tests/none.py"),
    ("pytest -k none", 5, "3 deselected in 0.01s", "3 deselected in 0.01s"),
    ("cd nowhere && pytest -q", 1, "bash: cd: nowhere: No such file or directory", "bash: cd: nowhere: No such file or directory"),
    ("pip install pytest", 1, "ERROR: Could not find a version", "Could not find a version"),
])
def test_the_reason_over_failed_steps_is_what_the_command_printed(cmd, code, said, why):
    got = _ended((cmd, code, said))
    assert [e["why"] for e in got] == [why]


@pytest.mark.parametrize("steps", [
    [("python3 -m unittest tests/test_prices.py", 1, UNITTEST)],
    [("cd shop && pytest -q", 1, "1 failed, 2 passed in 0.03s")],
    [("./run tests", 1, "3 failed, 9 passed in 2.1s")],
    [("npm test", 1, "[exit 1]\n1 failing")],
    [("go test ./...", 1, "--- FAIL: TestTotal (0.00s)\nFAIL")],
    [("ruff check .", 1, "a.py:1:1: F401 unused\nFound 2 errors.")],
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


# ---------- a bug shown by a failing test, then fixed ---------------------------------------------------------------------
UT, PT = "python3 -m unittest", "pytest"


def _sent_back(first, then, first_said="1 failed, 2 passed in 0.03s", then_said="3 passed in 0.03s", codes=(1, 0), **root):
    from meshpool_harness.agent import core as C, critic as K
    from meshpool_harness.core import tools as T
    runs = [{"cmd": first, "code": codes[0], "after_edit": 0, "tail": first_said, "fails": T.failed_test_ids(first_said)},
            {"cmd": then, "code": codes[1], "after_edit": 1, "tail": then_said, "fails": T.failed_test_ids(then_said)}]
    return bool(K.repro_verdict(["orders/prices.py"], runs, 1, C._is_test_cmd, "Fixed.", **root))


ONE = "FAILED tests/test_prices.py::test_discount - assert 589 == 590\n1 failed, 2 passed in 0.03s"
SHOWN = [(f"{r} tests/test_prices.py", b.format(r=r), said) for r, said in ((UT, UNITTEST), (PT, ONE)) for b in (
    "rm -f docs/x.txt; {r} tests/test_prices.py", "{r} -v tests/test_prices.py", "{r} tests/test_prices.py 2>&1", "{r}")]


@pytest.mark.parametrize("first, then, said", [
    *SHOWN,
    (f"{UT} tests/test_prices.py", f"{UT} discover -s tests -v", UNITTEST),
    (f"{UT} tests.test_prices.Prices.test_discount", f"{UT} tests.test_prices", UNITTEST),
    ("python -m pytest tests/test_prices.py::test_discount -x", "pytest -q -p no:cacheprovider tests", ONE),
    ("cd /home/p/shop && pytest -q", "pytest tests/test_prices.py", ONE),                    # the file that had failed
    ("cd app && pytest tests/test_a.py 2>&1", "pytest app/tests", "1 failed in 0.1s"),
    ("pytest -k discount", "pytest -k discount -v", "1 failed in 0.1s"),
    ("npm test -- cart", "npm run test", "1 failing"),
    ("go test ./cart -run TestTotal", "go test ./...", "--- FAIL: TestTotal (0.00s)"),
])
def test_a_later_run_that_holds_the_failing_test_proves_the_fix(first, then, said):
    assert not _sent_back(first, then, said, **({"root": "/home/p/shop"} if "/home/p" in first else {}))


def test_a_run_behind_a_pipe_counts_by_what_it_printed():
    piped = "pytest tests/test_prices.py 2>&1 | tail -20"
    assert not _sent_back(piped, piped, ONE, codes=(0, 0))
    assert not _sent_back("pytest tests/test_prices.py", piped, ONE)
    assert _sent_back("pytest tests/test_prices.py", piped, ONE, then_said=ONE)
    assert _sent_back("pytest tests/test_prices.py", "pytest tests/test_prices.py | tail -1", ONE, then_said="")


@pytest.mark.parametrize("first, then, said, later", [
    ("pytest tests/test_prices.py", "pytest tests/test_cli.py", ONE, "3 passed"),            # another file
    ("pytest tests/test_prices.py", "pytest tests/test_prices_old.py", ONE, "3 passed"),
    (f"{UT} tests/test_prices.py", f"{UT} tests/test_cli.py", UNITTEST, "OK"),
    ("pytest tests/test_prices.py", "pytest tests/test_prices.py -k total", ONE, "1 passed"),
    ("pytest", "pytest tests/test_cli.py", "2 failed in 0.1s", "3 passed"),
    ("pytest tests/test_prices.py", "npm test", ONE, "3 passed"),
    ("go test ./...", "go test .", "--- FAIL: TestTotal (0.00s)", "ok"),
    (f"{UT} tests/test_prices.py", UT, UNITTEST, "Ran 0 tests in 0.000s\n\nOK"),
    ("python3 tests/test_prices.py", "python3 tests/test_cli.py", "AssertionError", "ok"),
])
def test_a_run_of_something_else_proves_nothing(first, then, said, later):
    assert _sent_back(first, then, said, later)


def test_a_fix_whose_test_was_never_seen_failing_is_still_sent_back():
    assert _sent_back("pytest", "pytest", "3 passed in 0.1s", codes=(0, 0))


# ---------- meshpool closed in the middle of a turn ------------------------------------------------------------------------
def _cut_off(A, write):  # noqa: F811
    """A chat whose turn was running when meshpool closed, with what `write` had done by then; its id."""
    from meshpool_harness import session_store as SS
    s = mk(A)
    s.cp.begin_turn("rename it", 1, 0)
    with s.cp.tool("exec_command", {"cmd": "python make.py"}):
        write(Path(s.workdir))
    s.close()
    SS.TranscriptLog(A.SESSIONS / s.id).rewrite([{"type": "user", "text": "rename it", "mi": 1}], True)
    return s.id


def _till(d):
    (d / "till.py").write_text("print(1)\n")


def _cards(s):
    return [e for e in s.events if e["type"] == "checkpoint"]


def test_the_part_done_before_meshpool_closed_can_be_undone(A):  # noqa: F811
    sid = _cut_off(A, _till)
    s1 = A.Session(resume_id=sid, no_mcp=True)
    assert [[(c["path"], c["status"]) for c in e["turns"][0]["changed"]] for e in _cards(s1)] == [[("till.py", "added")]]
    n = len(s1.events)
    s1.close()
    s2 = A.Session(resume_id=sid, no_mcp=True)                       # opened again: nothing more to say
    assert len(s2.events) == n and len(_cards(s2)) == 1
    mine = Path(s2.workdir) / "mine.txt"
    mine.write_text("mine")
    s2.revert(_cards(s2)[0]["turns"][0]["n"])
    assert not (Path(s2.workdir) / "till.py").exists() and mine.read_text() == "mine"


def test_a_cut_off_turn_that_wrote_nothing_gets_no_card(A):  # noqa: F811
    s = A.Session(resume_id=_cut_off(A, lambda d: None), no_mcp=True)
    assert _cards(s) == [] and s.cp.turns()[-1]["done"]


def test_what_was_done_while_meshpool_was_closed_is_not_the_turns(A):  # noqa: F811
    sid = _cut_off(A, _till)
    f = Path(A.PROJ) / "mine.txt"
    f.write_text("mine")
    s = A.Session(resume_id=sid, no_mcp=True)
    assert [c["path"] for c in _cards(s)[0]["turns"][0]["changed"]] == ["till.py"]


def test_an_outside_agents_cut_off_turn_is_left_to_its_next_one(tmp_path):
    from meshpool_harness.checkpoints import Checkpoints
    d = tmp_path / "work"
    d.mkdir()
    Checkpoints(str(d), tmp_path / "s", mode="scan").begin_turn("one", None, 0)
    cp = Checkpoints(str(d), tmp_path / "s", mode="scan")
    (d / "mine.txt").write_text("mine")
    assert cp.close_cut_off() is None
    cp.begin_turn("two", None, 5)
    _till(d)
    cp.end_turn()
    assert [[c["path"] for c in t["changed"]] for t in cp.turns()] == [[], ["till.py"]] and all(t["done"] for t in cp.turns())


def test_the_page_puts_the_cut_off_part_under_its_own_request(page):  # noqa: F811
    def card(n, name, **kw):
        return {"type": "checkpoint", "turns": [{"n": n, "done": True, "changed": [{"path": name, "status": "added"}]}], **kw}
    cut = {"type": "interrupted", "restarted": True, "resend": "x", "text": "meshpool closed while this was running, so it stopped."}
    evs = [{"type": "user", "text": "one"}, {"type": "assistant", "text": "Done."}, {"type": "turn_end"}, card(1, "a.py"),
           {"type": "user", "text": "two"}, cut, card(2, "till.py", cut_off=True),
           {"type": "user", "text": "Continue where you left off."}, {"type": "assistant", "text": "All done."}, {"type": "turn_end"},
           card(3, "b.py")]
    for play in (_live, _reopened):
        play(page, evs)
        assert page.evaluate("$$('#col > .turnfoot').map(f => $$('[data-undo]', f).map(b => b.dataset.undo).join())") == ["1", "2", "3"]
    assert page.errors == []


# ---------- what shell commands changed in a code chat ----------------------------------------------------------------------
SED = "sed -i 's/\"croissant\": 180/\"croissant\": 190/' prices.py"
RUN = "python3 -m pytest -q -p no:cacheprovider tests"
ASK_190 = "raise the croissant to 190 and check the tests"


@pytest.fixture
def shop(tmp_path, monkeypatch):
    """A code chat of the kind that has exec_command, in a folder with a program and its test: play(ask, *steps) runs one
    turn (a step is a command, or the reply) and gives (the line under the answer, what meshpool sent back)."""
    import json
    from meshpool_harness.agent import core as C
    from meshpool_harness.checkpoints import Checkpoints
    from meshpool_harness.hrouter import profiles as PROF
    from meshpool_harness.hrouter.route import Route
    monkeypatch.setattr(C, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_PRE_CI_REVIEW", "0")
    monkeypatch.delenv("MH_VERIFY_FINISH", raising=False)
    d = tmp_path / "proj"
    (d / "tests").mkdir(parents=True)
    (d / "prices.py").write_text('PRICES = {"croissant": 180}\n')
    (d / "old.txt").write_text("old\n")
    (d / "tests" / "test_prices.py").write_text("from prices import PRICES\n\ndef test_p():\n    assert PRICES['croissant'] == 180\n")
    a = C.Agent(str(d), mode="auto", profile="code", emit=lambda e: None)
    a.checkpoint = Checkpoints(str(d), tmp_path / "store", mode="journal")
    a.set_route(Route(spec="code.build", family="code", sub="build", base="code", profile="c171", settings=PROF.settings("c171")), "")

    def play(ask, *steps):
        left = [{"content": "", "tool_calls": [{"id": f"c{i}", "type": "function", "function": {
            "name": "exec_command", "arguments": json.dumps({"cmd": x[1:]})}}]} if x.startswith("$") else {"content": x}
            for i, x in enumerate(steps)]
        a._post = lambda base, key, body, stream: ({"choices": [{"message": left.pop(0) if left else {"content": "Nothing more."},
                                                                 "finish_reason": "stop"}], "usage": {}}, False)
        a.checkpoint.begin_turn(ask, len(a.messages), 0)
        a.send(ask)
        a.checkpoint.end_turn()
        return a.last_receipt or "", [str(m["content"]) for m in a.messages if m["role"] == "user" and "[meshpool] The last check" in str(m["content"])]
    play.agent, play.root = a, d
    return play


def test_the_changed_line_names_what_shell_commands_did(shop):
    line, _ = shop("tidy up", f"${SED}", "$rm old.txt; printf hello > note.txt", "Done.")
    first = line.splitlines()[0]
    assert first.startswith("**Changed:** old.txt (deleted), prices.py (+1 -1), note.txt (new)"), line
    assert "nothing was run after the last change" in line, line


def test_a_test_that_fails_after_a_shell_change_is_sent_back_and_said(shop):
    line, back = shop(ASK_190, f"${SED} && {RUN}", "The price is 190.", "One test still expects 180.")
    assert len(back) == 1 and "failed" in back[0]
    assert "prices.py (+1 -1)" in line and "1 failed" in line, line


@pytest.mark.parametrize("cmd", [RUN, f"{RUN} > /dev/null", "cat prices.py", "touch prices.py", "printf x > a.txt && rm a.txt"])
def test_a_turn_that_changed_nothing_gets_no_line(shop, cmd):
    (shop.root / "prices.py").write_text('PRICES = {"croissant": 170}\n')          # the person's own edit, and a failing test
    assert shop("run the tests and tell me what fails", f"${cmd}", "One test fails.") == ("", [])


def test_a_report_written_on_request_is_not_pushed_into_edits(shop):
    (shop.root / "prices.py").write_text('PRICES = {"croissant": 170}\n')
    line, back = shop("check the tests and report", "$printf 'one fails' > report.md", f"${RUN}", "The report is there.")
    assert back == [] and "report.md (new)" in line, line


READS = ["python3 - <<'E'\nimport prices; print(prices.PRICES)\nE", "git log > /tmp/x_log", "cp prices.py /tmp/x_prices.py"]


@pytest.mark.parametrize("last", READS)
def test_a_command_that_wrote_no_file_of_the_turn_leaves_the_check_before_it(shop, last):
    fix = SED + "; sed -i 's/== 180/== 190/' tests/test_prices.py"
    line, back = shop("raise the croissant to 190 and tidy up", f"${fix}; rm old.txt", f"${RUN}", f"${last}", "Done.")
    assert "Verified: pytest, 1 passed" in line and "old.txt (deleted)" in line and not back, line
    line, _ = shop("raise it to 2000 and tidy up", "$sed -i 's/190/2000/' prices.py", f"${RUN}", f"${last}", "Done.", "Done.")
    assert "1 failed" in line, line                                                # a failing one is not hidden either


def test_a_change_after_the_check_still_makes_it_old(shop):
    line, _ = shop("tidy up", f"${RUN}", f"${SED}", "Done.")
    assert "nothing was run after the last change" in line, line
    line, _ = shop("check the change", f"$printf 'A = 1\\n' > a.py; {RUN} > out.txt", "Done.")          # its own log is no change
    assert "a.py (new)" in line and "out.txt (new)" in line and "nothing was run" not in line, line


BUILD = "import pathlib\nfor p in ('dist', 'static'):\n    pathlib.Path(p, 'app.js').write_text('new')\n"


@pytest.mark.parametrize("step", [["$python3 build.py", f"${RUN}"], [f"$python3 build.py && {RUN}"],
                                  ["$printf new > dist/app.js", f"${RUN}"]])
def test_output_a_build_wrote_again_makes_a_look_no_order_to_edit(shop, step):
    (shop.root / "prices.py").write_text('PRICES = {"croissant": 170}\n')
    (shop.root / "build.py").write_text(BUILD)
    for d in ("dist", "static"):
        (shop.root / d).mkdir()
        (shop.root / d / "app.js").write_text("old")
    line, back = shop("run the tests and tell me what fails", *step, "One test fails: it expects 180.")
    assert back == [] and "static" not in line, line


def test_what_a_checker_leaves_behind_is_no_change(shop):
    leaves = [".ruff_cache/.gitignore", ".ruff_cache/0.1/18", "target/debug/a.o", ".coverage", "htmlcov/index.html", "app.tsbuildinfo"]
    (shop.root / "check.py").write_text("import pathlib\nfor p in %r:\n    p = pathlib.Path(p)\n    p.parent.mkdir(parents=True, "
                                        "exist_ok=True)\n    p.write_text(p.read_text() + 'x' if p.exists() else 'x')\n" % leaves)
    for _ in range(2):                                                                 # new ones, then the same ones again
        assert shop("run the tests and tell me what fails", "$python3 check.py", "All pass.") == ("", [])


@pytest.mark.parametrize("cmd, path, named", [
    ("sed -i 's/a/b/' src/*.py", "src/a.py", True), ("sed -i s/a/b/ *.py", "src/a.py", True), ("mv src/ lib/", "lib/a.py", True),
    ("cd app && printf x > ./b.txt", "app/b.txt", True), ("python3 - <<'E'\nopen('out/b.txt','w')\nE", "out/b.txt", True),
    ("ruff check .", ".ruff_cache/0.1/1", False), ("pytest tests", "tests/a.snap", False), ("rm -f data.py", "a.py", False),
    ("ls *", "a.o", False)])
def test_a_command_names_the_file_it_writes(cmd, path, named):
    from meshpool_harness.agent import core as C
    assert C._names_file(cmd, path) is named
