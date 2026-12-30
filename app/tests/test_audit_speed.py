"""The checks of the logic at size: what a formula costs doesn't grow with the workbook it stands in (30 Dec 2026: 53,022 formulas took 19
seconds, and with 100 sheets each formula took five times as long as with 8). The bounds are ratios of processor time, so a slow or busy computer changes nothing."""
import time

import pytest

import audit_books as A
from engines.forge.common import find_soffice
from engines.sheets import graph, logic
from engines.sheets.graph import Book

pytestmark = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")


def _cost(p, *size) -> tuple:
    """(processor seconds for each formula, what was found)"""
    wb = A.big(*size)
    wb.save(p)
    vals = A.recalculated(p)
    b = Book(wb, vals)
    n = len(b.formulas)
    best, found = None, []
    for _ in range(5 if n < 2000 else 2):                  # the smallest of a few: a busy computer only ever adds
        t = time.process_time()
        found = logic.findings(wb, vals, b)
        t = time.process_time() - t
        best = t if best is None else min(best, t)
    return best / n, found


@pytest.mark.parametrize("small, large", [((6, 24, 20), (6, 120, 20)), ((8, 12, 6), (100, 12, 6))], ids=["longer rows", "more sheets"])
def test_a_formula_costs_the_same_in_a_large_sheet(small, large, tmp_path):
    a, one = _cost(tmp_path / "small.xlsx", *small)
    c, two = _cost(tmp_path / "large.xlsx", *large)
    assert one == two == []
    assert c < 2 * a, f"{1e6 * a:.0f} microseconds a formula in the small workbook, {1e6 * c:.0f} in the large one"


def test_what_is_too_large_to_check_is_said(tmp_path, monkeypatch):
    from engines.sheets import shake
    monkeypatch.setattr(graph, "MAX_CELLS", 20)
    p = tmp_path / "m.xlsx"
    A.lender_case().save(p)
    found, note = shake.check(str(p))
    assert found == [] and "too many cells" in note
