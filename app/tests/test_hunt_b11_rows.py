"""A customer's office, round 11: a line put in right under a group is not in the group's total, and the answer of the edit says so
(xl_refs.not_taken_in). "Biscuits, 7.50, are in, and the totals follow" went out with a total 7.50 short."""
import openpyxl
import pytest

from meshpool_harness.agent import office_mcp_server as O

CASH = [["Item", "Cost"], ["Food", 10], ["Milk", 20], ["Bread", 30], ["Subtotal", "=SUM(B2:B4)"], ["Bus", 5], ["Taxi", 6],
        ["Subtotal", "=SUM(B6:B7)"], ["Lines", "=COUNT(B2:B4)"]]
TEA = [["Tea", 7.5]]


def _edit(tmp_path, *steps, rows=CASH, more=None):
    wb = openpyxl.Workbook()
    wb.active.title = "S"
    for r in rows:
        wb.active.append(r)
    if more:
        more(wb)
    wb.save(tmp_path / "cash.xlsx")
    said, _ = O.edit_office_file(str(tmp_path / "cash.xlsx"), [{"sheet": "S", **s} for s in steps], output=str(tmp_path / "out.xlsx"))
    return said, openpyxl.load_workbook(tmp_path / "out.xlsx")["S"]


def _put(row, values=TEA, count=1):
    return {"op": "insert_rows", "row": row, "count": count}, {"op": "set_range", "start": f"A{row}", "values": values}


def test_a_line_under_the_last_of_a_group_is_told(tmp_path):
    said, ws = _edit(tmp_path, *_put(5))
    assert "Row 5 on S is outside the range of: B6 =SUM(B2:B4), with it =SUM(B2:B5); B10 =COUNT(B2:B4), with it =COUNT(B2:B5)." in said
    assert ws["B6"].value == "=SUM(B2:B4)" and ws["B9"].value == "=SUM(B7:B8)"                 # said, not changed
    assert "B6 =SUM(B2:B4), with it" in _edit(tmp_path, _put(5)[0])[0]                          # written to in the next call
    assert "B6 =SUM(B3:B5), with it =SUM(B2:B5)" in _edit(tmp_path, *_put(2))[0]                # above the first one
    for f in ("=C5*D5", "='Price list'!B4*3"):                                              # a line worked out from its own row or another sheet
        assert "B6 =SUM(B2:B4), with it" in _edit(tmp_path, *_put(5, [["Tea", f, 2, 3]]), more=lambda wb: wb.create_sheet("Price list"))[0], f
    two = _edit(tmp_path, *_put(5), *_put(6, [["Jam", 2]]))[0]
    assert "Rows 5 to 6 on S are outside" in two and "B7 =SUM(B2:B4), with them =SUM(B2:B6)" in two


def test_formulas_on_other_sheets_and_names_are_told(tmp_path):
    def more(wb):
        from openpyxl.workbook.defined_name import DefinedName
        wb.defined_names["Costs"] = DefinedName("Costs", attr_text="S!$B$2:$B$4")
        for i, f in enumerate(("=AVERAGE(S!B2:B4)", "=SUBTOTAL(9,S!$B$2:$B$4)", "=SUM(S!B:B)"), 1):
            wb["Sheet two"][f"A{i}"] = f
    said = _edit(tmp_path, *_put(5), more=lambda wb: (wb.create_sheet("Sheet two"), more(wb)))[0]
    assert "'Sheet two'!A1 =AVERAGE(S!B2:B4), with it =AVERAGE(S!B2:B5)" in said and "$B$5)" in said
    assert "the name Costs S!$B$2:$B$4, with it S!$B$2:$B$5" in said and "B:B" not in said


@pytest.mark.parametrize("steps,rows", [
    (_put(3), CASH),                                                                             # in the middle: the range grew
    (_put(5, [["Travel"]]), CASH),                                                               # a heading, no figure
    (_put(5, [["Average", "=AVERAGE(B2:B4)"]]), [r for r in CASH if r[0] != "Lines"][:4]),       # the new row is the total
    (_put(5, [["VAT 5%", "=B6*0.05"]]), [*CASH[:5], ["Gross", "=B5"]]),                          # from the total: in it, each would read the other
    (_put(5, [["Average", "=B6/3"]]), CASH[:5]), (_put(5, [["Change", "=B4/B3-1"]]), CASH[:5]), (_put(5, [["VAT", "=ROUND($B$6*5%,2)"]]), CASH[:5]),
    (_put(12), CASH), (_put(1, [["Petty cash"]], 2), CASH),
    ((*_put(5), {"op": "set_cell", "cell": "B6", "formula": "=SUM(B2:B5)"}, {"op": "set_cell", "cell": "B10", "formula": "=COUNT(B2:B5)"}), CASH),
    ((_put(5)[0], {"op": "delete_rows", "row": 5}), CASH),
    (_put(5), [["Item", "Cost", "So far"], *([x, 1, f"=SUM(B$2:B{i})"] for i, x in enumerate("abc", 2))]),         # a running total
    (_put(5), [["Item", "a", "b", "Both"], *([x, 1, 2, f"=SUM(B{i}:C{i})"] for i, x in enumerate("abc", 2))]),     # across
])
def test_nothing_is_said_where_nothing_is_short(tmp_path, steps, rows):
    assert "outside the range" not in _edit(tmp_path, *steps, rows=rows)[0]


def test_a_table_takes_the_row_in_by_itself(tmp_path):
    def table(wb):
        from openpyxl.worksheet.table import Table
        t = Table(displayName="T1", ref="A1:B5", totalsRowCount=1)
        t._initialise_columns()
        t.tableColumns[0].name, t.tableColumns[1].name, t.tableColumns[1].totalsRowFunction = "Item", "Cost", "sum"
        wb["S"].add_table(t)
    said, ws = _edit(tmp_path, *_put(5), rows=[*CASH[:4], ["Total", "=SUBTOTAL(109,T1[Cost])"]], more=table)
    assert ws.tables["T1"].ref == "A1:B6" and "outside the range" not in said


def test_add_sheet_takes_sheet_for_its_name(tmp_path):
    said, _ = _edit(tmp_path, {"op": "add_sheet", "sheet": "Holidays"}, {"op": "set_cell", "sheet": "Holidays", "cell": "A1", "value": "x"})
    assert "added sheet 'Holidays'" in said and "Not done" not in said
    assert "needs a new name" in O.edit_office_file(str(tmp_path / "cash.xlsx"), [{"op": "add_sheet", "sheet": "S"}])[0]
