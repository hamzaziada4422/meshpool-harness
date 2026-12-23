"""Type and words on the page: a unit is said once, no line ends inside a range, a unit or a hyphenated word, and words
are not at the smallest size on a page with room to spare."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from pptx import Presentation

from engines.forge import render as R
from engines.forge import unit_style as US
from engines.forge import whitespace as WS
from engines.forge.common import find_soffice, soffice_convert

KB = Path(__file__).parent / "fixtures" / "forge_kb_briefs"


def _chart(unit, cats=("2023", "2024", "2025"), vals=(12, 14, 19), name="Value", kind="column"):
    return {"kind": kind, "categories": list(cats), "series": [{"name": name, "values": list(vals)}], "unit": unit}


# ------------------------------------------------------------------ a unit is said once
SAME = [("Run-rate savings, USD million", "$M"), ("Operating profit, EUR million, 2024 to 2025", "€M"),
        ("Retail price, USD", "$"), ("Net debt, $ billion", "$bn"), ("Rent, SAR thousand", "SAR k"),
        ("Wages, €k a month", "EUR thousand"), ("Household waste recycled, thousand tonnes", "kt"),
        ("Energy use by system, GWh a year", "gigawatt-hours"), ("Electricity, megawatt-hours", "MWh"),
        ("Passenger journeys, millions", "million journeys"), ("Units sold, thousand, year 1", "thousand units"),
        ("Cost of new solar, US dollars per megawatt-hour", "$/MWh"), ("Average wait, minutes", "min")]


@pytest.mark.parametrize("head,unit", SAME)
def test_a_heading_that_names_the_unit_in_other_words_is_left_alone(head, unit):
    assert US.name_units({"subtitle": head, "chart": _chart(unit)})["subtitle"] == head
    part = {"type": "chart", "heading": head, "chart": _chart(unit)}
    assert US.name_units({"parts": [part]})["parts"][0]["heading"] == head


@pytest.mark.parametrize("head,unit,want", [
    ("Revenue by region", "$M", "$M"), ("Capex in USD, 2025", "$M", "M"), ("Million-user apps by country", "$M", "$M"),
    ("Minutes of the March meeting: cost", "€k", "€k"), ("Energy use by site", "GWh", "GWh"),
    ("Waste by site", "t", ", t"), ("Admin time by team", "min", "min")])
def test_a_heading_that_does_not_name_the_unit_still_gets_it(head, unit, want):
    got = US.name_units({"subtitle": head, "chart": _chart(unit)})["subtitle"]
    assert got.startswith(head) and want in got[len(head):], got


def test_no_reference_deck_says_a_unit_twice():
    """Every chart of these decks has its unit in its heading already: 16 of 112 slides got it a second time."""
    twice = []
    for f in sorted(KB.glob("*/slides.json")):
        for i, s in enumerate(json.loads(f.read_text()), 1):
            a = US.big_units(R.hoist_payload(s))
            b = US.name_units(a)
            if a.get("subtitle") != b.get("subtitle"):
                twice.append((f.parent.name, i, b["subtitle"]))
    assert not twice, twice


# ------------------------------------------------------------------ where a line may end
def _closing(*actions):
    return {"archetype": "closing", "title": "Agree the plan and name a lead for each step", "steps": [
        {"action": a, "detail": "The lead reports on it every month.", "milestones": ["First report"], "owner": "Chair",
         "timing": "March 2026"} for a in actions]}


def _points(take, *bullets):
    return {"archetype": "column_trend", "title": "Tonnes recycled doubled in five years", "subtitle": "Waste recycled, kt",
            "chart": _chart("kt", ("2020", "2021", "2022", "2023", "2024", "2025"), (41, 46, 55, 63, 74, 83)),
            "takeaway": {"text": take}, "bullets": [{"text": b} for b in bullets]}


ARGUMENT = {"archetype": "exhibit_argument", "title": "Pupils who read daily score higher", "title_right": "Twenty minutes is enough",
            "exhibit": {"title": "Average reading score by habit", "unit": "points out of 100, 2025"},
            "chart": _chart("points", ("Every day", "Some days", "Rarely"), (78, 69, 57), kind="bar"),
            "blocks": [{"text": "**Daily readers** score 21 points more than those who rarely read",
                        "bullets": ["The gap holds in all income groups, at 18-23 points"]},
                       {"text": "The gain levels off after **20-25 minutes** a day", "bullets": ["Longer sessions add little"]}]}

BRIDGE = {"archetype": "waterfall_bridge", "title": "Four levers raise the return by 3.6 points by 2028", "subtitle": "Return on equity, %",
          "chart": dict(_chart("%", ("2025", "Cost", "Growth", "Fees", "Deposits", "2028"), (9.1, 1.4, 0.9, 0.8, 0.5, 12.7), kind="waterfall"), decimals=1),
          "takeaway": {"text": "Cost efficiency alone provides 1.4 points, 39% of the gain"},
          "bullets": [{"text": "The 2028 goal sits above the peer median"}, {"text": "Growth and fee income add the rest"}]}

POINTS = _points("The city passed its 80-thousand-tonne goal a year early", "Collection costs rose by only 3-4% a year",
                 "Food-waste bins came first")

# (slide, what must stay on one line on it)
LINES = [
    (BRIDGE, ["1.4 points"]), (BRIDGE, ["1.4 points"]),       # twice: every other page has the wider chart, so the
    ({"archetype": "cover", "title": "Growing Vietnam plant-based dairy in two stages", "subtitle": "For the board"}, ["plant-based"]),
    ({"archetype": "cover", "title": "خطة خفض استهلاك الطاقة في المصانع للفترة 2026-2028", "subtitle": "عرض للجنة الإدارة"},
     ["2026-2028"]),
    (_closing("Endorse the 2026-28 strategy", "Sign the co-manufacturer", "Report to the board"), ["2026-28", "co-manufacturer"]),
    (POINTS, ["80-thousand-tonne", "3-4%"]), (POINTS, ["80-thousand-tonne", "3-4%"]),     # words get another width
    (ARGUMENT, ["18-23 points"]),
]
_JOIN = re.compile(r"[\s\-\u2010-\u2015\u00ad\u00a0\u2060\u202f\ufffe\ufeff\u0002\u200b-\u200f\u202a-\u202e]+")


def _split(page, want: str) -> str | None:
    """How `want` is parted over two lines of a PDF page, None when it stands on one; it must be on the page."""
    tp = page.get_textpage()
    chars = [(c, k) for k in range(tp.count_chars()) if (c := tp.get_text_range(k, 1)) and not _JOIN.fullmatch(c)]
    text, found = "".join(c for c, _k in chars), []
    halves = [h for h in _JOIN.split(want) if h]
    for key in {"".join(halves), "".join(halves[::-1])}:                         # Arabic lines may be read either way
        for m in re.finditer(re.escape(key), text):
            boxes = [tp.get_charbox(k) for _c, k in chars[m.start():m.end()]]
            found.append(max(b[1] for b in boxes) < min(b[3] for b in boxes))    # one height they all share
    assert found, f"{want!r} is not on the page: {text[:300]!r}"
    return None if all(found) else want


@pytest.mark.skipif(find_soffice() is None, reason="LibreOffice needed")
def test_no_line_ends_inside_a_range_a_unit_or_a_hyphenated_word(tmp_path):
    """"Endorse the 2026-" over "28 strategy", "plant-" over "based dairy", "only 3-" over "4% a year", "provides 1.4" over
    "points". Read from the page as it is drawn: the engine's own measure held a range for one word, programs do not."""
    import pypdfium2 as pdfium
    out = tmp_path / "d.pptx"
    R.render([json.loads(json.dumps(s)) for s, _w in LINES], str(out), carry=False, density="balanced")
    doc = pdfium.PdfDocument(str(soffice_convert(str(out), "pdf", str(tmp_path))))
    assert len(doc) == len(LINES)
    cut = [(k + 1, w) for k, (_s, wants) in enumerate(LINES) for w in wants if _split(doc[k], w)]
    assert not cut, "; ".join(f"page {k}: {w}" for k, w in cut)


