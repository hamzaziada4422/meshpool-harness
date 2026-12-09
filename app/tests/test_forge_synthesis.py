"""The synthesis stage: the analysis a deck is planned from, and the checks that fail a deck of information on slides."""
import json

from engines.forge import synthesis as SY

FACTS = [{"id": "F1", "text": "Revenue grew 13% a year FY22-FY26"}, {"id": "F2", "text": "EV / FCF 18.2x, peers 26-46x"},
         {"id": "F3", "text": "FCF guidance cut on acquisition costs"}]

GOOD = {
    "question": "Should the fund own the shares?",
    "audience": "Investment committee",
    "governing_thought": "The discount is the company's own, so buy half now and the rest when guidance confirms growth",
    "arguments": [
        {"claim": "Margin, not growth, drives the value", "evidence": ["F1"], "reasoning": "costs grow slower",
         "implication": "each point is worth $9 a share"},
        {"claim": "Cash is cheap because the guide was cut", "evidence": ["F2", "F3"], "reasoning": "peers trade higher: half the 130 gap is 65",
         "implication": "half the gap closing is worth $65"},
        {"claim": "The discount closes only on new guidance", "evidence": ["F3"], "reasoning": "results did not close it",
         "implication": "size for the stress case until then"}],
    "analysis": {"drivers": ["operating leverage"], "comparisons": ["EV / FCF vs peers"], "causes": ["guide cut"],
                 "risks": ["growth slows"], "scenarios": ["bear", "base"], "surprises": []},
    "tension": {"counter": "AI erodes seat pricing", "answer": "peers with the same exposure recovered"},
    "recommendation": {"action": "Buy half now", "next_steps": ["Buy half", "Read the guide"]}}


def test_descriptive_headlines_are_told_apart_from_insights(monkeypatch):
    monkeypatch.delenv("MH_SYNTHESIS", raising=False)
    assert SY.is_descriptive("Revenue grew 13% a year from FY22 to FY26")
    assert SY.is_descriptive("Company overview")
    assert not SY.is_descriptive("Margin, not growth, keeps the multiple low because costs lag sales")
    assert not SY.is_descriptive("Buy half a position now and the rest on the FY28 guide")


def _info_deck():
    return [
        {"archetype": "cover", "title": "Autodesk: company profile"},
        {"archetype": "line_trend", "title": "Revenue grew 13% a year from FY22 to FY26",
         "chart": {"kind": "line", "categories": ["FY22", "FY26"], "series": [{"name": "r", "values": [4, 7]}]},
         "takeaway": {"text": "Revenue rose from $4.4bn to $7.2bn"}},
        {"archetype": "table_focus", "title": "Peer multiples",
         "table": {"columns": ["Co", "x"], "rows": [["A", "1"]]}},
        {"archetype": "football_field", "title": "Valuation summary",
         "chart": {"categories": ["a"], "series": []}}]


def test_a_deck_of_information_on_slides_fails(monkeypatch):
    monkeypatch.delenv("MH_SYNTHESIS", raising=False)
    out = SY.deck_checks(_info_deck())
    msgs = [m for v in out.values() for m in v]
    assert all(m.startswith(SY.TAG) for m in msgs)
    assert any("only describes the data" in m for m in out.get(2, []))
    assert any("repeats what the exhibit shows" in m for m in out.get(2, []))
    assert any("never says what it means" in m for m in out.get(3, []))
    assert any("no thesis up front" in m for m in msgs)
    assert any("without a recommendation" in m for m in msgs)


def test_an_argued_deck_passes(monkeypatch):
    monkeypatch.delenv("MH_SYNTHESIS", raising=False)
    deck = [
        {"archetype": "cover", "title": "Autodesk: a discount of its own making"},
        {"archetype": "executive_summary", "title": "The discount is Autodesk's own, so the FY28 guide decides it",
         "points": [{"lead": "Margin is the lever"}]},
        {"archetype": "line_trend", "title": "Peers recovered from the scare; Autodesk did not, so its discount is its own",
         "chart": {"kind": "line", "categories": ["a", "b"], "series": [{"name": "x", "values": [1, 2]}]},
         "takeaway": {"text": "Only new guidance can close the gap, because results did not"}},
        {"archetype": "closing", "title": "Buy half now and the rest on the guide",
         "steps": [{"action": "Buy half"}]}]
    assert SY.deck_checks(deck) == {}


def test_the_checks_switch_off(monkeypatch):
    monkeypatch.setenv("MH_SYNTHESIS", "0")
    assert SY.deck_checks(_info_deck()) == {}
    assert SY.on(object()) is False
    monkeypatch.setenv("MH_SYNTHESIS", "1")
    assert SY.on(None) is True


