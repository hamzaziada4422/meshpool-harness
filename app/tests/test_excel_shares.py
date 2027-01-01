"""A typed number right behind a sum (=SUM(B2:B4)/3, *0.5) when a line goes in: it stays, and the cell is named."""
from __future__ import annotations

import pytest
from tests.test_excel_edit_breaker_r1 import _here, book, edit, words  # noqa: F401 (the fixture shuts LibreOffice off)

LIST = [["Region", 2025], ["Retail", 100], ["Online", 50], ["Export", 30], ["Total", "=SUM(B2:B4)"]]
TWO = [*LIST[:3], ["Total", "=SUM(B2:B3)"]]
ROW = [{"op": "add_row", "sheet": "M", "values": ["Wholesale", 60]}]
LIKE = [{"op": "add_like", "like": "Online", "name": "Wholesale", "inputs": [{"cell": "M!B3", "value": 60}]}]
EMPTY = [{"op": "insert_rows", "sheet": "M", "row": 3, "count": 1}]
FILLED = [*EMPTY, {"op": "set_range", "sheet": "M", "start": "A3", "values": [["Wholesale", 60]]}]
WAYS = pytest.mark.parametrize("steps", [ROW, LIKE, FILLED], ids=["add_row", "add_like", "insert_rows"])


def put(label, formula, steps, rows=LIST):
    book(M=rows, S=[[label, formula]])
    msg, bad, f, v = edit(*steps)
    assert not bad, msg
    return words(msg), f["S", "B1"], v["S", "B1"]


@WAYS
@pytest.mark.parametrize("label, formula, now", [
    ("Average", "=SUM(M!B2:B4)/3", "=SUM(M!B2:B5)/3"), ("Each region", "=ROUND(SUM(M!B2:B4)/(3),2)", "=ROUND(SUM(M!B2:B5)/(3),2)"),
    ("Regions", "=-SUM(M!B2:B4)/3", "=-SUM(M!B2:B5)/3"), ("Durchschnitt", "=SUM(M!$B$2:$B$4)/3*1.2", "=SUM(M!$B$2:$B$5)/3*1.2"),
    ("Average per month", "=SUM(M!B2:B4)/3", "=SUM(M!B2:B5)/3"), ("Kosten je Monat", "=SUM(M!B2:B4)/3", "=SUM(M!B2:B5)/3"), ("Per partner", "=SUM(M!B2:B4)/3", "=SUM(M!B2:B5)/3"),
])
def test_the_number_of_the_lines_stays_and_the_cell_is_named(steps, label, formula, now):
    """Three cost lines of a quarter are divided by its three months as well: no workbook says which of the two the 3 was."""
    said, f, _ = put(label, formula, steps)
    assert f == now and "S!B1 divides by a typed 3, and its sum has one more line now: make it 4 if it counts them" in said, said


@WAYS
@pytest.mark.parametrize("label", ["Average", "Mittelwert", "Moyenne", "المتوسط"])
def test_two_lines_and_a_word_for_an_average(steps, label):
    said, f, v = put(label, "=SUM(M!B2:B3)/2", steps, TWO)
    assert f == "=SUM(M!B2:B4)/2" and v == 105 and "S!B1 divides by a typed 2" in said and "make it 3" in said, said


@WAYS
@pytest.mark.parametrize("label, formula, rows, hear", [
    ("Retail", "=SUM(M!B2:B3)/2", TWO, "S!B1 divides by a typed 2"),                     # a half or an average: nobody can tell
    ("Half of it", "=SUM(M!B2:B3)/2", TWO, "S!B1 divides by a typed 2"),
    ("Average", "=SUM(M!B2:B4)/2", LIST, "S!B1 divides by a typed 2, and its sum has one more line now. It had 3, so that wasn't their number"),
    ("Average growth", "=SUM(M!B2:B3)*0.5", TWO, "S!B1 multiplies by a typed 0.5"), ("Growth", "=50%*SUM(M!B2:B4)", LIST, "S!B1 multiplies by a typed 50%"),
    ("Average growth", "=SUM(M!B2:B3)*.5", TWO, "S!B1 multiplies by a typed .5"), ("Average growth", "=.5*SUM(M!B2:B3)", TWO, "S!B1 multiplies by a typed .5"),
])
def test_what_cannot_be_told_stays_and_is_named(steps, label, formula, rows, hear):
    said, f, _ = put(label, formula, steps, rows)
    assert all(x in f for x in ("/2", "/4", "*0.5", "50%*") if x in formula) and hear in said, f"{f}: {said}"


