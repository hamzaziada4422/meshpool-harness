r"""G4, second: a small calculator in a reply, to play with the numbers of an answer (parity row 26). Charts come first.

Of the three small things a reply could hold only this one is built. A sortable table is a matter of every table (B8 and
UXPREVIEW own them), and a checklist that forgets its ticks on reopening would be worse than the list.

    ```calculator
    {"title": "Loan", "inputs": [{"name": "amount", "label": "Amount", "value": 1000, "min": 0, "max": 5000, "step": 100, "unit": "$"}],
     "results": [{"label": "Interest", "formula": "amount * 0.05", "unit": "$"}]}
    ```
Data, not code: ui/calculator.js reads a formula itself (numbers, names of inputs, + - * / ^ ( ) and min, max, round) and
never hands it to the browser. .calc-box holds one labelled input[type=range] and its number for each input, and
output[data-r] for each result. A formula it cannot read, or a division by zero, is one plain sentence, never NaN.
Number formats are the chart's. While it streams and when it is cut off it behaves as a chart does."""
from __future__ import annotations

import pytest

pytest.importorskip("playwright.sync_api")

from test_reply_charts import block, page, pages  # noqa: E402,F401

LOAN = {"title": "Loan", "inputs": [{"name": "amount", "label": "Amount", "value": 1000, "min": 0, "max": 5000, "step": 100, "unit": "$"},
                                    {"name": "years", "label": "Years", "value": 2, "min": 0, "max": 10}],
        "results": [{"label": "Interest", "formula": "amount * 0.05 * years", "unit": "$"}, {"label": "Each year", "formula": "amount / years", "unit": "$"}]}


def _calc(pg, spec):
    pg.evaluate("t => { applyEv({type: 'user', text: 'go', i: 0}); applyEv({type: 'assistant', text: t, i: 1}); applyEv({type: 'turn_end', i: 2}); }",
                "Try it:\n\n" + block(spec, "calculator"))
    pg.wait_for_timeout(300)
    if not pg.query_selector(".calc-box"):
        pytest.fail("no calculator in the reply; it shows: " + pg.inner_text(".msg-ai")[:200])


def test_a_slider_changes_the_result(page):  # noqa: F811
    _calc(page, LOAN)
    assert page.locator("output[data-r]").all_inner_texts() == ["$100", "$500"]
    s = page.get_by_label("Amount").first
    s.focus()
    page.keyboard.press("ArrowRight")
    assert page.locator("output[data-r]").first.inner_text() == "$110"


def test_a_division_by_zero_is_a_sentence(page):  # noqa: F811
    _calc(page, LOAN)
    page.get_by_label("Years").first.focus()
    page.keyboard.press("Home")
    t = page.inner_text(".calc-box")
    assert "NaN" not in t and "Infinity" not in t and "$0" in t


@pytest.mark.parametrize("formula", ["window.hit = 1", "amount.constructor('window.hit=1')()", "fetch('https://evil.example')", "(() => hit=1)()", "amount +", "price * 2"])
def test_a_formula_is_never_run_as_code(page, formula):  # noqa: F811
    _calc(page, dict(LOAN, results=[{"label": "Total", "formula": formula}]))
    assert page.evaluate("() => window.hit === undefined") and not [u for u in page.asked if "evil" in u]
    t = page.inner_text(".calc-box")
    assert "NaN" not in t and "undefined" not in t and "Total" in t and not page.errors


def test_a_calculator_the_reply_stopped_in_is_one_sentence(page):  # noqa: F811
    half = block(LOAN, "calculator")[:180]
    page.evaluate("t => { applyEv({type: 'user', text: 'go', i: 0}); applyEv({type: 'assistant', text: t, i: 1}); applyEv({type: 'turn_end', i: 2}); }", half)
    t = page.inner_text(".calc-box")
    assert "stopped" in t and "{" not in t and not page.query_selector(".calc-box input")


@pytest.mark.parametrize("formula,value", [("2 + 3 * 4", "14"), ("-2 ^ 2", "-4"), ("2 ^ 3 ^ 2", "512"), ("(1 + 2) * 3 / 2", "4.5"), ("round(amount / 3)", "333"), ("max(1, 7, 3) - min(2, 5)", "5"),
                                           ("10 - 2 - 3", "5"), ("amount * 5%", "50")])
def test_the_sums_are_right(page, formula, value):  # noqa: F811
    _calc(page, dict(LOAN, results=[{"label": "R", "formula": formula}]))
    assert page.inner_text("output[data-r]") == value
