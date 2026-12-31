"""The check-in of a small change (agent/check_in.py), with a moved clock: when the card comes and when never, what it says is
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
    "In plan.xlsx change cell B4 to 120", "Fix the typo in plan.xlsx", "chnage B4 in plan.xlsx to 120",
    "Dans plan.xlsx, change la cellule B4 à 120", "عدّل الخلية B4 في plan.xlsx إلى 120", "غيّر العنوان في plan.xlsx",
    "صحح الخطأ الإملائي في plan.xlsx", "Change B4 in plan.xlsx to 120 and don't touch the other cells",
    "عدّل الخلية B4 في plan.xlsx دون تغيير باقي الخلايا"])
def test_the_card_comes_once_at_ten_minutes(turn, ask):
    w = turn(ask)
    w.step()
    w.work(9.7)
    assert not w.cards_said()
    w.work(0.5)
    card, = w.cards_said()
    assert card["mins"] == 10 and card["tried"] and card["blocked"]
    w.work(300)                                          # nobody answers: the work goes on, and no second card comes
    assert len(w.cards_said()) == 1 and not w.agent._stop


@pytest.mark.parametrize("ask", ["Corrige le titre dans plan.xlsx", "Modifie la cellule B4 de plan.xlsx",
                                 "Ändere Zelle B4 in plan.xlsx auf 120"])
def test_in_a_language_whose_verbs_it_does_not_know_a_try_to_change_the_file_settles_it(turn, ask):
    w = turn(ask)
    w.step()
    w.work(12)
    assert not w.cards_said()                            # it may be a question about the file: in doubt, no card
    w.step("bash", "python3 -c \"wb.save('plan.xlsx')\"", ok=False)
    w.work(1)
    assert len(w.cards_said()) == 1


@pytest.mark.parametrize("ask", [
    LONG, "In plan.xlsx change B4\n1. to 120\n2. and B5\n3. and B6\n4. and B7\n5. and B8", "What does plan.xlsx say about 2026?",
    "ماذا يقول plan.xlsx عن 2026؟", "Que dit plan.xlsx sur 2026 ?", "Make a deck from plan.xlsx", "أنشئ عرضا من plan.xlsx",
    "Fais une présentation à partir de plan.xlsx", "Compare plan.xlsx with the budget in budget.xlsx and forecast.xlsx",
    "Fix the bug where the plan.xlsx export crashes", "Résume plan.xlsx", "Read plan.xlsx and tell me what changed since June",
    "Summarise the update in plan.xlsx", "لخص plan.xlsx", "Review plan.xlsx", "Don't change plan.xlsx, just tell me what B4 is",
    "لا تغيّر plan.xlsx، أخبرني فقط بقيمة B4", "Ne change pas plan.xlsx, dis-moi B4", "hello", "Continue", ""])
def test_no_card_for_a_long_brief_a_question_or_other_work(turn, ask):
    w = turn(ask)
    w.step()
    w.work(200)
    assert not w.cards_said()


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


@pytest.mark.parametrize("name, ask", [("plan.xlsx", ""), ("plan v2.xlsx", ""), ("outputs/plan.pdf", " and save it as a PDF as well")])
def test_no_card_once_a_file_has_changed(turn, name, ask):
    w = turn("In plan.xlsx change cell B4 to 120" + ask)
    p = w.folder / name
    p.parent.mkdir(exist_ok=True)
    p.write_bytes(b"x")
    os.utime(p, (w.clock.now + 60, w.clock.now + 60))
    w.work(200)
    assert not w.cards_said()


@pytest.mark.parametrize("name", ["check.pdf", "outputs/plan.pdf", "plan backup.xlsx", "rows.docx"])
def test_a_preview_or_a_backup_beside_the_file_is_not_the_change(turn, name):
    """plan.pdf from a look at the pages stood in the folder, plan.xlsx was as before, and nothing was said for an hour."""
    w = turn("In plan.xlsx change cell B4 to 120")
    w.look()
    p = w.folder / name
    p.parent.mkdir(exist_ok=True)
    shutil.copyfile(w.folder / "plan.xlsx", p) if name.endswith(".xlsx") else p.write_bytes(b"x")
    os.utime(p, (w.clock.now + 60, w.clock.now + 60))
    w.work(11)
    card, = w.cards_said()
    assert card["file"] == "plan.xlsx"


def test_a_file_that_a_command_saved_on_the_desktop_counts(turn, tmp_path):
    w = turn("Change cell B4 in plan.xlsx to 120 and save it on my Desktop")
    desk = tmp_path / "home" / "Desktop"
    desk.mkdir(parents=True)
    w.look()
    w.step("bash", f"python3 -c \"wb.save('{desk}/plan.xlsx')\"")
    (desk / "plan.xlsx").write_bytes(b"x")
    os.utime(desk / "plan.xlsx", (w.clock.now + 60, w.clock.now + 60))
    w.work(60)
    assert not w.cards_said()


def test_no_card_while_it_still_opens_the_persons_files(turn):
    """The request says nothing of their number; the steps do."""
    w = turn("Add the missing amounts to plan.xlsx")
    w.step("bash", "python3 -c \"wb.save('plan.xlsx')\"", ok=False)       # (words that may mean a long job: a try to change the file settles it)
    for n in range(20):
        (w.folder / f"statement {n}.pdf").write_bytes(b"%PDF-")
        os.utime(w.folder / f"statement {n}.pdf", (1e9, 1e9))
    w.look()
    for n in range(20):
        w.step("bash", f"pdftotext 'statement {n}.pdf' -")
        w.work(3)
    assert not w.cards_said()
    for _ in range(9):                                   # and the same ones again is no new ground
        w.step("bash", "pdftotext 'statement 3.pdf' -")
        w.work(1)
    assert len(w.cards_said()) == 1


def test_a_script_it_wrote_is_not_the_change(turn):
    w = turn("In plan.xlsx change cell B4 to 120")
    for name in ("fix.py", "~$plan.xlsx", ".hidden.xlsx"):
        (w.folder / name).write_bytes(b"x")
        os.utime(w.folder / name, (w.clock.now + 60, w.clock.now + 60))
    w.work(11)
    assert len(w.cards_said()) == 1


def test_a_file_outside_the_folder_that_was_changed_counts(turn, tmp_path):
    other = tmp_path / "Desk" / "budget.xlsx"
    other.parent.mkdir()
    other.write_bytes(b"x")
    w = turn(f"In {other} change cell B4 to 120")
    os.utime(other, (w.clock.now + 60, w.clock.now + 60))
    w.work(30)
    assert not w.cards_said()


def test_asking_for_a_new_file_meanwhile_ends_it(turn):
    w = turn("In plan.xlsx change cell B4 to 120")
    w.agent.emit({"type": "user", "steer": True, "text": "Make a deck about it as well"})
    w.work(60)
    assert not w.cards_said()


def test_the_folder_is_not_walked_before_the_ten_minutes_or_for_other_work(turn, monkeypatch):
    walks = []
    monkeypatch.setattr(CI, "changed", lambda *a, **k: walks.append(a) or [])
    turn("What does plan.xlsx say about 2026?").work(60)
    w = turn("In plan.xlsx change cell B4 to 120")
    w.work(9)
    assert not walks
    w.work(60)
    assert len(walks) == 1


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
    assert f"no {name} in this chat's folder" in _card(turn(ask))["blocked"]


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


HAVE = ["plan.xlsx", "board.pptx"]


@pytest.mark.parametrize("ask, about", [
    ("Good. Now make B5 130 too", "plan.xlsx"), ("now make B4 120", "plan.xlsx"), ("Change the title on slide 3 to 'Q4 results'", "board.pptx"),
    ("Add a slide with the bridge", "board.pptx"), ("Edit the deck: change the title", "board.pptx"), ("الآن غيّر الخلية B5 إلى 130", "plan.xlsx")])
def test_a_follow_up_without_a_name_is_about_the_file_the_chat_has(ask, about):
    assert CI.small_change(ask, HAVE) and CI.the_file(ask, HAVE) == about
    assert not CI.small_change(ask)                      # a chat that has no file


@pytest.mark.parametrize("ask", ["What is B5?", "thanks", "Continue", "Make a deck about it", "Now write a memo on it", "Change the title in index.html",
                                 "Now do the same for the other 12 files", "Research the peers and add a slide", "Fix the bug in the login page"])
def test_nor_is_every_message_after_a_file_a_small_change(ask):
    assert not CI.small_change(ask, HAVE)


def test_a_follow_up_gets_its_card_and_names_the_file(turn):
    w = turn("Good. Now make B5 130 too")
    w.agent.messages += [{"role": "user", "content": "In plan.xlsx change cell B4 to 120"}, {"role": "assistant", "content": "B4 in plan.xlsx is now 120."}]
    w.work(11)
    card, = w.cards_said()
    assert card["file"] == "plan.xlsx" and w._target()[1] == w.folder / "plan.xlsx"


@pytest.mark.parametrize("ask, sure", [
    ("make the header blue in report.docx", "yes"), ("make the title of deck.pptx bigger", "yes"), ("Make the header row bold in plan.xlsx", "yes"),
    ("I need one more slide in deck.pptx about pricing", "maybe"), ("translate slide 4 of deck.pptx to Arabic", "maybe"),
    ("Change the title of deck.pptx to 'Every market counts'", "yes"), ("Update the revenue for 2025 in model.xlsx to 12.4", "yes"),
    ("Reformat all 60 slides of deck.pptx in our new brand", ""), ("Fix all the formulas in model.xlsx, there are 40 sheets", ""),
    ("Update model.xlsx with the latest prices from the web for all 200 companies", ""), ("Translate board.pptx to French", ""),
    ("Update every slide in board.pptx to the October numbers", ""), ("Fill in template.xlsx from the 12 PDFs", ""),
    ("حدّث plan.xlsx بأسعار كل الشركات", ""), ("Mets à jour plan.xlsx avec les prix de toutes les sociétés", ""),
    ("Make a deck from numbers.xlsx, the title should be Falcon", ""),
    ("Fix model.xlsx so the balance sheet balances", ""), ("Add the three statements to model.xlsx", ""), ("Replace the comps in model.xlsx with Gulf peers", ""),
    ("Go through model.xlsx and fix what is wrong with the debt schedule", ""), ("Add a tab with a peer comparison to model.xlsx", ""),
    ("Add a competitor analysis section to report.docx", ""), ("Add monthly columns for 2026 to budget.xlsx and fill them from the ledger", ""),
    ("Update budget.xlsx", "maybe"), ("Rename the sheet 'Peer comparison' in plan.xlsx", "yes")])
def test_the_size_of_a_job_stands_in_its_words(ask, sure):
    assert CI.small_change(ask) == sure


# ---- one new slide, chart, page or table --------------------------------------------------------------------------------------
ONE = ["Make one slide on Q3 revenue from plan.xlsx", "Make a chart of revenue by quarter from plan.xlsx", "Give me a one-page summary of the lease",
       "Build a small table of the main terms", "Fais-moi une diapo sur le chiffre d'affaires", "Erstelle eine Folie zum Umsatz", "اعمل لي شريحة عن إيرادات الربع الثالث"]


@pytest.mark.parametrize("ask", ONE)
def test_one_new_slide_is_as_small_a_job_as_a_change(turn, ask):
    w = turn(ask)
    w.step()
    w.work(9.5)
    assert not w.cards_said()
    w.work(1)
    card, = w.cards_said()
    assert "file" not in card and card["blocked"] == "Nothing failed, but no file has been saved yet."      # not plan.xlsx: that is where it is from


@pytest.mark.parametrize("made", ["Q3.pptx", "chart.png", "terms.docx"])
def test_and_no_card_once_it_is_there(turn, made):
    w = turn(ONE[0])
    w.step()
    w.work(5)
    (w.folder / made).write_bytes(b"x")
    os.utime(w.folder / made, (w.clock.now, w.clock.now))
    w.work(60)
    assert not w.cards_said()


@pytest.mark.parametrize("ask", ["Build a deck on Q3 revenue", "Make a slide deck about our fund", "Make 12 slides on the market", "Create a full model with a chart",
                                 "Research the market and make a slide", "Make a landing page for my shop", "Make a chart comparing 12 peers", "Write a page for index.html",
                                 "Make a report with a chart on every page", "What does the chart on page 3 say?", "Fais une présentation sur le marché"])
def test_a_longer_build_is_no_small_job(turn, ask):
    w = turn(ask)
    w.step()
    w.work(60)
    assert not w.cards_said()


# ---- one file saved again and again ---------------------------------------------------------------------------------------------
def test_the_person_is_told_of_many_saves_and_decides(turn):
    w = turn("Build a deck on Q3 revenue")
    for n in range(1, 30):
        w.saved(f"Q3 revenue v{n}.pptx")
    assert not w.cards_said()
    w.saved("Q3 revenue (30).pptx")
    card, = w.cards_said()
    assert card["saves"] == 30 and card["file"] == "Q3 revenue (30).pptx" and not card["blocked"]
    for _ in range(59):
        w.saved("Q3 revenue.pptx")
    w.choose(card["id"], "keep")
    assert len(w.cards_said()) == 1
    w.saved("Q3 revenue.pptx")
    assert w.cards_said()[1]["saves"] == 90 and not w.agent._stop


def test_seventy_letters_are_seventy_files(turn):
    w = turn("Write a letter to each of the 70 suppliers")
    for n in range(70):
        w.saved(f"Letter {n}.docx")
    assert not w.cards_said()


def test_where_nobody_can_press_it_stands_in_the_record(turn):
    w = turn("Build a deck on Q3 revenue", headless=True)
    for _ in range(40):
        w.saved("Q3 revenue.pptx")
    assert not w.cards_said()
    assert [e["text"] for e in w.evs if e.get("type") == "status"] == ["Q3 revenue.pptx has been saved 30 times so far. The work goes on."]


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
    assert card["blocked"] == "The change was tried, but it isn't in plan.xlsx yet."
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
    w.step()
    card = _card(w)
    assert "\u2068plan.xlsx\u2069" in card["blocked"] and all(re.search("[\u0600-\u06ff]", x) for x in [*card["tried"], card["blocked"]])


# ---- the choices ------------------------------------------------------------------------------------------------------------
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
    assert "10 min of work, and no file has changed yet" in said and "press Ctrl+C to stop it" in said
    assert "Commands run: 4 (failed: 2)" in said and "Close it there" in said and "ci-1" not in said
