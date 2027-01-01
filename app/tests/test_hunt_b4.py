"""Faults the standing hunt found, round 4: each test does what the person did."""
from __future__ import annotations

import json
import sys
import types
from pathlib import Path

import pytest

from meshpool_harness import chat_rewind as CR
from meshpool_harness import deck_state as DS
from meshpool_harness import session_store as SS
from meshpool_harness.agent import compaction as K
from meshpool_harness.agent import core as A
from meshpool_harness.agent import finish_faults as FF
from meshpool_harness.checkpoints import Checkpoints
from meshpool_harness.ui import agent_api as API

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.test_deck_state_followup import make_deck  # noqa: E402
from tests.test_ledger017_review import _say, _session, env  # noqa: E402,F401
from tests.test_look_review import Model, agent, text_of  # noqa: E402
from tests.test_wf_ui018 import _fake_chat, app, page  # noqa: E402,F401


@pytest.fixture(autouse=True)
def _own_home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    monkeypatch.setattr(A, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MH_COMPACT_MODEL", "0")


@pytest.fixture
def folder(tmp_path):
    d = tmp_path / "work"
    d.mkdir()
    return d


# z-4: a step reads many files, and the chat is long already

def _step(ids, texts):
    return ([{"role": "assistant", "content": "", "tool_calls": [
        {"id": i, "type": "function", "function": {"name": "read_document", "arguments": "{}"}} for i in ids]}]
        + [{"role": "tool", "tool_call_id": i, "content": t} for i, t in zip(ids, texts, strict=True)])


def _chat(fresh, older=6, old_size=8000):
    ms = [{"role": "system", "content": "s"}, {"role": "user", "content": "Compare these."}]
    for k in range(older):
        ms += _step([f"o{k}"], [f"OLD{k} " + "x" * old_size])
    return ms + _step([f"f{i}" for i in range(len(fresh))], fresh)


def _outputs(ms, first):
    return [m["content"] for m in ms if m.get("role") == "tool" and m["tool_call_id"].startswith(first)]


@pytest.mark.parametrize(("n", "size", "limit"), [(8, 8000, 80_000), (6, 24_000, 120_000), (13, 8000, 120_000), (2, 30_000, 50_000)])
def test_what_the_step_just_read_reaches_the_model_whole(n, size, limit):
    fresh = [f"FILE{i} " + "1234567 " * (size // 8) for i in range(n)]
    ms = _chat(fresh)
    A._shrink_context(ms, int(limit * 0.6))
    assert _outputs(ms, "f") == fresh
    assert all(t.startswith("[elided") for t in _outputs(ms, "o"))                 # the older ones make the room


def test_results_the_model_has_answered_to_are_shortened_as_before():
    ms = _chat(["y" * 8000] * 8) + [{"role": "assistant", "content": "All read."}, {"role": "user", "content": "And now?"}]
    A._shrink_context(ms, 1000)
    assert sum(t.startswith("[elided") for t in _outputs(ms, "f")) == 7


@pytest.mark.parametrize("note", [False, True])
def test_the_handoff_note_takes_the_older_steps_and_leaves_what_was_just_read(tmp_path, monkeypatch, note):
    fresh = [f"FILE{i} " + "y" * 9000 for i in range(13)]
    a = A.Agent(str(tmp_path), emit=lambda e: None)
    a.messages = _chat(fresh)
    if note:                                            # meshpool's own word after the results is no answer to them
        a.messages.append({"role": "user", "content": "[meshpool] About 60 s are left."})
    monkeypatch.setattr(a, "_ctx_window", lambda *x, **k: 200_000)
    monkeypatch.setattr(a, "hsettings", lambda: {"compact_chars": 60_000})
    a._maybe_compact()
    assert any(str(m["content"]).startswith(K.MARK) for m in a.messages) and not _outputs(a.messages, "o")
    assert _outputs(a.messages, "f") == fresh
    called = {c["id"] for m in a.messages for c in m.get("tool_calls") or []}
    assert called == {m["tool_call_id"] for m in a.messages if m["role"] == "tool"}


def test_a_request_the_service_refused_for_its_size_is_still_cut():
    fresh = ["z" * 90_000] * 3
    ms = _chat(fresh)
    A._shrink_context(ms, 0, hard=True)
    assert all(len(t) < 40_000 for t in _outputs(ms, "f")) and A._context_size(ms) < 130_000
    assert json.dumps(ms).count("[elided at compaction]") == 6


# 4.2-h4: a file the turn deleted or moved, as asked, is no file it failed to make

def _tidy_turn(folder, tmp_path, mode="journal"):
    """A turn that made the note, deleted and renamed what was there, and threw away a draft of its own."""
    for n in ("third.txt", "Offer 2026.docx", "scan1.pdf", "scan2.pdf"):
        (folder / n).write_text("x" * 40)
    cp = Checkpoints(str(folder), tmp_path / "store", mode=mode, shared=tmp_path / "shared")
    cp.begin_turn("tidy up", 0, 0)
    with cp.tool("write_file", {"path": "draft.docx"}):
        (folder / "draft.docx").write_text("draft")
    with cp.tool("exec_command", {"cmd": "..."}):
        (folder / "Friday note.docx").write_text("closed")
        (folder / "all.pdf").write_text("both")
        (folder / "Offer 2026.docx").rename(folder / "Offer 2027.docx")
        for n in ("third.txt", "draft.docx", "scan1.pdf", "scan2.pdf"):
            (folder / n).unlink()
    with cp.tool("write_file", {"path": "Plan.docx"}):                    # it failed: nothing was written
        pass
    return cp


SAID = [
    ("Make a note, and delete third.txt.", "Friday note.docx is made and third.txt is deleted."),
    ("Make a note, and delete third.txt.", "I made Friday note.docx. third.txt is deleted."),
    ("tidy up and write the note", "I created Friday note.docx and removed the empty draft.docx."),
    ("rename the offer for next year", "I saved Offer 2027.docx in place of Offer 2026.docx."),
    ("put the two scans into one pdf", "I made all.pdf out of scan1.pdf and scan2.pdf and deleted the two."),
    ("Schreib die Notiz und lösch third.txt", "Ich habe Friday note.docx erstellt (created) und third.txt gelöscht."),
]


def _finisher(folder, cp, asked):
    me = types.SimpleNamespace(root=str(folder), id="", ws=types.SimpleNamespace(turn_files={"Friday note.docx"}), checkpoint=cp,
                               messages=[{"role": "user", "content": asked}], _GATE_EXT=(".docx",), plan=False, _turn_started=0.0,
                               _office_made_by_script=lambda *a: [], _asked_text=asked)
    return lambda reply: FF.FinishFaultsMixin._claimed_not_there(me, {}, reply, False)


@pytest.mark.parametrize("closed", [False, True])
@pytest.mark.parametrize(("asked", "reply"), SAID)
def test_what_the_turn_deleted_is_not_asked_for_again(folder, tmp_path, asked, reply, closed):
    cp = _tidy_turn(folder, tmp_path)
    if closed:                                                   # the page looks when the turn's record is closed already
        cp.end_turn()
    assert _finisher(folder, cp, asked)(reply) == []


def test_a_file_that_was_promised_and_never_made_is_still_named(folder, tmp_path):
    say = _finisher(folder, _tidy_turn(folder, tmp_path), "make the plan and the budget")
    assert say("I made Plan.docx and deleted third.txt.") == ["Plan.docx"]              # a write that failed
    assert say("I created Friday note.docx and Budget.xlsx and removed draft.docx.") == ["Budget.xlsx"]
    assert _finisher(folder, None, "make it")("I made Budget.xlsx.") == ["Budget.xlsx"]  # no record of the turn


@pytest.mark.parametrize(("made", "gone", "reply", "missing"), [
    (["report.docx"], ["report.docx"], "I made report.docx, a one page report.", ["report.docx"]),
    (["report.docx", "draft.docx"], ["report.docx", "draft.docx"], "Your report is ready: report.docx.", ["report.docx"]),
    (["Board deck.pptx"], ["Board deck.pptx"], "I created Board deck.pptx with five slides.", ["Board deck.pptx"]),
    (["Plan.docx", "Costs.docx"], ["Costs.docx"], "I made Plan.docx and Costs.docx.", ["Costs.docx"]),
    (["draft.docx"], ["draft.docx"], "I made draft.docx.", ["draft.docx"]),
    ([], ["Budget.xlsx"], "I updated Budget.xlsx and saved it with the new totals.", ["Budget.xlsx"]),
    (["chart.png"], ["Budget.xlsx"], "I updated Budget.xlsx and saved it with the new totals.", ["Budget.xlsx"]),
    ([], ["Budget.xlsx"], "I updated Budget.xlsx and saved it with the totals of Notes.docx.", ["Budget.xlsx"]),
    (["n.docx"], ["Budget.xlsx"], "I made n.docx and Budget.xlsx is deleted.", [])])
@pytest.mark.parametrize("closed", [False, True])
def test_a_file_the_turn_lost_is_named_when_the_reply_says_it_is_made(folder, tmp_path, made, gone, reply, missing, closed):
    """The turn made report.docx, its own `rm -f *.docx` took it, and "I made report.docx" went out with nothing under it."""
    for n in ("Budget.xlsx", "Notes.docx"):
        (folder / n).write_text("the person's own " * 5)
    cp = Checkpoints(str(folder), tmp_path / "store", mode="journal", shared=tmp_path / "shared")
    cp.begin_turn("make it", 0, 0)
    for step in (lambda: [(folder / n).write_text("made") for n in made], lambda: [(folder / n).unlink() for n in gone]):
        with cp.tool("exec_command", {"cmd": "..."}):
            step()
    if closed:
        cp.end_turn()
    assert _finisher(folder, cp, "make it")(reply) == missing


def test_a_file_the_turn_deleted_and_made_again_is_there(folder, tmp_path):
    cp = _tidy_turn(folder, tmp_path)
    assert cp.turn_left() == {"Friday note.docx": "there", "all.pdf": "there", "Offer 2027.docx": "there", "draft.docx": "lost",
                              "Offer 2026.docx": "gone", "third.txt": "gone", "scan1.pdf": "gone", "scan2.pdf": "gone"}
    with cp.tool("write_file", {"path": "draft.docx"}):
        (folder / "draft.docx").write_text("again")
    assert cp.turn_left()["draft.docx"] == "there" and cp.turn_left()["third.txt"] == "gone"
    cp.end_turn()
    cp.begin_turn("next", 1, 1)
    assert cp.turn_left() == {}


def test_an_outside_agent_that_deletes_is_read_the_same_way(folder, tmp_path):
    left = _tidy_turn(folder, tmp_path, mode="scan").turn_left()
    assert left["third.txt"] == "gone" and left["Friday note.docx"] == "there"


# 2.2-h4: unittest says it in words of its own, and a command behind it hides the exit code

UT = "python3 -m unittest"


@pytest.mark.parametrize(("out", "says"), [
    ("Ran 3 tests in 0.001s\n\nFAILED (failures=1)\n", "unittest, 1 failed, 2 passed"),
    ("Ran 3 tests in 0.001s\n\nFAILED (failures=1)\ndiff --git a/x b/x\n", "unittest, 1 failed, 2 passed"),
    ("Ran 4 tests in 0.1s\n\nFAILED (errors=1, skipped=1)\n", "unittest, 1 error, 2 passed, 1 skipped"),
    ("Ran 9 tests in 0.1s\r\n\r\nFAILED (failures=2, errors=2, expected failures=1)\r\n", "unittest, 2 failed, 2 errors, 5 passed"),
    ("Ran 1 test in 0.1s\n\nFAILED (unexpected successes=1)\n", "unittest, 1 failed"),
    ("test_a ... 3 passed so far\nRan 2 tests in 0s\n\nFAILED (failures=1)\n", "unittest, 1 failed, 1 passed"),
    ("Ran 2 tests in 0s\n\nFAILED (failures=1)\nRan 5 tests in 0s\n\nOK\n", "unittest, 1 failed, 6 passed"),     # two runs
    ("s in 0.001s\n\nFAILED (errors=1)\n", "unittest, 1 error"),                                # its first line was cut
    ("Ran 3 tests in 0.001s\n\nOK\n", "unittest, 3 passed"),
    ("Ran 5 tests in 0.001s\n\nOK (skipped=2)\n", "unittest, 3 passed, 2 skipped"),
    ("Ran 0 tests in 0.000s\n\nOK\n", "unittest, 0 passed"),
    ("OK\n", ""), ("FAILED to open the log\n", "")])
def test_the_last_line_of_unittest_is_read(out, says):
    assert A._test_summary(UT, out) == says


RED, GREEN = "Ran 3 tests in 0s\n\nFAILED (failures=1)\n", "Ran 3 tests in 0s\n\nOK\n"


@pytest.mark.parametrize(("cmd", "out", "says"), [
    (f"{UT}; git stash pop; {UT}", RED + "Dropped refs/stash\n" + GREEN, "Verified: unittest, 3 passed"),          # red before the fix
    (f"git stash\n{UT} 2>&1 | tail -4\ngit stash pop\n{UT} | tail -4", RED + GREEN, "Verified: unittest, 3 passed"),
    (f"cd app && {UT}; git stash pop; cd app && {UT}", RED + GREEN, "Verified: unittest, 3 passed"),
    (f"{UT}; git stash; {UT}; git stash pop", GREEN + RED, "Verified: unittest, 3 passed"),                         # green as it is now
    (f"{UT}; git stash pop; {UT}", "FAILED (failures=1)\n" + GREEN, "Verified: unittest, 3 passed"),
    (f"{UT}; python3 fix.py; {UT}; git diff", GREEN + RED, "unittest: 1 failed, 2 passed"),                         # the last one is red
    (f"cd a && {UT}; cd ../b && {UT}; git diff", RED + GREEN, "unittest: 1 failed, 5 passed"),                       # two suites
    (f"{UT} tests.a; {UT} tests.b; git diff", RED + GREEN, "unittest: 1 failed, 5 passed"),
    ("python -m pytest -s tests", RED + ".....\n5 passed in 0.1s\n", "Verified: pytest, 5 passed"),                 # a test prints a run
    ("make test", RED + ".....\n5 passed in 0.1s\n", "Verified: tests, 5 passed"),
    (f"pytest tests/a; {UT} tests.b; git diff", "5 passed in 0.1s\n" + RED, "pytest: 1 failed, 2 passed"),
    ("python manage.py test; git diff", RED, "tests: 1 failed, 2 passed")])
def test_the_last_run_of_the_same_tests_counts_and_a_runner_s_own_summary_stands(cmd, out, says):
    assert A._check_line(cmd, cmd, 0, out) == says


def test_a_failed_unittest_is_not_told_as_passed_because_git_diff_ended_well():
    cmd = f"{UT}; git diff"
    assert A._check_line(cmd, cmd, 0, "Ran 3 tests in 0.001s\n\nFAILED (failures=1)\ndiff --git a/x b/x\n") == "unittest: 1 failed, 2 passed"
    long_diff, ids = "+ a line of the change\n" * 40, ["test_x (t.T.test_x)"]                   # only the end of the output is kept
    assert "passed" not in A._check_line(cmd, cmd, 0, long_diff[-600:], ids)
    assert A._check_line(cmd, cmd, 0, long_diff[-600:], ids, set(ids)).endswith("(1 failure was there before this change)")
    assert A._check_line(cmd, cmd, 0, "Ran 3 tests in 0.001s\n\nOK\ndiff --git a/x b/x\n") == "Verified: unittest, 3 passed"
    assert A._check_line(f"{cmd} | tail", cmd, 0, "Ran 3 tests in 0.1s\n\nOK\n") == "Verified: unittest, 3 passed"


# 4.1-h1: "change it in the model, the slides and the memo", and the model is a workbook this chat made

EVERYWHERE = "boss says staff has to be +6% a year, like 2025. change it in the model, the slides and the memo"


def _asked_now(folder, tmp_path, name="Corvane model.xlsx", undo=False):
    """The note under a change of the workbook in the second turn; the first turn wrote `name`."""
    for n in ("Corvane model.xlsx", "Bank accounts.xlsx"):
        if n != name:
            (folder / n).write_text("brought")
    a = A.Agent(str(folder), profile="work", emit=lambda e: None)
    a.checkpoint = cp = Checkpoints(str(folder), tmp_path / "store", mode="journal", shared=tmp_path / "shared")
    cp.begin_turn("build me a 5 year model", 0, 0)
    with cp.tool("exec_command", {"cmd": "python model.py"}):
        (folder / name).write_text("made")
    cp.end_turn()
    if undo:
        cp.revert_to_before(1)
        (folder / name).write_text("the person's own")
    cp.begin_turn(EVERYWHERE, 2, 2)
    a._asked_text, a._user_said = EVERYWHERE, ["build me a 5 year model for corvane", EVERYWHERE]
    a.messages.append({"role": "user", "content": EVERYWHERE})
    path = str(folder / "Corvane model.xlsx")
    with cp.tool("mcp__meshpool-office__edit_office_file", {"path": path}):
        (folder / "Corvane model.xlsx").write_text("6%")
    return a._scope_note("edit_office_file", {"function": {"arguments": json.dumps({"path": path, "operations": []})}})


def test_the_workbook_this_chat_made_is_no_side_job(folder, tmp_path):
    assert _asked_now(folder, tmp_path) == ""


def test_a_workbook_the_person_brought_and_never_asked_to_change_still_is(folder, tmp_path):
    assert "make no more changes" in _asked_now(folder, tmp_path, name="Plan.xlsx")       # changed in this turn only


def test_a_turn_that_was_undone_does_not_make_the_file_the_chats_own(folder, tmp_path):
    assert "make no more changes" in _asked_now(folder, tmp_path, undo=True)


# 4.1-h3: what was undone on a slide lives on in the script that drew it

SCRIPT = "script that made it"


def test_the_model_hears_that_scripts_still_hold_what_was_undone():
    said = API.undo_note({"restored": ["Board.pptx"], "deleted": ["x.csv"]})
    assert "$TMPDIR" in said and "restored file itself" in said
    assert "$TMPDIR" in API.undo_note({"restored": ["Model.xlsx"]})
    for r in ({"restored": ["app.py"]}, {"deleted": ["Board.pptx"]}, {"kept": ["Board.pptx"]}, {}):
        assert "$TMPDIR" not in API.undo_note(r) and API.rewound_note(r) == ""


def _saved_chat(folder, name):
    """A chat on disk: the first message made the file, the second changed it."""
    sid = "c1"
    d = API.SESSIONS / sid
    d.mkdir(parents=True)
    cp = Checkpoints(str(folder), d / "checkpoints", mode="journal")
    msgs, evs = [], []
    for k, text in enumerate(("make it", "put the date on the cover")):
        mi = len(msgs) + 1
        msgs.append({"role": "user", "content": text})
        evs.append({"type": "user", "text": text, "mi": mi})
        cp.begin_turn(text, mi, len(evs) - 1)
        with cp.tool("exec_command", {"cmd": "python deck.py"}):
            (folder / name).write_text(f"try {k}")
        cp.end_turn()
        msgs.append({"role": "assistant", "content": "Done."})
        evs += [{"type": "assistant", "text": "Done."}, {"type": "turn_end"}, {"type": "checkpoint", "turns": cp.turns()[-1:]}]
    SS.write_snapshot(d, {"id": sid, "workdir": str(folder), "title": "t", "created": 1, "updated": 2, "harness": "meshpool-code",
                          "kind": "code", "model": "m", "messages": msgs})
    SS.TranscriptLog(d).rewrite(evs, False)
    API.write_meta(sid, title="t", kind="code", turn_seq=cp.seq)
    return sid


@pytest.mark.parametrize(("name", "told"), [("Board.pptx", True), ("Model.xlsx", True), ("app.py", False)])
def test_try_again_tells_the_model_too(folder, tmp_path, monkeypatch, name, told):
    monkeypatch.setattr(API, "SESSIONS", tmp_path / "sessions")
    monkeypatch.setattr(API, "LIVE", {})
    sid = _saved_chat(folder, name)
    CR.rewind(sid, 3, files=True)
    note = str(API.read_meta(sid).get("undo_note") or "")
    assert (folder / name).read_text() == "try 0"
    assert ("$TMPDIR" in note and name in note and "no longer in this chat" in note) if told else note == ""


def test_the_deck_note_names_no_script_after_an_undo(folder, tmp_path, monkeypatch):
    m = Model(monkeypatch, ["Done."] * 9)
    a, _ = agent(folder)
    a.checkpoint = cp = Checkpoints(str(folder), tmp_path / "store", mode="journal", shared=tmp_path / "shared")
    deck = folder / "Board.pptx"

    def turn(n, *titles):
        cp.begin_turn(f"turn {n}", n, n)
        with cp.tool("exec_command", {"cmd": "python deck.py"}):
            make_deck(deck, list(titles))
        cp.end_turn()

    def told():
        a.send("on the last slide add a row for tax")
        return [text_of(x) for x in m.bodies[-1]["messages"] if x.get("role") == "user"][-1]
    turn(1, "Plan", "Staff")
    turn(2, "Plan", "The plan pays for itself")
    assert SCRIPT in told()
    cp.revert_to_before(2)
    now = told()
    assert "2. Staff" in now and SCRIPT not in now and "- edit_office_file (many steps in one call)" in now
    assert SCRIPT not in told()                                  # the message after it too, while the file stands so
    turn(3, "Plan", "Staff and tax")
    assert SCRIPT in told()
    assert DS.MADE.count(DS.SCRIPT) == 1                         # note() takes this line out of MADE


# 4.1-h8: an answer to another message is no earlier answer to this one

def test_undo_takes_the_kept_answers_of_the_messages_it_took(env):
    proj = env / "proj"
    proj.mkdir()
    s = _session(proj, [f"answer {k}" for k in range(12)])
    try:
        with API.LOCK:
            API.LIVE[s.id] = s
        _say(s, "one")
        for _ in range(3):                                       # each Undo leaves the checkpoint's number one further ahead
            _say(s, "two")
            API.session_action(s.id, "revert", {"turn": s.cp.turns()[-1]["n"]})
        _say(s, "two")
        _say(s, "put the board date on the cover")
        n = s.cp.turns()[-1]["n"]
        assert n > 3
        API.thread_action(s.id, {"action": "keep_version", "turn": 3, "text": "The date is there.", "ask": "put the board date on the cover"})
        assert s.view(0)["versions"] == {"3": ["The date is there."]}
        API.session_action(s.id, "revert", {"turn": n - 1})      # back to before "two": message 3 is gone too
        assert s.view(0)["versions"] == {}
        API.thread_action(s.id, {"action": "keep_version", "turn": 1, "text": "Kept.", "ask": "one"})
        _say(s, "two again")
        API.session_action(s.id, "revert", {"turn": s.cp.turns()[-1]["n"]})
        assert s.view(0)["versions"] == {"1": ["Kept."]}         # an earlier message keeps its own
        API.write_meta(s.id, versions={"1": ["whose?"]}, versions_ask={})
        assert s.view(0)["versions"] == {}                       # from an older version: nobody knows whose it is
        for text in ("First.", "Second."):
            API.thread_action(s.id, {"action": "keep_version", "turn": 1, "text": text, "ask": "one"})
        assert s.view(0)["versions"] == {"1": ["First.", "Second."]}
    finally:
        with API.LOCK:
            API.LIVE.pop(s.id, None)
        s.close()


@pytest.mark.parametrize("live", [True, False])
def test_going_back_to_a_message_drops_the_kept_answers_of_those_after_it(env, live):
    """Message 1 was edited into another task, "go on" was written again, and the first task's answer stood under it."""
    proj = env / "proj"
    proj.mkdir()
    s = _session(proj, [f"answer {k}" for k in range(8)])
    with API.LOCK:
        API.LIVE[s.id] = s
    try:
        for text in ("plan for the shop", "go on", "shorter"):
            _say(s, text)
        for n, ask in enumerate(("plan for the shop", "go on", "shorter"), 1):
            API.thread_action(s.id, {"action": "keep_version", "turn": n, "text": f"Kept {n}.", "ask": ask})
        at = [e["i"] for e in s.events if e.get("type") == "user"]
        mi = [CR.message_for_event(s, i) for i in at]
        if not live:
            s.close()
            with API.LOCK:
                API.LIVE.pop(s.id, None)

        def back(n):
            if live:
                s.rewind(at[n - 1])
            else:
                CR.rewind(s.id, mi[n - 1])
            return API._versions(API.read_meta(s.id))["versions"]
        assert back(2) == {"1": ["Kept 1."], "2": ["Kept 2."]}           # Try again on 2: its earlier answers stay
        assert back(1) == {"1": ["Kept 1."]}
    finally:
        with API.LOCK:
            API.LIVE.pop(s.id, None)
        s.close()


@pytest.mark.parametrize(("asked", "pager"), [("only the model", "2/2"), ("put the date on the cover", None)])
def test_the_page_shows_an_earlier_answer_only_under_its_own_message(page, asked, pager):  # noqa: F811
    _fake_chat(page)
    page.evaluate("""asked => { S.cur.view = Object.assign(S.cur.view || {}, {versions: {1: ['The date is there.']}, versions_ask: {1: asked}}); S.cur.ready = true;
        applyEv({type: 'user', text: 'only the model', i: 0}); applyEv({type: 'assistant', text: 'Capex is 4,500.', i: 1});
        applyEv({type: 'turn_end', i: 2}); }""", asked)
    page.wait_for_selector(".racts010 [data-ra=copy]")
    assert page.evaluate("() => document.querySelector('.ver010 .vn')?.textContent ?? null") == pager
