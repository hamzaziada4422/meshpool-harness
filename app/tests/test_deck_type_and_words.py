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
        ("Cost of new solar, US dollars per megawatt-hour", "$/MWh"), ("Average wait, minutes", "min"),
        # written with a space, in words, in thousands, with another sign, or in Arabic
        ("Scope 1 and 2 emissions, Mt CO2e", "MtCO2e"), ("Emissions, million tonnes of CO2 equivalent", "MtCO2e"),
        ("Emissions, MtCO2e", "million tonnes CO2e"), ("Emissions (kt CO₂e)", "thousand tonnes CO2e"), ("Emissions, metric tons CO2", "tCO2"),
        ("Carbon intensity, kg CO2e per m²", "kgCO2e/m2"), ("Cost by type, thousands of pounds, 2025", "£k"), ("Cost, pounds", "£"),
        ("Cost, £000s", "£k"), ("Net profit, SR million", "SAR million"), ("Revenue, ₹ crore", "INR crore"), ("Floor space, 000 sq m", "thousand m²"),
        ("Rent, € per square metre a year", "€/m²"), ("Oil output, thousand barrels per day", "kb/d"), ("Tariff, US cents per kWh", "¢/kWh"),
        ("Staff, full-time equivalents", "FTE"), ("الإيرادات بملايين الجنيهات", "EGP million"), ("الإيرادات، مليون ريال سعودي", "SAR million"),
        ("مدة الإقامة بالأيام", "days"), ("متوسط الانتظار، دقيقة", "minutes"),
        # where a plain word is the unit: the first word, after a comma, "in" or a colon, in brackets, on its own
        ("Hours lost to outages", "hours"), ("Time to hire in days", "days"), ("Average tenure (years)", "years"), ("Median wait, min", "minutes"),
        ("Stock at year end: days of cover", "days"), ("Score, points out of 100", "points"), ("Hours worked per week", "hours")]


@pytest.mark.parametrize("head,unit", SAME)
def test_a_heading_that_names_the_unit_in_other_words_is_left_alone(head, unit):
    assert US.name_units({"subtitle": head, "chart": _chart(unit)})["subtitle"] == head
    part = {"type": "chart", "heading": head, "chart": _chart(unit)}
    assert US.name_units({"parts": [part]})["parts"][0]["heading"] == head


@pytest.mark.parametrize("head,unit,want", [
    ("Revenue by region", "$M", "$M"), ("Million-user apps by country", "$M", "$M"),
    ("Minutes of the March meeting: cost", "€k", "€k"), ("Energy use by site", "GWh", "GWh"),
    ("Waste by site", "t", ", t"), ("Admin time by team", "min", "min"),
    # the word is there, and is not the unit
    ("Page load time, second half of each year", "seconds", "seconds"), ("Second quarter staff by site", "seconds", "seconds"),
    ("Length of stay by day of admission", "days", "days"), ("Working day trend", "days", "days"), ("Annual sales by month", "months", "months"),
    ("Point of sale revenue", "points", "points"), ("Trips in the last 12 months", "months", "months"), ("Orders by minute of the day", "minutes", "minutes"),
    ("Price per tonne of cement", "tonnes", "tonnes"), ("Pounds of cargo by port", "£", "£"),
    ("Customer growth by region", "customers", "customers"), ("Revenue, JPY bn", "CNY billion", "CNY"), ("المبيعات حسب الشهر", "months", "months")])
def test_a_heading_that_does_not_name_the_unit_still_gets_it(head, unit, want):
    got = US.name_units({"subtitle": head, "chart": _chart(unit)})["subtitle"]
    assert got.startswith(head) and want in got[len(head):], got


@pytest.mark.parametrize("head,unit,want", [
    ("Capex in USD, 2025", "$M", "Capex in $M, 2025"), ("Revenue, millions", "$M", "Revenue, $M"), ("Net debt (USD)", "$bn", "Net debt ($bn)"),
    ("Emissions, tonnes", "Mt", "Emissions, Mt"), ("Value of a million homes in USD", "$M", "Value of a million homes in $M")])
