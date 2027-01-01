"""Edits of a workbook: what the first round of review found beside rolls and new lines. Each book is the smallest that shows the fault, and each rule has right files that it leaves alone."""
from __future__ import annotations

import re
import zipfile

import openpyxl
import pytest
from openpyxl.chart import LineChart, Reference
from openpyxl.styles import Border, Side

from meshpool_harness.agent import office_mcp_server as OM
from tests import audit_books as AB
from tests.edit_books import as_excel, edit, formulas, parts, refused, sheet_xml, write
from tests.test_excel_roll import saved


def put(p, cell, value, sheet="S"):
    return edit(p, {"op": "set_cell", "sheet": sheet, "cell": cell, "value": value})


def at(p, cell, sheet="S"):
    return openpyxl.load_workbook(p)[sheet][cell].value


# ---------------------------------------------------------------- what somebody types
def sales(tmp_path, corner="USD k", fmt="#,##0"):
    wb = AB.book(S=[[corner, 2025, 2026], ["Sales", 1200, 1300], ["Units", 150000, 160000], ["Staff", 1150, 1180], ["Price", 8, 8.5], ["Profit", "=B2*.2", "=C2*.2"], ["Sold", "=B3*B5", "=C3*C5"], ["Pay", "=B4*2", "=C4*2"]])
    for r in (2, 3, 4):
        for c in "BC":
            wb["S"][f"{c}{r}"].number_format = fmt
    return saved(tmp_path, wb)


@pytest.mark.parametrize("value", ["EGP 500", "€2m", "EGP 1.5m", "500 EUR"])
def test_an_amount_in_another_currency_is_not_written(tmp_path, value):
    msg = refused(sales(tmp_path), {"op": "set_cell", "sheet": "S", "cell": "B2", "value": value})
    assert "the figures here are in USD" in msg


@pytest.mark.parametrize("value, got", [("USD 1,500,000", 1500), ("$1.5m", 1500), ("$1,400", 1400), ("1,400", 1400), ("1.5 million", 1500), (1400, 1400)])
def test_an_amount_in_the_currency_of_the_sheet_is_put_in_its_unit(tmp_path, value, got):
    p = sales(tmp_path)
    put(p, "B2", value)
    assert at(p, "B2") == got


@pytest.mark.parametrize("cell, value, got", [("B3", "150k", 150000), ("B3", "0.15m", 150000), ("B4", "1.2k", 1200), ("B2", "1.5m", 1500), ("B2", "1500k", 1500)])
def test_the_unit_in_the_corner_is_not_that_of_pieces_and_people(tmp_path, cell, value, got):
    p = sales(tmp_path, "$000")
    msg = put(p, cell, value)
    assert at(p, cell) == got and "written as given" not in msg


def test_a_scale_that_stands_apart_from_its_currency_counts(tmp_path):
    p = saved(tmp_path, AB.book(S=[["USD in millions, prices at 30 Dec 2026"], ["Company", "Net debt"], ["Alpha", 145], ["Beta", 210], ["Sum", "=B3+B4"]]))
    put(p, "B3", "150m")
    assert at(p, "B3") == 150


@pytest.mark.parametrize("value, got", [("8.5x", 8.5), ("8,5x", 8.5), ("x8.5", 8.5), ("9.0 x", 9), ("9×", 9), ("1e1", 10)])
def test_a_multiple_is_a_number(tmp_path, value, got):
    wb = AB.book(S=[["Exit multiple", 8], ["EBITDA", 50], ["Value", "=B1*B2"]])
    wb["S"]["B1"].number_format = '0.0"x"'
    p = saved(tmp_path, wb)
    put(p, "B1", value)
    assert at(p, "B1") == got


def test_basis_points_and_indian_grouping(tmp_path):
    wb = AB.book(S=[["Margin", .02], ["Sales", 1200000], ["Cost", "=B1*B2"]])
    wb["S"]["B1"].number_format = "0.00%"
    p = saved(tmp_path, wb)
    assert "0.25%" in put(p, "B1", "25 bps")
    put(p, "B2", "12,34,567")
    assert at(p, "B1") == .0025 and at(p, "B2") == 1234567


def test_words_over_a_figure_that_formulas_read_are_not_written(tmp_path):
    p = sales(tmp_path)
    msg = refused(p, {"op": "set_cell", "sheet": "S", "cell": "B3", "value": "150 units"})
    assert "is text and not a number" in msg


