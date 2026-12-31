"""Rows and columns in and out, on inputs nobody wrote the code for: the faults of test_excel_columns.py in three other shapes each, and what is right
and must raise nothing (PR 3 part b, fault 3)."""
import openpyxl
import pytest
from openpyxl.chart import BarChart, Reference
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.formula import ArrayFormula, DataTableFormula
from openpyxl.worksheet.table import Table

from meshpool_harness import xl_refs as XR
from tests.edit_books import edit, formulas, refused
from tests.test_excel_columns import at, book, ins, out, row

LINES = [["Line", "a", "b", "c"], ["x", 1, 2, 3], ["y", 4, 5, 6]]


def name(wb, title, text):
    wb.defined_names[title] = DefinedName(title, attr_text=text)


# ---------------------------------------------------------------- typed counts
@pytest.mark.parametrize("f, step, want", [
    ("=VLOOKUP(A2,grid,4,0)", ins("C"), "=VLOOKUP(A2,grid,5,0)"),                                    # the range is a name
    ("=VLOOKUP(A2,(S!$A$1:$D$3),3,0)+1", ins("B"), "=VLOOKUP(A2,(S!$A$1:$E$3),4,0)+1"),
    ("=HLOOKUP(\"b\",B1:D3,3,FALSE)", row(2), "=HLOOKUP(\"b\",B1:D4,4,FALSE)"),
    ("=INDEX(A3:D3,4)", ins("C"), "=INDEX(A3:E3,5)"),                                                # one row: the only count runs along it
    ("=INDEX(grid,2,4)", out("B"), "=INDEX(grid,2,3)"),
    ("=IF(A2=\"x, (y)\",INDEX(A1:D3,2,4),0)", ins("C"), "=IF(A2=\"x, (y)\",INDEX(A1:E3,2,5),0)"),     # a comma and brackets in a text
    ("=SUM(OFFSET(A2,0,1,1,3))", ins("C"), "=SUM(OFFSET(A2,0,1,1,4))"),
])
def test_a_typed_count_in_other_shapes(tmp_path, f, step, want):
    p = book(tmp_path, LINES, lambda wb, ws: (name(wb, "grid", "S!$A$1:$D$3"), ws.__setitem__("A9", f)))
    msg = edit(p, step)
    new = "A10" if step["op"] == "insert_rows" else "A9"
    assert at(p, new) == want and f"S!{new}" in msg


@pytest.mark.parametrize("f, step", [
    ("=VLOOKUP(A2,A1:D3,2,0)", ins("D")),                                 # it counts to before the new column
    ("=INDEX(A1:D3,3,2)", ins("D")),
    ("=OFFSET(A1,0,0,COUNTA(A:A),1)", ins("C")),                          # the usual range that grows with its list
    ("=SUMPRODUCT(ROW(INDIRECT(\"1:\"&B2)))", ins("C")),                  # numbers 1 to n, no place
    ("=VLOOKUP(A2,A1:D3,COLUMN(D1),0)", ins("C")),
    ("=INDEX(A1:D3,2,MATCH(\"c\",A1:D1,0))", ins("C")),
    ("=\"VLOOKUP(A2,A1:D3,4,0)\"", ins("C")),                             # a text about a formula
    ("=INDIRECT(\"Other!D2\")", ins("C")),
])
def test_what_is_right_already_is_not_talked_about(tmp_path, f, step):
    p = book(tmp_path, LINES, lambda wb, ws: ws.__setitem__("A9", f), Other=LINES)
    msg = edit(p, step)
    assert "typed" not in msg and "check what is read" not in msg, msg


@pytest.mark.parametrize("f", ["=SUM(Q1:Q3!C2)", "=SUM('Q1:Q3'!C2)", "=AVERAGE(Q1:Q3!B2:D2)"])
def test_a_cell_read_through_several_sheets_is_left_and_named(tmp_path, f):
    """Excel leaves it, too, since the other sheets have not changed; what it adds up now isn't one line any more."""
    p = book(tmp_path, [[f]], Q1=LINES, Q2=LINES, Q3=LINES)
    msg = edit(p, ins("C", "Q2"))
    assert at(p, "A1") == f and "S!A1" in msg and "several sheets" in msg


