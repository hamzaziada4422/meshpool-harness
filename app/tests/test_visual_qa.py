"""Visual QA (V3): overlaps the box checks cannot see are caught on the drawn page, and renderer-scope layout
failures are re-laid out automatically.

render_qa.py (pixels and PDF geometry), visual_check P37 (declared overlays), relayout.py (the repair ladder),
review.layout_review (the layout-only look at contact sheets)."""
import copy
import json
import os
import sys
import warnings
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore")
os.environ.setdefault("MH_ALLOW_SYSTEM_SOFFICE", "1")

from pptx import Presentation  # noqa: E402
from pptx.dml.color import RGBColor  # noqa: E402
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE  # noqa: E402
from pptx.util import Inches, Pt  # noqa: E402

from engines.forge import relayout as RL  # noqa: E402
from engines.forge import render_qa as RQ  # noqa: E402
from engines.forge import review as RV  # noqa: E402
from engines.forge import visual_check as VC  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures" / "forge_kb_briefs"


def _soffice() -> bool:
    import shutil
    return bool(shutil.which("soffice") or shutil.which("libreoffice"))


needs_office = pytest.mark.skipif(not _soffice(), reason="LibreOffice is not installed")


def _deck(path, build):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    build(sl)
    prs.save(path)
    return str(path)


def _text(sl, x, y, w, h, text, name, size=14, color=None, align=None):
    tb = sl.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tb.name = name
    tf = tb.text_frame
    tf.word_wrap = True
    tf.text = text
    r = tf.paragraphs[0].runs[0]
    r.font.size = Pt(size)
    if color:
        r.font.color.rgb = RGBColor(*color)
    if align is not None:
        tf.paragraphs[0].alignment = align
    return tb


def _line(sl, x0, y0, x1, y1, name, rgb=(10, 26, 47), pt=2.0):
    ln = sl.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x0), Inches(y0), Inches(x1), Inches(y1))
    ln.name = name
    ln.line.color.rgb = RGBColor(*rgb)
    ln.line.width = Pt(pt)
    return ln


# ------------------------------------------------------------------ the drawn page (render_qa)
@needs_office
def test_line_drawn_through_a_label_is_found_on_the_page(tmp_path):
    from engines.forge.common import soffice_convert

    def build(sl):
        _text(sl, 4, 3, 1.2, 0.4, "8.1x", "Label")
        _line(sl, 4.3, 1.0, 4.3, 6.0, "ov_Median")
    pdf = soffice_convert(_deck(tmp_path / "a.pptx", build), "pdf", str(tmp_path), 120)
    got = RQ.analyse(str(pdf))
    assert any(f["check"] in ("render_line_through_label", "render_ink_through_text") for f in got), got


def test_a_label_read_back_as_glyph_codes_is_unreadable():
    """The bundled LibreOffice on a Mac exports some fonts without a text map: PDFium reads '!\\x10\\x08"' for a
    label. It cannot be matched to the master's words, so the line-through check skips it (the sample deck failed
    falsely on a Mac; proved there with test_brand)."""
    assert RQ.unreadable('!\x10\x08"\x15\x16#$\x17')
    assert not RQ.unreadable("Revenue 2025") and not RQ.unreadable("Q1\tQ2") and not RQ.unreadable("")


@needs_office
def test_a_clean_slide_has_no_findings(tmp_path):
    from engines.forge.common import soffice_convert

    def build(sl):
        _text(sl, 4, 3, 1.2, 0.4, "8.1x", "Label")
        _line(sl, 6.5, 1.0, 6.5, 6.0, "ov_Median")
    pdf = soffice_convert(_deck(tmp_path / "b.pptx", build), "pdf", str(tmp_path), 120)
    assert RQ.analyse(str(pdf)) == []


