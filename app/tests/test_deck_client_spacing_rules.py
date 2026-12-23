"""Rules S8 to S14 of the spacing audit: pages a client called badly spaced that had passed S1 to S7. Each rule flags the
drawing as it was, passes the drawing as it should be, and the engine's own pages keep it."""
from __future__ import annotations

import re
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


def test_a_line_over_a_column_stands_at_its_words(page):
    line = page.shapes.add_connector(1, Inches(0.6), Inches(1.6), Inches(3.4), Inches(1.6))
    line.name = "ov_StepRule1"
    words = _note(page, "ov_StepText1", 0.6, 4.2, 2.8, 2.0, "All 22 driver posts filled by 20 September", 20)
    assert any("heads starts" in f["message"] for f in SP.audit_slide(page))
    line.top = line.top + Inches(2.5)
    assert words.top > line.top and not any("heads starts" in f["message"] for f in SP.audit_slide(page))


def test_a_library_pages_cards_are_as_tall_as_their_words(page):
    """Two lines in the middle of cards 3.1 in tall, each narrower than the arrow over it."""
    from engines.forge import respace as RS
    said = (("Fill the posts", "All 22 driver posts filled by 20 September"), ("Reset the routes", "New route plan live since 1 October"),
            ("Win back service", "On-time delivery back to 96% by February"), ("Restore margin", "South region at 13% by June 2027"))
    for k, (name, words) in enumerate(said):
        x = 0.6 + 3.05 * k
        head = page.shapes.add_shape(MSO_SHAPE.CHEVRON, Inches(x), Inches(1.6), Inches(2.97), Inches(1.31))
        head.name = f"ov_Lib{k}_Text"
        _words(head, name, 16, MSO_ANCHOR.MIDDLE, "FFFFFF")
        _box(page, f"ov_Lib{k + 10}_Text", x, 3.2, 2.78, 3.1, words, 16, MSO_ANCHOR.MIDDLE)
    assert "S9_hollow" in _codes(page)
    assert RS.fit_cards(page, 1.6, 6.6)
    cards = [s for s in page.shapes if s.name.startswith("ov_Lib1") and s.name != "ov_Lib1_Text"]
    heads = [s for s in page.shapes if s not in cards]
    assert not _codes(page) & {"S9_hollow", "S1_fill", "S8_set"}
    assert [(c.left, c.width) for c in cards] == [(h.left, h.width) for h in heads]
    sizes = {r.font.size.pt for s in cards for p in s.text_frame.paragraphs for r in p.runs}
    assert len(sizes) == 1 and min(sizes) >= 20


def test_the_number_over_a_step_stays_on_one_line(tmp_path, monkeypatch):
    """"01" at 120 pt in a wide heading face broke into 0 and 1."""
    from engines.forge import parts as P
    face = R._font("body", True)
    monkeypatch.setattr(R, "_font", lambda role, bold=False: "wide" if role == "head" else face)
    from engines.forge import common as C
    real = C.text_width_in
    monkeypatch.setattr(C, "text_width_in", lambda t, z, f=None: real(t, z, face) * (1.4 if f == "wide" else 1.0))
    units = [{"head": a, "bullets": [{"text": b}]} for a, b in (("Fill the posts", "All 22 driver posts filled"), ("Restore margin", "South region at 13%"))]
    plan = P.step_columns_plan(units, 12.13, 5)
    assert plan and C.text_width_in("01", plan["fz"], "wide") <= plan["cw"] - 0.5


def test_the_points_under_a_table_are_not_larger_than_its_cells(tmp_path):
    spec = dict(TABLE, bullets=[{"text": t} for t in ("Lyon ran with 14% of driver posts empty through August",
                                                      "Posts were filled by 20 September and October is on plan", "Without Lyon the South would be 1% below plan")])
    sl = _build(tmp_path, spec)[0].slides[0]
    cells = {r.font.size.pt for s in sl.shapes if s.has_table for row in s.table.rows for c in row.cells for p in c.text_frame.paragraphs for r in p.runs if r.font.size}
    points = {r.font.size.pt for s in sl.shapes if s.has_text_frame and s.name.startswith("ov_Panel") for p in s.text_frame.paragraphs for r in p.runs if r.font.size}
    assert points and max(cells) - SP.TABLE_DROP <= max(points) <= max(cells) + 2


