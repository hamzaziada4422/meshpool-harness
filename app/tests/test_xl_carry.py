"""The saver by itself (meshpool_harness/xl_carry.py): the changed workbook goes into the XML that is there, is read back and compared, and what can't be carried is
left to the old way as a whole. The other half of its tests, through the tool, is in test_excel_carry.py."""
import datetime as dt
import re
import zipfile

import openpyxl
import pytest
from openpyxl.comments import Comment
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Font, PatternFill
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation

from meshpool_harness import xl_carry as C
from meshpool_harness import xl_edit as XE
from meshpool_harness import xl_package as PK
from tests import edit_books as EB
from tests.edit_books import cell_xml, edit, make, parts, sheet_part, sheet_xml

SHEET = "xl/worksheets/sheet1.xml"


def book(tmp_path, xml: str, name="b.xlsx", **more):
    """A workbook with one sheet S written as `xml`."""
    wb = openpyxl.Workbook()
    wb.active.title = "S"
    if more.get("epoch"):
        wb.epoch = more["epoch"]
    p = tmp_path / name
    wb.save(p)
    head = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    EB.write(p, {**parts(p), SHEET: (head + xml).encode()})
    return p


def cells(data: str, tail="") -> str:
    return f'<worksheet xmlns="{PK.MAIN}"><sheetData>{data}</sheetData>{tail}</worksheet>'


def carry(p, change, **kw):
    """`change` made on the workbook p and saved into its own parts: (what the saver says, its parts before, after)."""
    was = p.read_bytes()
    before = parts(p)
    wb, keep = XE.open_book(p)
    change(wb)
    keep()
    got = C.save(was, wb, p, **kw)
    return got, before, parts(p)


def ok(p, change, *changed):
    got, was, now = carry(p, change)
    assert got.ok, got.why
    assert {n for n in was.keys() | now.keys() if was.get(n) != now.get(n)} == set(changed)
    return got


# ---------------------------------------------------------------- the ways a sheet can be written
def test_rows_and_cells_without_an_address(tmp_path):
    p = book(tmp_path, cells("<row><c><v>1</v></c><c><v>2</v></c></row><row><c><v>3</v></c></row><row r='7'><c r='B7'><v>4</v></c></row>"))
    ok(p, lambda wb: wb["S"].__setitem__("B2", 9), SHEET)
    ws = openpyxl.load_workbook(p)["S"]
    assert [ws[x].value for x in ("A1", "B1", "A2", "B2", "B7")] == [1, 2, 3, 9, 4]


def test_single_quotes_remarks_and_line_breaks_in_the_xml(tmp_path):
    p = book(tmp_path, cells("<row r='1' spans='1:2'>\n  <c r='A1'\n t='str'><v>x</v></c>\n  <c r='B1'><v>2</v></c>\n</row>").replace("<sheetData>", "<!-- made by hand --><sheetData>"))
    ok(p, lambda wb: wb["S"].__setitem__("B1", 5), SHEET)
    x = sheet_xml(p, "S")
    assert "<!-- made by hand -->" in x and "<c r='A1'\n t='str'><v>x</v></c>" in x and openpyxl.load_workbook(p)["S"]["B1"].value == 5


def test_an_empty_sheet_gets_its_first_cell(tmp_path):
    p = book(tmp_path, f'<worksheet xmlns="{PK.MAIN}"><dimension ref="A1"/><sheetData/><pageMargins left="1" right="1" top="1" bottom="1" header="0" footer="0"/></worksheet>')
    ok(p, lambda wb: wb["S"].__setitem__("C3", "first"), SHEET)
    assert openpyxl.load_workbook(p)["S"]["C3"].value == "first" and '<dimension ref="A1:C3"/>' in sheet_xml(p, "S")


