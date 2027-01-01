"""0.0.47 stress test: a chat made water_cycle_mckinsey.pptx, showed its card with an Open button, and said in the same
turn "I could not find a usable file for: deck.pptx (it does not exist)" and "No slide file was made, so there is
nothing to open." The office check line also named a rule by its code, "(P20)".

A working name ("deck.pptx") is not a lost file when a file of its kind was delivered. A second file that was promised
and never made still is, and with nothing delivered both lines still show."""
import os
import re
import sys
import threading
import time
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from meshpool_harness import office_finish as OF  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402
from meshpool_harness.core import deliver as DL  # noqa: E402
from test_wf_ui018 import _fake_chat, app, page  # noqa: E402,F401

MADE = "water_cycle_mckinsey.pptx"
ASK = "make a 5 slide deck on the water cycle"


def _office(p: Path) -> str:
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
    return p.name


def _missing(tmp_path, reply, made=(MADE,), asked=ASK):
    good, _ = DL.verified([_office(tmp_path / m) for m in made], tmp_path)
    return DL.claims_missing(reply, tmp_path, good, asked)


# ------------------------------------------------------------------------------------------ which names are drafts
@pytest.mark.parametrize("reply", [
    "Created water_cycle_mckinsey.pptx. I built deck.pptx first and checked it.",
    "I saved deck.pptx with five slides.",
    "I built the deck as deck_final.pptx and saved it as water_cycle_mckinsey.pptx.",
    "- Saved `presentation.pptx`, renamed to `water_cycle_mckinsey.pptx`",
    # a draft by its name, whatever the topic
    "I built water_cycle_draft.pptx first and checked it.",
    "I built water_cycle_v1.pptx first and checked it.",
    "I built tmp_water.pptx first and checked it.",
    "I built wm_draft.pptx first, then finished it.",
    "I built water_cycle_draft.pptx, then water_cycle_v1.pptx, and saved water_cycle_mckinsey.pptx.",
    "I built it as deck (1).pptx.",
    "I saved it as water_cycle_mckinsey (2).pptx.",
    # "also", "then" and "three decks" about something else than a second file
    "I generated deck.pptx and also checked every slide.",
    "I also checked the figures against the source, then built deck.pptx.",
    "I made a second pass over the text and saved deck.pptx.",
    "I built deck.pptx, rendered each slide as well, and saved the result.",
    "I built deck.pptx, then exported water_cycle_mckinsey.pptx.",
    "I built deck.pptx from three decks you attached.",
    "I generated deck.pptx with a second version of slide 3.",
    "Created water_cycle_mckinsey.pptx (12 slides), built from deck.pptx.",
])
def test_a_working_name_is_not_missing_when_a_deck_was_delivered(tmp_path, reply):
    assert _missing(tmp_path, reply) == []


@pytest.mark.parametrize("reply,want", [
    ("I created water_cycle_mckinsey.pptx and carbon_cycle.pptx.", "carbon_cycle.pptx"),            # a named result
    ("I created carbon_cycle.pptx.", "carbon_cycle.pptx"),
    ("I created water_cycle_mckinsey.pptx and deck.pptx.", "deck.pptx"),                             # two files listed
    ("Saved two files:\n- Saved water_cycle_mckinsey.pptx\n- Saved deck.pptx", "deck.pptx"),
    ("I created water_cycle_mckinsey.pptx. I also saved a short version as deck.pptx.", "deck.pptx"),
    ("Both decks are saved. The short one is saved in deck.pptx.", "deck.pptx"),
    ("I created water_cycle_mckinsey.pptx and carbon_cycle_draft.pptx.", "carbon_cycle_draft.pptx"),
    ("I saved water_cycle_mckinsey.pptx, then created deck.pptx.", "deck.pptx"),                     # after the deck
    ("I saved deck.pptx for the team, then saved water_cycle_mckinsey.pptx for the board.", "deck.pptx"),
    ("I also created deck.pptx.", "deck.pptx"),
    ("I created deck.pptx as well.", "deck.pptx"),
    ("The appendix is saved separately in deck.pptx.", "deck.pptx"),
    ("I created carbon_cycle (1).pptx.", "carbon_cycle (1).pptx"),
    ("I made a second version of the deck, saved as deck_v2.pptx.", "deck_v2.pptx"),
    ("I saved deck2.pptx.", "deck2.pptx"),                                                           # one of several
    ("I saved the speaker notes in document.docx.", "document.docx"),                                # another kind
])
def test_a_second_file_that_was_promised_and_not_made_is_still_reported(tmp_path, reply, want):
    assert _missing(tmp_path, reply) == [want]


