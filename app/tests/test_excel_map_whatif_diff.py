"""excel_map, excel_whatif and excel_diff on workbooks that are not laid out like ours: periods down, French and Arabic, dates, text, rows put in
(30 Dec 2026: the map of a workbook with 53,022 formulas took 54 seconds)."""
import datetime as dt
import importlib.util
import re
import time

import pytest
from openpyxl import load_workbook

import audit_books as A
from engines.forge.common import find_soffice
from engines.office_kits import tools as KT

pytestmark = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")


def _save(tmp_path, wb, name="m.xlsx") -> str:
    wb.save(tmp_path / name)
    return str(tmp_path / name)


def _nums(text) -> list:
    return [float(x.replace(",", "")) for x in re.findall(r"-?\d[\d,]*(?:\.\d+)?", text)]


def _near(text, value) -> bool:
    return any(abs(x - value) <= 0.006 * max(1, abs(value)) for x in _nums(text))


# ------------------------------------------------------------------------------------------------ map
@pytest.mark.parametrize("make, out", [(A.small, "Summary!B1"), (A.lender_case, "Summary!B3"), (lambda: A.bakery().wb, "Synthèse!B1"), (lambda: A.clinic().wb, "الملخص!B1"),
                                       (lambda: A.subscriptions().wb, "Results!B1"), (A.monthly_actuals, "Result!B1")])
def test_the_map_names_the_main_result(make, out, tmp_path):
    text, bad = KT.excel_map(_save(tmp_path, make()))
    assert not bad, text
    keys = text.split("## Key outputs")[1].split("\n## ")[0].replace("'", "")
    assert out in keys, keys
    assert len(re.findall(r"^\| [^|]+![A-Z]+\d+ \|", keys, re.M)) <= 8, keys


def test_the_map_of_a_large_workbook_does_not_cost_more_for_each_formula(tmp_path, monkeypatch):
    """Processor time of the map itself; LibreOffice runs in a process of its own and isn't counted."""
    from argparse import Namespace
    monkeypatch.syspath_prepend(str(KT.MODELMAP.parent))
    spec = importlib.util.spec_from_file_location("modelmap_timed", KT.MODELMAP)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    def cost(*size):
        wb = A.big(*size)
        p = _save(tmp_path, wb, f"{size[0]}.xlsx")
        n = sum(1 for ws in wb for row in ws.iter_rows() for c in row if c.data_type == "f")
        t = time.process_time()
        mod.cmd_map(Namespace(model=p, o=str(tmp_path / "map.md"), top=25, recalc=None))
        return (time.process_time() - t) / n
    a, b = min(cost(3, 12, 20) for _ in range(3)), cost(12, 60, 20)
    assert b < 2 * a, f"{1e6 * a:.0f} microseconds a formula in the small workbook, {1e6 * b:.0f} in the large one"


# ------------------------------------------------------------------------------------------------ whatif
@pytest.mark.parametrize("make, sets, out, change", [
    (A.small, ["Inputs!B2=0.2"], "Summary!B1", ("Inputs", "B2", 0.2)), (A.lender_case, ["Inputs!B7=0"], "Summary!B3", ("Inputs", "B7", 0)),
    (lambda: A.bakery().wb, ["Hypothèses!B3=0.5"], "Synthèse!B1", ("Hypothèses", "B3", 0.5)), (lambda: A.clinic().wb, ["المدخلات!B2=0.2"], "الملخص!B1", ("المدخلات", "B2", 0.2))])
def test_a_changed_input_moves_the_result_to_what_a_recalculation_gives(make, sets, out, change, tmp_path):
    text, bad = KT.excel_whatif(_save(tmp_path, make()), sets, output=str(tmp_path / "w.xlsx"))
    assert not bad, text
    sheet, cell = out.split("!")
    want = A.recalculated(_save(tmp_path, A.plant(make(), change), "want.xlsx"))[sheet][cell].value
    line = next((x for x in text.replace("'", "").splitlines() if out in x), "")
    assert line and _near(line, want), (want, text)
    got = A.recalculated(tmp_path / "w.xlsx")[sheet][cell].value
    assert abs(got - want) <= 1e-9 * max(1, abs(want))


