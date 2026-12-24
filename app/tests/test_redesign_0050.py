"""0.0.50 (owner, Dec 2026): "visually uplift this ppt to make it look like a McKinsey style deck with 10/10 visuals and
icons, with the whole deck". The deck was not one the engine could rebuild from a plan, so the agent hand-edited slide
XML, PowerPoint refused it (InvalidArgument) and the deck came back unchanged. A request about the look of the whole
deck now redraws every slide with the slides engine from the deck's own words, for any deck. Fictional decks only."""
from pathlib import Path

import pytest

from engines.forge import engine as E
from tests.test_deck_flow_0036 import _deck, _fake_build, _texts

pytestmark = pytest.mark.fast


@pytest.mark.parametrize("ask", [
    "I need you to visually uplift this ppt to make it look like a McKinsey style deck with 10/10 visuals and icons",
    "redesign the whole deck",
    "make the deck look more professional",
    "restyle every slide, consulting-style look",
    "make it look like BCG",
])
def test_a_request_about_the_look_of_the_whole_deck(ask):
    assert E.whole_deck_look(ask)


@pytest.mark.parametrize("ask,given", [
    ("fix the typo in the title", ""),
    ("make slide 3 look better", ""),
    ("uplift the visuals", "2"),
    ("the revenue figure on slide 4 is wrong", ""),
])
def test_one_slide_or_one_fact_is_not_a_redesign(ask, given):
    assert not E.whole_deck_look(ask, given)


