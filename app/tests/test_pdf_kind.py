"""Slides or a report: pdf_kind.kind(path, asked) decides from page shape, page count, slides per sheet and the request,
and says "unclear" instead of guessing: then a page is inserted and every other page stays as it was."""
from __future__ import annotations

import io

import pytest

from tests import bring_files as BF


def _kind(p, asked=""):
    from meshpool_harness import pdf_kind
    return pdf_kind.kind(p, asked)


def _four_up(p):
    """Four slides printed on one upright sheet."""
    from pypdf import PageObject, PdfReader, PdfWriter, Transformation
    b = io.BytesIO()
    BF.deck(b, 8)
    pages, w = PdfReader(b).pages, PdfWriter()
    for s in range(2):
        sheet = PageObject.create_blank_page(width=595, height=842)
        for i in range(4):
            sheet.merge_transformed_page(pages[s * 4 + i], Transformation().scale(0.28).translate(20 + (i % 2) * 285, 460 - (i // 2) * 260))
        w.add_page(sheet)
    w.write(str(p))


CASES = {
    "slides 16:9": (lambda p: BF.deck(p), "", "deck"), "slides 4:3": (lambda p: BF.deck(p, 6, (720, 540)), "", "deck"),
    "twenty slides, A4 on its side": (lambda p: BF.deck(p, 20, (842, 595)), "add a slide about pricing", "deck"),
    "one slide": (lambda p: BF.deck(p, 1), "", "deck"), "contract": (lambda p: BF.contract(p), "", "report"),
    "one page letter": (lambda p: BF.contract(p, 1), "", "report"), "US letter": (lambda p: BF.contract(p, 9, (612, 792)), "add a page", "report"),
    "200-page report": (lambda p: BF.contract(p, 200), "", "report"), "ruled report": (lambda p: BF.ruled_report(p), "", "report"),
    "landscape contract": (lambda p: BF.contract(p, 4, (842, 595)), "add a page about pricing", "unclear"),
    "scan": (lambda p: BF.scan(p), "", "report")}


@pytest.mark.parametrize("name", CASES)
def test_what_a_pdf_is(tmp_path, name):
    make, asked, want = CASES[name]
    make(tmp_path / "x.pdf")
    k = _kind(tmp_path / "x.pdf", asked)
    assert k.kind == want, k
    assert k.why and "/" not in k.why and k.per_sheet == 1


def test_four_slides_on_a_sheet_are_counted(tmp_path):
    _four_up(tmp_path / "x.pdf")
    k = _kind(tmp_path / "x.pdf")
    assert k.per_sheet == 4 and k.pages == 2


def test_a_file_it_cannot_open_is_unclear_and_never_an_error(tmp_path):
    BF.make(tmp_path, "locked")
    (tmp_path / "half.pdf").write_bytes((b := BF._contract_bytes())[:len(b) // 2])
    (tmp_path / "none.pdf").write_bytes(b"")
    for n in ("locked.pdf", "half.pdf", "none.pdf", "missing.pdf"):
        assert _kind(tmp_path / n).kind == "unclear"


# ---------------------------------------------------------------- files that could fool it
def _made_with(p, app: str, make):
    from pypdf import PdfReader, PdfWriter
    b = io.BytesIO()
    make(b)
    w = PdfWriter(clone_from=PdfReader(b))
    w.add_metadata({"/Creator": app})
    w.write(str(p))


def _drawn_sideways(p):
    """Slides as a printer driver writes them: an upright sheet with the slide lying on it, and the mark that turns it."""
    from pypdf import PageObject, PdfReader, PdfWriter, Transformation
    b = io.BytesIO()
    BF.deck(b, 5)
    w = PdfWriter()
    for page in PdfReader(b).pages:
        sheet = PageObject.create_blank_page(width=540, height=960)
        sheet.merge_transformed_page(page, Transformation().rotate(90).translate(540, 0))
        w.add_page(sheet.rotate(90))
    w.write(str(p))


def _handout(p, across, down, sheets=2, size=(595, 842)):
    from pypdf import PageObject, PdfReader, PdfWriter, Transformation
    b, k = io.BytesIO(), across * down
    BF.deck(b, k * sheets)
    pages, w, (sw, sh) = PdfReader(b).pages, PdfWriter(), size
    scale = min(sw / across / 960, sh / down / 540) * 0.9
    for s in range(sheets):
        sheet = PageObject.create_blank_page(width=sw, height=sh)
        for i in range(k):
            x, y = (i % across) * sw / across, sh - (i // across + 1) * sh / down
            sheet.merge_transformed_page(pages[s * k + i], Transformation().scale(scale).translate(
                x + (sw / across - 960 * scale) / 2, y + (sh / down - 540 * scale) / 2))
        w.add_page(sheet)
    w.write(str(p))


def _mixed(p):
    from pypdf import PdfReader, PdfWriter
    w = PdfWriter()
    for make in (lambda b: BF.contract(b, 3), lambda b: BF.deck(b, 3)):
        b = io.BytesIO()
        make(b)
        for page in PdfReader(b).pages:
            w.add_page(page)
    w.write(str(p))


def _two_columns(p, n=4):
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(p), pagesize=(595, 842))
    for _ in range(n):
        for x in (50, 310):
            for r in range(52):
                c.setFont("Times-Bold" if r in (0, 27) else "Times-Roman", 13 if r in (0, 27) else 10)
                c.drawString(x, 780 - r * 14, "The Supplier delivers the goods to the named")
        c.showPage()
    c.save()


def _sheet_print(p):
    """A workbook printed on A4 on its side: many short cells, no large title."""
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(p), pagesize=(842, 595))
    for k in range(4):
        c.setFont("Helvetica", 9)
        for r in range(28):
            for i in range(9):
                c.drawString(40 + i * 85, 550 - r * 18, "Cairo" if i == 0 else f"{k + r * 37 + i * 11:,}")
        c.showPage()
    c.save()


def _picture_slides(p):
    from PIL import Image
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(p), pagesize=(960, 540))
    for k in range(4):
        c.drawImage(ImageReader(Image.new("RGB", (1280, 720), (30 * k, 90, 120))), 0, 0, 960, 540)
        c.showPage()
    c.save()


ODD = {
    "contract put on its side": (lambda p: BF.turned(p, 90, BF.CLAUSE), "", "report", 1),
    "contract upside down": (lambda p: BF.turned(p, 180, BF.CLAUSE), "", "report", 1),
    "slides lying on an upright sheet": (_drawn_sideways, "", "deck", 1),
    "notes pages": (lambda p: _made_with(p, "Microsoft PowerPoint", lambda b: BF.contract(b, 4)), "add a slide", "unclear", 1),
    "dense slides by their program": (lambda p: _made_with(p, "Impress", lambda b: BF.contract(b, 4, (842, 595))), "", "deck", 1),
    "document on its side by its program": (lambda p: _made_with(p, "Microsoft Word 2019", lambda b: BF.contract(b, 4, (842, 595))), "add a page", "report", 1),
    "the same, called slides": (lambda p: _made_with(p, "Microsoft Word 2019", lambda b: BF.contract(b, 4, (842, 595))), "add a slide", "unclear", 1),
    "a workbook printed": (_sheet_print, "", "unclear", 1), "half report, half slides": (_mixed, "add a slide", "unclear", 1),
    "two columns": (_two_columns, "", "report", 1), "slides as pictures": (_picture_slides, "", "deck", 1),
    "phone-shaped slides": (lambda p: BF.deck(p, 5, (540, 960)), "أضف شريحة عن التسعير", "deck", 1),
    "one upright page with large words": (lambda p: BF.deck(p, 1, (595, 842)), "", "report", 1),
    "A4 slides, nobody said what": (lambda p: BF.deck(p, 8, (842, 595)), "", "deck", 1),
    "A4 slides, called pages": (lambda p: BF.deck(p, 8, (842, 595)), "add a page about pricing", "unclear", 1),
    "a contract, called slides": (lambda p: BF.contract(p, 6), "add a slide about pricing", "report", 1),
    "two on a sheet": (lambda p: _handout(p, 1, 2), "", "unclear", 2), "six on a sheet": (lambda p: _handout(p, 2, 3), "", "unclear", 6),
    "nine on a sheet": (lambda p: _handout(p, 3, 3), "", "unclear", 9),
    "four on a wide sheet": (lambda p: _handout(p, 2, 2, size=(842, 595)), "add a slide", "unclear", 4)}


@pytest.mark.parametrize("name", ODD)
def test_what_an_odd_pdf_is(tmp_path, name):
    make, asked, want, per = ODD[name]
    make(tmp_path / "x.pdf")
    k = _kind(tmp_path / "x.pdf", asked)
    assert (k.kind, k.per_sheet) == (want, per), k


def test_every_reason_has_its_words_in_both_languages():
    import json
    import re
    from pathlib import Path
    from meshpool_harness import pdf_kind
    src = Path(pdf_kind.__file__)
    keys = set(re.findall(r'"(read\.pdf_\w+)"', src.read_text(encoding="utf-8")))
    assert len(keys) >= 12
    for lang in ("en", "ar"):
        have = json.loads((src.parent / "ui" / "strings" / f"{lang}.json").read_text(encoding="utf-8"))
        assert not keys - set(have), lang


def test_two_hundred_pages_are_looked_at_quickly(tmp_path):
    import time
    BF.contract(tmp_path / "x.pdf", 200)
    t0 = time.perf_counter()
    assert _kind(tmp_path / "x.pdf").pages == 200 and time.perf_counter() - t0 < 2


def _letter_by_letter(p, size, lines, pt):
    """As a browser prints: every letter placed by itself, so PDFium finds one narrow box for each."""
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(p), pagesize=size)
    for _ in range(4):
        for i in range(lines):
            x = 60.0
            for ch in "Nile Foods sold 412,000 tonnes in the year, 6% more than the year before, and the margin rose.":
                if x < size[0] - 70:
                    t = c.beginText(x, size[1] - 70 - i * pt * 1.5)
                    t.setFont("Helvetica", pt)
                    t.textOut(ch)
                    c.drawText(t)
                x += c.stringWidth(ch, "Helvetica", pt) + 0.01
        c.showPage()
    c.save()


def test_a_report_printed_from_a_browser_is_not_taken_for_wide_slides(tmp_path):
    """Its letters are boxes taller than wide, and that was read as text running up the page: "its pages are wide like slides"."""
    _letter_by_letter(tmp_path / "web.pdf", (595, 842), 40, 10)
    assert _kind(tmp_path / "web.pdf", "add a page about pricing").kind == "report"
    _letter_by_letter(tmp_path / "slides.pdf", (960, 540), 3, 24)
    assert _kind(tmp_path / "slides.pdf", "add a slide about pricing").kind == "deck"
