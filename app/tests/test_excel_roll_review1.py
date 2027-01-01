"""What the first review found of roll_forward on right workbooks: totals over the year so far, one answer for one end, numbers that count the periods, rows that
number the periods before their dates. Results are compared with plain Python."""
import openpyxl
import pytest

from tests import audit_books as AB
from tests.edit_books import edit, formulas, names_cell, refused, shown
from tests.test_excel_roll import ROLL, near, saved
from tests.test_excel_roll_more import small

GROW = [100 * 1.1 ** k for k in range(12)]


def plan(heads: list, kinds: str):
    """Orders and wages under the headings. kinds: "." a period, otherwise the columns that are added up: {5: "B:E"}."""
    from openpyxl.utils import get_column_letter as L
    rows, last = [["Workshop"], [], ["", *heads], ["Orders"], ["Wages"], ["Left"]], None
    for k, h in enumerate(heads):
        c = L(k + 2)
        for r, first in ((4, 100), (5, -40)):
            f = kinds.get(k)
            rows[r - 1].append("=" + f.replace("#", str(r)) if f else f"={last}{r}*1.1" if last else first)
        rows[5].append(f"={c}4+{c}5")
        last = last if k in kinds else c
    return AB.book(Plan=rows)


# ---------------------------------------------------------------- totals that run
@pytest.mark.parametrize("head", ["2027 to date", "FY 2027"])
def test_the_year_so_far_takes_the_new_quarter_and_keeps_its_start(tmp_path, head):
    p = saved(tmp_path, plan(["Q1 2026", "Q2 2026", "Q3 2026", "Q4 2026", "FY 2026", "Q1 2027", "Q2 2027", head], {4: "SUM(B#:E#)", 7: "SUM(G#:H#)"}))
    msg = edit(p, ROLL)
    f = formulas(p)
    assert f["Plan", "I3"] == "Q3 2027" and f["Plan", "J3"] == head and f["Plan", "J4"] == "=SUM(G4:I4)" and f["Plan", "F4"] == "=SUM(B4:E4)"
    assert near(shown(p, "Plan", "J4"), sum(GROW[4:7])), msg
    edit(p, ROLL)                                                                                          # the fourth quarter: the year is full
    f = formulas(p)
    assert f["Plan", "J3"] == "Q4 2027" and f["Plan", "K4"] == "=SUM(G4:J4)" and [v for (s, c), v in f.items() if c.endswith("3") and "2027" in str(v)].count(head) == 1


@pytest.mark.parametrize("months", [1, 2])
def test_the_quarter_so_far_is_no_second_total(tmp_path, months):
    heads = ["Jul 2027", "Aug 2027", "Sep 2027", "Q3 2027", "Oct 2027", "Nov 2027"][:4 + months]
    end = "FG"[months - 1]
    wb = plan([*heads, "Q4 so far", "Half year so far"], {3: "SUM(B#:D#)", 4 + months: f"SUM(F#:{end}#)", 5 + months: f"E#+{'GH'[months - 1]}#"})
    p = saved(tmp_path, wb)
    msg = edit(p, ROLL)
    f = formulas(p)
    run, half = "HI"[months - 1], "IJ"[months - 1]
    assert [f["Plan", f"{c}3"] for c in f"{run}{half}"] == ["Q4 so far", "Half year so far"] and not any(v == "Q4 2027" for v in f.values()), msg
    assert near(shown(p, "Plan", f"{run}4"), sum(GROW[3:4 + months])) and near(shown(p, "Plan", f"{half}4"), sum(GROW[:4 + months]))


# ---------------------------------------------------------------- one end for one answer
def test_numbers_as_headings_with_words_in_their_format_say_what_is_a_forecast(tmp_path):
    wb = AB.book(M=[["Line", *range(2023, 2031)], ["Cash flow", 50, *[f"={c}2*1.1" for c in "BCDEFGH"]]],
                 S=[["Value at the end", "=M!I2*1.02/0.06/1.08^5"], ["Cash flow 2030E", "=M!I2"], ["Total", "=SUM(M!E2:I2)"]])
    for c in wb["M"][1][1:]:
        c.number_format = '0"A"' if c.value < 2026 else '0"E"'
    p = saved(tmp_path, wb)
    msg = edit(p, ROLL)
    f = formulas(p)
    assert f["S", "B1"] == "=M!J2*1.02/0.06/1.08^6" and openpyxl.load_workbook(p)["M"]["J1"].number_format == '0"E"' and "2031E" in msg