@pytest.mark.parametrize("name", ["market_v2.pptx", "market_draft.pptx", "board_v2.pptx", "plan_v3.pptx", "tmp_market.pptx",
                                  "market sales draft.pptx"])
def test_a_draft_of_another_topic_is_still_reported(tmp_path, name):
    for reply in ("I created sales.pptx. The market deck is saved in `%s`.", "I created sales.pptx.\n\nI updated the plan "
                  "and saved it as `%s`."):
        assert _missing(tmp_path, reply % name, made=("sales.pptx",), asked="make the decks") == [name]


def test_one_delivered_deck_does_not_excuse_two_working_names(tmp_path):
    assert len(_missing(tmp_path, "I saved deck.pptx for the board.\nI saved slides.pptx for the team.")) == 1


def test_a_working_name_the_person_asked_for_is_reported(tmp_path):
    assert _missing(tmp_path, "I saved deck.pptx.", asked="save it as deck.pptx") == ["deck.pptx"]
    assert _missing(tmp_path, "I saved deck.pptx.", asked="make two decks on the water cycle") == ["deck.pptx"]
    assert _missing(tmp_path, "I read the three documents and saved deck.pptx.",
                    asked="make a deck from these three documents") == []
    assert _missing(tmp_path, "I saved water_cycle_draft.pptx.", asked="a deck, saved as water cycle draft") == [
        "water_cycle_draft.pptx"]
    assert _missing(tmp_path, "I saved board_v2.pptx.", asked="make a v2 of the board deck") == ["board_v2.pptx"]
    assert _missing(tmp_path, "I saved water_cycle_draft.pptx.", asked="make a draft deck on the water cycle") == []
    hidden = ASK + "\n\n\u200b[meshpool] Save it under the name the user gave, not deck.pptx. Two decks are two calls."
    assert _missing(tmp_path, "I saved deck.pptx.", asked=hidden) == []


def test_the_name_reported_is_whole(tmp_path):
    assert DL.claims_missing("I built it as deck (1).pptx.", tmp_path, [], ASK) == ["deck (1).pptx"]


def test_with_nothing_delivered_the_working_name_is_reported(tmp_path):
    assert DL.claims_missing("I saved deck.pptx.", tmp_path, [], ASK) == ["deck.pptx"]


# ------------------------------------------------------------------------------- the whole turn, as the server sends it
def _turn(tmp_path, monkeypatch, steps, reply, made=(), ask=ASK, mark=None, t0=None, earlier=()):
    """One finished turn through Session._deliver_files, and the agent's own check of its reply. (files event, note)"""
    from meshpool_harness.ui import agent_api as A
    s = object.__new__(A.Session)
    s.lock, s.workdir, s._fs_mark = threading.RLock(), str(tmp_path), mark or {}
    s._turn_t0 = t0 or time.time()
    s.events = [{"type": "user", "text": "hi"}, *earlier, {"type": "user", "text": ask}, *steps, {"type": "assistant", "text": reply}]
    for m in made:
        _office(tmp_path / m)
    sent = []
    s.emit = sent.append
    s.attachments_dir = lambda: tmp_path / "att"
    s._deliver_files()
    return next((e for e in sent if e["type"] == "files"), None)


def _wrote(name):
    return {"type": "tool_start", "name": "write_file", "summary": name}


def _ran(cmd, out=""):
    return [{"type": "tool_start", "name": "bash", "summary": cmd},
            {"type": "tool_end", "name": "bash", "ok": True, "output": out}]


