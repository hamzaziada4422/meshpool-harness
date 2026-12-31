"""excel_trace says how a figure is built and nothing untrue: every reference a formula can hold is followed down to the typed inputs, and what can't be
read is named (30 Dec 2026: an array formula was called a typed input, and whole rows, tables, names over two areas and a sheet with an
apostrophe in its name were left out without a word)."""
import re

import pytest
from openpyxl.chart import LineChart, Reference
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.formula import ArrayFormula, DataTableFormula
from openpyxl.worksheet.table import Table

import audit_books as A
from engines.forge.common import find_soffice
from engines.office_kits import tools as KT

pytestmark = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")


def _renamed(wb, new):
    q = "'" + new.replace("'", "''") + "'!"
    wb["Model"].title = new
    for row in wb["Summary"].iter_rows():
        for c in row:
            if isinstance(c.value, str):
                c.value = c.value.replace("Model!", q)
    return wb


def _with(formula, cell="B3", **names):
    def make():
        wb = A.small()
        for n, ref in names.items():
            wb.defined_names[n] = DefinedName(n, attr_text=ref)
        wb["Summary"]["A3"], wb["Summary"][cell] = "Looked at", formula
        return wb
    return make


def _table(formula="=SUM(tab[Amount])", rows="=tab[[#This Row],[Qty]]*tab[[#This Row],[Price]]"):
    def make():
        wb = _with(formula)()
        s = wb.create_sheet("T")
        s.append(["Item", "Qty", "Price", "Amount"])
        for k in range(4):
            s.append([f"i{k}", k + 1, 2.5, rows])
        s.add_table(Table(displayName="tab", ref="A1:D5"))
        return wb
    return make


# name: (workbook, the cell to trace, the cells the tree must name)
CASES = {
    "an Arabic sheet name": (lambda: _renamed(A.small(), "النموذج"), "Summary!B1", ("النموذج!D7", "النموذج!D5", "Inputs!B4")),
    "an apostrophe in the sheet name": (lambda: _renamed(A.small(), "Q1's P&L"), "Summary!B1", ("Q1's P&L!D7", "Q1's P&L!D5", "Inputs!B4")),
    "an exclamation mark in the sheet name": (lambda: _renamed(A.small(), "Go! plan"), "Summary!B1", ("Go! plan!D7", "Go! plan!D5", "Inputs!B4")),
    "a whole row": (_with("=SUM(Model!7:7)"), "Summary!B3", ("Model!B7", "Model!C7", "Model!D7")),
    "a whole column": (_with("=SUM(Inputs!B:B)"), "Summary!B3", ("Inputs!B2", "Inputs!B3", "Inputs!B4")),
    "a column of a table": (_table(), "Summary!B3", ("T!D2", "T!D5", "T!B2", "T!C2")),
    "a row of a table": (_table(), "T!D3", ("T!B3", "T!C3")),
    "a name": (_with("=net_result*2", net_result="Model!$D$7"), "Summary!B3", ("Model!D7", "Model!D5")),
    "a name on a name": (_with("=headline", headline="net_result", net_result="Model!$D$7"), "Summary!B3", ("Model!D7",)),
    "a name over two areas": (_with("=SUM(two)", two="Model!$B$2:$D$2,Model!$B$3:$D$3"), "Summary!B3", ("Model!B2", "Model!D2", "Model!B3", "Model!D3")),
    "an array formula": (_with(ArrayFormula("B3", "=SUM(Model!B2:D2*Model!B3:D3)")), "Summary!B3", ("Model!B2", "Model!D3")),
    "a lookup": (_with("=_xlfn.XLOOKUP(2027,Model!B1:D1,Model!B7:D7)"), "Summary!B3", ("Model!D7", "Model!D5")),
    "a hidden sheet and a hidden row": (lambda: _hide(A.small()), "Summary!B1", ("Model!D4", "Inputs!B4")),
}


def _hide(wb):
    wb["Model"].row_dimensions[4].hidden, wb["Inputs"].sheet_state = True, "veryHidden"
    return wb


