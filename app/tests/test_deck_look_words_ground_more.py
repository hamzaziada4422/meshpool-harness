"""More of the common ground: other inputs that break the same way as those of test_deck_look_words_ground.py, and right ones that
must raise nothing."""
import pytest
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.ns import qn
from pptx.util import Inches

from deck_look import IDS, SIDES, faint, items, named, opened, plain, right, save, shapes, words_over_words
import deck as D
from deck import Box, Deck


@pytest.fixture(autouse=True)
def _a_screen():
    Deck()


# ------------------------------------------------------------------------------------------------------ a day and its month
@pytest.mark.parametrize("text,held", [("Sept. 5 at the latest", "Sept.\u00a05"), ("on November 28, 2026", "November\u00a028"), ("le 1er mars", "1er\u00a0mars"),
                                       ("am 3. Oktober", "3.\u00a0Oktober"), ("في ٢٨ نوفمبر", "٢٨\u00a0نوفمبر"), ("في 4 تشرين الأول", "4\u00a0تشرين"),
                                       ("from 12-14 May on", "14\u00a0May"), ("**28 November** is late", "28\u00a0November")])
def test_a_day_stays_with_its_month_however_it_is_written(text, held):
    assert held in D._held(text)


@pytest.mark.parametrize("text", ["32 May", "1.5 May", "In May 2026", "10 aprons", "3 octaves", "a May 12% above April", "ثلاثة آب"])
def test_what_is_no_day_is_left_alone(text):
    assert D._held(text) == text


# ------------------------------------------------------------------------------------------------------ lines of Arabic
LONG = "نَمَت الإيراداتُ نموًّا كبيرًا في الربع الأخير بفضل العقود الجديدة مع البلديّات"


def test_an_arabic_cover_of_two_lines_ends_where_the_line_under_it_begins(tmp_path):
    d = Deck(rtl=True)
    c = d.cover(LONG[:48], "مجلس الإدارة")
    s = d.section(LONG[:48])
    p = d.page("ثلاث خطوات حتى البيع", source="الحسابات")
    p.timeline(p.body, ("4 مايو", "توقيع", "يُوقِّع المالكون العقدَ"), ("9 يونيو", "تسليم"))
    save(d, tmp_path / "c.pptx")
    title, under = c.slide.shapes.title, next(x for x in c.slide.placeholders if x.placeholder_format.idx)
    assert title.height / 914400 >= 2 * D.COVER * 1.45 / 72 - 0.01
    assert title.top + title.height <= under.top
    for sl in (c.slide, s.slide):
        assert all(x._element.find(".//" + qn("a:lvl1pPr") + "/" + qn("a:lnSpc")) is not None for x in sl.slide_layout.placeholders if "NUMBER" not in str(x.placeholder_format.type))
    text = max(named(p.slide, "Timeline text"), key=lambda x: len(x.text))
    assert text.h >= 2 * D._high(14) - 0.01


def test_a_deck_from_left_to_right_after_an_arabic_one_has_plain_lines(tmp_path):
    Deck(rtl=True)
    d = Deck()
    d.cover("Six stores in the north", "Board, 4 May")
    p = d.page("The bank agrees in May", source="Letter of 4 November")
    p.bullets(p.body, "The bank agrees", "The debt is paid on the day", "No fee is due", head="What it rests on")
    save(d, tmp_path / "l.pptx")
    prs = opened(tmp_path / "l.pptx")
    assert not any(list(part._element.iter(qn("a:lnSpc"))) for part in (*prs.slides, *prs.slide_layouts))
    assert prs.slide_master._element.find(".//" + qn("p:titleStyle") + "//" + qn("a:lnSpc")) is None


@pytest.mark.parametrize("paper", ["", "A4"])
def test_arabic_pages_that_fit_raise_nothing(tmp_path, paper):
    d = Deck(rtl=True, paper=paper)
    p = d.page("ارتفعت الأسعارُ مرّتين ولم يتراجع عددُ العملاء", source="الحسابات، يونيو 2026")
    p.bullets(p.body.rows(1, 1)[0], *["وُقِّعت ثلاثةُ عقود طويلة مع البلديّات في الشمال", "انخفضت كلفةُ النقل بعد الاتفاق", "لا رسومَ على العملاء هذا العام"] * (4 if paper else 2), head="ما الذي حدث")
    p.text(p.body.rows(1, 1)[1], *["يتابع الفريقُ العقودَ كلَّ شهر ويُبلِّغ المجلسَ بما تغيّر، ثم تُراجَع الأسعارُ في مايو."] * (8 if paper else 5), head="ما يلي")
    faults, _ = save(d, tmp_path / "f.pptx")
    assert faults == []
    assert words_over_words(p.slide) == []


# --------------------------------------------------------------------------------------------------------------- colours
@pytest.mark.parametrize("colors", [{"dark": "DDE8F4"}, {"dark": "FFD400", "main": "FFD400"}, {"soft": "D5DBDD"}, {"tint": "1F3A5F"}, {"tint": "7F9C97", "main": "1F6F68"},
                                    {"main": "FF8C00", "dark": "003366", "tint": "FFF3E0"}], ids=["pale cover", "yellow cover", "pale notes", "dark panels", "middle panels", "orange"])
def test_words_can_be_read_on_every_fill_of_their_own(tmp_path, colors):
    d = Deck(colors=colors)
    d.cover("Two steps lead to the sale", "Board, 4 May")
    d.section("The offer")
    p = d.page("Two steps lead to the sale in June", source="Letter of 4 November")
    top, low = p.body.rows(1, 1)
    p.steps(top, ("Call the bank", "The CFO asks for the terms in writing"), ("Sign the letter", "Both owners sign on one day"))
    p.bullets(low, "**The bank** agrees", "The debt is paid on the day", "No fee is due", head="What it rests on")
    save(d, tmp_path / "c.pptx")
    assert faint(opened(tmp_path / "c.pptx"), 4.5 if "middle" not in str(colors) else 4) == []


def test_the_usual_look_takes_the_usual_colours(tmp_path):
    d = Deck()
    d.cover("Two steps lead to the sale", "Board, 4 May")
    p = d.page("Two steps lead to the sale in June", source="Letter of 4 November")
    p.steps(p.body, ("Call the bank", "In writing"), ("Sign the letter", "On one day"))
    save(d, tmp_path / "u.pptx")
    assert all(x.shape.text_frame.paragraphs[0].runs[0].font.color.theme_color == D.MAIN for x in named(p.slide, "Heading"))
    assert {x.get("val") for lay in d.prs.slide_layouts if lay.name == "Cover" for x in lay._element.iter(qn("a:schemeClr"))} == {"bg1", "tx2"}
