"""The words of a PDF page as they are printed (31 Dec 2026: "Taxation" in Carlito came out as "Taxaiton", "office" as "ofice", 3½ as 31⁄2, a phrase in
brackets on an Arabic page with its brackets the wrong way round, and a page in the right order was read again).

Doors: tables.page_text(page) and tables.in_reading_order(path, text)."""
import re
import subprocess

import pytest

import build_desk as D
from engines.forge.common import find_soffice
from engines.research import tables as T

needs_office = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")


def _printed(tmp_path, *lines, font: str = "") -> str:
    """The path of the PDF that LibreOffice makes of these lines."""
    from docx import Document
    d = Document()
    if font:
        d.styles["Normal"].font.name = font
    for x in lines:
        d.add_paragraph(x)
    d.save(tmp_path / "a.docx")
    subprocess.run([find_soffice(), f"-env:UserInstallation={(tmp_path / 'lo').as_uri()}", "--headless", "--convert-to", "pdf", "--outdir", str(tmp_path), str(tmp_path / "a.docx")],
                   check=True, capture_output=True, timeout=120)
    return str(tmp_path / "a.pdf")


def _words(path) -> str:
    from meshpool_harness import pdfium_lock as PL
    with PL.document(path) as doc:
        page = doc[0]
        try:
            return T.page_text(page)
        finally:
            page.close()


@needs_office
def test_letters_drawn_as_one_shape_keep_their_order_and_their_number(tmp_path):
    line = "Taxation and activities of the office. Attitude, cutting, efficient flow, fifty offers."
    assert _words(_printed(tmp_path, line, font="Carlito")) == line


def test_a_half_is_not_glued_to_the_figure_before_it(tmp_path):
    D.pdf(tmp_path / "a.pdf", ["The rate is 3½ and the area is 40 m² in all."])
    assert _words(str(tmp_path / "a.pdf")) == "The rate is 3½ and the area is 40 m² in all."


@needs_office
def test_brackets_round_a_phrase_stand_the_right_way_on_an_arabic_page(tmp_path):
    line = "بيع (بعد الخصم) لا الأول (750) والإيجار ١٢٬٥٠٠ جنيه (صافي القيمة) في عام"
    assert _words(_printed(tmp_path, line)) == line


# ---------------------------------------------------------------------------------------------- a page that is in order already
AR = ["قيمة الإيجار الشهري ١٢٬٥٠٠ جنيه تدفع مقدما في أول كل شهر", "والتأمين ٢٤٬٠٠٠ جنيه وينتهي العقد في ٣١ ديسمبر ٢٠٢٧"]


def _page(body: str) -> str:
    return f"# a.pdf\n1 page\n\n## Page 1\n{body}\n"


@needs_office
@pytest.mark.parametrize("body", ["\n".join(AR), "  ".join(AR), "\n\n".join(AR) + "\n\n[text in the page image (OCR)]\nختم"], ids=["line by line", "in one line", "with the words of a picture"])
def test_a_page_in_the_right_order_is_left_as_it_is(body, tmp_path):
    p = _printed(tmp_path, *AR)
    assert T.in_reading_order(p, _page(body)) == _page(body)


@needs_office
@pytest.mark.parametrize("turned", ["digits", "words", "letters"])
def test_a_page_that_is_back_to_front_is_read_again(turned, tmp_path):
    p, right = _printed(tmp_path, *AR), "\n".join(AR)
    body = {"digits": re.sub(r"[٠-٩٬]+", lambda m: m[0][::-1], right), "words": "\n".join(" ".join(x.split()[::-1]) for x in AR), "letters": "\n".join(x[::-1] for x in AR)}[turned]
    got = T.in_reading_order(p, _page(body))
    assert "١٢٬٥٠٠" in got and "٢٠٢٧" in got and right in got, got


@needs_office
def test_only_the_page_that_needs_it_is_read_again(tmp_path):
    from pypdf import PdfReader, PdfWriter
    a, w = _printed(tmp_path, *AR), PdfWriter()
    for _ in range(2):
        w.append(PdfReader(a))
    w.write(tmp_path / "two.pdf")
    right, wrong = "   ".join(AR), "\n".join(AR).replace("١٢٬٥٠٠", "٠٠٥٬٢١")
    got = T.in_reading_order(tmp_path / "two.pdf", f"# two.pdf\n\n## Page 1\n{right}\n\n## Page 2\n{wrong}\n")
    assert f"## Page 1\n{right}\n" in got and "٠٠٥" not in got, got
