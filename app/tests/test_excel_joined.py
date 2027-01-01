"""What only shows when the parts of an Excel edit stand together: results that are old in the file, what-if tables, pictures that stretch, and small things the
builders and the other teams handed over."""
from __future__ import annotations

import re
import zipfile

import openpyxl
import pytest
from openpyxl.worksheet.formula import DataTableFormula

from meshpool_harness import xl_cells as XC
from meshpool_harness import xl_eval
from meshpool_harness.agent import office_mcp_server as O
from tests.edit_books import edit, make, parts, write


@pytest.fixture(autouse=True)
def _here(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)


def book(p, **sheets):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for title, rows in sheets.items():
        ws = wb.create_sheet(title)
        for at, v in rows.items():
            ws[at] = v
    wb.save(p)
    return p


def shown(p, sheet, cells):
    ws = openpyxl.load_workbook(p, data_only=True)[sheet]
    return [ws[c].value for c in cells.split()]


def swap(p, part, old, new):
    """The file as another program leaves it: one figure typed, every stored result as it was."""
    x = parts(p)
    assert x[part].count(old) == 1
    x[part] = x[part].replace(old, new)
    write(p, x)


# ------------------------------------------------------------------------------------------------ results that are old in the file
def test_results_that_are_old_are_brought_up_to_date_when_asked(tmp_path):
    p = book(tmp_path / "plan.xlsx", Plan={"A1": "Sales", "B1": 100, "A2": "Costs", "B2": "=B1*0.6", "A3": "Profit", "B3": "=B1-B2", "A4": "Tax", "B4": "=B3*0.2", "A5": "Note", "B5": '=IF(B1>150,"","low")'})
    text, bad = O.recalc_and_read("plan.xlsx", cells=["Plan!B3"], save=True)
    assert not bad and "5 computed" not in text and "4 computed value(s) are now stored" in text, text
    assert shown(p, "Plan", "B2 B3 B4 B5") == [60, 40, 8, "low"]
    swap(p, "xl/worksheets/sheet1.xml", b"<v>100</v>", b"<v>200</v>")
    before = p.read_bytes()
    text, _ = O.recalc_and_read("plan.xlsx", cells=["Plan!B3"])
    assert "= 80" in text and p.read_bytes() == before                       # not asked to store: not touched
    text, _ = O.recalc_and_read("plan.xlsx", cells=["Plan!B3"], save=True)
    assert "4 computed value(s) are now stored" in text, text
    assert shown(p, "Plan", "B1 B2 B3 B4") == [200, 120, 80, 16] and not shown(p, "Plan", "B5")[0]
    assert openpyxl.load_workbook(p)["Plan"]["B3"].value == "=B1-B2"
    after = p.read_bytes()
    text, _ = O.recalc_and_read("plan.xlsx", save=True)
    assert "Nothing had to be stored" in text and p.read_bytes() == after


def test_a_result_nobody_here_can_know_is_kept_and_said(tmp_path):
    """BDP is an add-in's; what rests on it can't be known either. The rest is brought up to date."""
    p = book(tmp_path / "desk.xlsx", S={"A1": 2, "B1": '=BDP("X","PX")', "C1": "=A1*B1", "D1": "=A1*10"})
    x = parts(p)
    n = next(n for n in x if n.endswith("sheet1.xml"))
    x[n] = re.sub(rb'(<c r="(\w+)"[^>]*><f>[^<]*</f>)<v\s*/>', lambda m: m[1] + {b"B1": b"<v>271.86</v>", b"C1": b"<v>543.72</v>", b"D1": b"<v>5</v>"}[m[2]], x[n].replace(b"<v></v>", b"<v/>"))
    write(p, x)
    text, _ = O.recalc_and_read("desk.xlsx", cells=["S!D1"], save=True)
    assert shown(p, "S", "B1 C1 D1") == [271.86, 543.72, 20], text
    assert "1 computed value(s)" in text and "S!B1" in text and "S!C1" in text and "may be old" in text


