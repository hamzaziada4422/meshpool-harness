"""One more line, and every line there was: a person's workbook has its total as "=B2+B3" or above the list."""
from __future__ import annotations

import openpyxl
import pytest

from meshpool_harness import xl_values
from meshpool_harness.agent import office_mcp_server as O

# ---- a total that is no range under the list ------------------------------------------------------------------------
@pytest.fixture()
def book(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(xl_values, "_compute", lambda *a, **k: None)

    def run(rows, op, other=None):
        wb = openpyxl.Workbook()
        for r in rows:
            wb.active.append(r)
        if other:
            wb.create_sheet("Sum")["A1"] = other
        wb.save(tmp_path / "a.xlsx")
        msg, err = O.edit_office_file("a.xlsx", [{"sheet": "Sheet", **op}])
        assert not err, msg
        wb = openpyxl.load_workbook(tmp_path / "a.xlsx")
        return msg, [[c.value for c in r] for r in wb["Sheet"].iter_rows()], wb["Sum"]["A1"].value if other else None
    return run


HEAD, AB, NEW = ["Item", "Cost"], [["a", 1], ["b", 2]], {"op": "add_row", "values": ["c", 3]}


@pytest.mark.parametrize("rows, want", [
    ([HEAD, *AB, ["Total", "=B2+B3"]], [HEAD, *AB, ["c", 3], ["Total", "=B2+B3+B4"]]),
    ([HEAD, *AB, ["Everything", "=B2+B3"]], [HEAD, *AB, ["c", 3], ["Everything", "=B2+B3+B4"]]),
    ([HEAD, *AB, ["Total", "=SUM(B2,B3)"]], [HEAD, *AB, ["c", 3], ["Total", "=SUM(B2,B3,B4)"]]),
    ([HEAD, *AB, ["Total", "=$B$2 + $B$3"]], [HEAD, *AB, ["c", 3], ["Total", "=$B$2 + $B$3 + $B$4"]]),
    ([HEAD, ["a", 1], ["Total", "=B2"]], [HEAD, ["a", 1], ["c", 3], ["Total", "=B2+B3"]]),
    ([["Total", "=SUM(B3:B4)"], HEAD, *AB], [["Total", "=SUM(B3:B5)"], HEAD, *AB, ["c", 3]]),
    ([["Total", "=B3+B4"], HEAD, *AB], [["Total", "=B3+B4+B5"], HEAD, *AB, ["c", 3]]),
    ([HEAD, ["Total", "=SUM(B3:B4)"], *AB], [HEAD, ["Total", "=SUM(B3:B5)"], *AB, ["c", 3]]),
    ([["Budget", None], ["Total", "=SUM(B4:B5)"], HEAD, *AB], [["Budget", None], ["Total", "=SUM(B4:B6)"], HEAD, *AB, ["c", 3]]),
], ids=["plus", "no-label", "sum-of-cells", "fixed", "one-line", "over", "over-plus", "under-the-header", "title"])
def test_a_new_row_is_in_the_total_however_that_is_written(book, rows, want):
    msg, got, _ = book(rows, NEW)
    assert got == want and "NOT counted" not in msg, msg


def test_a_row_put_in_between_and_a_total_on_another_sheet_and_a_share(book):
    _, got, other = book([HEAD, *AB, ["Total", "=B2+B3"]], {"op": "insert_rows", "row": 3, "values": [["c", 3]]}, "=Sheet!B2+Sheet!B3")
    assert got[4] == ["Total", "=B2+B3+B4"] and other == "=Sheet!B2+Sheet!B3+Sheet!B4"
    _, got, _ = book([[*HEAD, "Share"], ["a", 1, "=B2/SUM(B$2:B$3)"], ["b", 2, "=B3/SUM(B$2:B$3)"]], NEW)
    assert [r[2] for r in got[1:]] == [f"=B{r}/SUM(B$2:B$4)" for r in (2, 3, 4)]


@pytest.mark.parametrize("formula", ["=SUM(B2:B3)+B4", "=(B2+B3+B4)/3", "=IF(B2>0,B2+B3+B4*1,0)"])
def test_a_total_that_cannot_be_made_longer_is_named(book, formula):
    """To the model, and in the line the person reads."""
    msg, got, _ = book([HEAD, *AB, ["d", 4], ["Total", formula]], NEW)
    assert got[5][1] == formula and f"NOT counted in Sheet!B6 ({formula})" in msg and "not counted in B6" in msg, msg


def test_what_is_no_total_of_the_list_is_left_alone(book):
    rows = [[*HEAD, "So far"], ["a", 1, "=SUM(B$2:B2)"], ["b", 2, "=SUM(B$2:B3)"], ["Subtotal", "=B2+B3"], ["x", 5], ["y", 6],
            ["Subtotal", "=B5+B6"], ["Total", "=B4+B7"]]
    msg, got, _ = book(rows, NEW)
    assert [r[1] for r in got[1:]] == [1, 2, "=B2+B3", 5, 6, 3, "=B5+B6+B7", "=B4+B8"] and got[2][2] == "=SUM(B$2:B3)", (msg, got)
    msg, got, _ = book([HEAD, *AB, ["Total", "=B2+B3"]], {"op": "add_row", "values": ["c", "to be agreed"]})
    assert got[4][1] == "=B2+B3" and "NOT counted" not in msg                     # words added with "+" would show #VALUE!
