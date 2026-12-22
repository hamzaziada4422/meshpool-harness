"""Q1, the quality gate: deterministic detectors on small synthetic decks (one that passes and one that fails per
detector), the rework instructions, and the build never reporting a deck ready while a slide still fails."""
import json
import re

import pytest
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches, Pt

from engines.forge import critics, whitespace
from engines.forge.common import find_soffice

lo = pytest.mark.skipif(find_soffice() is None, reason="LibreOffice needed")

W, H = 13.333, 7.5


def _deck():
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(W), Inches(H)
    return prs


def _slide(prs):
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    t = sl.shapes.add_textbox(Inches(0.6), Inches(0.4), Inches(11), Inches(0.9))
    t.name = "Title 1"
    t.text_frame.text = "A title"
    s = sl.shapes.add_textbox(Inches(0.6), Inches(7.06), Inches(10), Inches(0.3))
    s.name = "Source"
    s.text_frame.text = "Source: filings"
    return sl


def _text(sl, x, y, w, h, text, pt=14, name="Text"):
    tb = sl.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tb.name = name
    tb.text_frame.word_wrap = True
    tb.text_frame.text = text
    for p in tb.text_frame.paragraphs:
        for r in p.runs:
            r.font.size = Pt(pt)
    return tb


def _panel(sl, x, y, w, h, header, body, pt=13):
    box = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    box.fill.solid()
    box.fill.fore_color.rgb = RGBColor(0xF2, 0xF2, 0xF2)
    box.line.color.rgb = RGBColor(0xBB, 0xBB, 0xBB)
    box.name = "Panel"
    band = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(0.45))
    band.fill.solid()
    band.fill.fore_color.rgb = RGBColor(0x12, 0x2B, 0x5C)
    band.line.fill.background()
    band.name = "Header"
    band.text_frame.text = header
    _text(sl, x + 0.1, y + 0.55, w - 0.2, h - 0.65, body, pt, name="PanelText")


def _chart(sl, x, y, w, h, cats, vals):
    cd = CategoryChartData()
    cd.categories = cats
    cd.add_series("Series", vals)
    gf = sl.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(x), Inches(y), Inches(w), Inches(h), cd)
    gf.name = "Chart"


def _codes(path, n=1):
    return {p["code"] for p in whitespace.quality(str(path))[n - 1]["problems"]}


BULLETS = ("Top five managers hold 35% of assets and a loss of any one triggers client reviews and possible redemptions "
           "across the platform during a prolonged sale process")


# ------------------------------------------------------------------ dead space
def test_dead_space_fails_a_page_with_one_small_block(tmp_path):
    prs = _deck()
    sl = _slide(prs)
    _text(sl, 0.6, 1.6, 3.0, 0.6, "Fee rate fell to 36 bp", 18)
    prs.save(tmp_path / "a.pptx")
    assert "dead_space" in _codes(tmp_path / "a.pptx")


def test_dead_space_passes_a_page_that_fills_its_body(tmp_path):
    prs = _deck()
    sl = _slide(prs)
    _chart(sl, 0.6, 1.5, 7.6, 5.3, ["2021", "2022", "2023", "2024", "2025"], [38, 37, 37, 36, 36])
    _text(sl, 8.5, 1.5, 4.2, 5.3, BULLETS + ". " + BULLETS, 14)
    prs.save(tmp_path / "b.pptx")
    r = whitespace.quality(str(tmp_path / "b.pptx"))[0]
    assert "dead_space" not in {p["code"] for p in r["problems"]} and r["metrics"]["empty_share"] < 0.5


def test_dead_space_catches_an_empty_band_wider_than_a_third(tmp_path):
    prs = _deck()
    sl = _slide(prs)
    _chart(sl, 0.6, 1.5, 6.0, 5.3, ["a", "b", "c", "d"], [4, 5, 6, 7])        # right 45% of the body is empty
    prs.save(tmp_path / "c.pptx")
    r = whitespace.quality(str(tmp_path / "c.pptx"))[0]
    assert r["metrics"]["empty_band_v"] > 1 / 3 and "dead_space" in {p["code"] for p in r["problems"]}


