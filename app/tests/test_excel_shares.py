"""A typed number right behind a sum (=SUM(B2:B4)/3, *0.5) when a line goes in: raised where it was the number of the lines, named with its cell everywhere else."""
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
    ("Average", "=SUM(M!B2:B4)/3", "=SUM(M!B2:B5)/4"), ("Each region", "=ROUND(SUM(M!B2:B4)/(3),2)", "=ROUND(SUM(M!B2:B5)/(4),2)"),
    ("Regions", "=-SUM(M!B2:B4)/3", "=-SUM(M!B2:B5)/4"), ("Durchschnitt", "=SUM(M!$B$2:$B$4)/3*1.2", "=SUM(M!$B$2:$B$5)/4*1.2"),
])
def test_the_number_of_the_lines_is_raised_and_that_is_said(steps, label, formula, now):
    said, f, _ = put(label, formula, steps)
    assert f == now and "S!B1 divided a sum of 3 lines by 3, typed, and divides it by 4 now" in said, said


@WAYS
@pytest.mark.parametrize("label", ["Average", "Mittelwert", "Moyenne", "المتوسط"])
def test_two_lines_and_a_word_for_an_average(steps, label):
    said, f, v = put(label, "=SUM(M!B2:B3)/2", steps, TWO)
    assert f == "=SUM(M!B2:B4)/3" and v == 70 and "S!B1 divided" in said, said


@WAYS
@pytest.mark.parametrize("label, formula, rows, hear", [
    ("Retail", "=SUM(M!B2:B3)/2", TWO, "S!B1 divides by a typed 2"),                     # a half or an average: nobody can tell
    ("Half of it", "=SUM(M!B2:B3)/2", TWO, "S!B1 divides by a typed 2"),
    ("Average", "=SUM(M!B2:B4)/2", LIST, "S!B1 divides by a typed 2, and its sum has one more line now. It had 3, so that wasn't their number"),
    ("Average growth", "=SUM(M!B2:B3)*0.5", TWO, "S!B1 multiplies by a typed 0.5"), ("Growth", "=50%*SUM(M!B2:B4)", LIST, "S!B1 multiplies by a typed 50%"),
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
    assert f == "=SUM(M!B2:B6)/5" and said.count("S!B1") == 1, said
    said, f, _ = put("Average", "=SUM(M!B2:D2)/3", [{"op": "insert_columns", "sheet": "M", "column": "C", "count": 1}, {"op": "set_cell", "sheet": "M", "cell": "C2", "value": 6}],
                     [["", "North", "South", "East"], ["Sales", 1, 2, 3]])
    assert f == "=SUM(M!B2:E2)/4", said


def test_a_line_elsewhere_and_a_formula_written_anew_are_left_alone():
    said, f, _ = put("Average", "=SUM(M!B2:B4)/3", [{"op": "insert_rows", "sheet": "M", "row": 1, "count": 1}])
    assert f == "=SUM(M!B3:B5)/3" and "typed" not in said, said
    said, f, _ = put("Average", "=SUM(M!B2:B4)/3", [*ROW, {"op": "set_cell", "sheet": "S", "cell": "B1", "formula": "=SUM(M!B2:B5)/3"}])
    assert f == "=SUM(M!B2:B5)/3" and "divided" not in said, said


def test_a_line_built_like_one_behind_a_partial_sum_is_not_said_to_be_in_it():
    said, f, v = put("Shops", "=SUM(M!B2:B3)", LIKE)
    assert f == "=SUM(M!B2:B3)" and v == 150 and "is now part of M!B6 (Total);" in said and "S!B1 (Shops) reads only a part of that list" in said, said
