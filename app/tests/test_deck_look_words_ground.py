"""The common ground of the page parts: one grid for every split, lines high enough for Arabic, days that stay with their month,
words that can be read in any brand colour, headline figures on panels, the sum between them, and an empty page that is called so."""
import pytest
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.ns import qn
from pptx.util import Inches

from deck_look import (IDS, SIDES, Colours, contrast, crossing, drawn_right, faint, items, named, off_the_page, opened, plain, right,
                       save, saying, shapes, words_over_words)
import deck as D
from deck import Box, Deck

EMPTY = "of the page is empty"
SITES = [["Site", "Cost, EUR m"], ["Leeds", "3.1"], ["Hull", "4.2"], ["York", "5.3"], ["Total", "12.6"]]
OFFER = (("EUR 176m", "Offer", "letter of 4 November"), "-", ("EUR 41m", "Net debt", "at 31 October"), "=", ("EUR 135m", "Left for the owners", ""))


# ------------------------------------------------------------------------------------------------------------- the grid
@pytest.fixture(autouse=True)
def _a_screen():
    """The sizes are those of the last Deck, and that may have been a sheet of paper in another test."""
    Deck()


def test_columns_of_different_splits_meet():
    b = Box(D.EDGE, 1.1, 12.133, 5.6)
    twelve = [c.x for c in b.cols(*[1] * 12)]
    for parts in ((2, 1), (1, 2), (3, 1), (1, 5), (1, 1, 1), (3, 2, 1), (7, 5)):
        for c, at in zip(b.cols(*parts), [sum(parts[:i]) * 12 // sum(parts) for i in range(len(parts))]):
            assert c.x == pytest.approx(twelve[at], abs=0.002), parts


def test_rows_of_different_splits_meet():
    b = Box(D.EDGE, 1.1, 12.133, 5.6)
    assert b.rows(2, 1)[1].y == pytest.approx(b.rows(1, 1, 1)[2].y, abs=0.002)
    assert b.rows(1, 3)[1].y == pytest.approx(b.rows(1, 1, 2)[1].y, abs=0.002)


@pytest.mark.parametrize("rtl", [False, True])
@pytest.mark.parametrize("parts", [(1, 1), (2, 1), (1, 1, 1), (5, 3, 4), (1, 9)])
def test_a_split_fills_its_box_with_one_gap_between(parts, rtl):
    b = Box(1.0, 1.0, 9.0, 4.0, rtl)
    cs = sorted(b.cols(*parts), key=lambda c: c.x)
    assert cs[0].x == pytest.approx(1.0) and cs[-1].x + cs[-1].w == pytest.approx(10.0)
    assert all(b_.x - a.x - a.w == pytest.approx(D.GAP) for a, b_ in zip(cs, cs[1:]))
    assert (b.cols(*parts)[0].x > b.cols(*parts)[-1].x) == rtl


def test_a_column_that_would_get_too_narrow_keeps_the_width_it_has_today():
    narrow, wide = Box(0, 0, 3.0, 2.0).cols(1, 9)
    assert (narrow.w, wide.w) == (pytest.approx(0.265), pytest.approx(2.385))


# ------------------------------------------------------------------------------------------------------ Arabic, and days
def test_a_line_is_as_high_as_the_marks_of_its_letters_need_and_a_second_deck_has_its_own():
    Deck(rtl=True)
    assert D._high(16) * 72 / 16 == pytest.approx(1.3) and D._high(24, True) * 72 / 24 == pytest.approx(1.45)
    Deck()
    assert D._high(16) * 72 / 16 == pytest.approx(1.2) and D._high(24, True) * 72 / 24 == pytest.approx(1.2)


def _spaced(par, slide):
    """Whether the line spacing of this paragraph is set, by itself or by its layout or master."""
    if par._p.find(qn("a:pPr") + "/" + qn("a:lnSpc")) is not None:
        return True
    return slide.slide_layout.slide_master._element.find(".//" + qn("p:titleStyle") + "/" + qn("a:lvl1pPr") + "/" + qn("a:lnSpc")) is not None


def test_an_arabic_page_leaves_room_for_the_marks(tmp_path):
    d = Deck(rtl=True)
    p = d.page("نَمَت الإيراداتُ نموًّا كبيرًا في الربع الأخير من السنة بفضل العقود الجديدة التي وُقِّعت مع البلديّات في الشمال والجنوب والشرق", source="الحسابات، يونيو 2026")
    a, b = p.body.cols(1, 1)
    p.bullets(a, "ارتفعت الأسعارُ مرّتين خلال السنة ولم يتراجع عددُ العملاء في أيّ موقع من المواقع الستّة", "وُقِّعت ثلاثةُ عقود طويلة", "انخفضت كلفةُ النقل", head="ما الذي حدث")
    p.table(b, [["الموقع", "الإيراد"], ["عمّان", "3.1"], ["دبي", "4.2"], ["جدّة", "5.3"], ["الدوحة", "2.2"]], title="الإيراد، مليون يورو")
    assert p.lines == 2
    save(d, tmp_path / "ar.pptx")
    slide = p.slide
    text = named(slide, "Text")[0]
    size = text.shape.text_frame.paragraphs[0].runs[0].font.size.pt
    lines = sum(D._lines(q.text, size, text.w - 0.25) for q in text.shape.text_frame.paragraphs)
    assert text.h >= lines * size * 1.3 / 72 - 0.01
    assert all(q._p.find(qn("a:pPr") + "/" + qn("a:lnSpc")) is not None for q in text.shape.text_frame.paragraphs)
    assert _spaced(slide.shapes.title.text_frame.paragraphs[0], slide)
    first = min(s.y for s in shapes(slide) if not s.shape.is_placeholder)
    assert first >= 0.45 + 2 * 24 * 1.45 / 72 - 0.01                                # nothing starts beside the second line of the title


def test_an_english_page_starts_where_it_did():
    d = Deck()
    assert (round(d._room(1).y, 3), round(d._room(2).y, 3)) == (1.095, 1.495)


@pytest.mark.parametrize("text", ["Decided on 28 November 2026", "by 4 May at the latest", "from 1 Jan on", "قرر المجلس في 28 نوفمبر", "la réunion du 14 juillet"])
def test_a_day_stays_with_its_month(text):
    day = next(w for w in text.split() if w.isdigit())
    assert f"{day}\u00a0" in D._held(text)


@pytest.mark.parametrize("text", ["We run 28 markets", "It took 10 decisions", "In 2026 March was the best month", "They hold 12 marches", "about 40 janitors"])
def test_a_count_is_no_day(text):
    assert D._held(text) == text


# -------------------------------------------------------------------------------------------------------------- colours
BRANDS = {"yellow": "FFD400", "near white": "F4F6D8", "black": "000000", "middle": "7F9C97"}


@pytest.mark.parametrize("main", BRANDS.values(), ids=BRANDS)
def test_words_can_be_read_in_any_brand_colour(tmp_path, main):
    d = Deck(colors={"main": main})
    p = d.page("The offer leaves EUR 135m for the owners", source="Letter of 4 November")
    top, low = p.body.rows(1, 2)
    p.numbers(top, *OFFER)
    a, b = low.cols(1, 1)
    p.bullets(a, "The bank agrees", "The debt is paid on the day", "No fee is due", head="What it rests on")
    p.text(b, "The owners **sign** in May.", "The bank follows in June.", head="What comes next")
    p = d.page("Two steps lead to the sale in June", source="Letter of 4 November")
    p.steps(p.body, ("Call the bank", "The CFO asks for the terms in writing"), ("Sign the letter", "Both owners sign on one day"))
    save(d, tmp_path / "c.pptx")
    assert faint(opened(tmp_path / "c.pptx")) == []


def test_the_usual_colours_stay_as_they_are(tmp_path):
    d = Deck()
    p = d.page("The bank agrees in May", source="Letter of 4 November")
    p.bullets(p.body, "The bank agrees", "The debt is paid on the day", "No fee is due", head="What it rests on")
    assert named(p.slide, "Heading")[0].shape.text_frame.paragraphs[0].runs[0].font.color.theme_color == D.MAIN


# ----------------------------------------------------------------------------------------------------------- empty pages
def _thin(d):
    p = d.page("Four words are all that stands here", source="Accounts 2026")
    for b, w in zip(p.body.cols(1, 1, 1, 1), ("Price", "Volume", "Mix", "Cost")):
        p.text(b, w)
    return p


def _square(p):
    p.slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(12.4), Inches(1.2), Inches(0.3), Inches(0.3))


def _rule(p):
    p.slide.shapes.add_connector(1, Inches(0.6), Inches(1.6), Inches(12.7), Inches(1.6))


def _note(p):
    p.slide.shapes.add_textbox(Inches(9), Inches(1.5), Inches(3), Inches(0.4)).text_frame.text = "as of May"


def _pair(p):
    p.slide.shapes.add_group_shape([p.slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x), Inches(1.6), Inches(0.2), Inches(0.2)) for x in (11, 12)])