@pytest.mark.parametrize(("value", "want"), [(True, True), (False, False), (0, 0), (-0.1, -0.1), (0.1 + 0.2, 0.1 + 0.2), (1e21, 1e21), (12345678901234567, 12345678901234567), ("  two  spaces ", "  two  spaces "),
                                             ("a\nb & <c> \"d\"", "a\nb & <c> \"d\""), ("مرحبا", "مرحبا"), ("#N/A", "#N/A"), ("=A1&\"<>\"", "=A1&\"<>\""), (dt.datetime(2026, 3, 5, 13, 30), dt.datetime(2026, 3, 5, 13, 30)), (dt.date(2026, 3, 5), dt.datetime(2026, 3, 5))])
def test_every_kind_of_content(tmp_path, value, want):
    p = book(tmp_path, cells('<row r="1"><c r="A1"><v>1</v></c><c r="B1" t="e"><v>#REF!</v></c><c r="C1" t="b"><v>1</v></c><c r="D1"/></row>'))
    got, _, _ = carry(p, lambda wb: wb["S"].__setitem__("D1", value))
    assert got.ok, got.why
    ws = openpyxl.load_workbook(p)["S"]
    assert ws["D1"].value == want and type(ws["D1"].value) is type(want)
    assert (ws["B1"].value, ws["B1"].data_type, ws["C1"].value) == ("#REF!", "e", True)


def test_dates_that_count_from_1904(tmp_path):
    from openpyxl.utils.datetime import CALENDAR_MAC_1904
    p = book(tmp_path, cells('<row r="1"><c r="A1"><v>1</v></c></row>'), epoch=CALENDAR_MAC_1904)
    got, _, _ = carry(p, lambda wb: wb["S"].__setitem__("A1", dt.datetime(2026, 1, 1)))
    assert got.ok, got.why
    assert "<v>44561</v>" in cell_xml(p, "S")["A1"] and openpyxl.load_workbook(p)["S"]["A1"].value == dt.datetime(2026, 1, 1)


SHARED = ('<row r="1"><c r="A1"><v>1</v></c><c r="B1"><f t="shared" ref="B1:B4" si="0">A1*2</f><v>2</v></c></row><row r="2"><c r="A2"><v>2</v></c><c r="B2"><f t="shared" si="0"/><v>4</v></c></row>'
          '<row r="3"><c r="A3"><v>3</v></c><c r="B3"><f t="shared" si="0"/><v>6</v></c></row><row r="4"><c r="A4"><v>4</v></c><c r="B4"><f t="shared" si="0"/><v>8</v></c></row>')


@pytest.mark.parametrize(("cell", "value", "alone"), [("B1", 5, True), ("B1", None, True), ("B1", "=A1*3", True), ("B2", 7, False), ("A1", 9, False)])
def test_shared_formulas_are_written_out_only_when_the_first_one_changes(tmp_path, cell, value, alone):
    p = book(tmp_path, cells(SHARED))
    ok(p, lambda wb: wb["S"].__setitem__(cell, value), SHEET)
    ws = openpyxl.load_workbook(p)["S"]
    assert ws[cell].value == value and [ws[c].value for c in ("B3", "B4")] == ["=A3*2", "=A4*2"]
    assert ('t="shared"' not in sheet_xml(p, "S")) == alone


def test_a_shared_formula_that_is_painted_stays_shared(tmp_path):
    p = book(tmp_path, cells(SHARED))
    ok(p, lambda wb: setattr(wb["S"]["B1"], "font", Font(bold=True)), SHEET, "xl/styles.xml")
    assert sheet_xml(p, "S").count('t="shared"') == 4 and openpyxl.load_workbook(p)["S"]["B1"].font.b