def test_close_rows_keep_their_words_when_the_checks_ask_for_more_room(tmp_path):
    """Each further round of the last layout pass wants more air under a text. Rows with a short date that wrapped were
    pushed past the foot, and the words of two of three next steps went to the notes."""
    from engines.forge import settle as ST
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    for _ in range(2):
        sl = prs.slides.add_slide(prs.slide_layouts[6])
    said = "Hedge 60% of second-half volume, which caps the exposure at two million a year"
    _note(sl, "Title", 1.5, 0.95, 11, 0.9, "Back the offer and settle fuel cover", 28)
    for k, (y, rule, more) in enumerate(((2.69, 4.01, " and the board sees it in the March paper with the bids of all three suppliers"), (4.12, 5.42, ""), (5.49, 0, ""))):
        _note(sl, f"Action{k}", 2.15, y, 3.02, 0.77, "Set the fuel cover policy", 20)
        _note(sl, f"Detail{k}", 5.29, y, 5.02, 1.18, said + more, 16)
        _note(sl, f"When{k}", 10.44, y, 2.21, 0.37, "January 2027", 16)
        if rule:
            sl.shapes.add_connector(1, Inches(1.55), Inches(rule), Inches(12.65), Inches(rule))
    _note(sl, "Source", 1.55, 6.6, 9, 0.3, "Source: operating plan", 9)
    path = str(tmp_path / "d.pptx")
    prs.save(path)
    bad = {"failures": [{"status": "fail", "rule": "P5", "check": "text_overflow", "slide": 2}]}
    done, _res = ST.settle_checked(path, lambda: bad, bad)
    left = " ".join(s.text_frame.text for s in Presentation(path).slides[1].shapes if s.has_text_frame)
    assert left.count("Set the fuel cover policy") == 3 and left.count("Hedge 60%") == 3, done


def test_the_section_name_over_a_title_is_not_the_body(tmp_path):
    """A template sets the section's name above the title: the page was scaled down to three quarters to fit under it."""
    from engines.forge import settle as ST
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    for _ in range(2):
        sl = prs.slides.add_slide(prs.slide_layouts[6])
    _note(sl, "Section", 1.5, 0.4, 8, 0.3, "Results", 12)
    _note(sl, "Title", 1.5, 0.85, 11, 0.9, "The South is the only region below plan", 28)
    _note(sl, "Points", 1.5, 2.2, 11, 4.2, "Lyon ran with 14% of driver posts empty through August", 14)
    path = str(tmp_path / "d.pptx")
    prs.save(path)
    assert ST.settle(path, only={2}) == []


SAID = [("Fill the posts", "All 22 driver posts filled", "All 22 driver posts are filled by 20 September and the agency contracts end with the month"),
        ("Reset the routes", "New route plan live", "The new route plan has been live since 1 October and takes two vans off the northern loop"),
        ("Win back service", "On time at 96%", "On-time delivery is back to 96% by February, measured at the customer's door every week"),
        ("Restore margin", "South at 13%", "The South region is at a 13% margin by June 2027 with fuel cover held at 60% of volume"),
        ("Hand over", "Region runs alone", "The regional team runs the plan alone from July, with one review a quarter by the board"),
        ("Close the review", "Board signs off", "The board signs off the recovery in September and the weekly report to the chair stops")]


@pytest.mark.parametrize("long", (False, True))
def test_three_to_six_steps_fill_the_page_with_few_words_and_with_many(tmp_path, long):
    """Five steps floated at the foot of the page under rules at its middle; six stood in tall strips with two lines."""
    pages = [{"archetype": "grid", "layout": "full", "title": f"The region recovers in {k} steps", "library": False,
              "parts": [{"type": "process", "steps": [{"title": s[0], "text": s[2 if long else 1]} for s in SAID[:k]]}]} for k in (3, 4, 5, 6)]
    prs, found = _build(tmp_path, *pages)
    assert found == [[], [], [], []]
    for sl, page in zip(prs.slides, pages):
        text = " ".join(" ".join(sh.text_frame.text for sh in sl.shapes if sh.has_text_frame).split())
        assert all(st["title"] in text and st["text"] in text for st in page["parts"][0]["steps"])


def test_a_clients_title_never_ends_on_a_line_of_two_words():
    from engines.forge import client_frame as CF
    title = "Two of six risks could move the full-year result by more than $5M each"
    for w in (x / 10 for x in range(70, 125)):                       # every width a template may give it
        if CF._wraps(title, w, 24, True) != 2:
            continue
        one, two = CF.two_lines(title, w, 24, True)
        words = title.split()
        first = next(k for k in range(len(words), 0, -1) if CF._wraps(" ".join(words[:k]), w, 24, True) == 1)
        assert two and len(two.split()) > 2 or len(words) - first > 3, (w, one, two)


