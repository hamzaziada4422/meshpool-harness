"""What the reply to an edit says of the results (xl_moved): other ways to the same fault, and workbooks that are right and must hear nothing."""
import datetime as dt
import re

import openpyxl
import pytest

from tests import audit_books as AB
from tests.edit_books import as_excel, change, edit, make, names_cell, shown, stored
from tests.test_excel_moved import NOTHING, STILL, put


def book(tmp_path, results=None, **sheets):
    p = tmp_path / "book.xlsx"
    AB.book(**sheets).save(p)
    as_excel(p, results)
    return p


def line(msg, word):
    """The line of the report that holds this word."""
    return next((x for x in msg.partition("stood there:")[2].splitlines() if word in x), "")


def every(p):
    """What each cell holds, and what each formula shows."""
    return {(ws.title, c.coordinate): c.value for ws in openpyxl.load_workbook(p) for r in ws for c in r if c.value is not None}, stored(p)


# ---------------------------------------------------------------- why a result stands still
CASES = [["Case", 1], ["Driver", "Live", "Base", "High"], ["Growth", None, .05, .1]]


@pytest.mark.parametrize("live", ["=IF($B$1=1,C3,D3)", "=INDEX(C3:D3,$B$1)", "=C3*($B$1=1)+D3*($B$1=2)", "=HLOOKUP(IF($B$1=1,C2,D2),C2:D3,2,FALSE)"])
def test_a_switch_that_is_off_is_named_however_it_is_written(tmp_path, live):
    p = book(tmp_path, Inputs=[CASES[0], CASES[1], ["Growth", live, .05, .1]], Model=[["EUR m", 2026, 2027], ["Sales", 100, "=B2*(1+Inputs!$B$3)"]],
             Summary=[("Sales 2027", "=Model!C2")])
    msg = edit(p, put("Inputs", "D3", .2))
    said = next(x for x in msg.splitlines() if STILL.search(x))
    assert names_cell(said, "Summary", "B1") and names_cell(said, "Inputs", "B1"), msg
    assert not STILL.search(edit(p, put("Inputs", "C3", .07)))


@pytest.mark.parametrize("formula, other", [("=MAX(Inputs!B1,Inputs!B2)", "Inputs!B2"), ("=IF(Inputs!B1<Inputs!B2,Inputs!B2,Inputs!B1)", "Inputs!B2"),
                                            ("=Inputs!B1*Inputs!B3+Inputs!B2", "Inputs!B3")])
def test_a_floor_a_limit_and_a_nought_are_named(tmp_path, formula, other):
    p = book(tmp_path, Inputs=[("Asked", 40), ("Least", 100), ("Share", 0)], Plan=[("Drawn", formula)], Summary=[("Loan", "=Plan!B1")])
    said = next((x for x in edit(p, put("Inputs", "B1", 60)).splitlines() if STILL.search(x)), "")
    assert names_cell(said, "Summary", "B1") and names_cell(said, "Plan", "B1") and names_cell(said, *other.split("!")), said


def model(typed=None, last=4):
    """Sales that grow; `typed` puts a figure over the formula of that column."""
    heads = ["EUR m", *range(2025, 2025 + last)]
    sales = ["Sales", 100, *(f"={c}2*(1+Inputs!$B$1)" for c in "BCDEFGH"[:last - 1])]
    if typed:
        sales[typed] = 150
    end = "ABCDEFGHI"[last]
    return dict(Inputs=[("Growth", .1), ("Margin", .5)], Model=[heads, sales, ["Profit", *(f"={c}2*Inputs!$B$2" for c in "BCDEFGHI"[:last])]],
                Summary=[("Profit at the end", f"=Model!{end}3")])


def test_a_typed_figure_in_a_row_of_formulas_is_named(tmp_path):
    said = next(x for x in edit(book(tmp_path, **model(typed=4)), put("Inputs", "B1", .2)).splitlines() if STILL.search(x))
    assert names_cell(said, "Summary", "B1") and names_cell(said, "Model", "E2") and "150" in said


