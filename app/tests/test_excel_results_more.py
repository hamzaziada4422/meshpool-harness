"""More ways in which a stored result could go stale, go missing or be called missing for nothing (xl_cut, xl_keep, xl_carry.work_out)."""
import re

import openpyxl
import pytest
from openpyxl.worksheet.formula import ArrayFormula, DataTableFormula

from tests import audit_books as AB
from tests import edit_books as EB
from tests.edit_books import BOOKS, cell_xml, change, edit, formulas, make, parts, stored
from tests.test_excel_results import alike, plain

SAID = re.compile(r"left out, because|not recalculated")


def saved(tmp_path, results=None, **sheets):
    p = tmp_path / "b.xlsx"
    AB.book(**sheets).save(p)
    EB.as_excel(p, {("S", k): v for k, v in (results or {}).items()})
    return p


def whole(p, tmp_path) -> list:
    """The stored results that aren't what LibreOffice gives for the whole workbook, a missing one included."""
    vals = AB.recalculated(plain(p, tmp_path / f"plain{p.suffix}"))
    return [(k, v, vals[k[0]][k[1]].value) for k, v in stored(p).items() if not alike(v, vals[k[0]][k[1]].value)]


# ---------------------------------------------------------------- rows and columns that went
def test_what_read_a_deleted_column_shows_the_error_and_not_its_old_figure(tmp_path):
    p = saved(tmp_path, S=[("n", "a", "b", "left"), *[(f"x{i}", 10 * i, i, f"=B{i + 1}-C{i + 1}") for i in range(1, 5)], ("Sum", None, None, "=SUM(D2:D5)")])
    assert stored(p)["S", "D6"] == 90
    msg = edit(p, {"op": "delete_columns", "sheet": "S", "column": "C"})
    assert {stored(p)["S", f"C{r}"] for r in range(2, 7)} == {"#REF!"} and "keep their values" not in msg


@pytest.mark.parametrize("f", ["=IFERROR(SUM(B2:B5),0)", "=COUNT(B2:B5)", "=IFERROR(BDP(B3),0)+SUM(B2:B5)"])
def test_a_formula_that_hides_errors_isnt_held_at_its_old_result_when_a_row_goes(tmp_path, f):
    p = saved(tmp_path, {"D1": 100 if "SUM" in f else 4}, S=[("n", "a", None, f), ("w", 10), ("x", 20), ("y", 30), ("z", 40)])
    edit(p, {"op": "delete_rows", "sheet": "S", "row": 4})
    assert stored(p)["S", "D1"] == (3 if "COUNT" in f else 70)


# ---------------------------------------------------------------- functions LibreOffice doesn't know
BDP = '=BDP("AAPL US Equity","PX_LAST")'
MOVE = {"a row above": {"op": "insert_rows", "sheet": "S", "row": 1}, "a column before": {"op": "insert_columns", "sheet": "S", "column": "A"}, "a row out": {"op": "delete_rows", "sheet": "S", "row": 2},
        "another name": {"op": "rename_sheet", "sheet": "S", "name": "Prices"}, "a figure": {"op": "set_cell", "sheet": "S", "cell": "B3", "value": 6}}


@pytest.mark.parametrize("what", MOVE)
def test_a_result_libreoffice_cant_give_keeps_its_value_wherever_it_goes(tmp_path, what):
    p = saved(tmp_path, {"C3": 271.86, "D3": 1359.3, "D4": 0.5}, S=[("Name", "Units", "Price", "Value"), ("gone", 1, 1, "=B2*C2"), ("A", 5, BDP, "=B3*C3"), ("B", 2, None, "=C4+B4/4")])
    edit(p, MOVE[what])
    got = {formulas(p)[k]: v for k, v in stored(p).items()}
    held = next(v for k, v in got.items() if "BDP" in k)
    assert held == 271.86 and any(alike(v, 271.86 * (6 if what == "a figure" else 5)) for v in got.values()) and "#NAME?" not in got.values() and None not in got.values()


def test_a_new_function_and_all_that_rests_on_it_are_left_out_and_said(tmp_path):
    p = saved(tmp_path, S=[("a", 1), ("b", 2), ("c", 3), ("Sum", "=SUM(B1:B3)")])
    msg = edit(p, {"op": "set_cell", "sheet": "S", "cell": "D1", "value": "=_xlfn.GROUPBY(A1:A3,B1:B3,SUM)"}, {"op": "set_cell", "sheet": "S", "cell": "D5", "value": "=D1*2"})
    got = stored(p)
    assert got["S", "D1"] is None and got["S", "D5"] is None and got["S", "B4"] == 6
    assert re.search(r"2 formula results in b\.xlsx \(S!D1, D5\) are left out, because meshpool cannot calculate GROUPBY", msg), msg
    assert b"fullCalcOnLoad" in parts(p)["xl/workbook.xml"]