def test_a_heading_that_names_half_of_the_unit_gets_the_whole_in_its_place(head, unit, want):
    """Not "Capex in USD, 2025, $M", which says the currency twice."""
    assert US.name_units({"subtitle": head, "chart": _chart(unit)})["subtitle"] == want


@pytest.mark.parametrize("sub,names,want", [
    ("Electricity use", ["GWh"], "Electricity use, GWh"), ("", ["Energy, GWh"], "**Energy, GWh**"), ("", ["Energy"], "**Energy**, GWh"),
    ("Electricity use", ["Homes, GWh", "Shops, GWh"], "Electricity use")])
def test_a_unit_only_in_the_name_of_the_one_series_is_not_on_the_page(sub, names, want):
    """A chart of one series has no legend: "GWh" as its name was on no page of the deck."""
    chart = dict(_chart("GWh"), series=[{"name": n, "values": [60, 58, 55]} for n in names])
    assert US.name_units({"subtitle": sub, "chart": chart})["subtitle"] == want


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


# ------------------------------------------------------------------ a held line is read as typed, by every reader
HELD = ["Heat pumps cover 38-40% of demand by 2028", "Board vote on 2026-03-15", "Rent is USD 12,000-13,500 a month",
        "Costs fall by 1.4 points a year", "The co-manufacturer signs in week 3"]


def _deck_of(path, held: bool):
    """A deck of one text box a line, its holds in place or not, as the engine leaves them."""
    from engines.forge import keep_together as K
    from engines.forge import unit_words as UW
    from pptx.util import Inches, Pt
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    for k, t in enumerate(HELD):
        box = sl.shapes.add_textbox(Inches(1), Inches(1 + k), Inches(7), Inches(0.6))
        r = box.text_frame.paragraphs[0].add_run()
        r.text, r.font.size = "".join(K.NO_BREAK.get(c, c) if held and i in UW.glued(t) else c for i, c in enumerate(t)), Pt(16)
    prs.save(str(path))
    return str(path)


def test_every_reader_of_a_finished_deck_reads_a_held_line_as_typed(tmp_path):
    """An invented 38 in "38-40%" was no longer reported: the check read "38\u201140%" as one word."""
    from engines.forge import codedeck, cutoff, deck_gates, grounded, visual_check
    from engines.review import maker_md
    from meshpool_harness import figures_match, numnorm
    from meshpool_harness.agent import claims
    held, plain = _deck_of(tmp_path / "held.pptx", True), _deck_of(tmp_path / "plain.pptx", False)
    assert "\u2011" in "".join(sh.text_frame.text for sh in Presentation(held).slides[0].shapes)
    source, facts = "Heat pumps cover 40% of demand. Rent is USD 12,000 a month.", [{"text": "Heat pumps cover 40% of demand by 2028"}]
    readers = {"grounded": lambda f: [x["message"] for x in grounded.check(f, source, "")], "amounts": lambda f: figures_match.amounts(figures_match.text_of(Path(f))),
               "slides": lambda f: codedeck.slide_dicts(Path(f)), "first text": lambda f: codedeck.slides_of(Path(f)), "cut off": lambda f: cutoff.findings(f),
               "facts, code decks": lambda f: codedeck.numbers_unsupported(Path(f), facts), "facts": lambda f: deck_gates.numbers_unsupported(Path(f), facts),
               "visual": lambda f: [x["message"] for x in visual_check.check(f)], "reviewer": maker_md.material,
               "claims": lambda f: {k: v for k, v in claims.deck_signature(f).items() if k != "sha"},
               "text": lambda f: [sh.text_frame.text for sh in numnorm.typed_deck(f).slides[0].shapes]}
    for name, read in readers.items():
        assert read(held) == read(plain), name
    assert readers["text"](held) == HELD and "38" in " ".join(readers["grounded"](held))


