"""The trace of a deck through the real end of a turn (office_finish.Gate, agent/core.py): what goes back, what is told once,
what stands under the reply, a follow-up, Stop, and the question where a figure comes from. The model is a script here, so
nothing in this file is a live result. No network."""
from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.util import Inches
from test_deck_trace_app import CLEAN
from trace_fixture import APP, AR, AR_ROWS, BUILD, CSV, FACTS, HEAD, ROWS, SLIDES

sys.path.insert(0, str(APP))

from meshpool_harness import checks as CK  # noqa: E402
from meshpool_harness import deck_state as DS  # noqa: E402
from meshpool_harness import deck_trace as DT  # noqa: E402
from meshpool_harness import office_finish as OF  # noqa: E402
from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.checkpoints import Checkpoints  # noqa: E402

CHARTS = CLEAN.replace("and that", "that every chart series has values, and that")


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    for k, v in {"MESHPOOL_HOME": str(tmp_path / "home"), "MESHPOOL_MCP": str(tmp_path / "none.json"), "MESHPOOL_API_KEY": "k", "MH_OFFICE_FINISH_GATE": "1",
                 "MH_OFFICE_GATE_RENDER": "0", "MH_LOOK_REVIEWER": "0", "MH_LOOK_REVIEW": "0", "MH_GRADER": "0"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("MH_CHECK_RUN", raising=False)
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "temp"))
    (tmp_path / "temp").mkdir()
    (tmp_path / "home").mkdir()
    (tmp_path / "work").mkdir()
    yield tmp_path
    os.environ.pop("MH_CHECK_RUN", None)


def _old(path):
    os.utime(path, (time.time() - 3600, time.time() - 3600))
    return path