@needs_office
def test_text_on_a_fill_it_hardly_stands_out_from_is_found(tmp_path):
    from engines.forge.common import soffice_convert

    def build(sl):
        box = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(3), Inches(3), Inches(3), Inches(1))
        box.fill.solid()
        box.fill.fore_color.rgb = RGBColor(0xD6, 0xE4, 0xF7)
        box.line.fill.background()
        box.text_frame.text = "Pale on pale"
        r = box.text_frame.paragraphs[0].runs[0]
        r.font.size = Pt(20)
        r.font.color.rgb = RGBColor(255, 255, 255)
    pdf = soffice_convert(_deck(tmp_path / "c.pptx", build), "pdf", str(tmp_path), 120)
    assert any(f["check"] == "render_low_contrast" for f in RQ.analyse(str(pdf)))


@needs_office
def test_other_drawing_across_a_label_is_found(tmp_path):
    from engines.forge.common import soffice_convert

    def build(sl):
        _text(sl, 4, 3, 1.4, 0.5, "Marlow", "Label", size=20)
        bar = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(4.3), Inches(2.9), Inches(0.4), Inches(0.7))
        bar.fill.solid()
        bar.fill.fore_color.rgb = RGBColor(0x1F, 0x5B, 0xDB)
        bar.line.fill.background()
        sl.shapes._spTree.remove(bar._element)              # the bar is drawn first, under the label
        sl.shapes._spTree.insert(2, bar._element)
    pdf = soffice_convert(_deck(tmp_path / "d.pptx", build), "pdf", str(tmp_path), 120)
    assert any(f["check"] == "render_ink_through_text" for f in RQ.analyse(str(pdf)))


def test_pale_gridlines_are_not_clashes():
    assert RQ.contrast((191, 191, 191), (255, 255, 255)) < 2.0


@needs_office
@pytest.mark.parametrize("masked", [True, False])
def test_a_label_with_a_ground_of_its_own_hides_the_line_behind_it(tmp_path, masked):
    """What is drawn decides, not the name of the shape: a flow's label stood on a ground of its own and was reported."""
    from engines.forge.common import soffice_convert

    def build(sl):
        for i, w in enumerate(("What is left, above 1.30x cover", "\u0641\u0627\u0626\u0636 \u0627\u0644\u0646\u0642\u062f")):
            _line(sl, 5.0 + 4 * i, 1.0, 5.0 + 4 * i, 6.0, "Flow line", rgb=(0x40, 0x60, 0x90), pt=.75)
            box = _text(sl, 3.5 + 4 * i, 3, 3, 0.3, w, "Flow words")
            if masked:
                box.fill.solid()
                box.fill.fore_color.rgb = RGBColor(255, 255, 255)
    pdf = soffice_convert(_deck(tmp_path / "m.pptx", build), "pdf", str(tmp_path), 120)
    got = RQ.analyse(str(pdf))
    assert (got == []) is masked, got


def test_contrast_of_white_on_pale_blue_is_low():
    assert RQ.contrast((255, 255, 255), (0xD6, 0xE4, 0xF7)) < 1.5
    assert RQ.contrast((10, 26, 47), (255, 255, 255)) > 10


# ------------------------------------------------------------------ declared overlays (P37)
def test_overlay_text_over_text_is_a_clash(tmp_path):
    def build(sl):
        _text(sl, 3, 3, 2, 0.4, "Revenue 410", "Label")
        _text(sl, 3.1, 3.05, 2, 0.4, "CAGR 12%", "ov_Callout")
    got = [f for f in VC.check(_deck(tmp_path / "e.pptx", build)) if f["rule"] == "P37"]
    assert got and "overlaps" in got[0]["message"]


def test_overlay_line_through_text_is_a_clash_but_beside_it_is_not(tmp_path):
    def through(sl):
        _text(sl, 3, 3, 2, 0.4, "Median 7.9x", "Label")
        _line(sl, 3.8, 1, 3.8, 6, "ov_BenchMedian")

    def beside(sl):
        _text(sl, 3, 3, 2, 0.4, "Median 7.9x", "Label")
        _line(sl, 6.5, 1, 6.5, 6, "ov_BenchMedian")
    bad = [f for f in VC.check(_deck(tmp_path / "f.pptx", through)) if f["rule"] == "P37"]
    ok = [f for f in VC.check(_deck(tmp_path / "g.pptx", beside)) if f["rule"] == "P37"]
    assert bad and "runs through" in bad[0]["message"]
    assert ok == []