def test_words_stay_under_their_head_and_their_lines_open_with_their_own_type(tmp_path):
    """Four issues: 0.6 in of nothing under the first row of heads, 0.3 in under the second, heads 0.03 in apart, and
    20 pt words on the pitch of 28 pt ones, so they ran out of their boxes."""
    import test_density as TD
    out = tmp_path / "d.pptx"
    R.render(TD.sample(), str(out), carry=False, density="present")
    sl = Presentation(str(out)).slides[1]
    at = {sh.name: sh for sh in sl.shapes}
    gap = [(at[f"Text{i}"].top - at[f"HeadingRule{i}"].top) / 914400 for i in (1, 2, 3, 4)]
    assert max(gap) <= 0.4 and max(gap) - min(gap) < 0.05, gap
    assert at["Heading1"].top == at["Heading2"].top and at["Heading3"].top == at["Heading4"].top
    for i in (1, 2, 3, 4):
        for p in at[f"Text{i}"].text_frame.paragraphs:
            assert p.line_spacing.pt <= 1.25 * max(r.font.size.pt for r in p.runs)


def test_two_next_steps_say_who_and_when_under_their_own_words(tmp_path):
    prs, found = _build(tmp_path, {"archetype": "closing", "title": "Two steps start this month", "steps": [
        {"action": "Approve the two positions", "detail": "One merchant target, one lending target", "owner": "Board", "timing": "31 March 2027"},
        {"action": "Check three names", "detail": "Test the quality of both books", "owner": "Deal lead", "timing": "31 January 2027"}]})
    at = {sh.name: sh.text_frame.text for sh in prs.slides[0].shapes if sh.has_text_frame}
    assert found == [[]] and at["When1"] == "Board · 31 March 2027" and at["When2"] == "Deal lead · 31 January 2027"
    assert list(at.values()).count("Owner and timing") == 2


def test_phases_with_a_date_and_three_points_keep_a_line_length_and_reach_the_foot(tmp_path):
    """Four phases of three points: 23 characters a line in low columns with a sixth of the page empty under them."""
    steps = [{"title": t, "when": w, "bullets": b} for t, w, b in (
        ("Prepare", "Q1-Q2 2027", ["Common chart of accounts", "Data rules agreed", "Gate: design signed"]),
        ("Wave 1", "Q2-Q3 2027", ["Two countries, 120 users", "Two trial month-ends", "Gate: books close in 6 days"]),
        ("Wave 2", "Q4 2027-Q1 2028", ["Three countries, 310 users", "Plant interfaces", "Gate: no critical fault for 30 days"]),
        ("Wave 3", "Q1-Q2 2028", ["Six countries, 210 users", "Old systems off", "Gate: 99% of data matched"]))]
    prs, found = _build(tmp_path, {"archetype": "grid", "layout": "full", "title": "Each phase ends with a gate the committee signs",
                                   "parts": [{"type": "process", "steps": steps}], "takeaway": {"text": ""}})
    text = " ".join(sh.text_frame.text for sh in prs.slides[0].shapes if sh.has_text_frame)
    assert found == [[]] and all(b in text for st in steps for b in (*st["bullets"], st["when"]))


def test_a_title_in_the_meshpool_look_never_ends_on_two_words(tmp_path):
    title = "Each phase ends with a gate the committee signs before money is released"
    for topic in ("Phases", ""):
        prs, _ = _build(tmp_path, {"archetype": "argument_only", "topic": topic, "title": f"{topic} | {title}" if topic else title,
                                   "blocks": [{"text": "**One** gate per phase"}, {"text": "**Two** signatures"}]})
        said = prs.slides[0].shapes.title.text_frame.text
        last = re.split(r"[\v\n]", said)[-1]
        assert said.replace("\v", " ").endswith("money is released") and (last == said or len(last.split()) > 3), said
        assert not topic or last != said                    # with its topic in front it takes two lines


