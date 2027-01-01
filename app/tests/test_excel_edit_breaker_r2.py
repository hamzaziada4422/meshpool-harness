"""Round 2 of the breaker: what the repairs of round 1 left. Right workbooks again, figures worked out by the app's own small calculator and compared with sums
made here. Where a figure can't be known, the reply has to name the cell: being listed as moved, or as longer, is no warning."""
from __future__ import annotations

import datetime as dt

import pytest
from tests.test_excel_edit_breaker_r1 import GROW, ROLL, _here, book, edit, model, words  # noqa: F401 (the fixture shuts LibreOffice off)


def warned(msg, *cells):
    """The reply says something about one of these cells beyond listing it as moved, longer or carried."""
    plain = ("moved on to the new end", "now end on the new one", "now ends on the new one", "typed figures carried over")
    return any(c in s for s in words(msg).split(";") if not any(p in s for p in plain) for c in cells)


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


# ------------------------------------------------------------------------------------------------ roll_forward: counts of periods
@pytest.mark.parametrize("formula, want", [("=E2*10/1.1^4", 149.0211), ("=E2*10/1.1^3.5", 156.2963), ("=E2*(1+0.02)/(0.1-0.02)/(1+0.1)^4", 190.0019)])
def test_a_terminal_value_in_the_last_column_is_discounted_over_one_more_year(formula, want):
    """The usual place for it: a row of its own in the model, filled only in the last year."""
    model(["FCF", 10, 20, 22, 24], ["PV", "=B2/1.1^1", "=C2/1.1^2", "=D2/1.1^3", "=E2/1.1^4"], ["TV", None, None, None, formula], ["EV", "=SUM(B3:E4)"])
    msg, bad, f, v = edit(ROLL)
    assert bad or v["Model", "F4"] == pytest.approx(want, rel=1e-4) or warned(msg, "F4"), f"{f['Model', 'F4']} gives {v['Model', 'F4']}, right {want}: {msg}"


def test_an_average_over_a_total_of_a_table():
    import openpyxl
    from openpyxl.worksheet.table import Table
    book(M=[["Month", "Sales"], ["Jan 2026", 10], ["Feb 2026", 12], ["Mar 2026", 14]], S=[["Total", "=SUM(M!B2:B4)"], ["Average", "=SUM(T[Sales])/3"]])
    wb = openpyxl.load_workbook("b.xlsx")
    wb["M"].add_table(Table(displayName="T", ref="A1:B4"))
    wb.save("b.xlsx")
    msg, bad, f, _ = edit(ROLL)
    assert bad or f["S", "B2"].endswith("/4") or "typed number" in words(msg) and "S!B2" in words(msg), f"{f['S', 'B2']}: {msg}"


def test_a_fade_over_the_forecast_goes_no_further_than_its_end():
    book(I=[["Start", .2], ["End", .05]], M=[["", 2025, 2026, 2027, 2028], ["Growth", "=I!B1", *[f"={c}2-(I!$B$1-I!$B$2)/3" for c in "BCD"]], ["Sales", 100, *[f"={a}3*(1+{b}2)" for a, b in ("BC", "CD", "DE")]]])
    msg, bad, f, v = edit(ROLL)
    assert bad or v["M", "F2"] == pytest.approx(.05) or warned(msg, "F2", "E2", "C2"), f"growth of 2029 {v['M', 'F2']}, the end is 5%: {msg}"


# ------------------------------------------------------------------------------------------------ roll_forward: one end for one answer
@pytest.mark.parametrize("head, years", [([["Exit date", dt.datetime(2028, 12, 31)], ["Entry date", dt.datetime(2025, 12, 31)]], "=YEAR(B1)-YEAR(B2)"), ([["Exit year", 2028], ["Entry year", 2025]], "=B1-B2")])
def test_an_exit_typed_as_a_date_or_year_goes_along_with_the_exit_value(head, years):
    model(["EBITDA", *GROW], summary=[*head, ["Exit value", "=Model!E2*8"], ["Years held", years], ["IRR", "=(B3/800)^(1/B4)-1"]])
    msg, bad, f, v = edit(ROLL)
    value, held = v["Summary", "B3"] / 8, v["Summary", "B4"]
    assert bad or (value == pytest.approx(146.41)) == (held == 4) or warned(msg, "Summary!B1", "Summary!B4", "Summary!B5"), f"value of year {value}, held {held} years: {msg}"


@pytest.mark.parametrize("label", ["Sales 28", "Sales '28", "Sales CY28", "28E sales"])
def test_a_short_year_in_a_label_names_the_year(label):
    model(["Sales", *GROW], summary=[[label, "=Model!E2"]])
    msg, bad, f, _ = edit(ROLL)
    assert bad or f["Summary", "B1"] == "=Model!E2" or warned(msg, "Summary!B1"), f"{f['Summary', 'B1']} under {label!r}: {msg}"