def test_the_years_until_the_sale_go_on_with_it(tmp_path):
    """=B1/B2 to the power of one over a typed 3: the money comes a year later, so the typed 3 is 4."""
    s = [["Sales at exit", "=M!E2"], ["Sales at entry", "=M!B2"], ["Holding period, years", 3], ["Growth a year", "=(B1/B2)^(1/B3)-1"]]
    p = saved(tmp_path, small(s, 4))
    msg = edit(p, ROLL)
    assert formulas(p)["S", "B3"] == 4 and near(shown(p, "S", "B4"), .1) and names_cell(msg, "S", "B3")


def test_a_name_that_says_the_period_goes_along_or_the_roll_is_refused(tmp_path):
    flow = [("PV of sales 2025-2028", "=SUM(M!B2:E2)"), ("Value after that", "=M!E2*10"), ("Value", "=B1+B2")]
    p = saved(tmp_path, small(flow, 4))
    edit(p, ROLL)
    f = formulas(p)
    assert (f["S", "A1"], f["S", "B1"], f["S", "B2"]) == ("PV of sales 2025-2029", "=SUM(M!B2:F2)", "=M!F2*10")
    wb = small([["", "Exit 2028", "At the end"], ["Sales", "=M!E2", "=M!E3"], ["Both", "=B2-C2"]], 4)
    msg = refused(saved(tmp_path, wb, "c.xlsx"), ROLL)
    assert "named after 2028" in msg and names_cell(msg, "S", "B2")


def test_a_share_of_one_year_in_all_of_them_is_no_mix(tmp_path):
    p = saved(tmp_path, small([("Sales 2028", "=M!E2"), ("All sales", "=SUM(M!B2:E2)"), ("Share", "=B1/B2")], 4))
    edit(p, ROLL)
    f = formulas(p)
    assert f["S", "B1"] == "=M!E2" and f["S", "A1"] == "Sales 2028" and f["S", "B2"] == "=SUM(M!B2:F2)"


# ---------------------------------------------------------------- what stands a period before the end
def test_two_years_growth_stays_two_years(tmp_path):
    p = saved(tmp_path, small([("Two-year growth", "=M!E2/M!C2-1"), ("Since 2026", "=M!E2/M!C2-1"), ("All of it", "=M!E2/M!B2-1")], 4))
    edit(p, ROLL)
    f = formulas(p)
    assert (f["S", "B1"], f["S", "B2"], f["S", "B3"]) == ("=M!F2/M!D2-1", "=M!F2/M!C2-1", "=M!F2/M!B2-1")


def test_the_first_year_of_the_forecast_keeps_the_last_actual_beside_it(tmp_path):
    heads = ["2024A", "2025A", "2026E"]
    p = saved(tmp_path, small([("Plan year", "=M!D2"), ("Base year", "=M!C2")], 3, heads))
    msg = edit(p, ROLL)
    assert formulas(p)["S", "B2"] == "=M!C2" and names_cell(msg, "S", "B2") and "2025A" in msg


def test_a_list_with_a_line_for_every_period_doesnt_lose_the_last_one(tmp_path):
    p = saved(tmp_path, small([(f"Year {k}", f"=M!{c}2") for k, c in enumerate("BCDE", 1)], 4))
    msg = edit(p, ROLL)
    assert [formulas(p)["S", f"B{k}"] for k in range(1, 5)] == ["=M!B2", "=M!C2", "=M!D2", "=M!E2"] and names_cell(msg, "S", "B4")


# ---------------------------------------------------------------- numbers that count the periods
@pytest.mark.parametrize("f,new", [("=B1/4", "=B1/5"), ("=B1*12/4", "=B1*12/5"), ("=B1/40", "=B1/40"), ("=B1/4.5", "=B1/4.5")])
def test_a_total_shared_out_among_the_periods_is_shared_among_one_more(tmp_path, f, new):
    p = saved(tmp_path, small([("All sales", "=SUM(M!B2:E2)"), ("A year", f)], 4))
    edit(p, ROLL)
    assert formulas(p)["S", "B2"] == new


