"""The exhibits a banker names lead the deck and are checked in the built file (owner, Dec 2026: comps, the football
field and the risks page were missing from a pitch book that asked for them)."""
from engines.forge.engine import asked_first, missing_exhibits

ASK = ("Include: situation overview, trading comps vs 6 peers, a football field valuation summary, an LBO returns "
       "summary at 5.5x leverage, and key risks")


def test_named_pages_rank_first_in_the_users_order():
    pages = [{"archetype": "grid", "title": "Revenue compounds 18% a year", "rank": 4},
             {"archetype": "football_field", "title": "Methods put enterprise value at $3bn", "rank": 1},
             {"archetype": "benchmark", "title": "Peers are valued at a median 20x", "rank": 3},
             {"archetype": "grid", "title": "A sponsor earns 22% IRR", "rank": 9}]
    asked_first(pages, ASK)
    order = [p["title"] for p in sorted(pages, key=lambda p: p["rank"])]
    assert order[:3] == ["Peers are valued at a median 20x", "Methods put enterprise value at $3bn",
                         "A sponsor earns 22% IRR"]


def test_missing_exhibits_reads_the_built_deck(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    for t in ("Situation overview: the target", "Peers trade at 20x EV / EBITDA", "A sponsor earns 22% IRR"):
        s = prs.slides.add_slide(prs.slide_layouts[5])
        s.shapes.title.text = t
        s.shapes.add_textbox(Inches(1), Inches(2), Inches(4), Inches(1)).text_frame.text = "body"
    p = tmp_path / "d.pptx"
    prs.save(p)
    miss = missing_exhibits(ASK, str(p))
    assert "football field" in miss and "risks" in miss
    assert "trading comps" not in miss and "LBO returns" not in miss and "situation overview" not in miss


def test_named_slides_no_computed_page_covers_go_to_the_planner():
    from engines.forge.engine import narrative_topics
    fixed = [{"archetype": "football_field", "title": "Methods put enterprise value at $3bn"},
             {"archetype": "grid", "title": "A sponsor earns 22% IRR"}]
    assert narrative_topics(ASK, fixed) == ["situation overview", "trading comps", "risks"]
    assert narrative_topics(ASK, []) == []


def test_one_slide_asked_keeps_only_the_computed_page(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge.engine import keep_only
    prs = Presentation()
    for t in ("Cover", "Peers are valued at a median 12.6x EV/EBITDA", "Next steps"):
        s = prs.slides.add_slide(prs.slide_layouts[6])
        s.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1)).text_frame.text = t
        pg = s.shapes.add_textbox(Inches(9), Inches(7), Inches(1), Inches(0.3))
        pg.name = "Firm"
        pg.text_frame.text = str(len(prs.slides))
    p = tmp_path / "d.pptx"
    prs.save(p)
    assert keep_only(str(p), "Peers are valued at a median 12.6x EV/EBITDA") == 2
    out = Presentation(p)
    assert len(out.slides) == 1
    texts = [sh.text_frame.text for sh in out.slides[0].shapes]
    assert "Peers are valued at a median 12.6x EV/EBITDA" in texts and "1" in texts


def test_plain_words_for_a_small_deck_set_the_count():
    from engines.forge.brief import slide_count
    assert slide_count("need the excel and a few slides for my md") == 4
    assert slide_count("a couple of slides on the deal") == 3
    assert slide_count("a short deck on the market") == 5
    assert slide_count("make 6 slides") == 6
    assert slide_count("a deck on the market") is None


def test_a_method_the_model_does_not_have_is_flagged(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge.engine import invented_methods
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    s.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1)).text_frame.text = \
        "DCF, trading comps and precedent transactions set the value range"
    p = tmp_path / "d.pptx"
    prs.save(p)
    fixed = [{"archetype": "football_field", "title": "Methods put enterprise value at $1bn",
              "chart": {"categories": ["Trading comps, EV / LTM EBITDA", "LBO: most a sponsor could pay"]}}]
    assert invented_methods(str(p), fixed, "an LBO deck") == ["a DCF", "precedent transactions"]
    assert invented_methods(str(p), fixed, "an LBO deck with a DCF and precedents") == []


def test_dollar_figures_not_in_the_model_are_flagged(tmp_path, monkeypatch):
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge import engine as E
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    s.shapes.add_textbox(Inches(1), Inches(1), Inches(8), Inches(1)).text_frame.text = \
        "Sponsor equity is $562.5m against a $1,125m price; revenue reaches $402m and debt is $1.2bn"
    p = tmp_path / "d.pptx"
    prs.save(p)

    class WS:
        def iter_rows(self, values_only=True):
            return iter([(1125.0, 740.6, 401.9, 1183.3)])

    class V:
        worksheets = [WS()]
    monkeypatch.setattr("engines.sheets.qa.recalc_values", lambda path: V())
    assert E.unmatched_money(str(p), "m.xlsx", "an LBO, 250m revenue") == ["$562.5m"]    # $1.2bn rounds 1,183


