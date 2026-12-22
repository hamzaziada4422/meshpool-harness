"""Rules S8 to S14 of the spacing audit: pages a client called badly spaced that had passed S1 to S7. Each rule flags the
drawing as it was, passes the drawing as it should be, and the engine's own pages keep it."""
from __future__ import annotations

import pytest
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR
from pptx.util import Inches, Pt

from engines.forge import legible, line_labels
from engines.forge import render as R
from engines.forge import spacing as SP


@pytest.fixture()
def page():
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    return prs.slides.add_slide(prs.slide_layouts[6])


def _box(sl, name, x, y, w, h, text="", pt=14, anchor=MSO_ANCHOR.TOP, fill="EEF2F8", ink="0A2540"):
    sh = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, *(Inches(v) for v in (x, y, w, h)))
    sh.name = name
    sh.fill.solid()
    sh.fill.fore_color.rgb = RGBColor.from_string(fill)
    sh.line.fill.background()
    _words(sh, text, pt, anchor, ink)
    return sh


def _note(sl, name, x, y, w, h, text, pt=14, anchor=MSO_ANCHOR.TOP, ink="0A2540"):
    sh = sl.shapes.add_textbox(*(Inches(v) for v in (x, y, w, h)))
    sh.name = name
    _words(sh, text, pt, anchor, ink)
    return sh


def _words(sh, text, pt, anchor, ink):
    tf = sh.text_frame
    tf.word_wrap, tf.vertical_anchor = True, anchor
    if text:
        r = tf.paragraphs[0].add_run()
        r.text, r.font.size, r.font.color.rgb = text, Pt(pt), RGBColor.from_string(ink)


def _codes(sl) -> set:
    return {f["code"] for f in SP.audit_slide(sl)}


def test_rows_of_one_set_are_one_height(page):
    for k, (y, h) in enumerate(((1.6, 0.8), (2.5, 1.3), (3.9, 1.3), (5.3, 1.0)), 1):
        _box(page, f"ov_ClaimCell{k}", 0.6, y, 5, h, "Revenue grew", anchor=MSO_ANCHOR.MIDDLE)
    assert "S8_set" in _codes(page)
    for k, sh in enumerate(page.shapes):
        sh.top, sh.height = Inches(1.6 + 1.25 * k), Inches(1.15)
    assert "S8_set" not in _codes(page)


def test_the_words_of_a_set_start_at_the_same_place(page):
    rows = [_box(page, f"ov_Cell{k}", 0.6, 1.6 + 1.25 * k, 5, 1.15, "Revenue grew") for k in range(1, 4)]
    assert "S8_set" not in _codes(page)
    rows[1].text_frame.margin_top = Inches(0.5)
    assert "S8_set" in _codes(page)


def test_what_stands_beside_a_row_lines_up_with_it(page):
    for k in range(1, 4):
        _note(page, f"Claim{k}", 0.6, 1.5 * k, 4, 1.2, "Revenue grew", anchor=MSO_ANCHOR.TOP)
        _note(page, f"Evidence{k}", 6, 1.5 * k, 6, 1.2, "Volumes rose while the price of a parcel held in every region " * 3, anchor=MSO_ANCHOR.MIDDLE)
    assert "S8_set" in _codes(page)
    for sh in page.shapes:
        sh.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    assert "S8_set" not in _codes(page)


def test_lines_that_end_together_start_together(page):
    _note(page, "Action1", 1.2, 2.2, 11, 0.5, "Sign the contract")
    a, b = (_box(page, n, x, y, w, 0.01) for n, x, y, w in (("HeadRule", 0.6, 2.0, 12.1), ("StepRule1", 1.2, 3.0, 11.5)))
    assert "S8_set" in _codes(page)
    b.left, b.width = a.left, a.width
    assert "S8_set" not in _codes(page)


def test_a_card_its_words_fill_less_than_half_is_too_big(page):
    card = _box(page, "ov_StepCard1", 0.6, 1.6, 3, 4.6, "Sign the contract with Halden", pt=16)
    assert "S9_hollow" in _codes(page)
    card.height = Inches(0.9)
    assert "S9_hollow" not in _codes(page)


def test_an_icon_keeps_a_gap_from_its_words(page):
    icon = _box(page, "ov_Icon_flag_1", 0.6, 2.0, 0.5, 0.5, fill="1F5BDB")
    words = _note(page, "Action1", 1.05, 2.0, 5, 0.5, "Sign the contract", anchor=MSO_ANCHOR.MIDDLE)
    assert icon.width and "S10_icon" in _codes(page)
    words.left = Inches(1.25)
    assert "S10_icon" not in _codes(page)


def _table(page, low, pt=16):
    t = page.shapes.add_table(4, 2, *(Inches(v) for v in (0.6, 1.6, 8, 2.0))).table
    for i, row in enumerate(t.rows):
        row.height = Inches(0.5)
        for c in row.cells:
            c.vertical_anchor = MSO_ANCHOR.MIDDLE if i else MSO_ANCHOR.BOTTOM
            c.margin_top = 0
            c.margin_bottom = 0 if i else Inches(low)
            r = c.text_frame.paragraphs[0].add_run()
            r.text, r.font.size = "Margin", Pt(pt)


