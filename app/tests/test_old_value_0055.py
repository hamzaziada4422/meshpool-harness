"""Where a file still has a value that the person has changed, and where the same digits mean something else (engines/review/oldvalue.py).
The companies are invented."""
import sys
from datetime import date
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP))

openpyxl = pytest.importorskip("openpyxl")
docx = pytest.importorskip("docx")

from engines.review import oldvalue as O  # noqa: E402


def _doc(path, *lines, table=()):
    d = docx.Document()
    for x in lines:
        d.add_paragraph(x)
    if table:
        t = d.add_table(rows=0, cols=len(table[0]))
        for row in table:
            for c, x in zip(t.add_row().cells, row):
                c.text = x
    d.save(path)
    return path


def _sheet(path, *rows, percent=()):
    wb = openpyxl.Workbook()
    ws = wb.active
    for r in rows:
        ws.append(r)
    for a in percent:
        ws[a].number_format = "0.0%"
    wb.save(path)
    return path


def _said(path, what, value):
    return [(x["said"], x["sure"]) for x in O.stands(path, what, value)]


def test_the_row_of_the_term_is_found_and_the_tax_beside_it_is_not(tmp_path):
    p = _doc(tmp_path / "Memo.docx", table=[("Term", "Value"), ("Interest rate", "8%"), ("Tax rate", "8%")])
    assert _said(p, "interest rate", "8%") == [("8%", True)]
    p = _sheet(tmp_path / "Model.xlsx", ["Term", "Value"], ["Interest rate", .08], ["Tax rate", .08], percent=("B2", "B3"))
    got = O.stands(p, "interest rate", "8%")
    assert [(x["where"], x["sure"]) for x in got] == [("Sheet B2", True)] and got[0]["file"] == "Model.xlsx"


def test_a_file_that_has_the_new_value_already_is_not_marked_for_its_tax(tmp_path):
    assert O.stands(_doc(tmp_path / "a.docx", table=[("Term", "Value"), ("Interest rate", "8.5%"), ("Tax rate", "8%")]), "interest rate", "8%") == []
    assert O.stands(_doc(tmp_path / "b.docx", "The interest rate is 8.5%. The tax rate is 8%."), "interest rate", "8%") == []
    assert O.stands(_doc(tmp_path / "c.docx", "Le taux d'int\u00e9r\u00eat est de 8,5 %. Le taux d'imposition est de 8 %."), "taux d'int\u00e9r\u00eat", "8 %") == []
    assert O.stands(_sheet(tmp_path / "d.xlsx", ["Interest rate", .085], ["Tax rate", .08], percent=("B1", "B2")), "interest rate", "8%") == []


def test_a_sentence_that_was_forgotten_is_found_beside_a_table_that_is_right(tmp_path):
    p = _doc(tmp_path / "Memo.docx", "The interest rate is 8% for the whole term.", table=[("Interest rate", "8.5%"), ("Tax rate", "25%")])
    got = O.stands(p, "interest rate", "8%")
    assert [x["sure"] for x in got] == [True] and "for the whole term" in got[0]["text"]
    p = _doc(tmp_path / "Short.docx", "The rate stays at 8%.", table=[("Interest rate", "8.5%"), ("Tax rate", "25%")])
    assert len(O.stands(p, "interest rate", "8%")) == 1


def test_a_file_that_never_names_the_term_is_named_without_certainty(tmp_path):
    assert _said(_doc(tmp_path / "Note.docx", "They borrow at 8% until 2030."), "interest rate", "8%") == [("8%", False)]
    assert _said(_doc(tmp_path / "Ar.docx", "\u0633\u0639\u0631 \u0627\u0644\u0641\u0627\u0626\u062f\u0629 \u0668\u066a"), "interest rate", "8%") == [("\u0668\u066a", False)]


@pytest.mark.parametrize("line, what, value", [
    ("\u0633\u0639\u0631 \u0627\u0644\u0641\u0627\u0626\u062f\u0629 \u0668\u066a", "\u0633\u0639\u0631 \u0627\u0644\u0641\u0627\u0626\u062f\u0629", "8%"), ("Le taux d'int\u00e9r\u00eat est de 8 %.", "taux d'int\u00e9r\u00eat", "8%"),
    ("The commitment is $15.0 million.", "commitment", "$15m"), ("The facility matures on 31 March 2028.", "maturity of the facility", "2028-03-31"),
    ("The borrower is Quillon Freight.", "borrower", "Quillon Freight"), ("The margin is 450 bps.", "margin", "4.5%")])
def test_the_value_is_known_however_it_is_written(tmp_path, line, what, value):
    assert len(O.stands(_doc(tmp_path / "Memo.docx", line), what, value)) == 1


@pytest.mark.parametrize("line, what, value", [
    ("The interest rate is 8.25%.", "interest rate", "8%"), ("The interest rate is 18%.", "interest rate", "8%"), ("There are 8 lenders.", "interest rate", "8%"),
    ("The commitment is $15.0 billion.", "commitment", "$15m"), ("The facility matures on 31 March 2029.", "maturity", "31 March 2028"),
    ("The borrower is Quillon Freightways.", "borrower", "Quillon Freight")])
def test_another_value_is_not_the_old_one(tmp_path, line, what, value):
    assert O.stands(_doc(tmp_path / "Memo.docx", line), what, value) == []


def test_a_csv_a_text_and_a_deck_are_read_too(tmp_path):
    (tmp_path / "Terms.csv").write_text("Term,Value\nInterest rate,8%\nTax rate,8%\n", encoding="utf-8")
    assert _said(tmp_path / "Terms.csv", "interest rate", "8%") == [("8%", True)]
    (tmp_path / "Note.md").write_text("# Terms\nInterest rate: 8%\n", encoding="utf-8")
    assert _said(tmp_path / "Note.md", "interest rate", "8%") == [("8%", True)]
    pptx = pytest.importorskip("pptx")
    prs = pptx.Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[1])
    s.shapes.title.text, s.placeholders[1].text = "Terms", "Interest rate of 8%"
    prs.save(tmp_path / "Deck.pptx")
    assert [x["where"] for x in O.stands(tmp_path / "Deck.pptx", "interest rate", "8%")][0].lower().startswith("slide 1")


def test_dates_and_names_in_a_workbook(tmp_path):
    p = _sheet(tmp_path / "Terms.xlsx", ["Maturity", date(2028, 3, 31)], ["Borrower", "Quillon Freight"], ["Signed", date(2026, 1, 5)])
    assert [x["where"] for x in O.stands(p, "maturity", "31 March 2028")] == ["Sheet B1"]
    assert [x["where"] for x in O.stands(p, "borrower", "Quillon Freight")] == ["Sheet B2"]


def test_a_file_that_cannot_be_opened_gives_nothing(tmp_path):
    (tmp_path / "x.docx").write_bytes(b"no document")
    assert O.stands(tmp_path / "x.docx", "interest rate", "8%") == [] and O.stands(tmp_path / "none.xlsx", "interest rate", "8%") == []