def test_failing_rules_are_named_in_words():
    from engines.forge.engine import plain_rules
    assert plain_rules(["P10", "P13"]) == "slides are not too dense; every number has a source"


def test_qa_after_a_one_slide_trim_keeps_that_slide(tmp_path):
    import json
    from engines.forge.engine import qa_after
    q = tmp_path / "qa.json"
    q.write_text(json.dumps({"failures": [{"rule": "P10", "status": "fail", "slide": 2},
                                          {"rule": "P11", "status": "fail", "slide": 3},
                                          {"rule": "P5", "status": "warn", "slide": 3}]}))
    assert [f["rule"] for f in qa_after(q, 3)] == ["P11"]
    assert all(f["slide"] == 1 for f in json.loads(q.read_text())["failures"])


def test_a_risk_matrix_part_becomes_a_table_not_bullets():
    from engines.forge.parts import grid_fallback, matrix_as_table
    part = {"type": "challenge_matrix", "columns": ["Risk", "How it hits", "What we watch"],
            "rows": [{"label": "**Multiple contraction**", "cells": [
                {"lead": "**Exit below entry**", "bullets": [{"text": "13.8% IRR at the low end"}]},
                {"lead": "Entry at 24x-36x"}]}]}
    t = matrix_as_table(part)
    assert t["type"] == "table" and t["table"]["columns"] == ["Risk", "How it hits", "What we watch"]
    assert t["table"]["rows"][0] == ["Multiple contraction", "Exit below entry: 13.8% IRR at the low end",
                                     "Entry at 24x-36x"]
    s = grid_fallback({"archetype": "grid", "title": "Four risks", "parts": [part]})
    assert s["parts"][0]["type"] == "table"


def test_a_big_number_not_in_its_cited_fact_is_dropped():
    from engines.forge.build import drop_mislabelled_stats
    slides = [{"parts": [{"type": "stats", "items": [
        {"value": "25%", "label": "Peer median EV / adj. EBITDA", "prov": ["W6"]},
        {"value": "30.1x", "label": "Peer median EV / adj. EBITDA", "prov": ["W6"]},
        {"value": "14.8%", "label": "Revenue CAGR", "prov": ["F2"]}]}]}]
    facts = [{"id": "W6", "text": "Trading comparables EV/EBITDA median 30.1x, 25th percentile 25.8x"}]
    log = drop_mislabelled_stats(slides, facts)
    assert len(log) == 1 and [i["value"] for i in slides[0]["parts"][0]["items"]] == ["30.1x", "14.8%"]


def test_the_job_report_still_sees_flags_in_plain_words():
    from meshpool_harness.agent import office_jobs as OJ
    assert OJ.UNSOURCED.search("Checks that did not fully pass: no number the sources do not support (2 items)")


def test_a_writer_drawn_chart_the_model_does_not_hold_is_dropped():
    from engines.forge.build import drop_mislabelled_stats
    slides = [{"parts": [{"type": "chart", "prov": ["W9"], "chart": {"kind": "column", "categories": list("abcde"),
                                                                     "series": [{"name": "IRR", "values": [36.0, 28.6, 22.4, 16.9, 11.5]}]}},
                         {"type": "text", "lead": "x"}]},
              {"fixed": True, "parts": [{"type": "chart", "prov": ["W9"], "chart": {"series": [{"values": [1, 2]}]}}]}]
    facts = [{"id": "W9", "text": "Sponsor IRR: 31.5% at the lowest entry; 16.1% at the highest; base case 22.4%"}]
    log = drop_mislabelled_stats(slides, facts)
    assert [p["type"] for p in slides[0]["parts"]] == ["text"] and len(slides[1]["parts"]) == 1 and len(log) == 1


def test_writer_planned_valuation_exhibits_are_not_charts_when_the_model_has_pages():
    from engines.forge.build import VALUATION_ARCHETYPES
    assert {"football_field", "benchmark"} <= VALUATION_ARCHETYPES


def _deck(tmp_path, lines):
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    for t in lines:
        prs.slides.add_slide(prs.slide_layouts[6]).shapes.add_textbox(
            Inches(1), Inches(1), Inches(8), Inches(1)).text_frame.text = t
    p = tmp_path / "deck.pptx"
    prs.save(p)
    (tmp_path / "facts.json").write_text('[{"id": "W1", "text": "Sponsor IRR 27.1%; 20% hurdle; 25% hurdle"}]')
    return p