@pytest.mark.parametrize(("low", "bad"), [(0.0, True), (0.11, False)])
def test_column_heads_keep_off_their_rule(page, low, bad):
    _table(page, low)
    assert ("S11_heads" in _codes(page)) is bad


@pytest.mark.parametrize(("pt", "bad"), [(11, True), (12, True), (14, False)])
def test_words_under_a_table_are_in_its_scale(page, pt, bad):
    _table(page, 0.11)
    _note(page, "ov_Panel", 0.6, 4.0, 8, 0.5, "Norwich ran none of the changes", pt=pt)
    assert ("S12_small" in _codes(page)) is bad


def test_small_words_are_for_sources_only(page):
    _note(page, "Source", 0.6, 7.0, 8, 0.3, "Source: company accounts", pt=9)
    assert "S12_small" not in _codes(page)
    _note(page, "PillarCard1", 0.6, 2.0, 8, 0.5, "Planning moved to a weekly cycle", pt=11)
    assert "S12_small" in _codes(page)


def test_weak_words_are_found_and_made_readable(page):
    _box(page, "ov_Num3", 0.6, 1.6, 2, 1, "3", pt=28, fill="D9D9D9", ink="2BB5A6")          # teal on grey
    _box(page, "ov_Head1", 3.6, 1.6, 2, 1, "Close", pt=16, fill="3E7CB1", ink="FFFFFF")      # white on a mid blue
    assert [f["value"] for f in SP.audit_slide(page) if f["code"] == "S13_ink"] == [1.8, 4.4]
    assert legible.settle(page) == 2
    assert "S13_ink" not in _codes(page)
    assert page.shapes[1].text_frame.paragraphs[0].runs[0].font.color.rgb == RGBColor(255, 255, 255)      # the fill went darker


def test_value_labels_stay_clear_of_their_line(page):
    cd = CategoryChartData()
    cd.categories = ["Q1", "Q2", "Q3", "Q4"]
    cd.add_series("Margin", (12.9, 13.1, 14.1, 14.7))
    ch = page.shapes.add_chart(XL_CHART_TYPE.LINE_MARKERS, *(Inches(v) for v in (0.6, 1.6, 6, 4)), cd).chart
    ch.value_axis.minimum_scale, ch.value_axis.maximum_scale = 12.5, 15
    lab = ch.plots[0].series[0].data_labels
    lab.show_value, lab.position, lab.font.size = True, XL_LABEL_POSITION.ABOVE, Pt(12)
    assert "S14_labels" in _codes(page)
    line_labels.settle(page)
    assert "S14_labels" not in _codes(page)
    assert min(line_labels.clearances(page.shapes[0])) >= SP.LABEL_CLEAR


def test_boxes_joined_by_lines_hang_from_their_middle(page):
    hub = _box(page, "ov_HubShape1", 0.6, 3.2, 2.5, 1.2, "Desk")
    for k in range(3):
        _box(page, f"ov_Spoke1_{k}", 5, 1.8 + 1.4 * k, 6, 1.2, "Clinics and wards", anchor=MSO_ANCHOR.MIDDLE)
    assert _codes(page) & {"S4_balance", "S6_align", "S8_set"} == set()
    hub.top = Inches(2.2)
    assert "S4_balance" in _codes(page)


# ------------------------------------------------------------------ the engine's own pages
def _build(tmp_path, *slides, **k):
    r = R.render([dict(s) for s in slides], str(tmp_path / "d.pptx"), carry=False, **k)
    assert r["errors"] == []
    prs = Presentation(tmp_path / "d.pptx")               # slide by slide: SP.audit takes the first page for a cover
    return prs, [[f["code"] + " " + f["message"] for f in SP.audit_slide(sl)] for sl in prs.slides]


STEPS = {"archetype": "grid", "title": "Lyon recovers in four steps", "library": False, "parts": [{"type": "process", "steps": [
    {"title": "Fill the posts", "text": "All 22 driver posts filled by 20 September"}, {"title": "Reset the routes", "text": "New route plan live since 1 October"},
    {"title": "Win back service", "text": "On-time delivery back to 96% by February"}, {"title": "Restore margin", "text": "South region at 13% by June 2027"}]}]}
MATRIX = {"archetype": "risk_matrix", "title": "Two of six risks could move the result", "items": [
    {"label": a, "x": x, "y": y} for a, x, y in (("Halden renewal lost", 2, 3), ("Fuel hedge expiry", 3, 2), ("Driver shortage", 2, 2),
                                                 ("Sorting system outage", 1, 3), ("New toll rules", 3, 1), ("Depot lease in Lille", 1, 1))],
    "takeaway": {"text": "**Halden and fuel need board attention now**"}, "bullets": ["Halden brings $38M of revenue a year", "Each 10% rise in fuel costs $5.1M"]}