def test_texts_that_are_meant_stay_texts(tmp_path):
    wb = AB.book(S=[["Code", "00123", "=B1"], ["Note", "x"], ["Unit", 12], ["Rate", 5, "=B4*2"], ["Year", 2026, "=B5+1"]])
    wb["S"]["B1"].number_format = "@"
    p = saved(tmp_path, wb)
    for cell, v in (("B1", "00456"), ("B2", "8.5x"), ("B3", "12 pcs"), ("B4", "n/a"), ("B5", "2026E"), ("D1", "1e5")):
        put(p, cell, v)
        assert at(p, cell) == v


# ---------------------------------------------------------------- what a step says and isn't read
@pytest.mark.parametrize("step, field", [
    ({"op": "insert_columns", "column": "B", "values": [1, 2]}, "values"), ({"op": "insert_columns", "column": "B", "header": "Plan"}, "header"),
    ({"op": "insert_rows", "row": 2, "values": ["Milk", 3]}, "values"), ({"op": "delete_rows", "row": 2, "keep": True}, "keep")])
def test_a_field_that_a_step_does_not_read_is_named(tmp_path, step, field):
    p = saved(tmp_path, AB.book(S=[["a", 1, 2], ["b", 3, 4], ["c", 5, 6]]))
    msg, err = OM.edit_office_file(str(p), [{"sheet": "S", **step}], in_place=True)
    assert not err and "Not done" in msg and f"`{field}`" in msg.partition("Not done")[2]


@pytest.mark.parametrize("step, cell", [({"op": "insert_columns", "column": "B", "position": "after"}, "D1"), ({"op": "insert_columns", "column": "B", "position": "before"}, "C1"),
                                        ({"op": "insert_rows", "row": 1, "position": "below"}, "B1"), ({"op": "insert_rows", "row": 1, "position": "above"}, "B2")])
def test_the_side_a_line_goes_in_on(tmp_path, step, cell):
    p = saved(tmp_path, AB.book(S=[["a", 1, 2], ["b", 3, 4]]))
    edit(p, {"sheet": "S", **step})
    assert at(p, cell) == (2 if cell == "D1" else 1)


@pytest.mark.parametrize("op, where", [("insert_columns", {"column": "B"}), ("insert_rows", {"row": 1}), ("delete_rows", {"row": 1})])
def test_no_lines_is_nothing_to_do(tmp_path, op, where):
    assert "nothing to do" in refused(saved(tmp_path, AB.book(S=[["a", 1, 2], ["b", 3, 4]])), {"op": op, "sheet": "S", "count": 0, **where})


def test_lists_within_lists_without_end_are_refused(tmp_path):
    v = [1]
    for _ in range(3000):
        v = [v]
    assert "too deep" in refused(saved(tmp_path, AB.book(S=[["a", 1]])), {"op": "set_range", "sheet": "S", "start": "D1", "values": v})


def test_a_column_on_one_sheet_of_a_model_is_said_to_part_the_periods(tmp_path):
    def two():
        return saved(tmp_path, AB.book(P=[["", 2025, 2026, 2027], ["Sales", 1, 2, 3]], C=[["", "=P!B1", "=P!C1", "=P!D1"], ["Cash", "=P!B2", "=P!C2", "=P!D2"]], N=[["a", "b", "c"], ["d", 1, 2]]))
    assert "stands in another column on P than on C" in edit(two(), {"op": "insert_columns", "sheet": "P", "column": "C"})
    for step in ({"sheet": "N", "column": "B"}, {"sheet": "P", "column": "E"}):
        assert "another column" not in edit(two(), {"op": "insert_columns", **step})


# ---------------------------------------------------------------- the file somebody else saves meanwhile
def test_a_save_made_while_the_results_are_worked_out_stays(tmp_path, monkeypatch):
    from meshpool_harness import office_runtime, xl_cut
    p = saved(tmp_path, AB.book(S=[["a", 1], ["b", "=B1*2"]]))

    def meanwhile(path, *a, **kw):
        wb = openpyxl.load_workbook(path)
        wb["S"]["D9"] = "typed by a person"
        wb.save(path)
        return {"S": {(2, 2): 10}}, []
    monkeypatch.setattr(office_runtime, "unavailable_reason", lambda: "")
    monkeypatch.setattr(xl_cut, "_calculate", meanwhile)
    msg, err = OM.edit_office_file(str(p), [{"op": "set_cell", "sheet": "S", "cell": "B1", "value": 5}], in_place=True)
    assert at(p, "D9") == "typed by a person" and "Another program saved" in msg
    assert err and "B1 set" not in msg                    # the other save may have taken the change with it, so it isn't called made


