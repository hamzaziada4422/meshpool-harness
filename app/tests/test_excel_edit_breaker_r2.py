"""Round 2 of the breaker: what the repairs of round 1 left. Right workbooks again, figures worked out by the app's own small calculator and compared with sums
made here. Where a figure can't be known, the reply has to name the cell: being listed as moved, or as longer, is no warning."""
from __future__ import annotations

import datetime as dt

import pytest
from tests.test_excel_edit_breaker_r1 import _here, book, edit, words  # noqa: F401 (the fixture shuts LibreOffice off)


# ------------------------------------------------------------------------------------------------ typed values
@pytest.mark.parametrize("dates, given", [
    (["2026-01-15", "2026-02-20", "2026-03-05"], "2026-03-15"),
    (["2026-01-15", "2026-02-20", "2026-03-05"], "31/12/2026"),
    (["15/01/2026", "20/02/2026", "05/03/2026"], "25/03/2026"),
])
def test_a_date_in_a_list_of_dates_keeps_its_day(dates, given):
    """An export keeps its dates as text. The day that is written is the day of the old one: 2026-03-15 becomes 2026-03-20."""
    book(I=[["Invoice", "Due", "Amount"], *[[f"A{i}", d, 10 * i] for i, d in enumerate(dates)]])
    msg, bad, f, _ = edit({"op": "set_cell", "sheet": "I", "cell": "B3", "value": given})
    day = given[-2:] if given[4] == "-" else given[:2]
    got = f["I", "B3"]
    assert bad or (got.day == int(day) if isinstance(got, dt.date) else day in got), f"{got!r}: {msg}"


def test_a_full_amount_without_a_currency_is_not_taken_for_thousands_in_silence():
    book(I=[["USD k", 2025, 2026], ["Sales", 1200, 1300], ["Costs", 700, 800]], O=[["Profit", "=I!B2-I!B3"]])
    msg, bad, f, _ = edit({"op": "set_cell", "sheet": "I", "cell": "B2", "value": "1,500,000"})
    assert bad or f["I", "B2"] == 1500 or "USD k" in words(msg), f"{f['I', 'B2']}: {msg}"       # "USD 1,500,000" is converted


def test_a_line_with_its_own_currency_takes_that_currency():
    book(I=[["USD k", 2025, 2026], ["Sales", 1200, 1300], ["Salary per month (EGP)", 12000, 13000]], O=[["x", "=I!B3*12"]])
    msg, bad, f, _ = edit({"op": "set_cell", "sheet": "I", "cell": "B3", "value": "EGP 15,000"})
    assert not bad and f["I", "B3"] == 15000, msg                     # refused: "the figures here are in USD"


# ------------------------------------------------------------------------------------------------ add_like
@pytest.mark.parametrize("rows, other, cell", [
    ([["Number of segments", 2], ["Average", "=B4/B5"]], [["Note"]], "M!B6"),
    ([["Average", "=B4/S!B1"]], [["Segments", 2]], "S!B1"),
    ([["Average", "=SUM(B2:B3)/S!B1"]], [["Segments", 2]], "S!B1"),
])
def test_a_typed_number_of_segments_in_a_cell_of_its_own(rows, other, cell):
    book(M=[["", 2025], ["Retail", 100], ["Online", 50], ["Total", "=SUM(B2:B3)"], *rows], S=other)
    msg, bad, f, v = edit({"op": "add_like", "like": "Online", "name": "Export", "inputs": [{"cell": "B3", "value": 30}]})
    at = next(c for (s, c), x in f.items() if x == "Average").replace("A", "B")
    assert bad or v["M", at] == pytest.approx(60) or cell in words(msg) or f"M!{at}" in words(msg), f"average of three segments {v['M', at]}, right 60: {msg}"