def _owner(work, *args):
    """The owner's script, run in the folder as the agent's shell runs it, deck.py in a folder of its own."""
    (work / "facts.md").write_text(FACTS, encoding="utf-8")
    _old(work / "facts.md")
    script = work.parent / "build.py"
    script.write_text(BUILD, encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": str(SLIDES), "TMPDIR": tempfile.gettempdir()}
    r = subprocess.run([sys.executable, str(script), *args], cwd=work, capture_output=True, text=True, encoding="utf-8", env=env)
    assert r.returncode == 0, r.stderr


def _slide(prs, title, rows=None, words="", head=HEAD):
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = title
    if rows:
        t = s.shapes.add_table(len(rows) + 1, len(head), Inches(1), Inches(1.6), Inches(8), Inches(2.5)).table
        for i, r in enumerate([head, *rows]):
            for j, v in enumerate(r):
                t.cell(i, j).text = v
    if words:
        s.shapes.add_textbox(Inches(1), Inches(4.6), Inches(8), Inches(1)).text_frame.text = words


def _hand(path, rows=ROWS, words=""):
    """Two slides made with python-pptx: a table, and a page of words."""
    prs = Presentation()
    _slide(prs, "The year held up", rows)
    _slide(prs, "What comes next", words=words or "The new contracts start in the north")
    prs.save(str(path))


def _csv(work):
    (work / "accounts.csv").write_text(CSV, encoding="utf-8")
    return str(_old(work / "accounts.csv"))


def _gate(home, sent, run, **kw):
    CK.begin(run)
    return OF.Gate(home / "work", time.time() - 60, home / "session", render=False, request="Make a deck on the year", sent=sent, **kw)


# ------------------------------------------------------------------------------- what goes back
def test_the_owners_wrong_deck_goes_back_once_with_three_points_and_ends_right(home):
    work = home / "work"
    _owner(work, "bad")
    g = _gate(home, [str(work / "facts.md")], "t1", temp=tempfile.gettempdir())
    msg = g.step("Here is the deck.")
    assert all(x in msg for x in ("12%", "0%", "24", "29", "28.5", "25.5", "facts.md")), msg
    assert msg.count("\n- ") == 3 and "figure:differs" not in msg, msg
    _owner(work)                                          # the repair: the right deck, under the same name
    (work / "good.pptx").replace(work / "bad.pptx")
    assert g.step("Here is the deck.") == "" and g.rounds == 1 and g.note == ""
    assert CK.summary("t1")["line"] == CLEAN + "25 figures traced."


def test_the_owners_right_deck_goes_through_without_a_word_on_its_figures(home):
    work = home / "work"
    _owner(work)
    g = _gate(home, [str(work / "facts.md")], "t2")
    assert g.step("Here is the deck.") == "" and g.note == "" and g.rounds == 0
    line = CK.summary("t2")["line"]
    assert line == CLEAN + "25 figures traced."


def test_a_wrong_figure_that_stays_is_told_to_the_person(home):
    work = home / "work"
    sent = _csv(work)
    _hand(work / "Year.pptx", [["Revenue", "7.6", "8.8"], *ROWS[1:]])
    g = _gate(home, [sent], "t3")
    assert "8.94" in g.step("Done.")
    os.utime(work / "Year.pptx")
    while g.step("Done."):
        assert g.rounds < 4
    assert "Year.pptx" in g.note and "Look at" in CK.summary("t3")["line"]


def test_what_is_not_traced_is_told_once_and_then_the_person_reads_the_slides(home):
    work = home / "work"
    sent = _csv(work)
    _hand(work / "Year.pptx", words="The coast took 37% of all loads")
    g = _gate(home, [sent], "t4")
    msg = g.step("Done.")
    assert "37%" in msg and "slide 2" in msg.lower()
    assert g.step("Done.") == "" and g.rounds == 1            # the model ignored it
    assert "8 of 9 figures traced. Look at slide 2." in CK.summary("t4")["line"] and g.note == ""


def test_a_right_deck_made_by_hand_goes_through(home):
    work = home / "work"
    sent = _csv(work)
    _hand(work / "Year.pptx")
    g = _gate(home, [sent], "t5")
    assert g.step("Done.") == "" and g.rounds == 0 and CK.summary("t5")["line"] == CLEAN + "8 figures traced."


def test_another_agents_turn_is_traced_through_run(home):
    """harnesses/acp.py and pi_rpc.py call run(), without the chat's words or files."""
    work = home / "work"
    _csv(work)
    _hand(work / "Year.pptx")
    CK.begin("t6")
    asked = []
    note = OF.run(work, time.time() - 60, asked.append, home / "session", render=False, request="Make a deck on the year")
    assert asked == [] and note == "" and CK.summary("t6")["line"] == CLEAN + "8 figures traced."


@pytest.mark.parametrize("asked, back", [("Make a deck. The coast took 37% of all loads.", 0), ("Make a deck on the year", 1)])
def test_without_a_chat_file_the_request_is_the_persons_word(home, asked, back):
    work, sent = home / "work", []
    _csv(work)
    _hand(work / "Year.pptx", words=OTHERS)
    CK.begin("t10")
    OF.run(work, time.time() - 60, sent.append, home / "session", render=False, request=asked)
    assert len(sent) == back and ("9" if not back else "8 of 9") + " figures traced" in CK.summary("t10")["line"], sent


# ------------------------------------------------------------------------------- a follow-up
def test_in_the_persons_own_deck_only_what_this_turn_changed_is_judged(home):
    """Slide 1 was wrong when it came. This turn changed slide 2 only."""
    work = home / "work"
    sent = _csv(work)
    deck = work / "Year.pptx"
    _hand(deck, [["Revenue", "7.6", "8.8"], *ROWS[1:]])
    before = deck.read_bytes()
    _hand(deck, [["Revenue", "7.6", "8.8"], *ROWS[1:]], words="Revenue reached EUR 9.8m in 2026")
    g = _gate(home, [sent, str(deck)], "t7", before={"Year.pptx"}, was=lambda p: before)
    msg = g.step("Done.")
    assert "9.8" in msg and "8.8" not in msg.replace("9.8", ""), msg


def test_an_unchanged_slide_of_this_chats_deck_is_not_sent_back_but_counted(home):
    work = home / "work"
    sent = _csv(work)
    deck = work / "Year.pptx"
    _hand(deck, words="The coast took 37% of all loads")
    before = deck.read_bytes()
    prs = Presentation(str(deck))
    prs.slides[0].shapes.title.text = "The year held up well"
    prs.save(str(deck))
    g = _gate(home, [sent], "t8", was=lambda p: before)
    assert "37%" not in g.step("Done.")
    assert "8 of 9 figures traced. Look at slide 2." in CK.summary("t8")["line"]


def test_a_new_version_of_the_source_puts_the_old_slide_back_on_the_list(home):
    """The slide is as it was, its source is not: the person sent the accounts again and asked for the deck to follow."""
    work, sent = home / "work", [_csv(home / "work")]
    deck, cp = work / "Year.pptx", _cp(home)
    _turn(home, cp, "v1", lambda: _hand(deck), sent)

    def follow():
        (work / "accounts.csv").write_text(CSV.replace("8.94", "9.31"), encoding="utf-8")
        _title(deck, "What we do next", 1)
    msg, _ = _turn(home, cp, "v2", follow, sent)
    assert "9.31" in msg and "8.9" in msg, msg


def test_a_follow_up_that_swaps_two_rows_is_wrong_and_the_rest_stays_quiet(home, monkeypatch):
    """And the notes the script left in the temp folder are gone."""
    work, sent = home / "work", [_csv(home / "work")]
    deck, cp = work / "Year.pptx", _cp(home)
    _turn(home, cp, "x1", lambda: _hand(deck, words=OTHERS), sent)
    (home / "empty").mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(home / "empty"))
    swapped = [ROWS[0], ["EBITDA", "1.2", "2.8"], ["Net debt", "3.1", "1.6"], ROWS[3]]
    msg, _ = _turn(home, cp, "x2", lambda: _hand(deck, swapped, OTHERS), sent)
    assert msg.count("slide 1 has ") == 2 and "1.63" in msg and "2.79" in msg and "37%" not in msg, msg
    assert "6 of 9 figures traced. Look at slides 1 and 2." in CK.summary("x2")["line"], CK.summary("x2")["line"]


def test_a_vague_follow_up_on_an_arabic_deck_says_nothing(home):
    work = home / "work"
    _old(work / "accounts.csv") if (work / "accounts.csv").write_text(AR, encoding="utf-8") else None
    deck, cp = work / "Year.pptx", _cp(home)

    def make():
        prs = Presentation()
        _slide(prs, "تحسنت النتائج مقارنة بالخطة", AR_ROWS, head=["مليون يورو", "٢٠٢٥", "٢٠٢٦"])
        _slide(prs, "الخطوات التالية", words="نعمل على الخطة")
        prs.save(str(deck))
    msg, _ = _turn(home, cp, "r1", make, [str(work / "accounts.csv")])
    assert msg == "" and CK.summary("r1")["line"] == CLEAN + "8 figures traced.", (msg, CK.summary("r1")["line"])
    msg, _ = _turn(home, cp, "r2", lambda: _title(deck, "ما نفعله بعد ذلك", 1), [str(work / "accounts.csv")])
    assert msg == "" and CK.summary("r2")["line"] == CLEAN + "8 figures traced."


