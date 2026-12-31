"""The tables of documents hold what is printed (code review, 31 Dec 2026: 450 with note 1 became 4501, cells inside a form's controls were skipped and
their neighbours slid under the wrong year, a merged amount was counted twice, and 1.250 became one and a quarter).

Doors: tables.extract(files) and tables.to_excel(found, path)."""
import subprocess

import pytest
from openpyxl import load_workbook

import build_desk as D
from engines.forge.common import find_soffice
from engines.research import tables as T

needs_office = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
ROWS = [["Shop", "2025", "2024"], ["Maadi", "450", "410"], ["Zamalek", "620", "600"], ["Giza", "380", "300"]]
TITLE = "Revenue by shop in the two years (EGP thousand)"
PROSE = "The company runs four shops in Cairo and Giza and its rents stayed flat over the year, says the report."


def _sheet(tmp_path, found, n=1):
    wb = load_workbook(T.to_excel(found, str(tmp_path / "T.xlsx")))
    ws = wb.worksheets[n]
    return [[c.value for c in r] for r in ws.iter_rows(min_row=5) if any(c.value is not None for c in r)], ws, wb


def _raised_pdf(path, size=9, small=5.5, rise=3.0, mark="1", before=False):
    from reportlab.pdfgen import canvas
    c, y = canvas.Canvas(str(path)), 800
    c.setFont("Helvetica", 12)
    for _ in range(3):
        c.drawString(50, y, PROSE[:90])
        y -= 16
    y -= 40
    c.setFont("Helvetica", size)
    c.drawString(50, y, TITLE)
    for row in ROWS:
        y -= 18
        c.setFont("Helvetica", size)
        c.drawString(50, y, row[0])
        c.drawRightString(300, y, row[1])
        c.drawRightString(400, y, row[2])
        if row[0] == "Maadi":
            c.setFont("Helvetica", small)
            left = 300 - c.stringWidth("450", "Helvetica", size)
            c.drawRightString(left - 0.2, y + rise, mark) if before else c.drawString(300.2, y + rise, mark)
    c.save()


def _raised_word(path, style=None, mark="1", at="450"):
    from docx import Document
    d = Document()
    d.add_paragraph(TITLE)
    t = d.add_table(rows=4, cols=3, style=style)
    for i, row in enumerate(ROWS):
        for k, v in enumerate(row):
            t.cell(i, k).paragraphs[0].add_run(v)
            if v == at:
                t.cell(i, k).paragraphs[0].add_run(mark).font.superscript = True
    for _ in range(2):
        d.add_paragraph(PROSE)
    d.save(path)


def _as_pdf(path):
    subprocess.run([find_soffice(), f"-env:UserInstallation={(path.parent / 'lo').as_uri()}", "--headless", "--convert-to", "pdf", "--outdir", str(path.parent), str(path)], check=True, capture_output=True, timeout=120)
    return path.with_suffix(".pdf")


# --------------------------------------------------------------------------------------------------------------- raised note marks
@pytest.mark.parametrize("kw", [dict(rise=r) for r in (2.4, 3.0, 3.6)] + [dict(size=10, small=6, rise=3.5), dict(mark="12"), dict(mark="1,2"), dict(mark="(1)"), dict(before=True)],
                         ids=["low", "middle", "high", "bigger", "note 12", "two notes", "in brackets", "before it"])
def test_a_raised_note_mark_in_a_pdf_is_no_part_of_the_figure(kw, tmp_path):
    _raised_pdf(tmp_path / "a.pdf", **kw)
    found = T.extract([tmp_path / "a.pdf"])
    assert [(t.title, t.unit, t.rows) for t in found.tables] == [(TITLE, "EGP thousand", ROWS)] and found.asked == [], [t.rows for t in found.tables]
    rows, ws, _ = _sheet(tmp_path, found)
    assert rows[1] == ["Maadi", 450, 410] and kw.get("mark", "1").strip("()") in ws["B6"].comment.text


@pytest.mark.parametrize("at", ["450", "2025"])
def test_a_raised_note_mark_in_word_is_no_part_of_the_figure(at, tmp_path):
    _raised_word(tmp_path / "a.docx", at=at)
    assert _sheet(tmp_path, T.extract([tmp_path / "a.docx"]))[0] == [["Shop", 2025, 2024], ["Maadi", 450, 410], ["Zamalek", 620, 600], ["Giza", 380, 300]]


@needs_office
@pytest.mark.parametrize("style", [None, "Table Grid"], ids=["no lines", "ruled"])
@pytest.mark.parametrize("mark", ["1", "a", ""])
def test_a_table_with_a_note_mark_keeps_its_heading_title_and_unit(style, mark, tmp_path):
    _raised_word(tmp_path / "a.docx", style, mark)
    found = T.extract([_as_pdf(tmp_path / "a.docx")])
    assert [(t.title, t.unit, t.heads, len(t.rows)) for t in found.tables] == [(TITLE, "EGP thousand", 1, 4)], [t.rows for t in found.tables]
    assert _sheet(tmp_path, found)[0][1] == ["Maadi", 450 if mark != "a" else "450a", 410]