def _trace(tmp_path, wb, cell, **kw) -> str:
    wb.save(tmp_path / "m.xlsx")
    text, bad = KT.excel_trace(str(tmp_path / "m.xlsx"), cell, **kw)
    assert not bad, text
    return text


def _names(text, cell) -> bool:
    return re.search(rf"(?<![\w!]){re.escape(cell)}(?!\d)", text.replace("'", "").replace("Q1s", "Q1's")) is not None


@pytest.mark.parametrize("name", CASES)
def test_the_tree_goes_down_to_the_right_cells(name, tmp_path):
    make, cell, want = CASES[name]
    text = _trace(tmp_path, make(), cell, depth=6)
    assert [w for w in want if not _names(text, w)] == [], text


@pytest.mark.parametrize("name", CASES)
def test_no_formula_is_called_a_typed_input(name, tmp_path):
    from openpyxl import load_workbook
    make, cell, _ = CASES[name]
    text = _trace(tmp_path, make(), cell, depth=6)
    wb = load_workbook(tmp_path / "m.xlsx")
    for line in text.splitlines():
        m = re.match(r"\s*(.+?)!([A-Z]{1,3}\d+)\b.*\(typed (?:input|text)\)", line)
        if m:
            assert wb[m[1].strip("'").replace("''", "'")][m[2]].data_type != "f", line


@pytest.mark.parametrize("formula, names, word", [("='[Budget.xlsx]Sheet1'!A1", {}, "Budget.xlsx"), ("=gone", {"gone": "#REF!"}, "gone")], ids=["another file", "a name that points nowhere"])
def test_what_can_not_be_followed_is_named(formula, names, word, tmp_path):
    text = _trace(tmp_path, _with(formula, **names)(), "Summary!B3")
    after = "\n".join(text.splitlines()[2:])
    assert word in after, text                                     # beside the formula itself, a line that says so


def test_a_tree_that_stops_at_its_depth_says_so(tmp_path):
    text = _trace(tmp_path, A.small(), "Summary!B1", depth=2)
    assert not _names(text, "Inputs!B2")
    assert re.search(r"(?i)depth|deeper|goes on|further", text), text


def test_each_step_has_its_label_its_period_its_value_and_its_formula(tmp_path):
    text = _trace(tmp_path, A.small(), "Summary!B1")
    line = next(x for x in text.splitlines() if "Model!D5" in x)
    assert "EBIT" in line and "2027" in line and "31.3" in line and "=SUM(D3:D4)" in line


def test_a_circle_ends(tmp_path):
    wb = A.loop_on_purpose()
    text = _trace(tmp_path, wb, "Summary!B1", depth=12)
    assert _names(text, "Inputs!B2") and len(text) < 12000


@pytest.mark.parametrize("name", [n for n in CASES if n != "a lookup"])
def test_the_audit_works_these_formulas_out_and_says_nothing(name, tmp_path):
    from engines.sheets import shake
    CASES[name][0]().save(tmp_path / "m.xlsx")
    found, note = shake.check(str(tmp_path / "m.xlsx"))
    # a total that takes in a hidden row nothing explains is asked about, with its amount (section 9: "hidden row in a sum"); nothing else is said
    asked = [f for f in found if f["rule"] == "hidden_sum" and f["level"] == "question"] if "hidden row" in name else []
    assert A.told([f for f in found if f not in asked]) == [] and len(asked) == ("hidden row" in name), A.told(found)
    assert "syntax" not in note, note


@pytest.mark.parametrize("tool", ["map", "trace", "whatif"])
def test_a_sheet_name_with_an_exclamation_mark_does_not_stop_the_tools(tool, tmp_path):
    wb = A.small()
    wb["Summary"].title = "Out!put"
    wb.save(tmp_path / "m.xlsx")
    p = str(tmp_path / "m.xlsx")
    text, bad = {"map": lambda: KT.excel_map(p), "trace": lambda: KT.excel_trace(p, "'Out!put'!B1"), "whatif": lambda: KT.excel_whatif(p, ["Inputs!B2=0.2"], output=str(tmp_path / "w.xlsx"))}[tool]()
    assert not bad and "Out!put" in text, text


