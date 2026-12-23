"""0.0.52: the owner's water cycle deck ("it still looks like shit"). Each test holds one fault he was shown, as a rule for
every deck: edges shared on the cover, no bare chain of names, no blank cell, no bare icon, no word broken by a font the
computer does not have, section numbers that agree, and a checker that reports each of them."""
import copy
import sys
import warnings
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore")

from engines.forge import common as C  # noqa: E402
from engines.forge import render as R  # noqa: E402
from engines.forge import visual_check as V  # noqa: E402

THEME = {"palette": "navy", "dk1": "051C2C", "dk2": "051C2C", "accent1": "2251FF", "accent3": "00A9F4"}


def T(x):
    return {"text": x, "prov": ["F1"]}


SECTIONS = ["Solar energy moves water upward from surfaces and plants into the atmosphere",
            "Cooling makes precipitation possible by turning water vapor into droplets and ice",
            "Gravity returns water through land pathways that support ecosystems and people"]
COVER = {"id": "0", "archetype": "cover", "title": "The water cycle keeps Earth's systems connected in a continuous loop",
         "subtitle": "One loop links oceans, land, atmosphere, and living systems", "date": "December 2026"}
SUMMARY = {"id": "1", "archetype": "executive_summary", "title": "The water cycle is one connected loop, not a list of separate movements",
           "points": [{"lead": a, "bullets": [T(b)]} for a, b in (
               ("One connected loop", "Water moves among oceans, land, atmosphere, and living systems"),
               ("Solar energy lifts water", "Evaporation and transpiration move water upward into the atmosphere"),
               ("Cooling creates clouds", "Cooling turns vapor into droplets or ice, leading to precipitation"),
               ("Gravity brings water back", "Runoff and infiltration return water across and beneath land"))],
           "source": {"text": "NASA Science", "prov": ["F1"]}}
CHAIN = {"id": "2", "archetype": "grid", "topic": "Upward movement", "section": SECTIONS[0], "layout": "main_stack",
         "title": "Solar energy lifts water into the atmosphere: evaporation provides nearly 90 percent of moisture", "title_prov": ["F1"],
         "parts": [{"type": "process", "highlight": 3, "steps": [{"title": t} for t in (
             "Sunlight", "Surface water", "Evaporation", "Plant leaves", "Transpiration", "Water vapor")]},
             {"type": "chart", "chart": {"kind": "bar", "unit": "%", "categories": ["Evaporation", "Other sources"],
                                         "series": [{"name": "Share of moisture", "values": [90, 10], "prov": ["F1"]}],
                                         "highlight_categories": ["Evaporation"],
                                         "callout": {"text": "Evaporation leads", "category": "Evaporation"}}},
             {"type": "callout", "text": "Evaporation leads the upward flow"}],
         "source": {"text": "NASA Science", "prov": ["F1"]}}
CYCLE = {"id": "3", "archetype": "cycle", "topic": "The cycle", "section": SECTIONS[1],
         "title": "Five stages, powered by the sun and gravity, keep the same water in motion",
         "steps": [{"title": "Evaporation", "text": "Sunlight turns surface water into vapour", "icon": "sun"},
                   {"title": "Condensation", "text": "Rising vapour cools into droplets and forms clouds", "icon": "cloud"},
                   {"title": "Precipitation", "text": "Rain and snow fall over the ocean and the land", "icon": "rain"},
                   {"title": "Runoff", "text": "Rivers and streams carry water back towards the sea", "icon": "river"},
                   {"title": "Infiltration", "text": "Soil and rock store water as groundwater for years", "icon": "layers"}],
         "source": {"text": "NASA Science"}}