def test_check_names_what_a_weak_analysis_lacks():
    assert SY.check(GOOD, FACTS) == []
    weak = {"governing_thought": "Company overview", "arguments": [{"claim": "Revenue grew 13% a year",
                                                                  "evidence": ["F9"]}],
            "analysis": {"drivers": ["x"]}, "recommendation": {}}
    issues = " | ".join(SY.check(weak, FACTS))
    for frag in ("governing thought describes", "1 arguments", "cites no fact", "no implication",
                 "covers only drivers", "no recommendation", "2 concrete next steps", "no counter-argument"):
        assert frag in issues, frag
    assert SY.check("not a dict", FACTS) == ["the analysis is not a JSON object"]


def test_synthesize_repairs_once_and_keeps_the_better_answer():
    calls = []

    def call(system, user, task_id, max_tokens):
        calls.append((task_id, user))
        if len(calls) == 1:
            return {"governing_thought": "Company overview", "arguments": []}
        return GOOD

    syn, log = SY.synthesize(call, "Should we own it?", FACTS, task_id="t")
    assert syn == GOOD and log["repaired"] and log["calls"] == 2 and log["issues_after"] == []
    assert calls[0][0] == "t-synthesis" and calls[1][0] == "t-synthesis2"
    assert "F2: EV / FCF" in calls[0][1] and "sent it back" in calls[1][1]


def test_synthesize_survives_a_failed_model_call():
    def boom(*a):
        raise RuntimeError("no model")
    syn, log = SY.synthesize(boom, "b", FACTS)
    assert syn == {} and "no model" in log["error"]


def test_a_failed_repair_keeps_the_first_analysis():
    n = []

    def call(*a):
        n.append(1)
        if len(n) == 1:
            return dict(GOOD, tension={})
        raise RuntimeError("timeout")
    syn, log = SY.synthesize(call, "b", FACTS)
    assert syn["governing_thought"] == GOOD["governing_thought"] and "timeout" in log["repair_error"]


def test_block_carries_the_whole_argument_to_the_planner():
    txt = SY.block(GOOD)
    for frag in ("Governing thought: The discount", "Argument 1: Margin, not growth", "[evidence F2, F3]",
                 "Causes: guide cut", "Strongest counter-argument: AI erodes", "Recommendation: Buy half now"):
        assert frag in txt, frag
    assert SY.block({}) == ""
    assert len(SY.block(GOOD, limit=200)) <= 200 or json.dumps(GOOD)


def test_rubric_goes_into_the_builders_prompt_up_front(monkeypatch):
    seen = []

    def call(system, user, tid, budget):
        seen.append((tid, system))
        if tid.endswith("-consult"):
            return {"accept": True, "objections": [], "change": ""}
        return GOOD

    SY.synthesize(call, "brief", FACTS)
    assert "THE REVIEWERS' CHECKLIST" in seen[0][1] and "governing thought" in seen[0][1].lower()
    monkeypatch.setenv("MH_RUBRIC_UP_FRONT", "0")
    assert SY.rubric_block("deck") == ""


def test_md_one_on_one_sends_a_weak_analysis_back_once(monkeypatch):
    calls = []

    def call(system, user, tid, budget):
        calls.append(tid)
        if tid.endswith("-consult"):
            return {"accept": False, "objections": ["The 40% figure is not in the facts"], "change": "drop it"}
        return GOOD

    syn, log = SY.synthesize(call, "brief", FACTS, task_id="t")
    assert log["consult"]["accept"] is False and "t-synthesis3" in calls and log["revised_after_md"] is True
    calls.clear()
    monkeypatch.setenv("MH_CONSULT", "0")
    SY.synthesize(call, "brief", FACTS, task_id="t")
    assert "t-consult" not in calls


def test_consult_that_cannot_run_changes_nothing():
    def call(system, user, tid, budget):
        if tid.endswith("-consult"):
            raise RuntimeError("down")
        return GOOD

    syn, log = SY.synthesize(call, "brief", FACTS)
    assert syn == GOOD and log["consult"] == {}


def test_a_headline_figure_nobody_worked_out_is_sent_back():
    """8 Dec 2026 bench: the governing thought said a 2% drawdown, the pages said 0.35%."""
    syn = {"governing_thought": "Own it, sized so a re-rating to 14.6x is a 2% drawdown",
           "arguments": [{"claim": "Premium of 30% to peers", "reasoning": "19.0x / 14.6x = 1.30; 1.5% x 23% = 0.35%",
                          "implication": "a 0.35% loss"}]}
    facts = [{"id": "F1", "text": "peer median 14.6x; premium 30%; price $237.82"}]
    got = SY.unsupported_figures(syn, facts)
    assert len(got) == 1 and "2%" in got[0] and "governing thought" in got[0]