def test_actuals_before_the_forecast_are_no_typed_figure_on_the_way(tmp_path):
    x = model()
    x["Model"][1][2:3] = [104]                                              # 2025 and 2026 are typed, the forecast starts in 2027
    x["Summary"].append(("Sales 2026", "=Model!C2"))
    msg = edit(book(tmp_path, **x), put("Inputs", "B1", .2))
    assert not STILL.search(msg) and names_cell(line(msg, "Profit at the end"), "Summary", "B1"), msg


@pytest.mark.parametrize("rows, cell", [([("Tea", 60, "=B1/SUM($B$1:$B$2)"), ("Coffee", 40, "=B2/SUM($B$1:$B$2)"), ("Total", "=SUM(B1:B2)", "=SUM(C1:C2)")], "B1"),
                                        ([("Assets", 100, "=B1*2"), ("Debt", 100, "=B2-B1*2"), ("Both", "=B1+B2", "=C1+C2")], "B1")])
def test_what_evens_out_is_not_accused(tmp_path, rows, cell):
    p = book(tmp_path, Data=rows, Summary=[("All shares", "=Data!C3"), ("Total", "=Data!B3")])
    msg = edit(p, put("Data", cell, 70))
    assert not STILL.search(msg), msg


def test_another_word_for_a_line_is_no_reason_for_a_result_to_move(tmp_path):
    p = book(tmp_path, Sales=[("Kind", "Amount"), ("Tea", 5), ("Coffee", 7)], Summary=[("Tea sold", '=SUMIF(Sales!A2:A3,"Tea",Sales!B2:B3)'), ("All", "=SUM(Sales!B2:B3)")])
    assert not STILL.search(edit(p, put("Sales", "A3", "Coffee beans")))


# ---------------------------------------------------------------- an input nothing reads
def inputs(**more):
    return dict(Inputs=[("Growth", .1), ("Margin", .5), ("Old rate", .3)], Plan=[("Sales", "=100*(1+Inputs!B1)"), ("Profit", "=B1*Inputs!B2")], Summary=[("Profit", "=Plan!B2")], **more)


def test_an_input_nothing_reads_is_told(tmp_path):
    msg = edit(book(tmp_path, **inputs()), put("Inputs", "B3", .4))
    assert NOTHING.search(msg) and names_cell(line(msg, "rests on"), "Inputs", "B3")


@pytest.mark.parametrize("reader", ["chart", "rule", "list", "name", "INDIRECT"])
def test_an_input_that_something_else_reads_is_not(tmp_path, reader):
    from openpyxl.chart import BarChart, Reference
    from openpyxl.formatting.rule import CellIsRule
    from openpyxl.workbook.defined_name import DefinedName
    from openpyxl.worksheet.datavalidation import DataValidation
    more = {"Notes": [("Rate of", '=INDIRECT("Inputs!B"&3)')]} if reader == "INDIRECT" else {}
    wb = AB.book(**inputs(**more))
    ws, s = wb["Inputs"], wb["Summary"]
    if reader == "chart":
        c = BarChart()
        c.add_data(Reference(ws, min_col=2, min_row=1, max_row=3))
        s.add_chart(c, "D2")
    elif reader == "rule":
        s.conditional_formatting.add("B1", CellIsRule(operator="greaterThan", formula=["Inputs!$B$3"]))
    elif reader == "list":
        v = DataValidation(type="list", formula1="=Inputs!$B$1:$B$3")
        s.add_data_validation(v)
        v.add("C1")
    elif reader == "name":
        wb.defined_names["old_rate"] = DefinedName("old_rate", attr_text="Inputs!$B$3")
    p = tmp_path / "b.xlsx"
    wb.save(p)
    as_excel(p)
    assert not NOTHING.search(edit(p, put("Inputs", "B3", .4)))


