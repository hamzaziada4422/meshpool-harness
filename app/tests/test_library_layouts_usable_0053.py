"""The slide library's layouts are offered to the slides they suit (swarm item LIBRARY, brief 8.1 point 2): on 32
reference decks no content slide was drawn from a library layout. Most slides were never offered one (the picker had no
kind for them, or a gate kept text blocks native), and a layout only took a slide of exactly its own number of parts and
its own proportions. These tests are about what is OFFERED; whether an offered layout beats the native page is still
libcheck's decision, and the picture's."""
import shutil
import sys
import warnings
from pathlib import Path

import pytest
from pptx.enum.shapes import MSO_SHAPE

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "testkit"))
warnings.filterwarnings("ignore")

from engines.forge import libcheck  # noqa: E402
from engines.forge import library_pick as LP  # noqa: E402
from tests.test_phase2_library_pick import SRC, _library, _shape, _tb  # noqa: E402

NAMES = ["Plan the route", "Book the crew", "Load the van", "Drive at night", "Unload at dawn", "Check the list",
         "Sign the form", "Send the bill"]
WORDS = ["Two people agree the stops", "Four on shift from six", "Heavy boxes go in first", "The roads are empty then",
         "The dock opens at five", "Each box has a number", "The client keeps a copy", "Paid within thirty days"]


