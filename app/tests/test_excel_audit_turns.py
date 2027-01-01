"""Typed and worked out columns that take turns (January | January to date | February | February to date) say nothing about a typed figure between two formulas."""
from __future__ import annotations

from pathlib import Path

import openpyxl
import pytest

import audit_books as A
from engines.forge import own_layout

MONTHS = ("Jan-27", "Feb-27", "Mar-27", "Apr-27", "May-27")


def _turns(rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Model"
    ws.append(["", *(h for m in MONTHS for h in (m, f"{m} YTD"))])
    for j, name in enumerate(rows):
        r, row = j + 2, [name]
        for k in range(len(MONTHS)):
            a, b, c = (openpyxl.utils.get_column_letter(x) for x in (1 + 2 * k, 2 + 2 * k, 3 + 2 * k))
            row += [100 * (3 - j) + 7 * k + 5 * k % 9, f"={b}{r}" if not k else f"={a}{r}+{b}{r}"]
        ws.append(row)
    wb.save("t.xlsx")
    return Path("t.xlsx")


@pytest.mark.parametrize("rows", [("Sales",), ("Sales", "Rent"), ("Sales", "Rent", "Pay")])
def test_a_right_book_with_typed_and_worked_out_columns_in_turn(rows, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    p = _turns(rows)
    found = A.check(tmp_path, openpyxl.load_workbook(p))
    assert not [f for f in found if f["level"] == "fault" or "typed" in f["message"]], A.told(found)
    assert own_layout.slips(p, set(own_layout.raw_cells(p))) == []


def test_a_number_over_a_formula_between_formulas_is_still_told(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["", 2026, 2027, 2028, 2029, 2030])
    ws.append(["Sales", 1, 2, 3, 4, 5])
    ws.append(["Cost", "=B2*.5", "=C2*.5", 9, "=E2*.5", "=F2*.5"])
    wb.save("s.xlsx")
    assert [x["where"] for x in own_layout.slips(Path("s.xlsx"), set(own_layout.raw_cells("s.xlsx")))] == ["Sheet!D3"]