@pytest.mark.parametrize("f", ["=B1*0.25", "=M!E2/POWER(1.1,4)", "=PV(0.1,4,0,-M!E2)", "=M!E2/1.1^3.5"])
def test_a_typed_number_that_may_count_the_periods_is_named_and_left(tmp_path, f):
    p = saved(tmp_path, small([("All sales", "=SUM(M!B2:E2)"), ("Answer", f)], 4))
    msg = edit(p, ROLL)
    part = msg.partition("may count the periods")[2].partition("\n")[0]
    assert names_cell(part, "S", "B2") and formulas(p)["S", "B2"] == f.replace("E2", "F2")


@pytest.mark.parametrize("f", ["=B1*2", "=B1/1000", "=B1*0.2", "=B1+4", "=ROUND(B1,2)", "=M!E2*(1+0.04)"])
def test_other_typed_numbers_are_not_mentioned(tmp_path, f):
    p = saved(tmp_path, small([("All sales", "=SUM(M!B2:E2)"), ("Answer", f)], 4))
    assert "may count the periods" not in edit(p, ROLL)


def test_the_reply_says_over_how_many_periods_a_range_goes_now(tmp_path):
    p = saved(tmp_path, small([("Sales, all years", "=SUM(M!B2:E2)")], 4))
    assert "over 5 periods instead of 4: S!B1 (Sales, all years)" in edit(p, ROLL)


# ---------------------------------------------------------------- rows
def loan(tail=()):
    rows = [["Loan plan"], [], ["No", "Month end", "Opening", "Paid back", "Closing"], [1, "=DATE(2027,1,31)", 6000, 500, "=C4-D4"]]
    rows += [[f"=A{r - 1}+1", f"=EOMONTH(B{r - 1},1)", f"=E{r - 1}", 500, f"=C{r}-D{r}"] for r in range(5, 10)]
    wb = AB.book(Loan=[*rows, *tail])
    for r in range(4, 10):
        wb["Loan"][f"B{r}"].number_format = "mmm yyyy"
    return wb


@pytest.mark.parametrize("tail,cell,want", [
    ([], None, None),
    ([["Total", None, None, "=SUM(D4:D9)"]], "D11", "=SUM(D4:D10)"),
    ([["Total", None, None, "=SUM(D4:D9)"], ["Check", None, None, None, "=ROUND(6000-SUM(D4:D9)-E9,2)"]], "E12", "=ROUND(6000-SUM(D4:D10)-E10,2)"),
])
def test_a_loan_with_numbered_lines_gets_the_next_one(tmp_path, tail, cell, want):
    p = saved(tmp_path, loan(tail))
    msg = edit(p, ROLL)
    f = formulas(p)
    assert f["Loan", "A10"] == "=A9+1" and f["Loan", "C10"] == "=E9" and f["Loan", "E10"] == "=C10-D10", msg
    assert cell is None or f["Loan", cell] == want


def test_a_typed_figure_of_the_last_year_stays_in_its_year_beside_noughts(tmp_path):
    wb = AB.book(M=[["Line", 2025, 2026, 2027, 2028], ["Sales", 10, "=B2*1.1", "=C2*1.1", "=D2*1.1"], ["Sold", 0, 0, 0, 1], ["One-off cost", 0, 0, 0, -75]])
    p = saved(tmp_path, wb)
    msg = edit(p, ROLL)
    f = formulas(p)
    assert [f["M", f"{c}3"] for c in "BCDEF"] == [0, 0, 0, 0, 1] and [f["M", f"{c}4"] for c in "EF"] == [-75, 0] and names_cell(msg, "M", "E4"), msg


def test_growth_that_only_the_second_of_two_years_has_goes_on(tmp_path):
    p = saved(tmp_path, AB.book(M=[["Line", 2025, 2026], ["Sales", 100, 110], ["Growth", None, "=C2/B2-1"]]))
    edit(p, ROLL)
    assert formulas(p)["M", "D3"] == "=D2/C2-1" and formulas(p)["M", "C3"] == "=C2/B2-1"


# ---------------------------------------------------------------- actual figures
def act(*rows, heads=("2024A", "2025A", "2026E", "2027E", "2028E"), **more):
    return AB.book(M=[["EGP m", *heads], *rows], **more)


