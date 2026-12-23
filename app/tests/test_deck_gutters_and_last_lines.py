"""Rules S15 (gutters) and S16 (last lines) of the spacing audit, and the faults a client saw beside them: a number larger
than the name of its step, rows that sat high in one deck and in the middle of another, chart labels on another line."""
from __future__ import annotations

import copy
import re
from types import SimpleNamespace

import pytest
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

from engines.forge import client_frame, last_line, line_labels
from engines.forge import render as R
from engines.forge import spacing as SP

IN = 914400


@pytest.fixture()
def page():
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    return prs.slides.add_slide(prs.slide_layouts[6])


def _words(tf, text, pt):
    tf.word_wrap = True
    r = tf.paragraphs[0].add_run()
    r.text, r.font.size, r.font.name = text, Pt(pt), "Arial"


def _tile(sl, name, x, y, w, h, text=""):
    sh = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, *(Inches(v) for v in (x, y, w, h)))
    sh.name = name
    sh.fill.solid()
    sh.fill.fore_color.rgb = RGBColor(0x0A, 0x25, 0x40)
    _words(sh.text_frame, text, 14)
    return sh


def _note(sl, name, x, y, w, h, text, pt=14):
    sh = sl.shapes.add_textbox(*(Inches(v) for v in (x, y, w, h)))
    sh.name = name
    _words(sh.text_frame, text, pt)
    return sh


def _found(sl, code) -> list:
    return [f["message"] for f in SP.audit_slide(sl) if f["code"] == code]


def _build(tmp_path, *slides):
    out = tmp_path / "d.pptx"
    R.render([dict(s) for s in slides], str(out), carry=False)
    prs = Presentation(str(out))
    return prs, [SP.audit_slide(s) for s in prs.slides]


def _text(prs) -> str:
    return re.sub(r"\s+", " ", " ".join(sh.text_frame.text for sl in prs.slides for sh in sl.shapes if sh.has_text_frame))


# ------------------------------------------------------------------ S15
def test_a_tile_and_the_words_beside_it_keep_a_gutter(page):
    for k in range(3):
        _tile(page, f"ov_Side{k}", 0.6, 1.6 + 1.7 * k, 2, 1.5, "Margin")
        w = _note(page, f"Words{k}", 2.72, 1.6 + 1.7 * k, 6, 1.5, "Revenue grew in every region of the group")
        w.text_frame.margin_left = 0
    assert _found(page, "S15_gutter")
    for sh in page.shapes:
        if sh.name.startswith("Words"):
            sh.left = Inches(2.82)
    assert not _found(page, "S15_gutter")


SUMMARY = {"archetype": "exec_summary", "title": "The plan pays back in two years", "blocks": [
    {"label": "Market", "text": "**Demand** grows by 6% a year in the three regions that matter most to the group"},
    {"label": "Cost", "text": "**Two** depots carry 40% of the cost and serve a fifth of the customers"},
    {"label": "Plan", "text": "**Closing** one depot saves $18M a year from the second half of 2027"}]}
SHIFT = {"archetype": "grid", "layout": "full", "title": "Four habits change", "parts": [
    {"type": "shift", "from_head": "Today", "to_head": "By June", "rows": [
        {"label": "Planning", "from": "Once a year", "to": "Every quarter"}, {"label": "Pricing", "from": "By habit", "to": "By customer value"},
        {"label": "Hiring", "from": "Agency first", "to": "Own people first"}, {"label": "Reports", "from": "Twelve files", "to": "One page"}]}]}
TORNADO = {"archetype": "chart_takeaway", "title": "Price moves profit more than volume", "takeaway": {"text": "Hold the price first"},
           "chart": {"kind": "tornado", "categories": ["Price", "Volume", "Material costs"], "unit": "$M",
                     "series": [{"name": "Low", "values": [-8, -5, -2]}, {"name": "High", "values": [7, 4, 3]}]}}
STEPS = {"archetype": "closing", "title": "Three steps start this month", "steps": [
    {"action": "Approve the sites", "detail": "Three depots go to the board together with their leases and the plan for their people.",
     "owner": "Steering committee", "timing": "December 2026"},
    {"action": "Name the leads", "detail": "One person answers for each depot.", "timing": "15 January 2027"},
    {"action": "Start the hiring", "detail": "Fourteen drivers and two planners.", "timing": "31 January 2027"}]}


@pytest.mark.parametrize("spec", [SUMMARY, SHIFT, TORNADO, STEPS], ids=["summary", "shift", "tornado", "steps"])
def test_the_engines_columns_keep_a_gutter_and_no_word_is_left_alone(tmp_path, spec):
    prs, found = _build(tmp_path, spec)
    assert not [f for f in found[0] if f["code"] in ("S15_gutter", "S16_last")]