@pytest.fixture(autouse=True)
def _default_library(monkeypatch):
    for k in ("MESHPOOL_KB", "MESHPOOL_BUILTIN_KB", "MH_PILLARS", "MH_LIBRARY_SUMMARY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("MH_LIBRARY_THUMBS", "0")


@pytest.fixture
def offered(monkeypatch):
    """offered(slide): the layouts the picker put forward for it (each one is turned down, so all are seen)."""
    def ask(slide):
        seen = []

        def judged(lib, *a, **k):
            seen.append(lib["item"])
            return ["set aside by the test"]
        monkeypatch.setattr(libcheck, "judged", judged)
        monkeypatch.setattr(LP, "native_best", lambda s: False)    # as for a client's library: every fitting layout is offered
        LP.prefer([slide])
        return seen
    return ask


def _grid(title, *parts, layout="full"):
    return {"archetype": "grid", "layout": layout, "title": title, "parts": list(parts), "source": SRC}


def _blocks(n, title="The night move works in blocks"):
    return _grid(title, *[{"type": "text", "heading": NAMES[i], "bullets": [WORDS[i]]} for i in range(n)],
                 layout={2: "halves", 3: "thirds", 4: "quarters"}[n])


def _list(n):
    return _grid("The night move rests on a few rules",
                 {"type": "badge_list", "items": [{"title": NAMES[i], "text": WORDS[i]} for i in range(n)]})


def _process(n):
    return _grid("The night move runs in order",
                 {"type": "process", "steps": [{"title": NAMES[i], "text": WORDS[i]} for i in range(n)]})


def _funnel(n):
    return {"archetype": "funnel", "title": "Few quotes become moves", "source": SRC,
            "stages": [{"label": NAMES[i], "value": str(9000 // (3 ** i) or 1), "text": WORDS[i]} for i in range(n)]}


# ---------------------------------------------------------------- slides the picker never reads
@pytest.mark.parametrize("n", [2, 3, 4])
def test_blocks_of_text_are_offered_library_layouts(offered, n):
    assert offered(_blocks(n)), "headed text blocks go to the native pillars page and no layout is ever tried"


@pytest.mark.parametrize("title", ["SWOT of the night move", "A 2x2 matrix of effort and value for the night move"])
def test_a_matrix_is_offered_library_layouts(offered, title):
    s = _blocks(4, title)
    if "SWOT" in title:
        for p, h in zip(s["parts"], ("Strengths", "Weaknesses", "Opportunities", "Threats")):
            p["heading"] = h
    assert offered(s), "a SWOT or 2x2 goes to the native pillars page and no layout is ever tried"


def test_an_executive_summary_is_offered_library_layouts(offered):
    s = {"archetype": "executive_summary", "title": "Move at night and save a third", "source": SRC,
         "points": [{"lead": NAMES[i], "bullets": [WORDS[i]]} for i in range(4)]}
    assert offered(s), LP.units_of(s)


def test_a_challenge_matrix_is_offered_library_layouts(offered):
    s = {"archetype": "challenge_matrix", "title": "Three risks and what we do about each", "source": SRC,
         "columns": ["Risk", "Exposure", "Mitigation"],
         "rows": [{"label": NAMES[i], "cells": [{"lead": WORDS[i]}, {"lead": WORDS[i + 3]}]} for i in range(3)]}
    assert offered(s), LP.units_of(s)


# ---------------------------------------------------------------- 3 to 8 items
@pytest.mark.parametrize("n", range(3, 9))
def test_a_list_of_3_to_8_points_is_offered_library_layouts(offered, n):
    assert offered(_list(n)), (LP.units_of(_list(n)) or ["no kind"])[0]


@pytest.mark.parametrize("n", range(3, 9))
def test_a_process_of_3_to_8_steps_is_offered_library_layouts(offered, n):
    assert offered(_process(n)), LP.LAST


@pytest.mark.parametrize("n", range(3, 7))
def test_a_funnel_of_3_to_6_stages_is_offered_library_layouts(offered, n):
    assert offered(_funnel(n)), LP.LAST


def test_a_venn_of_three_sets_is_offered_library_layouts(offered):
    s = {"archetype": "venn", "title": "The best dock is cheap, close and open at night", "source": SRC,
         "sets": [{"title": t, "text": WORDS[i]} for i, t in enumerate(("Cheap", "Close", "Open"))],
         "overlap": {"title": "Two docks fit", "text": "Mill Quay and East Gate"}}
    assert offered(s), LP.LAST


@pytest.mark.parametrize("n", range(3, 7))
def test_a_timeline_of_3_to_6_dates_is_offered_library_layouts(offered, n):
    s = _grid("The night move starts in spring", {"type": "timeline", "milestones": [
        {"date": f"Q{i % 4 + 1} {2026 + i // 4}", "label": WORDS[i]} for i in range(n)]})
    assert offered(s), LP.LAST


# ---------------------------------------------------------------- words the picker itself leaves behind
def test_a_heading_over_a_part_does_not_rule_every_layout_out(offered):
    """units_of() reads a part's steps and not its heading, then drops() refuses the layout for the missing heading."""
    bare = _process(5)
    headed = _process(5)
    headed["parts"][0]["heading"] = "Moving night"
    assert offered(bare) and offered(headed), LP.LAST


def test_a_numbered_agenda_is_offered_library_layouts(offered):
    """The section numbers a brief carries ("no": "2") are not words a layout has to hold: it numbers its own rows."""
    s = {"archetype": "agenda", "title": "What we cover", "source": SRC,
         "sections": [{"no": str(i + 1), "title": NAMES[i], "detail": WORDS[i]} for i in range(5)]}
    bare = {**s, "sections": [{k: v for k, v in x.items() if k != "no"} for x in s["sections"]]}
    assert offered(bare) and offered(s), LP.LAST


def test_a_layout_with_no_room_for_the_words_is_followed_by_the_next(monkeypatch, offered):
    """The first layout that leaves words out ended the search; the next ones may hold them."""
    real, first = LP.drops, []

    def drops(whole, drawn):
        if isinstance(drawn, dict) and drawn.get("item"):
            first.append(drawn["item"])
            if drawn["item"] == first[0]:
                return ["words"]
        return real(whole, drawn)
    monkeypatch.setattr(LP, "drops", drops)
    seen = offered(_process(5))
    assert first and seen and first[0] not in seen, first


def test_the_sketch_only_finds_layouts_the_picker_takes():
    """Five of five layouts found for a four-date timeline were ones the picker refuses (marked unusable in the
    library, usable in the labels), so the search stopped with nothing."""
    from engines.forge import kb
    from engines.forge import sketch as SK
    s = _grid("The night move starts in spring", {"type": "timeline", "milestones": [
        {"date": f"Q{i + 1} 2026", "label": WORDS[i]} for i in range(4)]})
    fits = [kb.item(c["item"]) for c in SK.plan(s)["found"] if c["fits"]]
    refused = [it["id"] for it in fits if it.get("usable") == 0 or (it.get("quality") or 9) <= 2]
    assert fits and not refused, refused


# ---------------------------------------------------------------- one layout, content that grows or shrinks
def _cards(n, height):
    """n cards in a row over the page's width, `height` inches tall."""
    def build(prs):
        sl = prs.slides.add_slide(prs.slide_layouts[5])
        sl.shapes.title.text = "Process kit"
        w = 11.8 / n
        for i in range(n):
            x = 0.75 + i * w
            _shape(sl, MSO_SHAPE.RECTANGLE, x, 2.0, w - 0.2, 0.08, (0x1F, 0x4E, 0x79))
            _tb(sl, x, 2.15, w - 0.3, 0.5, "Sample step", 16, True)
            _tb(sl, x, 2.7, w - 0.3, height - 0.7, "Lorem ipsum dolor sit amet, consectetur adipiscing elit", 14)
        _tb(sl, 0.5, 7.0, 3, 0.3, "Keywords: process, steps", 8)
    return build


def _as_built_in(tmp_path, monkeypatch, **layouts):
    """These layouts as the library that ships with meshpool. (The user's own pages are already re-counted and spread
    over the body by client_pages.py; the 796 layouts that ship are not.)"""
    from engines.forge import kb
    monkeypatch.setenv("MESHPOOL_BUILTIN_KB", "off")
    _library(tmp_path, monkeypatch, **layouts)
    shutil.move(str(kb.location()), str(tmp_path / "built-in"))
    monkeypatch.setenv("MESHPOOL_BUILTIN_KB", str(tmp_path / "built-in"))
    assert [o for o, _ in kb.roots()] == [kb.BUILTIN]


@pytest.mark.parametrize("n", [3, 4, 5, 6])
def test_a_layout_of_four_parts_takes_three_to_six(tmp_path, monkeypatch, offered, n):
    _as_built_in(tmp_path, monkeypatch, zz_cards=_cards(4, 4.6))
    assert offered(_process(n)), "only a layout of exactly the slide's number of parts is offered"


def test_a_low_wide_row_grows_to_the_body(tmp_path, monkeypatch, offered):
    """A row 11.8 in wide and 2.2 in tall is a good layout for a 5 in body: its cards grow, it is not refused."""
    _as_built_in(tmp_path, monkeypatch, zz_low=_cards(4, 2.2))
    assert offered(_process(4)), LP.WHY


@pytest.mark.parametrize("n", [6, 7, 8])
def test_the_native_page_draws_every_step(n):
    """The page a layout is measured against shows all its steps: the seventh and eighth are cut, and only a build remark says so."""
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge import parts as P, render as R
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    slide = _process(n)
    part = slide["parts"][0]
    P.p_process(R.Ctx({}), sl, 1, part, (R.LEFT, R.BODY_Y, R.RIGHT - R.LEFT, R.BODY_B - R.BODY_Y), "editorial", 1, slide, None)
    shown = " ".join(sh.text_frame.text for sh in sl.shapes if sh.has_text_frame)
    assert [st["title"] for st in part["steps"] if st["title"] not in shown] == []


# ---------------------------------------------------------------- what counts as a library slide
def test_a_styled_chart_or_table_is_not_a_library_slide():
    import deck_library_audit as A
    chart = {"archetype": "bar_takeaway", "title": "Nights are cheaper", "chart": {
        "kind": "bar", "categories": ["Day", "Night"], "series": [{"name": "Cost", "values": [9, 6]}], "unit": "$k"}}
    table = {"archetype": "table_focus", "title": "Nights are cheaper",
             "table": {"columns": ["Shift", "Cost"], "rows": [["Day", "9"], ["Night", "6"]]}}
    got = [A.classify(chart, chart, "bar_takeaway", [], [True]), A.classify(table, table, "table_focus", [], [], [True])]
    assert [g["library"] for g in got] == [False, False], "a preset's colours on a native chart is not a library layout"
    drawn = A.classify(_process(4), {"archetype": "library", "item": "x"}, "library", [], [])
    assert drawn["library"] is True
