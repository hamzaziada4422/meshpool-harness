"""Columns go in and come out as well as rows do: every reference in the workbook follows, and what Excel refuses is refused in one sentence with the file
left alone (PR 3 part b, fault 3: "unknown op 'insert_columns'")."""
import openpyxl
import pytest
from openpyxl.comments import Comment
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import PatternFill
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.filters import CustomFilter, CustomFilters, FilterColumn, Filters
from openpyxl.worksheet.formula import ArrayFormula, DataTableFormula
from openpyxl.worksheet.pagebreak import Break
from openpyxl.worksheet.table import Table

from meshpool_harness import xl_refs as XR
from meshpool_harness.agent import office_mcp_server as OM
from tests import edit_books as EB
from tests.edit_books import BOOKS, edit, formulas, make, refused, snapshot, widths, worked_out

FILL = PatternFill("solid", fgColor="FFFF00")


def ins(column, sheet="S", count=1):
    return {"op": "insert_columns", "sheet": sheet, "column": column, "count": count}


def out(column, sheet="S", count=1):
    return {"op": "delete_columns", "sheet": sheet, "column": column, "count": count}


def row(at, op="insert_rows", count=1):
    return {"op": op, "sheet": "S", "row": at, "count": count}


def book(tmp_path, rows, more=None, **others):
    """A sheet S with these rows (and other sheets by name), saved as b.xlsx."""
    wb = openpyxl.Workbook()
    wb.active.title = "S"
    for title, lines in {"S": rows, **others}.items():
        ws = wb[title] if title in wb.sheetnames else wb.create_sheet(title)
        for r in lines:
            ws.append(r)
    if more:
        more(wb, wb["S"])
    p = tmp_path / "b.xlsx"
    wb.save(p)
    return p


def at(p, ref, sheet="S"):
    return openpyxl.load_workbook(p)[sheet][ref].value


# ---------------------------------------------------------------- the small model of the brief
def test_a_column_goes_into_the_small_model(tmp_path):
    p = make("appendix", tmp_path)
    before = worked_out(p)
    edit(p, ins("D", "Model"))
    wb, now = openpyxl.load_workbook(p), snapshot(p)
    m = wb["Model"]
    assert [m[f"D{r}"].value for r in range(1, 8)] == [None] * 7
    assert [m[f"E{r}"].value for r in range(1, 8)] == [2027, "=C2*(1+Inputs!$B$2)", "=E2*Inputs!$B$3", -5, "=SUM(E3:E4)", "=-E5*Inputs!$B$4", "=E5+E6"]
    assert wb["Summary"]["B1"].value == "=Model!E7" and wb["Summary"]["B2"].value == "=SUM(Model!B7:E7)"
    assert now["names"] == {"net": "Model!$B$7:$E$7"} and now["Model"]["colours"][0][0] == "B7:E7" and "E$7" in now["Model"]["print"].replace("E7", "E$7")
    assert [r.replace("'", "") for r in now["charts"]] == ["Model!$B$1:$E$1", "Model!$B$2:$E$2", "Model!A2"]        # its title is written without $ by openpyxl
    assert now["Inputs"]["lists"] == [("B5", '"Base,High,Low"')] and now["Model"]["panes"] == "B2"
    assert worked_out(p)["Summary", "B1"] == before["Summary", "B1"] and worked_out(p)["Summary", "B2"] == before["Summary", "B2"]
    assert m["D2"].number_format == m["C2"].number_format and m["D4"].font.color.rgb == m["C4"].font.color.rgb       # it looks like the one on its left


def test_a_column_that_is_read_is_taken_out(tmp_path):
    p = make("appendix", tmp_path)
    msg = edit(p, out("C", "Model"))
    f = formulas(p)
    assert "#REF!" in f["Model", "C2"] and "Model!C2" in msg.replace("'", "")
    assert f["Summary", "B1"] == "=Model!C7" and f["Summary", "B2"] == "=SUM(Model!B7:C7)" and snapshot(p)["names"] == {"net": "Model!$B$7:$C$7"}
    p = make("appendix", tmp_path)                                      # the chart that shows only what goes, goes, and that is said
    msg = edit(p, out("B", "Model", 3))
    assert not openpyxl.load_workbook(p)["Model"]._charts and "chart" in msg and "net" in msg


