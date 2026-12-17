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