SHIFT = {"id": "4", "archetype": "grid", "topic": "Land pathways", "section": SECTIONS[2], "layout": "halves_v",
         "title": "Gravity returns water through runoff and infiltration, but less than 1 percent is available for human use",
         "title_prov": ["F1"], "parts": [
             {"type": "shift", "from_head": "Rain reaches land", "to_head": "Gravity returns water", "rows": [
                 {"label": "Surface route", "from": T("Rain reaches land"), "to": T("Runoff flows to rivers, lakes, and oceans")},
                 {"label": "Underground", "from": T("Water enters soil"), "to": T("Infiltration feeds groundwater below the surface")}]},
             {"type": "stats", "heading": "Why land pathways matter", "items": [
                 {"value": "Less than 1%", "label": "of Earth's water available for human use", "prov": ["F1"]},
                 {"value": "2.5%", "label": "of Earth's water is freshwater", "icon": "droplet", "prov": ["F1"]},
                 {"value": "Over 68%", "label": "of freshwater is locked in ice and glaciers", "icon": "snowflake", "prov": ["F1"]},
                 {"value": "30%", "label": "of freshwater is stored underground", "prov": ["F1"]}]}],
         "source": {"text": "USGS", "prov": ["F1"]}}


def _draw(tmp_path_factory, slides, name):
    p = str(tmp_path_factory.mktemp(name) / "d.pptx")
    R.render(copy.deepcopy(slides), p, carry=False, density="balanced", theme=dict(THEME))
    return Presentation(p), p


@pytest.fixture(scope="module")
def deck(tmp_path_factory):
    return _draw(tmp_path_factory, [COVER, SUMMARY, CHAIN, CYCLE, SHIFT], "water")


def box(sh):
    return tuple(v / 914400 for v in (sh.left, sh.top, sh.left + sh.width, sh.top + sh.height))


def named(sl, prefix):
    return [sh for sh in sl.shapes if (sh.name or "").startswith(prefix)]


def texts(sl):
    return [sh.text_frame.text for sh in sl.shapes if sh.has_text_frame and sh.text_frame.text.strip()]


# ------------------------------------------------------------------ what the pages look like
def test_the_cover_is_one_block_with_shared_edges(deck):
    sl = deck[0].slides[0]
    bar = box(named(sl, "CoverBar")[0])
    words = [sh for sh in sl.shapes if sh.has_text_frame and any(t in sh.text_frame.text for t in SECTIONS)]
    lines = sorted(box(sh)[1] for sh in sl.shapes if box(sh)[0] > 7 and box(sh)[3] - box(sh)[1] < 0.02 and box(sh)[2] < 12.8)
    assert len(words) == 3 and abs(bar[1] - lines[0]) < 0.04        # the accent bar and the list's first rule: one line
    foot = max(y for y in lines if y < 6.0)
    sub = next(box(sh) for sh in sl.shapes if sh.has_text_frame and "One loop links" in sh.text_frame.text)
    assert abs(sub[3] - foot) < 0.06                               # the subtitle ends on the list's foot
    tops = [y for y in lines if y <= foot + 0.01]
    gaps = [b - a for a, b in zip(tops, tops[1:]) if b - a > 0.05]
    assert max(gaps) - min(gaps) < 0.03                             # rows of one height


def test_section_numbers_never_contradict_the_summary(deck):
    """Three sections, a summary of four points: a "03" in a corner meant something else than the summary's 03."""
    assert not [1 for sl in deck[0].slides for sh in sl.shapes if sh.name == "ov_SectionNo"]


def test_section_numbers_stay_when_they_agree_also_on_a_diagram_page(tmp_path_factory):
    three = dict(copy.deepcopy(SUMMARY), points=copy.deepcopy(SUMMARY["points"][1:]))
    prs, p = _draw(tmp_path_factory, [COVER, three, dict(CHAIN), CYCLE, SHIFT, dict(CHAIN, id="6", section=SECTIONS[2])], "agree")
    marks = [next((sh.text_frame.text for sh in sl.shapes if sh.name == "ov_SectionNo"), "") for sl in prs.slides]
    assert marks[2:] == ["01", "02", "03", "03"]                    # the cycle page lost its mark: 01, nothing, 03


def test_a_chain_of_names_runs_across_the_page(deck):
    sl = deck[0].slides[2]
    steps = named(sl, "ov_Step1_")
    assert [s.text_frame.text for s in steps] == [s["title"] for s in CHAIN["parts"][0]["steps"]]
    b = [box(s) for s in steps]
    assert len({round(v[1], 2) for v in b}) == 1 and len({round(v[3], 2) for v in b}) == 1
    assert abs(b[0][0] - R.LEFT) < 0.02 and abs(b[-1][2] - R.RIGHT) < 0.02
    assert all(v[3] - v[1] >= 0.4 for v in b)                       # room round the names, no strip a line high
    chart = next(box(sh) for sh in sl.shapes if sh.has_chart)
    assert chart[2] - chart[0] > 11 and chart[1] > b[0][3]