# ------------------------------------------------------------------ S16
@pytest.mark.parametrize("text", ["On-time delivery across the three northern regions rose to 96.1%", "The board decides on both of the depots now"])
def test_a_last_word_alone_is_found_and_the_line_breaks_earlier(page, text):
    w = next(w / 100 for w in range(200, 600) if _alone(text, w / 100))
    sh = _note(page, "Claim", 0.6, 1.6, w, 1.2, text)
    sh.text_frame.margin_left = sh.text_frame.margin_right = 0
    assert _found(page, "S16_last")
    before = sh.text_frame.text, sh.width, sh.height
    assert last_line.settle(page) == 1
    assert not _found(page, "S16_last") and (sh.text_frame.text, sh.width, sh.height) == before
    assert len(sh.text_frame.paragraphs) == 1 and sh.text_frame.margin_right > 0


def _alone(text, w) -> bool:
    """Whether set at 14 pt Arial in w inches the text takes two lines with one word on the second."""
    from engines.forge.common import font_file, text_width_in
    path = font_file("Arial", False, False, R.METRIC)[0]
    head = text.rsplit(" ", 1)[0]
    return text_width_in(head, 14, path) <= 0.95 * w and text_width_in(text, 14, path) > 1.05 * w


def test_a_table_cell_that_ends_on_one_word_breaks_earlier(page):
    text = "On-time delivery across the three northern regions rose to 96.1%"
    w = next(w / 100 for w in range(200, 600) if _alone(text, w / 100))
    t = page.shapes.add_table(1, 2, Inches(0.6), Inches(1.6), Inches(w + 3), Inches(1)).table
    t.columns[0].width, t.columns[1].width = Inches(w), Inches(3)
    c = t.cell(0, 0)
    c.margin_left = c.margin_right = 0
    _words(c.text_frame, text, 14)
    assert _found(page, "S16_last") and last_line.settle(page) == 1
    assert not _found(page, "S16_last") and c.text_frame.text == text


def test_an_owner_and_a_date_never_break_at_the_dot_between_them(tmp_path):
    prs, found = _build(tmp_path, STEPS)
    who = next(sh for sh in prs.slides[0].shapes if sh.name == "When1").text_frame
    said = [p.text for p in who.paragraphs]
    assert found == [[]] and said in (["Steering committee", "December 2026"], ["Steering committee \u00b7 December 2026"])
    if len(said) == 1:
        sh = next(sh for sh in prs.slides[0].shapes if sh.name == "When1")
        assert R._need_w(said[0], who.paragraphs[0].runs[0].font.size.pt) <= sh.width / IN


# ------------------------------------------------------------------ pages of two steps, rows, the takeaway box
TWO = {"archetype": "closing", "title": "Two steps start this month", "steps": [
    {"action": "Choose a start date", "detail": "Any week in January or February.", "timing": "15 January 2027"},
    {"action": "Book the training", "detail": "One morning, before opening hours.", "timing": "31 January 2027"}]}
NAMES = {"archetype": "closing", "title": "Lunch at one", "steps": [{"action": "Pick a table"}, {"action": "Meet someone new"}]}


@pytest.mark.parametrize("spec", [TWO, NAMES], ids=["words", "names"])
def test_on_a_page_of_two_steps_the_name_is_larger_than_the_number(tmp_path, spec):
    prs, found = _build(tmp_path, spec)
    size = {r.text: r.font.size.pt for sh in prs.slides[0].shapes if sh.has_text_frame for p in sh.text_frame.paragraphs
            for r in p.runs if r.font.size}
    assert found == [[]] and size["01"] == size["02"] <= 32
    assert all(size[st["action"]] >= size["01"] for st in spec["steps"])


@pytest.mark.parametrize("words", ["", " with the leases, the plan for the people and the cost of the move, so that one vote settles all of it"])
def test_the_rows_of_next_steps_stand_on_one_middle(tmp_path, words):
    prs, _ = _build(tmp_path, dict(STEPS, steps=[dict(st, detail=st["detail"].rstrip(".") + words) for st in STEPS["steps"]] * 2))
    sl = prs.slides[0]
    rows = [sh for sh in sl.shapes if re.match(r"(Action|Detail|When|role_numeral_)\d$", sh.name)]
    assert len(rows) >= 18 and {sh.text_frame.vertical_anchor for sh in rows} == {MSO_ANCHOR.MIDDLE}


def test_the_words_of_the_takeaway_box_are_in_body_size(tmp_path):
    spec = {"archetype": "grid", "layout": "two", "title": "Service earns more", "takeaway": {"text": "Service sales grew even in 2020"}, "parts": [
        {"type": "chart", "heading": h, "chart": {"kind": "column", "categories": ["A", "B", "C"], "series": [{"name": h, "values": v}]}}
        for h, v in (("Margin, %", [24, 13, 6]), ("Growth, %", [6, 4, 2]))]}
    prs, _ = _build(tmp_path, spec)
    box = next(sh for sh in prs.slides[0].shapes if sh.name.startswith("Callout"))
    assert min(r.font.size.pt for p in box.text_frame.paragraphs for r in p.runs) >= 14


