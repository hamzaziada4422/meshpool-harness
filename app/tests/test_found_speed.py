"""Work that grew with the square of the rows, points, chats or files. The steps are counted, for two sizes: no clock."""
from __future__ import annotations

import random
import sys

import pytest

from meshpool_harness.agent import left_behind as LB


def steps(module, do) -> int:
    """How many lines of this module run in do(), each round of a loop counted."""
    n, before = 0, sys.gettrace()

    def line(_frame, event, _arg):
        nonlocal n
        n += event == "line"
        return line
    sys.settrace(lambda frame, _event, _arg: line if frame.f_code.co_filename == module.__file__ else None)
    try:
        do()
    finally:
        sys.settrace(before)
    return n


# ------------------------------------------------------------------- the note about files left behind, in a long workbook

def _typed(monkeypatch, **books):
    """Workbooks as {(sheet, cell): what is typed there}, without the files."""
    from engines.forge import own_layout
    monkeypatch.setattr(own_layout, "raw_cells", lambda path: dict(books[str(path).partition(".")[0]]))


@pytest.mark.parametrize("more", [0, 0.3])                   # one rate is another, or every price too
def test_the_look_for_changed_figures_grows_with_the_rows_and_no_faster(monkeypatch, more):
    def book(rows, rate, add):
        out = {("P", "A1"): "Discount rate", ("P", "B1"): rate, ("P", "A2"): "Item", ("P", "B2"): "Price", ("P", "C2"): "Cost"}
        for i in range(rows):
            out |= {("P", f"A{i + 3}"): f"Item {i}", ("P", f"B{i + 3}"): 100.5 + i + add, ("P", f"C{i + 3}"): 5000.25 + i}
        return out

    def work(rows):
        _typed(monkeypatch, old=book(rows, 0.08, 0), new=book(rows, 0.09, more))
        return steps(LB, lambda: got.append(LB.changed("old.xlsx", "new.xlsx")))
    got = []
    assert work(400) < 2.3 * work(200)
    assert got == [[], []] if more else [[(0.08, 0.09)]] * 2      # more than twelve are new data


def test_a_figure_stands_under_the_nearest_words_above_it_and_beside_the_nearest_on_its_left(monkeypatch):
    from openpyxl.utils.cell import get_column_letter
    rnd = random.Random(4)
    for _ in range(150):
        at = {(s, r, c): rnd.choice(["Rent", "Rate (8%)", "", True, 2025, 1899, "=A1", 0.08, 5.5, 1250.75, 12, -3.5])
              for s in ("Two", "One") for r in range(1, 7) for c in range(1, 5) if rnd.random() < 0.7}
        cell = {k: (k[0], f"{get_column_letter(k[2])}{k[1]}") for k in at}
        _typed(monkeypatch, one={cell[k]: v for k, v in at.items()})
        figures = {k: v for k, v in at.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
        words = {k: v for k, v in at.items() if k not in figures and not str(v).startswith("=") or v in range(1900, 2101)}
        want = {cell[s, r, c]: (v, next((words[s, r, i] for i in range(c - 1, 0, -1) if (s, r, i) in words), None),
                                next((words[s, i, c] for i in range(r - 1, 0, -1) if (s, i, c) in words), None))
                for (s, r, c), v in figures.items()}
        assert LB._heads("one.xlsx") == want and list(LB._heads("one.xlsx")) == list(want)