def test_a_sound_workbook_keeps_its_bytes(tmp_path):
    for name in ("appendix", "mixed", "french", "table", "names", "linked", "settings"):
        p = make(name, tmp_path)
        before = p.read_bytes()
        text, _ = O.recalc_and_read(str(p), save=True)
        assert p.read_bytes() == before, (name, text[-400:])


# ------------------------------------------------------------------------------------------------ what-if tables
def grid(p):
    """Price down and units across; in the second one the rate alone, with a result that goes through three formulas."""
    book(p, T={"A1": "Price", "B1": 10, "A2": "Units", "B2": 5, "A3": "Sales", "B3": "=B1*B2", "A5": "=B3", "B5": 8, "C5": 10, "D5": 12, "A6": 4, "A7": 5},
         L={"A1": "Rate", "B1": .1, "A2": "Loan", "B2": 500, "A3": "Interest", "B3": "=B1*B2", "A4": "Tax", "B4": "=B3*T!B2/10", "A5": "Net", "B5": "=B3-B4", "D2": "=B5", "C3": .05, "C4": .1, "C5": .2, "E9": "=SUM(D3:D5)"})
    wb = openpyxl.load_workbook(p)
    wb["T"]["B6"] = DataTableFormula(ref="B6:D7", dt2D=True, dtr=True, r1="B1", r2="B2")
    wb["L"]["D3"] = DataTableFormula(ref="D3:D5", dt2D=False, dtr=False, r1="B1")
    wb.save(p)
    return p


def test_a_what_if_table_shows_and_stores_a_figure_for_each_case(tmp_path):
    p = grid(tmp_path / "table.xlsx")
    text, bad = O.recalc_and_read("table.xlsx", cells=["T!A5:D7", "L!D3:D5", "L!E9"], save=True)
    assert not bad
    assert shown(p, "T", "B6 C6 D6 B7 C7 D7") == [32, 40, 48, 40, 50, 60], text
    assert shown(p, "L", "D3 D4 D5 E9") == pytest.approx([12.5, 25, 50, 87.5]), text
    assert "| 32 |" in text and "| 48 |" in text and "87.5" in text, text


def test_a_what_if_table_is_right_after_an_edit(tmp_path):
    p = grid(tmp_path / "table.xlsx")
    O.recalc_and_read("table.xlsx", save=True)
    edit(p, {"op": "set_cell", "sheet": "T", "cell": "B2", "value": 6})
    assert shown(p, "T", "B3 B6 C6 D6 B7 C7 D7") == [60, 32, 40, 48, 40, 50, 60]
    assert shown(p, "L", "D3 D4 D5 E9") == pytest.approx([10, 20, 40, 70])


def test_a_what_if_table_nobody_here_can_work_out_has_no_figure(tmp_path):
    """Its formula asks INFO(), which the calculator for the cases doesn't know. Excel's own figures would stay in the file, and it is said."""
    p = grid(tmp_path / "table.xlsx")
    wb = openpyxl.load_workbook(p)
    wb["L"]["B5"] = '=B3-B4+0*LEN(INFO("numfile"))'
    wb.save(p)
    text, bad = O.recalc_and_read("table.xlsx", cells=["L!D3:D5", "T!B6:D7"], save=True)
    assert not bad and "Not worked out here: L!D3, L!D4, L!D5, L!E9, a what-if table" in text, text
    assert shown(p, "L", "D3 D4 D5 E9") == [None] * 4 and shown(p, "T", "B6 D7") == [32, 60] and "object at" not in text