@pytest.mark.parametrize("own", [None, _square, _rule, _note, _pair], ids=["nothing", "a square", "a line", "a note", "a group"])
def test_a_small_shape_of_its_own_does_not_hide_an_empty_page(tmp_path, own):
    d = Deck()
    p = _thin(d)
    if own:
        own(p)
    faults, remarks = save(d, tmp_path / "e.pptx")
    assert any("the lower part of the page is empty" in f for f in faults), faults
    assert any(EMPTY in r for r in remarks)


def _boxes(p):
    for i in range(3):
        for j in range(2):
            sh = p.slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.6 + 4.1 * i), Inches(2.2 + 2.3 * j), Inches(3.7), Inches(2.0))
            sh.text_frame.text = f"Team {3 * j + i + 1}"


def _own_chart(p):
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    cd = CategoryChartData()
    cd.categories = ["2024", "2025", "2026"]
    cd.add_series("Cost", (3, 4, 5))
    p.slide.shapes.add_chart(XL_CHART_TYPE.AREA, Inches(0.6), Inches(2.0), Inches(12), Inches(4.6), cd)


@pytest.mark.parametrize("own", [_boxes, _own_chart], ids=["boxes", "a chart"])
def test_a_page_that_the_writers_own_drawing_fills_is_not_empty(tmp_path, own):
    d = Deck()
    own(_thin(d))
    right(d, tmp_path / "f.pptx")