# ---------------------------------------------------------------- checks and errors
@pytest.mark.parametrize("check, ok", [("=Data!B1+Data!B2-Data!B3", 0), ('=IF(Data!B1+Data!B2=Data!B3,"OK","ERROR")', "OK"), ("=IF(Data!B1+Data!B2=Data!B3,1,0)", 1), ("=Data!B1+Data!B2=Data!B3", True)])
def test_a_check_that_held_and_fails_is_named_in_every_form(tmp_path, check, ok):
    p = book(tmp_path, {("Checks", "B1"): ok}, Data=[("Assets", 60), ("Cash", 40), ("Debt and equity", 100)], Checks=[("Balance sheet check", check)])
    said = line(edit(p, put("Data", "B2", 45)), "fails now")
    assert names_cell(said, "Checks", "B1"), said
    assert "fails now" not in edit(p, put("Data", "B2", 47)), "it failed before this change"
    assert "fails now" not in edit(p, put("Data", "B2", 40))


@pytest.mark.parametrize("value, error", [(0, "#DIV/0!"), ("n/a", "#VALUE!")])
def test_a_new_error_is_named_where_it_starts(tmp_path, value, error):
    p = book(tmp_path, Inputs=[("Units", 4)], Plan=[("Price", "=100/Inputs!B1"), ("Twice", "=B1*2")], Summary=[("Price", "=Plan!B2")])
    said = line(edit(p, put("Inputs", "B1", value)), "New errors")
    assert names_cell(said, "Plan", "B1") and error in said and not names_cell(said, "Summary", "B1") and "2 more" in said


# ---------------------------------------------------------------- what stood there, so that one step can be taken back
FIVE = [put("Inputs", "B2", .08), put("Inputs", "B4", .3), put("Model", "D3", 40, replace_formula=True), put("Model", "D4", -6), put("Summary", "A2", "All years")]


@pytest.mark.parametrize("third", [put("Model", "D3", 40, replace_formula=True), put("Model", "C7", "=C5"), {"op": "clear_cell", "sheet": "Model", "cell": "C4"}])
def test_any_third_step_can_be_taken_back_from_the_reply(tmp_path, third):
    steps = [*FIVE[:2], third, *FIVE[3:]]
    for d in "ab":
        (tmp_path / d).mkdir()
    a, b = make("appendix", tmp_path / "a"), make("appendix", tmp_path / "b")
    said = line(edit(a, *steps), "step 3")
    old = re.search(r"step 3: \S+(?: \[.*?\])?: (.+?)(?:, which gave .*?)? -> ", said)[1]
    edit(a, put(third["sheet"], third["cell"], old if old.startswith("=") else float(old)))
    edit(b, *steps[:2], *steps[3:])
    (one, x), (two, y) = every(a), every(b)
    assert one == two and x == pytest.approx(y)


def test_the_old_formula_is_told_with_todays_places(tmp_path):
    p = make("appendix", tmp_path)
    was = stored(p)["Summary", "B1"]
    msg = edit(p, {"op": "insert_rows", "sheet": "Inputs", "row": 1}, put("Model", "D3", 40, replace_formula=True))
    old = re.search(r"(=\S+), which gave", line(msg, "Model!D3"))[1]
    assert "$B$4" in old                                                    # the margin was in row 3 before the new row
    edit(p, put("Model", "D3", old))
    assert stored(p)["Summary", "B1"] == pytest.approx(was)