def test_a_save_made_while_the_change_is_made_is_not_written_over(tmp_path, monkeypatch):
    p = saved(tmp_path, AB.book(S=[["a", 1], ["b", "=B1*2"]]))
    real = OM._carry_into

    def slow(*a, **kw):
        wb = openpyxl.load_workbook(p)
        wb["S"]["D9"] = "typed by a person"
        wb.save(p)
        return real(*a, **kw)
    monkeypatch.setattr(OM, "_carry_into", slow)
    msg, err = OM.edit_office_file(str(p), [{"op": "set_cell", "sheet": "S", "cell": "B1", "value": 5}], in_place=True)
    assert err and at(p, "D9") == "typed by a person" and at(p, "B1") == 1 and "another program saved the file" in msg


# ---------------------------------------------------------------- what stays as it is in the file
@pytest.mark.parametrize("widths", [dict(A=12, B=13, C=13, D=16), dict(A=12, B=10, C=13, D=16), dict(C=13)])
def test_a_width_of_thirteen_is_a_width(tmp_path, widths):
    wb = AB.book(S=[["Q", "a", "b", "c"], ["x", 1, 2, 3]])
    for c, w in widths.items():
        wb["S"].column_dimensions[c].width = w
    p = saved(tmp_path, wb)
    was = parts(p)
    msg = edit(p, {"op": "insert_columns", "sheet": "S", "column": "D"})
    now = parts(p)
    assert "written anew" not in msg and sum(was[n] != now.get(n) for n in was) <= 2, [n for n in was if was[n] != now.get(n)]
    cols = [dict(re.findall(r'(\w+)="([^"]*)"', t)) for t in re.findall(r"<col\s[^>]*>", sheet_xml(p, "S"))]
    assert [float(c["width"]) for c in cols if int(c["min"]) <= 4 <= int(c["max"])] == [13]


def charts(tmp_path, prefix=""):
    wb = AB.book(S=[["", 2025, 2026], ["Tea", 10, 11], ["Milk", 8, 9], ["All", "=SUM(B2:B3)", "=SUM(C2:C3)"]], N=[["Notes"], ["low"], ["high"]])
    for at_, sheet in (("F1", "S"), ("F20", "N")):
        ch = LineChart()
        ch.add_data(Reference(wb["S"], min_col=1, max_col=3, min_row=2, max_row=3), from_rows=True, titles_from_data=True)
        ch.set_categories(Reference(wb["S"], min_col=2, max_col=3, min_row=1))
        wb[sheet].add_chart(ch, at_)
    p = saved(tmp_path, wb)
    x = parts(p)
    ext = '<extLst><ext uri="{02D57815-91ED-43cb-92C2-25804820EDAC}" xmlns:c15="http://schemas.microsoft.com/office/drawing/2012/chart"><c15:datalabelsRange><c15:f>N!$A$2:$A$3</c15:f></c15:datalabelsRange></ext></extLst>'
    for n in [n for n in x if re.match(r"xl/charts/chart\d+\.xml", n)]:
        xml = re.sub("</ser>", ext + "</ser>", x[n].decode(), count=1)
        if prefix:                                                       # the way Excel writes it
            xml = re.sub(r"<(/?)(?=\w+[\s/>])", rf"<\1{prefix}", xml).replace(' xmlns="', f' xmlns:{prefix[:-1]}="')
        x[n] = xml.encode()
    return write(p, x)


@pytest.mark.parametrize("prefix", ["", "c:"])
def test_a_new_line_in_a_chart_leaves_the_rest_of_the_chart(tmp_path, prefix):
    p = charts(tmp_path, prefix)
    was = parts(p)
    msg = edit(p, {"op": "add_like", "like": "Milk", "name": "Cocoa", "inputs": [{"sheet": "S", "cell": "B3", "value": 5}, {"sheet": "S", "cell": "C3", "value": 6}]})
    now = parts(p)
    assert "written anew" not in msg
    for n in [n for n in was if n.startswith("xl/charts/chart")]:
        a, b = was[n].decode(), now[n].decode()
        sers = re.findall(rf"<{prefix}ser[ >].*?</{prefix}ser>", b, re.S)
        assert len(sers) == 3 and "$4" in sers[2] and len(set(re.findall(rf'<{prefix}idx val="(\d+)"', b))) == 3 and "datalabelsRange" in sers[0] and "datalabelsRange" not in sers[2]
        assert b.replace(sers[2], "") == a
    with zipfile.ZipFile(p) as z:
        assert z.testzip() is None
    assert len(openpyxl.load_workbook(p)["S"]._charts[0].series) == 3


