"""The check-in after ten minutes without an answer (agent/check_in.py), with a moved clock: when the card comes and when never, what it says is
in the way, and what each choice does when the model or the step does not end."""
import os
import re
import shutil
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from meshpool_harness import config as C
from meshpool_harness.agent import check_in as CI
from meshpool_harness.agent import core
from meshpool_harness.agent.core import Agent
from test_stop_hangs_up import serve  # noqa: F401
from test_stop_now import _call, _said  # noqa: F401
from test_ws09_turns import A, idle, mk, wait_for  # noqa: F401

LONG = "In plan.xlsx change cell B4 to 120. " + "Here is what the finance team wrote about it last week, for you to know. " * 8


@pytest.fixture
def turn(tmp_path, monkeypatch):
    """turn(ask): a turn that has just begun, on a clock that moves only with .work(minutes)."""
    from openpyxl import Workbook
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    clock = SimpleNamespace(now=time.time() + 5)
    monkeypatch.setattr(CI, "time", SimpleNamespace(time=lambda: clock.now))
    folder = tmp_path / "Falcon Foods"
    folder.mkdir()
    Workbook().save(folder / "plan.xlsx")
    evs = []

    def begin(ask, **state):
        a = Agent(str(folder), mode="auto", emit=evs.append)
        a.interactive, a._asked_text = lambda: True, ask
        for k, v in state.items():
            setattr(a, k, v)
        w = a.check_in = CI.Watch(a)
        w.folder, w.evs, w.clock, w.steps_n = folder, evs, clock, 0

        def work(minutes, every=15):
            end = clock.now + minutes * 60
            while clock.now < end:
                clock.now += every
                w.look()
        w.work = work

        def step(name="bash", summary="ls", ok=True):
            w.steps_n += 1
            a.emit({"type": "tool_start", "id": f"c{w.steps_n}", "name": name, "summary": summary})
            if ok is not None:
                a.emit({"type": "tool_end", "id": f"c{w.steps_n}", "name": name, "ok": ok})
        w.step = step
        w.cards_said = lambda: [e for e in evs if e.get("type") == "checkin"]
        return w
    return begin


# ---- when -------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("ask", [
    "In plan.xlsx change cell B4 to 120", "chnage B4 in plan.xlsx to 120", "عدّل الخلية B4 في plan.xlsx إلى 120", "Ändere Zelle B4 in plan.xlsx auf 120",
    LONG, "What does plan.xlsx say about 2026?", "Que dit plan.xlsx sur 2026 ?", "Make a deck from plan.xlsx", "أنشئ عرضا من plan.xlsx",
    "Compare plan.xlsx with the budget in budget.xlsx and forecast.xlsx", "Fix the bug where the plan.xlsx export crashes", "Write a memo on the Q3 results",
    "Make one slide on Q3 revenue", "Can you draft the letter to the bank?", "Build a landing page", "Continue", ""])
def test_the_card_comes_once_at_ten_minutes(turn, ask):
    w = turn(ask)
    w.step()
    w.work(9.7)
    assert not w.cards_said()
    w.work(0.5)
    card, = w.cards_said()
    assert card["mins"] == 10 and card["tried"] and "file" not in card
    w.work(300)                                          # nobody answers: the work goes on, and no second card comes
    assert len(w.cards_said()) == 1 and not w.agent._stop


def test_an_answer_or_more_to_do_begins_the_ten_minutes_again(turn):
    w = turn("Write a memo on the Q3 results")
    for ev in ({"type": "assistant", "text": "Here is the memo.", "has_tools": False}, {"type": "user", "steer": True, "text": "Shorter"}):
        w.work(9)
        w.agent.emit(ev)
    w.work(9)
    assert not w.cards_said()
    w.work(1.5)
    assert len(w.cards_said()) == 1


def test_a_line_beside_a_step_is_no_answer(turn):
    """"Let me check the cell once more" with every step: that is what the chat of 2 hours 44 minutes looked like."""
    w = turn("In plan.xlsx change cell B4 to 120")
    for _ in range(11):
        w.agent.emit({"type": "assistant", "text": "Let me check the cell once more.", "has_tools": True})
        w.step()
        w.work(1)
    assert len(w.cards_said()) == 1


@pytest.mark.parametrize("state", [{"goal_active": True}, {"plan": True}, {"_delegate_depth": 1}, {"_is_grader": True}, {"headless": True},
                                   {"reports_to_agent": True}, {"interactive": lambda: False}], ids=lambda s: next(iter(s)))
def test_no_card_where_nobody_would_answer_it(turn, state):
    w = turn("In plan.xlsx change cell B4 to 120", **state)
    w.work(200)
    assert not w.cards_said()


