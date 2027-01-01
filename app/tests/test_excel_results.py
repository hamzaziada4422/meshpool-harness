"""The results stored in a workbook after an edit: those that rest on the change are worked out again, all others stay, and what can't be worked out is left
out and said. Before, one typed figure in a workbook of more than 5,000 formulas wiped every stored result without a word (PR 3 part b)."""
import re

import openpyxl
import pytest

from tests import audit_books as AB
from tests import edit_books as EB
from tests.edit_books import BOOKS, cell_xml, change, edit, formulas, make, parts, stored


def plain(p, out):
    """The workbook with no result in it, so that whoever opens it works all of them out."""
    openpyxl.load_workbook(p).save(out)
    return out


def alike(a, b) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= 1e-9 * max(1, abs(a), abs(b))
    return a == b


@pytest.fixture(scope="module")
def large(tmp_path_factory):
    """5,860 formulas or more, their results stored: over the number at which the results were dropped."""
    p = tmp_path_factory.mktemp("large") / "first.xlsx"
    AB.big(units=10).save(p)
    EB.as_excel(p)
    assert len(stored(p)) > 5000 and None not in stored(p).values()
    return p


def copy(p, tmp_path):
    q = tmp_path / "b.xlsx"
    q.write_bytes(p.read_bytes())
    return q


# ---------------------------------------------------------------- a large workbook
def test_a_large_workbook_keeps_its_results(large, tmp_path):
    p = copy(large, tmp_path)
    was = cell_xml(p, "Unit 2")
    step = {"op": "set_cell", "sheet": "Unit 1", "cell": "B4", "value": 500}
    assert not isinstance(formulas(p)["Unit 1", "B4"], str) and "Unit 1" in openpyxl.load_workbook(p).sheetnames
    msg = edit(p, step)
    left = [k for k, v in stored(p).items() if v is None]
    assert cell_xml(p, "Unit 2") == was                                  # another sheet that doesn't read it: the same bytes
    assert not left or str(len(left)) in msg.replace(",", "")            # none is missing, or their number is said


def test_the_ones_that_rest_on_it_are_right(large, tmp_path):
    p = copy(large, tmp_path)
    edit(p, {"op": "set_cell", "sheet": "Unit 1", "cell": "B4", "value": 500})
    got, want = stored(p), EB.worked_out(plain(p, tmp_path / "plain.xlsx"))
    assert [k for k, v in want.items() if got[k] is not None and not alike(got[k], v)] == []                                   # never a stale one


# ---------------------------------------------------------------- every book
@pytest.mark.parametrize("name", BOOKS)
def test_every_result_is_what_a_full_calculation_gives(tmp_path, name):
    p = make(name, tmp_path)
    msg = edit(p, change(name, p)).replace(str(tmp_path), "")
    got = stored(p)
    left = [k for k, v in got.items() if v is None]
    assert not left or re.search(rf"\b{len(left)}\b", msg.replace(p.name, "")), left      # none is missing, or their number is said
    if name in ("arrays", "linked", "settings"):                         # a data table and another file's figures are not LibreOffice's to work out; the circle ends a hair apart
        return
    vals = AB.recalculated(plain(p, tmp_path / f"plain{p.suffix}"))
    assert [(k, v, vals[k[0]][k[1]].value) for k, v in got.items() if not alike(v, vals[k[0]][k[1]].value)] == []


def test_a_result_that_doesnt_rest_on_it_stays_to_the_byte(tmp_path):
    wb = AB.book(S=[("a", 1, "=B1*2", "=1/3"), ("b", 2, "=B2*2", "=C1+C2")])
    p = tmp_path / "b.xlsx"
    wb.save(p)
    EB.as_excel(p)
    x = parts(p)
    x["xl/worksheets/sheet1.xml"] = re.sub(rb"<v>0\.3333\d*</v>", b"<v>0.33333333333333298</v>", x["xl/worksheets/sheet1.xml"])                 # as another program rounded it
    EB.write(p, x)
    was = cell_xml(p, "S")
    edit(p, {"op": "set_cell", "sheet": "S", "cell": "B2", "value": 5})
    now = cell_xml(p, "S")
    assert now["D1"] == was["D1"] and now["C1"] == was["C1"] and stored(p)["S", "C2"] == 10 and stored(p)["S", "D2"] == 12


