"""A paragraph replace_text puts into Arabic reads from the right, as insert_after writes it. Round 14 of the hunt."""
import docx
import pytest
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from meshpool_harness.agent import office_mcp_server as O

EN = ["11 January 2027", "Dear Mrs Farouk,", "Your son sat the maths test. He got 20 of 40 points.", "Mona Farouk", "Please call us.", "12/01/2027"]
AR = ["11 يناير 2027", "السيدة فاروق المحترمة،", "أدى ابنك اختبار الرياضيات. حصل على 20 من 40 نقطة.", "منى فاروق", "يرجى الاتصال بنا.", "12/01/2027"]


def _right(p) -> bool:
    el = p._p.find(f"{qn('w:pPr')}/{qn('w:bidi')}")
    return el is not None and el.get(qn("w:val")) != "0"


def _run(tmp_path, lines, *steps, arabic=False, style=False):
    d = docx.Document()
    if style:
        d.styles["Normal"].element.get_or_add_pPr().append(OxmlElement("w:bidi"))
    for t in lines:
        p = d.add_paragraph(t)
        if arabic:
            from engines.forge import docstyle
            docstyle.rtl_paragraph(p)
    d.save(tmp_path / "Letter.docx")
    said, bad = O.edit_office_file(path=str(tmp_path / "Letter.docx"), operations=[{"op": "replace_text", "find": a, "replace": b} for a, b in steps], in_place=True)
    assert not bad, said
    return docx.Document(tmp_path / "Letter.docx").paragraphs


def test_a_letter_put_into_arabic_reads_from_the_right(tmp_path):
    ps = _run(tmp_path, EN, *zip(EN[:5], AR))
    assert [p.text for p in ps] == AR and [_right(p) for p in ps] == [True] * 5 + [False]      # the date of figures alone stays
    assert all(r.font.rtl for p in ps[:5] for r in p.runs)


@pytest.mark.parametrize("style", [False, True])
def test_and_one_put_into_english_from_the_left(tmp_path, style):
    ps = _run(tmp_path, AR, *zip(AR[:5], EN), arabic=True, style=style)
    assert [p.text for p in ps] == EN and [_right(p) for p in ps] == [False] * 5 + [True]
    assert not any(r.font.rtl for p in ps[:5] for r in p.runs)
    assert not style or all(p._p.pPr.find(qn("w:bidi")).get(qn("w:val")) == "0" for p in ps[:5])


def test_a_paragraph_put_over_sentence_by_sentence(tmp_path):
    a, b = (x[2].split(". ") for x in (EN, AR))
    assert _right(_run(tmp_path, EN, (a[0], b[0]), (a[1], b[1]))[2])
    assert not _right(_run(tmp_path, EN, (a[0], b[0]))[2])


@pytest.mark.parametrize("old, new", [
    ("Mona Farouk", "منى فاروق"), ("Mrs Farouk", "السيدة فاروق المحترمة"), ("11 January 2027", "12/01/2027"), ("20 of 40", "٢٠ / ٤٠"), ("Mona Farouk", "Mona Hassan"), ("son", "ابن")])
def test_some_arabic_words_a_name_or_figures_change_nothing(tmp_path, old, new):
    assert not any(map(_right, _run(tmp_path, EN, (old, new))))


@pytest.mark.parametrize("old, new", [("منى فاروق", "Hartley Ltd"), ("منى فاروق", "2027"), ("الرياضيات", "Maths"), ("11 يناير 2027", "11/01/2027"), ("يرجى الاتصال بنا.", "يرجى الاتصال بشركة Hartley.")])
def test_nor_do_english_words_in_an_arabic_letter(tmp_path, old, new):
    assert all(map(_right, _run(tmp_path, AR, (old, new), arabic=True)))


def test_what_is_written_after_it_takes_its_own_direction(tmp_path):
    d = docx.Document()
    d.add_paragraph("Please call us.").alignment = 2
    d.add_table(1, 1).cell(0, 0).text = "The price is fixed."
    d.sections[0].header.paragraphs[0].text = "A letter from the school"
    d.save(tmp_path / "L.docx")
    O.edit_office_file(path=str(tmp_path / "L.docx"), in_place=True, operations=[
        {"op": "replace_text", "find": "Please call us.", "replace": AR[4]}, {"op": "insert_after", "find": AR[4], "text": "Kind regards from all of us"},
        {"op": "replace_text", "find": "The price is fixed.", "replace": "السعر ثابت حتى نهاية الشهر."}, {"op": "replace_text", "find": "A letter from the school", "replace": "رسالة من إدارة المدرسة إليكم"}])
    d = docx.Document(tmp_path / "L.docx")
    assert _right(d.paragraphs[0]) and d.paragraphs[0].alignment is None
    assert d.paragraphs[1].text == "Kind regards from all of us" and not _right(d.paragraphs[1])
    assert _right(d.tables[0].cell(0, 0).paragraphs[0]) and _right(d.sections[0].header.paragraphs[0])
