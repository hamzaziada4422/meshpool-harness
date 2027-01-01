"""What the reviewers of round 2 found beside the breaker's tests: each case is a right workbook, and the figures are worked out here."""
from __future__ import annotations

import openpyxl
import pytest
from openpyxl.worksheet.datavalidation import DataValidation
from tests.test_excel_edit_breaker_r1 import O, ROLL, _here, book, edit, words  # noqa: F401 (the fixture shuts LibreOffice off)


def chooser(formula, switch=1):
    book(C=[["Live case", switch, None, None], ["", "Low", "Base", "High"], ["Growth", .01, .02, .03], ["Margin", .1, .2, .3]],
         M=[["", 2025, 2026], ["Sales", 100, "=B2*(1+M!B4)"], ["Profit", None, "=C2*M!B5"], ["Growth", formula.format(r=3)], ["Margin", formula.format(r=4)]])
    wb = openpyxl.load_workbook("b.xlsx")
    d = DataValidation(type="list", formula1='"1,2,3"')
    wb["C"].add_data_validation(d)
    d.add("B1")
    wb.save("b.xlsx")


@pytest.mark.parametrize("formula, like, col", [("=CHOOSE(C!$B$1,C!B{r},C!C{r},C!D{r})", "Low", "B"), ("=OFFSET(C!A{r},0,C!$B$1)", "High", "D"), ("=INDEX(C!B{r}:D{r},C!$B$1)", "Low", "B")])
def test_the_switch_over_the_first_case_is_no_part_of_it(formula, like, col):
    """The cell that picks the case stands in the column of the first case. It isn't copied into the new one, and its list offers the new one's number."""
    chooser(formula)
    msg, bad, f, _ = edit({"op": "add_like", "like": like, "name": "Crash", "inputs": [{"sheet": "C", "cell": f"{col}3", "value": -.1}, {"sheet": "C", "cell": f"{col}4", "value": .05}]},
                          {"op": "set_cell", "sheet": "C", "cell": "B1", "value": 4})
    lists = openpyxl.load_workbook("b.xlsx")["C"].data_validations.dataValidation
    _, _, _, v = edit({"op": "set_column_width", "sheet": "C", "column": "A", "width": 20})
    assert not bad and ("C", "E1") not in f and f["C", "E2"] == "Crash" and v["M", "C2"] == pytest.approx(90) and v["M", "C3"] == pytest.approx(4.5), msg
    assert [(d.formula1, str(d.sqref)) for d in lists] == [('"1,2,3,4"', "B1")], msg


@pytest.mark.parametrize("like, cell", [("Coffee", "B3"), ("Tea", "B2")])
def test_a_range_named_after_its_lines_gets_nothing_else(like, cell):
    book(M=[["", 2025], ["Tea", 100], ["Coffee", 50], ["Cake", 30], ["Tea and Coffee", "=SUM(B2:B3)"], ["Total", "=SUM(B2:B4)"]])
    msg, bad, _, v = edit({"op": "add_like", "like": like, "name": "Juice", "inputs": [{"cell": cell, "value": 20}]})
    assert not bad and v["M", "B6"] == 150 and v["M", "B7"] == 200 and "M!B6" in words(msg), msg


@pytest.mark.parametrize("check, now", [
    ('=IF(AND(B1>=1,B1<=3),"OK","Bad")', '=IF(AND(B1>=1,B1<=4),"OK","Bad")'), ('=IF(B1>3,"Bad","OK")', '=IF(B1>4,"Bad","OK")'), ('=IF(4<=B1,"Bad","OK")', '=IF(5<=B1,"Bad","OK")'),
    ('=IF(OR(B1=1,B1=2,B1=3),"OK","Bad")', None), ("=MIN(MAX(B1,1),3)", None)])
def test_a_check_of_the_switch_knows_the_new_number_or_is_named(check, now):
    book(I=[["Live case", 1], ["", "Live", "Base", "Up", "Down"], ["Growth", "=CHOOSE($B$1,C3,D3,E3)", .1, .2, 0], ["Check", check]], M=[["", 2025, 2026], ["Sales", 100, "=B2*(1+I!$B$3)"]])
    msg, bad, f, _ = edit({"op": "add_like", "like": "Down", "name": "Crash", "inputs": [{"sheet": "I", "cell": "E3", "value": -.3}]})
    assert not bad and f["I", "B4"] == (now or check) and "I!B4" in words(msg), msg


def test_shares_that_added_up_to_the_whole_are_named_when_they_do_no_more():
    book(M=[["", "Mix", 2026], ["Total sales", None, 100], ["Shops", .6, "=C$2*$B3"], ["Online", .4, "=C$2*$B4"], ["Sum", "=SUM(B3:B4)", "=SUM(C3:C4)"]])
    msg, bad, _, _ = edit({"op": "add_like", "like": "Online", "name": "Wholesale", "inputs": [{"cell": "B4", "value": .1}]})
    assert not bad and "M!B6" in words(msg) and "110%" in words(msg), msg