@pytest.mark.parametrize("step", [{"op": "insert_columns", "column": "D"}, {"op": "insert_columns", "column": "d"}, {"op": "insert_columns", "column": 4}, {"op": "insert_columns", "column": "4"},
                                  {"op": "insert_columns", "column": "$D"}, {"op": "insert_columns", "column": "D:D"}, {"op": "insert_columns", "column": ["D"]}, {"op": "insert_columns", "col": "D", "amount": 1},
                                  {"op": "insert_columns", "column": "Model!D"}, {"op": "insert_columns", "cell": "D1"}, {"op": "insert_column", "column": "D"}, {"op": "add_column", "column": "D"},
                                  {"op": "add_columns", "column": "D"}, {"op": "insert_cols", "column": "D"}], ids=str)
def test_the_ways_a_model_writes_it(tmp_path, step):
    p = make("appendix", tmp_path)
    edit(p, {**step, "sheet": "Model"})
    assert formulas(p)["Summary", "B1"] == "=Model!E7"


@pytest.mark.parametrize("step", [{"op": "delete_columns", "column": "C:D"}, {"op": "delete_columns", "column": 3, "count": 2}, {"op": "delete_column", "column": "C", "count": 2},
                                  {"op": "remove_columns", "column": "C:D"}, {"op": "delete_cols", "column": "C", "amount": 2}], ids=str)
def test_the_ways_a_model_takes_two_out(tmp_path, step):
    p = book(tmp_path, [[1, 2, 3, 4, 5]])
    edit(p, step)
    assert [c.value for c in openpyxl.load_workbook(p).active[1]] == [1, 2, 5]


@pytest.mark.parametrize("column", ["", None, 0, -1, "XFE", 16385, "Revenue", "A1:C3x"])
def test_a_column_that_is_none_is_named_and_nothing_changes(tmp_path, column):
    p = book(tmp_path, [[1, 2, 3]])
    msg = refused(p, {"op": "insert_columns", "column": column}, {"op": "set_cell", "cell": "C1", "value": 9})
    assert "column" in msg


# ---------------------------------------------------------------- one formula's text
MOVED = {"=A1+C1": "=A1+D1", "=SUM(B1:D1)": "=SUM(B1:E1)", "=SUM(C:C)": "=SUM(D:D)", "=SUM(B:D)": "=SUM(B:E)", "=SUM($C:$C)": "=SUM($D:$D)", "=$C$1*C$2+$C3": "=$D$1*D$2+$D3", "=S!C1+Other!C1": "=S!D1+Other!C1",
         "=SUM('S'!C1:C9)": "=SUM('S'!D1:D9)", "=LOG10(C1)": "=LOG10(D1)", "=SUM(2:2)": "=SUM(2:2)", '="C1"&C1': '="C1"&D1', "=[1]S!C1": "=[1]S!C1", "=C3!A1+C3!C1": "=C3!A1+C3!C1", "=T[C1]+T[[#This Row],[C]]": "=T[C1]+T[[#This Row],[C]]",
         "=Q1_total+FY2026E+C1": "=Q1_total+FY2026E+D1", "=AB12": "=AC12", "=Z9": "=AA9"}
GONE = {"=C1": "=#REF!", "=B1+D1": "=B1+C1", "=SUM(B1:C1)": "=SUM(B1:B1)", "=SUM(B1:D1)": "=SUM(B1:C1)", "=SUM(C1:C9)": "=SUM(#REF!)", "=SUM(C:C)": "=SUM(#REF!)", "=SUM(C:E)": "=SUM(C:D)", "=SUM(2:2)": "=SUM(2:2)"}


@pytest.mark.parametrize(("text", "want"), MOVED.items())
def test_a_formula_when_a_column_goes_in_before_c(text, want):
    assert XR._move(text, "S", "S", XR.Map("col", 3, 1)) == want


@pytest.mark.parametrize(("text", "want"), GONE.items())
def test_a_formula_when_column_c_goes(text, want):
    assert XR._move(text, "S", "S", XR.Map("col", 3, -1)) == want


def test_rows_are_the_same_map_as_before():
    old, new = XR.RowMap(3, 2), XR.Map("row", 3, 2)
    assert [old.one(r) for r in (2, 3, 4)] == [new.one(r) for r in (2, 3, 4)] == [2, 5, 6] and old.span(1, 3) == new.span(1, 3) == (1, 5)
    assert XR._move("=SUM(A2:B4)+C9", "S", "S", old) == XR._move("=SUM(A2:B4)+C9", "S", "S", new) == "=SUM(A2:B6)+C11"