# ------------------------------------------------------------------ charts
def _lines(page, *series, low=0, high=40):
    cd = CategoryChartData()
    cd.categories = ["FY22", "FY23", "FY24", "FY25"]
    for k, v in enumerate(series):
        cd.add_series(f"S{k}", v)
    gf = page.shapes.add_chart(XL_CHART_TYPE.LINE_MARKERS, *(Inches(v) for v in (0.6, 1.6, 7, 4)), cd)
    va = gf.chart.value_axis
    va.minimum_scale, va.maximum_scale, va.visible = low, high, False
    for s in gf.chart.plots[0].series:
        s.data_labels.show_value, s.data_labels.position, s.data_labels.font.size = True, XL_LABEL_POSITION.ABOVE, Pt(12)
    return gf


def test_a_label_keeps_clear_of_the_other_lines(page):
    gf = _lines(page, (24, 25, 28, 30), (21, 21.5, 22, 22.5))
    assert "21" in line_labels.crowded(gf) and _found(page, "S14_labels")
    line_labels.settle(page)
    assert line_labels.crowded(gf) == [] and not _found(page, "S14_labels")


def test_a_label_keeps_clear_of_the_axis(page):
    gf = _lines(page, (17, 18, 19, 21), low=16, high=22)
    gf.height = Inches(1.9)
    gf.chart.plots[0].series[0].data_labels.position = XL_LABEL_POSITION.BELOW
    assert "17" in line_labels.crowded(gf)
    line_labels.settle(page)
    assert line_labels.crowded(gf) == []


def test_the_axis_of_a_peer_page_ends_with_the_bars(tmp_path):
    spec = {"archetype": "benchmark", "title": "Leaders earn on use", "benchmark": {"companies": ["A", "B", "C", "D", "E"], "panels": [
        {"title": "Use (%)", "unit": "%", "values": [11, 19, 14, 8, 21]}]}, "takeaway": {"text": "Above 18% use, sites make money"}}
    prs, _ = _build(tmp_path, spec)
    at = {sh.name: sh for sh in prs.slides[0].shapes}
    chart, last = at["ov_Bench1"], at["ov_BenchName5"]
    assert len(list(chart.chart.plots[0].categories)) == 5
    assert abs(chart.top + chart.height - last.top - last.height) < 0.02 * IN


# ------------------------------------------------------------------ Arabic, a client's footer
def test_the_number_of_a_step_stands_on_the_side_of_its_arabic_name(tmp_path):
    prs, _ = _build(tmp_path, {"archetype": "closing", "title": "قراران في يناير", "steps": [
        {"action": "اعتماد الميزانية", "detail": "يعتمد المجلس ميزانية المستودع الجديد", "timing": "يناير"},
        {"action": "تعيين مدير المشروع", "detail": "شخص واحد مسؤول عن المشروع", "timing": "فبراير"}]})
    nums = [p for sh in prs.slides[0].shapes if sh.has_text_frame for p in sh.text_frame.paragraphs if re.fullmatch(r"0[12]", p.text)]
    assert len(nums) == 2 and all(p.alignment == PP_ALIGN.RIGHT for p in nums)


def test_a_footer_says_confidential_only_when_the_master_does_not(page):
    lay = page.slide_layout
    words = "Harbor Ridge Capital | Strictly confidential"
    assert client_frame._once(words, lay) == words
    tag = lay.slide_master.shapes._spTree
    box = page.shapes.add_textbox(0, 0, IN, IN)
    box.text_frame.text = "STRICTLY CONFIDENTIAL"
    tag.append(box._element)
    assert client_frame._once(words, lay) == "Harbor Ridge Capital"
    assert client_frame._once("Harbor Ridge Capital", lay) == "Harbor Ridge Capital"


def test_words_in_a_circle_are_measured_in_the_room_a_circle_leaves(page):
    sh = _note(page, "ov_Set1", 4, 1.6, 3.37, 3.37, "Know how it works")
    sh._element.spPr.prstGeom.set("prst", "ellipse")
    sh.text_frame.margin_left = sh.text_frame.margin_right = Inches(0.42)
    assert _found(page, "S16_last") and last_line.settle(page) == 1 and not _found(page, "S16_last")


def test_dates_under_an_owner_are_as_large_as_the_words_beside_them(tmp_path):
    prs, _ = _build(tmp_path, {"archetype": "closing", "title": "Approve stage one", "steps": [
        {"action": "Release the money", "detail": "Win-back in five countries and the sensor contract.", "owner": "Board", "timing": "December 2026"},
        {"action": "Change the sales bonus", "detail": "Half of the bonus depends on service contracts.", "timing": "January 2027"},
        {"action": "Open talks with two firms", "detail": "No binding offer before gate one.", "timing": "July 2027"}]})
    size = {sh.name: sh.text_frame.paragraphs[0].runs[0].font.size.pt for sh in prs.slides[0].shapes if re.match(r"(Detail|When)\d", sh.name)}
    assert len(set(size.values())) == 1, size