GIVEN = {"op": "roll_forward", "periods": 0, "actual": "2026E"}


@pytest.mark.parametrize("above", [True, False])
def test_rows_take_the_actual_formula_whichever_stands_on_top(tmp_path, above):
    s, g = (3, 2) if above else (2, 3)
    sales = ["Sales", 90, 100, *[f"={p}{s}*(1+{c}{g})" for p, c in ("CD", "DE", "EF")]]
    growth = ["Growth", None, f"=C{s}/B{s}-1", .1, .08, .07]
    p = saved(tmp_path, act(*([growth, sales] if above else [sales, growth])))
    msg = edit(p, {**GIVEN, "actuals": [{"cell": f"D{s}", "value": 115}]})
    f = formulas(p)
    assert f["M", f"D{s}"] == 115 and f["M", f"D{g}"] == f"=D{s}/C{s}-1" and f["M", f"E{g}"] == .08 and "still hold the forecast" not in msg


def test_a_margin_that_was_carried_on_is_worked_out_and_what_follows_is_said(tmp_path):
    rows = [["Sales", 90, 100, 110, 120, 130], ["Costs", -60, -65, "=-D2*(1-D5)", "=-E2*(1-E5)", "=-F2*(1-F5)"], ["Profit", *[f"={c}2+{c}3" for c in "BCDEF"]],
            ["Margin", "=B4/B2", "=C4/C2", "=C5", "=D5", "=E5"]]
    p = saved(tmp_path, act(*rows))
    msg = edit(p, {**GIVEN, "actuals": [{"cell": "D2", "value": 120}, {"cell": "D3", "value": -84}]})
    f = formulas(p)
    assert f["M", "D5"] == "=D4/D2" and f["M", "E5"] == "=D5" and near(shown(p, "M", "E5"), .3)
    part = next(x for x in msg.split(";") if "read on from it" in x)
    assert names_cell(part, "M", "D5") and "E5" in part


def test_a_driver_the_actual_years_dont_have_is_emptied_and_one_still_read_stays(tmp_path):
    rows = [["Sales", 90, 100, "=C2*(1+D3)", "=D2*(1+E3)", "=E2*(1+F3)"], ["Growth", None, None, .1, .08, .07], ["Price rise", None, None, .02, .02, .02], ["Highest", None, None, None, None, "=MAX(D4:F4)"]]
    p = saved(tmp_path, act(*rows))
    msg = edit(p, {**GIVEN, "actuals": [{"cell": "D2", "value": 115}]})
    f = formulas(p)
    assert ("M", "D3") not in f and f["M", "D4"] == .02 and f["M", "E3"] == .08
    assert names_cell(msg.partition("emptied")[2].partition(";")[0], "M", "D3") and names_cell(msg.partition("still hold the forecast")[2], "M", "D4")


def test_no_figure_no_actual(tmp_path):
    rows = [["Sales", 90, 100, "=C2*1.1", "=D2*1.1", "=E2*1.1"], ["Costs", 50, 60, "=C3*1.1", "=D3*1.1", "=E3*1.1"], ["Profit", *[f"={c}2-{c}3" for c in "BCDEF"]]]
    p = saved(tmp_path, act(*rows))
    assert "no figure is given for 2026" in refused(p, GIVEN)
    assert "work themselves out" in refused(p, {**GIVEN, "actuals": [{"cell": "D4", "value": 40}]})


def test_a_forecast_left_between_actual_years_is_said_and_so_is_an_input_nothing_reads(tmp_path):
    rows = [["Sales", 90, 100, "=C2*(1+In!B2)", "=D2*(1+In!B3)", "=E2*(1+In!B4)"]]
    p = saved(tmp_path, act(*rows, In=[["Input", "Value"], ["Growth 2026", .1], ["Growth 2027", .08], ["Growth 2028", .07]]))
    msg = edit(p, {**GIVEN, "actual": "2027E", "actuals": [{"cell": "E2", "value": 130}]})
    assert "2026E is still a forecast" in msg
    assert names_cell(msg.partition("nothing reads this any more")[2].partition(";")[0].partition("\n")[0], "In", "B3") and formulas(p)["In", "B3"] == .08
