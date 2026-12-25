"""The unit of a figure that is worked out comes from what it is worked out from."""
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


@pytest.mark.parametrize("cell, unit", [
    ("B5", "thousand cases"), ("B6", "\u00a3k"), ("B7", "\u00a3k"), ("B8", "\u00a3k"), ("B9", "\u00a3k"), ("B10", "x"), ("B11", "\u00a3"), ("B12", "\u00a3"),
    ("B13", "\u00a3"), ("B14", ""), ("B15", "\u00a3")])
def test_the_unit_follows_what_is_worked_out_from_what(made, cell, unit):
    assert (made[0][cell]["name"], made[0][cell]["unit"]) == (made[0][cell]["name"], unit)


def test_an_exchange_rate_keeps_its_name(made):
    f = next(f for f in made[1] if f["id"] == "Inputs!B8")
    assert f["name"] == "Pounds per euro" and f["unit"] == ""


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