def test_a_sentence_that_names_the_year_stays_true():
    model(["Sales", *GROW], summary=[["Comment", '="Sales reach "&TEXT(Model!E2,"0")&" in 2028"']])
    msg, bad, f, _ = edit(ROLL)
    assert bad or "E2" in f["Summary", "B1"] or "2029" in f["Summary", "B1"] or warned(msg, "Summary!B1"), f"{f['Summary', 'B1']}: {msg}"


def test_a_title_that_names_the_date_of_the_block():
    model(["Sales", *GROW], summary=[["Valuation at 31 December 2028"], ["Sales", "=Model!E2"], ["Value", "=B2*8"]])
    msg, bad, f, _ = edit(ROLL)
    assert bad or f["Summary", "B2"] == "=Model!E2" or warned(msg, "Summary!A1", "Summary!B2"), f"{f['Summary', 'B2']} under 'Valuation at 31 December 2028': {msg}"


@pytest.mark.parametrize("row", [["=SUM(D2:$E2)", "=SUM(E2:$E2)", 0], ["=SUM(D2:$E2)", "=E2", None]])
def test_what_comes_after_the_last_year_is_no_longer_nothing(row):
    """Repayments still due after each year: 2028 was the last one, and now 2029 comes after it."""
    model(["Repayment", 10, 20, 30, 40], ["Due later", "=SUM(C2:$E2)", *row])
    msg, bad, f, v = edit(ROLL)
    later = (v.get(("Model", "D3")), v.get(("Model", "E3")))
    assert bad or later == (80, 40) or warned(msg, "Model!E3", "Model!D3", "E3"), f"due after 2027 and after 2028 {later}, right (80, 40): {msg}"


# ------------------------------------------------------------------------------------------------ roll_forward: so far this year
def test_the_year_to_date_of_two_quarters_takes_the_third():
    """=SUM(Q1:Q2) of 2026 isn't the last two quarters."""
    book(M=[["", "Q1 25", "Q2 25", "Q3 25", "Q4 25", "Q1 26", "Q2 26"], ["Sales", 1, 2, 4, 8, 16, 32]], S=[["2026 to date", "=SUM(M!F2:G2)"], ["Growth to date", "=SUM(M!F2:G2)/SUM(M!B2:C2)-1"]])
    msg, bad, f, v = edit(ROLL)
    assert bad or v["S", "B1"] == 80 or warned(msg, "S!B1"), f"{f['S', 'B1']} gives {v['S', 'B1']}, right 80: {msg}"
    assert bad or v["S", "B2"] == pytest.approx(80 / 7 - 1) or warned(msg, "S!B2"), f"{f['S', 'B2']}: {msg}"