# ------------------------------------------------------------------ thin evidence
def test_thin_evidence_fails_two_numbers_and_a_label(tmp_path):
    prs = _deck()
    sl = _slide(prs)
    _text(sl, 0.6, 1.6, 12.1, 0.3, "Fee rate on AUM, basis points, 2021 and 2025", 14, "Heading1")
    _text(sl, 0.6, 2.0, 12.1, 2.2, "38 bp\n2021", 54)
    _text(sl, 0.6, 4.4, 12.1, 2.2, "36 bp\n2025", 54)
    prs.save(tmp_path / "d.pptx")
    assert "thin_evidence" in _codes(tmp_path / "d.pptx")


def test_thin_evidence_fails_a_chart_of_two_values(tmp_path):
    prs = _deck()
    sl = _slide(prs)
    _chart(sl, 0.6, 1.5, 12.1, 5.3, ["2021", "2025"], [38, 36])
    prs.save(tmp_path / "e.pptx")
    assert "thin_evidence" in _codes(tmp_path / "e.pptx")


def test_thin_evidence_passes_a_real_trend_with_drivers(tmp_path):
    prs = _deck()
    sl = _slide(prs)
    _chart(sl, 0.6, 1.5, 8.0, 5.3, ["2021", "2022", "2023", "2024", "2025"], [38, 37, 37, 36, 36])
    _text(sl, 8.9, 1.5, 3.8, 5.3, "AUM grew 41% to $64B. Revenue rose 33% to $231M. Fee rate fell 2 bp. " + BULLETS, 14)
    prs.save(tmp_path / "f.pptx")
    assert "thin_evidence" not in _codes(tmp_path / "f.pptx")


# ------------------------------------------------------------------ words only
def _columns(sl, framed):
    for k, head in enumerate(["Key-person loss risk", "Market sensitivity", "Separation cost"]):
        x = 0.6 + k * 4.1
        if framed:
            _panel(sl, x, 1.6, 3.9, 5.2, head, BULLETS)
        else:
            _text(sl, x, 1.6, 3.9, 0.4, head, 14, f"Column{k}")
            _text(sl, x, 2.1, 3.9, 4.6, BULLETS, 14, f"ColumnDetail{k}")


def test_words_only_fails_three_bullet_columns(tmp_path):
    prs = _deck()
    _columns(_slide(prs), framed=False)
    prs.save(tmp_path / "g.pptx")
    assert "words_only" in _codes(tmp_path / "g.pptx")


def test_words_only_passes_the_same_content_in_framed_panels(tmp_path):
    prs = _deck()
    _columns(_slide(prs), framed=True)
    prs.save(tmp_path / "h.pptx")
    assert not _codes(tmp_path / "h.pptx") & {"words_only", "unframed"}


