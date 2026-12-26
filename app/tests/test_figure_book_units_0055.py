"""The unit of a sheet's heading may not mean every line under it. It is known as what it is, and never written onto a number; a text that says the line's own unit is right."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engines.sheets import book as B  # noqa: E402


@pytest.fixture
def made(tmp_path):
    """A bakery-like model in thousands of pounds whose sheets seldom say a unit beside a figure."""
    from openpyxl import Workbook
    wb = Workbook()
    i = wb.active
    i.title = "Inputs"
    for r in (("Inputs",), ("Money in thousands of pounds, volumes in thousand cases",), (), ("Input", "Value", "Unit"),
              ("Fee", 2.65, "pounds per case"), ("Smallest order", 700, "thousand cases a year"), ("Price of the line", 4900, "thousand euros"),
              ("Pounds per euro", .86), ("Tax rate", .25), ("Years written off", 8, "years"), ("Shares in issue", 120, "thousand"), ("Rooms", 40)):
        i.append(r)
    i["B9"].number_format = "0%"
    p = wb.create_sheet("Plan")
    for r in (("The plan",), ("Thousands of pounds",), (), ("", "Plan"),
              ("Cases bought", "=MAX(0,Inputs!B6+50)"), ("Paid to the baker", "=B5*Inputs!B5"), ("Price paid", "=Inputs!B7*Inputs!B8"),
              ("Written off each year", "=B7/Inputs!B10"), ("Extra cost at which both ways cost the same", "=B6/(1-Inputs!B9)"),
              ("Baker against line", "=B6/B7"), ("Cost of a case", "=B7/B5"), ("Cost of a room", "=B6*1000/Inputs!B12"),
              ("Value a share", "=B7/Inputs!B11"), ("Factor in year two", "=1/(1+Inputs!B9)^2"), ("Fee per case next year", "=Inputs!B5*1.03")):
        p.append(r)
    for row in range(5, 16):
        p.cell(row, 2).number_format = "#,##0" if row < 10 else "#,##0.00"
    path = tmp_path / "Line.xlsx"
    wb.save(path)
    return {f["cell"]: f for f in B.build(path) if f["sheet"] == "Plan"}, B.build(path), path


@pytest.mark.parametrize("cell, says", [
    ("B5", "750"), ("B6", "1,988"), ("B7", "4,214"), ("B8", "527"), ("B9", "2,650"), ("B10", "0.47"), ("B11", "5.62"), ("B12", "49,687.50"), ("B13", "35.12"), ("B14", "0.64"), ("B15", "2.73")])
def test_a_line_under_thousands_of_pounds_is_written_as_its_cell_shows_it(made, cell, says):
    """Cases, a ratio, pounds a case and thousands of pounds stand under one heading: which is which is for the writer to say."""
    assert B.show(made[0][cell]) == says and made[0][cell]["loose"] and B.fill("{{Plan!" + cell + "}}", made[1])[0] == says


def test_an_exchange_rate_keeps_its_name(made):
    f = next(f for f in made[1] if f["id"] == "Inputs!B8")
    assert f["name"] == "Pounds per euro" and f["loose"] and B.show(f) == "0.86"


def test_right_text_about_such_a_model_has_no_finding_and_wrong_text_has(made, tmp_path):
    from docx import Document

    def found(text):
        d = Document()
        d.add_paragraph(text)
        d.save(tmp_path / "Memo.docx")
        return [f["message"] for f in B.check([tmp_path / "Memo.docx"], made[1], root=tmp_path)]
    right = ["The smallest order is 700,000 cases a year.", "We pay the baker \u00a31,988,000.", "Extra cost of up to \u00a32.65 million leaves both ways the same.",
             "The line costs \u00a34.21 million. The baker can cost \u00a31,988,000, or 47%, before it changes.", "The fee is \u00a32.65. The line costs \u00a35.62 a case, so 112% more.",
             "The line costs \u00a35.62 a case.", "The baker costs 0.47 times the line."]
    assert [m for t in right for m in found(t)] == []
    for wrong in ("The line costs \u00a34.21 million. The baker can cost \u00a31,988,000, or 45%, before it changes.", "The fee is \u00a32.65. The line costs \u00a35.62 a case, so 118% more.", "We pay the baker \u00a31,989,000 a year.", "The line costs \u00a35.63 a case.", "Extra cost of \u00a32.68 million leaves both ways the same."):
        assert found(wrong), wrong


def test_a_step_beside_the_figure_of_its_name_is_found_though_two_other_figures_make_it_up(made, tmp_path):
    from docx import Document

    def found(*texts, words=""):
        d = Document()
        for t in texts:
            d.add_paragraph(t)
        d.save(tmp_path / "Memo.docx")
        return [f["said"] for f in B.check([tmp_path / "Memo.docx"], made[1], root=tmp_path, words=words)]
    assert found("We paid \u00a32.65 a case. The price paid is \u00a34.22 million and the baker takes \u00a31.99 million, \u00a32.23 million less.") == ["\u00a34.22 million"]
    assert found("The price paid is \u00a34.21 million and the baker takes \u00a31.99 million, \u00a32.23 million less.") == []
    assert found("The smallest order is 0.8 million cases.") == ["0.8 million"] and found("The smallest order is 0.7 million cases.") == []
    # a source that is this very workbook leaves nothing unproved; one that is not here cannot be looked up
    assert found("The price paid is \u00a34.29 million.", "Source: Line.xlsx, sheet Plan") == ["\u00a34.29 million"]
    assert found("The market is worth \u00a34.29 million.", "Source: Northlake Research, 2026") == []
    # 1,400 thousand cases in the request do not prove a price, and its 1 does not prove 0.87
    assert found("The price paid is \u00a31.4 million.", words="Latest message:\nWe bake 1,400 thousand cases on 1 line.") == ["\u00a31.4 million"]


def built(tmp_path, rows, title="Plan", formats=None, recalc=False):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = title
    for r in rows:
        ws.append(r)
    for k, f in (formats or {}).items():
        ws[k].number_format = f
    wb.save(tmp_path / "Plan.xlsx")
    return {f["name"]: f for f in B.build(tmp_path / "Plan.xlsx", recalc=recalc)}


@pytest.mark.parametrize("head", ["\u00a3k", "Thousands of pounds", ""])
def test_a_count_takes_no_currency_from_the_heading_of_its_sheet(tmp_path, head):
    """Forty-two people are not \u00a342k. Money that is about people stays money."""
    rows = [[head or "Year", "2026", "2027"]] + [[n, 42, 45] for n in ("Revenue", "Number of staff", "Full-time staff", "Staff", "FTEs", "Headcount, year end", "Staff costs", "Cost of staff",
                                                                      "Payments to staff", "Staff training", "Cost of stores")]
    got = built(tmp_path, rows, title="Plan" if head else "Plan \u00a3k")
    for n in ("Number of staff", "Full-time staff", "Staff", "FTEs", "Headcount, year end"):
        assert got[n]["loose"] and B.show(got[n]) == "45", n
    for n in ("Revenue", "Staff costs", "Cost of staff", "Payments to staff", "Staff training", "Cost of stores"):
        assert got[n]["unit"] == "\u00a3k" and B.show(got[n]) == "45", n


def test_a_number_format_says_what_is_counted(tmp_path):
    got = built(tmp_path, [["\u00a3k", "2026"], ["Drivers", 12], ["Owners", 3], ["Floor", 850], ["Yard", 900], ["Bonus", 20], ["Escalator", 2]],
                formats={"B2": '0 "drivers"', "B3": '#,##0 "people"', "B4": '#,##0 "m\u00b2"', "B5": '#,##0" sq m"', "B6": '"\u00a3"#,##0"k"', "B7": '0.0" p.a."'})
    assert {n: f["unit"] for n, f in got.items()} == {"Drivers": "", "Owners": "", "Floor": "m\u00b2", "Yard": "sq m", "Bonus": "\u00a3k", "Escalator": "\u00a3k"}


def test_a_column_of_units_is_believed_also_when_the_unit_is_not_known(tmp_path):
    got = built(tmp_path, [["Input", "Unit", "Value"], ["Crew", "drivers", 12], ["Pay", "\u00a3k", 300], ["Yard", "m\u00b2", 850], ["Fuel", None, 40]], title="Inputs \u00a3k")
    assert {n: f["unit"] for n, f in got.items()} == {"Crew": "", "Pay": "\u00a3k", "Yard": "m\u00b2", "Fuel": "\u00a3k"}


def test_a_sure_count_is_none_under_a_column_of_money(tmp_path):
    got = built(tmp_path, [["Item", "2026 \u00a3k", "2027 \u00a3k"], ["Revenue", 300, 310], ["Number of staff", 42, 45], ["Shares", 70, 80]])
    assert {n: (B.show(f), f["loose"]) for n, f in got.items()} == {"Revenue": ("310", True), "Number of staff": ("45", True), "Shares": ("80", True)}          # shares may be what they are worth


@pytest.mark.parametrize("label, want", [
    ("Floor space (m\u00b2)", "m\u00b2"), ("Floor space m\u00b2", "m\u00b2"), ("Floor space, m2", "m2"), ("Yard sq m", "sq m"), ("Land (hectares)", "hectares"), ("Power (kWh)", "kwh"),
    ("Rent per m\u00b2", ""), ("Rent \u00a3/m\u00b2", "\u00a3/m\u00b2")])
def test_an_area_is_a_unit(label, want):
    from engines.sheets import units as U
    assert U.label_unit(label)[1] == want


def test_the_memo_may_say_the_count_and_the_area(tmp_path):
    from docx import Document
    built(tmp_path, [["\u00a3k", "2026"], ["Revenue", 1200], ["Number of staff", 42], ["Floor space m\u00b2", 850]])
    book = B.build(tmp_path / "Plan.xlsx", recalc=False)
    d = Document()
    d.add_paragraph("Revenue is \u00a31,200k in 2026, earned by 42 staff on 850 m\u00b2 of floor space.")
    d.save(tmp_path / "Memo.docx")
    assert B.check([tmp_path / "Memo.docx"], book, root=tmp_path) == []


@pytest.mark.skipif(not __import__("shutil").which("soffice"), reason="LibreOffice is not here")
def test_staff_may_be_people_or_what_they_are_paid(tmp_path):
    """"Staff" alone does not tell, so neither the heading's unit nor its absence is claimed."""
    got = built(tmp_path, [["\u00a3k", "2026"], ["Rent", 200], ["Staff", 300], ["Total costs", "=SUM(B2:B3)"], ["Average staff", 42], ["Cost for one", "=B4/B5"]], recalc=True)
    assert all(f["loose"] for f in got.values()) and {n: B.show(f) for n, f in got.items()} == {"Rent": "200", "Staff": "300", "Total costs": "500", "Average staff": "42", "Cost for one": "11.9"}
    got = built(tmp_path, [["\u00a3k", "2026"], ["Revenue", 900], ["Staff", -300], ["Profit", "=B2+B3"], ["People", 42]], recalc=True)
    assert all(f["loose"] for f in got.values()) and {n: B.show(f) for n, f in got.items()} == {"Revenue": "900", "Staff": "-300", "Profit": "600", "People": "42"}


