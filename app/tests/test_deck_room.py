"""A page uses the room it has. Type stood at 16 points and rows at a third more than they need, so three good points left half
a page blank, and save() then asked for more words: pages told one figure three times to fill up (28 Dec 2026)."""
import sys
from pathlib import Path

from pptx.enum.dml import MSO_THEME_COLOR as TC

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP / "defaults" / "skills" / "slides"))
from deck import Deck  # noqa: E402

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