# ---------------------------------------------------------------- what stands beside the cells
def test_names_rules_lists_merges_and_print_areas(tmp_path):
    p = make("appendix", tmp_path)

    def change(wb):
        ws = wb["Inputs"]
        wb.defined_names["Rate_of_tax"] = DefinedName("Rate_of_tax", attr_text="Inputs!$B$4")
        ws.conditional_formatting.add("B2:B5", CellIsRule(operator="lessThan", formula=["0"], fill=PatternFill("solid", bgColor="FFC7CE")))
        lst = DataValidation(type="list", formula1='"Low,High"')
        lst.add("D2")
        ws.add_data_validation(lst)
        ws.merge_cells("D4:E4")
        ws.print_area = "A1:B6"
        ws.freeze_panes = "B2"
        ws.sheet_view.zoomScale = 85
        ws["A2"].hyperlink = "https://example.com/a?b=1&c=2"
        ws.sheet_properties.tabColor = "1F4E79"
    got, was, now = carry(p, change)
    assert got.ok, got.why
    assert {n for n in was if was[n] != now[n]} <= {SHEET, "xl/workbook.xml", "xl/styles.xml"} and set(now) - set(was) <= {"xl/worksheets/_rels/sheet1.xml.rels"}
    wb = openpyxl.load_workbook(p)
    ws = wb["Inputs"]
    assert wb.defined_names["Rate_of_tax"].attr_text == "Inputs!$B$4" and str(ws.merged_cells) == "D4:E4" and ws.print_area == "'Inputs'!$A$1:$B$6" and ws.freeze_panes == "B2"
    assert ws["A2"].hyperlink.target == "https://example.com/a?b=1&c=2" and ws.data_validations.dataValidation[-1].formula1 == '"Low,High"'
    names = [t.name for t in PK.children(sheet_xml(p, "Inputs"))]
    assert names == sorted(names, key=C._ORDER.get) and "<row" in PK.split_cells(sheet_xml(p, "Inputs"))[1]
    assert [r.dxf.fill.bgColor.rgb for cf in ws.conditional_formatting for r in cf.rules][-1] == "00FFC7CE"


def test_each_can_be_taken_away_again(tmp_path):
    p = make("appendix", tmp_path)
    was = parts(p)

    def add(wb):
        ws = wb["Summary"]
        ws["B2"].comment = Comment("Why\nso?", "Sara")
        ws.merge_cells("D4:E4")
        ws["A2"].hyperlink = "#Inputs!A1"
        wb.defined_names["Tmp"] = DefinedName("Tmp", attr_text="Inputs!$B$4")

    def remove(wb):
        ws = wb["Summary"]
        ws["B2"].comment = None
        ws.unmerge_cells("D4:E4")
        ws["A2"].hyperlink = None
        del wb.defined_names["Tmp"]
    got, _, _ = carry(p, add)
    assert got.ok, got.why
    c = openpyxl.load_workbook(p)["Summary"]["B2"].comment
    assert (c.text, c.author) == ("Why\nso?", "Sara")
    got, _, now = carry(p, remove)
    assert got.ok, got.why
    ws = openpyxl.load_workbook(p)["Summary"]
    assert ws["B2"].comment is None and not ws.merged_cells and ws["A2"].hyperlink is None and "Note" not in now["xl/drawings/vmlDrawing1.vml"].decode()
    assert all(now[n] == was[n] for n in was if n not in ("xl/workbook.xml", "[Content_Types].xml", sheet_part(p, "Summary")))


def test_cells_that_are_parted_again_moved_nothing(tmp_path):
    p = book(tmp_path, cells('<row r="1"><c r="A1"><v>1</v></c><c r="B1"/></row><row r="2"><c r="A2"/><c r="B2"/></row>', '<mergeCells count="1"><mergeCell ref="A1:B2"/></mergeCells>'))
    ok(p, lambda wb: wb["S"].unmerge_cells("A1:B2"), SHEET)
    assert "mergeCell" not in sheet_xml(p, "S")


def test_one_column_of_a_group_gets_its_own_width(tmp_path):
    p = book(tmp_path, f'<worksheet xmlns="{PK.MAIN}"><cols><col min="2" max="6" width="11.5" customWidth="1" outlineLevel="1"/></cols><sheetData><row r="1"><c r="A1"><v>1</v></c></row></sheetData></worksheet>')

    def change(wb):
        XE.set_width(wb["S"], "D", 30) if hasattr(XE, "set_width") else _width(wb["S"], "D", 30)
    ok(p, change, SHEET)
    got = [(a["min"], a["max"], float(a["width"]), a["outlineLevel"]) for t in re.findall(r"<col [^>]*>", sheet_xml(p, "S")) for a in [PK.attrs(t)]]
    assert got == [("2", "3", 11.5, "1"), ("4", "4", 30.0, "1"), ("5", "6", 11.5, "1")]


