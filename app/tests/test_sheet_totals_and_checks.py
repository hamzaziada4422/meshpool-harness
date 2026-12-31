"""What sheet.py writes by itself is right: the room of a check fits the figures that it compares, a total adds only what can be added, and a column is
wide enough for what its formulas give (31 Dec 2026: 10.5% and 11.4% "agreed", a total row showed the year 2153 under the dates)."""
import datetime as dt

import pytest
from openpyxl import load_workbook

import build_desk as D
from engines.forge.common import find_soffice
from test_sheet_sources import K

needs_office = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")


def _checks(tmp_path, a, b, fmt, other=None):
    """The words of a check that compares two worked-out cells of these formats."""
    book = K.Book()
    s = book.sheet("Plan", "Plan")
    x = s.inputs([("One", a, fmt, "Report"), ("Two", b, other or fmt, "Report")])
    book.sheet("Checks", "Checks").checks([("They agree", "=" + x["One"], "=" + x["Two"])])
    book.save(tmp_path / "c.xlsx")
    ws = D.worked(tmp_path / "c.xlsx")["Checks"]
    row = D.find(ws, "They agree", exact=True).row
    return ws.cell(row, 5).value, ws.cell(row, 2).number_format


@needs_office
@pytest.mark.parametrize("a, b, fmt, says", [
    (0.105, 0.114, "0.0%", "check"), (0.105, 0.109, "0.0%", "check"), (0.105, 0.105, "0.0%", "ok"), (0.105, 0.10496, "0.0%", "ok"), (0.105, 0.10512, "0.00%", "ok"),
    (1200, 1200.004, "#,##0", "ok"), (0.4, 0.404, "#,##0.0", "ok"), (1200, 1200.02, "#,##0.00", "check"), (0.0312, 0.0361, "0.0000", "check"), (0.0312, 0.03121, "0.0000", "ok"),
    (12.345, 12.347, "#,##0.000", "ok")])
def test_a_check_leaves_a_rate_no_more_room_than_a_rate_needs(a, b, fmt, says, tmp_path):
    got, shown = _checks(tmp_path, a, b, fmt)
    assert got == says and ("%" in shown) == ("%" in fmt), (got, shown)


@needs_office
def test_checks_of_amounts_keep_their_cent(tmp_path):
    """A share of an amount is an amount, and nothing is known of a side that is typed as 0."""
    book = K.Book()
    x = book.sheet("Plan", "Plan").inputs([("Sales", 1000.004, "#,##0", "Report"), ("Tax", 0.2, "0%", "Law"), ("Paid", 200, "#,##0", "Bank")])
    book.sheet("Checks", "Checks").checks([("Tax is paid", f"={x['Sales']}*{x['Tax']}", "=" + x["Paid"]), ("Nothing is left", f"={x['Sales']}*{x['Tax']}-{x['Paid']}", 0),
                                           ("A thousandth of a rate", f"={x['Tax']}*1000", 200.004)])
    book.save(tmp_path / "c.xlsx")
    ws = D.worked(tmp_path / "c.xlsx")["Checks"]
    assert [ws.cell(r, 5).value for r in range(D.find(ws, "All checks", exact=True).row, ws.max_row + 1) if ws.cell(r, 1).value] == ["ok"] * 4


ROWS = [[dt.date(2027, 1, 5), 100, '=IF([Amount]>150,"open","shut")', "=[Start]+30", "=[Due]-[Start]", "=[State]", '=IF([Amount]>150,[Amount],"")', '="No. "&[Amount]'],
        [dt.date(2027, 2, 5), 200, '=IF([Amount]>150,"open","shut")', "=[Start]+30", "=[Due]-[Start]", "=[State]", '=IF([Amount]>150,[Amount],"")', '="No. "&[Amount]']]


@needs_office
def test_a_total_adds_only_what_can_be_added(tmp_path):
    b = K.Book()
    b.sheet("List", "List").table(["Name", "Start", "Amount", "State", "Due", "Days", "Again", "Large", "Label"], [["A", *ROWS[0]], ["B", *ROWS[1]]], total="Total")
    assert not b.save(tmp_path / "t.xlsx")
    ws = D.worked(tmp_path / "t.xlsx")["List"]
    head, last = D.find(ws, "Name", exact=True).row, D.find(ws, "Total", exact=True).row
    assert ws.cell(head + 1, 5).is_date and "y" not in ws.cell(head + 1, 6).number_format           # a day and 30 more is a day
    got = {ws.cell(head, c).value: ws.cell(last, c).value for c in range(2, 10)}
    assert got == {"Start": None, "Amount": 300, "State": None, "Due": None, "Days": 60, "Again": None, "Large": 200, "Label": None}