@pytest.mark.parametrize("state", [{"_awaiting_user": True}, {"_question": {"id": "q"}}, {"_rate_at": (0, 0, "busy")}], ids=lambda s: next(iter(s)))
def test_waiting_for_the_person_or_for_a_busy_service_is_not_work(turn, state):
    w = turn("In plan.xlsx change cell B4 to 120")
    w.work(5)
    for k, v in state.items():
        setattr(w.agent, k, v)
    w.work(90)
    assert not w.cards_said()
    for k in state:
        setattr(w.agent, k, None)
    w.work(4.5)
    assert not w.cards_said()                            # nor did that time count
    w.work(1)
    assert len(w.cards_said()) == 1


def test_an_outage_has_its_own_line(turn):
    w = turn("In plan.xlsx change cell B4 to 120")
    w.agent.emit({"type": "status", "text": "Can't reach it.", "down": True})
    w.work(60)
    assert not w.cards_said()
    w.agent.emit({"type": "status", "text": "Back.", "down": False})
    w.work(11)
    assert len(w.cards_said()) == 1


def test_a_computer_that_slept_did_not_work(turn):
    w = turn("In plan.xlsx change cell B4 to 120")
    w.work(5)
    w.clock.now += 8 * 3600
    w.work(4)
    assert not w.cards_said()
    w.work(2)
    assert len(w.cards_said()) == 1


def _made(w, name, data=None):
    """A file of this turn: a sound workbook, or these bytes."""
    from openpyxl import Workbook
    p = w.folder / name
    p.parent.mkdir(exist_ok=True)
    if data is None:
        b = Workbook()
        b.active["A1"] = name
        b.save(p)
    else:
        p.write_bytes(data)
    os.utime(p, (w.clock.now + 60, w.clock.now + 60))
    return p


@pytest.mark.parametrize("name, data", [("plan.xlsx", None), ("plan v2.xlsx", None), ("outputs/plan.pdf", b"%PDF-1.4"), ("chart.png", b"png")])
def test_a_file_that_is_saved_is_named(turn, name, data):
    w = turn("In plan.xlsx change cell B4 to 120")
    w.look()
    _made(w, name, data)
    w.work(200)
    card, = w.cards_said()
    assert (card["file"], card["path"], card["blocked"]) == (Path(name).name, name, "") and not w.agent._stop


def test_of_several_files_the_one_a_person_would_open_is_named(turn):
    w = turn("Make a workbook of the rows in plan.xlsx")
    w.look()
    for name, data in (("Rows.xlsx", None), ("_recalc.xlsx", None), ("Rows.pdf", b"%PDF-1.4"), ("page 1.png", b"png")):
        _made(w, name, data)
    assert w._saved().endswith("Rows.xlsx")
    _made(w, "plan.xlsx")
    assert w._saved().endswith("plan.xlsx")              # the request names it


@pytest.mark.parametrize("name", ["plan backup.xlsx", "rows.docx", "fix.py", "~$plan.xlsx", ".hidden.xlsx"])
def test_a_copy_a_broken_file_or_a_script_is_not_said_to_be_there(turn, name):
    w = turn("In plan.xlsx change cell B4 to 120")
    w.look()
    _made(w, name, (w.folder / "plan.xlsx").read_bytes() if "backup" in name else b"x")
    w.work(11)
    card, = w.cards_said()
    assert "file" not in card


@pytest.mark.parametrize("ok", [True, False, None], ids=["worked", "failed", "still runs"])
@pytest.mark.parametrize("step", [("bash", "python3 fill.py"), ("bash", "python3 -c \"wb.save('dist/rent.xlsx')\""), ("write_file", "../notes/one.md"),
                                  ("mcp__drive__put_file", "rent.xlsx")], ids=["a script", "a script that says so", "write_file", "a connector"])
def test_the_card_never_says_that_no_file_has_changed(turn, step, ok):
    """A step can save where nobody looks, or save and then fail, so that no changed file was found is no proof that there is none."""
    w = turn("Correct the rent")
    w.look()
    w.step(*step, ok=ok)
    w.work(4 if ok is None else 0)
    w.work(11 - w.total / 60)
    card, = w.cards_said()
    assert not {"none", "file"} & set(card) and card["blocked"] == ("The current step has been running for 10 min." if ok is None else "")


@pytest.mark.parametrize("place", ["dist", ".drafts", "../another folder", ""])
def test_a_file_is_called_missing_only_when_it_is(turn, place):
    """It is in dist, a step failed on it, and the card said: There is no rent.xlsx in this chat's folder."""
    w = turn("In rent.xlsx change cell B4 to 120")
    w.agent.ws.extra_roots = [w.folder.parent / "another folder"]
    w.agent.ws.extra_roots[0].mkdir()
    if place:
        (w.folder / place).mkdir(parents=True, exist_ok=True)
        _made(w, f"{place}/rent.xlsx", b"x")
        os.utime(w.folder / place / "rent.xlsx", (1e9, 1e9))
    w.step("bash", "python3 fill.py rent.xlsx", False)
    w.work(11)
    card, = w.cards_said()
    assert card["blocked"] == ("" if place else "There is no rent.xlsx in this chat's folder.")