def test_a_workbook_with_a_chart_opens_in_every_tool(tmp_path):
    wb = A.small()
    ch = LineChart()
    ch.add_data(Reference(wb["Model"], min_col=1, max_col=4, min_row=7), from_rows=True)
    wb["Model"].add_chart(ch, "F2")
    assert _names(_trace(tmp_path, wb, "Summary!B1"), "Model!D7")


# ------------------------------------------------------------------------------------------------ other files with the same kinds of reference
def _name(owner, name, text):
    owner.defined_names[name] = DefinedName(name, attr_text=text)


def _sales():
    """French: a table with a totals row, read by its headings, and a rate that is only a name."""
    wb = A.book(Ventes=[("Article", "Quantité", "Prix HT", "Montant HT", "TVA")],
                Synthèse=[("Total HT", "=SUM(tVentes[Montant HT])"), ("TVA", "=SUM(tVentes[TVA])"), ("Total TTC", "=B1+B2"),
                          ("Part du pain", '=SUMIFS(tVentes[Montant HT],tVentes[Article],"Pain")/B1')])
    ws = wb["Ventes"]
    for a, q, p in (("Pain", 120, 1.2), ("Croissant", 80, 1.4), ("Tarte", 12, 18), ("Café", 200, 2.1)):
        ws.append([a, q, p, "=tVentes[[#This Row],[Quantité]]*tVentes[[#This Row],[Prix HT]]", "=tVentes[[#This Row],[Montant HT]]*taux_tva"])
    ws.append(["Total", None, None, "=SUBTOTAL(109,tVentes[Montant HT])", "=SUBTOTAL(109,tVentes[TVA])"])
    ws.add_table(Table(displayName="tVentes", ref="A1:E6", totalsRowCount=1))
    _name(wb, "taux_tva", "0.055")
    return wb


def _arabic_sales():
    wb = A.book(**{"المبيعات": [("الصنف", "الكمية", "السعر", "القيمة")],
                   "الملخص": [("إجمالي القيمة", "=SUM(جدول[القيمة])"), ("متوسط السعر", "=B1/SUM(جدول[الكمية])")]})
    ws = wb["المبيعات"]
    for a, q, p in (("خبز", 120, 1.2), ("كعك", 80, 1.4), ("قهوة", 12, 18), ("شاي", 200, 2.1)):
        ws.append([a, q, p, "=جدول[[#This Row],[الكمية]]*جدول[[#This Row],[السعر]]"])
    ws.add_table(Table(displayName="جدول", ref="A1:D5"))
    return wb


def _case_row(formula):
    def make():
        wb = A.small()
        i = wb["Inputs"]
        for r in (["Cases", "Low", "Base", "High"], ["Growth by case", .05, .1, .15], ["Case number", 2]):
            i.append(r)
        i["B2"] = formula
        return wb
    return make


def _data_table():
    """Net against growth, as Excel keeps a data table: the formula in the first cell, plain figures in the others."""
    wb = A.small()
    i = wb["Inputs"]
    i["D1"], i["E1"], i["E2"] = "Growth", "Net 2027", "=Summary!B1"
    for k, (g, v) in enumerate(((.05, 21.0), (.1, 23.475), (.15, 26.0))):
        i.cell(3 + k, 4, g)
        i.cell(3 + k, 5, v)
    i["E3"] = DataTableFormula(ref="E3:E5", dt2D=False, dtr=False, r1="B2")
    return wb


def _spread():
    """One array formula over three years: only its first cell holds a formula in the file."""
    wb = A.small()
    m = wb["Model"]
    m["B3"], m["C3"], m["D3"] = ArrayFormula("B3:D3", "=B2:D2*Inputs!$B$3"), 33, 36.3
    return wb


def _units(formula="=SUM('Unit 1:Unit 3'!G4)"):
    def make():
        wb = A.big(3, 6, 4)
        wb["Summary"]["A3"], wb["Summary"]["B3"] = "Revenue 2025, all units", formula
        return wb
    return make