@pytest.mark.parametrize("own", [_boxes, _own_chart], ids=["boxes", "a chart"])
def test_a_page_with_only_the_writers_own_drawing_is_not_empty(tmp_path, own):
    d = Deck()
    own(d.page("Six teams share the work of the north", source="Accounts 2026"))
    right(d, tmp_path / "g.pptx")


# ------------------------------------------------------------------------------------------------------ headline figures
def _numbers(*what, box=lambda b: b.rows(1, 3), figures=None, **look):
    d = Deck(**look)
    if figures:
        d.figures(figures)
    p = d.page("The offer leaves enough for both of the owners", source="Letter of 4 November")
    top, low = box(p.body)
    p.numbers(top, *what)
    if look.get("paper"):                                                              # a sheet holds more
        low, foot = low.rows(1, 2)
        p.bars(foot, ["2023", "2024", "2025", "2026"], {"Net debt": [66, 58, 49, 41]}, title="Net debt, EUR m")
    p.table(low, SITES, total=True)
    return d, p


def _panel(slide, s):
    """The filled shape a figure stands on."""
    under = [x for x in shapes(slide) if x.shape._element is not s.shape._element and x.shape._element.find(qn("p:spPr") + "/" + qn("a:solidFill")) is not None
             and x.x <= s.x + 0.01 and x.r >= s.r - 0.01 and x.y <= s.y + 0.01 and x.b >= s.b - 0.01]
    return under[-1] if under else None


@pytest.mark.parametrize("look", SIDES, ids=IDS)
@pytest.mark.parametrize("n", [1, 2, 4])
def test_every_headline_figure_stands_on_a_panel_with_its_label(tmp_path, n, look):
    d, p = _numbers(*[(f"EUR {i}.5m", f"Site {i}", "in 2026") for i in range(1, n + 1)], **look)
    right(d, tmp_path / "n.pptx")
    figs, labels = named(p.slide, "Figure"), named(p.slide, "Figure label")
    panels = [_panel(p.slide, f) for f in figs]
    assert len(figs) == n and all(panels), "a figure without a frame"
    assert [_panel(p.slide, x).shape._element for x in labels] == [x.shape._element for x in panels]
    assert len({round(x.h, 2) for x in panels}) == 1 and len({round(x.y, 2) for x in panels}) == 1
    assert max(r.font.size.pt for f in figs for q in f.shape.text_frame.paragraphs for r in q.runs) <= 28


def _signs(slide):
    """The signs on the page from the reading side on, whichever way they are written."""
    ways = {"-": "-", "\u2013": "-", "+": "+", "x": "x", "\u00d7": "x", "/": "/", "\u00f7": "/", ":": "/", "=": "="}
    return [(ways[s.text], s) for s in shapes(slide) if s.text in ways]


