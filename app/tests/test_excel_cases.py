"""A main result comes with what it depends on most, a low and a high case with reasons, and the value an input needs for it to turn (31 Dec 2026: a
result left alone).

Door: the office tool excel_cases(path, cases, result=None, output=None, limit=0). cases: [{"input": "Inputs!B2", "low": 9, "high": 12,
"reason": "..."}]: in the low case every input has its low value, in the high case its high one. limit: the value of the result that the turning
points are for, nothing when it is left out. The answer is a copy with one sheet more; the person's own file is not touched."""
import re

import pytest
from openpyxl import Workbook, load_workbook

import build_desk as D
from engines.forge.common import find_soffice

pytestmark = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
CASES = [{"input": "Inputs!B2", "low": 9, "high": 12, "reason": "the two offers of November"}, {"input": "Inputs!B3", "low": 90, "high": 130, "reason": "the weakest and the best year since 2019"}]


def shop(price=10, units=100, cost=800):
    """Profit = price * units - cost, over a tab of its own: 200."""
    wb = Workbook()
    i = wb.active
    i.title = "Inputs"
    for r in (["Input", "Value", "Source"], ["Price", price, "Price list"], ["Units", units, "Order book"], ["Fixed cost", cost, "Ledger"], ["Case", 1, "1 to 3"]):
        i.append(r)
    m = wb.create_sheet("Model")
    for r in (["Line", 2027], ["Sales", "=Inputs!B2*Inputs!B3"], ["Fixed cost", "=-Inputs!B4*CHOOSE(Inputs!B5,1,1.2,1.5)"], ["Profit", "=B2+B3"]):
        m.append(r)
    s = wb.create_sheet("Summary")
    s["A1"], s["B1"] = "Profit 2027", "=Model!B4"
    return wb


def _run(tmp_path, wb=None, **kw):
    """(what the tool said, failed, the workbook it made, the name of the new sheet)."""
    (wb or shop()).save(tmp_path / "shop.xlsx")
    before = (tmp_path / "shop.xlsx").read_bytes()
    text, bad = D.office("excel_cases", tmp_path, path="shop.xlsx", output="cases.xlsx", **{"cases": CASES, "result": "Summary!B1", **kw})
    assert (tmp_path / "shop.xlsx").read_bytes() == before, "their file was changed"
    out = tmp_path / "cases.xlsx"
    new = [n for n in load_workbook(out).sheetnames if n not in ("Inputs", "Model", "Summary")] if out.exists() else []
    return text, bad, out, new[0] if new else ""


def _rows(ws) -> list:
    return [[c.value for c in row if c.value is not None] for row in ws.iter_rows()]


def _set(path, out, **cells):
    wb = load_workbook(path)
    for at, v in cells.items():
        wb["Inputs"][at] = v
    wb.save(out)
    return D.worked(out)


def test_the_cases_are_what_a_full_recalculation_gives(tmp_path):
    text, bad, out, name = _run(tmp_path)
    assert not bad and name, text
    ws = D.worked(out)[name]
    low = _set(tmp_path / "shop.xlsx", tmp_path / "l.xlsx", B2=9, B3=90)["Summary"]["B1"].value
    high = _set(tmp_path / "shop.xlsx", tmp_path / "h.xlsx", B2=12, B3=130)["Summary"]["B1"].value
    assert (low, high) == (10, 760)
    assert any(all(any(isinstance(v, (int, float)) and abs(v - want) < 1e-6 for v in row) for want in (low, 200, high)) for row in _rows(ws)), _rows(ws)
    said = D.words_of(ws)
    assert "the two offers of November" in said and "the weakest and the best year since 2019" in said and "Profit 2027" in said


def test_the_inputs_that_move_it_most_come_first(tmp_path):
    """A tenth more on price or units moves profit by 100, on the fixed cost by 80."""
    _, _, out, name = _run(tmp_path)
    said = D.words_of(load_workbook(out)[name])
    assert "Fixed cost" in said and min(said.index("Price"), said.index("Units")) < said.index("Fixed cost")


@pytest.mark.parametrize("limit, turns", [(0, {"Price": 8, "Units": 80}), (500, {"Price": 13, "Units": 130})])
def test_the_turning_point_put_back_gives_the_limit(limit, turns, tmp_path):
    text, _, out, name = _run(tmp_path, **({"limit": limit} if limit else {}))
    rows = _rows(load_workbook(out)[name])
    for (label, want), cell in zip(turns.items(), ("B2", "B3")):
        got = [v for row in rows if any(label == str(x).strip() or str(x).startswith(label) for x in row) for v in row if isinstance(v, (int, float)) and abs(v - want) < 0.01]
        assert got, (label, rows, text)
        assert _set(tmp_path / "shop.xlsx", tmp_path / "t.xlsx", **{cell: got[0]})["Summary"]["B1"].value == pytest.approx(limit, abs=0.5)


def test_the_sheet_says_run_again_when_the_model_has_moved(tmp_path):
    _, _, out, name = _run(tmp_path)
    assert "run again" not in D.words_of(D.worked(out)[name]).lower()
    assert "run again" in D.words_of(_set(out, tmp_path / "moved.xlsx", B4=750)[name]).lower()


# ---------------------------------------------------------------------------------------------- what it does not make up
@pytest.mark.parametrize("reason", ["", "   ", None])
def test_a_case_without_a_reason_is_refused(reason, tmp_path):
    text, bad, out, _ = _run(tmp_path, cases=[CASES[0], {**CASES[1], "reason": reason}])
    assert bad and re.search(r"Units|Inputs!B3", text) and "reason" in text.lower() and not out.exists(), text


def test_a_result_that_never_reaches_the_limit_is_said_to(tmp_path):
    wb = shop()
    wb["Model"]["B4"] = "=B2*B2+800"
    text, bad, out, name = _run(tmp_path, wb, cases=CASES[:1])
    said = text + D.words_of(load_workbook(out)[name])
    assert not bad and re.search(r"(?i)no value|never|not reach|out of reach|does not get", said), said


def test_a_switch_is_not_moved_by_a_tenth(tmp_path):
    text, _, out, name = _run(tmp_path)
    said = text + D.words_of(load_workbook(out)[name])
    assert not re.search(r"(?<![\d.])1\.1(?!\d)", said), said


def test_an_input_that_can_not_be_followed_is_named(tmp_path):
    wb = shop()
    wb["Inputs"]["A6"], wb["Inputs"]["B6"] = "Region", 4
    wb["Model"]["B2"] = '=Inputs!B2*Inputs!B3+N(INFO("numfile"))*0+CELL("row",Inputs!B6)*0'
    text, bad, out, name = _run(tmp_path, wb, cases=[*CASES, {"input": "Inputs!B6", "low": 3, "high": 5, "reason": "two regions may close"}])
    said = text + (D.words_of(load_workbook(out)[name]) if name else "")
    assert re.search(r"Region|Inputs!B6", said), said


@pytest.mark.parametrize("cell", ["Model!B4", "Inputs!A2", "Nowhere!B2"])
def test_a_case_on_what_is_no_input_is_refused_by_name(cell, tmp_path):
    text, bad, out, _ = _run(tmp_path, cases=[{**CASES[0], "input": cell}])
    assert bad and cell in text and not out.exists(), text


def test_building_a_model_of_any_kind_has_a_route():
    from engines.office_kits import route
    for ask in ("build a weekly cash forecast in Excel", "unit economics workbook for a subscription business", "debt schedule with a low and a high case"):
        said, bad = route.office_find(ask)
        assert not bad and "excel_cases" in said, (ask, said)