def test_no_step_is_coloured_that_the_page_never_speaks_of(deck):
    fills = {str(s.fill.fore_color.theme_color) for s in named(deck[0].slides[2], "ov_Step1_")}
    assert len(fills) == 1                                          # "Plant leaves" alone was blue
    from engines.forge.parts import chain_highlight
    assert chain_highlight(CHAIN["parts"][0], CHAIN["title"]) is None
    assert chain_highlight(dict(CHAIN["parts"][0], highlight=2), CHAIN["title"]) == 2


def test_the_colour_rule_holds_when_the_names_stand_as_a_list(monkeypatch):
    """On a page too narrow for the chain (a 4:3 client frame) the names are a list: the same step was coloured there."""
    from engines.forge import parts as P
    monkeypatch.setattr(P, "_chain_size", lambda titles, bw: 0)
    placed = P.compose(copy.deepcopy(CHAIN["parts"]), "main_stack", "editorial", R.BODY_Y, R.BODY_B, dict(CHAIN))
    assert next(p for _j, _b, p in placed if p["type"] == "process").get("highlight") is None


def test_the_takeaway_is_said_once(deck):
    said = [t for t in texts(deck[0].slides[2]) if "Evaporation leads" in t]
    assert len(said) == 1                                           # a second box with the same words floated on the chart


def test_no_cell_of_a_shift_is_blank_or_lost(deck):
    all_ = " | ".join(texts(deck[0].slides[4]))
    for want in ("Rain reaches land", "Water enters soil", "Runoff flows to rivers", "Infiltration feeds groundwater"):
        assert want in all_
    assert len([t for t in texts(deck[0].slides[4]) if t.strip() == "Rain reaches land"]) == 2    # its heading and its cell


def test_figures_in_a_row_all_have_an_icon_or_none(deck):
    from engines.forge import unfinished as U
    assert U.partial_icons(list(deck[0].slides[4].shapes)) == []


def test_every_arrow_of_the_loop_is_straight(deck):
    sl = deck[0].slides[3]
    arrows = [sh for sh in named(sl, "ov_CycleArrow") if sh._element.tag.endswith("}cxnSp")]
    assert len(arrows) == 5
    for a in arrows:
        assert min(abs(a.begin_x - a.end_x), abs(a.begin_y - a.end_y)) < 9144
        if abs(a.begin_x - a.end_x) < 9144:                         # between rows of unequal cards: held by one end, else
            xml = a._element.xml                                    # LibreOffice and PowerPoint route it aslant
            assert xml.count("stCxn") + xml.count("endCxn") == 1


def test_every_node_of_a_ring_is_named(tmp_path_factory):
    four = dict(CYCLE, archetype="grid", layout="main_side", parts=[
        {"type": "cycle", "steps": copy.deepcopy(CYCLE["steps"][:4])},
        {"type": "text", "heading": "So what", "bullets": [T("The same water returns"), T("The total stays constant")]}])
    four.pop("steps")
    prs, _ = _draw(tmp_path_factory, [four], "ring")
    from engines.forge import unfinished as U
    sl = prs.slides[0]
    assert U.bare_nodes(list(sl.shapes)) == []
    said = " ".join(texts(sl))
    assert all(s["title"] in said for s in CYCLE["steps"][:4])


def test_a_slice_too_thin_for_a_label_says_its_share_in_the_legend(tmp_path_factory):
    s = {"id": "1", "archetype": "grid", "layout": "full", "title": "Only 2.5% of Earth's water is fresh", "title_prov": ["F1"],
         "parts": [{"type": "chart", "heading": "All water, % of total", "chart": {
             "kind": "doughnut", "unit": "%", "categories": ["Oceans", "Freshwater", "Other saline"], "highlight_categories": ["Oceans"],
             "series": [{"name": "Share", "values": [96.5, 2.5, 1.0], "prov": ["F1"]}]}}], "source": {"text": "USGS", "prov": ["F1"]}}
    prs, _ = _draw(tmp_path_factory, [s], "pie")
    ch = next(sh.chart for sh in prs.slides[0].shapes if sh.has_chart)
    assert list(ch.plots[0].categories) == ["Oceans", "Freshwater 2.5%", "Other saline 1%"]
    assert "96.5%" in ch._chartSpace.xml