def test_a_sum_over_many_sheets_is_read_once_per_sheet(monkeypatch):
    """Twenty terms are 380 pairs: what each term reads is looked up once and not for every pair."""
    from meshpool_harness import xl_like
    n = 12
    book(**{f"Seg{k}": [["", 2025], ["Sales", 10 * k]] for k in range(1, n + 1)}, Total=[["", 2025], ["Sales", "=" + "+".join(f"Seg{k}!B2" for k in range(1, n + 1))]])
    seen, scan = [], xl_like._Find.scan
    monkeypatch.setattr(xl_like._Find, "scan", lambda self, text, *a, **k: (seen.append(text), scan(self, text, *a, **k))[1])
    msg, bad, _, v = edit({"op": "add_like", "like": "Seg4", "name": "New", "inputs": [{"sheet": "Seg4", "cell": "B2", "value": 7}]})
    assert not bad and v["Total", "B2"] == 10 * n * (n + 1) / 2 + 7 and len(seen) < 40 * n, (len(seen), msg)


# ------------------------------------------------------------------------------------------------ typed values and saving
def test_the_value_that_is_there_already_is_said():
    book(M=[["", 2025], ["Growth", .08]])
    wb = openpyxl.load_workbook("b.xlsx")
    wb["M"]["B2"].number_format = "0.0%"
    wb.save("b.xlsx")
    msg, bad, f, _ = edit({"op": "set_cell", "sheet": "M", "cell": "B2", "value": "8%"})
    assert not bad and f["M", "B2"] == .08 and "M!B2 holds 8% already" in msg, msg


def test_a_date_with_a_time_keeps_its_day_and_its_form():
    book(I=[["Invoice", "Due"], ["A1", "2026-01-15 09:00"], ["A2", "2026-02-20 11:30"]])
    msg, bad, f, _ = edit({"op": "set_cell", "sheet": "I", "cell": "B3", "value": "2026-03-25 12:00"})
    assert not bad and str(f["I", "B3"]).startswith("2026-03-25 12:00"), (f["I", "B3"], msg)


def test_a_save_of_another_program_during_the_edit_is_not_called_changed(monkeypatch, tmp_path):
    """Somebody saves the workbook after the edit went in and before the answer: their version stays, and the answer says so."""
    from pathlib import Path
    book(M=[["", 2025], ["Sales", 100], ["Twice", "=B2*2"]])
    moved = O._what_moved

    def late(*a, **k):
        wb = openpyxl.load_workbook("b.xlsx")
        wb["M"]["B2"] = 555
        wb.save("b.xlsx")
        return moved(*a, **k)
    monkeypatch.setattr(O, "_what_moved", late)
    msg, bad = O.edit_office_file("b.xlsx", [{"op": "set_cell", "sheet": "M", "cell": "B2", "value": 120}], in_place=True)
    assert bad and msg.startswith("Another program saved b.xlsx") and openpyxl.load_workbook(Path("b.xlsx"))["M"]["B2"].value == 555, msg


# ------------------------------------------------------------------------------------------------ roll_forward
def test_an_average_of_the_last_four_quarters_moves_on():
    heads = [f"Q{q} {y}" for y in (2025, 2026) for q in (1, 2, 3, 4)]
    book(M=[["", *heads], ["Sales", *[10 * k for k in range(1, 9)]]], S=[["Sales, last four quarters", "=SUM(M!F2:I2)"]])
    msg, bad, f, _ = edit(ROLL)
    assert not bad and f["S", "B1"] == "=SUM(M!G2:J2)", msg


def test_a_growth_rate_moves_both_ends_when_its_name_says_how_long():
    book(M=[["", 2025, 2026, 2027, 2028], ["Sales", 100, "=B2*1.1", "=C2*1.1", "=D2*1.2"]], S=[["3-year growth a year", "=(M!E2/M!B2)^(1/3)-1"], ["Growth a year since 2025", "=(M!E2/M!B2)^(1/3)-1"]])
    msg, bad, f, _ = edit(ROLL)
    assert not bad and f["S", "B1"] == "=(M!F2/M!C2)^(1/3)-1" and f["S", "B2"] == "=(M!F2/M!B2)^(1/4)-1", msg


def test_a_sum_of_flags_that_is_taken_from_a_typed_number_is_told():
    """'Periods left' takes the flags from a typed 4: with five periods that is no longer all of them."""
    book(M=[["", 2025, 2026, 2027, 2028], ["Sales", 100, 110, 120, 130], ["Above 105", *[f"=IF({c}2>105,1,0)" for c in "BCDE"]]], S=[["Years below", "=4-SUM(M!B3:E3)"]])
    msg, bad, f, v = edit(ROLL)
    assert bad or v["S", "B1"] == 1 or "S!B1" in words(msg), msg