@pytest.mark.parametrize("text,wide", [("A fee cap of 9% of sales and a two-year exit.", 3.35), ("Two trial month-ends", 1.75)])
def test_a_word_with_a_hyphen_is_not_cut_at_the_end_of_a_block(page, text, wide):
    """Programs may end a line on a hyphen, which left "year exit." alone under "a two-"."""
    sh = _note(page, "Action1", 1, 2, wide, 1, text)
    lines = lambda: [" ".join(a) for a, _w in last_line._lines(next(b for b in last_line.blocks(page) if b[0].name == "Action1")[2][0][0],  # noqa: E731
                                                                 next(b for b in last_line.blocks(page) if b[0].name == "Action1")[3])]
    assert lines()[0].endswith("-") and _found(page, "S16_last")
    assert last_line.settle(page) == 1 and not lines()[0].endswith("-") and not _found(page, "S16_last")


# ------------------------------------------------------------------ a deck written by a live model, redrawn
def _at(sl, name):
    sh = next(sh for sh in sl.shapes if re.fullmatch(name, sh.name))
    return sh.left / IN, sh.top / IN, sh.width / IN, sh.height / IN


PAIR = {"archetype": "grid", "title": "Mix and cost, not volume, lifted profit by 19% from the first quarter to the last", "layout": "halves",
        "subtitle": "Gross profit and units, first quarter against last",
        "parts": [{"type": "chart", "heading": "Gross profit, $", "chart": {
            "kind": "column", "categories": ["Q1 2026", "Q4 2026"], "series": [{"name": "Profit", "values": [87900, 104700]}],
            "delta": {"from": "Q1 2026", "to": "Q4 2026", "label": "+19%"}, "descriptors": ["Opening quarter", "Closing quarter"]}},
            {"type": "chart", "heading": "Units sold by product", "chart": {
                "kind": "stacked_column", "categories": ["Q1 2026", "Q4 2026"], "series": [
                    {"name": "Basic", "values": [1190, 1020]}, {"name": "Plus", "values": [1300, 1500]}],
                "delta": {"from": "Q1 2026", "to": "Q4 2026", "label": "+1%"}, "descriptors": ["Opening quarter", "Closing quarter"]}}],
        "takeaway": {"text": "**What it means:** a slip in the supply of Plus now outweighs any recovery of Basic"},
        "bullets": [{"text": "**Mix, not volume:** Plus rose while Basic fell and the total barely moved"}],
        "footnotes": ["Units were flat over the year.", "Cost per unit fell in Plus.", "Full year figures are not audited."]}


def test_words_under_two_charts_run_across_the_page_and_the_charts_share_their_height(tmp_path):
    prs, (found,) = _build(tmp_path, PAIR)
    sl = prs.slides[0]
    a, b, words = _at(sl, "Chart1"), _at(sl, "Chart2"), _at(sl, "Text4")
    assert a[1] == pytest.approx(b[1], abs=0.02) and a[3] == pytest.approx(b[3], abs=0.02) and a[3] > 2.2
    assert words[2] > 11 and words[1] >= a[1] + a[3] - 0.02
    assert not found, found
    notes = sl.notes_slide.notes_text_frame.text                # what one chart alone could draw is kept, once
    assert notes.count("Opening quarter") == 1 and "Opening quarter" not in _text(prs)


def test_a_low_stacked_chart_names_its_series_beside_the_last_stack(tmp_path):
    prs, _ = _build(tmp_path, PAIR)
    sl = prs.slides[0]
    basic, plus = _at(sl, "ov_SeriesName1"), _at(sl, "ov_SeriesName2")
    chart = next(sh for sh in sl.shapes if sh.name == "Chart2").chart
    assert not chart.has_legend and plus[1] + plus[3] <= basic[1] + 0.05 and basic[0] == plus[0]


GRID = {"archetype": "grid", "title": "Two approvals add $39,800 now and the review adds up to $28,900 more", "layout": "main_side", "parts": [
    {"type": "harvey", "heading": "Options scored 0 to 4 on gain, reach and dependency on volume", "criteria": ["Gross profit gain, USD", "Cells addressed", "Volume dependency"],
     "rows": [{"label": "Basic price to $54: $25,900", "scores": [4, 4, 1]}, {"label": "Cost cap at $85: $13,900", "scores": [3, 2, 4]},
              {"label": "Review to 40%: $28,900", "scores": [4, 3, 3]}, {"label": "Do nothing", "scores": [0, 0, 0]}]},
    {"type": "stats", "heading": "Review pool", "items": [{"value": "20 of 96", "label": "cells below 30% margin"},
                                                          {"value": "$186,900", "label": "revenue in those cells"}, {"value": "24.8%", "label": "margin in those cells"}]},
    {"type": "callout", "bullets": [{"text": "**Approve both now:** the two moves add $39,800, 10% of gross profit, and the cap does not depend on units."},
                                    {"text": "**Guardrail on Basic:** units already fell 14%, so the price assumes that volume holds and needs a monthly check."},
                                    {"text": "**Review with owners:** 20 cells offer $28,900 and need named owners at the monthly review."}]}]}


