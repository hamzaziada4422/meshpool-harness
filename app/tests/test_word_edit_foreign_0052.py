"""Changing a Word file somebody else made. Tried on five real files (a lease with content controls, a university
report template, a syllabus with an empty schedule table, a registration form, meeting notes): text inside a content
control or a field was "not found", a straight ' or a normal space did not match the curly ' or the hard space Word
typed, and there was no way to fill a table cell, add a row, add or remove a paragraph, tick a box or fill a PDF form.
Tables, rows and columns count from 1, as a person counts them. No model calls."""
from __future__ import annotations

from pathlib import Path

import pytest
from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import qn
from docx.shared import Pt

from meshpool_harness.agent import office_mcp_server as O

NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
      'xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml"')


@pytest.fixture(autouse=True)
def proj(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    return tmp_path


def r(text):
    return f'<w:r {NS}><w:t xml:space="preserve">{text}</w:t></w:r>'


HOLDERS = {
    "a content control": lambda t: f'<w:sdt {NS}><w:sdtPr><w:text/></w:sdtPr><w:sdtContent>{r(t)}</w:sdtContent></w:sdt>',
    "a field": lambda t: f'<w:fldSimple {NS} w:instr=" DOCPROPERTY Ref ">{r(t)}</w:fldSimple>',
    "an earlier insertion": lambda t: f'<w:ins {NS} w:id="7" w:author="Ann" w:date="2026-01-01T00:00:00Z">{r(t)}</w:ins>',
    "a smart tag": lambda t: f'<w:smartTag {NS} w:element="place">{r(t)}</w:smartTag>',
}


def held(proj, holder, name="a.docx"):
    d = Document()
    p = d.add_paragraph("The landlord is ")
    p._p.append(parse_xml(HOLDERS[holder]("Acme Holdings")))
    p.add_run(" of Bath.")
    d.save(str(proj / name))


def edit(name, *ops):
    msg, err = O.edit_office_file(name, list(ops), in_place=True)
    assert not err and "Not done" not in msg, msg
    return msg


def seen(proj, name):
    """Each paragraph's text as Word shows it, deleted text left out."""
    return ["".join("\n" if e.tag == qn("w:br") else (e.text or "") for e in p.iter(qn("w:t"), qn("w:br")))
            for p in Document(str(proj / name)).element.body.iter(qn("w:p"))]


# ---------- text that is there is found ---------------------------------------------------------------------------

@pytest.mark.parametrize("holder", list(HOLDERS))
def test_replace_finds_text_in(proj, holder):
    held(proj, holder)
    edit("a.docx", {"op": "replace_text", "find": "Acme Holdings", "replace": "Beta Homes"})
    assert seen(proj, "a.docx") == ["The landlord is Beta Homes of Bath."]


@pytest.mark.parametrize("holder", list(HOLDERS))
def test_replace_finds_text_that_runs_into(proj, holder):
    held(proj, holder)
    edit("a.docx", {"op": "replace_text", "find": "landlord is Acme Holdings of", "replace": "landlord is Beta Homes of"})
    assert seen(proj, "a.docx") == ["The landlord is Beta Homes of Bath."]


@pytest.mark.parametrize("holder", ["a content control", "an earlier insertion", "a smart tag"])
def test_tracked_replace_finds_text_in(proj, holder):
    held(proj, holder)
    edit("a.docx", {"op": "tracked_replace", "find": "Acme Holdings", "replace": "Beta Homes"})
    assert seen(proj, "a.docx") == ["The landlord is Beta Homes of Bath."]
    assert "Acme Holdings" in "".join(e.text or "" for e in Document(str(proj / "a.docx")).element.iter(qn("w:delText")))


@pytest.mark.parametrize("holder", list(HOLDERS))
def test_comment_anchors_on_text_in(proj, holder):
    held(proj, holder)
    edit("a.docx", {"op": "add_comment", "find": "Acme Holdings", "text": "Check the name"})
    assert [c.text for c in Document(str(proj / "a.docx")).comments] == ["Check the name"]


TYPED = [("the Landlord\u2019s fee", "the Landlord's fee"), ("the \u201cLandlord\u201d", 'the "Landlord"'),
         ("USD\u00a05,000 by 1\u00a0March", "USD 5,000 by 1 March"), ("pages 4\u20137", "pages 4-7"),
         ("USD  5,000", "USD 5,000"), ("don't", "don\u2019t")]


@pytest.mark.parametrize("op", ["replace_text", "tracked_replace"])
@pytest.mark.parametrize("there,asked", TYPED)
def test_quotes_spaces_and_dashes_match_as_a_reader_sees_them(proj, op, there, asked):
    d = Document()
    d.add_paragraph(f"See {there} here.")
    d.save(str(proj / "q.docx"))
    edit("q.docx", {"op": op, "find": asked, "replace": "NEW"})
    assert seen(proj, "q.docx") == ["See NEW here."]


def test_an_exact_match_wins_over_a_look_alike(proj):
    d = Document()
    d.add_paragraph("A \u2018x\u2019 and 'x'.")
    d.save(str(proj / "e.docx"))
    edit("e.docx", {"op": "replace_text", "find": "'x'", "replace": "Y"})
    assert seen(proj, "e.docx") == ["A \u2018x\u2019 and Y."]


SYLLABUS = Path(__file__).resolve().parents[2] / "testkit/bench3/public/data/officebench/1-15/testbed/data"


@pytest.mark.skipif(not (SYLLABUS / "project_report.docx").exists(), reason="the bench files are not in this checkout")
def test_a_real_report_template_can_be_filled(proj):
    """70 of the 79 pieces of text in this Word template sit in content controls: no edit of it worked."""
    (proj / "t.docx").write_bytes((SYLLABUS / "project_report.docx").read_bytes())
    edit("t.docx", {"op": "replace_text", "find": "Paper Title: Up to 12 Words or Two Lines", "replace": "Water in the Nile Delta"},
         {"op": "replace_text", "find": "Author First M Last", "replace": "Sara Mansour"})
    got = seen(proj, "t.docx")
    assert "Water in the Nile Delta" in got and "Sara Mansour" in got


# ---------- paragraphs --------------------------------------------------------------------------------------------

def report(proj):
    d = Document()
    d.add_heading("Q3 report", 1)
    d.add_heading("Summary", 2)
    p = d.add_paragraph()
    p.add_run("Sales rose 4%.").font.size = Pt(14)
    d.add_paragraph("Late point.", style="List Bullet")
    d.add_heading("Risks", 2)
    d.add_paragraph("Supplier delay.")
    d.add_paragraph("Old paragraph.")
    t = d.add_table(2, 3)
    t.style = "Table Grid"
    for ri, row in enumerate([["Region", "Sales", "Growth"], ["North", "10", "4%"]]):
        for ci, v in enumerate(row):
            t.cell(ri, ci).text = v
    t.cell(1, 0).paragraphs[0].runs[0].bold = True
    d.add_paragraph("End.")
    d.save(str(proj / "q3.docx"))


def body(proj, name="q3.docx"):
    return [(p.style.name, p.text) for p in Document(str(proj / name)).paragraphs]


def test_a_paragraph_is_added_after_another_and_looks_like_it(proj):
    report(proj)
    edit("q3.docx", {"op": "insert_after", "find": "Sales rose 4%.", "text": "Costs fell 2%."})
    ps = Document(str(proj / "q3.docx")).paragraphs
    assert [p.text for p in ps[2:4]] == ["Sales rose 4%.", "Costs fell 2%."]
    assert ps[3].style.name == "Normal" and ps[3].runs[0].font.size == Pt(14)


def test_a_paragraph_after_a_heading_is_body_text(proj):
    report(proj)
    edit("q3.docx", {"op": "insert_after", "find": "Risks", "text": "One new risk."})
    b = body(proj)
    assert b[b.index(("Heading 2", "Risks")) + 1] == ("Normal", "One new risk.")


def test_a_paragraph_is_added_before_another(proj):
    report(proj)
    edit("q3.docx", {"op": "insert_before", "find": "Supplier delay.", "text": "First risk."})
    assert [t for _, t in body(proj)][5:7] == ["First risk.", "Supplier delay."]


@pytest.mark.parametrize("op", [{"op": "insert_after", "find": "Supplier delay."}, {"op": "append_paragraph"}])
def test_added_text_is_formatted_not_printed_with_its_marks(proj, op):
    report(proj)
    edit("q3.docx", {**op, "text": "## Next steps\n\n- **Call** the bank\n- Sign"})
    b = body(proj)
    i = b.index(("Heading 2", "Next steps"))
    assert b[i + 1:i + 3] == [("List Bullet", "Call the bank"), ("List Bullet", "Sign")]


def test_a_tracked_new_line_is_a_new_paragraph(proj):
    """"\\nCosts fell" went into the same run: Word showed "Sales rose 4%. Costs fell" on one line."""
    report(proj)
    edit("q3.docx", {"op": "tracked_insert_after", "find": "Supplier delay.", "text": "\nPort strike."})
    assert "Port strike." in seen(proj, "q3.docx")
    assert "Supplier delay." in seen(proj, "q3.docx")
    assert "<w:ins " in Document(str(proj / "q3.docx")).element.xml


def test_a_paragraph_is_removed_whole(proj):
    report(proj)
    n = len(body(proj))
    edit("q3.docx", {"op": "delete_paragraph", "find": "Old paragraph."})
    assert len(body(proj)) == n - 1 and ("Normal", "") not in body(proj)


def test_replacing_a_whole_paragraph_with_nothing_leaves_no_empty_bullet(proj):
    report(proj)
    edit("q3.docx", {"op": "replace_text", "find": "Late point.", "replace": ""})
    assert ("List Bullet", "") not in body(proj)


def test_words_are_formatted_alone(proj):
    report(proj)
    edit("q3.docx", {"op": "format_text", "find": "rose", "bold": True, "color": "#C00000"})
    p = Document(str(proj / "q3.docx")).paragraphs[2]
    assert [(x.text, bool(x.bold)) for x in p.runs] == [("Sales ", False), ("rose", True), (" 4%.", False)]
    assert str(p.runs[1].font.color.rgb) == "C00000" and p.runs[1].font.size == Pt(14)


def test_an_added_arabic_paragraph_reads_from_the_right(proj):
    d = Document()
    d.add_paragraph("العقد بين الشركتين.")
    d.save(str(proj / "ar.docx"))
    edit("ar.docx", {"op": "append_paragraph", "text": "يبدأ العقد في يناير."})
    assert Document(str(proj / "ar.docx")).paragraphs[-1]._p.find(f".//{qn('w:bidi')}") is not None


def test_a_picture_is_added_after_a_paragraph(proj):
    from PIL import Image
    Image.new("RGB", (400, 200), "#14304F").save(proj / "p.png")
    report(proj)
    edit("q3.docx", {"op": "add_picture", "path": "p.png", "find": "Supplier delay."})
    ps = Document(str(proj / "q3.docx")).paragraphs
    i = next(i for i, p in enumerate(ps) if p.text == "Supplier delay.")
    assert ps[i + 1]._p.find(f".//{qn('w:drawing')}") is not None


# ---------- tables ------------------------------------------------------------------------------------------------

def rows(proj, name="q3.docx"):
    return [[c.text for c in x.cells] for x in Document(str(proj / name)).tables[0].rows]


def test_an_empty_table_cell_is_filled(proj):
    d = Document()
    t = d.add_table(2, 2)
    t.cell(0, 0).text, t.cell(1, 0).text = "Company name", "Tax number"
    d.save(str(proj / "f.docx"))
    edit("f.docx", {"op": "set_table_cell", "table": 1, "row": 2, "column": 2, "text": "312-554-901"})
    assert rows(proj, "f.docx") == [["Company name", ""], ["Tax number", "312-554-901"]]


def test_a_filled_cell_keeps_its_look(proj):
    report(proj)
    edit("q3.docx", {"op": "set_table_cell", "table": 1, "row": 2, "column": 1, "text": "South"})
    c = Document(str(proj / "q3.docx")).tables[0].cell(1, 0)
    assert c.text == "South" and c.paragraphs[0].runs[0].bold


def test_a_cell_that_is_not_there_is_said(proj):
    report(proj)
    msg, err = O.edit_office_file("q3.docx", [{"op": "set_table_cell", "table": 1, "row": 9, "column": 1, "text": "x"}], in_place=True)
    assert err and "2 rows" in msg, msg


def test_a_row_is_added_at_the_end_of_a_table(proj):
    report(proj)
    edit("q3.docx", {"op": "add_row", "table": 1, "values": ["South", "12", "7%"]})
    assert rows(proj) == [["Region", "Sales", "Growth"], ["North", "10", "4%"], ["South", "12", "7%"]]


def test_a_row_is_removed(proj):
    report(proj)
    edit("q3.docx", {"op": "delete_rows", "table": 1, "row": 2})
    assert rows(proj) == [["Region", "Sales", "Growth"]]


# ---------- forms -------------------------------------------------------------------------------------------------

BOX = (f'<w:sdt {NS}><w:sdtPr><w14:checkbox><w14:checked w14:val="0"/><w14:checkedState w14:val="2612"/>'
       '<w14:uncheckedState w14:val="2610"/></w14:checkbox></w:sdtPr><w:sdtContent><w:r><w:t>\u2610</w:t></w:r>'
       '</w:sdtContent></w:sdt>')


def test_a_tick_box_is_ticked(proj):
    """The box's own state changes with its sign, else Word shows it empty again at the next click."""
    d = Document()
    for label in (" Full time", " Part time"):
        p = d.add_paragraph()
        p._p.append(parse_xml(BOX))
        p.add_run(label)
    d.save(str(proj / "b.docx"))
    edit("b.docx", {"op": "check_box", "find": "Part time"})
    assert seen(proj, "b.docx") == ["\u2610 Full time", "\u2612 Part time"]
    val = "{http://schemas.microsoft.com/office/word/2010/wordml}val"
    assert [e.get(val) for e in Document(str(proj / "b.docx")).element.iter(val.replace("}val", "}checked"))] == ["0", "1"]


def pdf_form(proj):
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(proj / "form.pdf"))
    c.drawString(50, 800, "Name")
    c.acroForm.textfield(name="name", x=100, y=790, width=200, height=20)
    c.acroForm.checkbox(name="agree", x=100, y=740)
    c.save()


def test_a_pdf_form_is_filled(proj):
    import pypdf
    pdf_form(proj)
    edit("form.pdf", {"op": "fill_form", "fields": {"name": "Sara Mansour", "agree": True}})
    f = pypdf.PdfReader(str(proj / "form.pdf")).get_fields()
    assert f["name"]["/V"] == "Sara Mansour" and f["agree"]["/V"] not in ("/Off", None)


def test_a_wrong_field_name_lists_the_forms_fields(proj):
    pdf_form(proj)
    msg, err = O.edit_office_file("form.pdf", [{"op": "fill_form", "fields": {"surname": "x"}}], in_place=True)
    assert err and "name" in msg and "agree" in msg, msg


# ---------- the tool says what it can do --------------------------------------------------------------------------

def test_the_tool_names_its_word_steps():
    d = O.TOOLS["edit_office_file"][1]
    missing = [op for op in ("append_paragraph", "insert_after", "delete_paragraph", "format_text", "set_table_cell", "add_row",
                             "check_box", "fill_form") if op not in d]
    assert not missing, missing