@pytest.mark.parametrize("look", SIDES, ids=IDS)
def test_the_strip_shows_the_sum_and_brings_out_its_result(tmp_path, look):
    d, p = _numbers(*OFFER, **look)
    right(d, tmp_path / "s.pptx")
    prs = opened(tmp_path / "s.pptx")
    slide = prs.slides[0]
    figs = {s.text: s for s in named(slide, "Figure") if any(c.isdigit() for c in s.text)}
    assert list(figs) == ["EUR 176m", "EUR 41m", "EUR 135m"]
    assert sorted(k for k, _ in _signs(slide)) == ["-", "="]
    side_by_side = abs(figs["EUR 176m"].y - figs["EUR 41m"].y) < 0.05
    order = [figs["EUR 176m"], next(s for k, s in _signs(slide) if k == "-"), figs["EUR 41m"], next(s for k, s in _signs(slide) if k == "="), figs["EUR 135m"]]
    if side_by_side:
        xs = [s.mx for s in order]
        assert xs == sorted(xs, reverse=bool(look.get("rtl")))
    colours = Colours(prs)
    fills = {k: colours.fill(_panel(slide, s).shape) for k, s in figs.items()}
    assert fills["EUR 135m"] == colours.slot["dk2"] and fills["EUR 176m"] == fills["EUR 41m"] != fills["EUR 135m"]
    assert contrast(fills["EUR 176m"], "FFFFFF") < 1.6
    assert faint(prs) == [] and words_over_words(slide) == []
    for basis in ("letter of 4", "at 31"):
        assert len(saying(slide, basis)) == 1


@pytest.mark.parametrize("look", SIDES, ids=IDS)
def test_the_strip_is_read_figure_by_figure(tmp_path, look):
    d, p = _numbers(*OFFER, **look)
    save(d, tmp_path / "r.pptx")
    got = [x for x in items(opened(tmp_path / "r.pptx")) if "EUR" in x[1]]
    assert sorted(f for _, f in got) == ["EUR 135m", "EUR 176m", "EUR 41m"]
    assert {f: k for k, f in got}["EUR 41m"].startswith("Net debt") and {f: k for k, f in got}["EUR 135m"].startswith("Left for the owners")


def _strip(*bits):
    return [b if b in ("+", "-", "x", "/", "=") else (b, f"Item {i}", "") for i, b in enumerate(bits)]


RIGHT = {
    "exact": ("EUR 176m", "-", "EUR 41m", "=", "EUR 135m"),
    "rounded": ("EUR 8.9m", "-", "EUR 1.6m", "=", "EUR 7.4m"),
    "billions and millions": ("EUR 1.2bn", "-", "EUR 300m", "=", "EUR 900m"),
    "billions again": ("EUR 1.2bn", "-", "EUR 300m", "=", "EUR 0.9bn"),
    "crore and lakh": ("INR 2 crore", "-", "INR 50 lakh", "=", "INR 1.5 crore"),
    "times": ("EUR 22m", "x", "8.0x", "=", "EUR 176m"),
    "a count times a price": ("120", "x", "EUR 45", "=", "EUR 5,400"),
    "divided and rounded": ("EUR 5m", "/", "3", "=", "EUR 1.7m"),
    "times goes first": ("EUR 10m", "+", "2", "x", "EUR 3m", "=", "EUR 16m"),
    "a share": ("EUR 50m", "x", "12%", "=", "EUR 6m"),
    "a loss": ("EUR 4m", "-", "EUR 9m", "=", "EUR -5m"),
    "from a loss": ("EUR -4m", "+", "EUR 9m", "=", "EUR 5m"),
    "points": ("40%", "-", "15%", "=", "25 pp"),
    "decimal commas": ("8,9 M€", "-", "1,6 M€", "=", "7,3 M€"),
    "thousands with a point": ("1.250 €", "+", "750 €", "=", "2.000 €"),
    "Arabic digits": ("٣٫٥", "+", "١٫٥", "=", "٥"),
    "Arabic digits, a gap": ("١٧٦ مليون", "-", "٤١ مليون", "=", "١٣٥ مليون"),
    "two currencies": ("EUR 176m", "-", "USD 41m", "=", "EUR 140m"),
    "money and a count": ("EUR 176m", "-", "41 sites", "=", "EUR 120m"),
    "a word": ("EUR 176m", "-", "fees", "=", "EUR 171m"),
    "a range": ("EUR 170-180m", "-", "EUR 41m", "=", "EUR 129-139m"),
    "no result": ("EUR 3m", "+", "EUR 4m"),
    "two results": ("EUR 176m", "-", "EUR 41m", "=", "EUR 135m", "/", "10", "=", "EUR 13.5m"),
    "five figures": ("EUR 9m", "-", "EUR 1m", "-", "EUR 2m", "-", "EUR 3m", "=", "EUR 3m"),
    "millions as words": ("EUR 1.5 million", "+", "EUR 500k", "=", "EUR 2 million"),
}