def test_every_move_is_kept_in_order(tmp_path):
    wb = openpyxl.load_workbook(make("appendix", tmp_path))
    XR.shift_cols(wb, wb["Model"], 3, 1)
    XR.shift_rows(wb, wb["Inputs"], 2, 2)
    XR.rename_sheet(wb, wb["Summary"], "Front")
    XR.shift(wb, wb["Model"], "col", 3, -1)
    XR.remove_sheet(wb, wb["Front"])
    got = [tuple(m) for m in XR.moves(wb)]
    assert got == [("Model", "col", 3, 1), ("Inputs", "row", 2, 2), ("rename", "Summary", "Front"), ("Model", "col", 3, -1), ("sheet", "Front")]


# ---------------------------------------------------------------- everything that points at a cell
def test_a_colour_rule_and_a_drop_down_count_from_their_first_column(tmp_path):
    def more(wb, ws):
        ws.conditional_formatting.add("C2:E5", FormulaRule(formula=["C2>$A2"], fill=FILL))
        dv = DataValidation(type="custom", formula1="C2<=$A$1")
        dv.add("C2:E5")
        pick = DataValidation(type="list", formula1="$D$1:$E$1")
        pick.add("A9")
        for d in (dv, pick):
            ws.add_data_validation(d)
    want = {2: ("D2:F5", "D2>$A2", "D2<=$A$1", "$E$1:$F$1"), 3: ("D2:F5", "D2>$A2", "D2<=$A$1", "$E$1:$F$1"), 4: ("C2:F5", "C2>$A2", "C2<=$A$1", "$E$1:$F$1"), 6: ("C2:E5", "C2>$A2", "C2<=$A$1", "$D$1:$E$1")}
    for column, (area, colour, limit, pick) in want.items():
        p = book(tmp_path, [[5, 1, 1, 1, 1]] * 5, more)
        edit(p, ins(column))
        s = snapshot(p)["S"]
        assert [(a, f) for a, _, f in s["colours"]] == [(area, f"['{colour}']")], column
        assert sorted(s["lists"]) == sorted([("A9", pick), (area, limit)]), column


def test_a_colour_rule_that_reads_a_fixed_column(tmp_path):
    p = book(tmp_path, [[1, 2, 3, 4]] * 4, lambda wb, ws: ws.conditional_formatting.add("A1:B4", FormulaRule(formula=["$D1>3"], fill=FILL)))
    edit(p, ins("C"))
    assert snapshot(p)["S"]["colours"] == [("A1:B4", "expression", "['$E1>3']")]


def test_widths_hidden_and_folded_columns_go_with_their_cells(tmp_path):
    def more(_wb, ws):
        for c, w in (("A", 30), ("B", 12), ("C", 12), ("D", 12), ("E", 20)):
            ws.column_dimensions[c].width = w
        ws.column_dimensions["E"].hidden = True
        ws.column_dimensions["F"].outlineLevel = 1
        ws.column_dimensions["F"].width = 9
    p = book(tmp_path, [[1, 2, 3, 4, 5, 6, 7]], more)
    was = widths(p, "S")
    edit(p, ins("D"))                                                   # B to D are one group in the file
    now = widths(p, "S")
    assert [now[c] for c in (1, 2, 3)] == [was[c] for c in (1, 2, 3)] and now[4][0] == was[3][0]
    assert [now[c] for c in (5, 6, 7)] == [was[c] for c in (4, 5, 6)] and not now[4][1]
    edit(p, out("D"))
    assert widths(p, "S") == was


def test_print_titles_breaks_filter_links_notes_and_pictures(tmp_path):
    from openpyxl.drawing.image import Image
    from PIL import Image as Picture
    Picture.new("RGB", (20, 20), "red").save(tmp_path / "red.png")

    def more(_wb, ws):
        ws.print_title_cols, ws.print_title_rows, ws.print_area = "A:B", "1:1", "A1:F9"
        ws.col_breaks.append(Break(id=4))
        ws.auto_filter.ref = "A1:F9"
        ws.auto_filter.filterColumn = [FilterColumn(colId=3, filters=Filters(filter=["4"])), FilterColumn(colId=0, customFilters=CustomFilters(customFilter=[CustomFilter("greaterThan", "0")]))]
        ws["D2"].comment, ws["D3"].hyperlink = Comment("why", "me"), "#S!F1"
        ws.merge_cells("C5:E5")
        ws.merge_cells("A7:B7")
        ws.freeze_panes = "C2"
        ws.add_image(Image(str(tmp_path / "red.png")), "E12")
    p = book(tmp_path, [["a", "b", "c", "d", "e", "f"], *[[1, 2, 3, 4, 5, 6]] * 8], more)
    edit(p, ins("B"))
    ws = openpyxl.load_workbook(p).active
    s = snapshot(p)["S"]
    assert ws.print_title_cols.replace("$", "") == "A:C" and ws.print_title_rows.replace("$", "") == "1:1" and s["print"].replace("$", "").endswith("A1:G9")
    assert [b.id for b in ws.col_breaks.brk] == [5] and s["filter"] == "A1:G9" and sorted(f.colId for f in ws.auto_filter.filterColumn) == [0, 4]
    assert ws["E2"].comment.text == "why" and ws["D2"].comment is None and (ws["E3"].hyperlink.location or ws["E3"].hyperlink.target).lstrip("#") == "S!G1"
    assert s["merged"] == ["A7:C7", "D5:F5"] and s["panes"] == "D2" and ws._images[0].anchor._from.col == 5