def _two(w):
    """Archive/plan.xlsx, which is open in Excel, and Work/plan.xlsx."""
    from openpyxl import Workbook
    (w.folder / "plan.xlsx").unlink()
    for place in ("Archive", "Work"):
        (w.folder / place).mkdir()
        b = Workbook()
        b.active["A1"] = place
        b.save(w.folder / place / "plan.xlsx")
    (w.folder / "Archive" / "~$plan.xlsx").write_bytes(b"x" * 165)
    w.step("bash", "python3 fix.py plan.xlsx", False)


@pytest.mark.parametrize("ask, said", [("In Work/plan.xlsx change B4 to 120", ""), ("In Work\\plan.xlsx change B4 to 120", ""), ("عدّل الخلية B4 في Work/plan.xlsx", ""),
                                       ("In plan.xlsx change B4 to 120", ""), ("In Sales/plan.xlsx change B4", ""), ("Copy B2 of Archive/plan.xlsx into plan.xlsx", ""),
                                       ("In Archive/plan.xlsx change B4 to 120", "open in another program"), ("In ./archive/Plan.xlsx change B4", "open in another program")])
def test_of_two_files_with_one_name_the_one_that_is_asked_for_is_in_the_way(turn, ask, said):
    w = turn(ask)
    _two(w)
    assert (said in _card(w)["blocked"]) if said else not _card(w)["blocked"]


@pytest.mark.parametrize("ask", ["Check the rent in Work/plan.xlsx", "Check the rent in plan.xlsx", "Check the rent"])
@pytest.mark.parametrize("how", ["copied", "the other one copied", "saved again", "changed"])
def test_a_copy_has_changes_in_it_only_when_it_differs(turn, ask, how):
    from openpyxl import load_workbook
    w = turn(ask)
    _two(w)
    w.look()
    own = w.folder.parent / "scratch"
    own.mkdir()
    w.agent.ws.__dict__["_scratch_dir"] = str(own)
    shutil.copyfile(w.folder / ("Archive" if "other" in how else "Work") / "plan.xlsx", own / "plan.xlsx")
    if how in ("saved again", "changed"):
        b = load_workbook(own / "plan.xlsx")
        if how == "changed":
            b.active["A1"] = "120"
        b.save(own / "plan.xlsx")
    os.utime(own / "plan.xlsx", (w.clock.now + 60, w.clock.now + 60))
    assert w._copy() == (own / "plan.xlsx" if how == "changed" else None)


def test_a_file_in_a_linked_folder_is_not_called_missing(turn):
    w = turn("In rent.xlsx change cell B4 to 120")
    there = w.folder.parent / "shared drive"
    there.mkdir()
    (there / "rent.xlsx").write_bytes(b"x")
    (w.folder / "drive").symlink_to(there, target_is_directory=True)
    w.step("bash", "python3 fill.py drive/rent.xlsx", False)
    w.work(11)
    card, = w.cards_said()
    assert card["blocked"] == ""


@pytest.mark.parametrize("ask", ["Correct the rent in dist: it is 120", "Corrige le loyer dans dist : 120", "صحح الإيجار في المجلد dist: القيمة 120"], ids=["en", "fr", "ar"])
def test_nor_does_the_answer_that_meshpool_gives_itself(turn, ask):
    w = turn(ask)
    w.look()
    (w.folder / "dist").mkdir()
    _made(w, "dist/rent.xlsx", b"x")
    said = w.no_words()
    assert not re.search(r"no file|was changed|لم يتغير", said) and re.search("[\u0600-\u06ff]" if "صحح" in ask else "Send the request again", said)


def test_an_old_picture_in_the_folder_is_not_of_this_turn(turn):
    """The files at the start were noted without the pictures, so a logo of last year counted as the change."""
    w = turn("In plan.xlsx change cell B4 to 120")
    (w.folder / "logo.png").write_bytes(b"png")
    os.utime(w.folder / "logo.png", (1e9, 1e9))
    w.work(11)
    card, = w.cards_said()
    assert "file" not in card


def test_a_file_that_a_command_saved_on_the_desktop_counts(turn, tmp_path):
    w = turn("Change cell B4 in plan.xlsx to 120 and save it on my Desktop")
    desk = tmp_path / "home" / "Desktop"
    desk.mkdir(parents=True)
    w.look()
    w.step("bash", f"python3 -c \"wb.save('{desk}/plan.xlsx')\"")
    shutil.copyfile(w.folder / "plan.xlsx", desk / "plan.xlsx")
    with open(desk / "plan.xlsx", "ab") as fh:
        fh.write(b"x")
    os.utime(desk / "plan.xlsx", (w.clock.now + 60, w.clock.now + 60))
    w.work(60)
    card, = w.cards_said()
    assert card["file"] == "plan.xlsx" and "path" not in card            # said, and no button that opens nothing