def test_p37_is_a_named_rule_and_the_fixture_decks_stay_clean():
    assert "P37" in VC.RULES and VC.NAMES["P37"]
    from engines.forge.render import render
    slides = json.loads((FIXTURES / "05_investor_update" / "slides.json").read_text())
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        render(slides, f"{td}/d.pptx", carry=False, density="balanced", fix_labels=False)
        assert [f for f in VC.check(f"{td}/d.pptx") if f["rule"] == "P37" and f["status"] == "fail"] == []


# ------------------------------------------------------------------ the repair ladder (relayout)
def _fail(slide, check, rule="P1", msg="Slide 1: a line runs through or under a label: '8.1x' x."):
    return {"rule": rule, "check": check, "status": "fail", "severity": "error", "fix_scope": "renderer",
            "slide": slide, "message": msg}


def test_only_renderer_layout_findings_are_picked_up():
    res = {"failures": [_fail(2, "render_line_through_label"), _fail(3, "overlay_clash", "P37"),
                        dict(_fail(4, "render_line_through_label"), fix_scope="content"),
                        dict(_fail(5, "render_line_through_label"), status="not_run"),
                        _fail(6, "render_outside_box")]}
    assert sorted(RL.layout_failures(res)) == [2, 3]


def test_benchmark_labels_move_off_the_median_line_in_order():
    s = {"archetype": "benchmark", "benchmark": {"companies": ["A"], "panels": [{"values": [1], "median": 1}]}}
    f = [_fail(1, "render_line_through_label")]
    one, tag1 = RL.next_step(s, [], f)
    assert one["label_pos"] == "inside_base" and tag1 == "label_position:inside_base"
    two, tag2 = RL.next_step(one, [tag1], f)
    assert two["label_pos"] == "outside_end"
    assert RL.next_step(two, [tag1, tag2], f) is None
    assert "label_pos" not in s                                           # the input slide is never changed


def test_low_contrast_flips_one_series_at_a_time():
    s = {"archetype": "stacked_composition", "chart": {"kind": "stacked_bar", "categories": ["a"],
                                                       "series": [{"name": "x", "values": [1]}, {"name": "y", "values": [2]}]}}
    f = [_fail(1, "render_low_contrast")]
    a, t1 = RL.next_step(s, [], f)
    assert a["chart"]["series"][0]["label_ink"] == "dark" and t1.endswith("series1")
    b, t2 = RL.next_step(s, [t1], f)
    assert b["chart"]["series"][1]["label_ink"] == "dark"


def test_the_next_ranked_alternative_is_tried_last_and_consumed():
    s = {"archetype": "table_focus", "title": "t", "visual_alternatives": [{"archetype": "bar_takeaway"},
                                                                           {"archetype": "column_trend"}]}
    f = [_fail(1, "render_collision", msg="Slide 1: rendered text overlaps other text: 'a' x 'b'.")]
    new, tag = RL.next_step(s, [], f)
    assert new["archetype"] == "bar_takeaway" and tag == "alternative:1"
    assert [a["archetype"] for a in new["visual_alternatives"]] == ["column_trend"]


def _fake_draw(slides, fixed_when):
    """A draw() whose findings depend on the slides: fixed_when(slide) is True when slide n draws clean."""
    def draw():
        fails = [_fail(n, "render_line_through_label") for n, s in enumerate(slides, 1) if not fixed_when(s)]
        return {}, {"failures": fails}
    return draw


def test_repair_keeps_a_step_that_clears_the_slide():
    slides = [{"archetype": "benchmark", "benchmark": {}}, {"archetype": "cover"}]
    rep = RL.repair(slides, _fake_draw(slides, lambda s: s["archetype"] == "cover" or s.get("label_pos") == "inside_base"))
    assert rep["before"] == 1 and rep["after"] == 0 and rep["fixed"] == [1] and rep["unresolved"] == {}
    assert slides[0]["label_pos"] == "inside_base"


