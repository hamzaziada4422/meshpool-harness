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


# ------------------------------------------------------------------------------------------------ what the other reviewers found
def test_a_file_that_spells_the_default_place_of_a_text_out_is_changed_in_its_own_parts():
    """LibreOffice writes general and bottom into the plainest look. A text in an empty cell made the whole file be written anew, without its charts' settings."""
    import zipfile
    book(M=[["", 2025], ["Sales", 100]])
    with zipfile.ZipFile("b.xlsx") as z:
        parts = {n: z.read(n) for n in z.namelist()}
    xml = parts["xl/styles.xml"].decode()
    at = xml.index("<cellXfs")
    one = xml[xml.index("<xf ", at):xml.index("</cellXfs>", at)]
    plain = one.split("/>")[0].split(">")[0]
    xml = xml[:at] + '<cellXfs count="1">' + plain + ' applyAlignment="1" applyProtection="1"><alignment horizontal="general" vertical="bottom" textRotation="0" wrapText="false" indent="0" shrinkToFit="false"/>'
    xml += '<protection locked="true" hidden="false"/></xf>' + parts["xl/styles.xml"].decode()[parts["xl/styles.xml"].decode().index("</cellXfs>"):]
    parts["xl/styles.xml"], parts["docProps/custom.xml"] = xml.encode(), b'<?xml version="1.0"?><Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/custom-properties"/>'
    with zipfile.ZipFile("b.xlsx", "w") as z:
        for n, d in parts.items():
            z.writestr(n, d)
    msg, bad, f, _ = edit({"op": "set_cell", "sheet": "M", "cell": "A5", "value": "Source: client"})
    with zipfile.ZipFile("b.xlsx") as z:
        assert not bad and f["M", "A5"] == "Source: client" and "docProps/custom.xml" in z.namelist() and "written anew" not in msg, msg


@pytest.mark.parametrize("step", [7, 1])
def test_a_model_in_weeks_or_days_is_refused_with_the_reason(step):
    import datetime as dt
    book(M=[["USD k", *[dt.datetime(2026, 1, 5) + dt.timedelta(step * k) for k in range(13)]], ["Receipts", *[20] * 13]])
    msg, bad, f, _ = edit(ROLL)
    assert bad and f"go on by {step} day" in msg and "M!B1 to N1" in msg and len(f) == 28, msg


def test_an_opening_balance_is_no_forecast_and_a_row_that_goes_on_is():
    book(M=[["USD k", "Q1 26A", "Q2 26E", "Q3 26E"], ["Sales", 100, "=B2*1.05", "=C2*1.05"], ["Costs", -60, "=B3", "=C3"], ["Opening", 50, "=B5", "=C5"], ["Closing", "=B4+B2+B3", "=C4+C2+C3", "=D4+D2+D3"]])
    msg, bad, _, _ = edit({"op": "roll_forward", "periods": 0, "actual": "Q2 26", "actuals": [{"cell": "C2", "value": 110}]})
    left = words(msg).partition("still hold the forecast")[2]
    assert not bad and "M!C3" in left and "M!C4" not in left, msg


def test_a_better_figure_for_a_period_that_is_actual_already():
    book(M=[["USD k", "2024A", "2025A", "2026E"], ["Sales", 90, 100, "=C2*1.1"], ["Costs", -50, -55, "=C3*1.1"], ["Profit", "=B2+B3", "=C2+C3", "=D2+D3"]])
    msg, bad, _, v = edit({"op": "roll_forward", "periods": 0, "actual": "2025", "actuals": [{"cell": "C2", "value": 101}]})
    assert not bad and v["M", "C4"] == 46 and "forecast" not in words(msg), msg


def test_a_result_with_a_formula_that_went_on_is_told_with_both_figures(monkeypatch):
    from meshpool_harness import xl_values
    book(M=[["USD in millions"], ["", 2025, 2026, 2027], ["Net income", 100, "=B3*1.1", "=C3*1.1"]], S=[["Price", 2], ["Net income, all years", "=SUM(M!B3:D3)"], ["Yield on price", "=M!D3/B1"], ["Return", "=B2-B1"]])
    assert xl_values is not None
    msg, bad, _, v = edit(ROLL)
    assert not bad and v["S", "B2"] == pytest.approx(464.1) and "S!B3 (Yield on price) has" not in msg, msg


