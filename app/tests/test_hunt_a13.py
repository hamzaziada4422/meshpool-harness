"""The standing hunt, round 13, fixer A: a letter with a merge field left open, titles over rates, halves as Excel rounds them, files that were not lost."""
import io

import pytest

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


# ---- a merge field left unfilled ---------------------------------------------------------------------------------------------------
def _field(name: str, shown: str, simple: bool = False) -> str:
    from xml.sax.saxutils import escape, quoteattr
    code = f' MERGEFIELD {name} \\* MERGEFORMAT '
    if simple:
        return f'<w:fldSimple w:instr={quoteattr(code)}><w:r><w:t>{escape(shown)}</w:t></w:r></w:fldSimple>'
    half = len(shown) // 2                                # Word cuts a text into several runs as it likes
    return ('<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve">' + escape(code) + '</w:instrText></w:r>'
            '<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
            + "".join(f'<w:r><w:t xml:space="preserve">{escape(x)}</w:t></w:r>' for x in (shown[:half], shown[half:]))
            + '<w:r><w:fldChar w:fldCharType="end"/></w:r>')


def _letter(path, parent="Mrs Farouk", time="«Time»", mark="«First_Name»", simple=False, more=""):
    import docx
    from docx.oxml import parse_xml
    d = docx.Document()
    d.add_paragraph("Parents evening, Hill School")
    for words, name, shown in (("Dear ", "Parent", parent), ("Your appointment is at ", "Time", time)):
        p = d.add_paragraph(words)
        for e in parse_xml(f"<w:p {W}>{_field(name, shown, simple)}</w:p>"):
            p._p.append(e)
    cell = d.add_table(1, 2).cell(0, 1).paragraphs[0]
    for e in parse_xml(f"<w:p {W}>{_field('\"First Name\"', mark, simple)}{more}</w:p>"):
        cell._p.append(e)
    d.add_paragraph("We look forward to seeing you there.")
    d.save(path)
    return path


ASK = "fill this in for mrs farouk, daughter layla farouk"


@pytest.mark.parametrize("simple", [False, True])
@pytest.mark.parametrize("ask", [ASK, "Fill in this letter for mrs farouk", "fill in the form for mrs farouk"])
def test_a_merge_field_left_open_beside_filled_ones_is_named(tmp_path, ask, simple):
    from engines.review import asked_for as A
    got = A.check(_letter(tmp_path / "l.docx", simple=simple), ask)
    assert [x["rule"] for x in got] == ["asked:placeholder"] and got[0]["n"] == 2
    assert "'«Time»' and '«First_Name»'" in got[0]["message"] and "Farouk" not in got[0]["message"]


STEERS = ('<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText> IF </w:instrText></w:r>' + _field("Sex", "«Sex»")
          + '<w:r><w:instrText> = "F" "daughter" "son" </w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>daughter</w:t></w:r>'
          '<w:r><w:fldChar w:fldCharType="end"/></w:r>')


@pytest.mark.parametrize("ask,fields", [
    (ASK, {"parent": "«Parent»"}),                                                      # a template with a sentence changed: every field stands
    (ASK, {"time": "5:10 pm", "mark": "Layla"}), (ASK, {"time": "", "mark": "Layla"}),         # all filled, one of them with nothing
    (ASK, {"time": "«Le Petit Prince»", "mark": "Layla"}),                              # French quotation marks
    (ASK, {"time": "5:10 pm", "mark": "Layla", "more": STEERS}),                       # a field nobody sees: it only chooses a word
    ("make a template of this letter, with the teacher's name in it", {}), ("get this ready for a mail merge", {}),
])
def test_a_letter_that_is_filled_or_meant_to_stay_open_is_left_alone(tmp_path, ask, fields):
    from engines.review import asked_for as A
    assert A.check(_letter(tmp_path / "l.docx", **fields), ask) == []


@pytest.mark.parametrize("was,told", [
    ({"parent": "«Parent»"}, True), ({}, False), ({"parent": "«Parent»", "time": "5 pm"}, False), (None, False)])
def test_the_persons_own_letter_filled_in_where_it_stands(tmp_path, was, told):
    """Filled in this chat: told. Half filled when it came (only a sentence was changed), or nothing known of before: not."""
    from meshpool_harness import office_finish as OF
    _letter(tmp_path / "letter.docx")
    old = io.BytesIO()
    if was is not None:
        _letter(old, **was)
    got = OF.check_file(tmp_path, "letter.docx", light=True, request=ASK, there=True, was=lambda p: old.getvalue() if was is not None else None)
    assert not got["error"] and [x["rule"] for x in got["fails"]] == (["asked:placeholder"] if told else [])