def test_a_chart_moves_when_it_stands_to_the_right(tmp_path):
    p = make("appendix", tmp_path)
    edit(p, ins("B", "Model", 2))
    assert openpyxl.load_workbook(p)["Model"]._charts[0].anchor._from.col == 7


def test_a_merged_heading_over_the_periods_grows(tmp_path):
    p = make("merged", tmp_path)
    edit(p, ins("C", "Plan"))
    ws = openpyxl.load_workbook(p)["Plan"]
    assert snapshot(p)["Plan"]["merged"] == ["A1:F1", "B2:D2", "E2:F2"] and [ws["A1"].value, ws["B2"].value, ws["E2"].value] == ["Hotel plan", "Actual", "Plan"]
    p = make("merged", tmp_path)
    msg = edit(p, out("B", "Plan"))                                     # the column that holds the heading's text goes: the text is kept, or its loss is said
    assert snapshot(p)["Plan"]["merged"] == ["A1:D1", "C2:D2"] and (openpyxl.load_workbook(p)["Plan"]["B2"].value == "Actual" or "Actual" in msg)


def test_the_links_to_another_file_never_move(tmp_path):
    p = make("linked", tmp_path)
    edit(p, ins("C", "Group"), ins("C", "Model"))
    f = formulas(p)
    assert [f["Model", c] for c in ("B2", "D2", "E2")] == ["=[1]Group!B2", "=[1]Group!C2", "=[1]Group!D2"] and "Group%20plan.xlsx" in str(EB.parts(p))


def test_names_that_point_nowhere_stay_and_the_others_follow(tmp_path):
    p = make("names", tmp_path)
    msg = edit(p, ins("C", "Model"))
    s = snapshot(p)
    assert s["names"] == {"gone": "#REF!", "old_total": "Old!$B$2", "tax_rate": "0.25", "last_net": "Model!$E$7"} and s["Model"]["names"] == {"row": "Model!$B$2:$E$2"}
    assert "gone" not in msg and "old_total" not in msg


# ---------------------------------------------------------------- a table
def test_a_column_in_the_middle_of_a_table_gets_a_heading_of_its_own(tmp_path):
    p = make("table", tmp_path)
    was = EB.stored(p)["Summary", "B1"]
    msg = edit(p, ins("C", "Orders"))
    ref, cols = snapshot(p)["Orders"]["tables"]["Orders"]
    ws = openpyxl.load_workbook(p)["Orders"]
    assert ref == "A1:E7" and cols[:2] + cols[3:] == ["Order", "Units", "Price", "Amount"] and cols[2] and len(set(cols)) == 5
    assert ws["C1"].value == cols[2] and cols[2] in msg and len({c.id for c in ws.tables["Orders"].tableColumns}) == 5
    assert ws["E3"].value == "=Orders[[#This Row],[Units]]*Orders[[#This Row],[Price]]" and EB.stored(p)["Summary", "B1"] == was
    p = make("table", tmp_path)                                         # next to it, on either side: no column of the table
    edit(p, ins("E", "Orders"), ins("A", "Orders"))
    assert snapshot(p)["Orders"]["tables"]["Orders"] == ("B1:E7", ["Order", "Units", "Price", "Amount"])


def test_a_column_of_a_table_that_is_read_is_taken_out(tmp_path):
    p = make("table", tmp_path)
    msg = edit(p, out("B", "Orders"))
    f = formulas(p)
    assert snapshot(p)["Orders"]["tables"]["Orders"] == ("A1:C7", ["Order", "Price", "Amount"])
    assert "#REF!" in f["Orders", "C2"] and "Units" not in f["Orders", "C2"] and "Price" in f["Orders", "C2"]
    assert "#REF!" in f["Summary", "B2"] and f["Summary", "B1"] == "=SUM(Orders[Amount])" and "Summary!B2" in msg


