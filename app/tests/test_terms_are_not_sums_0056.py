"""Live deck, 27 Dec 2026: "Checked. 1 to look at" stood under a deck whose figures were right. The rule read "EBITDA of EGP 97m at
6.5x is EGP 632m" as "97m is 6.5 times 632m", and three deal terms in one sentence as a subtraction."""
import pytest

from engines.forge.sizing import text_issues


@pytest.mark.parametrize("text", [
    "On the founder's plan, 2028 EBITDA of EGP 97m at the same 6.5x is EGP 632m, 58% more than the EGP 400m on the table.",
    "EBITDA of EGP\u00a061.5m at 6.5x gives EGP\u00a0400m.",
    "The buyer funds the EGP 104m gap, pays 6.5x on EBITDA above the EGP 61.5m base, and EGP 21m waits in escrow; page 5 sets the terms out."])
def test_terms_that_are_right_are_left_alone(text):
    assert text_issues([text]) == []


@pytest.mark.parametrize("text, said", [
    ("EBITDA of EGP 97m at the same 6.5x is EGP 732m.", "EGP 97m at 6.5x is"),
    ("Demand is US$190bn, but banks hold only US$11.6bn, so a US$46bn gap remains.", "not the US$46bn gap"),
    ("The US$46bn gap is US$190bn less US$11.6bn.", "not the US$46bn gap"),
    ("Demand of US$190bn is 8x the US$11.6bn that banks lend.", "not 8x"),
    ("Sales of EGP 10m are 2x the EGP 20m of last year.", "not 2x")])
def test_figures_that_do_not_agree_are_still_named(text, said):
    assert any(said in m for m in text_issues([text])), text_issues([text])
