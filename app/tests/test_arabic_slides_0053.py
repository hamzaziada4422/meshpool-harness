"""24 December 2026: the first Arabic deck a real model made. "Next step | What it involves" stood in English over an Arabic
table, "Source:" floated in the middle of the page, the row numbers lay on the edge of their boxes, and a table kept its first
column on the left, where an Arabic reader finishes."""
import pytest
from pptx import Presentation

from engines.forge import render as R

SRC = {"text": "Site shortlist.csv"}


def _slide(tmp_path, slide):
    out = tmp_path / "d.pptx"
    rep = R.render([slide], str(out))
    assert not rep["errors"], rep["errors"]
    return Presentation(out).slides[0]


@pytest.fixture
def steps(tmp_path):
    return _slide(tmp_path, {"archetype": "closing", "title": "الخطوات التالية | اعتمدوا المواقع الثلاثة قبل أكتوبر", "source": SRC, "steps": [
        {"action": "ابدأوا تنفيذ المواقع الثلاثة", "detail": "ثلاثة مواقع باتفاق إيجار موقع", "owner": "فريق التوسع", "timing": "يونيو 2027"},
        {"action": "أغلقوا مفاوضات الموقع الرابع", "detail": "أعلى كثافة بين المواقع غير المغلقة", "owner": "الشؤون القانونية", "timing": "أكتوبر 2027"},
        {"action": "أخرجوا الموقع الأخير من القائمة", "detail": "أعلى إيجار مع أدنى كثافة", "owner": "الإدارة", "timing": "اليوم"}]})


def test_the_engines_own_words_are_arabic_on_an_arabic_slide(steps):
    text = {sh.name: sh.text_frame.text for sh in steps.shapes if sh.has_text_frame}
    heads = {t for n, t in text.items() if n.startswith("role_subtitle_Head")}
    assert "الخطوة التالية" in heads and not [t for t in heads if t.isascii()], heads
    src = next(sh for sh in steps.shapes if sh.name == "Source")
    assert src.text_frame.text == "المصدر: Site shortlist.csv"
    ppr = src.text_frame.paragraphs[0]._p.pPr
    assert ppr.get("rtl") == "1" and ppr.get("algn") == "r"


def test_the_margins_of_a_text_turn_with_its_box(tmp_path):
    def number(title, claim):
        sl = _slide(tmp_path, {"archetype": "executive_summary", "title": title, "source": SRC,
                               "points": [{"claim": claim, "evidence": [{"text": claim}]} for _ in range(3)]})
        got = [sh for sh in sl.shapes if sh.name.startswith("role_numeral_")]
        return (got[0].text_frame.margin_left, got[0].text_frame.margin_right) if got else None
    en, ar = number("Approve three sites today", "Three sites are ready"), number("اعتمدوا ثلاثة مواقع اليوم", "ثلاثة مواقع جاهزة للافتتاح")
    if en is None or ar is None:
        pytest.skip("this summary has no numbers")
    assert ar == en[::-1] and ar[1] > 0


def test_a_tables_first_column_starts_on_the_right(tmp_path):
    cols, rows = ["الموقع", "الدرجة", "الحالة"], [["النرجس", "88", "اتفاق"], ["الياسمين", "84", "اتفاق"], ["الرمال", "79", "تفاوض"]]
    sl = _slide(tmp_path, {"archetype": "table_highlight", "title": "مقارنة المواقع | النرجس الأعلى درجة", "source": SRC, "table": {"columns": cols, "rows": rows}})
    t = next(sh for sh in sl.shapes if sh.has_table).table
    assert [[c.text for c in r.cells] for r in t.rows] == [cols[::-1]] + [r[::-1] for r in rows]


def test_a_cell_over_two_columns_stays_whole():
    from lxml import etree
    A = "http://schemas.openxmlformats.org/drawingml/2006/main"
    t = etree.fromstring(f'<a:tbl xmlns:a="{A}"><a:tblPr firstCol="1"/><a:tblGrid><a:gridCol w="1"/><a:gridCol w="2"/><a:gridCol w="3"/></a:tblGrid>'
                         '<a:tr><a:tc n="a" gridSpan="2"><a:tcPr marL="5"><a:lnL/><a:lnR w="7"/></a:tcPr></a:tc><a:tc n="b" hMerge="1"/><a:tc n="c"/></a:tr></a:tbl>')
    R._turn_table(t)
    assert [c.get("w") for c in t.iter(f"{{{A}}}gridCol")] == ["3", "2", "1"] and [c.get("n") for c in t.iter(f"{{{A}}}tc")] == ["c", "a", "b"]
    tp = next(t.iter(f"{{{A}}}tcPr"))
    assert tp.get("marR") == "5" and tp.get("marL") is None and [(x.tag[-3:], x.get("w")) for x in tp] == [("lnL", "7"), ("lnR", None)]
    assert t.find(f"{{{A}}}tblPr").get("lastCol") == "1"


def test_an_english_slide_is_left_as_it_is(tmp_path):
    sl = _slide(tmp_path, {"archetype": "table_highlight", "title": "Site one leads on score", "source": SRC,
                           "table": {"columns": ["Site", "Score"], "rows": [["One", "88"], ["Two", "84"], ["Three", "79"]]}})
    t = next(sh for sh in sl.shapes if sh.has_table).table
    assert [c.text for c in t.rows[0].cells] == ["Site", "Score"]
    assert next(sh for sh in sl.shapes if sh.name == "Source").text_frame.text.startswith("Source: ")