def test_a_cell_read_through_other_sheets_is_not_talked_about(tmp_path):
    p = book(tmp_path, [["=SUM(Q1:Q3!A2)", "=SUM(Q1:Q2!C2)"]], Q1=LINES, Q2=LINES, Q3=LINES)
    assert "several sheets" not in edit(p, ins("C", "Q3")) and at(p, "B1") == "=SUM(Q1:Q2!C2)"


@pytest.mark.parametrize("f, step, want", [
    ("=SUM(Q1:Q3!C2)", {"op": "rename_sheet", "sheet": "Q3", "name": "Third"}, "=SUM(Q1:Third!C2)"),
    ("=SUM(Q1:Q3!C2)", {"op": "rename_sheet", "sheet": "Q3", "name": "Q 3's"}, "=SUM('Q1:Q 3''s'!C2)"),
    ("=SUM('Q1:Q3'!C2)", {"op": "rename_sheet", "sheet": "Q2", "name": "Mid"}, "=SUM('Q1:Q3'!C2)"),
    ("=SUM(Q1:Q3!C2)", {"op": "delete_sheet", "sheet": "Q3"}, "=SUM(Q1:Q2!C2)"),               # the range of sheets ends at the next one
    ("=SUM('Q1:Q3'!C2)", {"op": "delete_sheet", "sheet": "Q1"}, "=SUM('Q2:Q3'!C2)"),
    ("=SUM(Q2:Q3!C2)", {"op": "delete_sheet", "sheet": "Q2"}, "=SUM('Q3'!C2)"),
])
def test_a_range_of_sheets_follows_its_ends(tmp_path, f, step, want):
    p = book(tmp_path, [[f]], Q1=LINES, Q2=LINES, Q3=LINES)
    edit(p, step)
    assert at(p, "A1") == want


# ---------------------------------------------------------------- tables
def orders(wb, ws):
    ws.add_table(Table(displayName="Orders", ref="A1:D3"))
    for k, f in enumerate(["=SUM(Orders[[Units]:[Total]])", "=SUM(Orders[Price '[USD']])", "=COUNTA(Orders[#All])", "=VLOOKUP(\"y\",Orders,4,0)", "=\"Orders[Units]\""], 1):
        wb["T"].cell(k, 1, f)


TABLE = [["Item", "Units", "Price [USD]", "Total"], ["x", 1, 2, 2], ["y", 3, 4, 12]]


def test_a_table_loses_the_column_its_formulas_name(tmp_path):
    p = book(tmp_path, TABLE, orders, T=[])
    edit(p, out("C"))
    assert [at(p, f"A{k}", "T") for k in range(1, 6)] == [
        "=SUM(Orders[[Units]:[Total]])", "=SUM(#REF!)", "=COUNTA(Orders[#All])", "=VLOOKUP(\"y\",Orders,3,0)", "=\"Orders[Units]\""]


def test_a_table_range_named_from_a_column_that_goes_starts_at_the_next(tmp_path):
    p = book(tmp_path, TABLE, orders, T=[])
    edit(p, out("B"))
    assert at(p, "A1", "T") == "=SUM(Orders[[Price '[USD']]:[Total]])"
    assert [c.name for c in openpyxl.load_workbook(p)["S"].tables["Orders"].tableColumns] == ["Item", "Price [USD]", "Total"]