# ------------------------------------------------------------------ sizes
def _grid(layout, look, *parts):
    return {"archetype": "grid", "title": "Two volunteers can run the whole evening", "layout": layout, "look": look,
            "parts": list(parts), "source": {"text": "Own records, 2025"}}


def _draw(tmp_path, s, density):
    out = tmp_path / "d.pptx"
    R.render([json.loads(json.dumps(s))], str(out), carry=False, density=density)
    return Presentation(str(out)).slides[0]


def _sizes(sl) -> list[tuple[str, float]]:
    """(paragraph, its smallest size) of the words on a page."""
    out = []
    for sh in WS._flatten(sl.shapes):
        frames = [sh.text_frame] if sh.has_text_frame else \
            [c.text_frame for r in sh.table.rows for c in r.cells] if getattr(sh, "has_table", False) and sh.has_table else []
        for p in (p for tf in frames for p in tf.paragraphs):
            pts = [r.font.size.pt for r in p.runs if r.font.size and r.text.strip()]
            if pts:
                out.append(("".join(r.text for r in p.runs).strip(), min(pts)))
    return out


def _of(sl, *words) -> dict:
    """{the start of a line: the size it is set in}; every one of `words` must be on the page."""
    sizes = _sizes(sl)
    got = {w: next((z for t, z in sizes if t.startswith(w)), None) for w in words}
    assert None not in got.values(), (got, sizes)
    return got


