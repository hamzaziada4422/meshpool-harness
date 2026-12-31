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
    assert faint(opened(tmp_path / "c.pptx")) == []


def test_the_usual_look_takes_the_usual_colours(tmp_path):
    d = Deck()
    d.cover("Two steps lead to the sale", "Board, 4 May")
    p = d.page("Two steps lead to the sale in June", source="Letter of 4 November")
    p.steps(p.body, ("Call the bank", "In writing"), ("Sign the letter", "On one day"))
    save(d, tmp_path / "u.pptx")
    assert all(x.shape.text_frame.paragraphs[0].runs[0].font.color.theme_color == D.MAIN for x in named(p.slide, "Heading"))
    assert {x.get("val") for lay in d.prs.slide_layouts if lay.name == "Cover" for x in lay._element.iter(qn("a:schemeClr"))} == {"bg1", "tx2"}


# ----------------------------------------------------------------------------------------------------------- empty pages
def _thin(d):
    p = d.page("Four words are all that stands here", source="Accounts 2026")
    for b, w in zip(p.body.cols(1, 1, 1, 1), ("Price", "Volume", "Mix", "Cost")):
        p.text(b, w)
    return p


def _shape(p, x, y, w, h, kind=MSO_SHAPE.RECTANGLE, words=""):
    sh = p.slide.shapes.add_shape(kind, Inches(x), Inches(y), Inches(w), Inches(h))
    sh.text_frame.text = words
    return sh


def _said(p, x, y, w, h, words):
    p.slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h)).text_frame.text = words


SMALL = {
    "a logo at the foot": lambda p: _shape(p, 12.2, 6.2, 0.5, 0.5),
    "a note at the foot": lambda p: _said(p, 0.6, 6.4, 12.1, 0.3, "Unaudited figures as of May 2026, before the audit of the northern stores and the sale of the fleet"),
    "a note in the middle": lambda p: _said(p, 4, 4, 4, 0.4, "as of May, unaudited"),
    "a ground behind the page": lambda p: _shape(p, 0.4, 1.0, 12.5, 5.8),
    "a frame of lines": lambda p: [p.slide.shapes.add_connector(1, *map(Inches, at)) for at in ((0.5, 1, 12.8, 1), (0.5, 6.7, 12.8, 6.7), (0.5, 1, 0.5, 6.7), (12.8, 1, 12.8, 6.7))],
    "a band at the side": lambda p: _shape(p, 0, 1.0, 1.1, 5.8),
    "a large box with one word": lambda p: _said(p, 0.6, 2, 12, 4.5, "Draft"),
    "a dot in each corner": lambda p: [_shape(p, x, y, 0.2, 0.2, MSO_SHAPE.OVAL) for x in (0.6, 12.5) for y in (1.2, 6.5)],
}


@pytest.mark.parametrize("own", SMALL.values(), ids=SMALL)
def test_what_fills_no_page_does_not_hide_an_empty_one(tmp_path, own):
    d = Deck()
    own(_thin(d))
    faults, remarks = save(d, tmp_path / "e.pptx")
    assert any("the lower part of the page is empty" in f for f in faults), faults
    assert any("of the page is empty" in r for r in remarks)


def test_one_square_alone_is_an_empty_page(tmp_path):
    d = Deck()
    _shape(d.page("Six teams share the work of the north", source="Accounts 2026"), 0.6, 1.5, 0.3, 0.3)
    faults, _ = save(d, tmp_path / "e.pptx")
    assert any("is empty" in f for f in faults), faults


def _net(p):
    for i in range(5):
        for j in range(3):
            _shape(p, 1 + 2.4 * i, 2.3 + 1.6 * j, 0.7, 0.5, MSO_SHAPE.OVAL)


