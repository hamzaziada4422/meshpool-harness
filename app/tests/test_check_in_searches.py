"""A list filled in from the web, asked for as an ordinary change to a file: "add column F with the website of the company in
column A" is ninety searches, and each one is new. And the same words for a change that goes nowhere: that still gets its card."""
import pytest

from test_check_in_cases import turn  # noqa: F401

ASKS = ["Add column F to plan.xlsx with the website of the company in column A",
        "Update column C in plan.xlsx with the headcount of the firms",
        "أضف عمودا في plan.xlsx فيه موقع الشركة المذكورة في العمود A"]


@pytest.mark.parametrize("ask", ASKS)
def test_no_card_while_every_step_is_a_new_search(turn, ask):  # noqa: F811
    w = turn(ask)
    for n in range(45):
        w.step("web_search", f"Falcon Foods {n} official website")
        w.work(0.33)
    assert not w.cards_said(), w.cards_said()[0]


@pytest.mark.parametrize("ask", ASKS[:1])
def test_the_card_comes_when_the_same_is_looked_at_again_and_again(turn, ask):  # noqa: F811
    w = turn(ask)
    for n in range(45):
        w.step("read_file", "plan.xlsx")
        w.work(0.33)
    assert len(w.cards_said()) == 1