BRING = {"type": "callout", "heading": "Bring with you", "bullets": ["**Cash** box with change", "**First** aid kit", "**Sign** in sheet"]}
WHY = {"type": "text", "heading": "Why it matters", "lead": "Prepared starters stay longer",
       "bullets": ["Nine in ten stay past month 6", "One in four leaves without a laptop", "A buddy halves early questions"]}
CHECKS = {"type": "matrix2x2", "heading": "Checks by effort and value", "x_axis": "Effort", "y_axis": "Value", "quadrants": [
    {"title": "Do first", "items": ["Badge", "Laptop", "Desk"]}, {"title": "Plan", "items": ["Buddy", "Training"]},
    {"title": "Later", "items": ["Parking", "Locker"]}, {"title": "Skip", "items": ["Printed handbook"]}]}
EVENING = {"type": "timeline", "heading": "Evening plan", "milestones": [
    {"date": "17:30", "label": "Set up tables and test the sound"}, {"date": "18:00", "label": "Doors open, food served and the band sets up"},
    {"date": "20:30", "label": "Raffle and tidy up"}]}
COST = {"type": "chart", "heading": "Cost of a month, €k", "chart": _chart("€k", ("Wages", "Flour", "Rent", "Energy"), (14, 8, 6, 4), kind="bar")}
CELL = lambda a, b: {"lead": a, "bullets": [{"text": b}]}                                                         # noqa: E731
RISKS = {"archetype": "challenge_matrix", "title": "Three risks could delay the bridge, and the survey comes first",
         "columns": ["Risk", "Exposure", "Mitigation"], "source": {"text": "Own records, 2025"}, "rows": [
             {"icon": "search", "label": "**Ground** survey", "cells": [CELL("Soft ground on the east bank", "Piles may go deeper"), CELL("Drill four test holes", "Results in six weeks")]},
             {"icon": "money", "label": "**Steel** price", "cells": [CELL("Steel is a third of the cost", "Prices move every week"), CELL("Fix the price now", "The supplier holds it")]},
             {"icon": "time", "label": "**Permit**", "cells": [CELL("Two agencies must sign", "The last one took a year"), CELL("File both together", "One contact at each")]}]}


@pytest.mark.parametrize("density", ["balanced", "read"])
@pytest.mark.parametrize("name,s,words", [
    ("a box under a timeline", _grid("halves", "editorial", EVENING, BRING), ("Cash", "First", "Sign")),
    ("a box under a chart", _grid("main_side", "boxed", COST, BRING), ("Cash", "First", "Sign")),
    ("points under a matrix", _grid("main_side", "editorial", CHECKS, WHY), ("Nine", "One in four", "A buddy")),
    ("a table of risks", RISKS, ("Piles", "Results", "Prices", "File both"))])
