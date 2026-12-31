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


# ----------------------------------------------------------------------------------- what a total row may add, as the table itself tells
def _total(tmp_path, capsys, head, rows, total="Total", **kw):
    """({column: the formula under it}, what save() printed, what it returned)."""
    b = K.Book(small=True)
    t = b.sheet("List", "List").table(head, rows, total=total, **kw)
    capsys.readouterr()
    faults = b.save(tmp_path / "t.xlsx")
    ws = load_workbook(tmp_path / "t.xlsx")["List"]
    return {h: ws.cell(t.last + 1, c).value for c, h in enumerate(head, 1) if c > 1}, capsys.readouterr().out, faults


SALES = "=[Litres]*[Price per litre]"
LEFT = [
    (["Product", "Year", "Month no.", "Litres", "Price per litre", "Sales"], [["A", 2027, 1, 100, 2.5, SALES], ["B", 2028, 2, 50, 4.0, SALES]], ["Litres", "Sales"]),
    (["Product", "Litres", "Price per litre", "Sales"], [["A", 100, 2.5, 250], ["B", 50, 4, 200]], ["Litres", "Sales"]),
    (["Job", "Hours", "Rate per hour", "Pay"], [["A", 2.5, 80, "=B4*C4"], ["B", 7, 95, "=B5*C5"]], ["Hours", "Pay"]),
    (["Item", "Units", "Unit price", "Discount", "Net"], [["A", 3, 80, 0.1, "=[Units]*[Unit price]*(1-[Discount])"], ["B", 7, 95, 0, "=[Units]*[Unit price]*(1-[Discount])"]], ["Units", "Net"]),
    (["Item", "Number", "Tariff", "Amount"], [["A", 3, 80, "=[Number]*[Tariff]"], ["B", 7, 95, "=[Number]*[Tariff]"]], ["Amount"]),       # which one is the price can't be told
    (["Loan", "Ends", "Owed"], [["A", 2029, 500], ["B", "=B4+1", 700]], ["Owed"]),
    (["Step", "No.", "Month", "Paid"], [["A", 10234, 11, 5], ["B", 10235, 12, 7], ["C", 10236, 1, 9]], ["Paid"]),
    (["Shop", "Litres", "Sales", "Price per litre"], [["A", 100, 250, "=[Sales]/[Litres]"], ["B", 50, 200, "=[Sales]/[Litres]"]], ["Litres", "Sales"]),
    (["Line", "2026", "2027", "More"], [["A", 100, 250, "=[2027]/[2026]-1"], ["B", 50, 200, "=[2027]/[2026]-1"]], ["2026", "2027"]),
    (["Bill", "Due in", "Owed"], [["A", "=YEAR(D4)", 250], ["B", "=YEAR(D5)", 200]], ["Owed"]),
]


@pytest.mark.parametrize("head, rows, adds", LEFT, ids=[h[0] + ", " + h[-1] + str(k) for k, (h, *_) in enumerate(LEFT)])
def test_years_running_numbers_and_prices_are_left_out_of_the_total_and_named(head, rows, adds, tmp_path, capsys):
    """Years 2027 and 2028 gave 4055, the months 1 and 2 gave 3, prices of 2.5 and 4.0 gave 6.5 (31 Dec 2026)."""
    got, said, faults = _total(tmp_path, capsys, head, rows, formats={"Discount": "0%"} if "Discount" in head else None)
    assert [h for h, v in got.items() if v] == adds and faults == []
    line = next(x for x in said.splitlines() if "leaves out" in x)
    assert all(f'"{h}" (' in line for h in head[1:] if h not in adds) and not any(f'"{h}" (' in line for h in adds), line


ADDED = [
    (["Line", "2026", "2027"], [["Rent", 2000, 2010], ["Wages", 1930, 1990]]),                                   # amounts that could be years, under years
    (["Line", "Amount"], [["Rent", 2005], ["Wages", 1930]]),                                                    # the only figures there are
    (["Line", "Litres", "Paid"], [["Rent", 1950, 9000], ["Wages", 2000, 8000]]),
    (["Shop", "People", "Pay"], [["A", 2, 90], ["B", 1, 60], ["C", 1, 50]]),
    (["Shop", "People", "Pay"], [["A", 4, 90], ["B", 2, 60]]),
    (["Shop", "Sales", "Costs", "Profit"], [["A", 90, 40, "=[Sales]-[Costs]"], ["B", 60, 20, "=[Sales]-[Costs]"]]),
    (["Shop", "Net", "Tax"], [["A", 90, "=[Net]*0.14"], ["B", 60, "=[Net]*0.14"]]),
    (["Shop", "Rent a month", "Rent a year"], [["A", 90, "=[Rent a month]*12"], ["B", 60, "=[Rent a month]*12"]]),
]


@pytest.mark.parametrize("head, rows", ADDED, ids=[", ".join(h) + str(k) for k, (h, _) in enumerate(ADDED)])
def test_amounts_are_added_as_before_and_nothing_is_said(head, rows, tmp_path, capsys):
    got, said, faults = _total(tmp_path, capsys, head, rows)
    assert all(got.values()) and faults == [] and "leaves out" not in said and ("look like" in said) == (head == ["Line", "Amount"]), said


def test_the_script_can_say_itself_what_is_added(tmp_path, capsys):
    head, rows, _ = LEFT[0]
    got, said, faults = _total(tmp_path, capsys, head, rows, total=("Total", "Year", "Sales"))
    assert [h for h, v in got.items() if v] == ["Year", "Sales"] and "leaves out" not in said and faults == []
    got, said, _ = _total(tmp_path, capsys, ["Month", "Share"], [["Jan", 0.4], ["Feb", 0.6]], total=["Year", "Share"], formats={"Share": "0.0%"})
    assert got == {"Share": "=SUM(B4:B5)"} and "leaves out" not in said
    got, said, _ = _total(tmp_path, capsys, ["Lot", "Year", "Sales"], [["A", 2027, 5], ["B", 2029, 6]], formats={"Year": "#,##0"})
    assert all(got.values()) and "leaves out" not in said, "a thousands separator makes it an amount"
    with pytest.raises(KeyError, match="Sale"):
        _total(tmp_path, capsys, head, rows, total=("Total", "Sale"))


def test_a_share_column_without_a_total_is_named(tmp_path, capsys):
    got, said, _ = _total(tmp_path, capsys, ["Month", "Share"], [["Jan", 0.4], ["Feb", 0.6]], formats={"Share": "0.0%"})
    assert got == {"Share": None} and '"Share" (shares)' in said and 'total=("Total", "Share")' in said, said


def test_a_cost_over_years_is_still_added_and_asked_about(tmp_path, capsys):
    """Cost over life is an amount, sales over people is not, and the table doesn't tell which it is."""
    got, said, faults = _total(tmp_path, capsys, ["Asset", "Cost", "Life", "Each year"], [["Oven", 900, 9, "=[Cost]/[Life]"], ["Van", 800, 4, "=[Cost]/[Life]"]])
    assert got["Each year"] and '"Each year", which is "Cost" divided by "Life"' in said and faults == []


def test_a_formula_that_reads_a_total_left_empty_is_named(tmp_path):
    b = K.Book(small=True)
    head, rows, _ = LEFT[0]
    s = b.sheet("List", "List")
    t = s.table(head, rows, total="Total")
    s.table(["Line", "Now"], [["Price", "=" + t.at("Price per litre", "Total")], ["Sales", "=" + t.at("Sales", "Total")]])
    said = b.save(tmp_path / "t.xlsx")
    assert len(said) == 1 and '"Price per litre"' in said[0] and "left empty" in said[0], said