def test_figures_are_told_as_they_are_typed(tmp_path):
    p = tmp_path / "b.xlsx"
    wb = AB.book(Inputs=[("Start", dt.datetime(2026, 1, 31)), ("Rate", .123456789), ("Year", 2026), ("Loan", 1234567.891), ("Name", "Plan A")], Out=[("Interest", "=Inputs!B2*Inputs!B4")])
    wb["Inputs"]["B1"].number_format, wb["Inputs"]["B2"].number_format = "yyyy-mm-dd", "0.0%"
    wb.save(p)
    as_excel(p)
    msg = edit(p, put("Inputs", "B1", "2026-02-28"), put("Inputs", "B2", .2), put("Inputs", "B3", 2027), put("Inputs", "B4", 1234567.8), put("Inputs", "B5", "Plan B"))
    for cell, old in (("B1", "2026-01-31"), ("B2", "12.3456789%"), ("B3", "2026 -> 2027"), ("B4", "1,234,567.891 -> 1,234,567.8"), ("B5", '"Plan A" -> "Plan B"')):
        assert old in line(msg, f"Inputs!{cell}"), (cell, msg)


def test_a_long_change_is_told_as_ranges(tmp_path):
    p = book(tmp_path, List=[("Item", "Cost", "Tax")] + [(f"Item {k}", k, f"=B{k + 1}*0.2") for k in range(1, 60)], Summary=[("All", "=SUM(List!B2:C60)")])
    msg = edit(p, {"op": "set_range", "sheet": "List", "start": "B2", "values": [[k * 2] for k in range(1, 60)]})
    assert "List!B2:B60" in msg and "47 more" in msg and len(msg.splitlines()) <= 12, msg


# ---------------------------------------------------------------- results
def test_results_never_stored_are_worked_out_for_the_comparison(tmp_path):
    p = tmp_path / "b.xlsx"
    AB.small().save(p)
    assert stored(p).get(("Summary", "B2")) is None
    said = line(edit(p, put("Inputs", "B2", .08)), "Summary!B2")
    assert "63.225 -> 61.794" in said and "-1.431" in said


def test_a_result_of_chance_is_not_compared(tmp_path):
    p = book(tmp_path, {("Plan", "B2"): .5, ("Summary", "B2"): 5}, Inputs=[("Units", 10)], Plan=[("Sales", "=Inputs!B1*3"), ("Noise", "=RAND()")],
             Summary=[("Sales", "=Plan!B1"), ("Noise", "=Plan!B2*Inputs!B1")])
    msg = edit(p, put("Inputs", "B1", 11))
    assert names_cell(msg, "Summary", "B1") and "Noise" not in msg, msg


def test_a_share_moves_by_points(tmp_path):
    p = tmp_path / "b.xlsx"
    wb = AB.book(Inputs=[("Sales", 200), ("Costs", 150)], Summary=[("Margin", "=1-Inputs!B2/Inputs!B1")])
    wb["Summary"]["B1"].number_format = "0.0%"
    wb.save(p)
    as_excel(p)
    said = line(edit(p, put("Inputs", "B2", 160)), "Summary!B1")
    assert "25" in said and "20" in said and "-5 points" in said


@pytest.mark.parametrize("name", ["appendix", "monthly", "tracker"])
def test_a_look_a_width_or_an_empty_row_has_nothing_to_tell(name, tmp_path):
    p = make(name, tmp_path)
    s = openpyxl.load_workbook(p).sheetnames[0]
    msg = edit(p, {"op": "set_column_width", "sheet": s, "column": "A", "width": 30}, {"op": "insert_rows", "sheet": s, "row": 1})
    assert "stood there" not in msg and not STILL.search(msg) and "Main results" not in msg


@pytest.mark.parametrize("step", [{"op": "roll_forward"}, {"op": "insert_columns", "sheet": "Model", "column": "C"}, {"op": "delete_rows", "sheet": "Inputs", "row": 6}])
def test_a_step_that_moves_cells_accuses_nothing(step, tmp_path):
    msg = edit(make("appendix", tmp_path), step)
    assert not STILL.search(msg) and not NOTHING.search(msg) and "New errors" not in msg, msg