def test_no_card_while_it_still_opens_the_persons_files(turn):
    """The request says nothing of their number; the steps do."""
    w = turn("Add the missing amounts to plan.xlsx")
    for n in range(20):
        (w.folder / f"statement {n}.pdf").write_bytes(b"%PDF-")
        os.utime(w.folder / f"statement {n}.pdf", (1e9, 1e9))
    w.look()
    for n in range(18):
        w.step("bash", f"pdftotext 'statement {n}.pdf' -")
        w.work(3)
    assert not w.cards_said()                            # 54 min; after an hour without a word it comes all the same
    for _ in range(9):                                   # and the same ones again is no new ground
        w.step("bash", "pdftotext 'statement 3.pdf' -")
        w.work(1)
    assert len(w.cards_said()) == 1


def test_a_file_outside_the_folder_that_was_changed_counts(turn, tmp_path):
    other = tmp_path / "Desk" / "budget.xlsx"
    other.parent.mkdir()
    w = turn(f"In {other} change cell B4 to 120")
    shutil.copyfile(w.folder / "plan.xlsx", other)
    w.look()
    with open(other, "ab") as fh:
        fh.write(b"x")
    os.utime(other, (w.clock.now + 60, w.clock.now + 60))
    w.work(30)
    assert [c["file"] for c in w.cards_said()] == ["budget.xlsx"]


def test_the_folder_is_walked_only_when_the_card_is_due(turn, monkeypatch):
    walks = []
    monkeypatch.setattr(CI, "changed", lambda *a, **k: walks.append(a) or [])
    w = turn("In plan.xlsx change cell B4 to 120")
    w.work(9)
    assert not walks
    w.work(60)
    assert 1 <= len(walks) <= 2                          # at the first look, and for the card


# ---- what is in the way -----------------------------------------------------------------------------------------------------
def _card(w):
    w.work(11 - w.total / 60)
    return w.cards_said()[-1]


@pytest.mark.parametrize("lock", ["~$plan.xlsx", ".~lock.plan.xlsx#"])
def test_a_file_open_in_another_program_is_named_with_what_to_do(turn, lock):
    w = turn("In plan.xlsx change cell B4 to 120")
    (w.folder / lock).write_text("x")
    w.step("edit_workbook", "plan.xlsx", ok=False)
    said = _card(w)["blocked"]
    assert "plan.xlsx" in said and "open in another program" in said and "Close it" in said


def test_a_file_that_is_only_in_the_cloud(turn, monkeypatch):
    w = turn("In plan.xlsx change cell B4 to 120")
    w.look()
    real = os.stat
    for flags in ({"st_file_attributes": 0x400000}, {"st_file_attributes": 0x1000}, {"st_flags": 0x40000000}):
        st = SimpleNamespace(st_mtime=0, st_mode=real(w.folder / "plan.xlsx").st_mode, **flags)
        monkeypatch.setattr(CI.os, "stat", lambda p, *a, st=st, **k: st if str(p).endswith("plan.xlsx") else real(p, *a, **k))
        assert "only in the cloud" in w.blocked() and "Open it once" in w.blocked()
    monkeypatch.undo()


def test_a_file_that_icloud_has_put_away(turn):
    w = turn("In plan.xlsx change cell B4 to 120")
    (w.folder / "plan.xlsx").rename(w.folder / ".plan.xlsx.icloud")
    assert "only in the cloud" in _card(w)["blocked"]


@pytest.mark.parametrize("ask,name", [("In budget.xlsx change cell B4 to 120", "budget.xlsx"), ("عدّل الخلية B4 في budget.xlsx", "budget.xlsx")])
def test_a_file_that_is_not_there(turn, ask, name):
    w = turn(ask)
    w.step("read_file", name, ok=False)
    assert f"no {name} in this chat's folder" in _card(w)["blocked"]


def test_what_did_not_hinder_a_step_is_not_in_the_way(turn):
    """The workbook a deck is made from is open in Excel, and the new deck isn't there yet: neither is in the way."""
    w = turn("Make Q3.pptx from plan.xlsx")
    (w.folder / "~$plan.xlsx").write_text("x")
    w.step("read_file", "plan.xlsx")
    assert _card(w)["blocked"] == ""


@pytest.mark.parametrize("ask,name", [("In Plan.xlsx change cell B4 to 120", "plan.xlsx"), ("In Q3 plan.xlsx change cell B4", "Q3 plan.xlsx"),
                                      ("Change cell B4 in the workbook plan.xlsx to 120", "plan.xlsx")])
def test_a_file_that_is_there_is_found_however_it_is_written(turn, ask, name):
    w = turn(ask)
    w.look()
    (w.folder / "plan.xlsx").rename(w.folder / name)
    assert w._target()[1] == w.folder / name, w._target()
    assert "There is no" not in _card(w)["blocked"]


