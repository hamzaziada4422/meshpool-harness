"""0.0.40: what a deck is for drives what it says (engines/forge/intent.py, frame.py), and the visuals show the
point (finance_pages sensitivity takeaway, one table look per deck, bar labels that fit their rows)."""
from engines.forge import intent as IN
from engines.forge.frame import frame_block, frame_brief, kind_of

HARBOR = "Make a 12-slide McKinsey-style valuation deck for our investment committee from Harbor_Tools_DCF.xlsx"


def test_a_committee_valuation_is_a_decision_deck_not_an_explainer():
    assert kind_of(HARBOR) == "decision"
    fr = frame_brief(HARBOR, 12)
    assert fr["kind"] == "decision" and fr["shape"] == "valuation"
    block = frame_block(fr)
    assert "No decision, recommendation" not in block
    assert "Make a 12-slide" not in fr["question"]                  # the request is not the question
    assert fr["skeleton"][0].startswith("Executive summary: the value against the price")


def test_rules_reading_names_the_reader_the_decision_and_their_questions():
    it = IN.from_rules(HARBOR, kind_of(HARBOR))
    assert it["kind"] == "decision" and it["reader"] == "investment committee"
    assert it["decision"] and len(it["must_answer"]) >= 3
    txt = IN.block(it)
    assert "READER AND INTENT" in txt and "investment committee" in txt


def test_the_model_reading_is_used_within_the_guard_rules():
    def call(sys_, user, n):
        return {"reader": "the fund's investment committee", "decision": "Whether to buy at $40",
                "question": "Is Harbor Tools worth $40 a share?", "must_answer": ["What is it worth?", "How sure?"],
                "kind": "explainer"}
    it = IN.read(call, HARBOR, "decision")
    assert it["source"] == "model" and it["kind"] == "decision"     # a deciding reader keeps the decision frame
    fr = frame_brief(HARBOR, 8, it)
    assert fr["question"] == "Is Harbor Tools worth $40 a share?" and fr["must_answer"] == ["What is it worth?",
                                                                                              "How sure?"]
    assert "Whether to buy at $40" in frame_block(fr)


def test_a_results_release_stays_a_report_whatever_the_model_says():
    brief = "Investor results deck from the FY2025 earnings release"
    it = IN.read(lambda *a: {"question": "Should the board raise the dividend now?", "must_answer": ["a", "b"],
                             "kind": "decision", "decision": "Raise the dividend"}, brief, kind_of(brief))
    assert it["kind"] == "results" and it["decision"] == ""


def test_a_broken_model_reply_falls_back_to_the_rules():
    def boom(*a):
        raise RuntimeError("down")
    assert IN.read(boom, HARBOR, "decision")["source"] == "rules"
    assert IN.read(lambda *a: {"question": "?"}, HARBOR, "decision")["source"] == "rules"


def test_a_steering_committee_update_stays_an_update():
    assert kind_of("Quarterly progress update for the steering committee") == "update"


def test_the_sensitivity_takeaway_names_the_driver_that_moves_value():
    from engines.forge.finance_pages import _sens_takeaway
    v = [[26.30, 26.55, 26.82, 27.13, 27.47], [24.67, 24.82, 24.99, 25.16, 25.35], [23.23, 23.31, 23.39, 23.47, 23.55],
         [21.95, 21.97, 21.99, 21.99, 21.99], [20.80, 20.78, 20.74, 20.70, 20.64]]
    t = _sens_takeaway(v, "terminal growth")["text"]
    assert t.startswith("WACC moves the value $6.08") and "terminal growth only $0.32" in t
    assert "Heat map" not in t


def test_tables_prefer_one_consulting_look():
    from engines.forge.library import _table_rank
    rule_only = {"borders": {"kind": "horizontal"}, "first_col": {"fill": None}, "header": {"fill": None}}
    banded = {"borders": {"kind": "all"}, "first_col": {"fill": "accent5"}, "header": {"fill": "accent5"}}
    assert _table_rank(rule_only) == 0 and _table_rank(banded) == 3