def test_a_second_deck_like_the_last_one_is_traced_on_its_own(home):
    """'The same again for the coast': a new file beside the first. Its figures are this turn's."""
    work, sent = home / "work", [_csv(home / "work")]
    cp = _cp(home)
    _turn(home, cp, "y1", lambda: _hand(work / "Year.pptx", [["Revenue", "7.6", "8.8"], *ROWS[1:]]), sent)
    cp.begin_turn("y2")
    with cp.own_write([work / "Coast.pptx"]):
        _hand(work / "Coast.pptx", [["Revenue", "7.6", "8.7"], *ROWS[1:]])
    msg = _gate(home, sent, "y2", was=cp.was, turn=DT.turn_began(cp), before={"Year.pptx"}).step("Done.")
    assert "8.7" in msg and "Coast.pptx" in msg and "8.8" not in msg, msg


OTHERS = "The coast took 37% of all loads"


def _turn(home, cp, run, write, sent=(), **kw):
    """One turn of a chat as the app runs it: the checkpoint opens, the file is written, the gate looks. (what goes back, the gate)."""
    cp.begin_turn(run)
    if write is not None:
        with cp.own_write([home / "work" / "Year.pptx"]):
            write()
    g = _gate(home, list(sent), run, was=cp.was, turn=DT.turn_began(cp), **kw)
    msg = g.step("Done.")
    if msg:
        assert g.step("Done.") == ""                      # the model leaves it as it is
    cp.end_turn()
    return msg, g


def _title(deck, words, slide=0):
    prs = Presentation(str(deck))
    prs.slides[slide].shapes.title.text = words
    prs.save(str(deck))


def _cp(home, mode="journal"):
    return Checkpoints(str(home / "work"), home / "session" / "checkpoints", mode=mode, shared=home / "shared")


def test_a_later_turn_does_not_send_back_the_slides_it_left_alone(home):
    """The chat made the deck itself, so what it held before the chat (Checkpoints.was) is nothing, and every figure looked new in every
    turn: the wrong one the person was told of went back again when they asked for another title."""
    work, sent, wrong = home / "work", [_csv(home / "work")], [["Revenue", "7.6", "8.8"], *ROWS[1:]]
    deck, cp = work / "Year.pptx", _cp(home)
    msg, g = _turn(home, cp, "u1", lambda: _hand(deck, wrong, OTHERS), sent)
    assert "8.8" in msg and "37%" in msg and "Year.pptx" in g.note
    msg, g = _turn(home, cp, "u2", lambda: _title(deck, "What we do next", 1), sent)
    assert msg == "" and g.note == "", msg
    line = CK.summary("u2")["line"]
    assert "7 of 9 figures traced. Look at slides 1 and 2." in line, line           # counted all the same
    msg, _ = _turn(home, cp, "u3", lambda: _title(deck, "The year held up well"), sent)
    assert "8.8" in msg and "37%" not in msg, msg              # its own slide is changed now, and the figure still differs


def test_a_moved_slide_is_not_a_changed_one(home):
    work, sent = home / "work", [_csv(home / "work")]
    deck, cp = work / "Year.pptx", _cp(home)
    _turn(home, cp, "u1", lambda: _hand(deck, [["Revenue", "7.6", "8.8"], *ROWS[1:]], OTHERS), sent)

    def swap():
        prs = Presentation(str(deck))
        ids = prs.slides._sldIdLst
        ids.append(ids[0])
        prs.save(str(deck))
    msg, _ = _turn(home, cp, "u2", swap, sent)
    assert msg == "" and "7 of 9 figures traced" in CK.summary("u2")["line"], msg


@pytest.mark.parametrize("mode", ["journal", "scan"])
def test_a_figure_the_person_typed_between_two_turns_is_theirs(home, mode):
    """They put 9.1 into the table by hand and then asked for another title. The model must not be told to take their figure out."""
    work, sent = home / "work", [_csv(home / "work")]
    deck, cp = work / "Year.pptx", _cp(home, mode)
    _turn(home, cp, "u1", lambda: _hand(deck), sent)
    _hand(deck, [["Revenue", "7.6", "9.1"], *ROWS[1:]])
    msg, _ = _turn(home, cp, "u2", lambda: _title(deck, "What we do next", 1), sent)
    assert msg == "" and "7 of 8 figures traced. Look at slide 1." in CK.summary("u2")["line"], msg


def test_without_checkpoints_the_record_says_what_stood_there(home):
    """Undo is off for the folder, or its copies are gone."""
    work, sent = home / "work", [_csv(home / "work")]
    deck = work / "Year.pptx"
    _hand(deck, [["Revenue", "7.6", "8.8"], *ROWS[1:]], OTHERS)
    g = _gate(home, sent, "u1")
    assert "8.8" in g.step("Done.") and g.step("Done.") == ""
    _title(deck, "What we do next", 1)
    g = _gate(home, sent, "u2", before={"Year.pptx"})
    assert g.step("Done.") == "" and "7 of 9 figures traced" in CK.summary("u2")["line"]
    _hand(deck, [["Revenue", "7.6", "8.8"], ["EBITDA", "1.2", "1.9"], *ROWS[2:]], OTHERS)
    msg = _gate(home, sent, "u3", before={"Year.pptx"}).step("Done.")
    assert "1.9" in msg and "8.8" not in msg, msg


def test_in_an_outside_agents_turn_the_apps_own_checkpoints_say_what_was_there(home):
    """run() gets neither the files before nor the chat's words. The deck is the person's: only slide 2 is this turn's."""
    work = home / "work"
    _csv(work)
    deck, cp = work / "Year.pptx", _cp(home, "scan")
    wrong = [["Revenue", "7.6", "8.8"], *ROWS[1:]]
    _old(deck) if _hand(deck, wrong) else None
    cp = Checkpoints(str(work), home / "session" / "checkpoints", mode="scan")
    cp.begin_turn("u1")
    _hand(deck, wrong, "Revenue reached EUR 9.8m in 2026")
    CK.begin("u1")
    asked = []
    OF.run(work, time.time() - 60, asked.append, home / "session", render=False, request="Add the revenue to slide 2")
    cp.end_turn()
    assert len(asked) == 1 and "9.8" in asked[0] and "8.8" not in asked[0].replace("9.8", ""), asked