def test_a_drive_that_does_not_answer_is_said_and_does_not_hold_the_watch(turn, monkeypatch):
    monkeypatch.setattr(CI, "DISK_S", 0.3)
    hung = threading.Event()
    monkeypatch.setattr(CI, "_walk", lambda *a: hung.wait(60) and [] or [])
    w = turn("In plan.xlsx change cell B4 to 120")
    t0 = time.time()
    assert "folder does not answer" in _card(w)["blocked"] and time.time() - t0 < 5
    hung.set()


def test_a_step_that_runs_and_a_model_that_does_not_answer(turn):
    w = turn("In plan.xlsx change cell B4 to 120")
    w.step(ok=None)
    assert re.search(r"step has been running for 1[01] min", _card(w)["blocked"])
    q = turn("In plan.xlsx change cell B4 to 120")
    q.step()
    q.agent.model_req_at = q.clock.now
    assert re.search(r"model has not answered for 1[01] min", _card(q)["blocked"])


def test_a_follow_up_without_a_name_gets_its_card_and_its_file_is_named(turn):
    w = turn("Good. Now make B5 130 too")
    w.look()
    _made(w, "plan.xlsx")
    w.work(11)
    assert [c["file"] for c in w.cards_said()] == ["plan.xlsx"]


# ---- one file saved again and again ---------------------------------------------------------------------------------------------
def test_the_person_is_told_of_many_saves_and_decides(turn):
    w = turn("Build a deck on Q3 revenue")
    deck = w.folder / "outputs" / "Q3 revenue.pptx"
    for _ in range(29):
        w.saved(deck)
    assert not w.cards_said()
    w.saved(deck)
    card, = w.cards_said()
    assert (card["saves"], card["file"], card["path"], card["blocked"]) == (30, "Q3 revenue.pptx", "outputs/Q3 revenue.pptx", "")
    for _ in range(59):
        w.saved(deck)
    w.choose(card["id"], "keep")
    assert len(w.cards_said()) == 1
    w.saved(deck)
    assert w.cards_said()[1]["saves"] == 90 and not w.agent._stop


@pytest.mark.parametrize("name", ["Letter {}.docx", "Letter ({}).docx", "Letter v{}.docx", "{}/Letter.docx"])
def test_seventy_letters_are_seventy_files(turn, name):
    w = turn("Write a letter to each of the 70 suppliers")
    for n in range(70):
        w.saved(w.folder / name.format(n))
    assert not w.cards_said()


def test_where_nobody_can_press_it_stands_in_the_record(turn):
    w = turn("Build a deck on Q3 revenue", headless=True)
    for _ in range(40):
        w.saved("Q3 revenue.pptx")
    assert not w.cards_said()
    assert [e["text"] for e in w.evs if e.get("type") == "status"] == [
        "Q3 revenue.pptx is saved. It has been saved 30 times so far, and the work goes on."]


@pytest.mark.parametrize("lang, said, not_said", [("en", "memo.docx is saved.", "open"), ("ar", "حُفظ الملف memo.docx.", "فتح")])
@pytest.mark.parametrize("saves", [0, 30], ids=["ten minutes", "thirty saves"])
def test_a_file_that_word_may_not_open_is_only_called_saved(turn, monkeypatch, lang, said, not_said, saves):
    """A tag left open in the document: it is a zip, and LibreOffice refuses to load it. The line said that it can be opened."""
    import zipfile
    monkeypatch.setattr(C, "ui_lang", lambda: lang)
    w = turn("Correct the rent in memo.docx", headless=True)
    w.look()
    p = _made(w, "memo.docx", b"")
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("word/document.xml", "<w:document><w:body><w:p></w:body></w:document>")
    os.utime(p, (w.clock.now + 60, w.clock.now + 60))
    for _ in range(saves):
        w.saved(p)
    w.work(11)
    line, = _record(w)
    assert line.startswith(said) and not_said not in line


NOBODY = pytest.mark.parametrize("state", [{"headless": True}, {"interactive": lambda: False}], ids=["headless", "scheduled"])


def _record(w):
    assert not w.cards_said() and not w.agent._stop
    return [e["text"] for e in w.evs if e.get("type") == "status"]


@NOBODY
def test_ten_minutes_with_nobody_there_are_one_line_in_the_record(turn, state):
    """A slide was looked at in ever new ways for the whole night, and the record of the run said nothing."""
    w = turn("Correct the rent in plan.xlsx", **state)
    for ok in (True, False, False):
        w.step("bash", "python3 fix.py", ok)
    w.work(9.7)
    assert not _record(w)
    w.work(300)
    assert _record(w) == ["10 min of work so far, and it goes on. Commands run: 3 (failed: 2). The last 2 steps all failed."]