def test_two_panels_side_by_side_share_the_line_of_their_heads_and_their_foot(tmp_path):
    prs, (found,) = _build(tmp_path, GRID)
    sl = prs.slides[0]
    heads = [_at(sl, f"HeadingRule{k}")[1] for k in (1, 2)]
    assert heads[0] == pytest.approx(heads[1], abs=0.03)
    cell, box = _at(sl, r"ov_HvKey1_1"), _at(sl, "Callout3")      # the scale is the panel's last line: a half ball is explained
    assert cell[1] + cell[3] == pytest.approx(box[1] + box[3], abs=0.12)
    sizes = [r.font.size.pt for sh in sl.shapes if sh.name.startswith("ov_HvHead") for p in sh.text_frame.paragraphs for r in p.runs]
    assert min(sizes) >= 12 and "named owners" in _text(prs)
    assert not {f["code"] for f in found} & {"S2_rhythm", "S12_small", "S15_gutter", "S16_last"}, found


def test_figures_stand_in_a_row_before_words_leave_the_page():
    """In a column that is too tall, three figures one under another pushed a point of the box beside them into the notes."""
    from engines.forge import parts as P
    score, stats, box = GRID["parts"]
    stats = dict(stats, items=[dict(i, value=i["value"].replace("$186", "$1,186")) for i in stats["items"]])
    wide = R.span24(*next(sp for sp, slots in P.COLUMNS["main_stack"] if 1 in slots))[1]
    low, natural, _hi = P.measure(stats, wide, "panel")
    need = P.measure(box, wide, "panel")[1]
    assert low < natural - 0.2
    placed, over, _empty = P._compose_one([score, stats, box], "main_stack", "panel", 1.6, 1.6 + low + P.GAP + need + 0.05)
    assert over <= 0.01 and [b[3] for _j, b, p in placed if p is box][0] >= need - 0.01, placed


def test_the_points_beside_a_chart_keep_one_gap(tmp_path):
    _prs, (found,) = _build(tmp_path, {
        "archetype": "bar_takeaway", "title": "North leads sales at 267,561, 27% of the total",
        "chart": {"kind": "column", "categories": ["North", "South", "East", "West"], "series": [{"name": "Sales", "values": [267561, 240630, 237083, 229679]}]},
        "takeaway": {"text": "Sales by region"},
        "bullets": [{"text": "North has the highest sales, 267,561 (27% of 974,953)"}, {"text": "The peak is North at 267,561; the low is West at 229,679"}]})
    assert not found, found


def test_steps_stay_equally_high_when_their_words_grow(tmp_path):
    prs, _ = _build(tmp_path, {"archetype": "closing", "title": "Approve the price and the cap, then hold the weak cells to a 40% target", "steps": [
        {"action": "Approve the price", "detail": "Across all regions; lifts margin to 41% at current volume", "milestones": ["Guardrail: unit volume, which the price move assumes holds"]},
        {"action": "Approve the cost cap", "detail": "Caps the 15 cells averaging $93 a unit; supplier terms still to confirm", "milestones": ["Confirm supplier terms"]},
        {"action": "Commit to the review", "detail": "Weak cells run at 24.8% margin, below 30%; lifting them to the 40% target adds $28,900",
         "milestones": ["Assign a named owner to each weak cell", "Report each cell's margin against the target"]},
        {"action": "Protect supply and mix", "detail": "Plus earns 75% of gross profit on 74% of revenue, so a shock there moves total profit most", "milestones": ["Hold cost per unit at the level of the last quarter"]}],
        "footnotes": ["The gain assumes volume holds.", "The saving assumes supplier terms are confirmed.", "The review assumes each cell reaches the target."]})
    mids = sorted(sh.top + sh.height / 2 for sh in prs.slides[0].shapes if re.fullmatch(r"Action\d", sh.name))
    steps = [(b - a) / IN for a, b in zip(mids, mids[1:])]
    assert max(steps) - min(steps) < 0.05, steps


def test_a_point_that_is_all_bold_marks_nothing():
    said = {"lead": "**Plus is now the profit engine and Basic is the line to fix**", "bullets": []}
    assert "*" not in R._point_blocks(said, 14, 12)[0]["text"]
    said["lead"] = "**Plus:** now the profit engine, with Basic the line to fix"
    assert R._point_blocks(said, 14, 12)[0]["text"].startswith("**Plus:**")