def test_a_year_to_date_is_compared_with_as_many_months():
    heads = [f"{m}-{y}" for y in (25, 26) for m in ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")][:15]
    book(M=[["", *heads], ["Sales", *[10] * 15]], S=[["This year so far", "=SUM(M!N2:P2)"], ["Same months last year", "=SUM(M!B2:D2)"], ["Growth", "=B1/B2-1"], ["Growth in one cell", "=SUM(M!N2:P2)/SUM(M!B2:D2)-1"]])
    msg, bad, f, v = edit(ROLL)
    assert bad or v["S", "B3"] == pytest.approx(0) or warned(msg, "S!B2"), f"4 months over 3: {v['S', 'B3']:.0%}, sales never changed: {msg}"
    assert bad or v["S", "B4"] == pytest.approx(0) or warned(msg, "S!B4"), f"4 months over 3: {v['S', 'B4']:.0%}: {msg}"


@pytest.mark.parametrize("heads, total", [(["Jan-26", "Feb-26", "Mar-26"], "FY26"), (["Jan-26", "Feb-26", "Mar-26"], 2026), (["Jan-26", "Feb-26"], "Q1 26"), (["Q1 26", "Q2 26"], "FY26")])
def test_the_next_month_goes_into_the_total_of_its_year(heads, total):
    n = len(heads)
    end = "ABCDE"[n]
    book(M=[["", *heads, total], ["Sales", *[2.5, 1, 4][:n], f"=SUM(B2:{end}2)"]], S=[["Year", f"=M!{'ABCDEF'[n + 1]}2"]])
    last = [2.5, 1, 4][n - 1]
    msg, bad, f, v = edit(ROLL)
    assert bad or v["S", "B1"] == sum([2.5, 1, 4][:n]) + last or warned(msg, "S!B1", "the total"), f"{total} is {v['S', 'B1']} without the new period, which stands behind it: {msg}"


def test_a_closed_half_year_stays_a_half_year():
    book(M=[["", "Q1 26", "Q2 26", "H1 26"], ["Sales", 2.5, 1, "=SUM(B2:C2)"]])
    msg, bad, f, v = edit(ROLL)
    half = next(c for (s, c), x in f.items() if x == "H1 26")[0]
    assert bad or v["M", f"{half}2"] == 3.5 or warned(msg, f"M!{half}2"), f"H1 26 is {f['M', half + '2']}: {msg}"


def test_the_total_of_the_year_goes_in_where_the_year_is_written_once():
    """With "Q1 26" ... "FY26" as headings it does."""
    book(M=[["", 2026, None, None, None, None, 2027, None], ["", "Q1", "Q2", "Q3", "Q4", "FY", "Q1", "Q2"], ["Sales", 10, "=B3*1.1", "=C3*1.1", "=D3*1.1", "=SUM(B3:E3)", "=E3*1.1", "=G3*1.1"]])
    msg, bad, f, _ = edit({**ROLL, "periods": 3})
    assert bad or [x for (s, c), x in f.items() if c[1:] == "2"].count("FY") == 2 or "FY" in words(msg), msg


def test_a_typed_row_that_goes_up_by_one_is_named_when_it_goes_on():
    model(["Shops", 1, 2, 3, 4], ["Sales", "=B2*10", "=C2*10", "=D2*10", "=E2*10"])
    msg, bad, f, _ = edit(ROLL)
    assert bad or "Model!F2" in words(msg), f"{f['Model', 'F2']} shops in 2029 come from nobody: {msg}"


def test_month_ends_worked_out_in_a_workbook_that_counts_from_1904():
    """EOMONTH is worked out from 1900 and read from 1904: "Jan 2026 is followed by Mar 2030"."""
    import openpyxl
    from openpyxl.utils.datetime import CALENDAR_MAC_1904
    book(M=[["", dt.datetime(2026, 1, 31), "=EOMONTH(B1,1)", "=EOMONTH(C1,1)"], ["Sales", 2, "=B2*2", "=C2*2"]])
    wb = openpyxl.load_workbook("b.xlsx")
    wb.epoch = CALENDAR_MAC_1904
    for c in wb["M"][1][1:]:
        c.number_format = "mmm-yy"
    wb.save("b.xlsx")
    msg, bad, _, v = edit(ROLL)
    assert not bad and v["M", "E2"] == 16, msg


# ------------------------------------------------------------------------------------------------ roll_forward: actual figures
def test_a_driver_that_a_summary_reads_is_not_called_unread():
    book(In=[["", "2025A", "2026E", "2027E"], ["Growth", None, .1, .1]], M=[["USD", "2025A", "2026E", "2027E"], ["Sales", 100, "=B2*(1+In!C2)", "=C2*(1+In!D2)"]], S=[["Growth 2026", "=In!C2"]])
    msg, bad, f, _ = edit({"op": "roll_forward", "periods": 0, "actual": "2026", "actuals": [{"sheet": "M", "cell": "C2", "value": 130}]})
    assert bad or f.get(("In", "C2")) is not None or warned(msg, "S!B1"), f"S!B1 =In!C2 gives 0 now, growth was 30%: {msg}"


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


def test_a_new_segment_a_year_and_an_empty_column_in_one_call():
    book(In=[["Segment", "Growth"], ["Retail", .1], ["Online", .2]], M=[["", 2025, 2026, 2027], ["Retail", 100, "=B2*(1+In!$B$2)", "=C2*(1+In!$B$2)"], ["Online", 50, "=B3*(1+In!$B$3)", "=C3*(1+In!$B$3)"], ["Sales", "=SUM(B2:B3)", "=SUM(C2:C3)", "=SUM(D2:D3)"]],
         S=[["Sales at the end", "=M!D4"], ["Growth a year", "=(M!D4/M!B4)^(1/2)-1"]])
    msg, bad, _, v = edit({"op": "add_like", "like": "Online", "name": "Export", "inputs": [{"sheet": "In", "cell": "B3", "value": .3}, {"sheet": "M", "cell": "B3", "value": 10}]}, ROLL, {"op": "insert_columns", "sheet": "M", "column": "B"})
    end = 100 * 1.1 ** 3 + 50 * 1.2 ** 3 + 10 * 1.3 ** 3
    assert not bad and v["S", "B1"] == pytest.approx(end) and v["S", "B2"] == pytest.approx((end / 160) ** (1 / 3) - 1), msg