@pytest.mark.parametrize("step, merged, new", [({"op": "insert_columns", "column": "D"}, "A1:F1", "D1"), ({"op": "insert_rows", "row": 4}, "A1:A6", "A4")])
def test_the_line_around_a_merged_title_goes_on_over_the_new_cell(tmp_path, step, merged, new):
    wb = AB.book(S=[["Prices"]] + [[None, None, r] for r in range(2, 7)])
    for c in wb["S"][merged] if step["op"] == "insert_rows" else [wb["S"][merged][0]]:
        for x in c:
            x.border = Border(top=Side("thin"), left=Side("thin"))
    wb["S"].merge_cells(merged)
    p = saved(tmp_path, wb)
    look = re.search(r'<c r="(?:C1|A3)"[^>]*? s="(\d+)"', sheet_xml(p, "S"))[1]
    edit(p, {"sheet": "S", **step})
    assert re.search(rf'<c r="{new}"[^>]*? s="{look}"', sheet_xml(p, "S"))


@pytest.mark.parametrize("stated", [True, False])
def test_a_copied_sheet_prints_with_the_margins_of_the_one_it_is_like(tmp_path, stated):
    wb = AB.book(All=[["Sales", "=North!B1+South!B1"]], North=[["Sales", 1], ["Region", "North"]], South=[["Sales", 2], ["Region", "South"]])
    p = saved(tmp_path, wb)
    if not stated:
        write(p, {n: re.sub(rb"<pageMargins[^>]*/>", b"", d) for n, d in parts(p).items()})
    edit(p, {"op": "add_like", "like": "South", "name": "East"})
    assert ("<pageMargins" in sheet_xml(p, "East")) is stated


# ---------------------------------------------------------------- what the reply says of results
def test_results_that_did_not_move_are_not_listed_for_a_new_case(tmp_path):
    p = saved(tmp_path, AB.book(In=[["Case", 1], ["", "Base", "Upside", "Live"], ["Growth", .1, .2, "=CHOOSE(B1,B3,C3)"]], M=[["", 2025, 2026], ["Sales", 100, "=B2*(1+In!D3)"], ["Profit", "=B2*.2", "=C2*.2"]]))
    assert "did not move" not in edit(p, {"op": "add_like", "like": "Upside", "name": "Downside", "inputs": [{"sheet": "In", "cell": "C3", "value": .02}]})


def test_a_changed_case_that_is_not_shown_is_still_told(tmp_path):
    p = saved(tmp_path, AB.book(In=[["Case", 1], ["", "Base", "Upside", "Live"], ["Growth", .1, .2, "=CHOOSE(B1,B3,C3)"]], M=[["", 2025, 2026], ["Sales", 100, "=B2*(1+In!D3)"], ["Profit", "=B2*.2", "=C2*.2"]]))
    assert "did not move" in put(p, "C3", .3, "In")


def test_what_reads_a_deleted_cell_shows_ref():
    from meshpool_harness import xl_cut
    from types import SimpleNamespace as N
    got = {"S": {(1, 1): "#NAME?", (2, 1): "#NAME?", (3, 1): "#VALUE!", (4, 1): "#NAME?", (5, 1): 4}}
    need = {"S": {(1, 1): N(text="=B5*A!#REF!"), (2, 1): N(text="=A1+1"), (3, 1): N(text='="a"+1'), (4, 1): N(text="=FOO(1)"), (5, 1): N(text='=LEN("#REF!")-1')}}
    by = {("S", at): ((), False) for at in got["S"]} | {("S", (2, 1)): ([("s", 1, 1, 1, 1)], False)}
    xl_cut._as_excel_says(by, need, got)
    assert got["S"] == {(1, 1): "#REF!", (2, 1): "#REF!", (3, 1): "#VALUE!", (4, 1): "#NAME?", (5, 1): 4}


def test_a_new_column_inside_a_merged_title_of_a_large_workbook_writes_each_cell_once(tmp_path, monkeypatch):
    """In a workbook that is opened thin, the cell under the title was written twice: Excel calls such a file damaged."""
    from meshpool_harness import xl_light
    monkeypatch.setattr(xl_light, "LARGE", 0)
    for x in ("FIRST", "LAST", "NEAR"):
        monkeypatch.setattr(xl_light, x, 1)
    wb = AB.book(Plan=[("Plan", None), (None, "Forecast"), ("Year", 2025, 2026, 2027), ("Sales", 1, 2, 3)])
    wb["Plan"].merge_cells("B2:D2")
    for c in ("B2", "C2", "D2"):
        wb["Plan"][c].border = Border(bottom=Side("thin"))
    p = tmp_path / "m.xlsx"
    wb.save(p)
    as_excel(p)
    edit(p, {"op": "insert_columns", "sheet": "Plan", "column": "C"})
    cells = re.findall(r'<c r="([A-Z]+\d+)"', sheet_xml(p, "Plan"))
    assert "C2" in cells and len(cells) == len(set(cells))