@pytest.mark.parametrize("steps", [LIKE, FILLED], ids=["add_like", "insert_rows"])
def test_a_sum_and_a_cell_beside_it(steps):
    said, f, _ = put("Average", "=(SUM(M!B2:B4)+M!B5)/4", steps, [*LIST[:4], ["Later", 10], ["Total", "=SUM(B2:B5)"]])
    assert f == "=(SUM(M!B2:B5)+M!B6)/4" and "S!B1 divides by a typed 4" in said, said


@WAYS
def test_a_total_in_a_cell_of_its_own(steps):
    said, f, _ = put("Average", "=M!B5/3", steps)
    assert f == "=M!B6/3" and said.count("S!B1") == 1 and "by a typed 3" in said, said


def test_an_empty_line_is_no_line_yet():
    said, f, v = put("Average", "=SUM(M!B2:B4)/3", EMPTY)
    assert f == "=SUM(M!B2:B5)/3" and v == 60 and "S!B1 divides by a typed 3" in said and "make it 4 once there is one" in said, said


@WAYS
@pytest.mark.parametrize("formula", ["=SUM(M!B2:B4)/12", "=SUM(M!B2:B4)/1000", "=SUM(M!B2:B4)*0.19", "=SUM(M!B2:B4)*3", "=AVERAGE(M!B2:B4)", "=SUM(M!B2:B4)/COUNT(M!B2:B4)"])
def test_units_and_rates_are_no_question(steps, formula):
    said, f, _ = put("Costs", formula, steps)
    assert f.replace("B5", "B4") == formula and "typed" not in said, said


def test_several_lines_in_one_go_and_columns():
    said, f, _ = put("Average", "=SUM(M!B2:B4)/3", [ROW[0], {**ROW[0], "values": ["Other", 5]}])
    assert f == "=SUM(M!B2:B6)/3" and said.count("S!B1") == 1 and "make it 5" in said, said
    said, f, _ = put("Average", "=SUM(M!B2:D2)/3", [{"op": "insert_columns", "sheet": "M", "column": "C", "count": 1}, {"op": "set_cell", "sheet": "M", "cell": "C2", "value": 6}],
                     [["", "North", "South", "East"], ["Sales", 1, 2, 3]])
    assert f == "=SUM(M!B2:E2)/3" and "make it 4" in said, said


def test_a_line_elsewhere_and_a_formula_written_anew_are_left_alone():
    said, f, _ = put("Average", "=SUM(M!B2:B4)/3", [{"op": "insert_rows", "sheet": "M", "row": 1, "count": 1}])
    assert f == "=SUM(M!B3:B5)/3" and "typed" not in said, said
    said, f, _ = put("Average", "=SUM(M!B2:B4)/3", [*ROW, {"op": "set_cell", "sheet": "S", "cell": "B1", "formula": "=SUM(M!B2:B5)/3"}])
    assert f == "=SUM(M!B2:B5)/3" and "typed" not in said, said


def test_a_line_built_like_one_behind_a_partial_sum_is_not_said_to_be_in_it():
    said, f, v = put("Shops", "=SUM(M!B2:B3)", LIKE)
    assert f == "=SUM(M!B2:B3)" and v == 150 and "is now part of M!B6 (Total);" in said and "S!B1 (Shops) reads only a part of that list" in said, said


# ------------------------------------------------------------------------------------------------ a sum that stops right before the new line
STOPS = ["=(SUM(M!B2:B4)+M!B5)/4", "=SUM(M!B2:B4)+M!B5", "=SUM(M!B2:B4,M!B5)/4", "=M!B2+M!B3+M!B4+M!B5", "=(M!B2+M!B3+M!B4+M!B5)/4", "=AVERAGE(M!B2:B4,M!B5)", "=MAX(M!B2:B4,M!B5)", "=SUM(M!B2:B5)"]
FOUR = [["Region", 2025], ["Retail", 100], ["Online", 50], ["Export", 30], ["Repairs", 20]]
AT_6 = [{"op": "insert_rows", "sheet": "M", "row": 6}, {"op": "set_range", "sheet": "M", "start": "A6", "values": [["Wholesale", 60]]}]