def _width(ws, col, width):
    """One column out of a group, as the steps of an edit do it."""
    from copy import copy

    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.dimensions import ColumnDimension
    g = ws.column_dimensions["B"]
    for i in range(2, 7):
        d = ColumnDimension(ws, index=get_column_letter(i), width=g.width, outlineLevel=g.outlineLevel, min=i, max=i)
        d._style = copy(g._style)
        ws.column_dimensions[get_column_letter(i)] = d
    ws.column_dimensions[col].width = width


def test_a_new_sheet_in_front_moves_the_names_that_belong_to_a_sheet(tmp_path):
    p = make("appendix", tmp_path)

    def area(wb):
        wb["Model"].print_area = "A1:D7"
        wb["Model"].print_title_rows = "1:1"
    assert carry(p, area)[0].ok
    got, was, now = carry(p, lambda wb: wb.create_sheet("Cover & notes", 0).__setitem__("A1", "Hello"))
    assert got.ok, got.why
    wb = openpyxl.load_workbook(p)
    assert wb.sheetnames == ["Cover & notes", "Inputs", "Model", "Summary"] and wb["Model"].print_area == "'Model'!$A$1:$D$7" and wb["Model"].print_title_rows == "$1:$1" and wb["Inputs"].print_area == ""
    assert wb["Cover & notes"]["A1"].value == "Hello" and all(was[n] == now[n] for n in was if "sheets/sheet" in n)


def test_a_table_column_gets_a_new_name(tmp_path):
    p = make("table", tmp_path)
    msg = edit(p, {"op": "set_cell", "sheet": "Orders", "cell": openpyxl.load_workbook(p)["Orders"].tables.values().__iter__().__next__().ref.split(":")[0], "value": "Order no"})
    tab = next(iter(openpyxl.load_workbook(p)["Orders"].tables.values()))
    assert tab.tableColumns[0].name == "Order no" and "Changed" in msg and "xl/tables/table1.xml" in parts(p)


def test_the_order_of_calculation_loses_only_the_cell_without_a_formula(tmp_path):
    p = make("appendix", tmp_path)
    x = parts(p)
    refs = [PK.attrs(t) for t in re.findall(r"<c [^>]*>", x["xl/calcChain.xml"].decode())]
    got, _, now = carry(p, lambda wb: wb["Model"].__setitem__("C2", 5))
    assert got.ok, got.why
    left = [PK.attrs(t) for t in re.findall(r"<c [^>]*>", now["xl/calcChain.xml"].decode())]
    assert len(left) == len(refs) - 1 and not any(a["r"] == "C2" and a.get("i") == "2" for a in left)


def test_an_edit_after_an_edit(tmp_path):
    """Heights stand among the cells, a cell under a merged one has no look openpyxl reads, a blank result stays blank: each made the second save give up."""
    p = make("tracker", tmp_path)
    say = [carry(p, change)[0] for change in (
        lambda wb: setattr(wb["By type"].row_dimensions[3], "height", 33), lambda wb: wb.create_sheet("New"), lambda wb: wb["By type"].__setitem__("A3", None), lambda wb: wb["By type"].__setitem__("A3", "Rent"),
        lambda wb: wb["By type"].merge_cells("F1:G2"), lambda wb: [setattr(c, "font", Font(size=14)) for r in wb["By type"]["F1:G2"] for c in r], lambda wb: wb["New"].__setitem__("B2", 1))]
    assert all(g.ok for g in say), [g.why for g in say]
    assert openpyxl.load_workbook(p)["By type"].row_dimensions[3].height == 33