def test_a_heading_with_brackets_is_one_heading_when_a_column_goes_in(tmp_path):
    """Read as nested brackets it looked for a column called USD and gave the whole table."""
    p = book(tmp_path, TABLE, orders, T=[])
    msg = edit(p, ins("C", count=2), {"op": "set_cell", "sheet": "S", "cell": "C1", "value": "Discount"})
    t = openpyxl.load_workbook(p)["S"].tables["Orders"]
    assert t.ref == "A1:F3" and [c.name for c in t.tableColumns][:3] == ["Item", "Units", "Discount"] and "Column2" in msg
    assert at(p, "A2", "T") == "=SUM(Orders[Price '[USD']])" and at(p, "A4", "T") == "=VLOOKUP(\"y\",Orders,6,0)"


def test_the_header_row_of_a_table_taken_out_keeps_what_the_formulas_read(tmp_path):
    p = book(tmp_path, TABLE, orders, T=[])
    edit(p, row(1, "delete_rows"))
    assert at(p, "A2", "T").replace("'", "") == "=SUM(S!$C$1:$C$2)"


# ---------------------------------------------------------------- arrays, data tables, the end of the sheet: all or nothing
@pytest.mark.parametrize("step", [ins("C"), out("C"), out("A", count=3), row(3), row(3, "delete_rows")])
def test_a_block_array_is_not_cut_either_way(tmp_path, step):
    p = book(tmp_path, LINES, lambda wb, ws: ws.__setitem__("B2", ArrayFormula("B2:D3", "=F2:H3*2")))
    assert "B2:D3" in refused(p, step)


@pytest.mark.parametrize("step", [ins("B"), ins("E"), row(2), row(4), out("A"), out("B", count=3), row(2, "delete_rows", 2)])
def test_a_block_array_moves_or_goes_whole(tmp_path, step):
    p = book(tmp_path, LINES, lambda wb, ws: ws.__setitem__("B2", ArrayFormula("B2:D3", "=F2:H3*2")))
    edit(p, step)


@pytest.mark.parametrize("step", [ins("B"), row(1)])
def test_a_two_way_data_table_follows_both_inputs(tmp_path, step):
    def more(wb, ws):
        ws["B1"], ws["B2"] = 1, 2
        ws["D5"] = DataTableFormula("D5:E6", dt2D=True, r1="B1", r2="B2")
    p = book(tmp_path, [["rate"], ["tax"]], more)
    edit(p, step)
    c = next(v for v in openpyxl.load_workbook(p)["S"]._cells.values() if isinstance(v.value, DataTableFormula)).value
    assert (c.ref, c.r1, c.r2) == (("E5:F6", "C1", "C2") if step["op"] == "insert_columns" else ("D6:E7", "B2", "B3"))


WHATIF = [[1], [2], [], [None, None, "=A1*A2", 5, 6], [None, None, 1], [None, None, 2]]


@pytest.mark.parametrize("step", [ins("D"), out("C"), out("B", count=2), row(5), row(4, "delete_rows")])
def test_a_data_table_parted_from_its_values_is_named(tmp_path, step):
    """The file only says D5:E6; its values stand in C and its formula in row 4 because those are the lines before. A new column D leaves it reading blanks."""
    p = book(tmp_path, WHATIF, lambda wb, ws: ws.__setitem__("D5", DataTableFormula("D5:E6", dt2D=True, r1="A1", r2="A2")))
    assert "data table" in edit(p, step)


@pytest.mark.parametrize("step", [ins("C"), out("B"), row(4), row(3, "delete_rows"), out("C", count=3), row(4, "delete_rows", 3), ins("F")])
def test_a_data_table_that_keeps_its_values_is_not_talked_about(tmp_path, step):
    p = book(tmp_path, WHATIF, lambda wb, ws: ws.__setitem__("D5", DataTableFormula("D5:E6", dt2D=True, r1="A1", r2="A2")))
    assert "data table" not in edit(p, step)