def test_a_deck_changed_after_its_count_is_counted_again(home):
    """The look at the pages asks for a change after the gate was done. "8 figures traced" then stood under a deck nobody had traced."""
    work, sent = home / "work", [_csv(home / "work")]
    deck = work / "Year.pptx"
    _hand(deck)
    g = _gate(home, sent, "u1")
    assert g.step("Done.") == "" and CK.summary("u1")["line"] == CLEAN + "8 figures traced."
    _hand(deck, [["Revenue", "7.6", "8.8"], *ROWS[1:]])
    assert g.step("Done.") == "" and "Year.pptx" in g.note
    assert "7 of 8 figures traced. Look at slide 1." in CK.summary("u1")["line"]
    assert json.loads((home / "session" / "figures" / "Year.json").read_text(encoding="utf-8"))["traced"] == 7
    _hand(deck)
    assert g.step("Done.") == "" and g.note == "" and CK.summary("u1")["line"] == CLEAN + "8 figures traced."


def test_a_deck_put_back_after_its_count_is_counted_as_it_is(home):
    """The look had a page repaired after the gate was done, found it no better and put the version before it back (look._settle)."""
    work, sent = home / "work", [_csv(home / "work")]
    deck = work / "Year.pptx"
    _hand(deck, [["Revenue", "7.6", "8.8"], *ROWS[1:]])
    before = deck.read_bytes()
    g = _gate(home, sent, "u1")
    assert "8.8" in g.step("Done.") and g.step("Done.") == ""
    _hand(deck)
    assert g.step("Done.") == "" and CK.summary("u1")["line"] == CLEAN + "8 figures traced."
    deck.write_bytes(before)
    g.settle()
    assert "7 of 8 figures traced. Look at slide 1." in CK.summary("u1")["line"]
    assert [x["rule"] for x in g.report["files"][0]["fails"]].count("figure:differs") == 1         # and still a fault of this turn


def test_a_deck_the_slides_engine_drew_is_counted_and_told_and_not_sent_back(home, monkeypatch):
    work, sent = home / "work", [_csv(home / "work")]
    _hand(work / "Year.pptx", [["Revenue", "7.6", "8.8"], *ROWS[1:]], OTHERS)
    monkeypatch.setattr(OF, "_engine_built", lambda *a: True)
    g = _gate(home, sent, "u1")
    assert g.step("Done.") == "" and g.rounds == 0 and "Year.pptx" in g.note and "slide 1" in g.note
    assert "7 of 9 figures traced. Look at slides 1 and 2." in CK.summary("u1")["line"]


def test_after_a_restart_the_record_is_there_and_a_lost_handover_is_no_fault(home, monkeypatch):
    work = home / "work"
    _owner(work)
    temp = home / "another temp"                              # the script's own notes went with the old temp folder
    temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    g = _gate(home, [str(work / "facts.md")], "t9")
    asked = g.step("Done.")                                      # "8 points" was worked out by the script: without its notes it is asked about once, and it is not wrong
    assert "another value elsewhere" not in asked and "8 points" in asked and g.step("Done.") == ""
    assert (home / "session" / "figures" / "good.json").is_file() and (home / "session" / "figures" / "good.xlsx").is_file()


# ------------------------------------------------------------------------------- Stop
def test_stop_in_the_middle_ends_at_once_and_claims_nothing(home, monkeypatch):
    from meshpool_harness import deck_trace as DT

    def stop(*a, **k):
        raise core.Interrupted()
    work = home / "work"
    sent = _csv(work)
    _hand(work / "Year.pptx")
    monkeypatch.setattr(DT, "look", stop)
    g = _gate(home, [sent], "t10")
    with pytest.raises(core.Interrupted):
        g.step("Done.")
    assert "traced" not in CK.summary("t10")["line"]


def _big(work, rows=60_000):
    """A workbook that takes a while to read, and the deck of it."""
    import openpyxl
    wb = openpyxl.Workbook(write_only=True)
    ws = wb.create_sheet("Year")
    for r in [HEAD, *([a, float(b), float(c)] for a, b, c in ROWS)]:
        ws.append(r)
    ws = wb.create_sheet("Postings")
    ws.append(["EUR m", "2025", "2026"])
    for i in range(rows):
        ws.append([f"Revenue {i} net debt", i / 7, i / 9])
    wb.save(str(work / "books.xlsx"))
    _hand(work / "Year.pptx")
    return str(_old(work / "books.xlsx"))


def test_stop_is_felt_while_a_large_workbook_is_read(home):
    work = home / "work"
    sent, pressed = _big(work), []
    t0 = time.monotonic()
    report = {"files": [{"file": "Year.pptx", "fails": []}]}
    DT.look(report, work, time.time() - 60, sent=[sent])
    whole = time.monotonic() - t0
    assert report["files"][0]["figures"]["traced"] == 8 and whole > 0.8, whole       # long enough to be stopped in the middle
    DT._DONE.clear()
    CK.begin("s1")

    def stopped():
        pressed.append(time.monotonic())
        return pressed[-1] - pressed[0] > 0.25
    g = _gate(home, [sent], "s1", stopped=stopped)
    with pytest.raises(core.Interrupted):
        g.step("Done.")
    assert pressed[-1] - pressed[0] < 0.25 + whole / 2 and "traced" not in CK.summary("s1")["line"]
    assert not (home / "session" / "figures").exists() and g.report is None
    end = time.monotonic() + 2                                # and the reading itself ends, not only the waiting for it
    while any(t.name == "deck-trace" for t in threading.enumerate()):
        assert time.monotonic() < end
        time.sleep(0.02)