@pytest.mark.parametrize("bits", RIGHT.values(), ids=RIGHT)
def test_a_strip_that_is_right_or_cannot_be_read_raises_nothing(tmp_path, bits):
    d, p = _numbers(*_strip(*bits))
    right(d, tmp_path / "ok.pptx")


WRONG = {
    "minus": (("EUR 176m", "-", "EUR 41m", "=", "EUR 132m"), "135", "132"),
    "plus": (("EUR 3m", "+", "EUR 4m", "=", "EUR 8m"), "7", "8"),
    "beyond rounding": (("EUR 8.9m", "-", "EUR 1.6m", "=", "EUR 7.0m"), "7.3", "7.0"),
    "billions and millions": (("EUR 1.2bn", "-", "EUR 300m", "=", "EUR 700m"), "9", "700"),
    "times": (("EUR 22m", "x", "8.0x", "=", "EUR 196m"), "176", "196"),
    "times goes first": (("EUR 10m", "+", "2", "x", "EUR 3m", "=", "EUR 36m"), "16", "36"),
    "the sign of a loss": (("EUR 4m", "-", "EUR 9m", "=", "EUR 5m"), "5", "5"),
    "the second result": (("EUR 176m", "-", "EUR 41m", "=", "EUR 135m", "/", "10", "=", "EUR 15.5m"), "13.5", "15.5"),
}


@pytest.mark.parametrize("bits,is_,says", WRONG.values(), ids=WRONG)
def test_a_strip_that_does_not_add_up_is_a_fault_with_both_values(tmp_path, bits, is_, says):
    d, p = _numbers(*_strip(*bits))
    faults, _ = save(d, tmp_path / "bad.pptx")
    assert len(faults) == 1 and is_ in plain(faults[0]) and says in plain(faults[0]), faults


def test_a_strip_takes_figures_by_name(tmp_path):
    table = {"offer": "EUR 176m", "debt": "EUR 41m", "left": ("EUR 135m", "176 - 41")}
    d, p = _numbers(("{offer}", "Offer", ""), "-", ("{debt}", "Net debt", ""), "=", ("{left}", "Left", ""), figures=table)
    right(d, tmp_path / "f.pptx")
    assert [s.text for s in named(p.slide, "Figure") if "EUR" in s.text] == ["EUR 176m", "EUR 41m", "EUR 135m"]


def test_more_than_five_figures_are_too_many(tmp_path):
    d, p = _numbers(*[(f"EUR {i}m", f"Site {i}", "") for i in range(1, 7)])
    faults, _ = save(d, tmp_path / "six.pptx")
    assert any("figures" in f for f in faults)


@pytest.mark.parametrize("rtl", [False, True])
def test_a_strip_in_a_narrow_column_stands_upright(tmp_path, rtl):
    d, p = _numbers(*OFFER, box=lambda b: b.cols(1, 2), rtl=rtl)
    right(d, tmp_path / "u.pptx")
    figs = [s for s in named(p.slide, "Figure") if "EUR" in s.text]
    panels = [_panel(p.slide, s) for s in figs]
    assert [s.text for s in sorted(figs, key=lambda s: s.y)] == ["EUR 176m", "EUR 41m", "EUR 135m"]
    assert not any(crossing(a, b) for i, a in enumerate(panels) for b in panels[i + 1:])
    assert words_over_words(p.slide) == []


def test_a_strip_right_across_under_an_exhibit_is_a_summary_at_the_foot(tmp_path):
    d = Deck()
    p = d.page("The offer leaves EUR 135m for the owners", source="Letter of 4 November")
    top, low = p.body.rows(3, 1)
    p.table(top, SITES, total=True)
    p.numbers(low, *OFFER)
    faults, _ = save(d, tmp_path / "foot.pptx")
    assert any("summary" in f for f in faults), faults