def test_what_stands_beside_the_cells_is_in_the_order_the_format_wants(tmp_path):
    """Excel calls a sheet damaged whose elements stand in another order; the other programs don't mind."""
    p = make("tracker", tmp_path)

    def change(wb):
        ws = wb.create_sheet("All")
        ws["A1"] = 5
        ws["A1"].comment, ws["A1"].hyperlink = Comment("x", "y"), "https://example.com"
        ws.column_dimensions["A"].width, ws.freeze_panes, ws.print_options.gridLines, ws.page_setup.orientation = 30, "B2", True, "landscape"
        ws.merge_cells("C1:D1")
        ws.conditional_formatting.add("A1:A9", CellIsRule(operator="lessThan", formula=["0"], font=Font(bold=True)))
        lst = DataValidation(type="whole", formula1="1", formula2="9")
        lst.add("A1")
        ws.add_data_validation(lst)
        ws.auto_filter.ref, ws.protection.sheet, ws.oddFooter.center.text = "A1:A9", True, "Page &P"
    got, _, _ = carry(p, change)
    assert got.ok, got.why
    names = [t.name for t in PK.children(sheet_xml(p, "All"))]
    assert names == sorted(names, key=C._ORDER.get) and len(set(names)) == len(names) and {"cols", "mergeCells", "hyperlinks", "legacyDrawing", "sheetProtection", "headerFooter"} <= set(names)


# ---------------------------------------------------------------- nothing changed, nothing written
@pytest.mark.parametrize("name", EB.BOOKS)
def test_an_untouched_workbook_is_the_same_bytes(tmp_path, name):
    got, was, now = carry(make(name, tmp_path), lambda wb: None)
    assert got == (True, "", set(), [], set(), []) and was == now


@pytest.mark.parametrize("name", EB.BOOKS)
def test_a_workbook_openpyxl_saved_again_changes_nothing_either(tmp_path, name):
    """write_cells saves the whole workbook anew; what that does to it by itself is no change of the person's."""
    p = make(name, tmp_path)
    was = p.read_bytes()
    wb, keep = XE.open_book(p)
    keep()
    wb.save(tmp_path / "again.xlsx")
    got = C.save(was, openpyxl.load_workbook(tmp_path / "again.xlsx", rich_text=True), tmp_path / "out.xlsx", settled=True)
    assert got.ok and not got.parts, got


# ---------------------------------------------------------------- what can't be carried is left alone as a whole
@pytest.mark.parametrize(("name", "change"), [
    ("a sheet is gone", lambda wb: wb.remove(wb["Summary"])), ("the sheets stand in another order", lambda wb: wb.move_sheet("Summary", -2)), ("rows moved", lambda wb: wb["Model"].insert_rows(3)),
    ("columns moved", lambda wb: wb["Model"].delete_cols(2)), ("a picture or a chart is new", lambda wb: wb["Inputs"].add_chart(__import__("openpyxl.chart", fromlist=["x"]).BarChart(), "F2")),
    ("the workbook is locked", lambda wb: setattr(wb.security, "lockStructure", True))])
def test_what_it_doesnt_know_is_not_half_done(tmp_path, name, change):
    p = make("appendix", tmp_path)
    data = p.read_bytes()
    got, _, _ = carry(p, change)
    assert not got.ok and got.why and p.read_bytes() == data