def test_a_rate_of_exchange_by_its_unit_keeps_the_money_worked_out_with_it(tmp_path):
    got = built(tmp_path, [["Item", "Value", "Unit"], ["Price", 200, "$k"], ["Exchange rate", .3845, "\u0631\u064a\u0627\u0644/\u062f\u0648\u0644\u0627\u0631"], ["Life", 7, "seasons"]], title="Inputs SAR k")
    assert [got[n]["unit"] for n in ("Price", "Exchange rate", "Life")] == ["$k", "", ""] and [B.show(got[n]) for n in ("Price", "Exchange rate", "Life")] == ["200", "0.3845", "7"]


@pytest.mark.parametrize("text, wrong", [
    ("Copley charges \u00a32.53 a case.", []), ("Total cases at \u00a32.53 a case come to \u00a34.0m.", []), ("On total cases the fee is \u00a32.53 per case.", []), ("Rooms are let at \u00a37.10 a room.", []),
    ("Total cases cost \u00a32.61 each.", [("\u00a32.61", "")]), ("Rooms are let at \u00a39 a room.", [("\u00a39", "")]),                   # in no model, but not a wrong count either
    ("The average price per case is \u00a32.61.", [("\u00a32.61", "2.53")]), ("Total cases are 1.7 million.", [("1.7 million", "1,580")]), ("Total cases are 1.58 million.", []),
])
def test_a_price_for_one_is_not_the_count_of_them(tmp_path, text, wrong):
    from docx import Document
    built(tmp_path, [["Thousands of pounds", "2027"], ["Total cases (thousand)", 1580], ["Revenue", 3997.4], ["Rooms", 120], ["Average price per case (\u00a3)", 2.53], ["Rent per room (\u00a3)", 7.1]])
    d = Document()
    d.add_paragraph(text)
    d.save(tmp_path / "Memo.docx")
    assert [(f["said"], f["should"]) for f in B.check([tmp_path / "Memo.docx"], B.build(tmp_path / "Plan.xlsx", recalc=False), root=tmp_path)] == wrong