@needs_office
def test_a_rate_against_a_typed_one(tmp_path):
    book = K.Book()
    x = book.sheet("Plan", "Plan").inputs([("Return", 0.109, "0.0%", "Report"), ("Rest", 0.891, "0.0%", "Report")])
    book.sheet("Checks", "Checks").checks([("As agreed", "=" + x["Return"], 0.1), ("Shares add up", f"={x['Return']}+{x['Rest']}", 1)])
    book.save(tmp_path / "c.xlsx")
    ws = D.worked(tmp_path / "c.xlsx")["Checks"]
    assert [ws.cell(D.find(ws, n, exact=True).row, 5).value for n in ("As agreed", "Shares add up")] == ["check", "ok"]


def test_a_long_schedule_is_measured_in_a_moment(tmp_path):
    """A balance that is carried over 6,000 rows, read from a sheet before it."""
    import time
    b = K.Book()
    front = b.sheet("Front", "Front")
    front.table(["Line", "Amount"], [["End", "=Loan!C6003"]])
    b.sheet("Loan", "Loan").table(["Month", "Paid", "Balance"], [[k, 100, "=B4*9" if not k else f"=C{k + 3}-[Paid]+C{k + 3}*0.01"] for k in range(6000)], total="Total")
    t = time.time()
    b.save(tmp_path / "l.xlsx")
    assert time.time() - t < 20 and _width(load_workbook(tmp_path / "l.xlsx")["Loan"], "C") <= 16


def test_sums_of_formulas_stay(tmp_path):
    b = K.Book()
    s = b.sheet("List", "List")
    s.table(["Name", "Milk", "Net"], [["A", '=SUMIF(A1:A2,"Milk",B1:B2)', "=[Milk]*0.8"], ["B", '=IF(A1="open",5,6)', "=MAX([Milk],3)"]], total="Total")
    b.save(tmp_path / "t.xlsx")
    ws = load_workbook(tmp_path / "t.xlsx")["List"]
    last = D.find(ws, "Total", exact=True).row
    assert all(str(ws.cell(last, c).value).startswith("=SUM(") for c in (2, 3))


def test_figures_with_a_word_among_them_are_named_when_they_get_no_total(tmp_path):
    b = K.Book()
    b.sheet("List", "List").table(["Name", "2027", "Note"], [["A", 100, "x"], ["B", "n/a", "y"], ["C", 200, 3]], total="Total")
    said = "\n".join(b.save(tmp_path / "t.xlsx"))
    assert '"2027"' in said and "n/a" in said and "total" in said and "Note" not in said, said


def _width(ws, col):
    return ws.column_dimensions[col].width


def test_a_column_is_as_wide_as_what_its_formulas_give(tmp_path, capsys):
    b = K.Book()
    s = b.sheet("Plan", "Plan")
    x = s.inputs([("Plant", 412_345_678_901, "#,##0", "Order"), ("Land", 398_345_678_901, "#,##0", "Order")])
    b.sheet("Sums", "Sums").table(["Line", "Amount", "State"], [["Both", f"={x['Plant']}+{x['Land']}", '=IF([Amount]>0,"open and running, not yet closed","shut")']])
    c = b.sheet("Checks", "Checks")
    c.checks([("The plant", "=" + x["Plant"], "=" + x["Plant"] + "+0")])
    late = b.sheet("Late", "Late").table(["Line", "Amount"], [["A", None]])
    b.wb["Late"].cell(late.first, 2, 123_456_789_012).number_format = "#,##0"
    b.save(tmp_path / "w.xlsx")
    wb = load_workbook(tmp_path / "w.xlsx")
    assert _width(wb["Sums"], "B") >= len("810,691,357,802") + 1 and _width(wb["Checks"], "B") >= len("412,345,678,901.00") + 1 and _width(wb["Late"], "B") >= len("123,456,789,012") + 1
    ws = wb["Sums"]
    assert _width(ws, "C") * (ws.row_dimensions[D.find(ws, "Both", exact=True).row].height // 15) >= len("open and running, not yet closed")
    out = capsys.readouterr().out
    assert "Every column shows its text" not in out and "recalculate" in out, "what formulas give isn't known before a recalculation"


def test_ordinary_columns_do_not_grow(tmp_path):
    b = K.Book()
    x = b.sheet("Plan", "Plan").inputs([("Rent", 1200, "#,##0", "Lease")])
    b.sheet("Sums", "Sums").table(["Line", "Amount"], [["Year", f"={x['Rent']}*12"]])
    b.save(tmp_path / "w.xlsx")
    assert _width(load_workbook(tmp_path / "w.xlsx")["Sums"], "B") <= 13