def test_a_correction_finds_the_sentence_a_line_is_held_in(tmp_path, monkeypatch):
    """The checker answers with the sentence as it reads it, a plain hyphen in it: the wrong range stayed on the slide."""
    from engines.forge import engine as E
    monkeypatch.setattr(E, "hurdle_claims", lambda *a, **k: [])
    monkeypatch.setattr(E, "model_verdicts", lambda w: "")
    deck, asked = _deck_of(tmp_path / "deck.pptx", True), []
    (tmp_path / "facts.json").write_text(json.dumps([{"id": "F1", "text": "Heat pumps cover 28 to 30% of demand by 2028"}]))

    class Client:
        def chat(self, **k):
            asked.append(k["messages"][1]["content"])
            fix = {"slide": 1, "old": "Heat pumps cover 38-40% of demand", "new": "Heat pumps cover 28-30% of demand"}
            return {"choices": [{"message": {"content": json.dumps({"fixes": [fix]})}}]}
    assert E.repair_claims(deck, str(tmp_path), "", "check", client=Client()) == 1
    assert HELD[0] in asked[0]
    from meshpool_harness.numnorm import typed_deck
    said = [sh.text_frame.text for sh in typed_deck(deck).slides[0].shapes]
    assert said == ["Heat pumps cover 28-30% of demand by 2028"] + HELD[1:]
    assert "\u2011" in Presentation(deck).slides[0].shapes[2].text_frame.text      # the other lines keep their holds


@pytest.mark.skipif(find_soffice() is None, reason="LibreOffice needed")
def test_a_held_hyphen_is_part_of_its_line_and_text_on_text_is_still_found(tmp_path):
    """The face of a title may have no such hyphen: drawn from another, it was read as a text on top of the title, and the
    engine's own cover failed its own check."""
    from engines.forge.validate_pptx import load_rules, validate
    from pptx.util import Inches, Pt
    out = tmp_path / "d.pptx"
    R.render([{"archetype": "cover", "title": "Growing Vietnam plant-based dairy in two stages", "subtitle": "For the board"},
              {"archetype": "cover", "title": "How e-commerce for small firms grew in rural towns", "subtitle": "For the board"}],
             str(out), carry=False, density="balanced")
    hits = lambda: [f["message"] for f in validate(str(out), load_rules(), render=True, density="balanced")["failures"]     # noqa: E731
                    if f["check"] == "render_collision"]
    assert "\u2011" in Presentation(str(out)).slides[0].shapes.title.text and not hits(), hits()
    prs = Presentation(str(out))
    for sl, words, dx in ((prs.slides[0], "Over the title", 0.3), (prs.slides[1], "%", 1.0)):       # words, and a lone sign, on the letters
        title = sl.shapes.title
        box = sl.shapes.add_textbox(title.left + Inches(dx), title.top + title.height // 3, Inches(4), Inches(0.6))
        r = box.text_frame.paragraphs[0].add_run()
        r.text, r.font.size = words, Pt(30)
    prs.save(str(out))
    assert [h.split(":")[0] for h in hits()] == ["Slide 1", "Slide 2"], hits()


def test_a_line_is_not_held_where_it_does_not_end_if_that_costs_a_line_or_leaves_a_word(tmp_path):
    """"Data platform, self-service / app, chatbot, leak / analytics, field mobile" became four lines, "mobile" alone on the
    last: its first line measured 0.3% too wide and was drawn whole."""
    from engines.forge import keep_together as K
    from engines.forge import last_line as L
    from engines.forge import unit_words as UW
    from pptx.util import Inches, Pt
    held = left = 0
    prs = Presentation()
    for text in ("Data platform, self-service app, chatbot, leak analytics, field mobile", "Close 24-hour desks and cut night cover by 30-35% in all 12 towns"):
        for k in range(160):
            sl = prs.slides.add_slide(prs.slide_layouts[6])
            box = sl.shapes.add_textbox(Inches(1), Inches(1), Inches(1.6 + 0.01 * k), Inches(3))
            box.text_frame.word_wrap = True
            r = box.text_frame.paragraphs[0].add_run()
            r.text, r.font.size, r.font.name = text, Pt(14), "Arial"
            _s, _c, was, room, _t = next(iter(L.blocks(sl)))
            old, glue = was[0][0], UW.glued(text)
            sure = [e for e in K._ends(old, room) if e in glue and e in K._ends(old, room * 1.01)]
            held += K.settle(sl)
            new = next(iter(L.blocks(sl)))[2][0][0]
            if sure:                                         # a line that does end there is held
                assert not [e for e in K._ends(new, room) if e in glue], (box.width / 914400, L._lines(new, room))
                continue
            for x in (1.0, 1.01):
                a, b = L._lines(old, room * x), L._lines(new, room * x)
                said = [" ".join(q[-1][0]).split() for q in (a, b)]         # "12\u00a0towns", held, is two words to a reader
                assert len(b) <= len(a) and (len(said[1]) > 1 or len(said[0]) == 1 or b[-1][1] >= L.SHORT * room), (box.width / 914400, b)
            left += any(e in glue for e in K._ends(new, room))
    assert held and left                                     # both kinds were met


def test_a_hyphenated_word_in_a_title_is_held_at_a_place_the_line_nearly_ends(tmp_path):
    """"Entering Vietnam plant-based" measures 0.8% too wide for its line and is drawn split: here the third line is cheap."""
    from engines.forge import keep_together as K
    from engines.forge import last_line as L
    from engines.forge import unit_words as UW
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[5])
    title = sl.shapes.title
    title.text_frame.text = text = "Entering Vietnam plant-based dairy in two stages"
    title.left, title.top, title.width, title.height = 914400, 914400, 6 * 914400, 2 * 914400
    title.text_frame.margin_left = title.text_frame.margin_right = 0
    at = text.index("-")
    need = L._lines(next(iter(L.blocks(sl)))[2][0][0][:4], 99)[0][1]          # of "Entering Vietnam plant-based"
    title.width = int((next(iter(L.blocks(sl)))[2][0][1] + need / 1.008) * 914400)
    words, room = (lambda b: (b[2][0][0], b[3]))(next(iter(L.blocks(sl))))
    assert at in UW.glued(text) and at in K._ends(words, room) and at not in K._ends(words, room * 1.01)
    assert K.settle(sl) and "plant\u2011based" in title.text_frame.text


