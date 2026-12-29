"""A page uses the room it has. Type stood at 16 points and rows at a third more than they need, so three good points left half
a page blank, and save() then asked for more words: pages told one figure three times to fill up (28 Dec 2026)."""
import sys
from pathlib import Path

import pytest
from PIL import Image
from pptx.enum.dml import MSO_THEME_COLOR as TC
from pptx.shapes.shapetree import SlideShapes

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP / "defaults" / "skills" / "slides"))
from deck import Box, Deck  # noqa: E402

ROWS = [["Shop", "Result"], *[[f"Shop {i}", f"EUR {i}00k"] for i in range(1, 6)]]
THREE = ("Revenue fell in spring", "Staff cost rose all the same", "Rent goes up in June")


def _sizes(page, name):
    return {r.font.size.pt for sh in page.slide.shapes if sh.name == name and sh.has_text_frame for p in sh.text_frame.paragraphs for r in p.runs}


def _chart_and_points(d, points=THREE, title="Costs did not follow revenue down"):
    p = d.page(title, source="Accounts 2026")
    a, b = p.body.cols(3, 2)
    p.bars(a, ["2023", "2024", "2025", "2026"], {"Revenue": [9, 8, 7, 5]}, title="Revenue, EUR million")
    p.bullets(b, *points, head="What happened")
    return p


def test_three_points_beside_a_chart_are_a_whole_page(tmp_path):
    d = Deck()
    p = _chart_and_points(d)
    assert d.save(tmp_path / "a.pptx") == []
    assert _sizes(p, "Text") == {18}


def test_one_full_page_brings_the_whole_deck_to_one_smaller_size(tmp_path):
    d = Deck()
    light = _chart_and_points(d)
    full = _chart_and_points(d, tuple(f"Point {i} says what caused the change in the year and what follows from it now" for i in range(8)), "Eight causes stand behind the fall")
    assert d.save(tmp_path / "b.pptx") == []
    assert _sizes(light, "Text") == _sizes(full, "Text") == {16}


def test_a_table_spreads_over_the_page_and_stays_on_it(tmp_path):
    d = Deck()
    p = d.page("Five shops earn more than last year", source="Accounts 2026")
    p.table(p.body, ROWS)
    assert d.save(tmp_path / "c.pptx") == []
    t = next(sh for sh in p.slide.shapes if sh.has_table)
    low = (t.top + sum(r.height for r in t.table.rows)) / 914400
    assert 4.2 < low < 6.75


def test_a_page_that_is_really_thin_is_still_named_and_words_are_no_cure(tmp_path):
    d = Deck()
    p = d.page("We advise to close the shop", source="Accounts 2026")
    p.bullets(p.body, "The loss ends", "The cost is small")
    said = [w for _, w in d.save(tmp_path / "d.pptx")]
    assert len(said) == 1 and "empty" in said[0] and "more words are no cure" in said[0]


def test_a_printed_sheet_keeps_its_sizes(tmp_path):
    d = Deck(paper="A4")
    p = d.page("The company in short", source="Accounts 2026")
    top, low = p.body.rows(1, 1)
    p.table(top, ROWS)
    p.text(low, *["The shop has sold bread in the same street for thirty years and owns its ovens."] * 9)
    d.save(tmp_path / "e.pptx")
    assert _sizes(p, "Text") == {11}


def test_a_bar_that_is_no_option_does_not_look_like_one():
    d = Deck()
    d.options("Close", "Keep")
    p = d.page("Closing keeps cash above the floor")
    ch = p.bars(p.body, ["Today", "Close", "Keep"], {"Cash": [3.8, 3.4, 2.6]}, title="Cash, EUR million")
    s = ch.plots[0].series[0]
    assert s.format.fill.fore_color.theme_color == TC.ACCENT_3
    assert s.points[1].format.fill.fore_color.theme_color == TC.ACCENT_1


def _notes(d, page):
    return [w for n, w in d._reader_advice() if n == page.n]