REPLY = "Created water_cycle_mckinsey.pptx. It started as deck.pptx, which I built and checked."


def test_the_turn_of_the_report_delivers_the_deck_and_nothing_else_is_said(tmp_path, monkeypatch):
    ev = _turn(tmp_path, monkeypatch, _ran("python make.py", "Saved deck.pptx"), REPLY, [MADE])
    assert [f["name"] for f in ev["files"]] == [MADE] and not ev["broken"] and not ev["missing"], ev


def test_a_file_a_step_renamed_is_not_lost(tmp_path, monkeypatch):
    steps = _ran("python make.py", "Saved cycle_v1.pptx") + _ran(f"mv cycle_v1.pptx {MADE}")
    ev = _turn(tmp_path, monkeypatch, steps, f"Created {MADE}.", [MADE])
    assert not ev["broken"] and not ev["missing"], ev


def test_a_named_file_a_step_said_it_saved_and_that_is_gone_is_reported(tmp_path, monkeypatch):
    ev = _turn(tmp_path, monkeypatch, _ran("python make.py", "Saved carbon_cycle.pptx") + _ran("ls; mv notes.txt old.txt"),
               f"Created {MADE}.", [MADE])
    assert [b["path"] for b in ev["broken"]] == ["carbon_cycle.pptx"], ev


def _old(p, days=30):
    """An old file: written and put there long before the turn (its other time cannot be set, so the turn is later)."""
    p.parent.mkdir(parents=True, exist_ok=True)
    _office(p)
    os.utime(p, (time.time() - days * 86400,) * 2)
    return time.time() + 5


@pytest.mark.parametrize("where", ["home/Downloads", "home/Desktop", "p/archive"])
def test_an_old_file_of_the_same_name_does_not_hide_a_lost_one(tmp_path, monkeypatch, where):
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    root = tmp_path / "p"
    root.mkdir()
    t0 = _old(tmp_path / where / "q3_report.docx")
    ev = _turn(root, monkeypatch, _ran("python mk.py", "Saved q3_report.docx"), "Your report is ready.",
               ask="write a word report", mark=DL.snapshot(root), t0=t0)
    assert ev and [b["path"] for b in ev["broken"]] == ["q3_report.docx"], ev


@pytest.mark.parametrize("said,lost", [
    ("File: report.docx\n12 pages", False), ("Output: report.docx", False),                  # only read
    ("Saved report.docx", True), ("Output file written to report.docx", True), ("File created: report.docx", True)])
def test_a_file_in_a_subfolder_that_a_step_only_read_is_not_missing(tmp_path, monkeypatch, said, lost):
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    root = tmp_path / "p"
    t0 = _old(root / "data" / "report.docx")
    ev = _turn(root, monkeypatch, _ran("cd data && python x.py", said), "The report says sales grew.",
               ask="what does the report say?", mark=DL.snapshot(root), t0=t0)
    assert [b["path"] for b in (ev or {"broken": []})["broken"]] == (["report.docx"] if lost else []), ev
    gone = _turn(tmp_path / "home2", monkeypatch, _ran("python x.py", said), "Done.", ask="check it", t0=t0)
    assert [b["path"] for b in gone["broken"]] == ["report.docx"]                         # nowhere at all: still said