def _own_names():
    """The same name on three sheets, each with a cell of its own."""
    wb = A.big(3, 6, 4)
    for u in (1, 2, 3):
        ws = wb[f"Unit {u}"]
        _name(ws, "cost", f"'Unit {u}'!$J$1")
        ws["I1"], ws["J1"] = "Cost a unit", .01 * u
        for row in ws.iter_rows(min_row=5, max_row=8, min_col=2, max_col=7):
            for c in row:
                c.value = c.value.replace("Inputs!$B$5", "cost")
    wb["Inputs"]["A5"] = wb["Inputs"]["B5"] = None
    return wb


def _sheet_like_a_cell(name):
    return lambda: _renamed(A.small(), name)


# name: (workbook, the cell to trace, what the tree must name, what it must not name)
OTHERS = {
    "a French table with a totals row": (_sales, "Synthèse!B4", ("Ventes!D2:D5", "Ventes!A5", "Ventes!B2", "Ventes!C5"), ("Ventes!D6",)),
    "the totals row of a table": (_sales, "Ventes!D6", ("Ventes!D2", "Ventes!D5"), ()),
    "a name that holds a rate": (_sales, "Ventes!E3", ("taux_tva is 0.055", "Ventes!D3"), ()),
    "an Arabic table": (_arabic_sales, "الملخص!B2", ("المبيعات!D2", "المبيعات!B5", "المبيعات!C3"), ()),
    "several columns of a table": (_table("=SUM(tab[[Qty]:[Price]])"), "Summary!B3", ("T!B2:C5", "T!B2", "T!C5"), ("T!D2",)),
    "a sheet named like a year": (_sheet_like_a_cell("2027"), "Summary!B1", ("2027!D7", "2027!D3", "Inputs!B3"), ()),
    "a sheet named like a cell": (_sheet_like_a_cell("AB12"), "Summary!B1", ("AB12!D7", "AB12!D3", "Inputs!B3"), ()),
    "a sheet with brackets and an ampersand": (_sheet_like_a_cell("P&L (USD m)"), "Summary!B1", ("P&L (USD m)!D7", "P&L (USD m)!D3"), ()),
    "several whole rows": (_with("=SUM(Model!$5:$6)"), "Summary!B3", ("Model!B5", "Model!D6"), ("Model!B7",)),
    "a name for a whole column": (_with("=SUM(rates)", rates="Inputs!$B:$B"), "Summary!B3", ("Inputs!B2", "Inputs!B4"), ()),
    "a name with a formula in it": (_with("=net_sum/3", net_sum="SUM(Model!$B$7:$D$7)"), "Summary!B3", ("Model!B7", "Model!D7"), ()),
    "a name each sheet has for itself": (_own_names, "'Unit 2'!C6", ("Unit 2!J1", "Unit 2!C4"), ("Unit 1!J1", "Unit 3!J1")),
    "a sum through several sheets": (_units(), "Summary!B3", ("Unit 1!G4", "Unit 2!G4", "Unit 3!G4"), ()),
    "a cell inside an array formula": (_spread, "Model!C3", ("array formula in Model!B3:D3", "Model!B2", "Inputs!B3"), ()),
    "a cell inside a data table": (_data_table, "Inputs!E4", ("data table in Inputs!E3:E5", "Inputs!B2", "Summary!B1", "Model!D7"), ()),
    "steps that LET names": (_with("=_xlfn.LET(_xlpm.r,Model!D2,_xlpm.n,Model!D7,_xlpm.n/_xlpm.r)"), "Summary!B3", ("Model!D2", "Model!D7"), ()),
    "OFFSET, with the cell it takes today": (_case_row("=OFFSET($A$7,0,$B$8)"), "Inputs!B2", ("Inputs!B8", "today it takes Inputs!C7", "OFFSET picks its cells"), ()),
    "INDIRECT, with the cell it takes today": (_case_row('=INDIRECT("Inputs!"&"B"&(B8+5))'), "Inputs!B2", ("Inputs!B8", "today it takes Inputs!B7"), ()),
    "INDIRECT by row and column, which is only named": (_case_row('=INDIRECT("Inputs!R7C"&(B8+1),FALSE)'), "Inputs!B2", ("Inputs!B8", "INDIRECT picks its cells"), ()),
}