def test_a_what_if_table_in_a_model_with_a_switch(tmp_path):
    """The case is found with OFFSET, a line with INDIRECT, and what else gives a new result each time or finds cells by OFFSET stays as LibreOffice has it."""
    p = book(tmp_path / "s.xlsx", Inputs={"A1": "Case", "B1": 2, "A3": "Growth", "B3": "=OFFSET(C3,0,B1-1)", "C3": .1, "D3": .2, "E3": .3, "A4": "Sales", "B4": 100},
             Out={"A1": "Next", "B1": "=Inputs!B4*(1+Inputs!B3)", "A2": "Same", "B2": '=INDIRECT("inputs!B4")*(1+OFFSET(Inputs!C3,0,Inputs!B1-1))'},
             Rest={"A3": "Day", "B3": '=TEXT(TODAY(),"yyyy")&CELL("row",A3)', "B4": '=OFFSET(A1,2,0)&INFO("numfile")*0'})
    wb = openpyxl.load_workbook(p)
    ws = wb["Inputs"]
    ws["H1"], ws["G2"], ws["G3"], ws["G4"], ws["I1"], ws["J2"] = "=Out!B1", 1, 2, 3, "=Out!B2", "=OFFSET(H1,3,0)"
    ws["H2"] = DataTableFormula(ref="H2:I4", dt2D=False, dtr=False, r1="B1")
    wb.save(p)
    text, _ = O.recalc_and_read("s.xlsx", cells=["Rest!B3", "Rest!B4"], save=True)
    assert "Not worked out" not in text, text
    assert shown(p, "Inputs", "H1 H2 H3 H4 I2 I3 I4 J2") == pytest.approx([120, 110, 120, 130, 110, 120, 130, 130]), text
    assert shown(p, "Rest", "B3")[0].endswith("3") and shown(p, "Rest", "B4")[0].startswith("Day")


# ------------------------------------------------------------------------------------------------ what stretches
@pytest.mark.parametrize("axis, op, how, start, end", [("col", {"op": "insert_columns", "column": "E"}, "", 3, 6), ("col", {"op": "delete_columns", "column": "E"}, "", 3, 4),
                                                       ("col", {"op": "insert_columns", "column": "E"}, ' editAs="oneCell"', 3, 5), ("col", {"op": "insert_columns", "column": "B"}, "", 4, 6),
                                                       ("col", {"op": "insert_columns", "column": "E"}, ' editAs="absolute"', 3, 5)])
def test_a_box_stretches_with_its_cells_as_excel_sets_it(tmp_path, axis, op, how, start, end):
    """The text box of `rich` stands from D8 to F11 on Model."""
    p = make("rich", tmp_path)
    x = parts(p)
    n = next(n for n in x if n.startswith("xl/drawings/drawing") and b"Net of the last year" in x[n])
    x[n] = re.sub(rb"<xdr:twoCellAnchor(?= [^>]*>(?:(?!</xdr:twoCellAnchor>).)*Net of the last year)", b"<xdr:twoCellAnchor" + how.encode(), x[n], flags=re.S)
    write(p, x)
    assert not O.edit_office_file(str(p), [{**op, "sheet": "Model"}], in_place=True)[1]
    box = next(b for b in re.findall(rb"<xdr:twoCellAnchor.*?</xdr:twoCellAnchor>", parts(p)[n], re.S) if b"Net of the last year" in b)
    assert [int(c) for c in re.findall(rb"<xdr:col>(\d+)", box)] == [start, end]


# ------------------------------------------------------------------------------------------------ small things handed over
def test_a_sum_through_sheets_is_no_missing_sheet():
    names = ["S", "Q1", "Q2", "Q 3"]
    for f in ("=SUM('Q1:Q2'!B1)", "=SUM(Q1:Q2!B1)", "=SUM('Q1:Q 3'!B1)"):
        assert not XC.lint_formula(f, names), f
    for f in ("=SUM('Q1:Q9'!B1)", "=SUM('Old:Q2'!B1)", "='Q9'!B1"):
        assert [x["kind"] for x in XC.lint_formula(f, names)] == ["missing_sheet"], f


def test_index_with_nought_is_a_whole_column_or_row(tmp_path):
    p = book(tmp_path / "i.xlsx", S={"A1": 1, "B1": 10, "A2": 2, "B2": 20, "A3": 3, "B3": 30, "D1": "=SUM(INDEX(A1:B3,0,2))", "D2": "=SUM(INDEX(A1:B3,2,0))", "D3": "=SUM(INDEX(A1:B3,0,0))", "D4": "=INDEX(A1:B3,4,1)"})
    need = {("S", f"D{i}"): openpyxl.load_workbook(p)["S"][f"D{i}"].value for i in (1, 2, 3, 4)}
    got = xl_eval.compute(p, need, whole=False)
    assert [got[("S", f"D{i}")] for i in (1, 2, 3)] == [60, 22, 66]
    assert got.get(("S", "D4"), "#REF!") == "#REF!"