def test_long_bar_labels_shrink_to_fit_their_rows():
    from engines.forge.render import _bar_label_size
    cats = ["Base case", "Margin held at 24.5%", "Bull scenario", "WACC -1 percentage point",
            "Terminal growth +0.5 percentage point", "Terminal growth -0.5 percentage point",
            "WACC +1 percentage point", "Bear scenario"]
    assert _bar_label_size(cats, 12.13, 3.63) == 10
    assert _bar_label_size(["A", "B", "C"], 6, 3) == 12


def test_dcf_cash_flow_and_market_check_are_charts(monkeypatch):
    """0.0.40: the cash flow page was a 16-row table and the market check two tables. Each is now a chart that shows
    its point, with the change marked by an arrow labelled in percent, not in the chart's units."""
    from pathlib import Path

    from engines.forge import finance_pages as FP
    from engines.sheets import qa
    monkeypatch.setattr(qa, "values_or_why", lambda p: (None, "no LibreOffice here"))
    model = Path(__file__).resolve().parents[2] / "audit_samples" / "dcf" / "Harbor_Tools_DCF.xlsx"
    pages, _ = FP.pages_from_workbook(str(model))
    charts = {p["title"]: [x.get("chart", {}) for x in p.get("parts", []) if x.get("type") == "chart"] for p in pages}
    fcf = next(c for t, c in charts.items() if t.startswith("Unlevered free cash flow"))
    assert fcf[0]["kind"] == "column" and fcf[0]["delta"]["label"] == "\u221230%"
    assert fcf[1]["kind"] == "line"
    mkt = next(c for t, c in charts.items() if "market price" in t)
    assert mkt[0]["delta"]["label"] == "\u221241.5%" and "DCF value" in mkt[0]["categories"]
    assert mkt[1]["categories"][0].startswith("WACC") and mkt[1]["series"][0]["values"][0] == 49
    title = next(t for t in charts if "market price" in t)
    assert "no single input closes the gap: WACC, the closest, closes 49%" in title
    page = next(p for p in pages if p["title"] == title)
    assert "EBITDA margin: model 23.4%, price needs 30.2%" in page["footnotes"][1]


def test_model_review_takeaway_says_what_to_settle_first():
    from engines.forge.stress import _review_takeaway
    f = [{"effect": "High"}, {"effect": "High"}, {"effect": "Low"}]
    assert _review_takeaway(f, 23.39, "$") == "Settle the 2 high-effect points first: they bear most on the $23.39 value"
    assert _review_takeaway([{"effect": "Low"}], None, "$").startswith("No finding bears heavily")


def test_no_decision_means_no_decision_wording_and_pages_drop_repeats():
    from engines.forge import intent as IN
    from engines.forge.render import _distinct_notes, _subtitle_not_heading
    assert "Never write \"the decision\"" in IN.block({"reader": "the board", "question": "How did Q3 land?",
                                                     "decision": "", "kind": "results"})
    assert "Never write" not in IN.block({"reader": "IC", "question": "Do we buy at $40?", "decision": "Buy or pass"})
    notes = ["The 3-point gain means each dollar of revenue costs less to deliver, so growth is profitable",
             "The 3-point gain means each dollar of revenue costs the company less to deliver, so growth is profitable",
             "Gross margin is stated as a share of revenue"]
    assert _distinct_notes(notes) == [notes[0], notes[2]]
    s = {"archetype": "grid", "subtitle": "Monthly churn, % of installed base, Q2 to Q3",
         "parts": [{"type": "chart", "heading": "Monthly churn, % of installed base, Q2 to Q3"}]}
    _subtitle_not_heading(s)
    assert s["subtitle"] and "heading" not in s["parts"][0]     # 0.0.41: the title zone keeps the measure