def test_a_deck_the_engine_did_not_build_is_redesigned_in_place(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    proj, jobs = tmp_path / "proj", tmp_path / "jobs"
    for d in (proj, jobs / "j1-slides"):
        d.mkdir(parents=True)
    deck = _deck(proj / "Water cycle.pptx", ["The water cycle", "Evaporation", "Condensation", "Collection",
                                              "Runoff", "Why it matters"])
    fake = _fake_build("Redrawn")
    monkeypatch.setattr("engines.forge.build.build", fake)
    r = E.revise_deck("Visually uplift this deck to McKinsey style with icons", str(deck),
                      workdir=str(jobs / "j1-slides"), task_id="t", root=str(proj))
    assert r["ok"] and r.get("redesigned"), r
    assert _texts(deck) == ["Redrawn"] * 6                     # same count, saved in place of the old deck
    assert "Redesigned all 6 slides" in r["answer"] and "Undo" in r["answer"]
    assert fake.kw["research"] is False                         # its own words and figures, nothing new looked up
    assert not (fake.kw.get("brand") or {}).get("template_file")   # never the old deck's look: that is what changes


def test_a_fix_to_one_slide_of_a_foreign_deck_redraws_that_slide(tmp_path, monkeypatch):
    """It was refused ("was not built by meshpool's slides engine") until B6; pictures that go are said."""
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    proj, jobs = tmp_path / "proj", tmp_path / "jobs"
    for d in (proj, jobs / "j1-slides", jobs / "j2-slides"):
        d.mkdir(parents=True)
    deck = _deck(proj / "Board.pptx", ["Acme one", "Acme two"])
    monkeypatch.setattr("engines.forge.build.build", _fake_build("Redrawn"))
    r = E.revise_deck("Fix slide 1", str(deck), workdir=str(jobs / "j1-slides"), task_id="t", root=str(proj),
                      slides_given="1")
    assert r["ok"] and "pictures" not in r["answer"], r["answer"]
    now = _texts(deck)
    assert len(now) == 2 and "Acme one" not in now[0] and now[1] == "Acme two"
    import foreign_decks as F
    r = E.revise_deck("Fix slide 3", str(F.board(proj / "Photo.pptx")), workdir=str(jobs / "j2-slides"), task_id="t",
                      root=str(proj), slides_given="3")
    assert r["ok"] and "The pictures that were on slide 3 are not on the new version" in r["answer"], r["answer"]


def test_a_deck_outside_the_chat_folder_gets_a_redesigned_copy(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    proj, jobs, desk = tmp_path / "proj", tmp_path / "jobs", tmp_path / "Desktop"
    for d in (proj, jobs / "j1-slides", desk):
        d.mkdir(parents=True)
    deck = _deck(desk / "Pitch.pptx", ["Cover", "Problem", "Solution"])
    monkeypatch.setattr("engines.forge.build.build", _fake_build("Redrawn"))
    r = E.revise_deck("redesign the whole deck", str(deck), workdir=str(jobs / "j1-slides"), task_id="t",
                      root=str(proj))
    assert r["ok"] and _texts(deck) == ["Cover", "Problem", "Solution"]      # Undo could not put it back: a copy
    assert Path(r["artifacts"][0]).name == "Pitch (updated).pptx" and _texts(Path(r["artifacts"][0])) == ["Redrawn"] * 3


# ------------------------------------------------------------------ 0.0.50 spacing fixes from the user's decks
def test_a_bold_sentence_with_a_figure_is_bold_not_all_accent():
    from engines.forge import render as R
    assert R._segments("**64-70F is the optimal range**", True) == [("64-70F is the optimal range", "bold")]
    segs = R._segments("Output held near **30.0 million bags** while", True)
    assert ("30.0 million bags", "num") in segs


def test_a_writer_icon_from_another_set_falls_back_to_one_that_draws():
    from engines.forge import auto_icons as AI
    steps = [("cup", "Ritual in Yemen and the Ottoman world", "Coffee was drunk in the Sufi lodges"),
             ("building", "Coffee houses reach Europe", "The coffee house arrived in Europe"),
             ("rocket", "Demand explodes about 150 years later", "European demand for coffee exploded")]
    got = AI.pick(steps)
    assert got and len(set(got)) == 3


def test_process_columns_keep_their_points_and_fill_the_panel():
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge import parts as PT

    class Ctx:
        def track(self, *a, **k):
            pass

        def __getattr__(self, k):
            return None
    steps = [{"title": f"Step {k}", "text": "What happens in this step of the process.",
              "bullets": ["The first supporting point", "The second supporting point"]} for k in range(3)]
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    PT._steps_plain(Ctx(), sl, 1, steps, None, 0.5, 1.6, 8.0, 4.3, 0, {"archetype": "grid"}, 0)
    panels = [s for s in sl.shapes if s.name.startswith("ov_Step0_")]
    texts = [s.text_frame.text for s in panels]
    assert len(panels) == 3 and all(p.height / 914400 >= 3.5 for p in panels)
    assert all("second supporting point" in t for t in texts)


def test_a_rework_that_drops_most_of_the_slide_is_not_kept():
    from engines.forge import build as B
    rich = {"archetype": "challenge_matrix", "title": "The bear case needs two things",
            "rows": [{"label": f"Risk {k}", "cells": [{"lead": "A lead sentence with several words in it",
                                                       "bullets": ["Evidence one for the risk here",
                                                                   "Evidence two for the risk here"]}]}
                     for k in range(4)], "notes": "x " * 500}
    thin = {"archetype": "grid", "title": "The bear case needs two things",
            "parts": [{"type": "text", "heading": f"Risk {k}", "lead": "One line"} for k in range(4)]}
    assert B.slide_words(rich) >= 40 and B.slide_words(thin) < 0.6 * B.slide_words(rich)
    assert "notes" in B._NOT_WORDS


def test_a_redesign_says_when_it_drew_a_slide_the_user_wanted_kept(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    proj, jobs = tmp_path / "proj", tmp_path / "jobs"
    for d in (proj, jobs / "j1-slides"):
        d.mkdir(parents=True)
    deck = _deck(proj / "Board.pptx", ["Acme one", "Acme two", "Acme three"])
    monkeypatch.setattr("engines.forge.build.build", _fake_build("Redrawn"))
    r = E.revise_deck("Redesign this deck in McKinsey style, keep the last slide as it is", str(deck),
                      workdir=str(jobs / "j1-slides"), task_id="t", root=str(proj))
    assert r["ok"] and "leave slide 3 as before" in r["answer"]