def test_files_that_merely_lie_there_do_not_hold_up_the_end_of_a_turn(home, monkeypatch):
    """Four large workbooks that nobody named took over a minute. The time for them is short, the small file beside them is still read, what was
    left out is said, and the second look does not begin with them again."""
    import shutil
    work = home / "work"
    _big(work)
    for n in range(3):
        shutil.copy2(work / "books.xlsx", work / f"books{n}.xlsx")
    _old(_csv(work))
    report, since = {"files": [{"file": "Year.pptx", "fails": []}]}, time.time() - 60
    monkeypatch.setattr(DT, "LYING_S", 0.4)
    for look in range(2):
        began = time.monotonic()
        DT.look(report, work, since, sent=[])
        took = time.monotonic() - began
        got = report["files"][0]["figures"]
        assert took < 3 and got["traced"] == got["total"] == 8, (look, took, got["lines"])
        slow = [n for n, why in got["why_unread"] if "takes too long" in why]
        assert len(slow) >= 3 and all(n.startswith("books") for n in slow) and got["unread"] == []
    (work / "accounts.csv").unlink()
    DT._DONE.clear()
    DT.look(report, work, since, sent=[])
    got = report["files"][0]["figures"]
    assert got["traced"] == 0 and len(got["left_out"]) == 4 and got["unread"] == []          # nothing else to hold it against: the person reads which were left out, and not that they cannot be read
    DT.look(report, work, since, sent=[str(work / "books.xlsx")])
    assert report["files"][0]["figures"]["traced"] == 8                         # a file that somebody named is read to its end


def test_stop_in_the_trace_of_an_outside_agents_turn(home):
    work = home / "work"
    _big(work)
    CK.begin("s2")
    asked, pressed = [], []

    def stopped():
        pressed.append(time.monotonic())
        return pressed[-1] - pressed[0] > 0.2
    note = OF.run(work, time.time() - 60, asked.append, home / "session", render=False, request="Make a deck on the year", stopped=stopped)
    assert note == "" and asked == [] and "traced" not in CK.summary("s2")["line"] and not (home / "session" / "figures").exists()


def test_stop_while_a_repair_is_looked_at_keeps_the_file_from_before_it(home, monkeypatch):
    """Too much to read for one who pressed Stop. Whether the repair is better is not known, so it does not stay, and nothing is claimed."""
    work = home / "work"
    _big(work)
    deck, asked, pressed = work / "Year.pptx", [], []
    wrong = [["Revenue", "7.6", "8.8"], *ROWS[1:]]
    _hand(deck, wrong)
    was = deck.read_bytes()

    def ask(msg):
        asked.append(msg)
        _hand(deck, [["Revenue", "7.7", "8.8"], *ROWS[1:]])
        os.utime(work / "books.xlsx", (time.time() - 1800, time.time() - 1800))      # it has to be read again
        monkeypatch.setattr(DT, "a_moment", lambda moment=DT.a_moment: moment(0.15))
        pressed.append(time.monotonic())
    CK.begin("s4")
    OF.run(work, time.time() - 60, ask, home / "session", render=False, request="Make a deck on the year",
           stopped=lambda: bool(pressed) and time.monotonic() - pressed[0] > 0.1)
    assert len(asked) == 1 and deck.read_bytes() == was
    assert "figures traced" not in CK.summary("s4")["line"] and not (home / "session" / "figures").exists()


def test_stop_during_the_repair_puts_a_half_made_one_back_and_counts_what_is_there(home):
    work = home / "work"
    _csv(work)
    deck, stop = work / "Year.pptx", []
    _hand(deck, [["Revenue", "7.6", "8.8"], *ROWS[1:]])
    was = deck.read_bytes()

    def ask(msg):
        _hand(deck, [["Revenue", "7.7", "8.8"], *ROWS[1:]])       # worse than before
        stop.append(1)
    CK.begin("s3")
    note = OF.run(work, time.time() - 60, ask, home / "session", render=False, request="Make a deck on the year", stopped=lambda: bool(stop))
    assert deck.read_bytes() == was and "Year.pptx" in note and "7 of 8 figures traced" in CK.summary("s3")["line"]


def test_stop_ends_the_second_look_after_a_repair_was_put_back(home, monkeypatch):
    """The first look says that the repair is worse and the file is put back. The look at the file put back takes too long: the turn still
    has its note and its record."""
    work = home / "work"
    _csv(work)
    deck, stop, looks, real = work / "Year.pptx", [], [], DT.look
    _hand(deck, [["Revenue", "7.6", "8.8"], *ROWS[1:]])
    was = deck.read_bytes()

    def look(*args, **kw):
        looks.append(1)
        if len(looks) == 3:                                      # the deck, the worse repair, and now the file put back
            raise core.Interrupted()
        return real(*args, **kw)
    monkeypatch.setattr(DT, "look", look)

    def ask(msg):
        _hand(deck, [["Revenue", "7.7", "8.8"], *ROWS[1:]])
        stop.append(1)
    undone = []
    note = OF.run(work, time.time() - 60, ask, home / "session", render=False, request="Make a deck on the year", stopped=lambda: bool(stop), undone=undone)
    assert deck.read_bytes() == was and undone == [str(deck)], (note, undone)
    assert (home / "session" / "qa.json").exists() and "figures traced" not in note


# ------------------------------------------------------------------------------- the chat
READER = "You are reading a complete slide deck"            # the one paid reading of the slides against each other: it finds nothing here


def _agent(home, monkeypatch, turns):
    """An agent whose model is the list of turns: each writes its files and gives its answer. seen: what the model was sent."""
    seen = []

    def post(self, base, key, body, stream):
        if str(body["messages"][0].get("content")).startswith(READER):
            say = '{"pairs":[]}'
        else:
            seen.append(body["messages"])
            say = turns.pop(0)() if turns else "Done."
        return {"choices": [{"message": {"role": "assistant", "content": say}, "finish_reason": "stop"}], "usage": {}}, False
    monkeypatch.setattr(core.Agent, "_post", post)
    a = core.Agent(str(home / "work"), mode="auto", profile="work")
    monkeypatch.setattr(a, "_chat_touched", lambda: {str(p) for p in (home / "work").glob("*.pptx")})      # as its journal books them
    return a, seen