def _plain(text):
    return text.replace("''", "\0").replace("'", "").replace("\0", "'")


@pytest.mark.parametrize("name", OTHERS)
def test_other_files_with_the_same_kinds_of_reference(name, tmp_path):
    make, cell, want, never = OTHERS[name]
    text = _trace(tmp_path, make(), cell)
    after = _plain("\n".join(text.splitlines()[2 if "in " not in want[0] else 1:]))
    assert [w for w in want if not re.search(rf"(?<!\w){re.escape(w)}(?!\d)", after)] == [], text
    assert [w for w in never if re.search(rf"(?<!\w){re.escape(w)}(?!\d)", after)] == [], text


@pytest.mark.parametrize("name", ["a cell inside an array formula", "a cell inside a data table"])
def test_a_figure_an_array_fills_is_not_called_typed(name, tmp_path):
    make, cell, *_ = OTHERS[name]
    text = _trace(tmp_path, make(), cell)
    assert "typed" not in text.splitlines()[1], text
    mapped, bad = KT.excel_map(str(tmp_path / "m.xlsx"))
    assert not bad
    ranked = mapped.partition("## Inputs that drive the most")[2].partition("## Conventions")[0]
    assert not re.search(rf"\| {re.escape(cell)} \|", ranked), ranked


@pytest.mark.parametrize("name", OTHERS)
def test_the_audit_says_nothing_about_right_files_with_them(name, tmp_path):
    from engines.sheets import shake
    OTHERS[name][0]().save(tmp_path / "m.xlsx")
    found, note = shake.check(str(tmp_path / "m.xlsx"))
    assert A.told(found) == []
    assert "syntax" not in note, note


@pytest.mark.parametrize("make, cell, says", [
    (_with("=[1]Plan!$C$4+Model!D7"), "Summary!B3", "Plan"),
    (_with("=Old!B2+Model!D7"), "Summary!B3", "no sheet 'Old'"),
    (_with("=nett*2+Model!D7"), "Summary!B3", "'nett' is no name of this workbook"),
    (_with("=headline+Model!D7", headline="lost", lost="Model!#REF!"), "Summary!B3", "points nowhere"),
], ids=["a file by its number", "a sheet that is gone", "an unknown name", "a name on a name that points nowhere"])
def test_what_is_left_is_named_and_the_rest_is_followed(make, cell, says, tmp_path):
    after = "\n".join(_trace(tmp_path, make(), cell).splitlines()[2:])
    assert says in after and _names(after, "Model!D7") and _names(after, "Inputs!B3"), after


# formulas written in ways a program or a person can leave in a file: (what stands in Summary!B3, the references it reads)
WAYS = [
    ("= SUM( Model!B2 : D2 )", ["Model!B2:D2"]),
    ("=SUM(MODEL!b2:$D$2)", ["Model!B2:D2"]),
    ("=SUM(Model!B2:Model!D2)", ["Model!B2:D2"]),
    ("=Model!B2:Model!B4 Model!A3:D3", ["Model!B3"]),
    ("=SUM((Model!B2:D2,Model!B3:D3))", ["Model!B2:D2", "Model!B3:D3"]),
    ("=Model!$B$2:INDEX(Model!$B:$B,4)", ["Model!B2", "Model!B1:B7"]),
    ("=SUM(Model:Summary!B2)", ["Model!B2", "Summary!B2"]),
    ("=VLOOKUP(A1,Model!A:D,4,0)", ["Summary!A1", "Model!A1:D7"]),
    ("=SUM(LARGE(Model!B7:D7,{1,2}))", ["Model!B7:D7"]),
    ("=SUM(tab)", ["T!A2:D5"]),
    ("=SUM(tab[#All])", ["T!A1:D5"]),
    ("=tab[[#Headers],[Qty]]", ["T!B1"]),
    ("=moves*2", ["Model!C5"]),                                    # a name without $ counts from the cell that uses it
    ("=stays*2", ["Model!B2"]),
    ('=IF(word="Base",Model!B2,Model!B3)', ["Model!B2", "Model!B3"]),
]


