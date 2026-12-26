"""A deck meshpool built and the person then edited in PowerPoint: a follow-up in the chat ("fix the typo on slide 1", "make it
shorter") keeps what the person did, or says what is not in the new one and leaves their file. The run that made the deck and the
drawing are stand-ins; the route is the real one. Invented company."""
import json
import os
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.util import Inches

from engines.forge import engine as E
from engines.forge import units

PLAN = ["Larkfield can refinance in 2027", "Leverage falls to 3.1x by 2028", "The board is asked to approve the term sheet"]
HAND, MINE = "Agreed with legal on Monday", "Larkfield should refinance in March 2027"


def draw(path, titles):
    p = Presentation()
    for t in titles:
        p.slides.add_slide(p.slide_layouts[5]).shapes.title.text = t
    p.save(path)


def said(path):
    return "\n".join(x.text_frame.text for s in Presentation(path).slides for x in s.shapes if x.has_text_frame)


class Quiet:
    """A model that proposes nothing."""

    def chat(self, **kw):
        return {"choices": [{"message": {"content": '{"edits": []}'}, "finish_reason": "stop"}]}


@pytest.fixture()
def built(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(units._LOCAL, "words", "", raising=False)
    run, work, proj = tmp_path / "jobs" / "1-slides-a", tmp_path / "jobs" / "2-slides-b", tmp_path / "proj"
    for d in (run, work, proj):
        d.mkdir(parents=True)
    for name in ("facts.json", "storyline.json"):
        (run / name).write_text("{}")
    (run / "slides.json").write_text(json.dumps([{"title": t} for t in PLAN]))
    deck = proj / "Larkfield board pack.pptx"
    draw(deck, PLAN)
    (run / "delivered.json").write_text(json.dumps({"files": [str(deck)]}))
    drawn = []

    def build(brief, workdir, n, **kw):
        start = os.environ.get("FORGE_START_FROM")
        titles = [s["title"] for s in json.loads((Path(start) / "slides.json").read_text())] if start else [
            x for x in brief.splitlines() if x in (*PLAN, MINE)][:n]
        out = Path(workdir) / "deck.pptx"
        draw(out, [t + "." for t in titles])
        drawn.append(titles)
        return {"pptx": str(out), "calls": 0, "rounds": 0, "rules": {}, "not_checked": [], "unresolved": {}, "review": None, "panel": {"status": "off"}}
    monkeypatch.setattr("engines.forge.build.build", build)

    def ask(words, slides=""):
        return E.revise_deck(words, str(deck), workdir=str(work), task_id="t", client=Quiet(), root=str(proj), slides_given=slides)
    return deck, ask, drawn


def by_hand(deck):
    p = Presentation(deck)
    p.slides[0].shapes.title.text = MINE
    box = p.slides[0].shapes.add_textbox(Inches(1), Inches(6), Inches(4), Inches(.4))
    box.name, box.text_frame.text = "My note", HAND
    p.save(deck)


# E1 changes this route on finance/w-E1 (revise_deck is E1's); the mark goes when that work and this file are together
@pytest.mark.xfail(strict=False, reason="revise_deck draws the deck again from the old plan and loses hand edits; E1 has the fix")
@pytest.mark.parametrize("words,slides", [("Fix the typo on slide 2", "2"), ("Make it shorter", ""), ("Raccourcis la présentation", ""),
                                          ("اجعل العرض أقصر", "")])
def test_what_the_person_changed_by_hand_is_not_lost(built, words, slides):
    deck, ask, _drawn = built
    by_hand(deck)
    got = ask(words, slides)
    assert MINE in said(deck) and HAND in said(deck), got["answer"]
    for new in map(Path, got["artifacts"]):
        for theirs in (MINE, HAND):
            assert theirs in said(new) or theirs in got["answer"], got["answer"]


def test_a_deck_nobody_touched_is_revised_as_before(built):
    deck, ask, drawn = built
    got = ask("Fix the typo on slide 2", "2")
    assert got["ok"] and got["artifacts"] == [str(deck)] and drawn and said(deck).splitlines()[0] == PLAN[0] + "."