# ------------------------------------------------------------------ unframed
def _blocks(sl, framed):
    for k, t in enumerate(["Fees fell 2 bp over four years on AUM", "Costs are 70% fixed staff costs",
                           "Peers run a 59% cost to income ratio", "Buyers price the 5 pt gap as a cost programme"]):
        x, y = 0.6 + (k % 2) * 6.15, 1.7 + (k // 2) * 2.6
        if framed:
            _panel(sl, x, y, 5.9, 2.3, f"Point {k + 1}", t, 16)
        else:
            _text(sl, x, y, 5.9, 2.3, t, 20, f"Block{k}")


def test_unframed_fails_floating_blocks(tmp_path):
    prs = _deck()
    _blocks(_slide(prs), framed=False)
    prs.save(tmp_path / "i.pptx")
    assert _codes(tmp_path / "i.pptx") & {"unframed", "words_only"}


def test_unframed_passes_blocks_in_panels_with_header_bands(tmp_path):
    prs = _deck()
    _blocks(_slide(prs), framed=True)
    prs.save(tmp_path / "j.pptx")
    assert not _codes(tmp_path / "j.pptx") & {"unframed", "words_only"}


def test_cover_agenda_and_dividers_are_exempt(tmp_path):
    prs = _deck()
    _text(_slide(prs), 0.6, 3.0, 8, 1, "Cover title", 40)
    prs.save(tmp_path / "k.pptx")
    assert whitespace.quality(str(tmp_path / "k.pptx"), ["cover"])[0]["ok"]
    assert not whitespace.quality(str(tmp_path / "k.pptx"), ["bar_takeaway"])[0]["ok"]


# ------------------------------------------------------------------ the gate, rework instructions and the report
def test_instruction_names_the_problem_and_the_ways_out():
    p = [{"code": "thin_evidence"}]
    msg = critics.gate_instruction({}, p, "AUM growth", "Peer costs")
    assert msg.startswith("[quality]") and "richer exhibit" in msg and "fee rate" in msg
    assert "AUM growth" in msg and "neighbouring slide" in msg
    assert "framed panels" in critics.gate_instruction({}, [{"code": "words_only"}])
    assert "attempt 2" in critics.gate_instruction({}, p, attempt=2)


def test_layout_findings_are_suggestions_and_a_placeholder_still_blocks():
    recs = [{"n": 1, "ok": True, "problems": []},
            {"n": 2, "ok": False, "problems": [{"code": "thin_evidence"}, {"code": "dead_space"}]},
            {"n": 3, "ok": False, "problems": [{"code": "placeholder", "message": "an unfilled figure"}]}]
    rep = critics.gate_report(recs[:2], [{"title": "Cover"}, {"title": "Fee rate fell"}])
    assert rep["ready"] is True and rep["slides"][1]["ok"] is True
    assert "too little evidence" in rep["slides"][1]["suggestions"][0] and "blank" in rep["slides"][1]["suggestions"][1]
    rep = critics.gate_report(recs, [{"title": "a"}, {"title": "b"}, {"title": "c"}])
    assert rep["ready"] is False and rep["slides"][2]["ok"] is False and rep["slides"][1]["ok"] is True


def test_gate_checks_returns_a_rework_instruction_per_failing_slide(tmp_path):
    from engines.forge.build import gate_checks
    prs = _deck()
    _text(_slide(prs), 0.6, 1.6, 3.0, 0.6, "Fee rate fell to 36 bp", 18)
    prs.save(tmp_path / "l.pptx")
    out = gate_checks([{"archetype": "stat", "title": "Fee"}], tmp_path / "l.pptx")
    assert list(out) == [1] and out[1][0].startswith("[quality]")
    assert gate_checks([{"archetype": "cover"}], tmp_path / "l.pptx") == {}


@lo
def test_build_does_not_mark_the_deck_ready_while_a_slide_still_fails(tmp_path):
    """A writer that keeps returning a slide of one figure: bounded rework, then the result says so per slide."""
    import engines.forge.build as B
    seen = {"fix": []}
    thin = {"archetype": "argument_only", "title": "Fee rate fell from 38 bp to 36 bp",
            "blocks": [{"text": "36 bp in 2025", "prov": ["F1"]}],
            "source": {"text": "Company filings"}}

    def model(messages):
        sys_, user = messages[0]["content"], messages[1]["content"]
        if "engagement manager" in sys_:
            return {"slides": [{"node": "0", "title": "Plan", "archetype": "cover"},
                               {"node": "1.1", "section": "A", "title": "Fee rate fell from 38 bp to 36 bp",
                                "archetype": "argument_only", "evidence": []}]}
        if "ONE consulting slide" in sys_:
            x = json.loads(user.split("This slide: ", 1)[1].split("\n\nFacts", 1)[0])
            return dict(x, subtitle="Board") if x["archetype"] == "cover" else dict(thin, node=x["node"],
                                                                                    section=x.get("section", ""))
        if "Fix this one consulting slide" in sys_:
            seen["fix"].append(user)
            return json.loads(user.split("Slide:\n", 1)[1].split("\n\nFacts", 1)[0])
        return {"edits": []}

    class Stub:
        def chat(self, *, model, messages, **kw):
            return {"choices": [{"message": {"content": json.dumps(model_(messages))}}]}
    model_ = model
    old = (B.MODEL, B.STORY_MODEL)
    B.MODEL = B.STORY_MODEL = "main"
    try:
        res = B.build("The fee rate was 38 bp in 2021 and 36 bp in 2025.", str(tmp_path), 2, client=Stub(), task_id="t")
    finally:
        B.MODEL, B.STORY_MODEL = old
    q = res["quality"]
    assert q["ready"] is False and any(not s["ok"] for s in q["slides"]) and q["summary"]
    bad = [s for s in q["slides"] if not s["ok"]][0]
    assert bad["problems"] and all(isinstance(x, str) for x in bad["problems"])
    assert any("[quality]" in u for u in seen["fix"])                      # it went back for rework
    assert json.loads((tmp_path / "qa.json").read_text())["quality"]["ready"] is False


def test_an_unfilled_figure_fails_the_gate_on_any_page(tmp_path):
    """The Meridian deck shipped "Shared technology costs $X a year": a rewrite pass had filled a missing verb with $X."""
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge import whitespace as WS
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    sl.shapes.add_textbox(Inches(1), Inches(1), Inches(5), Inches(1)).text_frame.text = "Shared technology costs $X a year"
    ok = prs.slides.add_slide(prs.slide_layouts[6])
    ok.shapes.add_textbox(Inches(1), Inches(1), Inches(5), Inches(1)).text_frame.text = "Series X funding closed at 12x"
    p = tmp_path / "ph.pptx"
    prs.save(p)
    recs = WS.quality(str(p), ["cover", "cover"])
    assert not recs[0]["ok"] and recs[0]["problems"][0]["code"] == "placeholder"
    assert recs[1]["ok"]


def test_a_clarity_rewrite_may_not_add_a_placeholder():
    from engines.forge.clarity import acceptable
    assert acceptable("Shared technology cost a year", "Shared technology costs $X a year") == "a placeholder was added"
    assert acceptable("Shared technology cost a year", "Shared technology costs a year") is None


def test_a_multiple_applied_in_prose_must_hold():
    """Meridian slide 9: "$97M of 2026 plan EBITDA times the 11.4x precedent median is about $97M"."""
    from engines.forge import build as B
    bad = [{"archetype": "grid", "title": "The 2026 plan lifts EBITDA from $82M to $97M, worth $97M at the 11.4x median",
            "takeaway": {"text": "$97M of 2026 plan EBITDA times the 11.4x precedent median is about $97M"}}]
    got = B.multiple_checks(bad)[1]
    assert len(got) == 2 and all("$1.11B" in m for m in got), got
    ok = [{"archetype": "grid", "title": "The plan lifts EBITDA to $97M, worth $1,106M at the 11.4x median",
           "takeaway": {"text": "$97M times 11.4x is about $1.1B"}}]
    assert B.multiple_checks(ok) == {}


def test_a_wrong_figure_keeps_the_deck_from_being_ready():
    from engines.forge import critics
    q = critics.gate_report([{"n": 1, "ok": True, "problems": []}, {"n": 2, "ok": True, "problems": []}],
                            [{"title": "a"}, {"title": "b"}])
    assert q["ready"]
    q2 = critics.gate_add_content(q, {2: ["[calc] a multiple in the text does not hold", "[repeat] x"]})
    assert not q2["ready"] and q2["slides"][1]["problems"] == ["a calculation on the page does not hold"]
    assert "slide 2" in q2["summary"]
    assert critics.gate_add_content(q, {1: ["[repeat] says it twice"]})["ready"]


def test_a_method_range_copied_onto_another_method_fails():
    from engines.forge.build import range_checks
    facts = [{"id": "F8", "text": "F8: Valuation by method (equity value, $M): trading comparables 1,050 to 1,240; "
                                  "precedent transactions 1,180 to 1,420; discounted cash flow 1,120 to 1,350."},
             {"id": "F9", "text": "F9: EBITDA bridge 2025 to 2026: fees up, costs flat."}]
    stats = {"type": "stats", "items": [{"value": "$1,180M to $1,420M", "label": "Precedent transactions"},
                                        {"value": "$1.2B to $1.4B", "label": "Discounted cash flow"},
                                        {"value": "$1.2B to $1.4B", "label": "Trading comparables give the lowest"}]}
    bad = range_checks([{"title": "Methods", "parts": [stats]}], facts)
    assert len(bad[1]) == 2 and "discounted cash flow $1.12B to $1.35B" in bad[1][0]
    assert "trading comparables $1.05B to $1.24B" in bad[1][1]
    stats["items"][1]["value"], stats["items"][2]["value"] = "$1.1B to $1.4B", "$1,050M to $1,240M"
    assert range_checks([{"title": "Methods", "parts": [stats]}], facts) == {}


def test_a_range_beside_another_methods_name_is_not_misread():
    from engines.forge.build import range_checks
    facts = [{"id": "F8", "text": "F8: Valuation by method ($M): precedent transactions 1,180 to 1,420; "
                                  "discounted cash flow 1,120 to 1,350."}]
    s = {"title": "Sell for $1.2B to $1.4B",
         "footnotes": ["Price guide of $1.2B to $1.4B sits inside the discounted cash flow range of $1,120M to $1,350M.",
                       "DCF gives $1.1B to $1.4B."]}
    assert range_checks([s], facts) == {}
    s["footnotes"].append("Precedent transactions: $1.1B to $1.3B.")
    assert "precedent transactions $1.18B to $1.42B" in range_checks([s], facts)[1][0]


def test_one_figure_on_two_tiles_fails():
    from engines.forge.build import tile_checks
    tiles = {"type": "stats", "items": [{"value": "$97M", "label": "2026 plan EBITDA"},
                                        {"value": "11.4x", "label": "Precedent median multiple"},
                                        {"value": "$97M", "label": "2026 EBITDA at the precedent median"}]}
    assert "same figure $97M" in tile_checks([{"parts": [tiles]}])[1][0]
    tiles["items"][2]["value"] = "$1,106M"
    assert tile_checks([{"parts": [tiles]}]) == {}


def test_a_consistency_item_that_agrees_with_itself_is_not_a_failure():
    from engines.forge.build import _conflict_msgs
    got = {"conflicts": [
        {"quantity": "2025 EBITDA margin", "values": ["36%", "36%", "36%"], "slides": [2, 4, 12],
         "fix": "All slides state 36%; no conflict."},
        {"quantity": "2023 revenue", "values": ["$182M"], "slides": [4], "fix": "Only one value given; no conflict."},
        {"quantity": "Price guide", "values": ["$1,180M to $1,420M", "$1.1B to $1.3B"], "slides": [2, 7],
         "fix": "Use $1,180M to $1,420M."}]}
    out = _conflict_msgs(got, 12)
    assert list(out) == [7] and "Price guide" in out[7][0]


def test_a_harvey_grid_is_never_placed_where_its_heads_break_mid_word():
    from engines.forge import parts as PT, render as R
    hv = {"type": "harvey", "heading": "Four options scored 0 to 4",
          "criteria": ["Value", "Certainty", "Speed", "Retention"],
          "rows": [{"label": "A trade sale to a global manager", "scores": [4, 4, 4, 3]},
                   {"label": "A sale to a private-equity sponsor", "scores": [3, 3, 3, 3]},
                   {"label": "An initial public offering", "scores": [3, 2, 3, 3]},
                   {"label": "The company retains and invests", "scores": [2, 3, 1, 4]}]}
    stats = {"type": "stats", "heading": "What the winning option rests on",
             "items": [{"value": "11.4x", "label": "Median precedent multiple"},
                       {"value": "$1,180M to $1,420M", "label": "Precedent range"},
                       {"value": "4", "label": "Bidders"}, {"value": "6 months", "label": "Teaser to signing"}]}
    call = {"type": "callout", "text": "Trade sale scores 15 of 16, the highest of the four options"}
    placed = PT.compose([hv, stats, call], "side_main", "panel", R.BODY_Y, R.BODY_B, {})
    box = next(b for j, b, p in placed if p.get("type") == "harvey")
    assert box[2] >= PT.harvey_min_w(hv) - 0.01


def test_dead_space_catches_a_gap_between_two_parts_with_a_chevron_in_it(tmp_path):
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Inches
    prs = _deck()
    sl = _slide(prs)
    _chart(sl, 0.6, 1.5, 3.9, 5.1, ["A", "B", "C", "D", "E"], [9.8, 9.1, 8.6, 8.2, 7.4])
    for k in range(3):                                   # three short tiles at the top of the right column
        _text(sl, 4.7 + k * 2.7, 1.6, 2.5, 1.0, f"8.{k}x the offer multiple on 2025 EBITDA", 14, name=f"Stat{k}")
    ch = sl.shapes.add_shape(MSO_SHAPE.CHEVRON, Inches(8.6), Inches(4.2), Inches(0.2), Inches(1.1))
    ch.name = "ov_FlowPointer"
    _text(sl, 4.7, 5.95, 8.0, 0.7, "The window runs to closing in Q4 2026", 14, name="Callout")
    prs.save(tmp_path / "g.pptx")
    r = whitespace.quality(str(tmp_path / "g.pptx"))[0]
    assert "dead_space" in {p["code"] for p in r["problems"]}, r["metrics"]


def test_a_table_column_at_a_stated_multiple_must_hold_on_every_row():
    from engines.forge.build import table_multiple_checks
    s = {"archetype": "table_focus", "title": "The downside is manageable",
         "table": {"columns": ["Case", "2026 EBITDA ($M)", "Equity value at 11.4x ($M)"],
                   "rows": [["Plan", "$97M", "$1,106M"], ["10% market fall", "$88M", "$1,106M"],
                            ["Bare cells", "50", "570"], ["Managers leave", "[GAP: impact]", "[GAP: value]"]]}}
    out = table_multiple_checks([s])
    assert list(out) == [1] and len(out[1]) == 1
    assert "10% market fall" in out[1][0] and "$1,003M" in out[1][0]
    s["table"]["rows"][1][2] = "$1,003M"
    assert table_multiple_checks([s]) == {}


def test_a_conflict_across_years_or_against_a_chart_value_is_not_a_tie_failure():
    from engines.forge.build import _conflict_msgs
    c = lambda q, v: {"conflicts": [{"quantity": q, "values": v, "slides": [2, 4], "fix": "Use one"}]}  # noqa: E731
    assert _conflict_msgs(c("2025 EBITDA", ["$97M (2026 EBITDA plan)", "$82M"]), 12) == {}
    assert _conflict_msgs(c("Cost-to-income ratio", ["64%", "64"]), 12) == {}
    assert _conflict_msgs(c("Fee gap", ["trails peers (no figure)", "3bp below"]), 12) == {}
    assert _conflict_msgs(c("Price guide", ["$1.2B to $1.4B", "$1.1B to $1.3B"]), 12)
    assert _conflict_msgs(c("2025 revenue", ["$228M", "$230M (2025)"]), 12)


def test_clarity_leaves_labels_alone():
    from engines.forge import clarity as C
    s = {"archetype": "benchmark", "title": "At 8.4x we pay below the 8.6x peer median",
         "subtitle": "Revenue, $M, 2021 to 2025", "benchmark": {"panels": [{"title": "EV / EBITDA (x)"}]},
         "_viz": {"label": "benchmark"}, "alternatives": [{"label": "Line chart"}],
         "bullets": [{"text": "The entry multiple is below the peer median"}]}
    texts = [t for _, _, t in C.lines([s])]
    assert texts == ["At 8.4x we pay below the 8.6x peer median", "The entry multiple is below the peer median"]
    assert C.acceptable("Revenue, $M, 2021 to 2025", "Revenue, $M, 2021 to 2025 is shown") == \
        "a label was turned into a sentence"


def test_the_pages_own_step_numbers_are_not_evidence(tmp_path):
    """"01" and "02" drawn beside two points counted as two more figures, so a page of two figures passed as evidence."""
    from pptx import Presentation

    from engines.forge import render as R
    from engines.forge import whitespace as WS
    out = str(tmp_path / "thin.pptx")
    R.render([{"archetype": "argument_only", "title": "Fee rate fell from 38 bp to 36 bp", "source": {"text": "Company filings"},
               "blocks": [{"text": "**38 bp** in 2021"}, {"text": "**36 bp** in 2025"}]}], out, carry=False)
    q = WS.quality_slide(Presentation(out).slides[0])
    assert "thin_evidence" in [p["code"] for p in q["problems"]] and q["metrics"]["numbers"] == 2, q