def test_a_new_row_in_a_list_that_would_cut_an_array_stops_the_call(tmp_path):
    p = book(tmp_path, [["Item", "Cost"], ["a", 1], ["b", 2], ["Total", "=SUM(B2:B3)"]], lambda wb, ws: ws.__setitem__("E3", ArrayFormula("E3:E5", "=B2:B4*2")))
    assert "E3:E5" in refused(p, {"op": "add_row", "values": ["c", 3]}, {"op": "set_cell", "cell": "A1", "value": "Name"})


@pytest.mark.parametrize("steps", [
    [{"op": "set_cell", "sheet": "S", "cell": "A1", "value": "z"}, ins("Revenue"), {"op": "set_cell", "sheet": "S", "cell": "D1", "value": 9}],
    [{"op": "delete_columns", "sheet": "S", "columns": ["A", "C"]}],
    [{"op": "delete_columns", "sheet": "S", "column": "A", "count": "two"}],
    [{"op": "insert_rows", "sheet": "S", "row": 0}],
    [{"op": "delete_rows", "sheet": "Nowhere", "row": 2}],
])
def test_a_misfit_in_a_step_that_moves_cells_stops_the_call(tmp_path, steps):
    refused(book(tmp_path, LINES), *steps)


def test_a_heading_that_is_also_a_column_letter_is_asked_about(tmp_path):
    p = book(tmp_path, [["Line", "Jan", "Feb"], ["x", 1, 2]])
    assert "C1" in refused(p, ins("Feb"))
    edit(p, ins("C"))                                                   # the letter itself is fine
    assert at(p, "D1") == "Feb"


# ---------------------------------------------------------------- the look of the sheet
@pytest.mark.parametrize("pane, step, want", [
    ("B2", ins("A"), "C2"), ("B2", row(1), "B3"), ("C3", out("A"), "B3"), ("B2", ins("B"), "B2"), ("B2", row(9), "B2")])
def test_the_frozen_headings_stay_frozen(tmp_path, pane, step, want):
    p = book(tmp_path, LINES, lambda wb, ws: setattr(ws, "freeze_panes", pane))
    edit(p, step)
    assert openpyxl.load_workbook(p)["S"].freeze_panes == want


def test_a_new_row_inside_a_folded_group_is_in_it_and_shown(tmp_path):
    def more(wb, ws):
        for r in (2, 3):
            ws.row_dimensions[r].outlineLevel, ws.row_dimensions[r].hidden = 1, True
    p = book(tmp_path, LINES, more)
    edit(p, row(3))
    d = openpyxl.load_workbook(p)["S"].row_dimensions
    assert [d[r].outlineLevel for r in (2, 3, 4)] == [1, 1, 1] and [bool(d[r].hidden) for r in (2, 3, 4)] == [True, False, True]


def test_a_chart_that_read_nothing_before_is_left_when_a_column_goes_in(tmp_path):
    def more(wb, ws):
        ch = BarChart()
        ch.add_data(Reference(ws, min_col=2, max_col=4, min_row=2), from_rows=True)
        ch.series[0].val.numRef.f = "S!#REF!"
        ws.add_chart(ch, "G2")
    p = book(tmp_path, LINES, more)
    edit(p, ins("B"))
    assert openpyxl.load_workbook(p)["S"]._charts[0].series[0].val.numRef.f == "S!#REF!"


def test_a_big_sheet_moves_in_seconds():
    import time
    wb = openpyxl.Workbook()
    ws = wb.active
    for r in range(1, 2001):
        ws.append([r, *[f"={XR.name_of('col', c)}{r}*1.01+$A${r}" for c in range(1, 25)]])
    t = time.time()
    XR.shift(wb, ws, "col", 5, 1)
    assert ws["Z2000"].value == "=Y2000*1.01+$A$2000" and time.time() - t < 30       # 48,000 formulas; 2 s on a quiet computer


def test_in_and_out_leaves_every_formula_as_it_was(tmp_path):
    p = book(tmp_path, TABLE, orders, T=[])
    first = formulas(p)
    edit(p, ins("C"))
    edit(p, out("C"))
    assert formulas(p) == first