def _last(messages):
    c = [m for m in messages if m.get("role") == "user"][-1]["content"]
    return c if isinstance(c, str) else " ".join(p.get("text", "") for p in c if isinstance(p, dict))


def test_a_figure_the_person_gave_in_the_chat_is_traced(home, monkeypatch):
    work = home / "work"
    _csv(work)

    def make():
        _hand(work / "Year.pptx", words="The company runs 45 shops and pays 37% tax")
        return "Done: Year.pptx."
    a, seen = _agent(home, monkeypatch, [make])
    CK.begin("t11")
    a.send("Make a deck from the accounts. We run 45 shops and pay 37% tax.")
    line = CK.summary("t11")["line"]
    assert len(seen) == 1 and line == CLEAN + "10 figures traced.", (len(seen), line)


def test_where_does_a_figure_come_from_is_answered_from_the_record(home, monkeypatch):
    work = home / "work"
    _csv(work)

    def make():
        _hand(work / "Year.pptx")
        return "Done: Year.pptx."
    a, seen = _agent(home, monkeypatch, [make])
    CK.begin("t12")
    a.send("Make a deck from the accounts")
    CK.begin("t13")
    a.send("Where does the 8.9 on slide 1 come from?")
    note = _last(seen[-1])
    record = Path(a.dir) / "figures" / "Year.json"
    assert "Year.pptx" in note and record.is_file() and str(record) in note, note[-1500:]
    assert sorted(x.name for x in work.iterdir() if not x.name.startswith(".")) == ["Year.pptx", "accounts.csv"]


def test_the_note_names_the_record_and_where_the_workbook_is(home):
    work = home / "work"
    sent = _csv(work)
    _hand(work / "Year.pptx")
    assert "Where does this figure" not in DS.note(str(work / "Year.pptx"), work, "Where does the 8.9 come from?", "made", kept=home / "session")
    assert _gate(home, [sent], "n1").step("Done.") == ""
    record = home / "session" / "figures" / "Year.json"
    for how in ("made", "sent", "engine"):
        note = DS.note(str(work / "Year.pptx"), work, "Where does the 8.9 on slide 1 come from?", how, kept=home / "session")
        assert str(record) in note and "Year.xlsx" in note and "Only when they ask" in note
        assert note.rstrip().endswith("ignore this note.") or how == "engine"
    line = next(x for x in record.read_text(encoding="utf-8").splitlines() if '"8.9"' in x)      # what a search for the figure gives
    assert all(x in line for x in ('"slide": 1', "accounts.csv", "line 2", "8.94")), line
    assert record.with_suffix(".xlsx").is_file()


def test_the_model_reads_the_record_without_being_asked_for_leave_and_no_other_chats(home, monkeypatch):
    a, _ = _agent(home, monkeypatch, [])
    a.mode = "ask"
    mine, other = Path(a.dir) / "figures" / "Year.json", Path(a.dir).parent / "20260101-000000-aaaa" / "figures" / "Year.json"
    for f in (mine, other):
        f.parent.mkdir(parents=True)
        f.write_text("{}", encoding="utf-8")
    assert a._outside("read_file", {"path": str(mine)}) == "" and a._outside("grep", {"path": str(mine), "pattern": "8.9"}) == ""
    assert "outside the project" in a._outside("read_file", {"path": str(other)})


def test_a_figure_at_the_end_of_a_long_brief_and_one_from_before_a_restart_are_the_persons(home, monkeypatch):
    work = home / "work"
    _csv(work)

    def make():
        _hand(work / "Year.pptx", words="The company runs 45 shops and pays 37% tax")
        return "Done: Year.pptx."
    a, _ = _agent(home, monkeypatch, [make])
    CK.begin("c1")
    a.send("Make a deck from the accounts. " + "The board meets in the north and reads every page. " * 200 + "We run 45 shops and pay 37% tax.")
    assert CK.summary("c1")["line"] == CLEAN + "10 figures traced.", CK.summary("c1")["line"]
    a.save()

    def again():
        _hand(work / "Year.pptx", words="We run 45 shops today, and the company pays 37% tax")
        return "Done."
    b, seen = _agent(home, monkeypatch, [again])
    b = core.Agent.resume(str(work), a.id, mode="auto")
    monkeypatch.setattr(b, "_chat_touched", lambda: {str(work / "Year.pptx")})
    CK.begin("c2")
    b.send("Say it in fewer words on slide 2")
    assert len(seen) == 1 and CK.summary("c2")["line"] == CLEAN + "10 figures traced.", (len(seen), CK.summary("c2")["line"])


def test_what_meshpool_wrote_to_the_model_is_not_the_persons_word():
    talk = [{"role": "user", "content": "Make a deck\n\n\u200b[meshpool] The deck has 12% in it"}, {"role": "assistant", "content": "We pay 99% tax"},
            {"role": "user", "content": "[meshpool] Before you finish: the slide says 12%"}, {"role": "user", "content": "Image returned by view: 13%"},
            {"role": "user", "content": "[Added by the user while you were working] use 9% instead"},
            {"role": "user", "content": [{"type": "text", "text": "And 45 shops"}, {"type": "image_url", "image_url": {"url": "data:"}}]}]
    said = DT.said_in(talk, ["And 45 shops"])
    assert "Make a deck" in said and "use 9% instead" in said and said.startswith("Latest message:\nAnd 45 shops") and said.count("45 shops") == 1
    assert not any(x in said for x in ("12%", "13%", "99%")) and DT.said_in([], None) == ""