TABLE = {"archetype": "table_focus", "title": "The South is the only region below plan", "table": {
    "columns": ["Region", "Revenue", "Plan", "Difference", "EBITDA margin", "On-time"], "rows": [
        ["North", "82.4", "79.0", "+3.4", "16.8%", "97.0%"], ["Central", "61.0", "59.5", "+1.5", "15.2%", "96.4%"],
        ["West", "38.2", "37.8", "+0.4", "13.9%", "96.2%"], ["South", "32.4", "35.1", "-2.7", "8.7%", "92.8%"]], "size": 12},
    "takeaway": {"text": "**Lyon accounts for $2.3M of the $2.7M shortfall**"},
    "bullets": ["Lyon ran with 14% of driver posts empty through August", "Posts were filled by 20 September and October is on plan"]}
LINE = {"archetype": "grid", "layout": "halves", "title": "Margin rose for the third quarter in a row", "library": False, "parts": [
    {"type": "chart", "heading": h, "chart": {"kind": k, "categories": ["Q3 25", "Q4 25", "Q1 26", "Q2 26", "Q3 26"], "series": [{"name": h, "values": v}],
                                              "unit": u, "decimals": 1}} for h, k, v, u in
    (("Revenue, $M", "column", [196, 201, 203, 208, 214], "$M"), ("EBITDA margin, %", "line", [12.9, 13.1, 13.6, 14.1, 14.7], "%"))]}
CLOSING = {"archetype": "closing", "title": "Back the Halden offer before March", "steps": [
    {"action": "Approve the Halden terms", "detail": "A three-year price hold in return for a volume floor", "owner": "CEO", "timing": "January 2027"},
    {"action": "Set the fuel cover policy", "detail": "Hedge 60% of second-half volume, which caps the exposure at $2M", "owner": "CFO", "timing": "February 2027"},
    {"action": "Report on Lyon each month", "detail": "Driver posts, on-time delivery and margin", "owner": "COO", "timing": "Monthly to June 2027"}]}


@pytest.mark.parametrize("spec", [STEPS, MATRIX, TABLE, LINE, CLOSING], ids=["steps", "matrix", "table", "line", "closing"])
def test_the_pages_the_client_named_have_no_finding(tmp_path, spec):
    prs, bad = _build(tmp_path, spec)
    assert bad == [[]]
    said = " ".join(s.text_frame.text for s in prs.slides[0].shapes if s.has_text_frame)
    for k in ("steps", "items"):
        for it in spec.get(k) or [x for p in spec.get("parts") or [] for x in p.get(k) or []]:
            assert all(str(it[f]) in said for f in ("title", "text", "label", "action", "detail", "owner") if it.get(f))


def test_next_steps_start_at_the_content_margin(tmp_path):
    prs, _bad = _build(tmp_path, CLOSING)
    body = [s for s in prs.slides[0].shapes if not s.is_placeholder and s.width and not s.name.startswith("Firm")]
    assert abs(min(s.left for s in body) - Inches(R.LEFT)) < Inches(0.02)
    rules = [s.left for s in body if s.name.endswith("Rule") or s.name.startswith("StepRule")]
    assert rules and max(rules) - min(rules) < Inches(0.02)


def test_uneven_points_beside_each_other_share_a_row_height(tmp_path):
    prs, bad = _build(tmp_path, {"archetype": "executive_summary", "title": "Profit came in ahead of plan", "points": [
        {"lead": a, "bullets": b} for a, b in (("Revenue grew 9.2%", ["Volumes rose 11%"]),
                                               ("EBITDA reached $31.4M against a plan of $29.3M", ["Lower linehaul cost added $3.2M", "It offset $1.8M of wages"]),
                                               ("The Halden contract is up", ["It is worth $38M a year"]))]})
    assert bad == [[]]
    cells = [s.height for s in prs.slides[0].shapes if s.name.startswith("ov_ClaimCell")]
    assert len(cells) == 3 and max(cells) - min(cells) < Inches(0.02)


def test_sizes_come_from_the_decks_scale_so_nothing_shrinks_after_the_audit(tmp_path):
    from engines.forge import typescale as TS
    pages = [{"archetype": "table_focus", "title": "Leeds leads", "table": {"columns": ["Store", "Sales", "Growth"], "rows": [
        ["Leeds", "9.4", "+14%"], ["Bath", "6.8", "+12%"], ["Cardiff", "8.1", "+5%"]]}, "takeaway": {"text": "Both ran all three"},
        "bullets": ["Norwich ran none of the changes"]}]
    prs, bad = _build(tmp_path, *pages)
    assert bad == [[]]
    before = [r.font.size for s in prs.slides[0].shapes if s.has_text_frame for p in s.text_frame.paragraphs for r in p.runs]
    TS.harmonize(str(tmp_path / "d.pptx"))
    after = Presentation(tmp_path / "d.pptx").slides[0]
    assert before == [r.font.size for s in after.shapes if s.has_text_frame for p in s.text_frame.paragraphs for r in p.runs]