def test_the_only_one_that_loses_is_the_only_one_on_the_page(tmp_path):
    shops = ["Quay", "Mill", "Bridge", "Online"]
    d = Deck()
    wrong = d.page("Bridge is the only shop losing money", source="Accounts 2026")
    wrong.bars(wrong.body, shops, {"Result": [1310, 260, -640, -265]}, title="Result, EUR thousand", highlight="Bridge")
    right = d.page("Bridge is the only shop losing money", source="Accounts 2026")
    right.bars(right.body, shops, {"Result": [1310, 260, -640, 15]}, title="Result, EUR thousand", highlight="Bridge")
    asked = d.page("Only a new lease keeps the four shops open", source="Accounts 2026")
    asked.bars(asked.body, shops, {"Result": [1310, 260, -640, -265]}, title="Result, EUR thousand")
    listed = d.page("Bridge alone makes a loss", source="Accounts 2026")
    listed.table(listed.body, [["Shop", "Result"], ["Quay", "1,310"], ["Mill", "260"], ["Bridge", "−640"], ["Online", "(265)"], ["Total", "(200)"]], total=True)
    assert [w for w in _notes(d, wrong) if "Online" in w and "Bridge" in w]
    assert not [w for p in (right, asked) for w in _notes(d, p) if "title says" in w]
    assert [w for w in _notes(d, listed) if "Bridge and Online" in w]


def test_a_page_with_an_empty_lower_third_gets_a_note_and_no_fault(tmp_path):
    d = Deck()
    p = d.page("Decide in January and tell the landlord", source="Accounts 2026")
    top, low = p.body.rows(1, 2)
    p.numbers(top, ("14 Jan", "board decides"), ("29 Jan", "landlord needs an answer"), ("30 Jun", "lease ends"))
    p.steps(low, *[(f"By {n} January", "The finance team confirms the closing cost, and that the cash at the end of each quarter stays above the limit of the bank") for n in (14, 22, 29)])
    whole = _chart_and_points(d)
    assert d.save(tmp_path / "e.pptx") == []
    assert [w for w in _notes(d, p) if "of the page is empty" in w]
    assert not [w for w in _notes(d, whole) if "empty" in w]


def test_a_long_headline_figure_that_fits_is_no_fault(tmp_path):
    d = Deck()
    p = d.page("Issuer balances at the end of May", source="Debt register, May")
    a, b = p.body.cols(1, 5)
    p.numbers(a, *((f"EUR \u221212,{345 - i:03d}.67m", f"Issuer {i + 1}") for i in range(4)))
    p.bars(b, ["Feb", "Mar", "Apr", "May"], {"All issuers": [-50000, -49700, -49500, -49376.68]}, title="Net debt across all issuers, EUR million")
    assert d.save(tmp_path / "f.pptx") == []


@pytest.mark.parametrize("paper", [None, "A4"])
def test_a_timeline_or_a_comparison_may_stand_alone(tmp_path, paper):
    d = Deck(**({"paper": paper} if paper else {}))
    p = d.page("Three milestones govern the rollout", source="Approved plan, May")
    p.timeline(p.body, ("12 May", "Bank signs", "CFO"), ("1 June", "Lease begins", "Facilities"), ("8 June", "Open", "Operations"))
    q = d.page("Buying costs eight times as much up front", source="Approved plan, May")
    q.compare(q.body, ["Lease", "Buy"], [("Upfront cost", "EUR 0.4m", "EUR 3.2m")])
    assert d.save(tmp_path / "g.pptx") == []


def test_an_option_whose_name_holds_another_keeps_its_own_colour():
    d = Deck()
    d.options("Buy", "Buy later")
    assert d._hue("Buy later") not in (None, d._hue("Buy")) and d._hue("Buy") is not None


