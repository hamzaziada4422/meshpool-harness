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
