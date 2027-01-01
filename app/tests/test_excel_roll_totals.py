"""Rolling a model whose quarters and years have a total column: in front of their months, behind them, between them, or put in by the roll itself. What is "so
far" holds each period once, the new one goes into its own year, and where that can't be told the reply names the cell. Figures by the app's small calculator."""
from __future__ import annotations

import openpyxl
import pytest
from openpyxl.chart import BarChart, Reference
from openpyxl.utils import column_index_from_string as I
from openpyxl.utils import get_column_letter as L
from openpyxl.workbook.defined_name import DefinedName
from tests.test_excel_edit_breaker_r1 import ROLL, _here, book, edit, words  # noqa: F401 (the fixture shuts LibreOffice off)
from tests.test_excel_roll_years import roll, sheet

H2 = ["Jul-27", "Aug-27", "Sep-27", ("Q3 2027", "=SUM(B2:D2)"), "Oct-27", "Nov-27"]                        # 1, 2, 4, 7, 8, 16; December like November
Q1 = ["Jan-27", "Feb-27", "Mar-27", ("Q1 27", "=SUM(B2:D2)")]                                             # 1, 2, 4, 7; April like March
YEARS = ["Q1 26", "Q2 26", "Q3 26", "Q4 26", ("FY26", "=SUM(B2:E2)"), "Q1 27", "Q2 27", "Q3 27"]          # 15 in 2026, then 16, 32, 64; Q4 27 like Q3


def named(msg, cell):
    plain = ("moved on to the new end", "now end on the new one", "now ends on the new one")
    return any(cell in s and not any(p in s for p in plain) for line in words(msg).split("\n") for s in line.split(";"))


# ------------------------------------------------------------------------------------------------ a total that the roll puts in
@pytest.mark.parametrize("formula, want", [
    ("=SUM(M!F2:G2)", 40), ("=AVERAGE(M!F2:G2)", 40 / 3), ("=COUNT(M!F2:G2)", 3), ("=MAX(M!F2:G2)", 16), ("=SUMPRODUCT(M!F2:G2,M!F2:G2)", 64 + 256 + 256),
    ("=SUM(M!F2:G2)/2", 40 / 3), ("=M!F2+M!G2", 40), ("=SUM(M!F2,M!G2)", 40),
])
def test_the_quarter_so_far_does_not_hold_the_total_that_comes_in(formula, want):
    msg, bad, heads, f, v = roll(H2, [["Quarter so far", formula]])
    assert not bad and heads[-2:] == ["Dec-27", "Q4 2027"], msg
    assert v["S", "B1"] == pytest.approx(want), f"{f['S', 'B1']}: {msg}"


@pytest.mark.parametrize("formula", ["=SUM(M!E2:G2)", "=M!E2+SUM(M!F2:G2)", "=M!E2+M!F2+M!G2", "=SUM(M!E2,M!F2,M!G2)", "=SUM(M!B2:D2)+SUM(M!F2:G2)", "=SUM(M!B2:D2,M!F2:G2)"])
@pytest.mark.parametrize("label", ["Second half to date", "H2 so far", "Half year so far", "النصف الثاني حتى الآن", "2. Halbjahr bisher"])
def test_the_closed_quarter_and_the_months_after_it(label, formula):
    """47, and still 47 when January comes: the half year is over."""
    for n in (1, 2):
        msg, bad, _, f, v = roll(H2, [[label, formula]], n)
        assert bad or v["S", "B1"] == 47 or n == 2 and named(msg, "S!B1"), f"{f['S', 'B1']} after {n}: {msg}"


@pytest.mark.parametrize("label, formula, want", [
    ("2027 so far", "=SUM(M!G2:I2)", 176), ("Year to date", "=AVERAGE(M!G2:I2)", 44), ("This year against the last one", "=SUM(M!G2:I2)/M!F2", 176 / 15),
    ("Two years so far", "=SUM(M!F2:I2)", 191), ("Since Q1 2026", "=SUM(M!B2:E2)+SUM(M!G2:I2)", 191), ("Full year, the latest", "=M!F2", 176),
])
def test_a_year_that_is_full_now(label, formula, want):
    msg, bad, heads, f, v = roll(YEARS, [[label, formula]])
    assert not bad and heads[-2:] == ["Q4 27", "FY27"], msg
    assert v["S", "B1"] == pytest.approx(want), f"{label}: {f['S', 'B1']}: {msg}"


def test_the_last_full_year_in_a_cell_of_its_own():
    msg, _, _, f, v = roll(YEARS, [["2027 so far", "=SUM(M!G2:I2)"], ["Last year", "=M!F2"], ["Times last year", "=B1/B2"]])
    assert v["S", "B3"] == pytest.approx(176 / 15) and named(msg, "S!B2"), f"{f['S', 'B2']}: {msg}"


def test_a_sum_over_periods_and_totals_is_named():
    msg, _, _, f, _ = roll(YEARS, [["Sales without the total", "=SUM(M!B2:I2)-M!F2"]])
    assert named(msg, "S!B1"), f"{f['S', 'B1']}: {msg}"


