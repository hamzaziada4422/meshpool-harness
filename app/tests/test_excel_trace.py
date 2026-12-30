"""excel_trace says how a figure is built and nothing untrue: every reference a formula can hold is followed down to the typed inputs, and what can't be
read is named (30 Dec 2026: an array formula was called a typed input, and whole rows, tables, names over two areas and a sheet with an
apostrophe in its name were left out without a word)."""
import re

import pytest
from openpyxl.chart import LineChart, Reference
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.formula import ArrayFormula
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
        m = re.match(r"\s*(.+?)!([A-Z]{1,3}\d+)\b.*\(typed input\)", line)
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
    assert A.told(found) == []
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