def test_a_box_that_follows_figures_ends_with_the_panel_beside_it():
    from engines.forge import parts as P
    score, stats, box = GRID["parts"]
    stats = dict(stats, items=[dict(i, value=i["value"].replace("$186", "$1,186")) for i in stats["items"]])
    wide = R.span24(*next(sp for sp, slots in P.COLUMNS["main_stack"] if 1 in slots))[1]
    least = P.measure(stats, wide, "panel")[0] + P.GAP + P.measure(box, wide, "panel")[1]
    short = {}
    for k in range(40):                                  # from the lowest page the two fit on to one 2 in higher
        foot = 1.6 + least + k / 20
        placed, _over, _empty = P._compose_one([score, stats, box], "main_stack", "panel", 1.6, foot)
        (_x, y, _w, h), = [b for _j, b, p in placed if p.get("type") == "callout"]
        short[k / 20] = round(foot - y - h, 2)
    assert max(short.values()) <= 0.05, short


def test_the_page_number_of_a_point_stands_on_the_middle_of_its_row(tmp_path):
    points = [{"lead": f"Reason {k} for the plan of the board", "bullets": [{"text": "It pays back in two years"}, {"text": "It needs one vote"}]} for k in range(1, 4)]
    prs, _ = _build(tmp_path, {"archetype": "executive_summary", "title": "The plan pays back in two years", "points": points, "_pages": ["3-4", "5", "6"]})
    for k in range(1, 4):
        (_x, y, _w, h), (_x, top, _w, high) = (_at(prs.slides[0], f"{name}{k}") for name in ("PageRef", "ov_ClaimCell"))
        assert y + h / 2 == pytest.approx(top + high / 2, abs=0.03)


# ------------------------------------------------------------------ a deck on a client's dark template
OPTIONS = {"archetype": "grid", "title": "Three depots pay back in four years at our margin", "layout": "main_side", "parts": [
    {"type": "table", "heading": "Economics of the three options", "table": {
        "columns": ["Option", "Cash out", "Sales added", "Margin", "Profit a year", "Payback"],
        "rows": [["First three depots", "EUR 2.7M", "EUR 4.1M", "16%, group rate", "EUR 0.65M", "4.2 years"],
                 ["Night shift", "EUR 0.7M a year", "EUR 2.2M", "31.8% needed", "Loss EUR 0.35M", "No payback"],
                 ["Harbour site", "EUR 7.2M", "EUR 6.3M", "9%", "EUR 0.57M", "12.7 years"]]}},
    {"type": "callout", "conclusion": True, "bullets": [
        {"text": "**Buy three depots, not six**: EUR 2.7M now at our group rate."},
        {"text": "**Gate the night shift**: its staff cost more than the margin it earns today."},
        {"text": "**Reject the harbour site**: its margin is 7 points below ours."}]}],
    "footnotes": ["The margin of a new depot is the group rate; the second wave is released only once that margin is proven.",
                  "The lease of the harbour site ends in 2027 and two of its five halls need new roofs."],
    "source": {"text": "Management accounts"}}


def test_the_takeaway_of_a_short_table_is_one_panel_across_the_page_under_it(tmp_path):
    """Beside a table of three rows the pair left an inch of blank page over it, and the figures broke over two lines."""
    prs, found = _build(tmp_path, OPTIONS)
    sl = prs.slides[0]
    table = next(sh for sh in sl.shapes if sh.has_table)
    said = [sh for sh in sl.shapes if sh.has_text_frame and "Buy three depots" in sh.text_frame.text]
    assert len(said) == 1 and all(w in said[0].text_frame.text for w in ("Gate the night shift", "Reject the harbour"))
    (panel,) = said
    boxes = [sh.name for sh in sl.shapes if sh.name.startswith(("Callout", "ov_Tint"))]
    assert boxes == [panel.name]                                                # no box inside the box
    foot = table.top + sum(r.height for r in table.table.rows)
    assert 0.1 * IN < panel.top - foot < 0.5 * IN
    assert abs(panel.left - table.left) < 0.02 * IN and abs(panel.width - table.width) < 0.02 * IN
    assert min(r.font.size.pt for p in panel.text_frame.paragraphs for r in p.runs) >= 16                # words that fill it
    assert not [f for f in found[0] if f["code"] != "S1_fill"], found            # three rows do not fill a page alone


def test_figures_with_a_currency_code_stand_right_with_their_heads_and_clear_of_the_next_column(tmp_path):
    prs, _f = _build(tmp_path, OPTIONS)
    t = next(sh for sh in prs.slides[0].shapes if sh.has_table).table
    for ci in (1, 2):
        assert {t.cell(r, ci).text_frame.paragraphs[0].alignment for r in range(4)} == {PP_ALIGN.RIGHT}, ci
    assert t.cell(1, 3).text_frame.paragraphs[0].alignment == PP_ALIGN.LEFT      # words among the figures
    assert all(t.cell(r, 2).margin_right + t.cell(r, 3).margin_left >= 0.199 * IN for r in range(4))


