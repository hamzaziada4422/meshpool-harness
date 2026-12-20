"""Slide polish found by rendering a live board deck (0.0.44): a difference arrow from a total down to its own segment,
a challenge matrix whose writer filled the row-header column, a score total its harvey grid does not add to, a
conclusion panel with its text floating on it, an executive summary off the grid, and page references that cited
the section in the point's position instead of the slide that proves the point."""
from __future__ import annotations

import copy

import pytest
from pptx import Presentation

from engines.forge import chartforms as CF
from engines.forge import render as R
from engines.forge import validate_pptx as V
from engines.forge.writer_rules import fix_score_totals

pytestmark = pytest.mark.fast


def _texts(path, n):
    sl = Presentation(str(path)).slides[n - 1]
    return [sh.text_frame.text for sh in sl.shapes if sh.has_text_frame]


def _cover():
    return {"archetype": "cover", "title": "Halden Foods: enter UK chilled ready meals", "subtitle": "Board paper"}


def test_part_of_total():
    assert CF.part_of_total("Total market", "Premium segment")
    assert CF.part_of_total("Market overall", "UK")
    assert not CF.part_of_total("2025", "2026")
    assert not CF.part_of_total("Total", "Total adjusted")
    assert not CF.part_of_total("Premium segment", "Total market")


def test_no_percent_arrow_from_a_total_to_its_segment(tmp_path):
    slide = {"archetype": "grid", "layout": "halves",
             "title": "The premium segment grows at 9% a year, twice the 4.5% of the £3.9bn market",
             "parts": [{"type": "chart", "heading": "UK chilled ready meals, £bn, 2026",
                        "chart": {"kind": "column", "categories": ["Total market", "Premium segment"],
                                  "series": [{"name": "Market size, £bn", "values": [3.9, 1.1]}], "unit": "£bn",
                                  "decimals": 1,
                                  "deltas": [{"from": "Total market", "to": "Premium segment", "format": "pct"}]}},
                       {"type": "stats", "heading": "Growth", "items": [
                           {"value": "9%", "label": "Premium growth a year"},
                           {"value": "4.5%", "label": "Market growth a year"}]}],
             "source": {"text": "UK chilled ready meals market data, 2026"}}
    out = tmp_path / "d.pptx"
    R.render([_cover(), slide], str(out))
    words = " ".join(_texts(out, 2))
    assert "72%" not in words and "−72" not in words and "-72" not in words


def test_matrix_with_a_cell_under_the_row_header_keeps_its_rows():
    rows = [{"label": f"**Risk {i}** rises", "icon": "coins",
             "cells": [{"lead": f"Risk {i} restated", "bullets": ["x"]},
                       {"lead": f"Effect {i}", "bullets": [f"effect {i}"]},
                       {"lead": f"Answer {i}", "bullets": [f"answer {i}"]}]} for i in range(1, 4)]
    s = R.normalize({"archetype": "challenge_matrix", "title": "Input costs rise 7%, so only premium absorbs them",
                     "columns": ["Challenge", "What it does", "What the brand answers"], "rows": rows})
    assert all(len(r["cells"]) == 2 for r in s["rows"])
    assert s["rows"][0]["cells"][0]["lead"] == "Effect 1"
    assert not [e for e in R.schema_errors(s) if "cells" in e]


def test_fallback_label_is_not_bolded_twice():
    s = {"archetype": "challenge_matrix", "title": "Costs rise", "columns": ["Challenge", "Effect", "Answer"],
         "rows": [{"label": "**Input costs** rise 7%", "cells": []}]}
    f = R.fallback(copy.deepcopy(s))
    txt = repr(f)
    assert "****" not in txt and "Input costs rise 7%" in txt.replace("**", "")


HARVEY = {"archetype": "grid", "title": "Acquisition is the only route with a premium brand attached",
          "parts": [{"type": "harvey", "criteria": ["Speed", "Brand", "Margin", "Capital", "Scale"],
                     "rows": [{"label": "Acquire a UK brand", "scores": [4, 4, 3, 2, 4]},
                              {"label": "Build own", "scores": [1, 1, 3, 3, 2]},
                              {"label": "Co-pack partnership", "scores": [3, 1, 1, 4, 1]}]},
                    {"type": "callout", "bullets": [
                        {"text": "**Acquire scores 18 of 20**, ahead of build own at 11 and co-pack at 10"},
                        {"text": "Acquire takes 14 months; co-pack is at £8m of capex"},
                        {"text": "Build own at 30 months to break even"}]}]}


def test_score_totals_follow_the_grid():
    s = copy.deepcopy(HARVEY)
    done = fix_score_totals(s)
    b = s["parts"][1]["bullets"]
    assert b[0]["text"] == "**Acquire scores 17 of 20**, ahead of build own at 10 and co-pack at 10"
    assert b[1]["text"] == HARVEY["parts"][1]["bullets"][1]["text"]      # no "score" in the sentence
    assert b[2]["text"] == HARVEY["parts"][1]["bullets"][2]["text"]
    assert len(done) == 2