def test_a_short_table_on_its_own_fills_its_page(tmp_path_factory):
    s = {"id": "1", "archetype": "grid", "layout": "full", "title": "The figures rest on six public datasets", "parts": [
        {"type": "table", "columns": ["Source", "Used for", "Year"], "rows": [
            ["USGS", "Global water inventory", "2019"], ["Trenberth et al.", "Global water budget", "2007"],
            ["PhysicalGeography.net", "Residence times", "2006"], ["FAO AQUASTAT", "Withdrawals by sector", "2021"],
            ["IPCC AR6 WG1", "Climate intensification", "2021"], ["NASA Earth Observatory", "Cycle stages", "2010"]]}],
         "source": {"text": "As listed"}}
    prs, _ = _draw(tmp_path_factory, [s], "table")
    gf = next(sh for sh in prs.slides[0].shapes if sh.has_table)
    sizes = {r.font.size.pt for row in gf.table.rows for c in row.cells for p in c.text_frame.paragraphs for r in p.runs if r.font.size}
    assert min(sizes) >= 16
    b = box(gf)
    assert b[1] < 2.5 and b[3] > 5.6


def test_the_two_headings_of_a_chart_and_its_argument_end_on_one_rule(tmp_path_factory):
    s = {"id": "1", "archetype": "exhibit_argument", "title": "Farming takes 70% of freshwater withdrawals, so efficiency starts in the field",
         "title_prov": ["F1"], "title_right": "The largest savings are in irrigation",
         "exhibit": {"title": "Freshwater withdrawals by sector", "unit": "% of the yearly total"},
         "chart": {"kind": "column", "unit": "%", "categories": ["Agriculture", "Industry", "Households"],
                   "series": [{"name": "Share", "values": [70, 19, 11], "prov": ["F1"]}]},
         "blocks": [{"label": "Method", "text": "Drip irrigation and better timing cut losses in the field", "prov": ["F1"]},
                    {"label": "Price", "text": "Most farm water is priced below its cost of supply", "prov": ["F1"]}],
         "source": {"text": "FAO", "prov": ["F1"]}}
    prs, _ = _draw(tmp_path_factory, [s], "arg")
    sl = prs.slides[0]
    left, right = named(sl, "SubtitleRule"), named(sl, "ov_ArgumentRule")
    assert left and right and abs(box(left[0])[1] - box(right[0])[1]) < 0.01


# ------------------------------------------------------------------ fonts on a Mac
def test_a_mac_never_gets_a_font_it_does_not_have(monkeypatch):
    from engines.forge import styles as S
    from engines.forge import template as TP
    assert TP.theme_spec({"palette": "navy"})["fonts"]["major"] == "Segoe UI"
    monkeypatch.setattr(C, "_on_mac", lambda: True)
    assert TP.theme_spec({"palette": "navy"})["fonts"] == {"major": "Arial", "minor": "Arial"}
    assert TP.theme_spec({"fonts": "serif"})["fonts"]["major"] == "Georgia"         # a font someone asked for stays
    assert all("Segoe UI" not in S.theme(n)["fonts"].values() for n in S.STYLES)


def test_on_a_mac_segoe_is_measured_and_drawn_as_one_face(monkeypatch):
    monkeypatch.setattr(C, "_on_mac", lambda: True)
    clear = getattr(C.font_file, "cache_clear", lambda: None)
    clear()
    try:
        assert set(C.font_substitutes().values()) == {"Liberation Sans"}      # LibreOffice for Mac carries it itself
        assert "selawik" not in str(C.font_file("Segoe UI", bold=True)[0]).lower()
    finally:
        clear()


# ------------------------------------------------------------------ the checker says so
def _page(add):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    add(sl)
    return prs, sl


def _text(sl, name, x, y, w, h, t, size=14):
    tb = sl.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tb.name = name
    tb.text_frame.word_wrap = True
    tb.text_frame.text = t
    tb.text_frame.paragraphs[0].runs[0].font.size = Pt(size)
    return tb