def test_the_line_names_the_file_that_is_saved(turn):
    w = turn("Correct the rent in plan.xlsx", headless=True)
    w.look()
    _made(w, "plan.xlsx")
    w.work(60)
    assert _record(w) == ["plan.xlsx is saved. The work goes on, 10 min so far. No step has begun yet."]


@NOBODY
def test_one_file_looked_at_thirty_times_with_nobody_there_is_one_line_in_the_record(turn, state):
    w = turn("Make slide 3 of deck.pptx lighter", **state)
    for n in range(1, 151):
        w.looked_at("deck.pptx", n)
    w.work(60)                                           # one line, not one for each reason
    assert _record(w) == ["deck.pptx has been looked at 30 times so far, and the work goes on."]


def test_with_somebody_there_the_card_is_all(turn):
    w = turn("Make slide 3 of deck.pptx lighter")
    for n in range(1, 151):
        w.looked_at("deck.pptx", n)
    assert not _record(w)


@pytest.mark.parametrize("state", [{"goal_active": True}, {"plan": True}, {"_delegate_depth": 1}, {"_is_grader": True}, {"reports_to_agent": True}],
                         ids=lambda s: next(iter(s)))
def test_a_goal_or_a_helper_has_lines_of_its_own(turn, state):
    w = turn("Correct the rent in plan.xlsx", headless=True, **state)
    w.looked_at("deck.pptx", 30)
    w.work(200)
    assert not _record(w)


def test_the_line_is_in_the_language_of_the_app(turn, monkeypatch):
    monkeypatch.setattr(C, "ui_lang", lambda: "ar")
    w = turn("صحح الإيجار", headless=True)
    w.step("bash", "python3 fix.py")
    w.work(11)
    said, = _record(w)
    assert not re.search("[A-Za-z{]", said) and "10" in said


def test_what_was_tried_is_counted_from_the_steps(turn):
    w = turn("In plan.xlsx change cell B4 to 120")
    for ok in (True, False, False):
        w.step("bash", "python3 -c \"wb.save('plan.xlsx')\"", ok)
    w.step("bash", "ls -la")
    w.step("web_search", "xlsx format")
    w.step("read_file", "plan.xlsx")
    card = _card(w)
    assert card["tried"] == ["Tries to change or save a file: 3 (failed: 2)", "Files opened, listed or searched: 2",
                             "Pages read or searched on the web: 1"]
    assert card["blocked"] == ""
    f = turn("In plan.xlsx change cell B4 to 120")
    for ok in (True, False, False, False):
        f.step("bash", "python3 fix.py", ok)
    assert _card(f)["blocked"] == "The last 3 steps all failed."
    n = turn("In plan.xlsx change cell B4 to 120")
    assert _card(n)["tried"] == ["No step has begun yet"]


def test_in_arabic(turn, monkeypatch):
    monkeypatch.setenv("MH_TEST_UI_LANG", "ar")
    w = turn("عدّل الخلية B4 في plan.xlsx")
    (w.folder / "~$plan.xlsx").write_text("x")
    w.step(ok=False)
    card = _card(w)
    assert "\u2068plan.xlsx\u2069" in card["blocked"] and all(re.search("[\u0600-\u06ff]", x) for x in [*card["tried"], card["blocked"]])


# ---- the choices ------------------------------------------------------------------------------------------------------------
def _calls(f) -> int:
    """How many calls f makes, C ones too: the same number on every computer."""
    import sys
    n = [0]
    sys.setprofile(lambda *_: n.__setitem__(0, n[0] + 1))
    try:
        f()
    finally:
        sys.setprofile(None)
    return n[0]


def test_a_look_in_a_large_folder_costs_next_to_nothing(turn):
    """Every 15 s each file opened was compared with each file of the folder: 10 s of work a look with 50,000 files."""
    w = turn("Put the totals of the invoices into plan.xlsx")
    w.were = {f"{w.folder}/Q3 Invoice {i:05d}.pdf": (1, 1) for i in range(2000)}
    for i in range(0, 2000, 10):
        w._names(f"pdftotext 'Q3 Invoice {i:05d}.pdf' -", "look")
    assert _calls(w._opened) < 20 * 2200                                             # one pass over the folder, and one over what was opened
    assert _calls(w._opened) < 50                                                    # nothing new was opened: nothing to do
    first = w._opened()
    w.clock.now += 60
    w._names("pdftotext 'Invoice 00001.pdf' -", "look")
    w._names("cat notes.md 'plan.xlsx'", "look")
    assert _calls(w._opened) < 100 and w._opened() == first + 60                     # a new one is found, also by the last words of its name
    w.clock.now += 60
    w._names("pdftotext 'Invoice 00001.pdf' 'Someone else.pdf' plan.xlsx", "look")
    assert w._opened() == first + 60                                                 # again, not theirs, and the one that is asked for


def test_keep_going_is_twenty_more_minutes_each_time(turn):
    w = turn("In plan.xlsx change cell B4 to 120")
    w.work(11)
    for n in (2, 3):
        w.choose(w.open, "keep")
        w.work(19)
        assert len(w.cards_said()) == n - 1
        w.work(2)
        assert len(w.cards_said()) == n
    assert not w.agent._stop


