"""Faults found by using the app as a customer would, round 1. Each test failed before its fix."""
from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_ui_bugs018 import app, page  # noqa: E402,F401 - fixtures
from test_ws09_turns import A  # noqa: E402,F401


# ---------- Undo and a change somebody else made while the turn still ran ----------------------------------------------
def _deck(p, title=None):
    from pptx import Presentation
    if title is None:
        return Presentation(str(p)).slides[0].shapes.title.text
    d = Presentation(str(p)) if p.exists() else Presentation()
    s = d.slides[0] if len(d.slides) else d.slides.add_slide(d.slide_layouts[5])
    s.shapes.title.text = title
    d.save(str(p))


def _book(p, text=None):
    import openpyxl
    if text is None:
        return openpyxl.load_workbook(p).active["A1"].value
    w = openpyxl.load_workbook(p) if p.exists() else openpyxl.Workbook()
    w.active["A1"], w.active["A2"] = text, "=1+1"
    w.save(p)


def _gate(cp, f):
    from meshpool_harness.office_finish import Gate
    Gate(f.parent, 0, own=cp.own_write, **({"left_so": cp.left_so} if hasattr(cp, "left_so") else {}))._mend()


def _agent_values(cp, f):
    from meshpool_harness.agent.core import _cache_formula_values
    _cache_formula_values(f.parent, 0, cp)


def _any_agent_values(cp, f):
    from meshpool_harness.ui.agent_api import Session
    Session._finish_values(types.SimpleNamespace(cp=cp, emit=lambda e: None))


ENDS = [("Board.pptx", _deck, _gate), ("Stock.xlsx", _book, _gate), ("Stock.xlsx", _book, _agent_values),
        ("Stock.xlsx", _book, _any_agent_values)]


@pytest.mark.parametrize("theirs", [True, False])
@pytest.mark.parametrize("name, words, end", ENDS)
def test_undo_keeps_what_somebody_else_changed_while_the_turn_ran(tmp_path, name, words, end, theirs):
    from meshpool_harness.checkpoints import Checkpoints
    f = tmp_path / "work" / name
    f.parent.mkdir()
    words(f, "Before")
    cp = Checkpoints(str(f.parent), tmp_path / "store", mode="journal", shared=tmp_path / "shared")
    cp.begin_turn("make the title shorter")
    with cp.tool("mcp__meshpool-office__edit_office_file", {"path": name}):
        words(f, "The agent's")
    if theirs:
        words(f, "The person's own")
        held = f.read_bytes()
    end(cp, f)
    if theirs:
        assert f.read_bytes() == held                # nor is their file touched
    cp.end_turn()
    cp.revert_to_before(1)
    assert words(f) == ("The person's own" if theirs else "Before")


# ---------- a chat is deleted whose private folder a fork works in ------------------------------------------------------
def _fork(A, s):  # noqa: F811
    from test_fork_files_0054 import _at
    return s.fork(_at(s, "now a list"))


@pytest.fixture
def home_chat(A):  # noqa: F811
    """A chat that works in its own private folder, with two answers, a file in that folder and an attached file."""
    from test_fork_files_0054 import _two

    from meshpool_harness import project_store as PS
    s = _two(A, folder=PS.new_scratch())
    A.write_meta(s.id, scratch=True)
    s.attachments_dir().mkdir(parents=True, exist_ok=True)
    (s.attachments_dir() / "brief.txt").write_text("Bread and cakes")
    assert PS.is_scratch(s.workdir)
    return s


def _delete(A, sid):  # noqa: F811
    A.write_meta(sid, deleted=True, deleted_at=0.0)
    A._purge(sid)


@pytest.mark.parametrize("fork_open", [True, False])
def test_a_fork_keeps_the_folder_of_the_chat_it_came_from(A, home_chat, fork_open):  # noqa: F811
    s, wd, up = home_chat, Path(home_chat.workdir), home_chat.attachments_dir()
    assert A.thread_action(s.id, {"action": "files"})["own"] is True
    f = _fork(A, s)
    if fork_open:
        A.get(f)
    asked = A.thread_action(s.id, {"action": "files"})
    assert asked["own"] is False and asked["names"] == []            # nothing is said to be deleted with it
    _delete(A, s.id)
    assert (wd / "list.csv").is_file() and (up / "brief.txt").is_file()
    assert A.get(f).workdir == str(wd)
    asked = A.thread_action(f, {"action": "files"})                  # now they are the fork's own, and go with it
    assert asked["own"] is True and "list.csv" in asked["names"]
    _delete(A, f)
    assert not wd.exists() and not up.exists()