def test_a_heading_gives_way_with_the_rows_under_it(tmp_path):
    """This table fitted when headings had 16 points: at 18 in every step it ran out of the page."""
    d = Deck()
    p = d.page("All regions reported a loss", source="Accounts, May 2026")
    p.table(p.body, [["Region", "Result"]] + [(f"Region {i}", f"-{1000 + i:,d}") for i in range(15)], title="Quarterly results " * 7)
    assert d.save(tmp_path / "t.pptx") == []
    gf = next(s for s in d.pages[0].slide.shapes if s.name == "Table")
    assert (gf.top + sum(r.height for r in gf.table.rows)) / 914400 < 6.8


def test_what_fitted_on_a_page_before_fits_now(tmp_path):
    """Columns were cut for 16 points and kept when the rows shrank; and two parts under each other were read as overlapping."""
    d = Deck()
    p = d.page("Operating update", source="Operations report")
    row = ["team team location Operations scheduled", "Ready warranty Maintenance Deployment scheduled Ready under", "approved warranty Maintenance"]
    p.table(p.body, [["Ready", "under", "North"]] + [row] * 12, title="Deployment status")
    p = d.page("The service remains available", source="Service records")
    b = p.body
    p.text(b, "Work finished.", head="Quarterly results " * 7)
    p.text(Box(b.x, b.y + .90, b.w, b.h - .90), *["The rest of the work follows the plan."] * 6, head="Next steps")
    assert d.save(tmp_path / "t.pptx") == []
    gf = next(s for s in d.pages[0].slide.shapes if s.name == "Table")
    assert (gf.top + sum(r.height for r in gf.table.rows)) / 914400 < 6.8


def test_text_on_a_page_of_its_own_making_does_not_grow_into_the_text_below(tmp_path):
    """A shape of the script's own keeps every part where it was put: more space between points ran into the next text."""
    d = Deck()
    p = d.page("Service teams are ready")
    p.slide.shapes.add_shape(1, 11_000_000, 400_000, 300_000, 300_000)
    b = p.body
    p.text(Box(b.x, b.y, 6, b.h), "Site supervisors signed off.", "The help desk opens on Monday.", "The team completed its checks.")
    p.text(Box(b.x, b.y + 1.24, 6, b.h - 1.24), "The next update is on Friday.")
    d.save(tmp_path / "o.pptx")
    one, two = [s for s in d.pages[0].slide.shapes if s.name == "Text"]
    assert one.top + one.height <= two.top + 40_000
    paras = one.text_frame.paragraphs
    assert sum(q.runs[0].font.size.pt * 1.2 + (q.space_after.pt if q.space_after else 0) for q in paras) / 72 < 1.28


def test_beside_a_shape_of_its_own_words_and_tables_take_no_air(tmp_path):
    """The text ran into a caption the script had drawn itself, and a timeline far above its caption made every page of the deck smaller."""
    d = Deck()
    p = d.page("Service teams are ready", source="Plan")
    b = p.body
    p.slide.shapes.add_textbox(int(b.x * 914400), int((b.y + 1.29) * 914400), 4_000_000, 300_000).text_frame.text = "Signed on Friday"
    p.text(Box(b.x, b.y, 6, b.h), "Site supervisors signed off.", "The help desk opens on Monday.", "The team completed its checks.")
    q = d.page("The handover dates are confirmed")
    q.slide.shapes.add_shape(1, 11_000_000, 400_000, 300_000, 300_000)
    q.timeline(Box(b.x, b.y, 3.8, b.h), ("Monday 18 May",), ("Tuesday 9 June",), ("Friday 10 July",))
    q.text(Box(b.x, b.y + 1.1, 3.8, b.h - 1.1), "Dates are confirmed.")
    assert not d.save(tmp_path / "o.pptx")
    one = next(s for s in p.slide.shapes if s.name == "Text")
    assert (one.top + one.height) / 914400 <= b.y + 1.29
    assert one.text_frame.paragraphs[0].runs[0].font.size.pt == 18


