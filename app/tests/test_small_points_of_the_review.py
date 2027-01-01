"""The small points of the review of 1 Jan 2027."""
import pytest
from openpyxl import Workbook

import build_desk as D
import report_pages as P
from engines.sheets import graph as G, new_report as N, sourced as S, words as W


@pytest.mark.parametrize("text, unit", [
    ("in Tausend EUR", ("EUR", 1e3)), ("in Mio. EUR", ("EUR", 1e6)), ("EUR Mio.", ("EUR", 1e6)), ("in Mrd. EUR", ("EUR", 1e9)), ("in TEUR", ("EUR", 1e3)), ("T€", ("EUR", 1e3)), ("in thousands of US dollars", ("USD", 1e3)),
    ("EUR", ("EUR", 1.0)), ("in millions of euros", ("EUR", 1e6)), ("Amateur", None), ("Sales in EUR", ("EUR", 1.0))])
def test_the_scale_of_a_title_is_read(text, unit):
    assert W.money_unit(text) == unit


def test_tax_at_source_is_a_line_and_no_column_of_sources():
    wb = Workbook()
    ws = wb.active
    for row in (["Input", "EGP", "Source"], ["Rent", 100, "Lease, page 2"], ["Tax at source", 20, "Tax law, article 59"], ["Wages", 300, "Payroll, May"], ["Total", "=SUM(B2:B4)"]):
        ws.append(row)
    b = G.Book(wb)
    assert [S.source_of(b, f"Sheet!B{r}").said for r in (2, 3, 4)] == ["Lease, page 2", "Tax law, article 59", "Payroll, May"]


def test_a_short_document_has_its_row_in_the_grid(tmp_path):
    D.word(tmp_path / "A.docx", "Rent: EGP 12,000.")
    text, bad = D.office("document_grid", tmp_path, model=None, files=["A.docx"], questions=["Rent"], answers=[{"file": "A.docx", "question": "Rent", "answer": "EGP 12,000", "quote": "Rent: EGP 12,000"}], save_as="o.xlsx")
    assert not bad and "too little text" not in text and "12,000" in text, text


def test_a_damaged_workbook_is_called_damaged(tmp_path):
    (tmp_path / "Book.xlsx").write_bytes(b"not a workbook")
    text, _ = D.office("document_tables", tmp_path, files=["Book.xlsx"])
    assert "could not be read" in text and "on sheets already" not in text, text


def test_a_line_that_is_printed_twice_is_asked_about(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws["A1"], ws["A2"] = "Results", "EGP thousand"
    for row in (["Line", 2024, 2025], ["Net sales", 11300], ["Other income", 50]):
        ws.append(row)
    wb.save(tmp_path / "m.xlsx")
    pl = [("Net sales", 11500, 11300), ("Cost of sales", -7200, -6900), ("Other income", 60, 50), ("Operating profit", 4360, 4450), ("Other income", 20, 10), ("Profit before tax", 4380, 4460)]
    got = N.compare(str(tmp_path / "m.xlsx"), P.report("AR.pdf", (2025, 2024), pl, None))
    said = " ".join(got["notes"])
    assert said.count("Other income (") >= 2 and "Which are the same?" in said and not any(x["line"] == "Other income" for x in got["fill"]), said