def test_the_only_column_of_a_table_stays(tmp_path):
    p = book(tmp_path, [["x", "Item"], [1, "a"], [2, "b"]], lambda wb, ws: ws.add_table(Table(displayName="Items", ref="B1:B3")))
    assert "Items" in refused(p, out("B"))


# ---------------------------------------------------------------- what Excel refuses
@pytest.mark.parametrize("step", [row(3), row(4), row(3, "delete_rows"), row(1, "delete_rows", 3)], ids=str)
def test_an_array_is_not_cut_by_a_row(tmp_path, step):
    p = make("arrays", tmp_path)
    assert "F2:F4" in refused(p, step)


@pytest.mark.parametrize("step", [ins("C"), out("C"), out("A", count=2), row(1, "delete_rows")], ids=str)
def test_an_array_across_is_not_cut_by_a_column(tmp_path, step):
    p = book(tmp_path, [[1, 2, 3, 4], [5, 6, 7, 8]], lambda wb, ws: ws.__setitem__("B4", ArrayFormula("B4:D4", "=B1:D1*B2:D2")))
    if step["op"] == "delete_rows":                                     # a row that isn't in it only moves it
        edit(p, step)
        assert formulas(p)["S", "B3"][0] == "B3:D3"
    else:
        assert "B4:D4" in refused(p, step)


def test_an_array_moves_or_goes_as_one(tmp_path):
    p = make("arrays", tmp_path)
    edit(p, ins("B"), row(1))
    assert formulas(p)["S", "G3"] == ("G3:G5", "=TRANSPOSE(C6:E6*C7:E7)")
    p = make("arrays", tmp_path)
    edit(p, out("F"))
    assert not [k for k in formulas(p) if k[1].startswith("F")]
    p = book(tmp_path, [[1, 2], [3, 4]], lambda wb, ws: ws.__setitem__("D1", ArrayFormula("D1:D1", "=SUM(A1:A2*B1:B2)")))
    edit(p, row(2), ins("B"))                                           # one cell holds it: nothing to cut
    assert formulas(p)["S", "E1"] == ("E1:E1", "=SUM(A1:A3*C1:C3)")


@pytest.mark.parametrize("step", [row(10), row(10, "delete_rows")], ids=str)
def test_a_data_table_is_not_cut(tmp_path, step):
    p = make("arrays", tmp_path)
    assert "data table" in refused(p, step).lower()


@pytest.mark.parametrize("step", [row(3), row(3, "delete_rows"), ins("B"), out("B")], ids=str)
def test_a_pivot_table_is_not_cut(tmp_path, step):
    p = make("pivot", tmp_path)
    assert "pivot" in refused(p, {**step, "sheet": "Pivot"}).lower()


def test_a_pivot_table_follows_its_data_and_its_place(tmp_path):
    p = make("pivot", tmp_path)
    edit(p, ins("B", "Sales"), {"op": "insert_rows", "sheet": "Sales", "row": 3}, ins("A", "Pivot"))
    wb = openpyxl.load_workbook(p)
    pv = wb["Pivot"]._pivots[0]
    assert pv.location.ref == "B1:C4" and pv.cache.cacheSource.worksheetSource.ref == "A1:D6"


def test_nothing_is_pushed_off_the_sheet(tmp_path):
    p = book(tmp_path, [["x", 1], ["y", 2]], lambda wb, ws: ws.__setitem__("XFD1", "end"))
    assert "XFD1" in refused(p, ins("A"))
    p = book(tmp_path, [["x", 1], ["y", 2]], lambda wb, ws: ws.__setitem__("A1048576", "end"))
    assert "A1048576" in refused(p, row(1))
    p = book(tmp_path, [["x", 1], ["y", 2]], lambda wb, ws: ws.__setitem__("XFD1", "end"))
    edit(p, out("B"))                                                   # taking out is fine
    assert at(p, "XFC1") == "end"