def test_the_folder_goes_with_the_last_of_three_chats(A, home_chat):  # noqa: F811
    s, wd, up = home_chat, Path(home_chat.workdir), home_chat.attachments_dir()
    f = _fork(A, s)
    g = _fork(A, A.get(f))                                           # a fork of the fork, whose parent goes first
    _delete(A, f)
    assert wd.is_dir() and up.is_dir() and A.read_meta(s.id)["scratch"]
    _delete(A, s.id)
    assert wd.is_dir() and up.is_dir()
    _delete(A, g)
    assert not wd.exists() and not up.exists()


def test_a_fork_that_waits_to_be_deleted_can_still_be_brought_back(A, home_chat, monkeypatch):  # noqa: F811
    monkeypatch.setenv("MH_DELETE_GRACE_S", "600")
    s, wd = home_chat, Path(home_chat.workdir)
    f = _fork(A, s)
    A.thread_action(f, {"action": "delete"})
    assert A.thread_action(s.id, {"action": "files"})["own"] is True      # both go: the files are named again
    _delete(A, s.id)
    A.thread_action(f, {"action": "undelete"})
    assert (wd / "list.csv").is_file()
    _delete(A, f)
    assert not wd.exists()


def test_a_fork_made_while_all_chats_are_cleared_keeps_its_files(A, home_chat, monkeypatch):  # noqa: F811
    from meshpool_harness.ui import account_api
    s, wd, up = home_chat, Path(home_chat.workdir), home_chat.attachments_dir()
    s._persist()
    made, act = [], A.thread_action

    def later(sid, body):                                            # the chats were looked at, and only now one is forked
        if not made:
            made.append(_fork(A, A.get(sid)))
        return act(sid, body)
    monkeypatch.setattr(A, "thread_action", later)
    assert account_api.clear_chats() == 1
    assert (wd / "list.csv").is_file() and (up / "brief.txt").is_file() and A.get(made[0]).workdir == str(wd)
    assert A.exists(made[0]) and account_api.clear_chats() == 1
    assert not wd.exists() and not up.exists()


def test_clearing_all_chats_takes_the_folder_three_of_them_share(A, home_chat):  # noqa: F811
    from test_download_all_0054 import _close

    from meshpool_harness.ui import account_api
    s, wd, up = home_chat, Path(home_chat.workdir), home_chat.attachments_dir()
    f = _fork(A, s)
    _fork(A, A.get(f))
    for x in (s, A.get(f)):
        _close(A, x)
    assert account_api.clear_chats() == 3
    assert not wd.exists() and not up.exists()


def test_a_folder_the_person_chose_is_left_alone(A, tmp_path):  # noqa: F811
    from test_fork_files_0054 import _two
    s = _two(A)
    f = _fork(A, s)
    _delete(A, s.id)
    assert not A.read_meta(f).get("scratch") and (Path(s.workdir) / "list.csv").is_file()


# ---------- "The user asked for a document; this changed <workbook>" ----------------------------------------------------
MEMO, STOCK = "Fix the typo in the memo", "Now the stock count: add a steel shelf, 60 pieces at 750"
ADDED = "[Added by the user while you were working] "
SENT_BACK = "[meshpool] Before you finish. Slide 2: text runs past its box."