@pytest.mark.parametrize("total", [False, True])
@pytest.mark.parametrize("steps", [ROW, [{**ROW[0], "after": 5}], AT_6], ids=["add_row", "after", "insert_rows"])
@pytest.mark.parametrize("formula", STOPS)
def test_cells_and_ranges_that_hold_the_whole_list_before_the_new_line_are_named(formula, steps, total):
    said, f, v = put("All", formula, steps, [*FOUR, *([["Total", "=SUM(B2:B5)"]] if total else [])])
    assert f != formula and v == 260 or said.count("S!B1 (") == 1 and "does not include" in said, f"{f}: {said}"


def test_a_line_put_in_right_above_the_total():
    book(M=[*FOUR, ["Total", "=SUM(B2:B5)"]])
    msg, _, f, _ = edit(*AT_6)
    assert f["M", "B7"] == "=SUM(B2:B5)" and "M!B7 (=SUM(B2:B5)) does not include the new row 6 of M (Wholesale)" in msg, msg
    msg, _, _, _ = edit({"op": "set_cell", "sheet": "M", "cell": "B7", "value": "=SUM(B2:B6)"})
    assert "does not include" not in msg, msg


def test_a_column_put_in_right_before_the_total():
    book(M=[["", "North", "South", "Total"], ["Sales", 1, 2, "=SUM(B2:C2)"]])
    msg, _, _, _ = edit({"op": "insert_columns", "sheet": "M", "column": "D"}, {"op": "set_range", "sheet": "M", "start": "D1", "values": [["West"], [4]]})
    assert "M!E2 (=SUM(B2:C2)) does not include the new column D of M (West)" in msg, msg


@pytest.mark.parametrize("steps", [
    [{"op": "set_cell", "sheet": "M", "cell": "B8", "value": 7}],                                                          # a figure of its own, further down
    [*AT_6, {"op": "set_cell", "sheet": "S", "cell": "B1", "value": "=SUM(M!B2:B6)"}],                                         # mended by the same call
    [{"op": "insert_rows", "sheet": "M", "row": 4}, {"op": "set_range", "sheet": "M", "start": "A4", "values": [["Wholesale", 60]]}],         # inside what it reads
])
def test_what_has_nothing_missing_is_not_named(steps):
    said, _, _ = put("All", "=SUM(M!B2:B5)", steps, FOUR)
    assert "does not include" not in said, said


def test_a_part_of_a_list_is_not_named():
    said, _, _ = put("Online and export", "=M!B3+M!B4", [{"op": "insert_rows", "sheet": "M", "row": 5}, {"op": "set_range", "sheet": "M", "start": "A5", "values": [["Wholesale", 60]]}], FOUR)
    assert "S!B1" not in said, said


def test_a_long_list_reads_the_sheets_names_and_tables_once_and_not_for_each_formula(monkeypatch):
    """1 million cells, 100,000 formulas: a new column took 50 seconds, and 30 of them went into this."""
    from meshpool_harness import xl_shares as X
    made, read = [], []
    monkeypatch.setattr(X, "Counts", lambda *a, _was=X.Counts: made.append(1) or _was(*a))
    monkeypatch.setattr(X, "tree", lambda t, _was=X.tree: read.append(t) or _was(t))
    rows = [["Item", "Units", "Price", "Each", "Half"], *([f"Item {r}", 2, 3, f"=(B{r}*C{r}-1)*$C$2", f"=SUM(B{r}:C{r})/2"] for r in range(2, 60))]
    said, _, _ = put("All", "=SUM(M!D2:D59)", [{"op": "insert_rows", "sheet": "M", "row": 70}], rows)
    assert len(made) <= 2 and not [t for t in read if "$C$2" in t] and any("/2" in t for t in read), (len(made), said)
