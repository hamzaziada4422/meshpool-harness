"""Live test, 27 Dec 2026: "summarise this case in one Arabic page in Word". The script marked its paragraphs right-to-left and
aligned the title and the headings "right", which Word reads as the left edge; check_document said "Nothing to put right"."""
import docx
from docx.enum.text import WD_ALIGN_PARAGRAPH as AL
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt

from engines.forge.tools import check_document


def _line(d, text, align=None, bidi=True, right=0, left=0, hanging=0):
    p = d.add_paragraph(text)
    if bidi:
        p._p.get_or_add_pPr().append(OxmlElement("w:bidi"))
    if right or left or hanging:
        p.paragraph_format.left_indent, p.paragraph_format.right_indent = Pt(left), Pt(right)
        p.paragraph_format.first_line_indent = Pt(-hanging)
    if align is not None:
        p.alignment = align
    return p


def test_headings_on_the_wrong_side_are_named(tmp_path):
    d = docx.Document()
    _line(d, "ملخص عرض الشراء", AL.RIGHT)
    _line(d, "قيمة العرض للمؤسس", AL.RIGHT)
    _line(d, "• حماية الذمم المدينة", AL.JUSTIFY, right=9, hanging=9)
    d.save(tmp_path / "a.docx")
    said, bad = check_document(str(tmp_path / "a.docx"))
    assert not bad and "opens and reads correctly" in said and "Nothing to put right" not in said
    assert "2 right-to-left lines" in said and "ملخص عرض الشراء" in said and "1 right-to-left line " in said and "outside the margin" in said


def test_a_style_counts_and_a_page_that_is_right_has_nothing_said(tmp_path):
    d = docx.Document()
    _line(d, "ملخص عرض الشراء")
    _line(d, "• حماية الذمم المدينة", AL.JUSTIFY, left=9, hanging=9)
    _line(d, "قيمة العرض", AL.CENTER)
    _line(d, "Cairo, 27 December", AL.RIGHT, bidi=False)
    d.save(tmp_path / "ok.docx")
    assert "Nothing to put right" in check_document(str(tmp_path / "ok.docx"))[0]
    st = d.styles.add_style("Arabic heading", 1)
    st.element.get_or_add_pPr().append(OxmlElement("w:bidi"))
    st.paragraph_format.alignment = AL.RIGHT
    d.add_paragraph("القرار والشروط", style=st)
    d.save(tmp_path / "st.docx")
    assert "1 right-to-left line " in check_document(str(tmp_path / "st.docx"))[0]
    assert d.paragraphs[0]._p.pPr.find(qn("w:jc")) is None