@pytest.mark.parametrize("logo", [False, True])
def test_a_chart_put_by_hand_ends_above_the_note_below_it(tmp_path, logo):
    d = Deck()
    p = d.page("North leads the cases", source="Plan")
    b = p.body
    if logo:
        p.slide.shapes.add_shape(1, 11_000_000, 400_000, 300_000, 300_000)
    p.bars(Box(b.x, b.y, 6, b.h), ["North", "South", "East"], {"Cases": [10, 12, 15]}, title="Cases cleared")
    p.text(Box(b.x, b.y + 3.1, 6, 0.45), "East will open on Monday.")
    d.save(tmp_path / "o.pptx")
    chart = next(s for s in p.slide.shapes if s.has_chart)
    assert (chart.top + chart.height) / 914400 <= b.y + 3.1 + 0.01


def test_text_above_a_caption_drawn_by_hand_takes_the_type_that_clears_it(tmp_path):
    d = Deck()
    p = d.page("Service teams are ready", source="Plan")
    b = p.body
    p.slide.shapes.add_textbox(int(b.x * 914400), int((b.y + 0.32) * 914400), 3_000_000, 300_000).text_frame.text = "Signed on Friday"
    p.text(Box(b.x, b.y, 3.25, 1), "The help desk opens on Monday.")
    assert not d.save(tmp_path / "o.pptx")
    one = next(s for s in p.slide.shapes if s.name == "Text")
    assert (one.top + one.height) / 914400 <= b.y + 0.33


def test_text_that_touches_a_caption_already_does_not_grow_into_it(tmp_path):
    d = Deck()
    p = d.page("Service teams are ready", source="Plan")
    b = p.body
    p.slide.shapes.add_textbox(int(b.x * 914400), int((b.y + 0.24) * 914400), 3_000_000, 300_000).text_frame.text = "Signed on Friday"
    p.text(Box(b.x, b.y, 3.25, 1), "The help desk opens on Monday.")
    d.save(tmp_path / "o.pptx")
    assert _sizes(p, "Text") == {16}


@pytest.mark.parametrize("words", ["", "East opens on Monday"])
def test_only_a_shape_with_something_to_read_limits_a_chart(tmp_path, words):
    d = Deck()
    p = d.page("Most cases come from the field", source="Plan")
    b = p.body
    band = p.slide.shapes.add_shape(1, int((b.x - 0.15) * 914400), int((b.y + 2.17) * 914400), int(6.3 * 914400), int(2.8 * 914400))
    band.text_frame.text = words
    p.bars(Box(b.x, b.y, 6, b.h), ["North", "South", "East"], {"Field": [86, 93, 90], "Office": [8, 7, 10]}, title="Cases cleared", stacked=True)
    d.save(tmp_path / "b.pptx")
    chart = next(s for s in p.slide.shapes if s.has_chart)
    assert ((chart.top + chart.height) / 914400 <= b.y + 2.2) is bool(words)


@pytest.mark.parametrize("below", ["photos in a group", "photos", "a plain band"])
def test_text_takes_the_type_that_clears_what_the_script_put_below_it(tmp_path, below):
    d = Deck(font="Arial")
    p = d.page("The team is ready", source="Plan")
    b = p.body
    p.text(Box(b.x, b.y, 3.5, 2), "The help desk opens on Monday.", "The service desk opens on Friday.")
    into = p.slide.shapes.add_group_shape().shapes if below == "photos in a group" else p.slide.shapes
    left, top, wide, high = (int(v * 914400) for v in (b.x, b.y + 0.82, 1.75, 1.3))
    if below == "a plain band":
        into.add_shape(1, left, top, 2 * wide, high)
    else:
        Image.new("RGB", (120, 100), "#234857").save(tmp_path / "photo.png")
        for k in range(2):
            into.add_picture(str(tmp_path / "photo.png"), left + k * wide, top, wide, high)
    d.save(tmp_path / "o.pptx")
    one = next(s for s in p.slide.shapes if s.name == "Text")
    assert (one.top + one.height) / 914400 <= b.y + 0.83


