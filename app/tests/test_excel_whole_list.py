"""add_row under a list whose lines look over all of it: rank, share of the largest and of the sum, doubles, gap to the average, sum of the group."""
from __future__ import annotations

import pytest
from tests.test_excel_edit_breaker_r1 import _here, book, edit, words  # noqa: F401 (the fixture shuts LibreOffice off)

NAMES, AMOUNTS = ["Cairo", "Giza", "Cairo", "Luxor"], [200, 300, 400, 500]
WHOLE = {
    "rank": "=RANK(B{r},$B$2:$B${e})", "share of the largest": "=B{r}/MAX($B$2:$B${e})", "share of the sum": "=B{r}/SUM($B$2:$B${e})", "doubles": "=COUNTIF($A$2:$A${e},A{r})",
    "gap to the average": "=B{r}-AVERAGE(B$2:B${e})", "group": "=SUMIF($A$2:$A${e},A{r},$B$2:$B${e})", "no dollars": "=B{r}/SUM(B2:B{e})", "from the heading": "=B{r}/MAX($B$1:$B${e})",
    "sheet named": "=B{r}/MAX(M!$B$2:$B${e})"}


def shops(f, n=4, total=True):
    book(M=[["Shop", "Sales", "Measure"], *[[NAMES[i], AMOUNTS[i], f.format(r=i + 2, e=n + 1, p=i + 1)] for i in range(n)], *([["Total", f"=SUM(B2:B{n + 1})"]] if total else [])])


def measures(f, n):
    return [f["M", f"C{r}"] for r in range(2, n + 2)]


@pytest.mark.parametrize("total", [True, False])
@pytest.mark.parametrize("kind", WHOLE)
def test_every_line_looks_over_the_new_one_too(kind, total):
    shops(WHOLE[kind], total=total)
    msg, bad, f, v = edit({"op": "add_row", "sheet": "M", "values": ["Cairo", 1000]})
    assert not bad and measures(f, 5) == [WHOLE[kind].format(r=r, e=6) for r in range(2, 7)], (msg, measures(f, 5))
    if kind == "share of the largest":
        assert [v["M", f"C{r}"] for r in range(2, 7)] == [.2, .3, .4, .5, 1]


@pytest.mark.parametrize("end", [5, 6], ids=["the range as it was", "the range as it will be"])
def test_a_formula_given_with_the_new_line(end):
    shops(WHOLE["rank"])
    _, _, f, _ = edit({"op": "add_row", "sheet": "M", "values": ["Aswan", 1000, f"=RANK(B6,$B$2:$B${end})"]})
    assert measures(f, 5) == [WHOLE["rank"].format(r=r, e=6) for r in range(2, 7)]


@pytest.mark.parametrize("kind", ["rank", "no dollars"])
def test_three_lines_in_one_go(kind):
    shops(WHOLE[kind])
    _, _, f, _ = edit(*[{"op": "add_row", "sheet": "M", "values": [n, 10]} for n in ("Aswan", "Minya", "Qena")])
    assert measures(f, 7) == [WHOLE[kind].format(r=r, e=8) for r in range(2, 9)] and f["M", "B9"] == "=SUM(B2:B8)"


@pytest.mark.parametrize("formula", ["=SUM($B$2:B{r})", "=SUM(B$2:B{r})", "=SUM($B$2:$B${r})", "=B{r}/SUM($B$2:B{r})", "=AVERAGE(B{p}:B{r})"])
def test_a_running_one_is_left_alone_and_nothing_is_said(formula):
    shops(formula)
    msg, _, f, _ = edit({"op": "add_row", "sheet": "M", "values": ["Aswan", 1000, formula.format(r=6, p=5)]})
    assert measures(f, 5) == [formula.format(r=r, p=r - 1) for r in range(2, 7)] and "C5" not in words(msg), msg


@pytest.mark.parametrize("formula", ["=B{r}/SUM($B$2:$B${e})", "=B{r}/SUM(B2:B{e})"])
def test_in_a_list_of_one_line_nobody_can_tell(formula):
    shops(formula, n=1)
    msg, _, f, _ = edit({"op": "add_row", "sheet": "M", "values": ["Aswan", 1000]})
    assert f["M", "C2"] == formula.format(r=2, e=2) and "C2" in words(msg) and "still end" in words(msg) and "row 3" in words(msg), msg


def test_from_this_line_to_the_end_is_named():
    shops("=SUM(B{r}:B$5)")
    msg, _, f, _ = edit({"op": "add_row", "sheet": "M", "values": ["Aswan", 1000, 0]})
    assert measures(f, 4) == [f"=SUM(B{r}:B$5)" for r in range(2, 6)] and "C2:C5 (=SUM(B2:B$5)) still end on row 5" in words(msg), msg


def test_the_last_group_has_its_own_range():
    book(M=[["Shop", "Sales", "Share"], ["A", 1, "=B2/SUM(B$2:B$3)"], ["B", 3, "=B3/SUM(B$2:B$3)"], ["Subtotal", "=SUM(B2:B3)"],
            ["C", 2, "=B5/SUM(B$5:B$6)"], ["D", 2, "=B6/SUM(B$5:B$6)"], ["Subtotal", "=SUM(B5:B6)"]])
    _, _, f, _ = edit({"op": "add_row", "sheet": "M", "values": ["E", 4]})
    assert [f["M", f"C{r}"] for r in (2, 3, 5, 6, 7)] == ["=B2/SUM(B$2:B$3)", "=B3/SUM(B$2:B$3)", *[f"=B{r}/SUM(B$5:B$7)" for r in (5, 6, 7)]]