@pytest.mark.parametrize("said, since, noted", [
    ([MEMO, STOCK], [], ""),                                                          # this turn names no kind of file
    ([MEMO, ADDED + "and a line in the Word file", STOCK], [], ""),
    (["صحّح الخطأ في المذكرة (Word)", "ثم أضف رفًا إلى الجرد"], [], ""),
    ([MEMO, "Now make a deck about it"], [], "a deck;"),                              # the kind of this turn, not the memo's
    ([MEMO], [], "a document;"),
    ([MEMO], [ADDED + "and put it in the workbook too"], ""),                         # added while it works
    ([MEMO], [ADDED + "and put it in the workbook too", SENT_BACK], ""),
    ([MEMO], [[{"type": "text", "text": ADDED + "and put it in the workbook too"}]], ""),
    ([MEMO, STOCK], [ADDED + "and a deck of it"], "a deck;"),
    (["Fix the memo", "Continue where you left off."], [], "a document;"),            # it carries the memo on
    (["Fix the memo", ADDED + "and the workbook", "Continue where you left off."], [], ""),
    (["Add a row for March to the workbook Stock.xlsx", "Raise the shelf price to 800 there, and say so in the memo"], [], ""),
    (["Here is the stock workbook. Tidy the formats", "Change the shelves to 60 and write me a Word memo about it"], [], ""),
    (["ارفع سعر الرف في ملف الإكسل", "غيّر الكمية إلى 60 واكتب مذكرة Word بذلك"], [], ""),
])
def test_only_the_words_of_this_turn_make_an_edit_a_side_job(tmp_path, said, since, noted):
    import json

    from meshpool_harness.agent import core as K
    a = K.Agent(str(tmp_path), profile="work", emit=lambda e: None)
    for t in said:
        if not t.startswith(ADDED):
            a._asked_text, a._user_said = a._ask_behind(t), [*(getattr(a, "_user_said", None) or []), t]
        a.messages += [{"role": "user", "content": t}, {"role": "assistant", "content": "Done."}]
    a.messages += [{"role": "user", "content": t} for t in since]
    note = a._scope_note("edit_office_file", {"function": {"arguments": json.dumps({"path": "Stock.xlsx", "operations": []})}})
    assert (f"The user asked for {noted}" in note) if noted else note == ""


# ---------- Arabic chart labels with brackets ---------------------------------------------------------------------------
def _soffice():
    import shutil
    return bool(shutil.which("soffice") or shutil.which("libreoffice"))


needs_office = pytest.mark.skipif(not _soffice(), reason="LibreOffice is not installed")


def _charts(folder, *charts):
    """What the check says of a deck with one chart on each slide: {number of the slide: [words]}."""
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.util import Inches

    from meshpool_harness import office_finish as F
    p = Presentation()
    p.slide_width = Inches(13.333)
    for title, cats, kind, second in charts:
        d = CategoryChartData()
        d.categories = cats
        d.add_series(title, (39.1, 43.4, 48.6))
        if second:
            d.add_series(second, (39.2, 43.6, 48.5))
        c = p.slides.add_slide(p.slide_layouts[6]).shapes.add_chart(kind, Inches(1), Inches(1), Inches(11), Inches(5), d).chart
        if second:                                                                # the names of two lines that nearly touch
            c.plots[0].has_data_labels = True
            c.plots[0].data_labels.show_series_name, c.plots[0].data_labels.show_value = True, False
    p.save(folder / "Charts.pptx")
    got = F.check_file(folder, "Charts.pptx")
    assert not got["unchecked"] and not got["error"]
    return {n: [f["message"] for f in got["fails"] if f"Slide {n}: labels inside a chart overlap" in f["message"]]
            for n in range(1, len(charts) + 1)}


@needs_office
def test_brackets_in_an_arabic_chart_are_no_overlap_and_labels_that_touch_are(tmp_path):
    from pptx.enum.chart import XL_CHART_TYPE as T
    years, abc = ["٢٠٢٤", "٢٠٢٥", "٢٠٢٦"], ["a", "b", "c"]
    said = _charts(tmp_path, ("المبيعات (مليون جنيه)", years, T.COLUMN_CLUSTERED, None),
                   ("المبيعات بالمليون", ["القاهرة (الرئيسي)", "الإسكندرية [فرع]", "«طنطا»"], T.COLUMN_CLUSTERED, None),
                   ("المبيعات، مليون جنيه (EGP)", ["٢٠٢٤", "٢٠٢٥", "٢٠٢٦ (متوقع)"], T.BAR_CLUSTERED, None),
                   ("Sales (EGP m)", ["Cairo (main)", "Tanta", "Mansoura"], T.COLUMN_CLUSTERED, None),
                   ("Cairo (main)", abc, T.LINE, "Tanta (north)"), ("القاهرة (الرئيسي)", abc, T.LINE, "طنطا (الشمال)"))
    assert [n for n, words in said.items() if words] == [5, 6], said


