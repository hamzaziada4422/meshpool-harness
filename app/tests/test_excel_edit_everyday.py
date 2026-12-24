"""Everyday edits to workbooks meshpool did not make, as a person sees the result in Excel (swarm item EXCEL).

Each workbook here is written with plain openpyxl, the way another program leaves it: a title, a header, a total row, a
note under it, coloured cells, a drop-down, a table, a chart on another sheet."""
import datetime as D

import openpyxl
import pytest
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont
from openpyxl.chart import BarChart, Reference
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Border, Font, PatternFill, Side
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.table import Table

from meshpool_harness import xl_values
from meshpool_harness.agent import office_mcp_server as OM

BOX = Border(*(Side(style="thin"),) * 4)
DAY, MONEY = "dd/mm/yyyy", "#,##0.00"


def edit(p, *ops):
    return OM.edit_office_file(str(p), list(ops), in_place=True)


def load(p, **kw):
    return openpyxl.load_workbook(p, **kw)


def shown(p, sheet, ref):
    """What the cell shows: a typed value, or the formula's result (stored in the file, else worked out here)."""
    v = load(p, data_only=True)[sheet][ref].value
    return v if v is not None else (xl_values.values(p) or {}).get((sheet, ref))


def find(ws, text, col=1):
    return next((r for r in range(1, ws.max_row + 1) if ws.cell(r, col).value == text), None)


def invoices(tmp_path, total="Total"):
    """Title row 1, header row 3, eight invoices in rows 4 to 11, the total in row 12, a merged note in row 14."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Invoices"
    ws["A1"] = "Unpaid invoices"
    ws.merge_cells("A1:D1")
    for j, h in enumerate(["Invoice", "Customer", "Due", "Amount"], 1):
        ws.cell(3, j, h).font = Font(bold=True)
    for i in range(8):
        for j, v in enumerate([f"A-{101 + i}", f"Customer {i + 1}", D.datetime(2026, 2, 1 + i), 100 * (i + 1)], 1):
            c = ws.cell(4 + i, j, v)
            c.border, c.number_format = BOX, ("General", "General", DAY, MONEY)[j - 1]
    ws["A12"], ws["D12"] = total, "=SUM(D4:D11)"
    ws["D12"].number_format = MONEY
    ws["A14"] = "Pay within 30 days."
    ws.merge_cells("A14:D14")
    ws.row_dimensions[14].height = 30
    ws["B11"].hyperlink = "https://example.com/8"
    ws.conditional_formatting.add("D4:D11", CellIsRule(operator="greaterThan", formula=["500"],
                                                       fill=PatternFill("solid", bgColor="FFC7CE")))
    dv = DataValidation(type="textLength", operator="lessThan", formula1="50")
    dv.add("B4:B11")
    ws.add_data_validation(dv)
    ws.auto_filter.ref = "A3:D11"
    ws.print_area = "A1:D14"
    wb.defined_names["total_due"] = DefinedName("total_due", attr_text="Invoices!$D$12")
    s = wb.create_sheet("Summary")
    s["A1"], s["B1"], s["B2"] = "Total due", "=total_due", "=Invoices!D12"
    ch = BarChart()
    ch.add_data(Reference(ws, min_col=4, min_row=4, max_row=11))
    ch.set_categories(Reference(ws, min_col=2, min_row=4, max_row=11))
    s.add_chart(ch, "D2")
    p = tmp_path / "invoices.xlsx"
    wb.save(p)
    return p


def sales_table(tmp_path):
    """An Excel table (Insert, Table) in A1:C4."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sales"
    for r in (["Item", "Qty", "Price"], ["Desk", 3, 220], ["Chair", 10, 85], ["Lamp", 7, 32.5]):
        ws.append(r)
    ws.add_table(Table(displayName="SalesT", ref="A1:C4"))
    p = tmp_path / "sales.xlsx"
    wb.save(p)
    return p


# ---------------------------------------------------------------- a new row
@pytest.mark.parametrize("total", ["Total", "Grand total", "الإجمالي"])
def test_a_new_row_joins_the_list_and_its_total(tmp_path, total):
    p = invoices(tmp_path, total)
    msg, err = edit(p, {"op": "add_row", "sheet": "Invoices", "values": ["A-109", "Customer 9", "2026-02-09", 900]})
    assert not err, msg
    ws = load(p)["Invoices"]
    assert find(ws, "A-109") == 12 and find(ws, total) == 13, "the row went under the total or the note"
    assert shown(p, "Invoices", "D13") == 4500
    assert [ws.cell(12, c).number_format for c in (3, 4)] == [DAY, MONEY] and ws["A12"].border.left.style == "thin"
    assert ws["C12"].value == D.datetime(2026, 2, 9)
    assert shown(p, "Summary", "B1") == 4500 and shown(p, "Summary", "B2") == 4500