class _Fixes:
    def __init__(self, fixes):
        self.fixes = fixes

    def chat(self, **kw):
        import json
        return {"choices": [{"message": {"content": json.dumps({"fixes": self.fixes})}}]}


def _texts(p):
    from pptx import Presentation
    return [sh.text_frame.text for sl in Presentation(p).slides for sh in sl.shapes]


def test_claim_repair_applies_a_right_fix_and_undoes_a_wrong_one(tmp_path, monkeypatch):
    from engines.forge import engine as E
    monkeypatch.setattr(E, "model_verdicts", lambda wbk: "VERDICT: base-case IRR 27.1%")
    p = _deck(tmp_path, ["The base case clears 25% but not 20%", "Peers are valued at a median 26.3x"])
    hc = {"n": 0}

    def fake_hurdles(pptx, wbk):                     # the deterministic check, as the model's 27.1% would judge it
        t = " ".join(_texts(pptx))
        return ['"clears 20% but not 25%"'] if "clears 20% but not 25%" in t else \
            ['"clears 25% but not 20%"'] if "clears 25% but not 20%" in t else []
    monkeypatch.setattr(E, "hurdle_claims", fake_hurdles)
    fixed = [{"title": "Peers are valued at a median 26.3x"}]
    n = E.repair_claims(str(p), str(tmp_path), "m.xlsx", "an LBO", _Fixes(
        [{"slide": 1, "old": "The base case clears 25% but not 20%", "new": "The base case clears both 20% and 25%"},
         {"slide": 2, "old": "Peers are valued at a median 26.3x", "new": "Peers are valued at a median 20%"}]),
        "m", fixed=fixed)
    assert n == 1 and "The base case clears both 20% and 25%" in _texts(p)
    assert "Peers are valued at a median 26.3x" in _texts(p)                   # the model's page is never edited
    p = _deck(tmp_path, ["The base case clears 25% but not 20%"])
    n = E.repair_claims(str(p), str(tmp_path), "m.xlsx", "an LBO", _Fixes(
        [{"slide": 1, "old": "The base case clears 25% but not 20%", "new": "The base case clears 20% but not 25%"}]),
        "m")
    assert n == 0 and "The base case clears 25% but not 20%" in _texts(p)      # a wrong correction is undone


def test_claim_repair_ignores_added_qualifiers_and_unknown_numbers(tmp_path, monkeypatch):
    from engines.forge import engine as E
    monkeypatch.setattr(E, "model_verdicts", lambda wbk: "")
    monkeypatch.setattr(E, "hurdle_claims", lambda pptx, wbk: [])
    p = _deck(tmp_path, ["A growth miss tightens coverage", "Equity is $741m"])
    n = E.repair_claims(str(p), str(tmp_path), "m.xlsx", "an LBO", _Fixes(
        [{"slide": 1, "old": "A growth miss tightens coverage", "new": "A growth miss tightens coverage (illustrative)"},
         {"slide": 2, "old": "Equity is $741m", "new": "Equity is $562m"}]), "m")
    assert n == 0


def test_in_a_model_deck_a_writer_chart_with_made_up_values_goes():
    from engines.forge.build import drop_mislabelled_stats
    slides = [{"fixed": True, "archetype": "grid", "parts": []},
              {"archetype": "column_trend", "title": "Revenue grows", "chart": {"kind": "column",
               "categories": ["a", "b", "c"], "series": [{"name": "Revenue", "values": [594, 677, 754]}]}},
              {"archetype": "column_trend", "title": "Revenue grows", "chart": {"kind": "column",
               "categories": ["a", "b", "c"], "series": [{"name": "Revenue", "values": [606, 712, 810]}]}}]
    facts = [{"id": "W1", "text": "Revenue $606m, $712m, $810m by FY2030E"}]
    drop_mislabelled_stats(slides, facts)
    assert "chart" not in slides[1] and slides[1]["archetype"] == "argument_only"
    assert "chart" in slides[2]


def test_a_one_slide_trim_rewrites_slides_json(tmp_path):
    import json
    from engines.forge.engine import keep_only
    p = _deck(tmp_path, ["Cover", "Peers trade at a median 24.0x", "Next steps"])
    (tmp_path / "slides.json").write_text(json.dumps([{"title": "Cover"},
                                                      {"title": "Peers trade", "fixed": True, "archetype": "benchmark"},
                                                      {"title": "Next"}]))
    assert keep_only(str(p), "Peers are valued at a median 24.0x", "benchmark") == 2   # a reworded title still found
    assert [x["title"] for x in json.loads((tmp_path / "slides.json").read_text())] == ["Peers trade"]