def test_only_the_open_card_takes_an_answer(turn):
    w = turn("In plan.xlsx change cell B4 to 120")
    for card in ("", "ci-00000000"):
        with pytest.raises(ValueError):
            w.choose(card, "have")
    card = _card(w)["id"]
    with pytest.raises(ValueError):
        w.choose(card, "delete")
    w.choose(card, "keep")
    for choice in ("have", "stop", "keep"):
        with pytest.raises(ValueError, match="no longer"):
            w.choose(card, choice)
    with pytest.raises(ValueError, match="no longer"):
        CI.NONE.choose(card, "have")
    assert not w.agent._stop


# ---- "Give me what you have", with a real chat --------------------------------------------------------------------------------
@pytest.fixture
def chat(A, serve, monkeypatch):  # noqa: F811
    """chat(script): a chat whose card comes after two seconds."""
    monkeypatch.setenv("MH_STALL_S", "2")
    monkeypatch.setattr(CI, "AFTER_S", 2.0)
    from openpyxl import Workbook
    Workbook().save(Path(A.PROJ) / "plan.xlsx")

    def open_(script, ask="In plan.xlsx change cell B4 to 120"):
        srv = serve(script)
        C.write({"MESHPOOL_API_KEY": "mk-123456789", "MESHPOOL_BASE_URL": srv.url, "MH_MODEL": "stand-in"})
        s = mk(A)
        s.set_mode("bypass")
        s.srv, s.proj = srv, Path(A.PROJ)
        A.LIVE[s.id] = s
        s.send(ask)
        wait_for(lambda: _said(s, "checkin"), 20, "the card")
        s.choose = lambda c: A.session_action(s.id, "checkin", {"id": _said(s, "checkin")[-1]["id"], "choice": c})
        return s
    return open_


def _asks_for_the_end(srv, n):
    return "asked for what there is now" in str(srv.asked[n][-1].get("content"))


def _steps(answer, cmd="ls"):
    def script(n, h):
        h.headers_out()
        if _asks_for_the_end(h.server_of, n):
            return answer(h)
        time.sleep(0.2)
        return _call(h, "bash", {"command": f"echo {n}; {cmd}"}, cid=f"c{n}")
    return script


@pytest.fixture(autouse=True)
def _server_of(monkeypatch):
    """A script can look at what its own request asked."""
    import test_stop_hangs_up as H
    real = H._Server.__init__

    def init(self, script, tls=None):
        def with_server(n, h):
            h.server_of = self
            return self.script_of(n, h)
        self.script_of = script
        real(self, with_server, tls)
    monkeypatch.setattr(H._Server, "__init__", init)


def test_the_models_answer_is_the_end_of_the_turn(chat):
    s = chat(_steps(lambda h: (h.say("B4 is still 100. The sheet is protected."), h.end())[-1]))
    more = []
    s._dcf_net = s._file_net = more.append               # what looks for a missing file and goes on by itself
    s.choose("have")
    idle(s, 15)
    assert not more
    assert _said(s, "assistant")[-1]["text"] == "B4 is still 100. The sheet is protected."
    assert not _said(s, "interrupted") and not s.agent._stop and _said(s, "checkin_done")[-1]["choice"] == "have"
    assert "Tools are off" in str(s.srv.asked[-1][-1]["content"]) and s.agent.messages[-1]["role"] == "assistant"
    n = len(s.events)
    s.srv.script_of = lambda i, h: (h.headers_out(), h.say("Paris."), h.end())[-1]
    s.send("Capital?")                                   # and the chat goes on as ever
    wait_for(lambda: any(e.get("text") == "Paris." for e in s.events[n:]) and s.state == "idle", 20, "the next answer")


@pytest.mark.parametrize("answer", [lambda h: h.end(), lambda h: _call(h, "bash", {"command": "echo more >> plan.xlsx"}, cid="late")],
                         ids=["nothing", "only another step"])
def test_a_model_that_says_nothing_is_answered_for(chat, answer):
    s = chat(_steps(answer))
    was = (s.proj / "plan.xlsx").read_bytes()
    s.choose("have")
    idle(s, 25)
    assert _said(s, "assistant")[-1]["text"].strip() and (s.proj / "plan.xlsx").read_bytes() == was
    assert not _said(s, "interrupted")


def test_no_answer_in_time_ends_with_a_plain_sentence(chat, monkeypatch):
    monkeypatch.setattr(CI, "ANSWER_S", 2.0)
    s = chat(_steps(lambda h: None))                     # it takes the request, and never says a word
    s.choose("have")
    idle(s, 12)
    assert _said(s, "assistant")[-1]["text"].startswith("The work has ended without a last answer") and not _said(s, "interrupted")


