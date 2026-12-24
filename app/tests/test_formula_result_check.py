"""Office direct: formulas written this turn are recalculated through LibreOffice before the answer (sb-56921)."""
import os
import time

import openpyxl
import pytest

from meshpool_harness import office_runtime
from meshpool_harness.agent import core as C

ASK = ("I am struggling to get a SUMPRODUCT formula to work correctly. In in.xlsx the formula in C15 yields an "
       "incorrect result. How do I fix this?")
OLD = "=SUMPRODUCT(--(MOD(COLUMN(C3:N3)-COLUMN(C3),4)=0)*($A$3:$A$10=B15)*(C3:N3))"
GOOD = "=SUMPRODUCT((MOD(COLUMN($C$3:$N$10)-COLUMN($C$3),4)=0)*($A$3:$A$10=B15)*$C$3:$N$10)"


@pytest.fixture(autouse=True)
def _lo(monkeypatch):
    monkeypatch.setenv("MH_ALLOW_SYSTEM_SOFFICE", "1")
    if not office_runtime.find_soffice():
        pytest.skip("no LibreOffice here")


def _book(path, c15):
    wb = openpyxl.Workbook()
    ws = wb.active
    rows = {3: (12345, {"C": 500, "G": 11}), 7: (12365, {"C": 14, "G": 260, "K": 20})}
    for r, (key, cells) in rows.items():
        ws[f"A{r}"] = key
        for col, v in cells.items():
            ws[f"{col}{r}"] = v
    ws["B15"], ws["C15"] = 12365, c15
    wb.save(path)


def _turn(tmp_path, c15):
    _book(tmp_path / "in.xlsx", OLD)
    os.utime(tmp_path / "in.xlsx", (1, 1))
    t0 = time.time() - 1
    _book(tmp_path / "out.xlsx", c15)
    C._recent_office.__dict__.pop("cache", None)
    return C._formula_result_miss(ASK, tmp_path, t0)


def test_an_error_after_recalculation_is_caught(tmp_path):
    msg = _turn(tmp_path, "=SUMPRODUCT(A3:A10*C3:N3)+FOO(1)")
    assert "C15" in msg and "error" in msg


def test_a_fix_that_gives_the_same_wrong_result_is_caught(tmp_path):
    msg = _turn(tmp_path, OLD.replace("--(", "("))
    assert "same results" in msg and "C15" in msg


def test_a_real_fix_passes(tmp_path):
    assert _turn(tmp_path, GOOD) == ""


def test_untouched_formulas_are_not_judged(tmp_path):
    assert _turn(tmp_path, OLD) == ""


def test_no_libreoffice_run_when_no_formula_changed(tmp_path, monkeypatch):
    calls = []
    real = C._recalc_formulas
    monkeypatch.setattr(C, "_recalc_formulas", lambda *a, **k: calls.append(a) or real(*a, **k))
    assert _turn(tmp_path, OLD) == "" and calls == []


@pytest.mark.parametrize("formula, err", [
    ("=1/0", "#DIV/0!"), ("=FOO(1)", "#NAME?"), ("=NA()", "#N/A"), ("=SQRT(-1)", "#NUM!"),
    ('="a"+1', "#VALUE!"), ("=NoSuchSheet!A1", "#REF!"), ("=A1:A2 B1:B2", "#NULL!")])
def test_every_error_type_in_a_code_built_workbook_is_caught(tmp_path, formula, err):
    """Zero errors in any sheet (Hamza, 9 Dec 2026): a fresh workbook written by a script is recalculated and every
    error value, including one from a missing sheet or name, is sent back for repair."""
    t0 = time.time() - 1
    wb = openpyxl.Workbook()
    wb.active["A1"], wb.active["A2"], wb.active["D4"] = 1, 2, formula
    wb.save(tmp_path / "model.xlsx")
    C._recent_office.__dict__.pop("cache", None)
    msg = C._formula_result_miss("Build me a small model in Excel", tmp_path, t0)
    assert "D4" in msg and "come out as errors" in msg, msg   # LibreOffice names some of these its own way


def test_a_name_error_is_let_through_only_for_a_function_somebody_has(tmp_path, monkeypatch):
    """LibreOffice says #NAME? for a misspelled function, for the person's add-in and for Excel's newest ones alike."""
    from meshpool_harness.checkpoints import Checkpoints
    root = tmp_path / "proj"
    root.mkdir()

    def book(*formulas):
        wb = openpyxl.Workbook()
        wb.active["A1"] = 3
        for i, f in enumerate(formulas, 1):
            wb.active[f"B{i}"] = f
        wb.save(root / "m.xlsx")
    book("=MyRate(A1)")
    cp = Checkpoints(str(root), tmp_path / "store")
    cp.begin_turn("edit")
    t0 = time.time() - 1

    def check(ask="Add a row to m.xlsx"):
        C._recent_office.__dict__.pop("cache", None)
        return C._formula_result_miss(ask, root, t0, cp)
    book("=MyRate(A1)", "=MyRate(A1)*2", '=_xlfn.STOCKHISTORY("X",A1)')
    assert check() == ""                                        # used before the turn, or Excel's own
    book("=MyRate(A1)", "=SUMM(A1)")
    msg = check()
    assert "B2" in msg and "no function SUMM" in msg and "MYRATE" not in msg, msg
    book("=MyRate(A1)", '=BDP("X","PX_LAST")')
    assert "no function BDP" in check()
    assert check("Add the BDP price to m.xlsx") == ""           # the person asked for it by name
