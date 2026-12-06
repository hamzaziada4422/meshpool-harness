"""The deck frame: the brief read deterministically before any model plans, so every build starts from one shape."""
from engines.forge.frame import KINDS, frame_block, frame_brief, kind_of

FLEET = ("Four slides for the board of Harbor Freight Lines, a regional trucking company, deciding whether to "
         "electrify its urban delivery fleet. No cover slide. Facts: 420 vans. Options: convert all 420 vans over "
         "3 years, convert the 2 pilot cities first (140 vans), or wait until 2028.")


def test_a_decision_brief_gets_the_decision_skeleton():
    fr = frame_brief(FLEET, 4)
    assert fr["kind"] == "decision" and fr["no_cover"] and fr["audience"].startswith("board of Harbor")
    assert fr["question"].startswith("Four slides for the board") and "deciding whether" in fr["question"]
    assert fr["options"] == ["convert all 420 vans over 3 years", "convert the 2 pilot cities first (140 vans)",
                             "wait until 2028"]
    sk = fr["skeleton"]
    assert len(sk) == 4 and sk[0].startswith("Executive summary") and sk[-1].startswith("The plan")
    assert any("options compared" in b for b in sk)              # a short decision deck keeps the options


def test_the_skeleton_fits_the_slide_count_and_the_cover():
    assert len(frame_brief("Should we buy Acme? Options: buy, or wait.", 8)["skeleton"]) == 7   # one is the cover
    assert len(frame_brief("Should we buy Acme?", 2)["skeleton"]) == 1
    long_ = frame_brief("Should we buy Acme?", 12)["skeleton"]
    assert len(long_) == 11 and long_[0] == KINDS["decision"][0] and long_[-1] == KINDS["decision"][-1]


def test_kinds():
    assert kind_of("Why is churn rising in the north region") == "diagnosis"
    assert kind_of("Quarterly progress update for the steering committee") == "update"
    assert kind_of("Explain how solid-state batteries work") == "explainer"


def test_the_block_is_the_same_for_the_same_brief():
    assert frame_block(frame_brief(FLEET, 4)) == frame_block(frame_brief(FLEET, 4))
    assert "DECK FRAME" in frame_block(frame_brief(FLEET, 4)) and "no cover" in frame_block(frame_brief(FLEET, 4))


EDITA = ("The user's own words (they decide; follow every instruction in them):\nLatest message:\nmake a deck from this\n\n"
         "The assistant's request (notes; where it differs from the user's words, the user's words win):\nInvestor "
         "results deck from Edita Food Industries' FY2025 earnings release. Shareholder structure: Quantum Invest BV "
         "49%, Kingsway Fund 5%.")


def test_a_results_release_is_reported_not_turned_into_a_decision():
    """Live Edita run: the app's label round the user's words ("they decide") and the shareholders' names ("Quantum
    Invest", "Kingsway Fund") made a results release a board decision on a capital plan the release never mentions."""
    fr = frame_brief(EDITA, 12)
    assert fr["kind"] == "results" and "they decide" not in fr["question"]
    assert fr["skeleton"][0].startswith("Executive summary") and fr["skeleton"][-1].startswith("What to watch")
    assert not any("option" in b.lower() or "recommend" in b.lower() for b in fr["skeleton"])
    block = frame_block(fr)
    assert "No decision, recommendation, options or plan" in block
    assert len(frame_brief(EDITA, 5)["skeleton"]) == 4
    assert kind_of("Q3 2025 results deck for investors") == "results"
    assert kind_of("deck from the 4Q2025 earnings release") == "results"
    assert kind_of("FY2025 results: should we raise the dividend?") == "decision"     # the user asks for one
    assert kind_of("Shareholders: Quantum Invest BV 49%, Kingsway Fund 5%") == "explainer"
    assert kind_of("Should we fund the new plant?") == "decision"
    assert "No decision, recommendation" not in frame_block(frame_brief(FLEET, 4))
