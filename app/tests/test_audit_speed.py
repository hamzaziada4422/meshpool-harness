"""The checks of the logic at size: what a formula costs doesn't grow with the workbook it stands in (30 Dec 2026: 53,022 formulas took 19
seconds, and with 100 sheets each formula took five times as long as with 8). The bounds are ratios of processor time, so a slow or busy computer changes nothing."""
import random
import time

import pytest
from openpyxl import Workbook
from openpyxl.utils import get_column_letter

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


def _sheets(**sheets) -> Workbook:
    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for row in rows:
            ws.append(row)
    return wb


# ------------------------------------------------------------------------------------------------ the shortcuts give what looking at every cell gives
@pytest.mark.parametrize("seed", range(6))
def test_the_lookups_of_a_book_give_what_a_plain_search_gives(seed):
    rnd = random.Random(seed)
    wb = _sheets(One=[], Two=[])
    for ws in wb.worksheets:
        for _ in range(260):
            r, c = rnd.randint(1, 40), rnd.randint(1, 9)
            a, b_ = sorted((rnd.randint(1, 40), rnd.randint(1, 40)))
            d, e = sorted((rnd.randint(1, 9), rnd.choice((rnd.randint(1, 9), 9, 300))))
            on = rnd.choice(("", "One!", "Two!"))
            area = rnd.choice((f"{on}{get_column_letter(d)}{a}:{get_column_letter(e)}{b_}", f"{on}{get_column_letter(d)}{a}:{get_column_letter(d)}{b_}", f"{on}{get_column_letter(d)}:{get_column_letter(d)}"))
            ws.cell(r, c).value = rnd.choice((rnd.randint(1, 99), "Sales, USD", 2025, f"=SUM({area})", f"={on}{get_column_letter(d)}{a}*2+{get_column_letter(d)}{b_}", f"={get_column_letter(d)}{a}"))
        if rnd.random() < .7:
            ws.merge_cells("C5:E6")
    b = Book(wb)
    reads = {x.key: x for x in b.formulas}

    def held(n):
        _, sh, r1, c1, r2, c2 = n[:6]
        return [b.cells[k] for k in sorted(b.cells) if k[0] == sh and r1 <= k[1] <= r2 and c1 <= k[2] <= c2]

    for x in b.formulas:
        for n in x.refs:
            assert b.inside(n) == held(n), (x.where, x.f)
    by = {k: {x.key for x in b.formulas if any(k[0] == n[1] and n[2] <= k[1] <= n[4] and n[3] <= k[2] <= n[5] for n in x.refs)} for k in b.cells}
    order = {k: i for i, k in enumerate(reads)}
    for k in b.cells:
        assert {y.key for y in b.readers(k)} == by[k] and b.is_read(k) == bool(by[k])
        assert [y.key for y in b.users(k)] == sorted(by[k], key=order.get)
    for k in rnd.sample(sorted(b.cells), 12):
        seen, todo = {k}, [k]
        while todo:
            todo += (new := by[todo.pop()] - seen)
            seen |= new
        assert {y.key for y in b.after([k])} == seen - {k}
    left = dict(reads)
    while True:
        done = [k for k in left if not any(k in by[j] for j in left)]
        if not done:
            break
        for k in done:
            del left[k]
    assert set(b.unsettled()) == set(left)