@pytest.mark.parametrize("band", [False, True])
def test_text_beside_a_chart_takes_the_smallest_type_when_only_that_clears_the_photos_below(tmp_path, band):
    d = Deck(font="Arial")
    p = d.page("Most cases come from the field", source="Plan")
    b = p.body
    at = lambda *inches: [int(v * 914400) for v in inches]  # noqa: E731
    if band:
        p.slide.shapes.add_shape(1, *at(b.x, b.y + 1.61, 6, 2.75))
    p.bars(Box(b.x, b.y, 6, b.h), ["North", "South", "East"], {"Field": [86, 93, 90], "Office": [8, 7, 10]}, title="Cases cleared", stacked=True)
    p.text(Box(b.x + 6.55, b.y, 3.05, 2), "The help desk opens on Monday.", "The service desk opens on Friday.")
    Image.new("RGB", (120, 100), "#234857").save(tmp_path / "photo.png")
    p.slide.shapes.add_group_shape().shapes.add_picture(str(tmp_path / "photo.png"), *at(b.x + 6.55, b.y + 0.73, 2.95, 1.3))
    d.save(tmp_path / "o.pptx")
    one = next(s for s in p.slide.shapes if s.name == "Text")
    chart = next(s for s in p.slide.shapes if s.has_chart)
    assert (one.top + one.height) / 914400 <= b.y + 0.74
    assert chart.height / 914400 > 5


@pytest.mark.parametrize("moved", [False, True])
def test_a_group_counts_by_its_members_and_not_by_its_outline(tmp_path, moved):
    """A higher photo in the next column hid the one right under the text, and a band grouped with a photo cut the chart above it."""
    d = Deck(font="Arial")
    p = d.page("Most cases come from the field", source="Plan")
    b = p.body
    at = lambda *inches: [int(v * 914400) for v in inches]  # noqa: E731
    Image.new("RGB", (120, 100), "#234857").save(tmp_path / "photo.png")
    p.bars(Box(b.x, b.y, 6, b.h), ["North", "South", "East"], {"Field": [86, 93, 90], "Office": [8, 7, 10]}, title="Cases cleared", stacked=True)
    p.text(Box(b.x + 6.55, b.y, 3.05, 2), "The help desk opens on Monday.", "The service desk opens on Friday.")
    group = p.slide.shapes.add_group_shape()
    down = 1 if moved else 0
    group.shapes.add_shape(1, *at(b.x, b.y + 1.61 + down, 6, 2.75))
    group.shapes.add_picture(str(tmp_path / "photo.png"), *at(b.x + 6.55, b.y + 0.75 + down, 3.05, 1.5))
    group.shapes.add_picture(str(tmp_path / "photo.png"), *at(b.x + 9.8, b.y + 0.3 + down, 2, 2))
    group.top -= down * 914400
    d.save(tmp_path / "o.pptx")
    one = next(s for s in p.slide.shapes if s.name == "Text")
    chart = next(s for s in p.slide.shapes if s.has_chart)
    assert (one.top + one.height) / 914400 <= b.y + 0.76
    assert chart.height / 914400 > 5


def test_a_group_turned_by_hand_counts_by_its_outline(tmp_path):
    """Where its members stand after the turn is not worked out, so they must not be taken for where they stood before it."""
    d = Deck(font="Arial")
    p = d.page("The pickup routine")
    g = p.slide.shapes.add_group_shape()
    for box in ((2, 6, 1.3, 1.3), (4.45, 4.6, 0.55, 0.8)):
        g.shapes.add_shape(1, *[int(v * 914400) for v in box])
    g.rotation = 90
    p.text(Box(2, p.body.y, 2.42, 4.5), "Show your work badge at the front desk. The site team will mark your name and hand over your order. "
           "Keep your receipt with you and check the order before you leave. If the order is incomplete, go back to the front desk so the team can help you.")
    d.save(tmp_path / "o.pptx")
    one = next(s for s in p.slide.shapes if s.name == "Text")
    assert (one.top + one.height) / 914400 <= 4.45