def test_the_words_of_a_step_stay_level_with_its_name_and_date(tmp_path):
    """After the type grew, "What it involves" stood up to 0.2 in lower than the step's name and its date."""
    prs, found = _build(tmp_path, {"archetype": "closing", "title": "Join the round and help us switch on the next 5,000 shops", "steps": [
        {"action": "Meet the team", "detail": "A one-hour session on the product and the trading data.", "timing": "January 2027"},
        {"action": "Visit a live site", "detail": "See the controller at work in one of 440 shops.", "timing": "January 2027"},
        {"action": "Close the round", "detail": "$4.5M, of which $1.6M is already committed.", "timing": "February 2027"}]})
    at = {sh.name: (sh.top + sh.height / 2) / 914400 for sh in prs.slides[0].shapes}
    assert found == [[]]
    for i in (1, 2, 3):
        row = [at[f"{n}{i}"] for n in ("role_numeral_", "Action", "Detail", "When")]
        assert max(row) - min(row) < 0.03, row
    prs, found = _build(tmp_path, {"archetype": "closing", "title": "Hold the course and fix the South by the half year", "steps": [
        {"action": "Close the plant", "detail": "Ends $18M of yearly losses for a one-off cost of $11M.", "timing": "Q2 2027", "icon": "factory"},
        {"action": "Hire engineers", "detail": "Supports 20% services growth in the budget.", "timing": "May 2027", "icon": "users"},
        {"action": "Refinance the bond", "detail": "Leverage of 1.4 times supports a lower coupon.", "timing": "June 2027", "icon": "landmark"}]})
    mid = {sh.name: (sh.top + sh.height / 2) / 914400 for sh in prs.slides[0].shapes}
    icons = sorted(v for k, v in mid.items() if k.startswith("ov_Icon"))
    assert found == [[]] and len(icons) == 3 and all(abs(a - mid[f"Detail{i}"]) < 0.03 for i, a in enumerate(icons, 1))


@pytest.mark.parametrize("k", [3, 4])
def test_step_numbers_stay_near_the_titles_size(tmp_path, k):
    """"01" stood at 96 pt over words at 20: the largest thing on the page said the least."""
    said = [("Fill the posts", "All 22 driver posts filled by 20 September"), ("Reset the routes", "New route plan live since 1 October"),
            ("Win back service", "On-time delivery back to 96% by February"), ("Restore margin", "South region at 13% by June 2027")][:k]
    prs, found = _build(tmp_path, {"archetype": "grid", "layout": "full", "title": "Lyon recovers in a few steps", "parts": [
        {"type": "process", "steps": [{"title": a, "text": b} for a, b in said]}]})
    size = [(r.font.size.pt, r.text) for sh in prs.slides[0].shapes if sh.has_text_frame
            for p in sh.text_frame.paragraphs for r in p.runs if r.font.size]
    assert found == [[]] and max(z for z, t in size if t.strip()[:2] == "01") <= 32
    assert min(z for z, t in size if t in {b for _a, b in said}) >= 16


def test_two_charts_side_by_side_keep_a_clear_gap(tmp_path):
    """The rules over two charts ended 0.13 in apart and read as one line."""
    ch = lambda head, v: {"type": "chart", "heading": head, "chart": {"kind": "column", "categories": ["Q1", "Q2", "Q3", "Q4"],  # noqa: E731
                                                                      "series": [{"name": head, "values": v}]}}
    prs, found = _build(tmp_path, {"archetype": "grid", "layout": "halves", "title": "Revenue and margin rose together", "parts": [
        ch("Revenue, $M", [196, 201, 203, 214]), ch("Orders, thousand", [12, 13, 14, 15])]})
    a, b = sorted((sh.left / 914400, (sh.left + sh.width) / 914400) for sh in prs.slides[0].shapes if sh.name.startswith("HeadingRule"))
    assert found == [[]] and b[0] - a[1] >= 0.24 and abs((a[1] - a[0]) - (b[1] - b[0])) < 0.02


def test_a_row_of_arrows_has_no_odd_colour_left_when_a_step_is_dropped():
    """A client's row of five alternates two blues; with four steps one lighter arrow was left, as if it were marked."""
    from lxml import etree
    from pptx import Presentation
    from pptx.enum.dml import MSO_THEME_COLOR as TC
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Inches

    from engines.forge import component as CP
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[6])

    def row(cols):
        out = []
        for j, c in enumerate(cols):
            sh = sl.shapes.add_shape(MSO_SHAPE.CHEVRON, Inches(j * 2), Inches(2), Inches(1.9), Inches(1))
            sh.fill.solid()
            sh.fill.fore_color.theme_color, sh.text_frame.text = {"accent1": TC.ACCENT_1, "accent3": TC.ACCENT_3}[c], f"Step {j}"
            out.append(sh)
        CP._one_colour([(j, sh._element) for j, sh in enumerate(out)])
        return [re.search(r'<a:schemeClr val="(\w+)"', etree.tostring(sh._element.spPr).decode()).group(1) for sh in out]
    one, two = "accent1", "accent3"
    assert row([one, two, one, one]) == [one] * 4
    assert row([one, two, one, two]) == [one, two, one, two]         # their own beat stays