def test_a_table_opens_its_rows_no_further_than_reads_well(tmp_path):
    from engines.forge import respace, validate_pptx
    prs, _f = _build(tmp_path, OPTIONS)
    out = tmp_path / "d.pptx"
    v = validate_pptx.validate(str(out), validate_pptx.load_rules(), render=False)
    assert not [f for f in v["failures"] if f["check"] == "stretched_rows"]
    sh = next(sh for sh in prs.slides[0].shapes if sh.has_table)
    assert all(r.height <= c * IN + 2 for r, c in zip(sh.table.rows, respace._row_caps(sh)))


def test_the_growth_arrow_is_as_exact_as_the_words_of_the_page():
    from engines.forge.chartforms import delta_label
    assert delta_label(17.9, 21.4, "pct", 1, "", "") == "+20%"
    assert delta_label(17.9, 21.4, "pct", 1, "", "", "Sales rose 19.6% to EUR 21.4M") == "+19.6%"
    assert delta_label(17.9, 21.4, "pct", 1, "", "", "A share of 119.6% of plan") == "+20%"
    assert delta_label(21.4, 17.9, "pct", 1, "", "", "Sales fell 16.4%") == "−16.4%"


CHART = {"archetype": "grid", "title": "Sales rose 19.6%, but waits and late cancellations show planning is the limit", "layout": "full",
         "parts": [{"type": "chart", "heading": "Group sales, EUR M", "chart": {
             "kind": "column", "categories": ["2023", "2024", "2025"], "series": [{"name": "Sales", "values": [15.2, 17.9, 21.4]}],
             "unit": "EUR M", "decimals": 1, "deltas": [{"from": "2024", "to": "2025", "format": "pct"}]}}],
         "metrics": [{"value": "78%", "label": "Room occupancy"}, {"value": "9 days", "label": "Wait for a first appointment"},
                     {"value": "18%", "label": "Late cancellations, over 7 days"}],
         "insights": [{"lead": "Cancellations double", "text": "Clients who wait over 7 days cancel twice as often as those seen within a week"},
                      {"lead": "Breakeven takes 7 to 19 months", "text": "The average is 11 months; the newest site is the slowest of them all"},
                      {"lead": "Each site earns EUR 1.53M", "text": "14 sites share EUR 21.4M, so growth needs longer hours or more sites"}],
         "takeaway": {"text": "**Longer hours first:** rooms at 78% against an 85% target leave 7 points that waiting clients can fill"},
         "footnotes": ["Growth in 2025 = EUR 21.4M / EUR 17.9M - 1 = 19.6%.", "Gap = 85% target less 78% actual = 7 points.",
                       "Clients who wait over 7 days cancel at 18%, against 9% of those seen within a week."],
         "source": {"text": "Site data"}}