# ---------------------------------------------------------------- a what-if table's input
def test_a_data_table_follows_its_input_cell(tmp_path):
    p = make("arrays", tmp_path)
    edit(p, row(1))
    assert formulas(p)["S", "B10"] == ("table", "B10:B12", "B2", None)
    p = make("arrays", tmp_path)
    edit(p, ins("A"))
    assert formulas(p)["S", "C9"] == ("table", "C9:C11", "C1", None)
    p = book(tmp_path, [["a", 1], ["b", 2], ["=B1*B2", 1, 2], [3], [4]], lambda wb, ws: ws.__setitem__("B4", DataTableFormula(ref="B4:C5", dt2D=True, dtr=True, r1="B1", r2="B2")))
    edit(p, row(2))
    assert formulas(p)["S", "B5"] == ("table", "B5:C6", "B1", "B3")


def test_the_input_of_a_data_table_taken_out_is_said(tmp_path):
    p = make("arrays", tmp_path)
    msg, _ = OM.edit_office_file(str(p), [row(1, "delete_rows")], in_place=True)
    assert "data table" in msg.lower() and formulas(p)["S", "B8" if at(p, "A1") == "Loan" else "B9"][2] != "B1"


# ---------------------------------------------------------------- a count typed in a formula
GRID = [["k", "a", "b", "c"], ["x", 10, 20, 30], ["y", 40, 50, 60], ["z", 70, 80, 90]]
# formula in F1, the step, what it must say then
COUNTS = {
    "vlookup, a column in": ('=VLOOKUP("y",A1:D4,3,FALSE)', ins("C"), '=VLOOKUP("y",A1:E4,4,FALSE)'),
    "vlookup, two in": ('=VLOOKUP("y",$A$1:$D$4,4,0)', ins("B", count=2), '=VLOOKUP("y",$A$1:$F$4,6,0)'),
    "vlookup, one out": ('=VLOOKUP("y",A1:D4,4,FALSE)', out("B"), '=VLOOKUP("y",A1:C4,3,FALSE)'),
    "vlookup on whole columns": ('=IFERROR(VLOOKUP("y",A:D,3,FALSE),0)', ins("C"), '=IFERROR(VLOOKUP("y",A:E,4,FALSE),0)'),
    "hlookup, a row in": ('=HLOOKUP("b",A1:D4,3,FALSE)', row(3), '=HLOOKUP("b",A1:D5,4,FALSE)'),
    "index, both ways": ("=INDEX(A1:D4,3,3)", ins("C"), "=INDEX(A1:E4,3,4)"),
    "index, a row in": ("=INDEX(A1:D4,3,3)", row(2), "=INDEX(A1:D5,4,3)"),
    "index of one line": ("=INDEX(A3:D3,3)", ins("B"), "=INDEX(A3:E3,4)"),
    "choosecols": ("=SUM(_xlfn.CHOOSECOLS(B2:D4,1,3))", ins("C"), "=SUM(_xlfn.CHOOSECOLS(B2:E4,1,4))"),
    "offset": ("=OFFSET(A1,2,2)", ins("C"), "=OFFSET(A1,2,3)"),
    "offset, a row in": ("=OFFSET(A1,2,2)", row(2), "=OFFSET(A1,3,2)"),
}
# figures of GRID the small calculator can't give before the step; afterwards LibreOffice has stored them. 24.2 doesn't know CHOOSECOLS yet
KNOWN = {"vlookup on whole columns": (50,), "offset": (50,), "offset, a row in": (50,), "choosecols": (300, None)}             # None: LibreOffice before 24.8 doesn't know it, so the result is left to Excel and that is said; #NAME? would be a wrong one
# the count lies before the change, is worked out, or the range doesn't grow inside: the formula stays as it is but for its range
STAY = {
    "before the new column": ('=VLOOKUP("y",A1:D4,2,FALSE)', ins("C"), '=VLOOKUP("y",A1:E4,2,FALSE)'),
    "match finds it": ('=VLOOKUP("y",A1:D4,MATCH("b",A1:D1,0),FALSE)', ins("C"), '=VLOOKUP("y",A1:E4,MATCH("b",A1:E1,0),FALSE)'),
    "the range moves as one": ("=INDEX(B2:D4,2,2)", ins("A"), "=INDEX(C2:E4,2,2)"),
    "a row doesn't change a column": ('=VLOOKUP("z",A1:D4,3,FALSE)', row(3), '=VLOOKUP("z",A1:D5,3,FALSE)'),
    "another sheet": ('=VLOOKUP("y",Other!A1:D4,3,FALSE)', ins("C"), '=VLOOKUP("y",Other!A1:D4,3,FALSE)'),
    "whole row of an index": ("=SUM(INDEX(A2:D4,0,2))", row(3), "=SUM(INDEX(A2:D5,0,2))"),
}


