"""What stands beside a figure and over a column (31 Dec 2026, workbooks opened cold): a source without its file and date, a row label or a heading out
of a document that became a live formula, English words in an Arabic workbook, typed figures of a table in black.

Door: sheet.py of the skill excel-model."""
import datetime as dt
import importlib.util
from pathlib import Path

import pytest
from openpyxl import load_workbook

import build_desk as D
from engines.forge.common import find_soffice

FILE = Path(__file__).resolve().parents[1] / "defaults" / "skills" / "excel-model" / "sheet.py"
spec = importlib.util.spec_from_file_location("sheet", FILE)
K = importlib.util.module_from_spec(spec)
spec.loader.exec_module(K)
needs_office = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")


def _beside(b, tmp_path, *sources):
    """The words beside each input."""
    b.sheet("Inputs", "Inputs").inputs([(f"Item {n}", 5, "0", s) for n, s in enumerate(sources)])
    b.save(tmp_path / "a.xlsx")
    ws = load_workbook(tmp_path / "a.xlsx")["Inputs"]
    return [D.find(ws, f"Item {n}", exact=True).offset(0, 2).value for n in range(len(sources))]


# ------------------------------------------------------------------------------------------- file, place and date beside the input
def test_the_source_beside_an_input_shows_its_file_its_place_and_its_date(tmp_path):
    b = K.Book()
    got = _beside(b, tmp_path, b.source("Lease of Maadi", file="scan 12.pdf", page=7, date=dt.date(2026, 12, 4)), b.source("Costs", file="Costs.xlsx", cell="Costs!B4", date="March 2026"),
                  b.source("Closing price", url="https://exchange.example/a", read=dt.date(2026, 12, 29)), b.source("Offer", date=dt.datetime(2026, 1, 5)))
    assert got == ["Lease of Maadi (scan 12.pdf), page 7, 4 Dec 2026", "Costs.xlsx, Costs!B4, March 2026", "Closing price, read on 29 Dec 2026", "Offer, 5 Jan 2026"]


def test_what_the_name_says_already_is_not_said_again(tmp_path):
    b = K.Book()
    got = _beside(b, tmp_path, b.source("Lease.pdf", file="folder/Lease.pdf", page=2), b.source("Offer of 4 Dec 2026", date=dt.date(2026, 12, 4)), b.source("Bank letter"), "Payroll, page 3")
    assert got == ["Lease.pdf, page 2", "Offer of 4 Dec 2026", "Bank letter", "Payroll, page 3"]


def test_an_arabic_book_shows_the_date_in_arabic(tmp_path):
    b = K.Book(rtl=True)
    b.sheet("المدخلات", "المدخلات").inputs([("الإيجار", 5, "0", b.source("العقد", page=7, date=dt.date(2026, 12, 4))), ("السعر", 5, "0", b.source("البورصة", url="https://e.example", read=dt.date(2026, 12, 29)))])
    b.save(tmp_path / "a.xlsx")
    ws = load_workbook(tmp_path / "a.xlsx")["المدخلات"]
    assert ws["C4" if ws["C4"].value.startswith("العقد") else "C5"].value == "العقد, صفحة 7, 4 ديسمبر 2026" and "تاريخ الاطلاع 29 ديسمبر 2026" in D.words_of(ws)