# ---------- two tables, one above the other -----------------------------------------------------------------------------
def _tables(folder, *tables):
    """What the check says of words that run past their place, for plain tables: (left, top, height, text of a cell)."""
    from pptx import Presentation
    from pptx.util import Inches

    from meshpool_harness import office_finish as F
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[6])
    for left, top, high, text in tables:
        t = s.shapes.add_table(4, 3, Inches(left), Inches(top), Inches(4 if left > 1 or len(tables) > 2 else 8), Inches(high)).table
        for r in range(4):
            for k in range(3):
                t.cell(r, k).text = f"{text} {r}{k}"
    p.save(folder / "Tables.pptx")
    got = F.check_file(folder, "Tables.pptx")
    assert not got["unchecked"] and not got["error"]
    return [f["message"] for f in got["fails"] if "after rendering, text runs past its box" in f["message"]]


LONG_CELL = "A long text that needs several lines in a narrow cell of this table"


@needs_office
@pytest.mark.parametrize("tables, named", [
    ([(1, 1, 1.6, "Upper"), (1, 4, 1.6, "Lower")], False),
    ([(1, 1, 1.6, "Same"), (1, 4, 1.6, "Same")], False),
    ([(0.5, 0.5, 1.6, "One"), (0.5, 2.7, 1.6, "Two"), (0.5, 5, 1.6, "Three"), (5, 1, 1.6, "Beside")], False),
    ([(1, 1, 1.6, "المدينة"), (1, 4, 1.6, "الفرع")], False),
    ([(1, 1, 1.6, LONG_CELL), (1, 2.6, 3.5, "Lower")], True),                 # its rows run into the frame of the one below
    ([(1, 1, 0.4, LONG_CELL), (1, 5.4, 1.6, "Lower")], True),
    ([(1, 1, 0.4, LONG_CELL)], True),
])
def test_a_table_below_is_not_counted_as_rows_of_the_one_above(tmp_path, tables, named):
    assert bool(_tables(tmp_path, *tables)) is named


# ---------- Copy as Markdown and Save as a file --------------------------------------------------------------------------
def test_an_exported_chat_has_every_message_of_the_person(page):  # noqa: F811
    from test_one_answer_0052 import ASK, END, _live, _reopened
    from test_look_polish_ui import _reply
    from meshpool_harness.dcf_net import FILL_TAG
    from meshpool_harness.ui.agent_api import GOAL_NEXT, RESUME_NEXT

    def said(text, **kw):
        return {"type": "user", "text": text, **kw}
    evs = [ASK, said("and make the red one bigger", steer=True), said("no, leave it", steer=True), {"type": "unsteer", "text": "no, leave it"},
           {"type": "steer_read", "n": 1}, _reply("The red one is bigger."), END,
           said(RESUME_NEXT), _reply("The rest is done too."), END, said(GOAL_NEXT), _reply("One step further."), END,
           said(FILL_TAG + " open points", own=True), _reply("The points are filled in."), END,
           said("Continue working on the pricing slide"), _reply("Pricing is done."), END,
           said("Continue where slide 4 ends"), _reply("Slide 5 follows."), END]
    want = ["**You** Now tell me about lakes", "**You** and make the red one bigger", "**meshpool** The red one is bigger.",
            "**meshpool** The rest is done too.", "**meshpool** One step further.", "**meshpool** The points are filled in.",
            "**You** Continue working on the pricing slide", "**meshpool** Pricing is done.",
            "**You** Continue where slide 4 ends", "**meshpool** Slide 5 follows."]
    for play in (_live, _reopened):
        play(page, evs)
        md = page.evaluate("chatMarkdown()")
        assert [" ".join(x.split()) for x in md.split("\n\n---\n\n")[1:]] == want
    assert page.errors == [], page.errors
