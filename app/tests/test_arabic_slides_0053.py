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


CSV = ("\ufeffSite,District,Square metres,Rent SAR per sqm,Homes within 1.5 km,Score,Status\n"
       "SR-01,Al Aziziyah,580,690,13900,74,Visited\nSR-02,Al Shifa,600,650,12600,66,To visit\nER-02,Al Rimal,1780,870,15300,80,In talks\n")


def test_the_figures_of_a_csv_are_read_one_by_one_and_with_their_names(tmp_path):
    from engines.forge import build as B, engine as E
    from meshpool_harness.agent import honesty as H
    f = tmp_path / "Site shortlist.csv"
    f.write_text(CSV, encoding="utf-8")
    facts = B.facts_from_brief(E._brief("Make a deck of 3 slides on the best sites", str(tmp_path), [str(f)]))
    row = next(x["text"] for x in facts if "SR-01" in x["text"])
    assert "Rent SAR per sqm: 690" in row and "Status: Visited" in row
    assert {580.0, 690.0, 13900.0, 74.0} <= {v for _, v, _ in B.fact_numbers(row)}
    assert not [x for x in facts if "rows x" in x["text"]]
    from engines.sheets import said as S
    from meshpool_harness.agent import sources as SRC
    held = SRC.Held([(f.name, H.read_text(f))])
    assert all(held.has(S.mentions(n)[0]) for n in ("690", "870", "15,300", "650"))
    assert not any(held.has(S.mentions(n)[0]) for n in ("691", "580,690"))


def test_a_long_table_says_its_columns_once():
    from engines.forge import build as B
    rows = [f"| S{i} | {i} |" for i in range(B.MAX_NAMED_ROWS + 1)]
    out = B._named_cells(["| Site | Score |", "|---|---|", *rows])
    assert out[0].endswith("Site | Score") and out[1:] == rows
    assert B._named_cells(["| 1 | 2 |", "|---|---|", "| 3 | 4 |"]) == ["| 1 | 2 |", "| 3 | 4 |"]


def test_a_sound_arabic_deck_is_not_failed_for_its_own_letters(steps, tmp_path):
    from engines.forge import validate_pptx as V
    got = V.validate(str(tmp_path / "d.pptx"))["failures"]
    assert not [x for x in got if x["rule"] in ("P1", "P7") and x.get("status") != "not_run"], got


def test_two_arabic_texts_on_each_other_are_still_found(steps, tmp_path):
    from engines.forge import validate_pptx as V
    prs = Presentation(tmp_path / "d.pptx")
    by = {sh.name: sh for sh in prs.slides[0].shapes}
    by["Detail1"].top, by["Detail1"].left = by["Detail2"].top, by["Detail2"].left
    prs.save(tmp_path / "x.pptx")
    assert [x for x in V.validate(str(tmp_path / "x.pptx"))["failures"] if x["rule"] == "P1" and x.get("status") != "not_run"]


def test_stopping_a_change_leaves_the_deck_that_was_there(monkeypatch):
    from meshpool_harness.agent import office_jobs as O
    monkeypatch.setitem(O.JOBS, "r1", {"engine": "slides", "stopped": True, "done": 1.0, "request": "[revise deck: a.pptx] [slides: ] shorter"})
    monkeypatch.setattr(O, "_partial", lambda *a: pytest.fail("a half-made copy was handed over"))
    assert O._as_is("r1") is False