def with_formula(tmp_path, f):
    p = book(tmp_path, GRID, lambda wb, ws: ws.__setitem__("H1", f), Other=GRID)
    return p, worked_out(p).get(("S", "H1"))


def moved_h1(p):
    return next((c, v) for (s, c), v in formulas(p).items() if s == "S" and isinstance(v, str) and v.startswith("="))


@pytest.mark.parametrize("case", COUNTS)
def test_a_typed_count_still_gives_the_same_figure(tmp_path, case):
    f, step, want = COUNTS[case]
    p, was = with_formula(tmp_path, f)
    msg = edit(p, step)
    cell, got = moved_h1(p)
    assert got == want and cell in msg and worked_out(p).get(("S", cell)) in ((was,) if was is not None else KNOWN[case])


@pytest.mark.parametrize("case", STAY)
def test_a_count_that_is_right_stays(tmp_path, case):
    f, step, want = STAY[case]
    p, was = with_formula(tmp_path, f)
    msg = edit(p, step)
    cell, got = moved_h1(p)
    assert got == want and f"S!{cell}" not in msg
    assert was == "#REF!" or worked_out(p).get(("S", cell)) == was      # the small calculator doesn't know a whole column picked by INDEX


@pytest.mark.parametrize(("f", "step"), [('=INDIRECT("C3")', ins("B")), ('=INDIRECT("C3")', row(2)), ("=INDIRECT(ADDRESS(3,3))", ins("B")), ('=VLOOKUP("y",A1:D4,1+2,FALSE)', ins("C")), ('=VLOOKUP("y",A1:D4,3,FALSE)', out("C"))], ids=str)
def test_what_cant_be_known_is_named_and_left(tmp_path, f, step):
    p, _ = with_formula(tmp_path, f)
    msg = edit(p, step)
    cell, got = moved_h1(p)
    assert cell in msg and got.split("(")[0] == f.split("(")[0]
    if "A1:D4" not in f:
        assert got == f


# ---------------------------------------------------------------- all or nothing
def test_a_step_that_moves_cells_and_cant_be_done_stops_the_whole_call(tmp_path):
    p = book(tmp_path, [["x", 1], ["y", 2], ["Total", "=B1+B2"]])
    new = {"op": "set_cell", "cell": "B1", "value": 9}, {"op": "set_cell", "cell": "C2", "value": 7}
    for bad in (ins("XFE"), ins("B", "Nowhere"), {"op": "insert_columns"}, {"op": "delete_rows", "row": 0}, {"op": "insert_rows", "sheet": "Nowhere", "row": 2}):
        refused(p, new[0], bad, new[1])
    p = make("arrays", tmp_path)
    refused(p, {"op": "set_cell", "sheet": "S", "cell": "B2", "value": 1}, row(3), {"op": "set_cell", "sheet": "S", "cell": "B9", "value": 7})


def test_a_step_that_moves_nothing_and_fails_costs_only_itself(tmp_path):
    p = book(tmp_path, [["x", 1], ["y", 2], ["Total", "=B1+B2"]])
    msg, err = OM.edit_office_file(str(p), [ins("B"), {"op": "set_cell", "cell": "C3", "value": 5}, {"op": "set_cell", "cell": "C1", "value": 4}], in_place=True)
    assert not err and "C3" in msg and at(p, "C1") == 4 and at(p, "C3") == "=C1+C2"


def test_steps_after_a_new_column_name_cells_where_they_are_then(tmp_path):
    p = book(tmp_path, [["Line", 2025, 2026], ["Sales", 10, 11]])
    edit(p, ins("C"), {"op": "set_range", "start": "C1", "values": [["Plan"], [12]]}, {"op": "set_cell", "cell": "D2", "value": 13})
    assert [[c.value for c in r] for r in openpyxl.load_workbook(p).active] == [["Line", 2025, "Plan", 2026], ["Sales", 10, 12, 13]]


# ---------------------------------------------------------------- right files: nothing said, nothing lost
def test_a_column_past_everything_changes_and_says_nothing(tmp_path):
    p = make("appendix", tmp_path)
    was = snapshot(p)
    msg = edit(p, ins("Z", "Model"))
    assert snapshot(p) == was and "re-pointed" not in msg and "#REF!" not in msg


def test_text_that_looks_like_a_cell_is_text(tmp_path):
    rows = [["Q1", "FY26", "A4 paper", "C3"], ["B2", "=\"see C1\"", "=C3!C1", "=T1_total"]]
    p = book(tmp_path, rows, lambda wb, ws: wb.defined_names.__setitem__("T1_total", DefinedName("T1_total", attr_text="S!$A$1")), C3=[[1, 2, 3]])
    edit(p, ins("A"))
    assert [[c.value for c in r][1:] for r in openpyxl.load_workbook(p)["S"]] == rows