# ---------------------------------------------------------------- formulas of another make
def test_a_result_that_differs_each_time_is_worked_out_again(tmp_path):
    p = saved(tmp_path, {"C1": 45000, "C2": 45001, "C3": 7}, S=[("a", 1, "=TODAY()"), ("b", 2, "=C1+1"), ("c", 3, "=B1*7")])
    edit(p, {"op": "set_cell", "sheet": "S", "cell": "B2", "value": 5})
    got = stored(p)
    assert got["S", "C1"] != 45000 and got["S", "C2"] != 45001 and got["S", "C3"] == 7


def test_an_array_and_the_cells_it_fills(tmp_path):
    wb = AB.book(S=[("a", 1, 10), ("b", 2, 20), ("c", 3, 30)])
    wb["S"]["E1"] = ArrayFormula("E1:E3", "=B1:B3*C1:C3")
    wb["S"]["F1"] = "=SUM(E1:E3)"
    p = tmp_path / "b.xlsx"
    wb.save(p)
    EB.as_excel(p, {("S", "F1"): 140})
    edit(p, {"op": "set_cell", "sheet": "S", "cell": "B3", "value": 4})
    v = openpyxl.load_workbook(p, data_only=True)["S"]
    assert [v[f"E{r}"].value for r in (1, 2, 3)] == [10, 40, 120] and v["F1"].value == 170


def test_a_sheet_whose_names_have_a_prefix(tmp_path):
    p = saved(tmp_path, S=[("a", 1, "=B1*2"), ("b", 2, "=B2*2"), ("c", None, "=C1+C2")])
    x = parts(p)
    n = "xl/worksheets/sheet1.xml"
    x[n] = re.sub(rb"<(/?)(?!\?|x14|mc:|xr:)([a-zA-Z])", rb"<\1x:\2", x[n]).replace(b"xmlns=", b"xmlns:x=")
    EB.write(p, x)
    assert openpyxl.load_workbook(p)["S"]["C3"].value == "=C1+C2"
    edit(p, {"op": "set_cell", "sheet": "S", "cell": "B2", "value": 5})
    assert [stored(p)["S", c] for c in ("C1", "C2", "C3")] == [2, 10, 12]


def test_a_text_and_an_empty_text_are_results_too(tmp_path):
    p = saved(tmp_path, {"C1": "", "D1": "low & <new>"}, S=[("a", 1, '=IF(B1>3,"high","")', '=IF(C1="","low & <new>",C1)'), ("b", 2, "=B2")])
    assert not SAID.search(edit(p, {"op": "set_cell", "sheet": "S", "cell": "B2", "value": 5}))
    assert re.sub(r"\s", "", cell_xml(p, "S")["C1"]).endswith("<v></v></c>") and stored(p)["S", "D1"] == "low & <new>"
    assert not SAID.search(edit(p, {"op": "set_cell", "sheet": "S", "cell": "B1", "value": 5})) and stored(p)["S", "D1"] == "high"


# ---------------------------------------------------------------- a save the original's own XML can't take
def test_a_workbook_saved_the_old_way_has_its_results_too(tmp_path, monkeypatch):
    from meshpool_harness import xl_carry
    monkeypatch.setattr(xl_carry, "save", lambda *a, **k: xl_carry.Carried(False, "the saver can't"))
    p = tmp_path / "large.xlsx"
    AB.big(units=10).save(p)
    EB.as_excel(p)
    n = len(stored(p))
    assert n > 5000
    msg = edit(p, {"op": "set_cell", "sheet": "Unit 1", "cell": "B4", "value": 500})
    left = [k for k, v in stored(p).items() if v is None]
    assert not left or f"{len(left):,} formula results" in msg


# ---------------------------------------------------------------- nothing to say, nothing said
@pytest.mark.parametrize("name", [n for n in BOOKS if n not in ("arrays", "linked", "settings", "large")])
def test_every_result_is_right_after_each_kind_of_step_and_nothing_is_called_missing(tmp_path, name):
    b = BOOKS[name]
    letter = openpyxl.utils.get_column_letter(b.column[1])
    for i, step in enumerate((change(name, make(name, tmp_path)), {"op": "insert_rows", "sheet": b.row[0], "row": b.row[1]}, {"op": "insert_columns", "sheet": b.column[0], "column": letter})):
        folder = tmp_path / str(i)
        folder.mkdir()
        p = make(name, folder)
        had = {k for k, v in stored(p).items() if v is None}
        msg = edit(p, step)
        assert not SAID.search(msg) and {k for k, v in stored(p).items() if v is None} <= had, msg
        assert whole(p, folder) == [], step


@pytest.mark.parametrize("units", [1, 10])
def test_formulas_that_were_never_calculated_get_their_results(tmp_path, units):
    p = tmp_path / "script.xlsx"
    AB.big(units=units).save(p)                                          # as a script leaves it: formulas, no results
    assert set(stored(p).values()) == {None}
    assert not SAID.search(edit(p, {"op": "set_cell", "sheet": "Unit 1", "cell": "B4", "value": 500}))
    assert None not in stored(p).values() and (units > 1 or whole(p, tmp_path) == [])