def test_a_raised_note_mark_on_a_slide_is_no_part_of_the_figure(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches
    p = Presentation()
    t = p.slides.add_slide(p.slide_layouts[5]).shapes.add_table(4, 3, Inches(1), Inches(2), Inches(6), Inches(2)).table
    for i, row in enumerate(ROWS):
        for k, v in enumerate(row):
            t.cell(i, k).text = v
    r = t.cell(1, 1).text_frame.paragraphs[0].add_run()
    r.text = "1"
    r.font._element.set("baseline", "30000")
    p.save(tmp_path / "a.pptx")
    assert T.extract([tmp_path / "a.pptx"]).tables[0].rows == ROWS


def test_a_raised_two_of_square_metres_stays_with_its_letter(tmp_path):
    D.word(tmp_path / "a.docx", "Areas", [["Shop", "Area", "Rent"], ["Maadi", "450 m²", "10³"], ["Giza", "380 m²", "20"], ["Tanta¹", "90 m²", "30"]])
    rows = _sheet(tmp_path, T.extract([tmp_path / "a.docx"]))[0]
    assert rows[1][:2] == ["Maadi", "450 m²"] and rows[3][0] == "Tanta¹"


# ------------------------------------------------------------------------------------------------ the cells of a Word table
def _word_table(rows):
    from docx import Document
    d = Document()
    d.add_paragraph("Sales (EGP)")
    t = d.add_table(rows=len(rows), cols=len(rows[0]))
    for r, row in enumerate(rows):
        for k, v in enumerate(row):
            t.cell(r, k).text = v
    return d, t


def _control(el):
    """A content control round this element, as a form has it."""
    from docx.oxml import OxmlElement
    s, inner = OxmlElement("w:sdt"), OxmlElement("w:sdtContent")
    el.getparent().replace(el, s)
    s.append(inner)
    inner.append(el)


SALES = [["Shop", "2024", "2025"], ["Maadi", "100", "200"], ["Giza", "300", "400"], ["Total", "400", "600"]]


@pytest.mark.parametrize("where", ["a cell", "a row", "the words of a cell", "a cell in a row", "the whole table"])
def test_what_stands_in_a_content_control_is_read(where, tmp_path):
    d, t = _word_table(SALES)
    if where in ("a cell", "a cell in a row"):
        _control(t.rows[1].cells[1]._tc)
    if where in ("a row", "a cell in a row"):
        _control(t.rows[1]._tr if where == "a cell in a row" else t.rows[2]._tr)
    if where == "the words of a cell":
        _control(t.cell(1, 1).paragraphs[0]._p)
    if where == "the whole table":
        _control(t._tbl)
    d.save(tmp_path / "a.docx")
    found = T.extract([tmp_path / "a.docx"])
    assert [x.rows for x in found.tables] == [SALES] and found.asked == [], [x.rows for x in found.tables]


def test_a_row_that_starts_further_in_keeps_its_columns(tmp_path):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    d, t = _word_table([["Shop", "2024", "2025"], ["Maadi", "100", "200"], ["", "300", "400"]])
    tr = t.rows[2]._tr
    tr.remove(tr.findall(qn("w:tc"))[0])
    g = OxmlElement("w:gridBefore")
    g.set(qn("w:val"), "1")
    tr.get_or_add_trPr().append(g)
    d.save(tmp_path / "a.docx")
    assert T.extract([tmp_path / "a.docx"]).tables[0].rows[2] == ["", "300", "400"]


def _merged(tmp_path, kind, rows, r, a, b, text):
    if kind == "word":
        d, t = _word_table(rows)
    else:
        from pptx import Presentation
        from pptx.util import Inches
        d = Presentation()
        t = d.slides.add_slide(d.slide_layouts[5]).shapes.add_table(len(rows), len(rows[0]), Inches(1), Inches(2), Inches(6), Inches(2)).table
        for i, row in enumerate(rows):
            for k, v in enumerate(row):
                t.cell(i, k).text = v
    for k in range(a, b + 1):
        t.cell(r, k).text = ""
    t.cell(r, a).merge(t.cell(r, b))
    t.cell(r, a).text = text
    p = tmp_path / ("a.docx" if kind == "word" else "a.pptx")
    d.save(p)
    return T.extract([p])


@pytest.mark.parametrize("kind", ["word", "slide"])
def test_a_merged_amount_is_counted_once_and_asked_about(kind, tmp_path):
    found = _merged(tmp_path, kind, SALES[:3], 2, 1, 2, "700")
    assert found.tables[0].rows[2] == ["Giza", "700", ""] and len(found.asked) == 1 and "700" in found.asked[0] and "2024" in found.asked[0] and "2025" in found.asked[0], found.asked
    _, _, wb = _sheet(tmp_path, found)
    assert "700" in wb["Contents"]["G2"].value


@pytest.mark.parametrize("kind", ["word", "slide"])
def test_a_merged_heading_stands_over_each_of_its_columns(kind, tmp_path):
    found = _merged(tmp_path, kind, [["Shop", "", ""], ["", "Rent", "Fees"], ["Maadi", "100", "200"], ["Giza", "300", "400"]], 0, 1, 2, "2025")
    assert found.tables[0].rows[0] == ["Shop", "2025", "2025"] and found.asked == [], found.tables[0].rows


def test_a_merged_line_of_words_is_no_question(tmp_path):
    found = _merged(tmp_path, "word", SALES, 2, 0, 2, "Shops in the south")
    assert found.tables[0].rows[2] == ["Shops in the south", "", ""] and found.asked == []