def test_a_protected_sheet_is_changed_and_it_is_said(tmp_path):
    p = make("hidden", tmp_path)
    msg = edit(p, ins("B", "Summary"))
    assert "protected" in msg and openpyxl.load_workbook(p)["Summary"].protection.sheet


def test_the_approval_card_says_it(tmp_path):
    from meshpool_harness.agent import core
    p = make("appendix", tmp_path)
    parts, _ = core._xlsx_changes(str(p), [ins("C", "Model")])
    assert "insert a column before column C" in parts
    assert "delete column C" in core._xlsx_changes(str(p), [out("C", "Model")])[0]
    assert any("2 columns" in x and "C" in x for x in core._xlsx_changes(str(p), [ins("C", "Model", 2)])[0])


@pytest.mark.parametrize("name", BOOKS)
def test_in_and_out_again_gives_the_first_workbook(tmp_path, name):
    p = make(name, tmp_path)
    was, (sheet, column) = snapshot(p), BOOKS[name].column
    edit(p, ins(column, sheet, 2))
    assert snapshot(p) != was
    edit(p, out(column, sheet, 2))
    assert snapshot(p) == was


# ---------------------------------------------------------------- LibreOffice does the same
LINES = [("col", 1), ("col", -1), ("row", 1), ("row", -1)]
SKIP = {("table", "col", 1), ("table", "col", -1),        # LibreOffice writes structured references as cells and gives the new column no heading
        ("pivot", "col", -1),                             # it takes the pivot table's field out with its column
        ("arrays", "row", -1)}                            # the input of the data table goes: a test above


@pytest.fixture(scope="module")
def both(tmp_path_factory):
    """{(book, axis, n): (our file, LibreOffice's)}: ours saved again by LibreOffice, so that both are in one hand's writing."""
    why = EB.no_uno()
    if why:
        pytest.skip(why)
    folder, jobs, got = tmp_path_factory.mktemp("both"), [], {}
    for name in BOOKS:
        for axis, n in LINES:
            if (name, axis, n) in SKIP:
                continue
            d = folder / f"{name}{axis}{n}"
            d.mkdir()
            p = make(name, d)
            sheet, line = BOOKS[name].column if axis == "col" else BOOKS[name].row
            theirs, ours = folder / f"{d.name}-theirs.xlsx", folder / f"{d.name}-ours.xlsx"
            src = d / f"first{p.suffix}"
            src.write_bytes(p.read_bytes())
            step = {"op": ("insert_" if n > 0 else "delete_") + ("columns" if axis == "col" else "rows"), "sheet": sheet, "column" if axis == "col" else "row": line}
            msg, err = OM.edit_office_file(str(p), [step], in_place=True)
            jobs.append((src, theirs, sheet, axis, line, n))
            if err:
                got[name, axis, n] = msg, None
            else:
                jobs.append((p, ours, sheet, axis, line, 0))
                got[name, axis, n] = ours, theirs
    EB.by_libreoffice(*jobs)
    return got


@pytest.mark.parametrize("name", BOOKS)
@pytest.mark.parametrize(("axis", "n"), LINES)
def test_libreoffice_does_the_same(both, name, axis, n):
    if (name, axis, n) in SKIP:
        pytest.skip("LibreOffice does this one differently from Excel; the tests above say what Excel does")
    ours, theirs = both[name, axis, n]
    assert theirs is not None, ours
    a, b = snapshot(ours), snapshot(theirs)
    broken = {k for k, v in b["cells"].items() if "#REF!" in str(v)}     # it writes #REF! where Excel writes Inputs!#REF!, and reads that back in small letters
    left_out = broken | {k for k in {**a["cells"], **b["cells"]} if k[0] == "Pivot"}                        # it works the pivot table out again
    assert {k: v for k, v in a["cells"].items() if k not in left_out} == {k: v for k, v in b["cells"].items() if k not in left_out}
    assert all("#REF!" in str(a["cells"][k]).upper() for k in broken)
    assert (a["names"], a["charts"]) == (b["names"], b["charts"])
    for title in openpyxl.load_workbook(theirs, read_only=True).sheetnames:
        assert {k: a[title][k] for k in ("print", "merged", "colours", "lists", "filter")} == {k: b[title][k] for k in ("print", "merged", "colours", "lists", "filter")}, title