def _rect(sl, name, x, y, w, h, rgb="EEF2F9"):
    from pptx.dml.color import RGBColor
    sh = sl.shapes.add_shape(1, Inches(x), Inches(y), Inches(w), Inches(h))
    sh.name = name
    sh.fill.solid()
    sh.fill.fore_color.rgb = RGBColor.from_string(rgb)
    return sh


def _found(prs, tmp_path):
    p = str(tmp_path / "x.pptx")
    prs.save(p)
    return {f["check"] for f in V.check(p) if f["rule"] == "P24" and f.get("status", "fail") == "fail"}


def test_the_checker_reports_an_empty_pale_box(tmp_path):
    prs, sl = _page(lambda sl: _rect(sl, "Card3", 7, 2, 5, 3))
    assert "empty_panel" in _found(prs, tmp_path)
    _text(sl, "Body3", 7.2, 2.2, 4, 0.5, "Something to read")
    assert "empty_panel" not in _found(prs, tmp_path)


def test_the_checker_reports_a_heading_with_nothing_under_it(tmp_path):
    def add(sl):
        _text(sl, "Heading1", 0.6, 1.6, 5, 0.4, "What drives it")
        _text(sl, "Body1", 0.6, 2.2, 5, 1, "Sunlight lifts the water")
        _text(sl, "Heading2", 7, 1.6, 5, 0.4, "Why it matters")
    prs, sl = _page(add)
    assert "bare_heading" in _found(prs, tmp_path)
    _text(sl, "Body2", 7, 2.2, 5, 1, "It returns as rain")
    assert "bare_heading" not in _found(prs, tmp_path)


def test_the_checker_reports_icons_on_some_figures_of_a_row(tmp_path):
    def add(sl):
        for i in range(4):
            _text(sl, f"role_subtitle_Stat1_{i + 1}", 0.6 + 3 * i, 5, 2.5, 0.5, "30%")
        _rect(sl, "ov_Icon1_2", 3.6, 4.4, 0.4, 0.4, "2251FF")
    prs, sl = _page(add)
    assert "partial_icons" in _found(prs, tmp_path)
    for i in (0, 2, 3):
        _rect(sl, f"ov_Icon1_{i + 1}", 0.6 + 3 * i, 4.4, 0.4, 0.4, "2251FF")
    assert "partial_icons" not in _found(prs, tmp_path)


def test_the_checker_reports_a_node_without_a_name(tmp_path):
    prs, sl = _page(lambda sl: _rect(sl, "ov_CycleNode1_1", 3, 3, 0.8, 0.8, "2251FF"))
    assert "unnamed_node" in _found(prs, tmp_path)
    _text(sl, "Label", 3.9, 3.1, 2, 0.5, "Air cools")
    assert "unnamed_node" not in _found(prs, tmp_path)


def test_the_checker_reports_section_numbers_that_skip(tmp_path):
    prs, sl = _page(lambda sl: _text(sl, "ov_SectionNo", 11.8, 0.2, 0.9, 0.5, "01"))
    sl2 = prs.slides.add_slide(prs.slide_layouts[6])
    m = _text(sl2, "ov_SectionNo", 11.8, 0.2, 0.9, 0.5, "03")
    assert "section_mark" in _found(prs, tmp_path)
    m.text_frame.text = "02"
    assert "section_mark" not in _found(prs, tmp_path)


def test_the_checker_reports_a_word_broken_when_drawn(tmp_path):
    pytest.importorskip("pypdfium2")
    if not C.find_soffice():
        pytest.skip("LibreOffice is not installed")
    from engines.forge.render_text_check import broken_words
    prs, sl = _page(lambda sl: _text(sl, "Label1", 1, 2, 1.0, 1, "Underground", 16))
    _text(sl, "Label2", 4, 2, 3, 1, "Surface transportation", 16)
    p = str(tmp_path / "w.pptx")
    prs.save(p)
    pdf = C.soffice_convert(p, "pdf", str(tmp_path), 90)
    assert broken_words(Presentation(p), pdf) == [(1, "Underground")]


def test_the_owners_deck_passes_the_checks_it_failed(deck):
    bad = {f["check"] for f in V.check(deck[1]) if f["rule"] == "P24" and f.get("status", "fail") == "fail"}
    assert bad == set()


