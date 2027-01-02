"""convert_document says how many pages the PDF has and which sheets are in it. Round 14 of the hunt."""
import io
from pathlib import Path

import docx
import openpyxl
import pytest

from meshpool_harness import convert_notes as CN
from meshpool_harness import lo_session
from meshpool_harness.agent import office_mcp_server as O


def _pdf(path, sheets, n):
    """n pages, each sheet named at its first page, as LibreOffice writes it."""
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path))
    for i in range(1, n + 1):
        c.drawString(72, 700, "x")
        for name, at in sheets:
            if at == i:
                c.bookmarkPage(name)
                c.addOutlineEntry(name, name, 0)
        c.showPage()
    c.save()
    return path


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(O._CALL, "project", str(tmp_path), raising=False)
    monkeypatch.setattr(O._CALL, "asked", "", raising=False)
    return tmp_path


def test_the_sheets_are_named_with_their_pages(tmp_path):
    made = _pdf(tmp_path / "p.pdf", [("Plan", 1), ("Rates", 4), ("الساعات", 5)], 9)
    assert CN.pages(Path("plan.xlsx"), made) == (9, "It has 9 pages, by sheet: Plan (1-3), Rates (4), الساعات (5-9).")
    assert CN.pages(Path("letter.docx"), made) == (9, "It has 9 pages.")       # the headings of a letter are no sheets
    assert CN.pages(Path("list.csv"), _pdf(tmp_path / "q.pdf", [("list", 1)], 1)) == (1, "It has 1 page.")
    many = CN.pages(Path("plan.xlsx"), _pdf(tmp_path / "r.pdf", [(f"S{i}", i) for i in range(1, 34)], 33))[1]
    assert "S30 (30) and 3 more sheets." in many and "S31" not in many
    (tmp_path / "bad.pdf").write_bytes(b"%PDF-1.4")
    assert CN.pages(Path("plan.xlsx"), tmp_path / "bad.pdf") == (0, "")


@pytest.mark.parametrize("ask, pages, asked", [
    ("give me the plan as a pdf, one page", 4, 1), ("one page pdf of it to hang in the kitchen", 2, 1), ("keep it on one page", 2, 1), ("a two page pdf of it", 3, 2),
    ("the plan as a pdf, one page", 1, 0), ("the plan as a pdf", 4, 0), ("a pdf with one page for each room", 4, 1), ("a pdf with a page number on it", 4, 0), ("a 3 page pdf please", 2, 0), ("ملف pdf في صفحة واحدة", 2, 1)])
def test_more_pages_than_asked_for_are_told_without_an_order_to_cut(proj, monkeypatch, ask, pages, asked):
    monkeypatch.setattr(O, "_soffice", lambda: "soffice")
    monkeypatch.setattr(lo_session, "convert", lambda exe, src, to, outdir, timeout, infilter="": _pdf(Path(outdir) / f"{Path(src).stem}.{to}", [], pages))
    monkeypatch.setattr(O._CALL, "asked", ask, raising=False)
    d = docx.Document()
    d.add_paragraph("x")
    d.save(proj / "Plan.docx")
    said, bad = O.convert_document("Plan.docx")
    assert not bad and f"\nIt has {pages} page" in said and ("The request speaks of" in said) is bool(asked) and (not asked or f"The request speaks of {asked} page" in said)
    assert "Cut" not in said and "%" not in said


def test_a_text_file_gets_its_pages_told_too(proj):
    (proj / "note.md").write_text("# Note\n\nOne line.\n", encoding="utf-8")
    assert "\nIt has 1 page." in O.convert_document("note.md")[0]
    assert "It has" not in O.convert_document("note.md", "docx")[0]


def test_a_real_workbook_with_a_hidden_an_empty_and_a_very_hidden_sheet(proj):
    if not O._soffice():
        pytest.skip("no LibreOffice here")
    wb = openpyxl.Workbook()
    wb.active.title = "Plan"
    for name in ("Rates", "Blank", "Notes", "By job"):
        wb.create_sheet(name)
    for ws in wb:
        for r in range(1, 1 if ws.title == "Blank" else 130 if ws.title == "Plan" else 4):
            ws.append([ws.title, r])
    wb["Rates"].sheet_state, wb["Notes"].sheet_state = "hidden", "veryHidden"
    wb.save(proj / "Plan.xlsx")
    said = O.convert_document("Plan.xlsx")[0]
    line = next(x for x in said.splitlines() if x.startswith("It has"))
    from pypdf import PdfReader
    n = len(PdfReader(io.BytesIO((proj / "Plan.pdf").read_bytes())).pages)
    assert n > 2 and line == f"It has {n} pages, by sheet: Plan (1-{n - 1}), By job ({n})." and "2 hidden sheets are not in it" in said