def test_a_unit_that_starts_the_last_line_is_held_so_that_the_lines_can_be_evened(tmp_path):
    """Held, "year 1" is one word, and last_line.settle takes "in" down to it: "with $14M / in year 1". Its two words were
    counted as one left alone, and the join refused."""
    from engines.forge import keep_together as K
    from engines.forge import last_line as L
    from pptx.util import Inches, Pt
    prs, seen = Presentation(), 0
    for k in range(80):
        sl = prs.slides.add_slide(prs.slide_layouts[6])
        box = sl.shapes.add_textbox(Inches(1), Inches(1), Inches(3 + 0.02 * k), Inches(2))
        box.text_frame.word_wrap = True
        r = box.text_frame.paragraphs[0].add_run()
        r.text, r.font.size, r.font.name = "Gains of $48M by year 3, with $14M in year 1", Pt(16), "Arial"
        words, room = (lambda b: (b[2][0][0], b[3]))(next(iter(L.blocks(sl))))
        if L._lines(words, room)[-1][0] == ["year", "1"] and any(L._lines(words, room * x)[-1][0] == ["1"] for x in K.EDGE):
            seen += 1
            assert K.settle(sl) and box.text_frame.text.endswith("in year\u00a01"), box.width / 914400
    assert seen


def test_a_held_space_keeps_its_place_and_its_width():
    """"year 1", held, was read as "year1": too narrow, and every place after it in the paragraph one too low."""
    from engines.forge import last_line as L
    from pptx.util import Inches
    read = []
    for text in ("In year 1 costs fall by 38-40% in 12 towns", "In year\u00a01 costs fall by 38-40% in 12 towns"):
        sl = (prs := Presentation()).slides.add_slide(prs.slide_layouts[6])
        box = sl.shapes.add_textbox(Inches(1), Inches(1), Inches(9), Inches(1))
        box.text_frame.text, box.text_frame.word_wrap = text, True
        read.append(next(iter(L.blocks(sl)))[2][0][0])
    plain, held = read
    assert held[1][0] == "year\u00a01" and [w[3] for w in held[1:]] == [w[3] for w in plain[2:]]
    assert abs(L._lines(plain, 99)[0][1] - L._lines(held, 99)[0][1]) < 0.01