# ------------------------------------------------------------------ more of the same faults, on the ten-page version
def test_a_few_short_steps_beside_a_panel_are_rows_not_hollow_columns(tmp_path_factory):
    steps = [{"title": a, "text": b, "prov": ["F1"]} for a, b in (
        ("Ocean evaporation", "413,000 km³ a year leaves the sea surface"), ("Ocean precipitation", "373,000 km³ falls straight back"),
        ("Transfer to land", "40,000 km³ moves inland as vapour"), ("Return by rivers", "40,000 km³ runs back to the sea"))]
    s = {"id": "1", "archetype": "grid", "layout": "main_side", "title": "The ocean exports 40,000 km³ a year to land", "title_prov": ["F1"],
         "parts": [{"type": "process", "steps": steps, "highlight": 2},
                   {"type": "stats", "heading": "Over land, km³ a year", "items": [
                       {"value": "113,000", "label": "precipitation", "prov": ["F1"]},
                       {"value": "73,000", "label": "evaporation", "prov": ["F1"]}]}], "source": {"text": "Trenberth", "prov": ["F1"]}}
    prs, _ = _draw(tmp_path_factory, [s], "rows")
    tops = [next(box(sh)[1] for sh in prs.slides[0].shapes if sh.has_text_frame and st["title"] in sh.text_frame.text) for st in steps]
    assert all(b - a > 0.8 for a, b in zip(tops, tops[1:]))         # one under the other, down the region
    assert tops[-1] > 5


def test_a_chart_asked_beside_its_words_stays_beside_them(tmp_path_factory):
    s = {"id": "1", "archetype": "grid", "layout": "side_main", "title": "Each degree of warming adds about 7% more vapour",
         "title_prov": ["F1"], "parts": [
             {"type": "text", "heading": "What changes", "bullets": [T("Heavier downpours overload drains and dams"),
                                                                   T("Drier soils lengthen droughts between storms"),
                                                                   T("Snow-fed rivers peak earlier in the year")]},
             {"type": "chart", "heading": "Frequency of a heavy rain day, times", "chart": {
                 "kind": "column", "unit": "x", "decimals": 1, "categories": ["Pre-industrial", "+1.0°C", "+1.5°C", "+2.0°C", "+4.0°C"],
                 "series": [{"name": "Frequency", "values": [1.0, 1.3, 1.5, 1.7, 2.7], "prov": ["F1"]}]}}],
         "source": {"text": "IPCC", "prov": ["F1"]}}
    prs, _ = _draw(tmp_path_factory, [s], "beside")
    sl = prs.slides[0]
    chart = next(box(sh) for sh in sl.shapes if sh.has_chart)
    words = next(box(sh) for sh in sl.shapes if sh.has_text_frame and "Heavier downpours" in sh.text_frame.text)
    assert words[2] <= chart[0] + 0.05 and chart[3] - chart[1] > 3.5


def test_the_line_under_a_pillars_name_is_a_heading_not_a_bullet():
    from engines.forge.parts import _pillar_blocks, pillar_units
    units = pillar_units([
        {"type": "text", "heading": "Governments", "lead": "Price and protect", "bullets": [T("Meter withdrawals"), T("Protect recharge zones")]},
        {"type": "text", "heading": "Companies", "lead": "Measure and reuse", "bullets": [T("Map sites"), T("Recycle process water")]}])
    lead = next(b for b in _pillar_blocks(units[0], 0) if "Price and protect" in str(b.get("text")))
    assert lead.get("bold") and not lead.get("bullet")


NEXT = [{"action": "Choose the pilot line", "detail": "Pick the high-downtime line."}, {"action": "Retrofit the gateways"},
        {"action": "Hire a reliability engineer", "detail": "One engineer per two plants."}, {"action": "Review the contract"}]


def test_a_detail_only_some_next_steps_have_makes_no_column():
    """The large rows of a short closing page drew "What it involves" with three of its four fields blank."""
    for steps in (NEXT, [dict(st, detail="") if j != 2 else st for j, st in enumerate(NEXT)]):
        assert R._closing_rows(None, {}, None, 1, steps, lambda st: "") is False      # the page puts it under its own step