def test_headline_figures_in_their_right_places_are_no_summary(tmp_path):
    d = Deck()
    p = d.page("The offer leaves EUR 135m for the owners", source="Letter of 4 November")
    a, b = p.body.cols(2, 1)
    p.table(a, SITES, total=True)
    t, l = b.rows(1, 1)                                                                # a column beside the exhibit
    p.text(t, "The owners keep what the debt leaves.", "The bank is paid on the day of the sale.", head="Who gets what")
    p.numbers(l, ("EUR 135m", "Left for the owners", "after debt"))
    p = d.page("The offer is right, and it is paid in one go", source="Letter of 4 November")
    top, low = p.body.rows(1, 2)
    p.numbers(top, *OFFER)
    p.bars(low, ["Leeds", "Hull", "York"], {"Cost": [3.1, 4.2, 5.3]}, title="Cost by site, EUR m")
    right(d, tmp_path / "place.pptx")


@pytest.mark.parametrize("look", SIDES, ids=IDS)
def test_good_pages_raise_nothing(tmp_path, look):
    """A one-page teaser, one number alone beside its reasons, and a strip over a chart."""
    d = Deck(**look)
    p = d.page("The offer leaves EUR 135m for the owners", source="Letter of 4 November; accounts, October")
    top, low = p.body.rows(1, 2)
    p.numbers(top, *OFFER)
    if look.get("paper"):                                                              # a sheet holds more
        low, a = low.rows(1, 1)
        p.table(a, SITES, total=True, title="Cost of the stores")
    a, b = low.cols(3, 2)
    p.bars(a, ["2023", "2024", "2025", "2026"], {"Net debt": [66, 58, 49, 41]}, title="Net debt, EUR m")
    p.bullets(b, "**Debt** falls each year", "**Stores** pay their own way", "**Rent** is fixed until 2031", head="Why it holds")
    p = d.page("One contract brings a third of the revenue", source="Contracts, May 2026")
    a, b = p.body.rows(1, 3) if look.get("paper") else p.body.cols(1, 2)
    p.numbers(a, ("34%", "of revenue", "from the northern towns"))
    if look.get("paper"):
        b, c = b.rows(1, 2)
        p.line(c, ["2023", "2024", "2025", "2026"], {"Northern towns": [21, 26, 31, 34]}, title="Northern towns, share of revenue, %")
    p.table(b, [["Customer", "Share of revenue"], ["Northern towns", "34%"], ["Retail chain", "21%"], ["Hospitals", "15%"], ["Others", "30%"]])
    right(d, tmp_path / "good.pptx")
    prs = opened(tmp_path / "good.pptx")
    assert faint(prs) == [] and off_the_page(prs) == [] and all(words_over_words(s) == [] for s in prs.slides)
    drawn_right(tmp_path, "good.pptx")


def test_a_one_page_teaser_raises_nothing(tmp_path):
    d = Deck(paper="A4")
    d.profile("Velmar runs six cold stores in the north", [("EUR 22m", "EBITDA", "2025"), ("6", "stores", ""), ("41%", "margin", "2025")],
              ("The company", "Velmar keeps food cold for shops and hospitals in the north.", "It owns four of its six stores and rents two."),
              ("Why now", "Two rivals closed this year", "The rent is fixed until 2031", "Power costs half of what it did"),
              chart=("EBITDA, EUR m", ["2022", "2023", "2024", "2025"], {"EBITDA": [15, 17, 20, 22]}),
              steps=(("12 May", "Letters go out"), ("June", "Visits to the stores")), source="Velmar accounts, 2025")
    right(d, tmp_path / "teaser.pptx")
    drawn_right(tmp_path, "teaser.pptx")


def test_the_colour_of_a_shape_in_rgb_is_left_alone(tmp_path):
    """A writer's own shape keeps its colours: contrast is about what the kit draws."""
    d = Deck()
    p = _thin(d)
    sh = p.slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.6), Inches(2), Inches(12), Inches(4.5))
    sh.fill.solid()
    sh.fill.fore_color.rgb = RGBColor(0xFF, 0xD4, 0x00)
    save(d, tmp_path / "own.pptx")
    assert sh.fill.fore_color.rgb == RGBColor(0xFF, 0xD4, 0x00)