def test_an_input_that_is_text_or_a_date_can_be_changed(tmp_path):
    wb = A.book(Inputs=[("Input", "Value"), ("Case", "Base"), ("Opening date", dt.date(2026, 3, 1)), ("Sales a month, base", 40), ("Sales a month, low", 25)],
                Plan=[("USD 000", 2026), ("Months open", "=13-MONTH(Inputs!B3)"), ("Sales", '=B2*IF(Inputs!B2="Base",Inputs!B4,Inputs!B5)')], Result=[("Sales 2026", "=Plan!B3")])
    p = _save(tmp_path, wb)
    assert A.recalculated(p)["Result"]["B1"].value == 400
    for sets, want in ((["Inputs!B2=Low"], 250), (["Inputs!B3=2026-07-01"], 240)):
        text, bad = KT.excel_whatif(p, sets, output=str(tmp_path / "w.xlsx"))
        assert not bad, text
        assert A.recalculated(tmp_path / "w.xlsx")["Result"]["B1"].value == want, (sets, text)


def test_a_change_of_a_formula_cell_is_said_to_be_one(tmp_path):
    """Setting Model!C2 types a number over its formula in the copy: the person must hear that."""
    text, _ = KT.excel_whatif(_save(tmp_path, A.small()), ["Model!C2=150"], output=str(tmp_path / "w.xlsx"))
    assert re.search(r"(?i)Model!C2[^\n]*formula|formula[^\n]*Model!C2", text), text


# ------------------------------------------------------------------------------------------------ diff
def test_a_row_put_in_is_named(tmp_path):
    """The rows below it are listed as changed too: that noise is part (b)'s to take away (30 Dec 2026)."""
    a = _save(tmp_path, A.lender_case(), "a.xlsx")
    wb = A.lender_case()
    wb["Inputs"].insert_rows(3)
    wb["Inputs"]["A3"], wb["Inputs"]["B3"] = "Price rise", 0.02
    for row in wb["Model"].iter_rows():
        for c in row:
            if isinstance(c.value, str) and c.value.startswith("="):
                c.value = re.sub(r"Inputs!\$B\$(\d+)", lambda m: f"Inputs!$B${int(m[1]) + (int(m[1]) >= 3)}", c.value)
    text, bad = KT.excel_diff(a, _save(tmp_path, wb, "b.xlsx"))
    assert not bad and "Price rise" in text, text


def test_changed_text_dates_formulas_and_values_are_all_named(tmp_path):
    def make(day, name, rate):
        wb = A.lender_case()
        wb["Inputs"]["A9"], wb["Inputs"]["B9"], wb["Inputs"]["A10"], wb["Inputs"]["B10"], wb["Inputs"]["B4"] = "Closing date", day, "Lender", name, rate
        return wb
    a = _save(tmp_path, make(dt.date(2026, 5, 1), "North Bank", 0.25), "a.xlsx")
    b = make(dt.date(2026, 6, 1), "South Bank", 0.3)
    b["Model"]["D9"] = "=-D8*0.3"
    text, bad = KT.excel_diff(a, _save(tmp_path, b, "b.xlsx"))
    assert not bad, text
    for cell in ("B9", "B10", "B4", "D9"):
        assert re.search(rf"(?<![A-Z]){cell}(?!\d)", text), (cell, text)
    assert "South Bank" in text and re.search(r"2026-06-01", text), text


def test_the_same_workbook_has_no_difference(tmp_path):
    a, b = _save(tmp_path, A.clinic().wb, "a.xlsx"), _save(tmp_path, A.clinic().wb, "b.xlsx")
    text, bad = KT.excel_diff(a, b)
    assert not bad and not re.search(r"[A-Z]+\d+[^\n]*(?:->|→)", text), text


def test_a_workbook_that_the_tools_wrote_opens_and_keeps_its_formulas(tmp_path):
    p = _save(tmp_path, A.small())
    KT.excel_whatif(p, ["Inputs!B2=0.2"], output=str(tmp_path / "w.xlsx"))
    was, now = load_workbook(p), load_workbook(tmp_path / "w.xlsx")
    assert [c.value for c in was["Model"][3]] == [c.value for c in now["Model"][3]] and now["Inputs"]["B2"].value == 0.2