def test_a_part_is_not_measured_again_for_every_shape_below_it(tmp_path):
    """A table with a dot in every cell, on 24 pages, took eight seconds to save."""
    def measured(dots):
        d = Deck()
        p = d.page("Sites have work pending", source="Log")
        p.table(Box(p.body.x, p.body.y, 9, 3.6), [["Site", "Open"], *[[f"Site {n}", str(n)] for n in range(8)]])
        for i in range(dots):
            p.slide.shapes.add_shape(9, int((p.body.x + 0.2 * (i % 40)) * 914400), int((p.body.y + 0.3 + 0.3 * (i // 40)) * 914400), 90000, 90000)
        part, asked = p.parts[0], []
        high = part.high
        part.high = lambda step: asked.append(step) or high(step)
        d.save(tmp_path / f"{dots}.pptx")
        return len(asked)

    assert measured(120) == measured(40)


def test_the_shapes_of_a_page_are_not_read_again_for_every_part(tmp_path, monkeypatch):
    """Twelve texts beside eighty small shapes took ten times longer to save: every text had all shapes read again."""
    read, each = [], SlideShapes.__iter__                       # by page: another test's thread may be reading a deck of its own
    monkeypatch.setattr(SlideShapes, "__iter__", lambda shapes: read.append(shapes._element) or each(shapes))

    def reads(texts):
        d = Deck()
        p = d.page("The teams are ready", source="Plan")
        for j in range(texts):
            p.text(Box(p.body.x + 2 * (j // 8), p.body.y + 0.62 * (j % 8), 1.75, 0.5), "Actions complete")
        p.slide.shapes.add_shape(1, 11_000_000, 400_000, 300_000, 300_000)
        read.clear()
        d.save(tmp_path / "m.pptx")
        return sum(el is p.slide.shapes._element for el in read)
    few = reads(2)
    assert 0 < few and reads(12) == few


def test_a_timeline_takes_the_size_its_words_fit_at(tmp_path):
    d = Deck()
    p = d.page("The work ends in July", source="Plan")
    p.timeline(p.body, *((f"{i} May", "Implementation") for i in range(1, 8)))
    assert not [w for _, w in d.save(tmp_path / "t.pptx") if "too wide" in w]
    sizes = {r.font.size.pt for s in d.pages[0].slide.shapes if s.name == "Timeline text" for r in s.text_frame.paragraphs[0].runs}
    assert sizes == {16}


def test_a_comparison_in_words_keeps_its_names_and_needs_no_source(tmp_path):
    d = Deck()
    p = d.page("Project TRUE is easier to staff")
    p.compare(p.body, ["TRUE", "FLEX"], [("Staffing", "In-house", "Contractors")], pick=0)
    assert not [w for _, w in d.save(tmp_path / "c.pptx") if "source" in w]
    t = next(s for s in d.pages[0].slide.shapes if s.name == "Table").table
    assert [t.cell(0, c).text for c in range(3)] == ["", "TRUE", "FLEX"]
    d = Deck()
    p = d.page("Both speak the new protocol")
    p.compare(p.body, ["Buy", "Lease"], [("Protocol", "IPv6", "IPv4"), ("Norm", "ISO 27001", "None")], pick=0)
    assert not [w for _, w in d.save(tmp_path / "i.pptx") if "source" in w]
    d = Deck()
    p = d.page("Buying costs less")
    p.compare(p.body, ["Buy", "Lease"], [("Cost", "EUR 0.4m", "EUR 0.6m")], pick=0)
    assert [w for _, w in d.save(tmp_path / "s.pptx") if "source" in w]


@pytest.mark.parametrize("title,told", [("North is the only site losing money in 2026", False), ("North was the only site losing money in 2025", True)])
def test_last_years_losses_say_nothing_about_this_years_title(tmp_path, title, told):
    d = Deck()
    p = d.page(title, source="Accounts")
    p.table(p.body, [["Site", "Result 2025", "Result 2026"], ["North", "-40", "-30"], ["South", "-20", "10"], ["West", "5", "8"]])
    d.save(tmp_path / "y.pptx")
    assert bool([w for _, w in d._advice() if "one alone loses" in w]) is told