def test_a_new_row_goes_into_the_next_empty_line_of_a_ruled_sheet(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Task", "Due"])
    ws.append(["Book the hall", D.datetime(2026, 3, 1)])
    for r in range(2, 41):                                  # a printed form: 39 ruled lines, one filled in
        for c in (1, 2):
            ws.cell(r, c).border = BOX
        ws.cell(r, 2).number_format = DAY
    wb.save(tmp_path / "t.xlsx")
    msg, err = edit(tmp_path / "t.xlsx", {"op": "add_row", "values": ["Order food", "2026-03-09"]})
    assert not err, msg
    ws = load(tmp_path / "t.xlsx").active
    assert find(ws, "Order food") == 3


def test_a_new_row_joins_the_excel_table(tmp_path):
    p = sales_table(tmp_path)
    msg, err = edit(p, {"op": "add_row", "values": ["Stool", 4, 45]})
    assert not err, msg
    ws = load(p).active
    assert find(ws, "Stool") == 5 and ws.tables["SalesT"].ref == "A1:C5"


# ---------------------------------------------------------------- what is typed is stored as what it is
TYPED = [("2026-03-05", DAY, D.datetime(2026, 1, 1), D.datetime(2026, 3, 5)), ("75%", "0%", .5, .75),
         ("$1,240.50", "$#,##0.00", 10, 1240.5), ("450", "General", 400, 450)]


@pytest.mark.parametrize("op", ["set_cell", "set_range"])
@pytest.mark.parametrize("typed,fmt,old,want", TYPED, ids=["date", "percent", "money", "number"])
def test_a_typed_value_is_stored_as_the_cell_s_kind(tmp_path, op, typed, fmt, old, want):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "S"
    ws["A1"], ws["B1"] = old, "00100"                       # B1 holds a code: text stays text
    ws["A1"].number_format = fmt
    p = tmp_path / "v.xlsx"
    wb.save(p)
    ops = ([{"op": op, "cell": "A1", "value": typed}, {"op": op, "cell": "B1", "value": "00123"}] if op == "set_cell"
           else [{"op": op, "start": "A1", "values": [[typed, "00123"]]}])
    msg, err = edit(p, *ops)
    assert not err, msg
    ws = load(p).active
    assert ws["B1"].value == "00123"
    assert ws["A1"].value == want and ws["A1"].number_format == fmt


def test_write_cells_stores_amounts_dates_and_percents_that_add_up(tmp_path):
    from engines.forge import edits as E
    p = tmp_path / "e.xlsx"
    E.write_cells(str(p), "Expenses", [
        {"ref": "A1", "value": "2026-03-02", "format": "date"}, {"ref": "B1", "value": "$1,240.50", "format": "usd2"},
        {"ref": "C1", "value": "25%", "format": "pct"}, {"ref": "D1", "value": "00123"},
        {"ref": "B2", "value": "=SUM(B1:B1)", "format": "usd2"}])
    ws = load(p).active
    assert ws["D1"].value == "00123"
    assert (ws["A1"].is_date, ws["B1"].value, ws["C1"].value) == (True, 1240.5, .25)
    assert shown(p, "Expenses", "B2") == 1240.5


def test_write_cells_makes_a_new_sheet_wide_enough_for_its_labels(tmp_path):
    from engines.forge import edits as E
    p = tmp_path / "s.xlsx"
    E.write_cells(str(p), "Stock", [{"ref": "A1", "value": "Item"}, {"ref": "B1", "value": "On hand"},
                                    {"ref": "A2", "value": "Stainless steel water bottle"}, {"ref": "B2", "value": 40}])
    assert (load(p).active.column_dimensions["A"].width or 0) >= len("Stainless steel water bottle")


# ---------------------------------------------------------------- rows taken out
@pytest.fixture
def two_rows_gone(tmp_path):
    p = invoices(tmp_path)
    msg, err = edit(p, {"op": "delete_rows", "sheet": "Invoices", "row": 5, "count": 2})
    assert not err, msg
    return p


def test_deleting_rows_keeps_a_named_total_right(two_rows_gone):
    assert shown(two_rows_gone, "Summary", "B2") == 3100
    assert load(two_rows_gone).defined_names["total_due"].attr_text.replace("'", "") == "Invoices!$D$10"
    assert shown(two_rows_gone, "Summary", "B1") == 3100


def test_deleting_rows_moves_the_chart_s_range(two_rows_gone):
    s = load(two_rows_gone)["Summary"]._charts[0].series[0]
    assert s.val.numRef.f.replace("'", "") == "Invoices!$D$4:$D$9"
    assert (s.cat.numRef or s.cat.strRef).f.replace("'", "") == "Invoices!$B$4:$B$9"


@pytest.mark.parametrize("what,want", [
    ("merged", ["A12:D12", "A1:D1"]), ("coloured", ["D4:D9"]), ("validated", ["B4:B9"]), ("filter", "A3:D9"),
    ("printed", "$A$1:$D$12"), ("tall", [12]), ("link", "B9")])
def test_deleting_rows_moves_what_sits_on_the_sheet(two_rows_gone, what, want):
    ws = load(two_rows_gone)["Invoices"]
    got = {"merged": lambda: sorted(str(m) for m in ws.merged_cells.ranges),
           "coloured": lambda: [str(k.sqref) for k in ws.conditional_formatting],
           "validated": lambda: [str(d.sqref) for d in ws.data_validations.dataValidation],
           "filter": lambda: ws.auto_filter.ref,
           "printed": lambda: str(ws.print_area).rpartition("!")[2],
           "tall": lambda: [r for r, d in ws.row_dimensions.items() if d.height == 30],
           "link": lambda: next(c.coordinate for r in ws.iter_rows() for c in r if c.hyperlink)}[what]()
    assert got == want


def test_deleting_a_row_shrinks_the_excel_table(tmp_path):
    p = sales_table(tmp_path)
    msg, err = edit(p, {"op": "delete_rows", "row": 3})
    assert not err, msg
    assert load(p).active.tables["SalesT"].ref == "A1:C3"


# ---------------------------------------------------------------- the rest of the sheet survives
def test_a_table_header_edit_renames_the_table_s_column(tmp_path):
    """Excel offers to repair a file whose table column has another name than its header cell."""
    p = sales_table(tmp_path)
    msg, err = edit(p, {"op": "set_cell", "cell": "B1", "value": "Quantity"})
    assert not err, msg
    ws = load(p).active
    assert ws["B1"].value == "Quantity" and [c.name for c in ws.tables["SalesT"].tableColumns] == ["Item", "Quantity", "Price"]


@pytest.mark.parametrize("op", [{"op": "set_cell", "cell": "C3", "value": "Plan"},
                                {"op": "set_range", "start": "B3", "values": [["Plan", "Actual"]]},
                                {"op": "clear_cell", "range": "B3:C3"}], ids=["set_cell", "set_range", "clear_cell"])
def test_a_merged_cell_never_costs_the_other_steps(tmp_path, op):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["B3"], ws["B5"] = "Planned", 400
    ws.merge_cells("B3:C3")
    p = tmp_path / "m.xlsx"
    wb.save(p)
    msg, err = edit(p, op, {"op": "set_cell", "cell": "B5", "value": 450})
    assert not err and "MergedCell" not in msg, msg
    assert load(p).active["B5"].value == 450


def test_partly_bold_text_stays_bold(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"] = CellRichText(TextBlock(InlineFont(b=True), "Note: "), "prices are not final")
    ws["B4"] = 900
    p = tmp_path / "r.xlsx"
    wb.save(p)
    assert isinstance(load(p, rich_text=True).active["A1"].value, CellRichText)
    msg, err = edit(p, {"op": "set_cell", "cell": "B4", "value": 950})
    assert not err, msg
    a1 = load(p, rich_text=True).active["A1"].value
    assert isinstance(a1, CellRichText) and any(isinstance(x, TextBlock) and x.font.b for x in a1), "the bold is gone"


def test_deleting_a_sheet_leaves_nothing_that_points_at_it(tmp_path):
    p = invoices(tmp_path)
    msg, err = edit(p, {"op": "delete_sheet", "sheet": "Invoices"})
    assert not err, msg
    wb = load(p)
    assert "Invoices!" not in str(wb["Summary"]["B2"].value) and "#REF!" in str(wb["Summary"]["B2"].value)
    assert not [n for n, d in wb.defined_names.items() if "Invoices" in d.attr_text]
    assert not [s for c in wb["Summary"]._charts for s in c.series if "Invoices" in s.val.numRef.f]