def test_a_step_that_does_not_end_does_not_hold_the_answer(chat, monkeypatch):
    monkeypatch.setattr(CI, "ANSWER_S", 1.0)
    hangs = threading.Event()
    real = core.T.Workspace.read_file if hasattr(core.T.Workspace, "read_file") else None
    if real is None:
        pytest.skip("read_file is not a method here")
    monkeypatch.setattr(core.T.Workspace, "read_file", lambda self, *a, **k: hangs.wait(60) or "")

    def script(n, h):
        h.headers_out()
        return _call(h, "read_file", {"path": "plan.xlsx"}, cid=f"c{n}")
    s = chat(script)
    s.choose("have")
    idle(s, 20)
    hangs.set()
    assert any("without a last answer" in e["text"] for e in _said(s, "assistant"))


def test_stop_during_the_last_answer_stops(chat):
    s = chat(_steps(lambda h: None))
    s.choose("have")
    wait_for(lambda: _asks_for_the_end(s.srv, len(s.srv.asked) - 1), 10, "the last request")
    s.stop()
    idle(s, 10)
    assert _said(s, "interrupted")


COPY = ("python3 -c \"import openpyxl,os; w=openpyxl.load_workbook('plan.xlsx'); w.active['B4']=120; "
        "w.save(os.path.join(os.environ['TMPDIR'],'plan.xlsx'))\"")


def test_a_sound_unfinished_copy_is_offered_and_kept_only_when_asked(chat, A):  # noqa: F811
    import openpyxl
    s = chat(_steps(lambda h: (h.say("The copy has the change."), h.end())[-1], COPY))
    was = (s.proj / "plan.xlsx").read_bytes()
    wait_for(lambda: any(p.stat().st_size > 1000 for p in Path(s.agent.ws.__dict__.get("_scratch_dir") or s.proj / "none").glob("plan.xlsx")), 20, "the copy")
    s.choose("have")
    idle(s, 20)
    offer, = _said(s, "stopped_part")
    assert offer["what"] == "plan.xlsx" and offer["copy"]
    assert (s.proj / "plan.xlsx").read_bytes() == was and not list(s.proj.glob("*draft*"))
    A.session_action(s.id, "stop", {"keep": offer["job"]})
    assert openpyxl.load_workbook(s.proj / "plan (draft).xlsx").active["B4"].value == 120
    assert (s.proj / "plan.xlsx").read_bytes() == was and _said(s, "stopped_part")[-1]["kept"]
    for bad in (offer["job"], "copy-../../x", "copy-00000000"):
        with pytest.raises(ValueError):
            A.session_action(s.id, "stop", {"keep": bad})


@pytest.mark.parametrize("cmd", ["cp plan.xlsx $TMPDIR/plan.xlsx", "printf broken > $TMPDIR/plan.xlsx", "echo x > $TMPDIR/notes.txt"],
                         ids=["the same", "broken", "another kind"])
def test_a_copy_that_is_the_same_or_broken_is_not_offered(chat, cmd):
    s = chat(_steps(lambda h: (h.say("Nothing yet."), h.end())[-1], cmd))
    s.choose("have")
    idle(s, 20)
    assert not _said(s, "stopped_part") and sorted(p.name for p in s.proj.glob("*.xlsx")) == ["plan.xlsx"]


def test_the_view_says_which_card_is_open(chat):
    s = chat(_steps(lambda h: h.end()))
    assert s.view(0)["open"]["checkin"] == _said(s, "checkin")[-1]["id"]
    s.choose("stop")
    idle(s, 10)
    assert s.view(0)["open"]["checkin"] is None and _said(s, "interrupted")
    assert not list(s.proj.glob("*draft*"))


def test_the_terminal_says_it_too():
    import io

    from meshpool_harness.agent import tui
    out = io.StringIO()
    t = tui.Terminal(out=out, width=80)
    t.emit({"type": "checkin", "id": "ci-1", "mins": 10, "tried": ["Commands run: 4 (failed: 2)"],
            "blocked": "plan.xlsx is open in another program (for example Word or Excel). Close it there so that it can be changed."})
    t.emit({"type": "checkin_done", "id": "ci-1", "choice": "keep"})
    said = " ".join(re.sub(r"\x1b\[[0-9;]*m", "", out.getvalue()).split())
    assert "10 min of work so far. The work goes on" in said and "press Ctrl+C to stop it" in said
    assert "Commands run: 4 (failed: 2)" in said and "Close it there" in said and "ci-1" not in said
    out.seek(0), out.truncate()
    t.emit({"type": "checkin", "id": "ci-2", "mins": 10, "file": "plan.xlsx", "path": "plan.xlsx", "tried": ["Commands run: 4"], "blocked": ""})
    assert "plan.xlsx is saved. 10 min so far. The work goes on" in " ".join(re.sub(r"\x1b\[[0-9;]*m", "", out.getvalue()).split())
