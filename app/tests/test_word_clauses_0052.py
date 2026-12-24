"""Documents looked at as pictures (item WORD): clauses counted (a), (b), a contents list with page numbers, tables in line
with the text, room to write in a form; and the numbers Word draws read and edited as the person sees them."""
from __future__ import annotations

import zipfile

import pytest
from docx import Document
from docx.oxml.ns import qn

from meshpool_harness import mdblocks as M
from meshpool_harness.agent import doc_word as DW
from meshpool_harness.agent import office_mcp_server as O

CONTRACT = """# Agreement

(1) Orchard Ltd ("the **Client**"); and

(2) Lena Fischer ("the **Consultant**").

## Services

1. The Consultant shall provide the services.
2. The Consultant shall:
   a. act with care;
   b. comply with the policies; and
   c. report monthly.
3. No substitute may be sent.

(i) First note
(ii) Second note
"""


@pytest.fixture(autouse=True)
def proj(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    return tmp_path


def make(proj, md, name="d.docx"):
    msg, err = O.make_document(md, name, _clarity=False, brand="")
    assert not err, msg
    return Document(str(proj / name))


def marks(md):
    b = [x for x in M.read(md)[0] if x.kind == "list"]
    return [[M.sign(i.number, x.mark) for i in x.items] for x in b]


# ---------- clauses -----------------------------------------------------------------------------------------------

def test_lettered_clauses_are_items_of_their_own():
    """"a. act with care; b. comply..." ran on as one line of clause 2."""
    assert marks(CONTRACT) == [["(1)", "(2)"], ["1.", "2.", "3."], ["(i)", "(ii)"]]
    inner = next(x for x in M.read(CONTRACT)[0] if x.kind == "list" and not x.mark).items[1].blocks[1]
    assert [M.sign(i.number, inner.mark) for i in inner.items] == ["a.", "b.", "c."]


@pytest.mark.parametrize("text", ["A. Smith\nB2 Ltd\nLondon", "(1) see the note.\n\nMore text.", "a. alone", "i. e. this\none",
                                  "h. h. munro\nsaki"])
def test_a_line_that_only_looks_like_a_clause_is_text(text):
    assert not marks(text)


def test_letters_and_roman_figures_are_told_apart():
    assert marks("h) x\ni) y\nj) z") == [["h)", "i)", "j)"]] and marks("i) x\nii) y") == [["i)", "ii)"]]


def test_word_and_the_reader_show_the_clauses(proj):
    make(proj, CONTRACT)
    text = O.read_document("d.docx")[0]
    for want in ("(1) Orchard Ltd", "(2) Lena", "1. The Consultant shall provide", "   b. comply with", "3. No substitute", "(ii) Second"):
        assert want in text, text


def test_pdf_shows_the_clauses(proj):
    from pypdf import PdfReader
    msg, err = O.make_pdf(CONTRACT, "d.pdf")
    assert not err, msg
    lines = [" ".join(x.split()) for x in PdfReader(str(proj / "d.pdf")).pages[0].extract_text().splitlines()]
    text = "\n".join(lines)
    assert "a." in text and "(ii)" in text and not any("care;" in x and "comply" in x for x in lines), text


# ---------- what the pictures showed ------------------------------------------------------------------------------

def test_a_raised_figure_after_a_lowered_one_stays_raised(proj):
    d = make(proj, "Water is H<sub>2</sub>O and 10 m<sup>2</sup> is enough.")
    looks = [(r.text, bool(r.font.subscript), bool(r.font.superscript)) for r in d.paragraphs[0].runs if r.text == "2"]
    assert looks == [("2", True, False), ("2", False, True)]


def test_a_blank_column_of_a_form_has_room_to_write(proj):
    d = make(proj, "| | |\n|---|---|\n| **Full name** | |\n| **Department** | |")
    a, b = (c.width.pt for c in d.tables[0].rows[0].cells)
    assert b > 200 and b > a


def test_a_word_of_calibri_fits_its_column():
    """"Medium" lost its last letter to a second line: Calibri's m is wider than Helvetica's."""
    b = next(x for x in M.read("| # | Risk | Effect | What we are doing |\n|---|---|---|---|\n| 1 | " + "Freight costs rise faster than planned " * 2 +
                               "| Medium | " + "Fixed rates agreed with two carriers until June " * 3 + "|")[0] if x.kind == "table")
    widths, size, fits = DW.columns(b, 451)
    assert fits and widths[2] >= 37.8 * size / 11 + 11      # "Medium" in Calibri 11 is 37.8 points wide


def test_a_table_stands_in_line_with_the_text(proj):
    t = make(proj, "| A | B |\n|---|---|\n| x | y |").tables[0]
    assert t._tbl.tblPr.find(qn("w:tblInd")).get(qn("w:w")) == "110"
    assert t.cell(0, 0)._tc.tcPr.find(qn("w:shd")) is not None and t.cell(1, 0)._tc.tcPr.find(qn("w:shd")) is None


def test_arabic_small_print_is_small(proj):
    d = make(proj, "# تقرير الأداء\n\n| المنطقة | المبيعات |\n|---|---|\n| أوروبا | 5 |\n\n*الجدول الأول: المبيعات*")
    runs = [r for r in d.paragraphs[-1].runs if r.text.strip()]
    assert [r._r.rPr.find(qn("w:szCs")).get(qn("w:val")) for r in runs] == ["18"]


LONG = "# Handbook\n\n[TOC]\n\n" + "\n\n".join(f"## Part {n}\n\nSee the note.[^1]\n\n" + "Words that fill the page. " * 160 for n in range(1, 6)) + "\n\n[^1]: A note."


def test_the_contents_list_has_the_right_page_numbers(proj):
    from meshpool_harness import office_runtime
    if not office_runtime.find_soffice():
        pytest.skip("no LibreOffice here")
    msg, err = O.make_document(LONG, "h.docx", _clarity=False, brand="")
    assert not err and "no page numbers" not in msg, msg
    got = [p.text.split("\t") for p in DW.contents_entries(Document(str(proj / "h.docx")))]
    pages = [int(x[1]) for x in got]
    assert [x[0] for x in got] == [f"Part {n}" for n in range(1, 6)] and pages == sorted(pages) and pages[0] == 1 and pages[-1] > 2, got
    O.convert_document("h.docx", "pdf", "h.pdf")
    from pypdf import PdfReader
    text = [p.extract_text() for p in PdfReader(str(proj / "h.pdf")).pages]
    for name, page in got[1:]:
        assert name in text[int(page) - 1], (name, page)


def test_without_libreoffice_the_reply_says_how_to_add_the_numbers(proj, monkeypatch):
    monkeypatch.setattr(O, "_soffice", lambda: None)
    msg, err = O.make_document(LONG, "h.docx", _clarity=False, brand="")
    assert not err and "Update field" in msg


# ---------- reading and editing numbered paragraphs ---------------------------------------------------------------

def test_a_step_quoted_with_the_number_word_draws(proj):
    """read_document shows "b. comply with": that text is not in the file, and the number must not be typed twice."""
    make(proj, CONTRACT)
    msg, err = O.edit_office_file("d.docx", [
        {"op": "replace_text", "find": "b. comply with the policies; and", "replace": "b. follow the policies; and"},
        {"op": "tracked_replace", "find": "3. No substitute may be sent.", "replace": "3. A substitute needs consent."},
        {"op": "insert_after", "find": "b. follow the policies; and", "text": "c. keep a record; and"}], in_place=True)
    assert not err and "Not done" not in msg, msg
    text = O.read_document("d.docx")[0]
    for want in ("   b. follow the policies; and", "   c. keep a record; and", "   d. report monthly.", "3. A substitute needs consent."):
        assert want in text, text


def test_a_figure_is_not_taken_for_a_clause_number(proj):
    d = Document()
    d.add_paragraph("In 2025, 3.9 million people live here.")
    d.save(str(proj / "f.docx"))
    _, err = O.edit_office_file("f.docx", [{"op": "replace_text", "find": "4.2 million people live here", "replace": "x"}], in_place=True)
    assert err


def test_a_new_section_gets_the_level_of_its_neighbours(proj):
    d = Document()
    d.add_heading("Agreement", 0)
    for h in ("1. Scope", "2. Term"):
        d.add_heading(h, 1)
        d.add_paragraph("Text of " + h)
    d.save(str(proj / "s.docx"))
    msg, err = O.edit_office_file("s.docx", [{"op": "insert_after", "find": "Text of 2. Term", "text": "## 3. Renewal\n\nIt renews."}], in_place=True)
    assert not err, msg
    assert next(p for p in Document(str(proj / "s.docx")).paragraphs if p.text == "3. Renewal").style.name == "Heading 1"


def test_the_files_follow_words_schema_order(proj):
    make(proj, CONTRACT + "\n> A quote\n\ntext[^1]\n\n[^1]: Note")
    with zipfile.ZipFile(proj / "d.docx") as z:
        foot = z.read("word/footnotes.xml").decode()
    assert foot.index('<w:sz w:val="18"/><w:vertAlign') > 0


# ---------- PDF forms ---------------------------------------------------------------------------------------------

def test_a_pdf_form_shows_the_arabic_and_the_choice_filled_in(proj):
    """Both were reported as filled in and neither was drawn: the form's font has no Arabic, and the chosen button's
    group still said none."""
    import pypdf
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(proj / "f.pdf"))
    c.drawString(50, 705, "Name")
    c.acroForm.textfield(name="ar", x=100, y=700, width=200, height=22)
    for k, v in enumerate(("post", "email")):
        c.acroForm.radio(name="how", value=v, x=100 + 50 * k, y=600)
    c.save()
    msg, err = O.edit_office_file("f.pdf", [{"op": "fill_form", "fields": {"ar": "\u0633\u0627\u0631\u0629 \u0645\u0646\u0635\u0648\u0631", "how": "email"}}], in_place=True)
    assert not err and "Not done" not in msg, msg
    r = pypdf.PdfReader(str(proj / "f.pdf"))
    assert r.get_fields()["how"]["/V"] == "/email" and r.get_fields()["ar"]["/V"] == "\u0633\u0627\u0631\u0629 \u0645\u0646\u0635\u0648\u0631"
    kids = [a.get_object() for a in r.pages[0]["/Annots"]]
    drawn = kids[0]["/AP"]["/N"]
    assert "/Font" in drawn["/Resources"] and b"Tj" in drawn.get_data()
    assert [k["/AS"] for k in kids[1:]] == ["/Off", "/email"] and "/NeedAppearances" not in r.trailer["/Root"]["/AcroForm"]


@pytest.mark.parametrize("text,want", [("Fill in the leave form for me", True), ("fill out application.pdf with my details", True),
                                       ("Tick the full time box in contract.docx", True), ("املأ النموذج المرفق", True),
                                       ("Complete the analysis of sales", False), ("Fill the budget with formulas in b.xlsx", False)])
def test_a_form_to_fill_brings_the_tool_that_fills_it(text, want):
    from meshpool_harness.office_intent import wants_revisions
    assert wants_revisions(text) is want