def test_a_sum_named_after_what_it_holds_gets_nothing_else():
    book(M=[["", 2025], ["Tea", 100], ["Coffee", 50], ["Cake", 30], ["Tea and Coffee", "=B2+B3"], ["Total", "=B5+B4"]])
    msg, bad, f, v = edit({"op": "add_like", "like": "Coffee", "name": "Juice", "inputs": [{"cell": "B3", "value": 20}]})
    assert bad or v["M", "B6"] == 150 or "M!B6" in words(msg).split("is now part of")[-1].partition(";")[2], f"'Tea and Coffee' is {f['M', 'B6']}: {msg}"


def test_a_switch_with_a_limit_takes_the_new_case():
    book(I=[["Live case", 1], ["", "Live", "Base", "Up", "Down"], ["Growth", "=CHOOSE($B$1,C3,D3,E3)", .1, .2, 0], ["Check", '=IF(AND(B1>=1,B1<=3),"OK","Bad case")']], M=[["", 2025, 2026], ["Sales", 100, "=B2*(1+I!$B$3)"]])
    msg, bad, f, _ = edit({"op": "add_like", "like": "Down", "name": "Crash", "inputs": [{"cell": "E3", "value": -.3}]})
    assert bad or "<=4" in f["I", "B4"] or "I!B4" in words(msg), f"the reply says case 4 can be picked, the check calls it a bad one: {f['I', 'B4']}: {msg}"


# ------------------------------------------------------------------------------------------------ right already, and to stay so
def test_a_third_loan_is_part_of_every_total_of_loans():
    def loan(name, r, rate, opening):
        return [[name, rate], ["Opening", opening, f"=B{r + 3}"], ["Repaid", -10, -10], ["Closing", f"=B{r + 1}+B{r + 2}", f"=C{r + 1}+C{r + 2}"], ["Interest", f"=B{r + 1}*B{r}", f"=C{r + 1}*B{r}"]]
    book(D=[["", 2025, 2026], *loan("Loan A", 2, .05, 100), *loan("Loan B", 7, .06, 200), ["Total debt", "=B5+B10", "=C5+C10"], ["Weighted rate", "=(B2*B3+B7*B8)/(B3+B8)"], ["Highest", "=MAX(B2,B7)"], ["Loans", "=COUNT(B2,B7)"]])
    msg, bad, _, v = edit({"op": "add_like", "like": "Loan B", "name": "Loan C", "inputs": [{"cell": "B7", "value": .1}, {"cell": "B8", "value": 50}, {"cell": "B9", "value": 0}, {"cell": "C9", "value": 0}]})
    assert not bad and [v["D", f"B{r}"] for r in range(17, 21)] == pytest.approx([330, (5 + 12 + 5) / 350, .1, 3]), msg


def test_a_new_segment_and_an_empty_column_in_one_call():
    book(In=[["Segment", "Growth"], ["Retail", .1], ["Online", .2]], M=[["", 2025, 2026, 2027], ["Retail", 100, "=B2*(1+In!$B$2)", "=C2*(1+In!$B$2)"], ["Online", 50, "=B3*(1+In!$B$3)", "=C3*(1+In!$B$3)"], ["Sales", "=SUM(B2:B3)", "=SUM(C2:C3)", "=SUM(D2:D3)"]],
         S=[["Sales at the end", "=M!D4"], ["Growth a year", "=(M!D4/M!B4)^(1/2)-1"]])
    msg, bad, _, v = edit({"op": "add_like", "like": "Online", "name": "Export", "inputs": [{"sheet": "In", "cell": "B3", "value": .3}, {"sheet": "M", "cell": "B3", "value": 10}]}, {"op": "insert_columns", "sheet": "M", "column": "B"})
    end = 100 * 1.1 ** 2 + 50 * 1.2 ** 2 + 10 * 1.3 ** 2
    assert not bad and v["S", "B1"] == pytest.approx(end) and v["S", "B2"] == pytest.approx((end / 160) ** (1 / 2) - 1), msg