@pytest.mark.parametrize("fault", ["another value", "another cell lost", "a look lost", "a width lost", "in the wrong place"])
def test_a_fault_in_the_saver_is_caught_and_the_old_way_is_taken(tmp_path, monkeypatch, fault):
    """The new file is read back and compared: a fault planted in the writer never reaches the person's file, and the edit is done all the same."""
    p = make("appendix", tmp_path)
    if fault == "another value":
        real = C._figure
        monkeypatch.setattr(C, "_figure", lambda v: real(v + 1 if isinstance(v, (int, float)) and not isinstance(v, bool) else v))
    elif fault == "another cell lost":
        real = C._Edit._data
        monkeypatch.setattr(C._Edit, "_data", lambda *a: re.sub(r'<c r="B3".*?</c>', "", real(*a), count=1))
    elif fault == "a look lost":
        monkeypatch.setattr(C._Styles, "number", lambda self, look: 0)
    elif fault == "in the wrong place":                              # openpyxl reads it all the same, Excel calls the file damaged
        monkeypatch.setattr(C, "_put", lambda xml, name, new, order: PK.append(xml, new))
    else:
        monkeypatch.setattr(C._Edit, "_cols", lambda self, xml, *a: xml)
    step = {"another value": {"op": "set_cell", "sheet": "Inputs", "cell": "B2", "value": 1234}, "another cell lost": {"op": "set_cell", "sheet": "Inputs", "cell": "B2", "value": 1234},
            "a look lost": {"op": "set_format", "sheet": "Inputs", "range": "B2", "bold": True}, "a width lost": {"op": "set_column_width", "sheet": "Inputs", "column": "A", "width": 41}, "in the wrong place": {"op": "set_column_width", "sheet": "Inputs", "column": "A", "width": 41}}[fault]
    was, b3 = p.read_bytes(), openpyxl.load_workbook(p)["Inputs"]["B3"].value
    wb, _ = XE.open_book(p)
    ws = wb["Inputs"]
    if fault == "a look lost":
        ws["B2"].font = Font(bold=True)
    elif fault in ("a width lost", "in the wrong place"):
        ws.column_dimensions["A"].width = 41
    else:
        ws["B2"] = 1234
    got = C.save(was, wb, tmp_path / "none.xlsx")
    assert not got.ok and got.why.startswith("read back") and not (tmp_path / "none.xlsx").exists()
    assert "Changed" in edit(p, step)
    ws = openpyxl.load_workbook(p)["Inputs"]
    assert ws["B3"].value == b3 and (ws["B2"].value == 1234 or ws["B2"].font.b or ws.column_dimensions["A"].width == 41)


def test_a_file_saved_by_libreoffice(tmp_path):
    p = make("appendix", tmp_path)
    if EB.no_uno():
        pytest.skip(EB.no_uno())
    from meshpool_harness import lo_session, office_runtime
    made = lo_session.convert(office_runtime.find_soffice(), str(p), "xlsx", str(tmp_path / "lo"), 60)
    was = parts(made)
    msg = edit(made, {"op": "set_cell", "sheet": "Inputs", "cell": "B2", "value": 1234})
    now = parts(made)
    assert "Changed" in msg and {n for n in was.keys() | now.keys() if was.get(n) != now.get(n)} <= {n for n in was if n.startswith("xl/worksheets/sheet")}
    assert openpyxl.load_workbook(made)["Inputs"]["B2"].value == 1234


# ---------------------------------------------------------------- results
def _rests(formula, cell="A1", **more):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "S"
    wb.create_sheet("T")["A1"] = 1
    for r in range(1, 6):
        ws.cell(r, 1, r)
    ws["H1"] = formula
    for n, text in more.items():
        (wb["T"] if n == "Own" else wb).defined_names[n] = DefinedName(n, attr_text=text)
    from openpyxl.utils.cell import coordinate_to_tuple
    return (1, 8) in C.rests_on(wb, {"S": {coordinate_to_tuple(cell)}}, set()).get("S", set())


@pytest.mark.parametrize(("formula", "more"), [("=A1", {}), ("=$A$1*2", {}), ("=SUM(A:A)", {}), ("=SUM(1:3)", {}), ("=SUM(A1:A5000)", {}), ("=S!A1", {}), ("='S'!A1", {}), ("=INDIRECT(\"A\"&1)", {}), ("=OFFSET(T!A1,0,0)", {}),
                                               ("=Rate*2", {"Rate": "S!$A$1"}), ("=Twice", {"Twice": "Rate*2", "Rate": "S!$A$1"}), ("=SUM(B1:INDEX(T!A:A,3))", {}), ("=T!Own+1", {"Own": "S!$A$1"}), ("=SUMIF(T!B1:B5,1,A1)", {}), ("=SUM(S:T!A1)", {}), ("=A3:INDEX(A:A,1)", {})])
def test_a_result_that_could_rest_on_the_cell_goes(formula, more):
    assert _rests(formula, **more)


@pytest.mark.parametrize("formula", ["=A2", "=T!A1", "=SUM(A2:A5)", "=SUM(B:B)", "=SUM(2:3)", "=\"A1\"", "=LEN(\"INDIRECT(A1)\")", "=1+1"])
def test_a_result_that_doesnt_stays(formula):
    assert not _rests(formula)