def test_cells_kept_by_set_range_are_not_told_as_a_note_for_the_person(tmp_path):
    p = book(tmp_path / "k.xlsx", S={"A1": 1, "B1": "=A1*2", "C1": 3})
    text, _ = O.edit_office_file(str(p), [{"op": "set_range", "sheet": "S", "start": "A1", "values": [[5, 6, 7]]}], in_place=True)
    assert "B1 hold formulas and were left as they were" in text
    assert "B1 Tell the user" not in text and "nothing to fix" not in text


def test_a_new_sheet_runs_as_the_workbook_does(tmp_path):
    p = book(tmp_path / "ar.xlsx", **{"كشف": {"A1": "البند", "B1": 5}})
    for rtl in (False, True):
        wb = openpyxl.load_workbook(p)
        for ws in wb.worksheets:
            ws.sheet_view.rightToLeft = rtl
        wb.save(p)
        edit(p, {"op": "add_sheet", "name": f"New {rtl}"})
        assert bool(openpyxl.load_workbook(p)[f"New {rtl}"].sheet_view.rightToLeft) is rtl


def test_an_empty_cell_with_a_link_is_no_reference_typed_as_text(tmp_path):
    p = book(tmp_path / "l.xlsx", S={"A1": "Go", "A5": 3}, T={"B2": 1})
    x = parts(p)
    n = next(n for n in x if n.endswith("sheet1.xml"))
    x[n] = x[n].replace(b"<pageMargins", b"<hyperlinks><hyperlink ref=\"C2\" location=\"T!B2\"/></hyperlinks><pageMargins")
    write(p, x)
    wb = openpyxl.load_workbook(p)
    assert wb["S"]["C2"].hyperlink is not None and XC.text_refs(wb) == []
    wb["S"]["A2"], wb["S"]["D2"] = "Price", "T!B2"              # a figure has its name on its left
    assert [r[1] for r in XC.text_refs(wb)] == ["D2"]


def test_what_excel_added_to_a_chart_stays(tmp_path):
    """The extension a chart gets when Excel saves it: a figure typed elsewhere leaves the part alone, a new column leaves the extension in it."""
    p = make("appendix", tmp_path)
    x = parts(p)
    n = next(n for n in x if re.fullmatch(r"xl/charts/chart\d+\.xml", n))
    ext = b'<c:extLst xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart"><c:ext uri="{B8E1C2D0-0000-4000-8000-000000000001}"><keep xmlns="urn:x"/></c:ext></c:extLst>'
    x[n] = re.sub(rb"(</(?:\w+:)?chartSpace>)", ext + rb"\1", x[n])
    write(p, x)
    edit(p, {"op": "set_cell", "sheet": "Inputs", "cell": "B2", "value": .08})
    assert parts(p)[n] == x[n]
    edit(p, {"op": "insert_columns", "sheet": "Model", "column": "C"})
    assert ext in parts(p)[n]
    with zipfile.ZipFile(p) as z:
        assert z.testzip() is None


def test_what_cannot_be_worked_out_is_looked_at_once():
    """A chain of 400 that starts at an unknown function: each one asked the whole chain again, and 50,000 of them took six minutes."""
    wb = openpyxl.Workbook()
    wb.active["A1"] = '=WEBSERVICE("x")'
    for r in range(2, 401):
        wb.active[f"A{r}"] = f"=A{r - 1}+1"
    calc, seen, real = xl_eval.Calc(wb, wb, fresh=True), [], xl_eval.Calc.run

    def run(self, text, sheet):
        seen.append(text)
        return real(self, text, sheet)
    with pytest.MonkeyPatch.context() as m:
        m.setattr(xl_eval.Calc, "run", run)
        for r in range(400, 0, -1):
            with pytest.raises(xl_eval.Unsupported):
                xl_eval.deep(lambda r=r: calc.cell("Sheet", f"A{r}"))
    assert len(seen) == 400