REST = {   # a formula that rests on S!B2 without naming it plainly: what it shows when B2 becomes 5
    "a name": ("=the_input*2", 10), "a whole column": ("=SUM(B:B)", 9), "indirect": ('=INDIRECT("B2")*2', 10), "indirect from a cell": ("=INDIRECT(A5)*2", 10), "offset": ("=OFFSET(B1,1,0)*2", 10),
    "a table": ("=SUM(T[n])", 9), "over another sheet": ("=Other!A1", 50), "through a name for a formula": ("=doubled", 10),
}


@pytest.mark.parametrize("case", REST)
def test_what_rests_on_it_by_another_way_is_not_left_stale(tmp_path, case):
    from openpyxl.workbook.defined_name import DefinedName
    from openpyxl.worksheet.table import Table
    f, want = REST[case]
    wb = AB.book(S=[("k", "n"), ("x", 2), ("y", 4), (), ("B2",)], Other=[("=S!B2*10",)])
    wb["S"]["A1"], wb["S"]["B1"] = "k", "n"
    wb["S"]["F1"] = f
    wb["S"].add_table(Table(displayName="T", ref="A1:B3"))
    wb.defined_names["the_input"], wb.defined_names["doubled"] = DefinedName("the_input", attr_text="S!$B$2"), DefinedName("doubled", attr_text="S!$B$2*2")
    p = tmp_path / "b.xlsx"
    wb.save(p)
    EB.as_excel(p, {("S", "F1"): 0})                                     # a stored result that would be stale
    edit(p, {"op": "set_cell", "sheet": "S", "cell": "B2", "value": 5})
    assert stored(p)["S", "F1"] == want


# ---------------------------------------------------------------- when it can't be done
def test_without_libreoffice_the_edit_stands_and_what_is_missing_is_said(tmp_path, monkeypatch):
    from meshpool_harness import office_runtime
    monkeypatch.setattr(office_runtime, "find_soffice", lambda *a, **k: None)
    p = make("appendix", tmp_path)
    x = parts(p)                                                         # a formula the small calculator can't work out, that rests on the change
    x["xl/worksheets/sheet3.xml"] = x["xl/worksheets/sheet3.xml"].replace(b"</sheetData>", b'<row r="9"><c r="A9"><f>_xlfn.STDEV.S(Model!B2:D2)</f><v>10.5</v></c></row></sheetData>')
    EB.write(p, x)
    msg = edit(p, {"op": "set_cell", "sheet": "Inputs", "cell": "B2", "value": .08})
    got = stored(p)
    left = [k for k, v in got.items() if v is None]
    assert formulas(p)["Inputs", "B2"] == .08 and got["Summary", "A9"] != 10.5                                                  # not the old figure
    if left:
        assert re.search(rf"\b{len(left)}\b", msg) and b"fullCalcOnLoad" in parts(p)["xl/workbook.xml"]
    assert got["Model", "B3"] == 30                                      # it doesn't rest on the growth: it stays


def test_a_formula_libreoffice_doesnt_know_keeps_no_wrong_name(tmp_path):
    p = make("appendix", tmp_path)
    edit(p, {"op": "set_cell", "sheet": "Summary", "cell": "D1", "value": "=_xlfn.GROUPBY(Model!A2:A7,Model!B2:B7,SUM)"})
    assert stored(p)["Summary", "D1"] != "#NAME?" and None not in {k: v for k, v in stored(p).items() if k != ("Summary", "D1")}.values()
