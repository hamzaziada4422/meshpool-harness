"""A table of outcomes over two inputs follows them (31 Dec 2026: the middle row and column of a grid were typed, a person changed the input, and the
check that compares the middle with the result gave a false alarm).

Door: s.grid(title, formula, down=(name, cell, step), across=(name, cell, step), format, result=) in sheet.py of the skill excel-model. "[name]" in the
formula is the value of the axis. No data table of Excel: every cell is an ordinary formula."""
import importlib.util
from pathlib import Path

import pytest
from openpyxl import load_workbook

import build_desk as D
from engines.forge.common import find_soffice

FILE = Path(__file__).resolve().parents[1] / "defaults" / "skills" / "excel-model" / "sheet.py"
spec = importlib.util.spec_from_file_location("sheet", FILE)
K = importlib.util.module_from_spec(spec)
spec.loader.exec_module(K)
needs_office = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")


def _value(path, formula=None, rtl=False, **kw):
    """Cash flow of 100 for ever, growing: value = 100*(1+g)/(r-g)."""
    b = K.Book(rtl=rtl)
    x = b.sheet("Inputs", "Inputs").inputs([("Cash flow", 100, "#,##0", "Plan"), ("Rate", 0.1, "0.0%", "Bank"), ("Growth", 0.02, "0.0%", "Plan")])
    s = b.sheet("Value", "The value")
    t = s.table(["Line", "Now"], [["Next year", f"={x['Cash flow']}*(1+{x['Growth']})"], ["Value", f"={x['Cash flow']}*(1+{x['Growth']})/({x['Rate']}-{x['Growth']})"]])
    mid = s.grid("Value by rate and growth", (formula or "={c}*(1+[Growth])/([Rate]-[Growth])").format(c=x["Cash flow"], next=t.at("Now", "Next year"), g=x["Growth"]),
                 down=("Rate", x["Rate"], 0.01), across=("Growth", x["Growth"], 0.005), format="#,##0", result=t.at("Now", "Value"), **kw)
    return b.save(path), mid.replace("$", "").replace("'", ""), x


def _grid(path):
    wb = D.worked(path)
    ws = wb["Value"]
    corner = D.find(ws, "Rate down") or D.find(ws, "Growth")
    n = corner.row
    return wb, [[ws.cell(r, c).value for c in range(1, 7)] for r in range(n, n + 6)]


@needs_office
def test_the_grid_is_right_and_moves_with_its_inputs(tmp_path):
    said, mid, x = _value(tmp_path / "a.xlsx")
    assert said == []
    for rate, growth in ((0.1, 0.02), (0.12, 0.03)):
        wb = load_workbook(tmp_path / "a.xlsx")
        for name, v in (("Rate", rate), ("Growth", growth)):
            wb["Inputs"][x[name].rpartition("!")[2].replace("$", "")] = v
        wb.save(tmp_path / "b.xlsx")
        got, (head, *rows) = _grid(tmp_path / "b.xlsx")
        assert head[1:] == pytest.approx([growth + k * 0.005 for k in (-2, -1, 0, 1, 2)])
        assert [r[0] for r in rows] == pytest.approx([rate + k * 0.01 for k in (-2, -1, 0, 1, 2)])
        for r in rows:
            assert r[1:] == pytest.approx([100 * (1 + g) / (r[0] - g) for g in head[1:]])
        assert got["Value"][mid.partition("!")[2]].value == pytest.approx(rows[2][3])
        assert {c.value for c in D.cells(got) if c.value in ("ok", "check")} == {"ok"}               # the middle is the result, also after the change


@needs_office
def test_the_step_is_a_cell_and_no_figure_is_typed_in_a_formula(tmp_path):
    from engines.sheets import audit
    _value(tmp_path / "a.xlsx")
    ws = load_workbook(tmp_path / "a.xlsx")["Value"]
    step = D.find(ws, "Rate, step", exact=True).offset(0, 1)
    assert step.value == 0.01 and step.font.color.rgb[-6:] == "0000FF" and step.number_format == "0.0%"
    D.worked(tmp_path / "a.xlsx")
    got = audit.report(str(tmp_path / "a.xlsx"))
    assert got["opened"] and not [f for f in got["findings"] if str(f.get("where", "")).startswith("Value!") and not str(f["where"]).endswith("B5")], got["findings"]


def test_a_part_that_stays_at_todays_value_is_named(tmp_path):
    """The next cash flow is worked out with the growth of the input: only the middle column would be right."""
    said, *_ = _value(tmp_path / "a.xlsx", "={next}/([Rate]-[Growth])")
    assert len(said) == 1 and "Value!B4" in said[0] and "Growth" in said[0] and "today" in said[0], said


def test_a_result_scaled_by_its_own_input_is_no_fault(tmp_path):
    said, *_ = _value(tmp_path / "a.xlsx", "={next}/(1+{g})*(1+[Growth])/([Rate]-[Growth])")
    assert said == []


@pytest.mark.parametrize("formula, why", [("=5/([Rate]-1)", "Growth"), ("=[Rate]*[Growth]*[Prize]", "Prize")])
def test_a_formula_that_does_not_use_both_axes_is_refused(formula, why, tmp_path):
    with pytest.raises((KeyError, ValueError), match=why):
        _value(tmp_path / "a.xlsx", formula)


@needs_office
def test_more_or_fewer_steps_and_an_arabic_book(tmp_path):
    said, mid, _ = _value(tmp_path / "a.xlsx", rtl=True, steps=1)
    ws = D.worked(tmp_path / "a.xlsx")["Value"]
    assert said == [] and ws[mid.partition("!")[2]].value == pytest.approx(1275) and "step" not in D.words_of(ws) and "down" not in D.words_of(ws)


@needs_office
@pytest.mark.parametrize("sign", ["", "="])
def test_a_step_can_be_the_cell_of_an_input(sign, tmp_path):
    """The step was written as the words 'Grid'!$B$7, so 24 of 25 outcomes were #VALUE! (31 Dec 2026)."""
    b = K.Book(small=True)
    s = b.sheet("Grid", "Grid")
    x = s.inputs([("Cash", 100, "#,##0", "Plan"), ("Rate", 0.1, "0.0%", "Bank"), ("Growth", 0.02, "0.0%", "Plan"), ("Rate step", 0.01, "0.0%", "Plan"), ("Growth step", 0.005, "0.0%", "Plan")])
    mid = s.grid("Value", "=" + x["Cash"] + "/([Rate]-[Growth])", down=("Rate", x["Rate"], sign + x["Rate step"]), across=("Growth", x["Growth"], sign + x["Growth step"]))
    assert b.save(tmp_path / "a.xlsx") == []
    for step in (0.01, 0.02):
        wb = load_workbook(tmp_path / "a.xlsx")
        wb["Grid"][x["Rate step"].rpartition("!")[2].replace("$", "")] = step
        wb.save(tmp_path / "b.xlsx")
        ws = D.worked(tmp_path / "b.xlsx")["Grid"]
        at = ws[mid.rpartition("!")[2].replace("$", "")]
        for i in range(-2, 3):
            assert ws.cell(at.row + i, 1).value == pytest.approx(0.1 + i * step)
            assert [ws.cell(at.row + i, at.column + k).value for k in range(-2, 3)] == pytest.approx([100 / (0.1 + i * step - 0.02 - k * 0.005) for k in range(-2, 3)])
    assert ws.cell(D.find(ws, "Rate, step", exact=True).row, 2).number_format == "0.0%"