@pytest.mark.parametrize("label, formula, want, n", [
    ("Quarter so far", "=SUM(M!F2:F2)", 16, 1), ("Quarter so far", "=SUM(M!F2:F2)", 24, 2), ("This quarter", "=M!F2", 16, 1), ("Latest month", "=M!F2", 8, 2),
    ("Since October", "=SUM(M!B2:D2)+SUM(M!F2:F2)", 31, 2), ("Quartal bisher", "=SUM(M!F2:F2)", 16, 1), ("الربع حتى تاريخه", "=SUM(M!F2:F2)", 16, 1),
])
def test_the_first_month_of_a_quarter(label, formula, want, n):
    msg, bad, _, f, v = roll(["Oct-27", "Nov-27", "Dec-27", ("Q4 2027", "=SUM(B2:D2)"), "Jan-28"], [[label, formula]], n)
    assert not bad and v["S", "B1"] == want, f"{f['S', 'B1']}: {msg}"


@pytest.mark.parametrize("title", ["Sales this quarter", None])
def test_a_chart_and_a_name_by_month(title):
    book(M=sheet(H2), S=[["Quarter", "=SUM(quarter_sales)"]])
    wb = openpyxl.load_workbook("b.xlsx")
    m, c = wb["M"], BarChart()
    c.add_data(Reference(m, min_col=6, max_col=7, min_row=2), from_rows=True, titles_from_data=False)
    c.set_categories(Reference(m, min_col=6, max_col=7, min_row=1))
    c.title = title
    wb["S"].add_chart(c, "E5")
    wb.defined_names["quarter_sales"] = DefinedName("quarter_sales", attr_text="M!$F$2:$G$2")
    wb.save("b.xlsx")
    msg, bad, _, v = edit(ROLL)
    s = openpyxl.load_workbook("b.xlsx")["S"]._charts[0].series[0]
    assert not bad and v["S", "B1"] == 40, msg
    assert s.val.numRef.f.replace("'", "") == "M!$F$2:$H$2" and (s.cat.numRef or s.cat.strRef).f.replace("'", "") == "M!$F$1:$H$1", s.val.numRef.f


# ------------------------------------------------------------------------------------------------ a total stands behind the last month already
@pytest.mark.parametrize("label, formula, one, three", [
    ("2027 so far", "=SUM(M!B2:D2)", 11, 19), ("Year to date", "=M!E2", 11, 19), ("Total", "=SUM(M!B2:D2)", 11, 19), ("Q1 2027", "=SUM(M!B2:D2)", 7, 7), ("Q1", "=M!E2", 7, 7),
    ("Latest quarter", "=M!E2", 7, 12), ("Latest month", "=M!D2", 4, 4), ("Jahr bisher", "=M!E2", 11, 19), ("السنة حتى الآن", "=SUM(M!B2:D2)", 11, 19),
])
def test_the_month_after_a_closed_quarter(label, formula, one, three):
    for n, want in ((1, one), (3, three)):
        msg, bad, _, f, v = roll(Q1, [[label, formula]], n)
        assert not bad and v["S", "B1"] == want, f"{label} after {n}: {f['S', 'B1']}: {msg}"


@pytest.mark.parametrize("label, formula", [("Average month this year", "=AVERAGE(M!B2:D2)"), ("Best month", "=MAX(M!B2:D2)"), ("Sales now", "=M!E2"), ("Last three months", "=SUM(M!B2:D2)")])
def test_what_cannot_take_the_new_month_in_is_named(label, formula):
    msg, _, _, f, _ = roll(Q1, [[label, formula]])
    assert f["S", "B1"] == formula and named(msg, "S!B1"), f"{f['S', 'B1']}: {msg}"


def test_a_chart_that_cannot_take_the_new_month_in_is_named():
    book(M=sheet(Q1), S=[["Note"]])
    wb = openpyxl.load_workbook("b.xlsx")
    c = BarChart()
    c.add_data(Reference(wb["M"], min_col=2, max_col=4, min_row=2), from_rows=True, titles_from_data=False)
    c.title = "Sales by month"
    wb["S"].add_chart(c, "E5")
    wb.save("b.xlsx")
    assert "'Sales by month'" in words(edit(ROLL)[0])


@pytest.mark.parametrize("total", ["=SUM(B2:D2)", "=E2"])
@pytest.mark.parametrize("head", ["FY27", 2027, "YTD", "2027 to date"])
def test_a_year_so_far_behind_the_closed_quarter(head, total):
    for n, want in ((1, 11), (3, 19)):
        msg, bad, heads, f, v = roll([*Q1, (head, total)], n=n)
        at = L(heads.index(head) + 2)
        assert not bad and v["M", f"{at}2"] == want, f"{head} after {n}: {f['M', at + '2']}: {msg}"


def test_cash_in_a_year_so_far_is_that_of_the_last_month():
    rows = [["Cash", 10, "=B3+C2", "=C3+D2", "=D3", "=E3"], ["Price", 5, 6, 7, "=AVERAGE(B4:D4)", "=AVERAGE(B4:D4)"]]
    msg, _, heads, f, v = roll([*Q1, ("FY27", "=E2")], [["Cash, year to date", "=M!E3"]], rows=rows)
    assert heads[-1] == "FY27" and v["M", "G3"] == v["S", "B1"] == 20 and v["M", "G2"] == 11, f"{f['M', 'G3']}, {f['S', 'B1']}: {msg}"
    assert named(msg, "M!G4"), msg
