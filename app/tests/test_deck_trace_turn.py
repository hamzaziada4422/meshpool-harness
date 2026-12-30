"""The trace of a deck through the real end of a turn (office_finish.Gate, agent/core.py): what goes back, what is told once,
what stands under the reply, a follow-up, Stop, and the question where a figure comes from. The model is a script here, so
nothing in this file is a live result. No network."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.util import Inches
from trace_fixture import APP, BUILD, CSV, FACTS, HEAD, ROWS, SLIDES

sys.path.insert(0, str(APP))

from meshpool_harness import checks as CK  # noqa: E402
from meshpool_harness import office_finish as OF  # noqa: E402
from meshpool_harness.agent import core  # noqa: E402


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    for k, v in {"MESHPOOL_HOME": str(tmp_path / "home"), "MESHPOOL_MCP": str(tmp_path / "none.json"), "MESHPOOL_API_KEY": "k", "MH_OFFICE_FINISH_GATE": "1",
                 "MH_OFFICE_GATE_RENDER": "0", "MH_LOOK_REVIEWER": "0", "MH_LOOK_REVIEW": "0", "MH_GRADER": "0"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("MH_CHECK_RUN", raising=False)
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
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
    g = _gate(home, [str(work / "facts.md")], "t1")
    msg = g.step("Here is the deck.")
    assert all(x in msg for x in ("12%", "0%", "24", "29", "28.5", "25.5", "facts.md")), msg
    assert msg.count("\n- ") == 3 and "figure:wrong" not in msg, msg
    _owner(work)                                          # the repair: the right deck, under the same name
    (work / "good.pptx").replace(work / "bad.pptx")
    assert g.step("Here is the deck.") == "" and g.rounds == 1 and g.note == ""
    assert "figures traced" in CK.summary("t1")["line"] and "All" in CK.summary("t1")["line"]


def test_the_owners_right_deck_goes_through_without_a_word_on_its_figures(home):
    work = home / "work"
    _owner(work)
    g = _gate(home, [str(work / "facts.md")], "t2")
    assert g.step("Here is the deck.") == "" and g.note == "" and g.rounds == 0
    line = CK.summary("t2")["line"]
    assert "All" in line and "figures traced" in line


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
    assert g.step("Done.") == "" and g.rounds == 0 and "All 8 figures traced" in CK.summary("t5")["line"]


def test_another_agents_turn_is_traced_through_run(home):
    """harnesses/acp.py and pi_rpc.py call run(), without the chat's words or files."""
    work = home / "work"
    _csv(work)
    _hand(work / "Year.pptx")
    CK.begin("t6")
    asked = []
    note = OF.run(work, time.time() - 60, asked.append, home / "session", render=False, request="Make a deck on the year")
    assert asked == [] and note == "" and "All 8 figures traced" in CK.summary("t6")["line"]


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


def test_after_a_restart_the_record_is_there_and_a_lost_handover_is_no_fault(home, monkeypatch):
    work = home / "work"
    _owner(work)
    temp = home / "another temp"                              # the script's own notes went with the old temp folder
    temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    g = _gate(home, [str(work / "facts.md")], "t9")
    assert "the slide says" not in g.step("Done.") and "8 points" not in g.note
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
    assert len(seen) == 1 and "All" in line and "figures traced" in line, (len(seen), line)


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