def test_repair_puts_a_step_back_when_it_does_not_help_and_says_which_slide_failed():
    slides = [{"archetype": "benchmark", "benchmark": {}}]
    rep = RL.repair(slides, _fake_draw(slides, lambda s: False), max_rounds=3)
    assert rep["after"] == 1 and rep["fixed"] == []
    assert "label_pos" not in slides[0]                                   # every step reverted
    assert "Slide 1 could not be laid out cleanly" in rep["unresolved"][1]
    assert rep["rounds"] <= 3


def test_repair_stops_after_the_round_cap():
    slides = [{"archetype": "benchmark", "benchmark": {}}]
    calls = []

    def draw():
        calls.append(1)
        return {}, {"failures": [_fail(1, "render_line_through_label")]}
    RL.repair(slides, draw, max_rounds=1)
    assert len(calls) <= 4


def test_repair_leaves_computed_pages_alone():
    slides = [{"archetype": "agenda"}]
    rep = RL.repair(slides, _fake_draw(slides, lambda s: False), skip=lambda i: True)
    assert rep["unresolved"] == {} and slides == [{"archetype": "agenda"}]


# ------------------------------------------------------------------ the case the research reproduced
def _slide6_deck(tmp_path, label_pos=None):
    from engines.forge.render import render
    slides = json.loads((FIXTURES / "02_due_diligence" / "slides.json").read_text())[5:6]
    if label_pos:
        slides[0]["label_pos"] = label_pos
    out = str(tmp_path / f"s6_{label_pos}.pptx")
    r = render(slides, out, carry=False, density="balanced", fix_labels=False)
    return out, json.loads(Path(r["provenance"]).read_text())


def _line_on_top(path):
    """The median line drawn over the bars. Under them, as the renderer sets it, a bar hides it, and nothing runs through the label on the bar."""
    prs = Presentation(path)
    tree = prs.slides[0].shapes._spTree
    line = next(sh._element for sh in prs.slides[0].shapes if sh.name == "ov_Bench1Median")
    tree.remove(line)
    tree.append(line)
    prs.save(path)


@needs_office
def test_median_line_through_the_peer_labels_fails_before_and_passes_after_the_relayout(tmp_path):
    from engines.forge.common import load_rules
    from engines.forge.validate_pptx import validate
    rules = load_rules()
    p, prov = _slide6_deck(tmp_path)                       # the renderer now places each label clear of the lines
    first = validate(p, rules, provenance=prov, render=True, density="balanced")
    assert not any(f["check"] == "render_line_through_label" and f["status"] == "fail" for f in first["failures"])
    p, prov = _slide6_deck(tmp_path, "inside_end")         # forced back to the bar end: the bar hides the line
    under = validate(p, rules, provenance=prov, render=True, density="balanced")
    assert not any(f["check"].startswith("render_") and f["status"] == "fail" for f in under["failures"])
    _line_on_top(p)                                        # over the bars the median crosses the labels
    before = validate(p, rules, provenance=prov, render=True, density="balanced")
    assert any(f["check"] == "render_line_through_label" and f["status"] == "fail" for f in before["failures"])
    slides = json.loads((FIXTURES / "02_due_diligence" / "slides.json").read_text())[5:6]
    slides[0]["label_pos"] = "inside_end"

    def draw():
        from engines.forge.render import render
        r = render(slides, p, carry=False, density="balanced", fix_labels=False)
        _line_on_top(p)
        return r, validate(p, rules, provenance=json.loads(Path(r["provenance"]).read_text()), render=True,
                           density="balanced")
    rep = RL.repair(slides, draw)
    assert rep["fixed"] == [1] and rep["unresolved"] == {}
    assert slides[0]["label_pos"] == "inside_base"
    _, res = draw()
    assert RL.layout_failures(res) == {}