@pytest.mark.parametrize("formula, reads", WAYS, ids=[f for f, _ in WAYS])
def test_the_graph_reads_every_way_to_write_a_reference(formula, reads):
    from engines.sheets.graph import Book, letters
    wb = _table()()
    for n, t in (("moves", "Model!B3"), ("stays", "Model!$B$2"), ("word", '"Base"')):
        _name(wb, n, t)
    wb["Summary"]["B3"] = formula
    b = Book(wb)
    x = b.cells["Summary", 3, 2]
    got = [f"{n[1]}!{letters(n[3])}{n[2]}" + (f":{letters(n[5])}{n[4]}" if n[2:4] != n[4:6] else "") for n in x.refs]
    assert x.tree is not None and got == reads and b.unread == 0


def test_a_wide_range_says_which_cells_it_left_out(tmp_path):
    wb = A.big(2, 24, 6)
    text = _trace(tmp_path, wb, "Summary!B2", depth=1)
    m = re.search(r"\((\d+) more cells of ([^)]+)\)", text)
    assert m and text.count("(goes on)") - 1 + int(m[1]) == 24, text


def test_a_tree_too_long_for_one_reply_says_where_it_stopped(tmp_path):
    text = _trace(tmp_path, A.big(), "Summary!B2")
    assert "too long for one reply" in text and "(goes on)" in text and len(text) < KT.MAX_TEXT


def test_down_counts_all_and_names_what_may_read_it_too(tmp_path):
    wb = _case_row("=OFFSET($A$7,0,$B$8)")()
    text = _trace(tmp_path, wb, "Inputs!B8", down=True)
    assert "13 cells depend on Inputs!B8" in text and "Summary!B1" in text and "OFFSET or" not in text, text
    text = _trace(tmp_path, wb, "Inputs!C7", down=True)              # the growth OFFSET takes today: no formula names it
    assert re.search(r"1 formula picks its cells with OFFSET.*Inputs!B2", text), text


def test_a_chart_on_a_sheet_of_its_own(tmp_path):
    wb = A.small()
    ch = LineChart()
    ch.add_data(Reference(wb["Model"], min_col=1, max_col=4, min_row=7), from_rows=True)
    wb.create_chartsheet("Chart", 0).add_chart(ch)
    assert _names(_trace(tmp_path, wb, "Summary!B1"), "Model!D7")
    text, bad = KT.excel_trace(str(tmp_path / "m.xlsx"), "Chart!B1")
    assert bad and "has no cells" in text, text


@pytest.mark.parametrize("cell, says", [("Nope!B1", "no sheet Nope"), ("Model!A1:B2", "not one cell"), ("rubbish", "not one cell")])
def test_a_cell_that_is_not_there_is_said_in_a_sentence(cell, says, tmp_path):
    A.small().save(tmp_path / "m.xlsx")
    text, bad = KT.excel_trace(str(tmp_path / "m.xlsx"), cell)
    assert bad and says in text and "Error" not in text, text


def test_a_change_is_written_with_the_sheet_as_a_formula_names_it(tmp_path):
    wb = _renamed(A.small(), "Q1's P&L")
    wb.save(tmp_path / "m.xlsx")
    text, bad = KT.excel_whatif(str(tmp_path / "m.xlsx"), ["'Q1''s P&L'!B2=200"], output=str(tmp_path / "w.xlsx"))
    assert not bad and re.search(r"Summary!B1 .*->\s+50\.7", text), text