def test_the_panel_beside_a_chart_keeps_every_point_at_12_pt(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_INSIGHT_VARY", "0")                                   # the panel, whatever the words need
    prs, _f = _build(tmp_path, CHART)
    sl = prs.slides[0]
    panel = next(sh for sh in sl.shapes if sh.name == "InsightPanel")
    said = re.sub(r"\s+", " ", panel.text_frame.text)
    for it in CHART["insights"]:
        assert it["lead"] in said and it["text"] in said
    assert min(r.font.size.pt for p in panel.text_frame.paragraphs for r in p.runs if r.font.size) >= 12
    chart = next(sh for sh in sl.shapes if sh.has_chart)
    assert chart.left + chart.width <= panel.left - 0.19 * IN


def test_the_rows_of_a_risk_table_are_one_height(tmp_path):
    long = "The second EUR 2.7M waits until rent and breakeven of the first wave are confirmed"
    rows = [{"label": f"**{a}** {b}", "cells": [{"lead": f"**{c}**", "bullets": [{"text": d}]}, {"lead": f"**{e}**", "bullets": [{"text": f}]}]}
            for a, b, c, d, e, f in (
                ("Staff", "42 hires, short market", "Hiring gap delays breakeven", "42 people are needed. A shortfall would push breakeven to 19 months", "Second wave waits", "3 sites stay on hold until hiring and breakeven are clear"),
                ("Leases", "4% to 6% a year", "Rent rises on new leases", "6 leases face 4% to 6% rises each year", "First wave stops at three", long),
                ("Rates", "autumn 2026", "Rates change between waves", "Rates change in autumn 2026, between the first and second waves", "Second wave at new rates", "EUR 2.7M stays on hold until the new rates clear breakeven"),
                ("Hours", "EUR 0.7M held", "The hours need a 31.8% margin", "At the 16% group margin, EUR 2.2M of new sales earns EUR 0.35M", "Finance confirms first", "Finance must confirm the 31.8% before release"))]
    prs, found = _build(tmp_path, {
        "archetype": "challenge_matrix", "title": "Two gates cap the risk of hiring, rent and rates before the second wave", "columns": ["Risk", "Exposure", "Gate"],
        "rows": rows, "footnotes": ["Release EUR 2.7M for the first three sites; the EUR 0.7M for longer hours waits for the finance team to confirm the added margin.",
                                    "Longer hours: EUR 0.7M a year of staff cost against EUR 2.2M of added sales needs a 31.8% margin (EUR 0.7M over EUR 2.2M); at 16% the sales earn EUR 0.35M."],
        "source": {"text": "Risk register"}})
    ys = [sh.top / IN for sh in prs.slides[0].shapes if sh.name.startswith("RowRule")]
    gaps = [b - a for a, b in zip(ys, ys[1:])]
    assert len(ys) == 3 and max(gaps) - min(gaps) < 0.02
    assert not [f for f in found[0] if f["code"] == "S8_set"]


def test_figures_beside_a_longer_list_of_steps_stand_on_its_rows(tmp_path):
    prs, found = _build(tmp_path, {"archetype": "grid", "title": "Fund the first wave now and gate the rest on margin", "layout": "halves", "_keep_layout": True, "parts": [
        {"type": "stats", "heading": "Decision", "items": [{"value": "EUR 3.4M", "label": "gated programme"}, {"value": "22 January", "label": "decision date"}]},
        {"type": "process", "heading": "Next steps and gates", "steps": [
            {"title": "Release the first wave", "text": "Approval funds three of six sites."},
            {"title": "Gate longer hours on margin", "text": "Release only when finance confirms the added margin."},
            {"title": "Hold the second wave", "text": "Three more sites wait for breakeven and hiring."},
            {"title": "Reject the harbour site", "text": "EUR 7.2M for EUR 6.3M of sales at a 9% margin."}]},
        ], "takeaway": {"text": "**Decision:** approve the EUR 3.4M programme"}, "source": {"text": "Board paper"}})
    at = {sh.name: sh.top / IN for sh in prs.slides[0].shapes}
    steps = [v for k, v in at.items() if k.startswith("ov_StepRule")]
    lines = [v for k, v in at.items() if k.startswith(("ov_StatRule", "ov_CalloutRule"))]
    assert len(steps) == 3 and len(lines) == 2
    assert all(min(abs(v - s) for s in steps) < 0.02 for v in lines), (steps, lines)
    assert not found[0], found


def test_a_dark_page_has_no_light_card_with_dark_words():
    a, p = client_frame.A, client_frame.P
    x = (f'<p:sld xmlns:p="{p}" xmlns:a="{a}"><p:sp><p:spPr><a:solidFill><a:schemeClr val="tx2"/></a:solidFill></p:spPr>'
         f'<p:txBody><a:p><a:r><a:rPr><a:solidFill><a:schemeClr val="bg1"/></a:solidFill></a:rPr><a:t>Buy</a:t></a:r></a:p></p:txBody></p:sp>'
         f'<p:sp><p:spPr><a:solidFill><a:schemeClr val="tx2"/></a:solidFill></p:spPr></p:sp></p:sld>').encode()
    got = re.findall(r'schemeClr val="(\w+)"', client_frame._dim(x).decode())
    assert got == ["bg2", "tx1", "tx2"]                                         # a mark without words keeps its colour


def test_a_narrow_table_never_parts_a_currency_code_from_its_figure():
    from engines.forge.common import text_width_in
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    t = copy.deepcopy(OPTIONS["parts"][0]["table"] if "table" in OPTIONS["parts"][0] else OPTIONS["parts"][0])
    gf = R._table(SimpleNamespace(carry_rows=None, track=lambda *a, **k: None), sl, 1, t, 0.5, 1.5, 5.93, 4.0)
    for row in list(gf.table.rows)[1:]:
        for cell, col in zip(row.cells, gf.table.columns):
            run = cell.text_frame.paragraphs[0].runs[0]
            for unit in re.findall(r"EUR [\d.]+M", cell.text_frame.text):
                assert text_width_in(unit, (run.font.size or Pt(12)).pt, R._font("body")) <= col.width / IN - 0.2, unit


def test_a_takeaway_taller_than_its_table_goes_under_it():
    from engines.forge import parts as P
    table, callout = copy.deepcopy(OPTIONS["parts"])
    callout["bullets"][1]["text"] += " The gate opens once finance confirms the margin on the added sales for two quarters."
    placed = [(0, (0.5, 1.45, 5.93, 4.5), table), (1, (6.64, 1.45, 2.4, 4.5), callout)]
    (_a, tb, _t), (_b, cb, _c) = P._level_feet(placed, "editorial", 6.03)
    assert cb[1] >= tb[1] + tb[3] and round(tb[2], 2) == round(cb[2], 2) == 8.54 and cb[1] + cb[3] <= 6.03