def _own_line_of_dates(p):
    p.slide.shapes.add_connector(1, Inches(0.6), Inches(3.9), Inches(12.7), Inches(3.9))
    for i in range(5):
        _shape(p, 1.2 + 2.4 * i, 3.8, 0.2, 0.2, MSO_SHAPE.OVAL)
        _said(p, 0.6 + 2.4 * i, 3.3, 1.8, 0.4, f"{i + 1} May 2026")
        _said(p, 0.6 + 2.4 * i, 4.2, 1.8, 0.9, "The bank and both owners sign the letter")


def _own_bars(p):
    for i, h in enumerate((1.2, 2.0, 2.6, 3.4)):
        _shape(p, 1.5 + 2.8 * i, 6.3 - h, 0.9, h)
        _said(p, 1.5 + 2.8 * i, 6.35, 1, 0.3, str(2023 + i))


def _own_dots(p):
    for i in range(12):
        _shape(p, 1.5 + 0.9 * i, 6 - 0.31 * ((i * 5) % 12), 0.16, 0.16, MSO_SHAPE.OVAL)
    p.slide.shapes.add_connector(1, Inches(1), Inches(6.4), Inches(12.5), Inches(6.4))
    p.slide.shapes.add_connector(1, Inches(1), Inches(2), Inches(1), Inches(6.4))


DRAWN = {"a net of nodes": _net, "a line of dates": _own_line_of_dates, "bars from boxes": _own_bars, "dots on two axes": _own_dots}


@pytest.mark.parametrize("own", DRAWN.values(), ids=DRAWN)
def test_a_drawing_of_small_shapes_fills_its_page(tmp_path, own):
    d = Deck()
    own(_thin(d))
    own(d.page("Six teams share the work of the north", source="Accounts 2026"))
    right(d, tmp_path / "f.pptx")


def test_a_quote_alone_may_stand_in_white(tmp_path):
    d = Deck()
    _said(d.page("What the customers told us"), 1.5, 3, 10, 1.4, "")
    p = d.pages[0]
    par = p.slide.shapes[-1].text_frame.paragraphs[0]
    run = par.add_run()
    run.text, run.font.size = "They answer the phone at three in the morning, and that is why we stay with them year after year", D.Pt(32)
    right(d, tmp_path / "q.pptx")


def test_good_parts_beside_a_mark_of_their_own_raise_nothing(tmp_path):
    d = Deck()
    p = d.page("The offer leaves enough for both of the owners", source="Letter of 4 November")
    a, b = p.body.cols(3, 2)
    p.bars(a, ["2023", "2024", "2025", "2026"], {"Net debt": [66, 58, 49, 41]}, title="Net debt, EUR m")
    p.bullets(b, "**Debt** falls each year", "**Stores** pay their own way", "**Rent** is fixed until 2031", head="Why it holds")
    _shape(p, 12.4, 0.2, 0.3, 0.3)
    right(d, tmp_path / "g.pptx")


def test_a_caption_written_by_hand_under_a_text_leaves_a_remark(tmp_path):
    """The script set this page by hand, so that it is empty below is told and not held against it."""
    d = Deck()
    p = d.page("Service teams are ready", source="Plan")
    p.text(Box(p.body.x, p.body.y, 3.25, 1), "The help desk opens on Monday.")
    _said(p, p.body.x, p.body.y + 0.32, 3.2, 0.3, "Signed on Friday")
    faults, remarks = save(d, tmp_path / "e.pptx")
    assert faults == [] and any("of the page is empty" in r for r in remarks)


def test_a_date_in_a_narrow_column_of_a_table_may_take_two_lines():
    d = Deck()
    p = d.page("Two letters go out in May", source="Plan")
    p.table(p.body, [["What", "When"], ["Letter to the bank", "by 28 November"]])
    p.text(p.body, "The letter goes out by 28 November")
    table = next(s.shape.table for s in shapes(p.slide) if s.name == "Table")
    assert table.cell(1, 1).text == "by 28 November" and "28\u00a0November" in named(p.slide, "Text")[0].shape.text_frame.text
