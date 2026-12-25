"""False alarms and slips of the app's own checks, met while an agent was the model in one whole case (25 December,
docs/plan/finance/found.md, first table). Every test plants a real fault beside the false one: the check may not go blind."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


# ---- row 3: a decision to buy a machine is not a takeover ------------------------------------------------------------
@pytest.mark.parametrize("ask", [
    "Board pack for Thursday. Should we buy the second kiln or renew with Tarnow? One slide.",
    "Should Kelda Ceramics buy the second kiln?", "Should Kelda purchase Class A shares in Tarnow?",
    "Should the fund buy Tarnow at 14 times earnings?", "Should Kelda buy Salesforce or build its own system?",
    "Should we acquire the freehold of the Leith works?", "Should Kelda take over Tarnow's lease?",
    "Should we sell the Leith works?", "Should the fund invest in Tarnow?"])
def test_a_purchase_that_is_not_a_company_is_not_planned_as_a_takeover(ask):
    from engines.forge import gates as G
    assert G.decision_frame(ask) is None
    assert not G.acquisition_asks(["Buy the kiln: it saves 350 a year"], ask)
    assert not G.question_fit(["Buy the kiln: it saves 350 a year"], ask)


@pytest.mark.parametrize("ask,actor", [("Should Kelda acquire Tarnow?", "Kelda"), ("should we acquire Tarnow Clay for cash?", "the buyer"),
                                       ("Should Kelda Ceramics merge with Tarnow", "Kelda Ceramics"), ("Should the company take over Tarnow, and when?", "the company")])
def test_a_takeover_of_a_named_company_is_still_held_to_its_parts(ask, actor):
    from engines.forge import gates as G
    fr = G.decision_frame(ask)
    assert fr["actor"] == actor and fr["target"].startswith("Tarnow")
    got = " ".join(m for _, m in G.question_fit(["Kelda had a good year"], ask) + G.acquisition_asks(["Kelda had a good year"], ask))
    assert "does not answer the question" in got and "path to control" in got