# ---------------------------------------------------------------- a large workbook
@pytest.mark.parametrize("which", ["LARGE", "MANY"])
def test_a_large_workbook_says_what_was_not_looked_at(tmp_path, monkeypatch, which):
    from meshpool_harness import xl_moved
    monkeypatch.setattr(xl_moved, which, 10)
    p = make("appendix", tmp_path)
    msg = edit(p, put("Inputs", "B2", .08))
    assert "10% -> 8%" in msg or "0.1 -> 0.08" in msg
    assert "12 of the" in msg and "Not looked at" in msg and "Main results" not in msg and not STILL.search(msg), msg
    assert "#VALUE!" in line(edit(p, put("Inputs", "B2", "n/a")), "New errors")


def test_the_reply_stands_when_the_report_fails(tmp_path, monkeypatch):
    from meshpool_harness import xl_moved
    monkeypatch.setattr(xl_moved, "report", lambda *a: 1 / 0)
    p = make("appendix", tmp_path)
    assert "Inputs!B2 set" in edit(p, change("appendix", p))


def test_a_new_heading_is_not_named_after_another(tmp_path):
    msg = edit(make("appendix", tmp_path), {"op": "insert_columns", "sheet": "Model", "column": "E"}, put("Model", "E1", "Notes"), put("Model", "A2", "Sales"))
    assert 'Model!E1: empty -> "Notes"' in msg and 'Model!A2: "Revenue" -> "Sales"' in msg


@pytest.mark.parametrize("name, step", [("monthly", {"op": "roll_forward"}), ("quarterly", {"op": "add_row", "sheet": "Inputs", "values": ["Tax", "25%"]}),
                                        ("tracker", {"op": "add_row", "sheet": "Invoices", "values": ["INV-031", "2026-05-10", "Rent", 340, "No"]}),
                                        ("monthly", {"op": "set_cell", "sheet": "Months", "cell": "B1", "value": "2025-12-31"})])
def test_something_new_and_a_heading_are_no_input_that_nothing_reads(tmp_path, name, step):
    assert not NOTHING.search(edit(make(name, tmp_path), step))


def test_a_new_line_is_told_in_one_line(tmp_path):
    msg = edit(make("tracker", tmp_path), {"op": "add_row", "sheet": "Invoices", "values": ["INV-031", "2026-05-10", "Rent", 340, "No"]})
    assert 'Invoices!A32:E32: empty -> "INV-031", 2026-05-10, "Rent", 340, "No"' in msg, msg
    assert re.search(r"Invoices!D33 \[Total.*\]: =SUM\(D2:D31\), which gave 6855 -> =SUM\(D2:D32\), which gives 7195", msg), msg


def test_a_what_if_table_is_told_as_one(tmp_path):
    """Its figures are 5, 10 and 15% of the loan: 25, 50, 75 before and 30, 60, 90 now. LibreOffice alone gives 60, 60, 60 when it converts the file."""
    p = make("arrays", tmp_path)
    msg = edit(p, put("S", "B2", 600))
    assert "What-if table S!B9:B11: 3 of its 3 figures moved" in msg and "60" not in msg.split("stood there:")[1].split("\n", 2)[2] and not STILL.search(msg), msg
    assert [shown(p, "S", f"B{r}") for r in (9, 10, 11)] == pytest.approx([30, 60, 90])


def test_a_function_only_excel_knows_is_no_new_error(tmp_path):
    """LibreOffice shows #NAME? for an add-in's function. Excel works it out, so the reply doesn't call it an error, nor what reads it."""
    p = make("quarterly", tmp_path)
    msg = edit(p, {"op": "set_cell", "sheet": "Inputs", "cell": "D2", "value": "=MyRate(1)"}, {"op": "set_cell", "sheet": "Inputs", "cell": "D3", "value": "=D2*2"},
               {"op": "set_cell", "sheet": "Inputs", "cell": "D4", "value": "=1/0"})
    assert "MYRATE" in msg and "#NAME?" not in msg.split("stood there:")[1].split("D3")[0], msg
    assert re.search(r"New errors: Inputs!D4 #DIV/0!$", msg, re.M), msg
