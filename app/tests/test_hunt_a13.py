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


# ---- a share word over bars of percentages ------------------------------------------------------------------------------------------------
def _deck(tmp_path, title, names, series, fmt="0%", on="values", kind="COLUMN_CLUSTERED"):
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = title
    data = CategoryChartData(number_format=fmt if on == "values" else "General")
    data.categories = names
    for n, v in series.items():
        data.add_series(n, v)
    ch = s.shapes.add_chart(getattr(XL_CHART_TYPE, kind), Inches(1), Inches(2), Inches(8), Inches(4), data).chart
    for where in {"labels": ch.plots, "axis": [ch]}.get(on, ()):
        if on == "labels":
            where.has_data_labels = True
        labels = where.data_labels if on == "labels" else where.value_axis.tick_labels
        labels.number_format, labels.number_format_is_linked = fmt, False
    prs.save(tmp_path / "d.pptx")
    from engines.forge.quantifiers import deck_failures
    return [x["message"] for x in deck_failures(str(tmp_path / "d.pptx"))]


SUBJECTS = ["Maths", "English", "Science"]


@pytest.mark.parametrize("title,names,series,more", [
    ("Science averaged two thirds of the marks", SUBJECTS, {"Average": [.66, .61, .669048]}, {}),
    ("Half of the year passed English", SUBJECTS, {"Class": [72, 50, 81]}, {"fmt": '0"%"', "on": "labels"}),
    ("Most of the year passed science", SUBJECTS, {"Class": [.52, .41, .64]}, {"on": "axis"}),
    ("Most of the year passed science", SUBJECTS, {"Class": [.52, None, .64]}, {"on": "labels"}),
    ("Half of Retail was let in 2027", ["2026", "2027"], {"Office": [.7, .8], "Retail": [.4, .5]}, {}),
    ("Retail is most of the business", ["Retail", "SME", "Other"], {"Share": [.6, .3, .1]}, {}),             # right, over parts of a whole
    ("Retail is a third of the business", ["Retail", "SME", "Other"], {"Share": [.333, .333, .333]}, {}),
])
def test_a_right_title_over_percentages_is_left_alone(tmp_path, title, names, series, more):
    assert _deck(tmp_path, title, names, series, **more) == []


@pytest.mark.parametrize("names,series,more,said", [
    (["Retail", "SME", "Other"], {"Share": [.3, .6, .1]}, {}, "30%"),
    (["Retail", "SME", "Other"], {"Share": [.333, .333, .333]}, {}, "33%"),                     # 99.9% by rounding
    (["Retail", "SME", "Other"], {"Share": [33, 33, 33]}, {"fmt": '0"%"', "on": "labels"}, "33%"),
    (["Retail", "SME", "Other"], {"Share": [.3, .6, .1]}, {"kind": "PIE"}, "30%"),
    (["Retail", "SME", "Other"], {"Share": [.3, .6, .1]}, {"kind": "DOUGHNUT"}, "30%"),
    (["2026", "2027"], {"Retail": [.4, .3], "SME": [.6, .7]}, {"kind": "COLUMN_STACKED"}, "30%"),
    (["Retail", "SME", "Other"], {"Sales": [30, 60, 10]}, {"fmt": "#,##0"}, "30%"),             # amounts
    (["Retail", "SME", "Other"], {"Sales": [31, 62, 12]}, {"fmt": "General"}, "30%"),
])
def test_a_wrong_title_over_parts_of_a_whole_or_amounts_is_still_told(tmp_path, names, series, more, said):
    got = _deck(tmp_path, "Retail is most of the business", names, series, **more)
    assert len(got) == 1 and said in got[0]


# ---- a half is rounded as in Excel -----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("v,fmt,excel", [
    (.925, "0%", "93%"), (.575, "0%", "58%"), (62.5, "0", "63"), (1234.5, "#,##0", "1,235"), (2.675, "#,##0.00", "2.68"), (1.005, "0.00", "1.01"),
    (.0625, "0.0%", "6.3%"), (-.925, "0%", "-93%"), (-2.5, "0;(0)", "(3)"), (-.5, "0", "-1"), (.285, "0%", "29%"), (2.255, "0.0#", "2.26"),
    (2500, "#,##0,", "3"), (1250000, '#,##0.0,,"m"', "1.3m"), (2.4999999999999996, "0", "3"), (1234.125, "General", "1,234.13"),
    # no halves: as before
    (.924, "0%", "92%"), (.1 + .2, "0.0", "0.3"), (.285, "0.0%", "28.5%"), (-.4, "0", "0"), (2.25, "0.0#", "2.25"), (.5, "#.##", ".5"), (7, "00000", "00007"),
    (1e-20, "0.00", "0.00"), (1.5e15, "#,##0", "1,500,000,000,000,000"), (-1e300, "0", f"{-1e300:.0f}"), (float("inf"), "0", "inf"), (2499, "0,", "2"),
])
def test_a_half_is_rounded_as_excel_rounds_it(v, fmt, excel):
    from meshpool_harness.ui.previews import _number
    assert _number(v, fmt) == excel


def test_the_model_reads_the_percent_the_sheet_shows(tmp_path):
    from meshpool_harness.xl_notes import shown
    assert shown(.925, "0%") == ("percent", "93%")
