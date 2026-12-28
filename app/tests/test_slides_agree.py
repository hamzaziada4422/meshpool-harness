"""A deck that says "close the store" on one slide and "keep it open" on the next: the turn's last check has the slides read by
the chat's own model (forge/read_through.py) and tells the person where to look. Scripted model."""
from __future__ import annotations

import json
import time

import pytest

from meshpool_harness.agent import core as A
from tests.test_fix_tokens_agent import _agent
from tests.test_one_value import make

CLOSE, KEEP = "Close the Cork store in May", "Keep the Cork store open and invest in it"
PAIR = json.dumps({"pairs": [{"slide_a": 2, "said_a": CLOSE, "slide_b": 3, "said_b": KEEP, "about": "the Cork store"}]})


@pytest.fixture
def turn(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_OFFICE_FINISH_GATE", "1")       # conftest turns it off
    monkeypatch.setenv("MH_OFFICE_GATE_RENDER", "0")
    a = _agent(tmp_path, "work")
    a.messages.append({"role": "user", "content": "Make a board deck about the Cork store"})
    g = {"msg0": len(a.messages) - 1, "msg0_obj": a.messages[-1], "t0": time.time() - 5}
    make(tmp_path / "Board.pptx", (CLOSE, ["The store has lost its largest client"]), (KEEP, ["The lease runs for another year"]))

    def end(answer):
        asked = []

        def model(system, user, usage, max_tokens=700, source="review", limit=0):
            asked.append((user, source))
            if isinstance(answer, BaseException):
                raise answer
            return answer
        monkeypatch.setattr(a, "_aux_complete", model)
        again, _ = a._office_finish_gate(g, "The deck is ready.")
        return again, str(a.messages[-1]["content"]), asked, g["office_gate"].report
    return end


def test_opposite_recommendations_are_told_and_do_not_go_back(turn):
    from meshpool_harness import office_finish as OF
    again, _, asked, report = turn(PAIR)
    assert not again and "Two statements in Board.pptx may contradict each other (slides 2 and 3)." in OF.answer_note(report)
    (found,) = [x["message"] for x in report["files"][0]["opinions"] if x["rule"] == "P43"]
    assert CLOSE in found and KEEP in found
    assert len(asked) == 1 and "Board meeting" in str(asked[0][0]) and CLOSE in str(asked[0][0])


def test_a_model_that_cannot_be_asked_is_told(turn):
    from meshpool_harness import filereply
    again, _, asked, report = turn(RuntimeError("no plain chat endpoint for the reviewer"))
    assert asked and not again
    assert any("agree with each other" in u and "no plain chat endpoint" in u for u in report["files"][0]["unchecked"])
    assert "compare the slides of Board.pptx" in filereply.problems(report) and "look at how" not in filereply.problems(report)


def test_a_stop_and_a_spent_budget_end_the_turn(turn):
    with pytest.raises(A.Interrupted):
        turn(A.Interrupted())


def test_the_footer_counts_a_reading_that_did_not_run_and_no_contradiction(monkeypatch):
    """Its quotes are words of the deck: a later check read \"Overlap the pilot and rollout\" in the footer as text over text."""
    from meshpool_harness import checks as CK
    from meshpool_harness import office_finish as OF
    failed, skipped = [], []
    monkeypatch.setattr(CK, "failed", lambda *a, **k: failed.append(a))
    monkeypatch.setattr(CK, "_detail", lambda *a, **k: None)
    monkeypatch.setattr(CK, "not_checked", lambda *a, **k: skipped.append(a))
    row = {"file": "Board.pptx", "fails": [], "opinions": [OF._fail("P43", "Slides 2 and 3 contradict each other"), OF._fail("md:W9", "a matter of taste")], "unchecked": [], "error": ""}
    OF.to_footer({"files": [row]})
    assert not failed and not skipped
    OF.to_footer({"files": [{**row, "opinions": [], "unchecked": ["that the slides agree with each other: the model gave no reply"]}]})
    assert not failed and len(skipped) == 1


def test_the_words_of_a_deck_are_no_proof_against_the_answer(turn):
    """Slide 2 says to overlap two jobs, slide 3 to run them in turn. "No text boxes overlap" in the answer is still true."""
    from meshpool_harness import checks as CK
    from meshpool_harness.agent import claims as CL
    pair = PAIR.replace('"about": "', '"about": "overlap of ')
    assert pair != PAIR
    CK.begin("overlap")
    try:
        again, _, _, report = turn(pair)
        found = CL.found_lines(None, "overlap")
    finally:
        CK.end("overlap")
    assert not again and [x for x in report["files"][0]["opinions"] if x["rule"] == "P43"]
    assert CL.contradicted("There is no overlap between the text boxes.", found) == []