def test_a_page_read_in_the_chat_is_a_source_also_in_the_turn_after(home, monkeypatch):
    work = home / "work"
    _csv(work)
    page = [{"role": "assistant", "content": None, "tool_calls": [{"id": "w1", "type": "function", "function": {"name": "fetch_url", "arguments": '{"url": "https://ports.example/2026"}'}}]},
            {"role": "tool", "tool_call_id": "w1", "content": "Port report 2026\nThe coast took 37% of all loads."}]
    turns = [lambda: _hand(work / "Year.pptx", words=OTHERS) or "Done.", lambda: _title(work / "Year.pptx", "The year held up well") or "Done."]
    a, seen = _agent(home, monkeypatch, turns)
    make = turns[0]
    turns[0] = lambda: a.messages.extend(page) or make()
    CK.begin("w1")
    a.send("Make a deck from the accounts and the port report")
    assert len(seen) == 1 and CK.summary("w1")["line"] == CLEAN + "9 figures traced.", (len(seen), CK.summary("w1")["line"])
    a.messages = [m for m in a.messages if m not in page]        # an old chat is shortened: the page is gone, the record is not
    CK.begin("w2")
    a.send("A better title for slide 1")
    assert len(seen) == 2 and CK.summary("w2")["line"] == CLEAN + "9 figures traced.", (len(seen), CK.summary("w2")["line"])


