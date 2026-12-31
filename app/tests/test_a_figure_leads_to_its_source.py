"""excel_trace says where a typed input comes from (31 Dec 2026: the trace ended at "typed input" although "Offer of 4 December" stood beside it).

Doors: excel_trace (engines/office_kits/tools.py), engines.sheets.trace.trace, and engines.sheets.sourced.source_of(book, cell) with the book of
engines.sheets.graph. A source stands in a column of its own, in the note on the cell, or on a Sources sheet that the cell links to."""
import datetime as dt
import re

import pytest
from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.worksheet.hyperlink import Hyperlink

import audit_books as A
import build_desk as D
from engines.forge.common import find_soffice
from engines.office_kits import tools as KT

pytestmark = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
TODAY = dt.date(2026, 12, 31)


def _book(rows, head=("Input", "Value"), date=TODAY):
    """A sheet of inputs and a result built from all of them. The workbook carries its own date."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Inputs"
    ws.append(list(head))
    for r in rows:
        ws.append(list(r))
    s = wb.create_sheet("Summary")
    s["A1"], s["B1"], s["A2"], s["B2"] = "As of", date, "Result", "=" + "+".join(f"Inputs!B{k}" for k in range(2, len(rows) + 2))
    s["B1"].number_format = "d mmm yyyy"
    wb.properties.modified = wb.properties.created = dt.datetime(date.year, date.month, date.day)
    return wb


def _trace(tmp_path, wb, cell="Summary!B2") -> str:
    wb.save(tmp_path / "m.xlsx")
    text, bad = KT.excel_trace(str(tmp_path / "m.xlsx"), cell)
    assert not bad, text
    return text


def _under(text, cell) -> str:
    """The line of this cell and those that belong to it: up to the next cell."""
    lines = text.splitlines()
    at = next(i for i, x in enumerate(lines) if re.match(rf"\s*{re.escape(cell)}\s", x))
    end = next((i for i in range(at + 1, len(lines)) if re.match(r"\s*\S+![A-Z]+\d+\s", lines[i]) and "=" in lines[i] and re.search(r"typed|=.*=", lines[i])), len(lines))
    return "\n".join(lines[at:end])


# --------------------------------------------------------------------------------------------- where a source can stand
def test_a_source_in_its_column_is_shown(tmp_path):
    wb = _book([["Rent", 1200, "Offer of 4 December"], ["Wages", 900, "Payroll list, page 3"]], ("Input", "Value", "Source"))
    text = _trace(tmp_path, wb)
    assert "Offer of 4 December" in _under(text, "Inputs!B2") and "Payroll list, page 3" in _under(text, "Inputs!B3"), text
    assert "Payroll" not in _under(text, "Inputs!B2")


def test_a_source_in_the_note_of_the_cell_is_shown(tmp_path):
    """What our own spread of a report writes on each figure."""
    wb = _book([["Revenue", 11500]])
    wb["Inputs"]["B2"].comment = Comment("read once, numbers around it add up\nPage 14, row as printed: Net sales\nConfidence: high", "meshpool")
    under = _under(_trace(tmp_path, wb), "Inputs!B2")
    assert "14" in under and "Net sales" in under, under


def test_a_source_on_another_sheet_is_shown_with_its_file_page_and_words(tmp_path):
    wb = _book([["Rent", 1200], ["Wages", 900]])
    s = wb.create_sheet("Sources")
    for r in (["Source", "File", "Page", "Words", "Read on"], ["Lease of Maadi", "lease.pdf", 7, "a monthly rent of EGP 1,200", dt.date(2026, 12, 20)], ["Payroll", "pay.xlsx", None, "Total 900", dt.date(2026, 12, 21)]):
        s.append(r)
    for cell, row in (("B2", 2), ("B3", 3)):
        wb["Inputs"][cell].hyperlink = Hyperlink(ref=cell, location=f"Sources!A{row}")
    under = _under(_trace(tmp_path, wb), "Inputs!B2")
    for word in ("lease.pdf", "7", "a monthly rent of EGP 1,200"):
        assert word in under, under
    assert "pay.xlsx" not in under


def test_the_source_of_one_cell_can_be_asked_for(tmp_path):
    from openpyxl import load_workbook
    from engines.sheets import sourced
    from engines.sheets.graph import Book
    wb = _book([["Rent", 1200, "Offer of 4 December"], ["Wages", 900, None]], ("Input", "Value", "Source"))
    wb.save(tmp_path / "m.xlsx")
    b = Book(load_workbook(tmp_path / "m.xlsx"))
    got = D.said(sourced.source_of(b, "Inputs!B2"))
    assert "Offer of 4 December" in got and "C2" in got, got
    assert "Offer" not in D.said(sourced.source_of(b, "Inputs!B3"))


def test_an_input_without_a_source_among_sourced_ones_is_named(tmp_path):
    wb = _book([["Rent", 1200, "Offer of 4 December"], ["Wages", 900, None]], ("Input", "Value", "Source"))
    text = _trace(tmp_path, wb)
    assert "no source" in _under(text, "Inputs!B3").lower() and "no source" not in _under(text, "Inputs!B2").lower(), text


# ------------------------------------------------------------------------------------------------------ figures that age
HEAD = ("Input", "Value", "Source", "Link", "Read on")


def _web(read, source="Exchange, closing price", link="https://exchange.example/abcd"):
    return _book([["Share price", 41.2, source, link, read]], HEAD)


def test_the_age_of_a_dated_source_is_told(tmp_path):
    under = _under(_trace(tmp_path, _web(dt.date(2026, 12, 21))), "Inputs!B2")
    assert "https://exchange.example/abcd" in under and re.search(r"\b10 days\b", under), under


@pytest.mark.parametrize("days, asked", [(91, True), (300, True), (90, False), (3, False)])
def test_an_old_figure_from_the_web_is_a_question_and_a_fresh_one_is_not(days, asked, tmp_path):
    under = _under(_trace(tmp_path, _web(TODAY - dt.timedelta(days=days))), "Inputs!B2")
    assert "Exchange" in under, under
    assert ("?" in under) == asked, under


# ------------------------------------------------------------------------------------------ right files: nothing is raised
def test_a_figure_of_an_old_annual_report_is_not_called_old(tmp_path):
    wb = _book([["Revenue 2021", 41.2, "Annual report 2021, page 14", None, dt.date(2022, 3, 1)]], HEAD)
    under = _under(_trace(tmp_path, wb), "Inputs!B2")
    assert "Annual report 2021" in under and "?" not in under, under


def test_a_workbook_without_sources_gets_one_line(tmp_path):
    text = _trace(tmp_path, A.small(), "Summary!B1")
    assert len(re.findall(r"(?i)\bno source", text)) == 1, text


def test_the_tree_itself_stays_as_it_was(tmp_path):
    text = _trace(tmp_path, A.small(), "Summary!B1")
    lines = [x.strip() for x in text.splitlines()]
    assert lines[0] == "Precedents of Summary!B1" and lines[1].startswith("Summary!B1  [Net 2027]  = ") and lines[1].endswith("=Model!D7")
    assert len([x for x in lines if x.startswith("Inputs!B4 ") and "(typed input)" in x]) >= 1


@pytest.mark.parametrize("beside", ["paid monthly", "EGP", "see the plan for next year"])
def test_words_beside_a_figure_under_no_source_heading_are_not_passed_off_as_its_source(beside, tmp_path):
    under = _under(_trace(tmp_path, _book([["Rent", 1200, beside], ["Wages", 900, None]], ("Input", "Value", "Remark"))), "Inputs!B2")
    assert not re.search(r"(?i)source:? *\W*" + re.escape(beside), under), under


def test_sources_and_uses_side_by_side_name_no_source(tmp_path):
    """"Sources" over the lenders of a deal names rows, not where the figures beside them come from."""
    wb = A.book(Deal=[["Uses", "EGP m", "Sources", "EGP m"], ["Purchase price", 500, "Term loan B", 300], ["Fees", 20, "Equity", 220], ["Gap", "=SUM(B2:B3)-SUM(D2:D3)"]])
    text = _trace(tmp_path, wb, "Deal!B4")
    assert "source:" not in text and len(re.findall(r"(?i)\bno source", text)) == 1, text


def test_a_past_year_read_in_a_report_on_the_web_does_not_age(tmp_path):
    wb = _book([["Revenue 2021", 41.2, "https://acme.example/annual-report.pdf, page 14", None, dt.date(2025, 3, 1)]], HEAD)
    under = _under(_trace(tmp_path, wb), "Inputs!B2")
    assert "acme.example" in under and "?" not in under, under


def test_a_source_under_the_block_counts_for_each_figure_of_it(tmp_path):
    wb = A.book(Hist=[["EGP m", 2023, 2024], ["Revenue", 10, 11], ["Costs", -4, -5], ["Profit", "=B2+B3", "=C2+C3"], [], ["Source: annual reports 2023 and 2024, note 5"]])
    text = _trace(tmp_path, wb, "Hist!C4")
    assert text.count("source: annual reports 2023 and 2024, note 5") == 2 and "no source" not in text.lower(), text


@pytest.mark.parametrize("between", [[[]], [], [[], ["Rents"], []], [["Flats", "Low", "High"]]])
def test_the_source_line_of_the_next_table_is_not_the_source_of_this_one(between, tmp_path):
    """31 Dec 2026: the lease named under the rents was given, one empty row further up, as the source of the sales."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Inputs"
    for r in [["Sales", "2024", "2025"], ["Egypt", 100, 120], ["Gulf", 40, 50], *between, ["Rents", "2024", "2025"], ["Maadi", 50, 60], ["Source: lease of Maadi, page 7"]]:
        ws.append(r)
    end = ws.max_row
    ws["E2"], ws["E3"] = "=SUM(B2:C3)", f"=B{end - 1}+C{end - 1}"
    text = _trace(tmp_path, wb, "Inputs!E2")
    assert "lease of Maadi" not in text, text
    assert "lease of Maadi, page 7" in _trace(tmp_path, wb, "Inputs!E3")


@pytest.mark.parametrize("rows", [[["Gulf", 40, 50], []], [["Gulf", 40, 50], [], ["Total", "=B2+B3", "=C2+C3"]], [["Exports"], ["Gulf", 40, 50]], [[], ["Gulf", 40, 50], []]])
def test_a_source_line_under_its_own_table_still_counts(rows, tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Inputs"
    for r in [["Sales", "2024", "2025"], ["Egypt", 100, 120], *rows, ["Source: annual report 2025, page 30"]]:
        ws.append(r)
    ws["E2"] = "=B2+C2"
    assert "annual report 2025, page 30" in _under(_trace(tmp_path, wb, "Inputs!E2"), "Inputs!B2")