@pytest.mark.parametrize("merged", [True, False])
def test_a_report_with_actual_budget_and_variance_in_each_period_gets_all_three(merged):
    """With the month merged over its three columns, the heading of the last month was drawn over the new ones and the roll was refused."""
    import openpyxl
    months = ["Jan 2026", "Feb 2026", "Mar 2026"]
    head = ["", *[x for m in months for x in (m, None, None)], "Year to date", None, None]
    kinds = ["", *["Actual", "Budget", "Variance"] * 4]
    row = ["Sales", *[x for k, c in enumerate("BEH") for x in (100 + k, 99 + k, f"={c}3-{chr(ord(c) + 1)}3")], "=B3+E3+H3", "=C3+F3+I3", "=K3-L3"]
    book(M=[head, kinds, row])
    if merged:
        wb = openpyxl.load_workbook("b.xlsx")
        for a in ("B1:D1", "E1:G1", "H1:J1", "K1:M1"):
            wb["M"].merge_cells(a)
        wb.save("b.xlsx")
    msg, bad, f, _ = edit(ROLL)
    assert not bad and f["M", "K1"] == "Apr 2026" and f["M", "N1"] == "Year to date" and [f["M", c + "2"] for c in "KLM"] == ["Actual", "Budget", "Variance"], msg
    assert [f["M", c + "3"] for c in "MNOP"] == ["=K3-L3", "=B3+E3+H3+K3", "=C3+F3+I3+L3", "=N3-O3"], msg
    now = {str(m) for m in openpyxl.load_workbook("b.xlsx")["M"].merged_cells.ranges}
    assert now == ({"B1:D1", "E1:G1", "H1:J1", "K1:M1", "N1:P1"} if merged else set())


def test_a_bare_one_under_percentages_says_how_it_was_read():
    book(M=[["", 2026], ["Margin", 0.4]])
    import openpyxl
    wb = openpyxl.load_workbook("b.xlsx")
    wb["M"]["B2"].number_format = "0.0%"
    wb.save("b.xlsx")
    msg, bad, f, _ = edit({"op": "set_cell", "sheet": "M", "cell": "B2", "value": 1})
    assert not bad and "write it with the %" in msg, msg


def test_a_quarter_under_a_year_of_its_own_is_named_with_the_year():
    book(M=[["", 2025, 2025, 2025, 2025], ["", "Q1", "Q2", "Q3", "Q4"], ["Sales", 100, "=B3*1.05", "=C3*1.05", "=D3*1.05"]])
    msg, bad, f, _ = edit(ROLL)
    assert not bad and f["M", "F2"] == "Q1" and "M now ends with Q1 2026" in msg, msg


@pytest.mark.parametrize("name, right", [("Q3", True), ("Q1", False), ("Q1 2026", True)])
def test_a_quarter_without_its_year_is_taken_only_where_there_is_one(name, right):
    book(M=[["", 2025, 2025, 2026, 2026], ["", "Q3", "Q4", "Q1", "Q2"], ["Sales", 100, 105, 110, 116]] if right else
         [["", 2025, 2025, 2025, 2025, 2026], ["", "Q1", "Q2", "Q3", "Q4", "Q1"], ["Sales", 100, 105, 110, 116, 120]])
    cell = "B3" if name == "Q3" else "D3"
    msg, bad, f, _ = edit({"op": "roll_forward", "periods": 0, "actual": name, "actuals": [{"cell": cell, "value": 111}]})
    assert bad is not right and f["M", cell] == (111 if right else 110), msg


def test_a_year_added_up_with_sumproduct_reads_every_month_like_sumif():
    """The ranges slid by a year, the new year was 0 and the roll was refused for the margin below it."""
    from openpyxl.utils import get_column_letter as L
    months = [f"{m} {y}" for y in (2026, 2027) for m in "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()]
    book(P=[["", *months], ["Year", *[int(m[-4:]) for m in months]], ["Sales", 100, *[f"={L(c)}3*1.02" for c in range(2, 25)]]],
         A=[["", 2026, 2027], ["Sales", *[f"=SUMPRODUCT((P!$B$2:$Y$2={c}$1)*P!$B3:$Y3)" for c in "BC"]], ["Half of it", "=B2/2", "=C2/2"], ["share", "=B3/B2", "=C3/C2"]])
    msg, bad, f, v = edit({"op": "roll_forward", "periods": 12})
    assert not bad and f["A", "D2"] == "=SUMPRODUCT((P!$B$2:$AK$2=D$1)*P!$B3:$AK3)" and f["A", "B2"].count("$AK") == 2, msg
    assert v["A", "D2"] == pytest.approx(sum(100 * 1.02 ** k for k in range(24, 36)))