@needs_office
def test_stacked_labels_on_a_pale_segment_are_readable_after_the_relayout(tmp_path):
    from engines.forge.common import load_rules
    from engines.forge.render import render
    from engines.forge.validate_pptx import validate
    rules = load_rules()
    slides = json.loads((FIXTURES / "04_post_merger_integration" / "slides.json").read_text())[3:4]
    p = str(tmp_path / "s4.pptx")

    def draw():
        r = render(slides, p, carry=False, density="balanced", fix_labels=False)
        return r, validate(p, rules, provenance=json.loads(Path(r["provenance"]).read_text()), render=True,
                           density="balanced")
    rep = RL.repair(slides, draw)
    # the pale Amber segment came from a library preset that set no fill, leaving the app's default pale accent
    # under white labels; every series now carries its palette colour and labels the ink for it, so the first draw
    # is clean and the relayout has nothing to flip (its label_colour step is covered above)
    assert rep["before"] == rep["after"] == 0 and not rep["unresolved"]
    from pptx import Presentation
    from engines.forge import meaning as MG
    ch = next(sh for sh in Presentation(p).slides[0].shapes if sh.has_chart).chart
    for se in ch.plots[0].series:
        assert se.format.fill.type == 1             # solid, a colour of its own: here the status colours, the same in every
        assert str(se.format.fill.fore_color.rgb) in {v[0] for v in MG.COLOURS.values()}       # palette (green, amber, red)


# ------------------------------------------------------------------ the layout-only look
class _Client:
    def __init__(self, reply, boom=False):
        self.reply, self.boom, self.calls = reply, boom, []

    def chat(self, **kw):
        self.calls.append(kw)
        if self.boom:
            raise RuntimeError("gateway down")
        return {"choices": [{"message": {"content": self.reply}}]}


def _pngs(tmp_path, n):
    from PIL import Image
    out = []
    for i in range(1, n + 1):
        p = tmp_path / f"s{i}.png"
        Image.new("RGB", (800, 450), "white").save(p)
        out.append((i, p))
    return out


def test_contact_sheets_hold_four_slides_each(tmp_path):
    sheets = RV.contact_sheets(_pngs(tmp_path, 9))
    assert [nums for nums, _ in sheets] == [[1, 2, 3, 4], [5, 6, 7, 8], [9]]
    assert all(png[:4] == b"\x89PNG" for _, png in sheets)


def test_layout_review_keeps_every_layout_complaint_and_uses_the_allowed_model(tmp_path):
    reply = json.dumps({"slides": [
        {"slide": 1, "issues": [{"kind": "overlap", "where": "the chart: '8.1x' under the dashed line", "fix": "move it"}]},
        {"slide": 2, "issues": [{"kind": "poetry", "where": "x", "fix": "y"}]}]})
    c = _Client(reply)
    lr = RV.layout_review("unused.pptx", client=c, pngs=_pngs(tmp_path, 2))
    assert lr["status"] == "ok" and c.calls[0]["model"] == "deepseek-v4.1-flash"
    assert lr["slides"][1][0]["kind"] == "overlap" and lr["slides"][2] == []     # an unknown kind is not kept
    notes = RV.layout_notes(lr)
    assert notes[1][0].startswith("[look] overlap:") and 2 not in notes


def test_layout_review_never_raises_when_the_model_fails(tmp_path):
    lr = RV.layout_review("unused.pptx", client=_Client("", boom=True), pngs=_pngs(tmp_path, 2))
    assert lr["status"] == "not_run" and lr["errors"] and lr["slides"] == {}


def test_the_partner_review_layout_complaints_can_be_kept():
    rv = {"status": "ok", "slides": [{"slide": 3, "verdict": "fix", "score": 5, "complaints": [
        {"severity": "high", "category": "layout", "rule": "L1", "issue": "'8.1x' sits under the line",
         "fix": "move the label", "scope": "layout"}]}]}
    assert RV.as_failures(rv, scopes=("content",)) == {}                     # what build.py used to keep
    assert 3 in RV.as_failures(rv, severities=("high", "medium"), scopes=("layout",))


# ------------------------------------------------------------------ source fixes found by the new checks
def test_stack_totals_on_bars_across_sit_clear_of_the_bar_end():
    from engines.forge import chartforms as CF

    class G:
        horizontal = True
    class V:
        horizontal = False
    assert CF._tg(G) > CF._tg(V)


def test_heat_cells_use_dark_text_on_the_bright_accent():
    src = (ROOT / "engines" / "forge" / "render.py").read_text()
    assert "TC.BACKGROUND_1 if band >= 2 else TC.TEXT_1" in src