def test_a_claim_is_not_made_good_by_an_old_download_but_by_one_of_this_chat(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    root, f = tmp_path / "p", tmp_path / "home" / "Downloads" / "q3_report.docx"
    root.mkdir()
    t0 = _old(f)
    say = "I saved q3_report.docx to your Downloads."
    assert _turn(root, monkeypatch, [], say, mark=DL.snapshot(root), t0=t0)["missing"] == ["q3_report.docx"]
    before = [{"type": "files", "files": [{"name": f.name, "abs": str(f), "inside": False}]}]      # an earlier turn's
    assert _turn(root, monkeypatch, [], say, mark=DL.snapshot(root), t0=t0, earlier=before) is None
    assert _turn(root, monkeypatch, [], say, mark=DL.snapshot(root)) is None                      # saved in this turn


@pytest.mark.parametrize("ask,reply,missing", [
    ("where is the deck?", "I built deck.pptx first, then checked it.", []),
    ("where is the deck?", "Your deck is water_cycle_mckinsey.pptx. I built water_cycle_draft.pptx first and checked it.", []),
    ("where is the deck?", "Created water_cycle_mckinsey.pptx (12 slides), built from deck.pptx.", []),
    # a new file is the matter of this turn: the earlier deck does not stand for it
    ("make a deck on the carbon cycle", "I built deck.pptx first, then checked it.", ["deck.pptx"]),
    ("go ahead", "I created deck.pptx.", ["deck.pptx"]),
    ("go ahead", "I created deck.pptx, then checked every slide.", ["deck.pptx"]),
    ("where is the deck?", "I built carbon_draft.pptx first.", ["carbon_draft.pptx"]),
    ("where is the deck?", "I built document.docx first.", ["document.docx"]),
])
def test_a_deck_of_an_earlier_turn_stands_for_the_working_name_it_was_built_under(tmp_path, monkeypatch, ask, reply, missing):
    f = tmp_path / MADE
    _office(f)
    row = {"name": MADE, "abs": str(f), "path": MADE, "inside": True, "new": True}
    go = lambda **k: _turn(tmp_path, monkeypatch, [], reply, ask=ask, mark=DL.snapshot(tmp_path), t0=time.time() + 5,  # noqa: E731
                           earlier=[{"type": "files", "files": [dict(row, **k)]}])
    ev = go()
    assert (ev or {"missing": []})["missing"] == missing, ev
    names = re.findall(r"[a-z_]*(?:deck|draft|document)\.\w+", reply)
    assert go(new=False)["missing"] == names                                              # that turn only read it
    f.unlink()
    assert set(names) <= set(go()["missing"])                                             # it is gone too


def test_a_damaged_working_file_is_reported_even_next_to_a_delivered_deck(tmp_path, monkeypatch):
    (tmp_path / "deck.pptx").write_bytes(b"")
    ev = _turn(tmp_path, monkeypatch, [_wrote("deck.pptx")], f"Created {MADE}.", [MADE])
    assert [b["why"] for b in ev["broken"]] == ["it is empty"], ev


def test_with_nothing_delivered_the_turn_still_says_so_once(tmp_path, monkeypatch):
    ev = _turn(tmp_path, monkeypatch, _ran("python make.py", "Saved deck.pptx"), "I created deck.pptx.")
    names = [b["path"] for b in ev["broken"]] + ev["missing"]
    assert names == ["deck.pptx"] and not ev["files"], ev


# The turn read the person's own deck ("File: /x/brief.pptx") and never made the new one: the file it read was counted
# as delivered and hid the missing deck.
READ_ONLY = "I created deck.pptx with five slides."


@pytest.mark.parametrize("where", ["outside the folder", "in the folder"])
def test_a_deck_the_turn_only_read_does_not_stand_for_the_missing_one(tmp_path, monkeypatch, where):
    root = tmp_path / "p"
    root.mkdir()
    brief = (root if where == "in the folder" else tmp_path) / "brief.pptx"
    _office(brief)
    ev = _turn(root, monkeypatch, _ran("python read.py", f"File: {brief}\n12 slides"), READ_ONLY,
               ask="make a deck like brief.pptx", mark=DL.snapshot(root), t0=time.time() + 5)
    assert ev["missing"] == ["deck.pptx"], ev
    assert [(f["name"], f["new"]) for f in ev["files"]] == [("brief.pptx", False)]        # its card stays


def test_a_deck_the_turn_changed_or_saved_outside_the_folder_does(tmp_path, monkeypatch):
    root = tmp_path / "p"
    root.mkdir()
    _office(root / "brief.pptx")
    mark = {"brief.pptx": (1, 1)}                                             # what it was before this turn
    ev = _turn(root, monkeypatch, _ran("python improve.py", "Saved brief.pptx"), READ_ONLY, ask="improve brief.pptx", mark=mark)
    assert ev["files"][0]["new"] and not ev["missing"], ev
    out = tmp_path / "Downloads" / "cycle.pptx"
    out.parent.mkdir()
    _office(out)
    ev = _turn(root, monkeypatch, _ran("python make.py", f"Saved {out}"), READ_ONLY, mark=DL.snapshot(root))
    assert ev["files"][0]["new"] and not ev["missing"], ev


# --------------------------------------------------------------------------------------------- the lines on the page
PLAY = """([evs, turns]) => {
    S.cur.view.turns = []; S.cur.view.state = "idle";
    let i = 0;
    for (const e of evs) { if (e.type === "checkpoint") S.cur.view.turns = turns; applyEv({...e, i: i++}); }
    return {warn: [...document.querySelectorAll("#col .note.warn")].map(n => n.textContent).join(" "),
            miss: [...document.querySelectorAll("#col .pvmiss")].filter(n => !n.hidden).map(n => n.textContent).join(" "),
            cards: document.querySelectorAll("#col .deckres010").length};
}"""


def _play(page, cid, files, extra=(), order="card first", turns=None):
    _fake_chat(page, cid, view={"workdir": page.app["work"]})
    turns = turns if turns is not None else [{"n": 1, "changed": [{"path": f["path"], "status": "added"} for f in files["files"] if f["inside"]]}]
    card = {"type": "deck_preview", "deck": MADE, "rel": MADE, "slides": 5, "images": [], "checks": "", "details": []}
    end, cp = {"type": "turn_end"}, {"type": "checkpoint", "turns": turns}
    cards = [card] if "card" in extra else []
    tail = [end, *cards, cp] if order == "card first" else [end, cp, *cards]
    evs = [{"type": "user", "text": ASK}, {"type": "assistant", "text": REPLY}, {"type": "files", **files}, *tail]
    return page.evaluate(PLAY, [evs, turns])


def _row(inside=True):
    return {"path": MADE if inside else "/elsewhere/" + MADE, "name": MADE, "size": 9, "inside": inside, "abs": "/x/" + MADE}


@pytest.mark.parametrize("order", ["card first", "card last"])
def test_a_deck_with_its_own_card_is_not_called_not_made(page, tmp_path, monkeypatch, order):
    ev = _turn(tmp_path, monkeypatch, _ran("python make.py", "Saved deck.pptx"), REPLY, [MADE])
    files = {k: ev[k] for k in ("files", "broken", "missing")}
    got = _play(page, "t-0052-" + order[-5:], files, ["card"], order)
    assert got == {"warn": "", "miss": "", "cards": 1}, got
    assert page.errors == [], page.errors


def test_a_deck_saved_outside_the_folder_counts_as_made(page):
    got = _play(page, "t-0052-out", {"files": [_row(False)], "broken": [], "missing": []})
    assert got["warn"] == "" and got["miss"] == "", got


@pytest.mark.parametrize("inside", [False, True])
def test_a_deck_the_turn_only_read_is_not_the_slide_file_that_was_made(page, inside):
    row = dict(_row(inside), new=False)
    got = _play(page, f"t-0052-read-{inside}", {"files": [row], "broken": [], "missing": ["deck.pptx"]}, turns=[])
    assert "no such file was saved" in got["warn"] and "No slide file was made" in got["miss"], got


def test_with_nothing_delivered_both_lines_still_show(page, tmp_path, monkeypatch):
    ev = _turn(tmp_path, monkeypatch, _ran("python make.py", "Saved deck.pptx"), "I created deck.pptx.")
    got = _play(page, "t-0052-none", {k: ev[k] for k in ("files", "broken", "missing")})
    assert "no such file was saved" in got["warn"] and "No slide file was made" in got["miss"], got


# ------------------------------------------------------------------------------------------------- no internal codes
CODE = re.compile(r"\b[PX]\d{1,2}\b")
REPORT = {"files": [{"file": MADE, "tool": "check_deck", "unchecked": [], "error": "", "mine": True, "fails": [
    {"rule": "P20", "message": "Slide 2: the title wraps to three lines (P20)", "scope": "content"},
    {"rule": "P13", "message": "Slide 3 has a figure with no source", "scope": "content"}]}]}


def test_the_office_check_line_names_no_rule_code():
    assert OF.answer_note(REPORT) == ""                                # small points: under "Checked" in the footer (item QR)
    msg = OF.fix_message({"files": [dict(f, engine_built=False) for f in REPORT["files"]]})
    assert "the title wraps to three lines" in msg and not CODE.search(msg), msg


def test_the_review_line_names_no_rule_code(tmp_path):
    a = Agent(str(tmp_path), mode="auto")
    out = a._review_closing({"review": {"fails": {}, "polish": 1, "held": [
        ("presentation", "deck.pptx: [P20] Slide 2: the title wraps"), ("presentation", "model.xlsx: [md:units] mixed units")]}},
        "Done.")
    assert out == "Done.", out                                          # the reply says nothing of them (item QR)


def test_the_receipt_names_no_rule_code(tmp_path, monkeypatch):
    from engines.forge import integrity as I
    from pptx import Presentation
    p = tmp_path / MADE
    Presentation().save(p)
    from engines.forge import validate_pptx as V
    monkeypatch.setattr(V, "validate", lambda *a, **k: {"failures": [
        {"rule": "P20", "status": "fail", "severity": "error", "message": "Slide 2: the title wraps (P20)", "slide": 2},
        {"rule": "P1", "status": "fail", "severity": "error", "message": "Slide 3: two texts lie over each other (P1)", "slide": 3}]})
    r = I.final_gate(p)
    # what is wrong and where, without the rule's code; a title on two lines is a matter of taste and is not named (0.0.55)
    assert r["status"] == "fail" and r["why"] == "1 problem: Slide 3: two texts lie over each other", r
    assert r["problems"] == ["Slide 3: two texts lie over each other"]


ATT = "\n\nAttached files (in this chat's folder): model.xlsx"


@pytest.mark.parametrize("ask,want", [
    ("Make a five slide board deck from this workbook" + ATT, "no_slide"),
    ("Make a five slide board deck" + ATT, "no_slide"),
    ("Turn my Q3 spreadsheet into a deck", "no_slide"),
    ("Make a deck based on model.xlsx", "no_slide"),
    ("Build slides using the attached Excel file", "no_slide"),
    ("What does this workbook say about margins?" + ATT, ""),
    ("Summarise the deck in three lines", ""),
    ("Convert this deck into an Excel file", "no_excel"),
    ("Build a DCF for the company", "no_excel"),
    ("Using Excel, make a budget", "no_excel"),
    ("Read the report and build a spreadsheet", "no_excel"),
    ("Review it and make a deck", "no_slide"),
    ("Put the figures from the PDF in a workbook", "no_excel"),
    ("Make a board deck and save the numbers as plan.xlsx", "no_excel"),
    ("Make a deck and a spreadsheet from the report", "no_excel"),
])
def test_a_file_the_request_works_from_is_not_one_it_asks_for(page, ask, want):
    """A deck made from an attached workbook was followed by "No Excel file was made"."""
    assert page.evaluate("a => (PV_EXPECT.find(x => x.ask.test(pvAskText(a))) || {key: ''}).key", ask) == (want and "turn." + want)


def test_a_deck_made_from_a_workbook_has_no_line_about_excel(page, monkeypatch):
    monkeypatch.setitem(globals(), "ASK", "Make a five slide board deck from this workbook" + ATT)
    got = _play(page, "t-0052-src", {"files": [_row()], "broken": [], "missing": []})
    assert got["miss"] == "", got


def test_the_cards_do_not_cover_the_line_above_them(page):
    gap = page.evaluate("""() => { const d = document.createElement('div'); d.innerHTML = '<div class="pvmiss note">x</div><div class="pvcards"><b>y</b></div>';
        document.querySelector('#col').append(d); const [a, b] = [...d.children].map(x => x.getBoundingClientRect()); d.remove(); return b.top - a.bottom; }""")
    assert gap >= 0, gap