def test_a_few_short_lines_are_not_in_the_smallest_size_on_a_page_with_room(tmp_path, density, name, s, words):
    """Three lines of five words across a page 12 in wide stood at 12 pt with a third of the page empty."""
    assert min(_of(_draw(tmp_path, s, density), *words).values()) >= 14


@pytest.mark.parametrize("density", ["balanced", "read"])
def test_the_boxes_of_a_matrix_are_in_one_size_of_12_pt_or_more(tmp_path, density):
    """The box with three items was set at 11 pt beside one at 12: each box was fitted alone, down to 10 pt."""
    got = _of(_draw(tmp_path, _grid("main_side", "editorial", CHECKS, WHY), density), "Badge", "Laptop", "Desk", "Buddy", "Training", "Parking", "Printed")
    assert min(got.values()) >= 12 and len(set(got.values())) == 1, got


def test_the_head_of_a_column_is_not_smaller_than_the_line_under_it(tmp_path):
    sl = _draw(tmp_path, _grid("thirds", "boxed",
                               {"type": "text", "heading": "Bake in small batches", "lead": "Two bakes a day", "bullets": ["Second bake at 11:00", "Size it from morning sales"]},
                               {"type": "process", "heading": "Mark down early", "steps": [{"title": "After 15:00", "text": "20% off"}, {"title": "After 17:00", "text": "50% off"}, {"title": "At close", "text": "To the shelter"}]},
                               {"type": "callout", "heading": "Count every day", "bullets": ["**Trays** baked", "**Items** left over"]}), "balanced")
    got = _of(sl, "Bake in", "Two bakes")
    assert got["Bake in"] >= got["Two bakes"], got


def test_the_date_on_a_cover_is_12_pt_or_more(tmp_path):
    sl = _draw(tmp_path, {"archetype": "cover", "title": "A short history of coffee", "subtitle": "Evening class", "date": "March 2026"}, "balanced")
    assert _of(sl, "March 2026")["March 2026"] >= 12


def test_words_held_on_one_line_are_found_as_a_person_types_them(tmp_path):
    """The hyphen and the space that hold a line are read back as typed: an edit, a search and a check find "2026-28"."""
    from engines.forge import keep_together as K
    from engines.forge.deckedit import Deck
    from engines.forge.measure_pptx import measure
    from meshpool_harness import docread
    from meshpool_harness.agent import office_mcp_server as OM
    from pptx.util import Inches, Pt
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    box = sl.shapes.add_textbox(Inches(1), Inches(1), Inches(1.75), Inches(2))
    box.text_frame.word_wrap = True
    r = box.text_frame.paragraphs[0].add_run()
    r.text, r.font.size, r.font.name = "Endorse the 2026-28 plan at a cost of 1.4 points", Pt(14), "Arial"
    assert K.settle(sl) == 1 and "\u2011" in r.text
    out = tmp_path / "d.pptx"
    prs.save(str(out))
    assert "2026-28 plan" in docread.extract(str(out)) and "2026-28 plan" in json.dumps(measure(str(out)))
    assert OM._replace_in_paragraphs(list(Presentation(str(out)).slides[0].shapes[0].text_frame.paragraphs), "2026-28", "2027-29") == 1
    assert Deck(str(out)).replace_text(1, "2026-28 plan", "new plan") == 1


def test_the_mark_under_a_heading_of_one_line_is_as_wide_as_its_words(tmp_path):
    s = _grid("halves", "editorial", {**CHECKS, "heading": "Savings levers by effort and size"}, WHY)
    sl = _draw(tmp_path, s, "balanced")
    marks = {sh.name: sh.width / 914400 for sh in sl.shapes if sh.name.startswith("ov_HeadingMark")}
    size = max(z for t, z in _sizes(sl) if "Savings levers" in t)
    assert marks and max(marks.values()) >= 0.97 * R._need_w("Savings levers by effort and size", size, bold=True), marks