def test_an_error_value_names_no_cell_and_heads_no_table():
    """30 Dec 2026: with one input that was text, every figure below was called '#VALUE!, 2029'."""
    from engines.sheets.graph import Book
    wb, vals = A.lender_case(), A.lender_case()
    for r in range(7, 11):
        for c in "BCDEFG":
            vals["Model"][f"{c}{r}"] = "#VALUE!"
    b = Book(wb, vals)
    for at in ("D8", "F10", "G15"):
        x = next(x for x in b.cells.values() if x.where == f"Model!{at}")
        assert "#" not in b.called(x) and "20" in b.called(x), (at, b.called(x))


def _named(rows, cell):
    """The names excel_trace and excel_map give, for rows of one sheet."""
    def make():
        from openpyxl import Workbook
        wb = Workbook()
        for row in rows:
            wb.active.append(row)
        return wb
    return make, f"Sheet!{cell}"


# name: (rows, the cell to trace, the names it must have, a name it must not have)
ROWS_CALLED = {
    "a number stored as text": ([[None, "FY25", "FY26", "FY27"], ["Sales", 100, 110, "=C2*1.1"], ["COGS", -60, "-65", "=D2*-0.6"], ["Profit", "=B2+B3", "=C2+C3", "=D2+D3"]],
                                "D4", ("D3  [COGS / FY27]",), "[-65"),
    "every way of writing it": ([[None, "FY25", "FY26", "FY27"], ["Sales", "1,000", "12%", "=3*4"], ["COGS", "(60)", "-65", "=D2*-0.6"], ["Rent", "$5", "٦٥", "=D2*2"], ["Profit", 1, 2, "=D2+D3+D4"]],
                                "D5", ("D2  [Sales", "D3  [COGS", "D4  [Rent"), "[12%"),
    "a code beside the words": ([["Line", "Code", "Amount"], ["Sales", "4000", 100], ["Rent", "5000", 20], ["Total", None, "=C2-C3"]], "C4", ("C2  [Sales", "C3  [Rent"), "[4000"),
    "a code and nothing else": ([["Code", "FY25", "FY26"], ["4000", 5, "=B2*2"], ["5000", 6, "=B3*2"], ["Total", "=B2+B3", "=C2+C3"]], "C4", ("C2  [4000 / FY26]", "C3  [5000 / FY26]"), "[]"),
    "Units": ([["Input", "Value"], ["Price", 10], ["Units", 1000], ["Growth", .05], ["Sales", "=B2*B3*(1+B4)"]], "B5", ("B2  [Price]", "B3  [Units]", "B4  [Growth]"), "[]"),
    "Units in years": ([["", 2026, 2027], ["Price", 10, 11], ["Units", 1000, 1100], ["Sales", "=B2*B3", "=C2*C3"]], "C4", ("C2  [Price / 2027]", "C3  [Units / 2027]"), "[]"),
    "a unit beside the name": ([["", "", 2026, 2027], ["Price", "EGP", 10, 11], ["Volume", "units", 1000, 1100], ["Sales", "EGP", "=C2*C3", "=D2*D3"]], "D4", ("D2  [Price / 2027]", "D3  [Volume / 2027]"), "[units"),
}


@pytest.mark.parametrize("case", ROWS_CALLED)
def test_a_row_is_called_by_its_words(case, tmp_path):
    """31 Dec 2026: "D5 [-65 / FY27e]", because the figure beside it was stored as text, and a row called "Units" had no name."""
    rows, cell, names, never = ROWS_CALLED[case]
    make, at = _named(rows, cell)
    make().save(tmp_path / "m.xlsx")
    text, bad = KT.excel_trace(str(tmp_path / "m.xlsx"), at)
    assert not bad and all(n in text for n in names) and never not in text, text


def test_the_map_calls_a_row_by_its_words_too(tmp_path):
    make, _ = _named(ROWS_CALLED["a number stored as text"][0][:3], "D3")
    make().save(tmp_path / "m.xlsx")
    text, bad = KT.excel_map(str(tmp_path / "m.xlsx"))
    assert not bad and "Sheet!D3, COGS, FY27" in text and "Sheet!D3 | COGS, FY27 |" in text, text