def test_score_totals_leave_a_slide_without_a_grid():
    s = {"archetype": "grid", "title": "Acquire scores 18 of 20", "parts": []}
    assert fix_score_totals(s) == [] and s["title"] == "Acquire scores 18 of 20"


def test_conclusion_panel_holds_its_text(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_HOUSE_STYLE", "consulting")
    s = copy.deepcopy(HARVEY)
    s["layout"] = "main_side"
    s["parts"].insert(1, {"type": "stats", "heading": "What each route takes", "items": [
        {"value": "14 months", "label": "Acquire: months to integrate"},
        {"value": "30 months", "label": "Build own: months to break even"}]})
    s["parts"][2]["conclusion"] = True
    out = tmp_path / "d.pptx"
    R.render([_cover(), s], str(out))
    q = V.validate(str(out))
    assert not [f for f in q["failures"] if f["rule"] == "P17" and f.get("slide") == 2]
    sl = Presentation(str(out)).slides[1]
    tints = [sh for sh in sl.shapes if sh.name.startswith("ov_Tint")]
    for t in tints:                                       # a tinted panel keeps its fill once it holds the words
        if t.has_text_frame and t.text_frame.text.strip():
            assert t._element.spPr.find("{http://schemas.openxmlformats.org/drawingml/2006/main}solidFill") \
                is not None


def _summary_deck():
    secs = ["The market grows", "Waiting costs more", "The entry routes", "The economics", "The plan"]
    body = [("Market growth", "The premium segment grows at 9% a year, twice the market", 0),
            ("Entry timing", "Waiting two years hands the premium shelf to rivals", 1),
            ("Cost pressure", "Input costs rise 7%, so only a premium recipe absorbs them", 1),
            ("Entry routes", "Acquisition clears the hurdle the other routes miss", 2),
            ("Entry routes", "Acquisition buys 14 months of shelf time and a premium brand", 2),
            ("Deal economics", "The £180m acquisition pays back in about 10 years", 3),
            ("Decision", "The board approves the mandate and gates the price", 4)]
    pts = [{"lead": "**Premium drives the growth**", "bullets": [{"text": "Premium grows at 9% a year"}]},
           {"lead": "**Waiting lets rivals take the shelf**", "bullets": [{"text": "Rivals grow at 9% a year"}]},
           {"lead": "**Only a premium recipe absorbs the 7% input cost rise**",
            "bullets": [{"text": "Input costs rise 7% in 2026"}]},
           {"lead": "**Acquisition buys 14 months of shelf time**", "bullets": [{"text": "14 months to integrate"}]},
           {"lead": "**The price pays back in about 10 years**", "bullets": [{"text": "£18m EBITDA on £180m"}]}]
    slides = [_cover(), {"archetype": "executive_summary", "title": "Acquire a premium brand for about £180m",
                         "points": pts, "decision": "Approve the acquisition mandate"}]
    for topic, title, k in body:
        slides.append({"archetype": "grid", "topic": topic, "title": title, "section": secs[k], "parts": [
            {"type": "text", "heading": topic, "bullets": [{"text": title}]}]})
    return slides


def test_summary_cites_the_slide_that_proves_each_point(tmp_path):
    out = tmp_path / "d.pptx"
    R.render(_summary_deck(), str(out))
    sl = Presentation(str(out)).slides[1]
    refs = [sh.text_frame.text for sh in sl.shapes if sh.name.startswith("PageRef")]
    assert refs == ["p. 3", "p. 4", "p. 5", "p. 7", "p. 8"]


def test_summary_rows_sit_on_the_grid(tmp_path):
    out = tmp_path / "d.pptx"
    R.render(_summary_deck(), str(out))
    q = V.validate(str(out))
    assert not [f for f in q["failures"] if f["rule"] == "P7" and f.get("slide") == 2], \
        [f["message"] for f in q["failures"] if f["rule"] == "P7"]


def test_summary_pages_fall_back_to_position():
    s = {"points": [{"lead": "Alpha beta"}, {"lead": "Gamma delta"}]}
    slides = [{"_section": "01 | A", "title": "Nothing alike"}, {"_section": "02 | B", "title": "Other words"}]
    assert R.summary_pages(s, slides, ["1", "2"]) == ["1", "2"]


# ------------------------------------------------------------------ second round (fresh deck, 0.0.44)
def test_market_to_segment_and_remainder_arrows():
    assert CF.part_of_total("UK chilled ready meals market", "Premium segment")
    assert not CF.part_of_total("Market", "Market 2030")
    assert CF.rest_category("All other brands") and CF.rest_category("Others") and CF.rest_category("Rest of market")
    assert not CF.rest_category("Other income") and not CF.rest_category("Tesco own-label")


def test_no_arrow_to_the_rest_of_the_market(tmp_path):
    slide = {"archetype": "grid", "layout": "halves", "title": "Three players hold 58% of the market",
             "parts": [{"type": "chart", "heading": "Share of market, %, 2026",
                        "chart": {"kind": "bar", "categories": ["M&S", "Tesco own-label", "Charlie Bigham's",
                                                                "All other brands"],
                                  "series": [{"name": "Share", "values": [24, 21, 13, 42]}], "unit": "%",
                                  "deltas": [{"from": "Charlie Bigham's", "to": "All other brands"}]}},
                       {"type": "text", "heading": "So what", "bullets": [{"text": "M&S leads at 24%"}]}]}
    out = tmp_path / "d.pptx"
    R.render([_cover(), slide], str(out))
    assert not [t for t in _texts(out, 2) if "29" in t]


def test_a_risk_row_without_a_size_keeps_its_row():
    t = {"columns": ["Risk", "Size", "Mitigation"],
         "rows": [["Retailer concentration", "61% of chilled sales", "Hold listings"],
                  ["Input cost inflation", "7% in 2026", "Recipe carries the cost"],
                  ["Labour shortages", "[GAP: labour measure]", "Retain plant staff"]]}
    out = R._table_gaps(copy.deepcopy(t), {})
    assert [r[0] for r in out["rows"]] == ["Retailer concentration", "Input cost inflation", "Labour shortages"]
    kv = {"columns": ["Term", "Value"], "rows": [["Price", "£180m"], ["Equity value", "[GAP: equity]"]]}
    assert [r[0] for r in R._table_gaps(copy.deepcopy(kv), {})["rows"]] == ["Price"]   # deal terms: still goes


def test_a_wide_table_leaves_a_narrow_column(tmp_path):
    from engines.forge import parts as P
    tbl = {"type": "table", "heading": "The same measures", "table": {
        "columns": ["Option", "Capital", "Time to break even", "Return or margin", "Brand control"],
        "rows": [["Acquire a premium brand", "About £180m", "14 months to integrate", "£18m EBITDA by year 3",
                  "Full, we own the brand"],
                 ["Build our own brand", "£45m capex", "30 months", "Not established", "Full, but no brand"],
                 ["Co-pack partnership", "£8m capex", "Not established", "6% margin", "None"]]}}
    assert P.table_min_w(tbl) > 4.5
    s = copy.deepcopy(HARVEY)
    s["layout"] = "main_side"
    s["parts"] = [s["parts"][0], tbl, {"type": "callout", "text": "Acquisition is the only route to £18m EBITDA"}]
    out = tmp_path / "d.pptx"
    R.render([_cover(), s], str(out))
    sl = Presentation(str(out)).slides[1]
    t = next(sh for sh in sl.shapes if sh.has_table)
    widths = [c.width / 914400 for c in t.table.columns]
    need = R.table_word_widths(tbl["table"]["columns"], tbl["table"]["rows"], 10)
    assert all(w_ >= n_ - 0.02 for w_, n_ in zip(widths, need)), (widths, need)


def test_agenda_names_are_cut_only_at_a_clause():
    s = {"archetype": "agenda", "title": "Agenda", "sections": [
        {"no": str(i), "title": t, "page": 3 + i} for i, t in enumerate([
            "The UK chilled market is £3.9bn and the premium slice is growing twice as fast",
            "The plan runs from mandate to completion in 14 months, with three gates",
            "Approve the mandate and the £180m ceiling"], 1)]}
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        R.render([_cover(), s], d + "/a.pptx")
        words = " ".join(_texts(d + "/a.pptx", 2))
    assert "completion in 14 months" in words
    assert "completion in 14\n" not in words and not words.rstrip().endswith("in 14")


def test_growth_said_a_year_that_is_two_years_of_growth():
    from engines.forge.writer_rules import fix_growth_period
    deck = [{"title": "The premium segment is £1.1bn and grows 9% a year"},
            {"title": "Waiting costs the growth", "takeaway": {"text": "Two years of 9% premium growth: the segment "
                                                                       "adds about £200m a year while Halden builds"}},
            {"title": "Halden's Nordic revenue is €640m"}]
    done = fix_growth_period(deck)
    assert deck[1]["takeaway"]["text"].endswith("adds about £200m over two years while Halden builds")
    assert len(done) == 1
    one = [{"title": "£1.1bn growing 9% adds about £100m a year"}]
    assert fix_growth_period(one) == [] and one[0]["title"].endswith("£100m a year")


def test_the_rest_of_a_sourced_share_is_not_flagged():
    from engines.forge import grounded as GR
    brief = "Top 3 players hold 58% share (M&S 24%, Tesco own-label 21%, Charlie Bigham's 13%)."
    s = {"archetype": "grid", "title": "Three players hold 58%, leaving 42% fragmented",
         "parts": [{"type": "text", "bullets": [{"text": "The remaining 42% is fragmented"}]}]}
    GR.label_unsourced([s], GR.sources(brief, None), GR.request_of(brief))
    assert "42" not in " ".join(s.get("footnotes") or [])