# ------------------------------------------------------------- the whole agent, with testkit/agent_model.py as the model
def _kit():
    kit = APP.parent / "testkit"
    sys.path.insert(0, str(kit))
    try:
        spec = importlib.util.spec_from_file_location("agent_model_for_the_trace", kit / "agent_model.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m
    finally:
        sys.path.remove(str(kit))


def _played(home, monkeypatch, run, steps, asked):
    """One message to the real agent over HTTP, or a list of them, one turn after the other. steps: per answer a command for the shell, or the words of the reply. Returns the reply,
    and the last message of each request of the chat. The one who answers is a script: no live result."""
    AM = _kit()
    srv = AM.Server(0, home / "model")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("MESHPOOL_BASE_URL", f"http://127.0.0.1:{srv.server_address[1]}/v1")
    stop, seen, left = threading.Event(), [], list(steps)

    def model():
        while not stop.is_set():
            for s in AM.waiting(home / "model"):
                req = AM.read(home / "model" / f"{s['n']:04d}" / "request.json")
                if s["purpose"] != "chat" or str(req["messages"][0].get("content")).startswith(READER):
                    AM.answer(home / "model", s["n"], '{"pairs":[]}', as_is=True)
                    continue
                seen.append(AM._text(req["messages"][-1].get("content")))
                step = left.pop(0) if left else "Done."
                if isinstance(step, list):
                    AM.answer(home / "model", s["n"], calls={"name": "shell", "arguments": {"command": step}})
                else:
                    AM.answer(home / "model", s["n"], step)
            time.sleep(0.05)
    t = threading.Thread(target=model, daemon=True)
    t.start()
    try:
        a = core.Agent(str(home / "work"), mode="auto", profile="work")
        CK.begin(run)
        replies = [a.send(x) for x in ([asked] if isinstance(asked, str) else asked)]
        return replies[0] if isinstance(asked, str) else replies, seen, a
    finally:
        stop.set()
        t.join(5)
        srv.shutdown()


def _build(work, *args, then=""):
    """The command that makes the owner's deck in the folder, as a model writes it."""
    (work / "facts.md").write_text(FACTS, encoding="utf-8")
    _old(work / "facts.md")
    (work.parent / "build.py").write_text(BUILD, encoding="utf-8")
    return ["bash", "-c", " ".join([f"PYTHONPATH='{SLIDES}'", f"'{sys.executable}'", f"'{work.parent / 'build.py'}'", *args]) + then]


def test_played_through_the_agent_the_wrong_deck_goes_back_once_and_ends_right(home, monkeypatch):
    work = home / "work"
    bad = _build(work, "bad")
    good = _build(work, then=" && mv good.pptx bad.pptx")
    _, seen, _ = _played(home, monkeypatch, "p1", [bad, "Here is the deck: bad.pptx.", good, "Here is the deck: bad.pptx."],
                         "Make a deck for the CEO from facts.md")
    back = [x for x in seen if "Before you finish" in x]
    assert len(back) == 1 and back[0].count("\n- ") == 3 and all(x in back[0] for x in ("12%", "24", "28.5", "facts.md")), back
    line = CK.summary("p1")["line"]
    assert line == CHARTS + "25 figures traced.", line


def test_played_through_the_agent_the_right_deck_gets_no_message(home, monkeypatch):
    work = home / "work"
    _, seen, _ = _played(home, monkeypatch, "p2", [_build(work), "Here is the deck: good.pptx."], "Make a deck for the CEO from facts.md")
    assert not [x for x in seen if "Before you finish" in x], seen[-1]
    assert CK.summary("p2")["line"] == CHARTS + "25 figures traced."


def test_played_through_the_agent_a_model_that_ignores_not_traced_is_told_once(home, monkeypatch):
    work = home / "work"
    _csv(work)
    _hand(home / "made.pptx", words=OTHERS)
    make = ["bash", "-c", f"cp '{home / 'made.pptx'}' Year.pptx"]
    reply, seen, a = _played(home, monkeypatch, "p3", [make, "Done: Year.pptx.", "Done: Year.pptx."], "Make a deck from accounts.csv")
    back = [x for x in seen if "were not found under the name they have on the slide" in x]
    assert len(back) == 1 and "37%" in back[0] and "slide 2" in back[0], back
    assert "8 of 9 figures traced. Look at slide 2." in CK.summary("p3")["line"]
    assert (Path(a.dir) / "figures" / "Year.json").is_file() and sorted(p.name for p in work.iterdir()) == ["Year.pptx", "accounts.csv"]


# ------------------------------------------------------------------------------- a right figure that the source has for another time
def _december(path, *texts, last="What comes next"):
    prs = Presentation()
    for name, lines in (("Results 2025", texts), (last, ["The new contracts start in the north"])):
        s = prs.slides.add_slide(prs.slide_layouts[5])
        s.shapes.title.text = name
        for i, t in enumerate(lines):
            s.shapes.add_textbox(Inches(1), Inches(1.6 + i), Inches(8), Inches(0.9)).text_frame.text = t
    prs.save(str(path))


@pytest.mark.parametrize("asked", [("Make a deck on December from fin.csv", "Call the second slide What we do next"), ("اعمل عرضا عن ديسمبر من fin.csv", "غيّر عنوان الشريحة الثانية")], ids=["en", "ar"])
@pytest.mark.parametrize("kept, told", [(["EUR 48.2m\nnet sales, December 2025"], False), (["EUR 48.2m\nnet sales, 2025", "December"], True)], ids=["in its own text", "in a box beside it"])
def test_played_through_the_agent_a_right_figure_for_december_stays_when_the_writer_writes_the_month_beside_it(home, monkeypatch, kept, told, asked):
    """The file has the year, the slide a month. The writer is asked whether they are the same figure, keeps its own and writes "December". In the
    figure's own text the month is read, and the person hears nothing. In a box of its own it is not: they read both values once, with the "if".
    In the turn after neither is asked about it."""
    work = home / "work"
    (work / "fin.csv").write_text("EUR m,2024,2025\nNet sales,431.2,455.1\nGross profit,170.0,181.4\nEBITDA,46.3,50.9\n", encoding="utf-8")
    _old(work / "fin.csv")
    _december(home / "first.pptx", "EUR 48.2m\nnet sales, 2025")
    _december(home / "month.pptx", *kept)
    _december(home / "next.pptx", *kept, last="What we do next")
    steps = [x for name in ("first", "month", "next") for x in (["bash", "-c", f"cp '{home / name}.pptx' Year.pptx"], "Done: Year.pptx.")]
    replies, seen, _ = _played(home, monkeypatch, "p4", steps, list(asked))
    prs = Presentation(str(work / "Year.pptx"))
    assert [s.text_frame.text for s in prs.slides[0].shapes][1:] == kept and prs.slides[1].shapes.title.text == "What we do next"          # nothing was put back or changed
    back = [x for x in seen if "[meshpool] Before you finish" in x]
    assert len(seen) == 6 and len(back) == 1, seen               # two requests for each deck, and only the first was asked about
    assert "This figure has another value elsewhere:\n- Year.pptx, slide 1 has EUR 48.2m for net sales, 2025; fin.csv, line 2 has 455.1 (EUR m).\nAre they the same figure?" in back[0], back[0]
    assert "keep it and say on the slide which" in back[0] and not re.search(r"(?i)\bwrong|\berror|mistake|correct", back[0]), back[0]
    if_one = "إذا كان المقصود بالقيمتين الرقم نفسه، فيجب تغيير إحداهما." if "ا" in asked[0] else "If both are meant to be the same figure, one of them needs changing."
    assert all((x in replies[0]) is told for x in (if_one, "48.2m", "455.1")), replies[0]
    assert not any(x in replies[1] for x in (if_one, "48.2", "455.1")), replies[1]


@pytest.mark.parametrize("short", ["Yes", "Ok", "Yes please"])
def test_a_short_answer_does_not_hide_the_older_message_that_begins_with_it(short):
    """After a restart the older messages are read from the chat: "Yes, but the budget is EUR 9.1m now" was taken for the "Yes" of today."""
    older = f"{short}, but the budget for 2026 is EUR 9.1m now, not what the file says"
    said = DT.said_in([{"role": "user", "content": older}, {"role": "assistant", "content": "Right."}, {"role": "user", "content": short}], [short])
    assert older in said and said.startswith(f"Latest message:\n{short}\n")


def test_a_message_with_its_files_is_still_the_same_message():
    typed = "Make the deck from the file"
    sent = typed + "\n\nAttached files (in /tmp/x): books.csv"
    assert DT.said_in([{"role": "user", "content": sent}], [typed]).count(typed) == 1
    assert DT.said_in([{"role": "user", "content": "Yes"}, {"role": "user", "content": "Yes"}], ["Yes", "Yes"]).count("Yes") == 2


SPOKEN = "First half income, CHF m: Zurich 75.0, Bern 43.0, Vaud 41.0, Ticino 14.5, Basel 36.0."


@pytest.mark.parametrize("talk", [[SPOKEN], ["Please make a deck about our regions.", SPOKEN], [SPOKEN, "Make the second slide shorter"]], ids=["alone", "the latest", "an older one"])
def test_figures_the_person_dictated_are_read_with_the_lines_of_the_app_around_them(home, talk):
    """look() gets what said_in() gives: "Latest message:" stood over the dictated line as its name, and none of the five was traced."""
    work = home / "work"
    prs = Presentation()
    _slide(prs, "Most regions earned about half of the year by June",
           [["Zurich", "75.0"], ["Bern", "43.0"], ["Vaud", "41.0"], ["Ticino", "14.5"], ["Basel", "36.0"]], head=["CHF m", "First half income"])
    prs.save(work / "Half.pptx")
    for words in ("\n\n".join(talk), DT.said_in([{"role": "user", "content": t} for t in talk], talk)):
        report = {"files": [{"file": "Half.pptx", "fails": []}]}
        DT.look(report, work, time.time() - 60, words=words)
        g = report["files"][0]["figures"]
        assert (g["traced"], g["total"]) == (5, 5), (words[:60], g)