def test_a_formula_only_excel_knows_holds_its_result_for_those_that_read_it(tmp_path):
    """Price and Fees come from an add-in and were filled down, so all but the first lean on its text; the ones beside them read them. A change of the units leaves
    the prices alone, and the values come out from them, not from the #NAME? LibreOffice gives."""
    if EB.no_uno():
        pytest.skip(EB.no_uno())
    p = book(tmp_path, cells("".join(f'<row r="{r}"><c r="A{r}"><v>{r}</v></c><c r="B{r}"><f t="shared" ' + ('ref="B1:B3" si="0">BDP("X"&amp;A1,"PX")</f>' if r == 1 else 'si="0"/>') + f'<v>{r * 100}</v></c>'
                                     f'<c r="C{r}"><v>2</v></c><c r="D{r}"><f>B{r}*C{r}</f><v>{r * 200}</v></c></row>' for r in (1, 2, 3))))
    was = cell_xml(p, "S")
    msg = edit(p, {"op": "set_range", "sheet": "S", "start": "C2", "values": [[5], [5]]})
    now, vals = cell_xml(p, "S"), openpyxl.load_workbook(p, data_only=True)["S"]
    assert [vals[f"D{r}"].value for r in (1, 2, 3)] == [200, 1000, 1500] and all(now[f"B{r}"] == was[f"B{r}"] for r in (1, 2, 3)) and "#NAME?" not in msg


@pytest.mark.parametrize("how", ["edit tool", "write_cells"])
def test_formulas_that_never_had_a_result_get_one(tmp_path, monkeypatch, how):
    """A script wrote the workbook, so no formula has a result. A change that none of them reads gives them theirs all the same."""
    if EB.no_uno():
        pytest.skip(EB.no_uno())
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setattr(O._CALL, "project", str(tmp_path), raising=False)
    wb = openpyxl.Workbook()
    wb.active.title = "S"
    wb["S"]["A1"], wb["S"]["B1"], wb["S"]["B2"] = 2, "=A1*3", "=B1&\" pcs\""
    p = tmp_path / "script.xlsx"
    wb.save(p)
    if how == "edit tool":
        edit(p, {"op": "set_cell", "sheet": "S", "cell": "D9", "value": "note"})
    else:
        said = O.write_cells(str(p), "S", [{"ref": "D9", "value": "note"}])
        assert not said[1] and "Did not" not in said[0], said
    got = openpyxl.load_workbook(p, data_only=True)["S"]
    assert (got["B1"].value, got["B2"].value, got["D9"].value) == (6, "6 pcs", "note")


# ---------------------------------------------------------------- the file as a package
def test_the_package_keeps_what_it_doesnt_write(tmp_path):
    p = make("rich", tmp_path)
    k = PK.Package(p.read_bytes())
    assert k.changed() == [] and k.sheet_part("Model") == sheet_part(p, "Model") and k.sheet_part("Nowhere") == ""
    k.write(k.book, k.read(k.book))
    assert k.changed() == []
    k.save(tmp_path / "x.xlsx")
    assert parts(tmp_path / "x.xlsx") == parts(p) and [i.filename for i in zipfile.ZipFile(tmp_path / "x.xlsx").infolist()] == [i.filename for i in zipfile.ZipFile(p).infolist()]


@pytest.mark.parametrize("name", EB.BOOKS)
def test_a_good_workbook_is_not_called_unreadable(tmp_path, name):
    assert PK.unreadable(make(name, tmp_path)) == ""


def test_a_part_that_is_cut_off_is_called_damaged(tmp_path):
    p = make("appendix", tmp_path)
    data = p.read_bytes()
    (tmp_path / "half.xlsx").write_bytes(data[:len(data) // 2])
    assert PK.unreadable(tmp_path / "half.xlsx").startswith("half.xlsx is damaged")
    (tmp_path / "doc.xlsx").write_bytes(b"PK\x03\x04 not a zip")
    assert "damaged" in PK.unreadable(tmp_path / "doc.xlsx")
