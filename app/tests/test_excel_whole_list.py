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


BLOCK = {"rank": "=RANK(B{r},$B${a}:$B${e})", "share": "=B{r}/SUM(B${a}:B${e})", "no dollars": "=B{r}/SUM(B{a}:B{e})"}


def years(f, sizes, total=True, once=False):
    """Years under each other, with no subtotal between them; the formula reads its own year."""
    rows, r = [["Year", "Sales", "Within the year"]], 2
    for k, n in enumerate(sizes):
        rows += [[None if once and i else 2024 + k, 100 * (r + i), f.format(r=r + i, a=r, e=r + n - 1)] for i in range(n)]
        r += n
    book(M=rows + ([["Total", f"=SUM(B2:B{r - 1})"]] if total else []))
    return r - 1, r - n                                # the last line, and the first of its year


@pytest.mark.parametrize("once", [False, True], ids=["each line", "first line only"])
@pytest.mark.parametrize("total", [True, False])
@pytest.mark.parametrize("sizes", [(3, 2), (2, 3), (1, 4), (2, 2, 4)], ids=str)
@pytest.mark.parametrize("kind", BLOCK)
def test_all_lines_of_the_last_year_take_the_new_one_in(kind, sizes, total, once):
    e, a = years(BLOCK[kind], sizes, total, once)
    msg, bad, f, _ = edit({"op": "add_row", "sheet": "M", "values": [2023 + len(sizes), 5]})
    assert not bad and [f["M", f"C{r}"] for r in range(a, e + 2)] == [BLOCK[kind].format(r=r, a=a, e=e + 1) for r in range(a, e + 2)], msg
    assert f["M", "C2"] == BLOCK[kind].format(r=2, a=2, e=sizes[0] + 1) and "still end" not in words(msg), msg


@pytest.mark.parametrize("kind", ["rank", "share"])
def test_the_first_line_of_the_next_year_leaves_all_of_the_last_one_and_names_it(kind):
    e, a = years(BLOCK[kind], (3, 3))
    msg, _, f, _ = edit({"op": "add_row", "sheet": "M", "values": [2026, 5]})
    assert [f["M", f"C{r}"] for r in range(5, 8)] == [BLOCK[kind].format(r=r, a=5, e=7) for r in range(5, 8)]
    assert f"C5:C8 ({BLOCK[kind].format(r=5, a=5, e=7)}) still end on row 7" in words(msg), msg


def test_lines_of_this_year_and_the_next_in_one_go():
    e, a = years(BLOCK["rank"], (3, 3))
    msg, _, f, _ = edit(*[{"op": "add_row", "sheet": "M", "values": [y, 5]} for y in (2025, 2025, 2026, 2026)])
    assert [f["M", f"C{r}"] for r in range(5, 10)] == [f"=RANK(B{r},$B$5:$B$9)" for r in range(5, 10)] and f["M", "B12"] == "=SUM(B2:B11)", msg
    assert "C5:C10 (=RANK(B5,$B$5:$B$9)) still end on row 9" in words(msg), msg


def test_a_year_of_one_line_is_named():
    years(BLOCK["rank"], (4, 1))
    msg, _, f, _ = edit({"op": "add_row", "sheet": "M", "values": [2025, 5]})
    assert f["M", "C6"] == "=RANK(B6,$B$6:$B$6)" and "C6:C7 (=RANK(B6,$B$6:$B$6)) still end on row 6" in words(msg), msg


def test_a_line_typed_over_parts_no_year():
    e, a = years(BLOCK["rank"], (2, 4))
    _, _, f, _ = edit({"op": "set_cell", "sheet": "M", "cell": "C5", "value": 3, "replace_formula": True}, {"op": "add_row", "sheet": "M", "values": [2025, 5]})
    assert [f["M", f"C{r}"] for r in range(4, 9)] == [3 if r == 5 else f"=RANK(B{r},$B$4:$B$8)" for r in range(4, 9)]


def test_lines_outside_the_last_two_that_read_them_are_named():
    shops("=B{r}/SUM($B$4:$B$5)")
    msg, _, f, _ = edit({"op": "add_row", "sheet": "M", "values": ["Aswan", 1000]})
    assert f["M", "C4"] == "=B4/SUM($B$4:$B$5)" and "C2:C6 (=B2/SUM($B$4:$B$5)) still end on row 5" in words(msg), msg


@pytest.mark.parametrize("total", [True, False])
@pytest.mark.parametrize("line,formula", [(2, "=SUM(B2:B4)"), (2, "=SUM($B$2:$B$4)"), (3, "=AVERAGE(B2:B4)"), (4, "=SUM(B2:B4)")])
def test_one_formula_alone_is_left_and_named_with_its_old_range(line, formula, total):
    """The quarter in its first line: the fourth month is none of it."""
    book(M=[["Month", "Sales", "Quarter"], *[[m, 10 * (i + 1), formula if i + 2 == line else None] for i, m in enumerate(("Jan 26", "Feb 26", "Mar 26"))], *([["Total", "=SUM(B2:B4)"]] if total else [])])
    msg, _, f, _ = edit({"op": "add_row", "sheet": "M", "values": ["Apr 26", 7]})
    assert f["M", f"C{line}"] == formula and f"C{line} ({formula}) still ends on row 4" in words(msg), msg
    assert not total or f["M", "B6"] == "=SUM(B2:B5)"


@pytest.mark.parametrize("formula, told", [("=B{r}/SUM($B$2:$B${e})", True), ("=RANK(B{r},$B$2:$B${e})", True), ("=SUM($B$2:B{r})", False), ("=B{r}*2", False)])
def test_the_reply_asks_whether_the_range_was_about_a_closed_period(formula, told):
    """A share of 2026 in each line took January 2027 in, and the reply only showed the new range."""
    shops(formula)
    msg, _, _, _ = edit({"op": "add_row", "sheet": "M", "values": ["Aswan", 1000]}, {"op": "add_row", "sheet": "M", "values": ["Minya", 900]})
    assert ("C2:C5 now read the new line too: that is wrong where they are about a closed period, such as one year" in words(msg)) == told, msg
    assert told or "closed period" not in words(msg)