# ------------------------------------------------------------------ cut-off text and dropped list items (live deck, qa1)
def test_text_cut_by_an_ellipsis_or_a_dangling_preposition_is_caught(tmp_path):
    from engines.forge.common import load_rules
    from engines.forge.validate_pptx import _cut_text, measure

    def build(sl):
        _text(sl, 1, 1, 8, 0.5, "The process runs January to; we walk away below the low end.", "Subtitle")
        _text(sl, 1, 2, 8, 0.5, "Trade sale is the only route to the top of the peer…", "Callout")
        _text(sl, 1, 3, 8, 0.5, "A whole sentence about the peer range, ending properly.", "Fine")
        _text(sl, 1, 6, 8, 0.4, "Source: filings of the peer…", "Source")
    m = measure(_deck(tmp_path / "cut.pptx", build), load_rules())
    got = _cut_text(m)
    assert list(got) == [1] and len(got[1]) == 2                       # the source line is not looked at


def _steps_slides():
    return [{"archetype": "next_steps", "title": "Approve the mandate",
             "steps": [{"action": f"Step number {k} of the process"} for k in range(1, 6)]}]


def _steps_deck(tmp_path, name, count):
    def build(sl):
        for k in range(1, count + 1):
            _text(sl, 1, k * 0.5, 8, 0.4, f"Step number {k} of the process", f"Action{k}")
    return _deck(tmp_path / name, build)


def test_five_steps_promised_and_four_drawn_is_caught(tmp_path):
    got = RL.dropped_items(_steps_slides(), _steps_deck(tmp_path, "steps.pptx", 4))
    assert got == {1: ["Step number 5 of the process"]}


def test_all_steps_drawn_is_clean_and_fixed_pages_are_skipped(tmp_path):
    assert RL.dropped_items(_steps_slides(), _steps_deck(tmp_path, "s5.pptx", 5)) == {}
    assert RL.dropped_items(_steps_slides(), _steps_deck(tmp_path, "s4.pptx", 4), skip=lambda i: True) == {}


def test_an_item_moved_to_the_notes_on_purpose_is_not_dropped(tmp_path):
    deck = _steps_deck(tmp_path, "m4.pptx", 4)
    assert RL.dropped_items(_steps_slides(), deck, moved={1: "Step number 5 of the process."}) == {}
    assert RL.dropped_items(_steps_slides(), deck, moved={1: "Something else entirely."}) == \
        {1: ["Step number 5 of the process"]}


def test_render_reports_what_it_moved_to_the_notes(tmp_path):
    from engines.forge.render import render
    s = {"archetype": "grid", "title": "Four levers lift margin by 300 bp over three years",
         "parts": [{"kind": "text", "title": f"Lever {k}", "bullets": [f"Point {k} about cost"]} for k in range(4)],
         "bullets": ["A stray line the grid has no room for"], "notes": "Walk through the four levers."}
    r = render([s], str(tmp_path / "g.pptx"), carry=False)
    assert "stray line" in (r.get("moved_to_notes") or {}).get(1, "")
    r = render([dict(s)], str(tmp_path / "g2.pptx"), carry=False, notes=False)
    assert r.get("moved_to_notes") == {}


def test_dropped_items_and_cut_text_go_through_the_relayout_and_columns_are_tried():
    s = {"archetype": "next_steps", "steps": [{"action": f"Step {k} of the plan"} for k in range(5)]}
    new, tag = RL.next_step(s, [], [_fail(1, "render_items_dropped")])
    assert tag == "form:columns" and new["_form"] == "columns"
    got = RL.layout_failures({"failures": [_fail(2, "render_text_cut"), _fail(3, "render_items_dropped")]})
    assert set(got) == {2, 3}


def test_with_drops_adds_the_finding_to_the_draw_result(tmp_path):
    p = _steps_deck(tmp_path, "w.pptx", 4)
    r, res = RL.with_drops(lambda: ({}, {"failures": []}), _steps_slides(), p)()
    assert RL.layout_failures(res)[1][0]["check"] == "render_items_dropped"
