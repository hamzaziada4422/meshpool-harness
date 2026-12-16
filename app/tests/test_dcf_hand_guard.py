"""The owner's Edita test (Dec 11): asked for a DCF of Edita, the model called dcf_from_scanned once with only the
output file name, then wrote a 1000-line openpyxl script and patched it ~150 times for 23 minutes. A DCF asked for in
the chat is built with dcf_from_scanned; a workbook script is allowed once the engine has saved one, after three engine
failures, or near the reply's time limit."""

from meshpool_harness.office_intent import valuation_target

ASK = ("Can you make a DCF model in a private equity style because I have a pipe fund and I want to know if I should "
       "invest in Edita, the Egyptian F&B company, or not? Make the DCF model please")


def test_the_company_being_invested_in_is_read_from_the_request():
    assert valuation_target(ASK)[0] == "Edita"
