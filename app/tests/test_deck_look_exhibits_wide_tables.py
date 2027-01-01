"""Tables so wide that a word or a figure would break in the middle: told, or drawn in one piece, and right ones that raise nothing."""
import pytest

from deck_look import explained, off_the_page, opened, save, tables
from test_deck_look_exhibits_scatter import _broken, _full
from deck import Deck


def _table(tmp_path, rows, look=None, **more):
    d = Deck(**(look or {}))
    p = d.page("Leeds costs less than the other two in every month", source="Accounts, 2026")
    p.table(p.body, rows, title="Cost by month, EUR", **more)
    faults, remarks = save(d, tmp_path / "t.pptx")
    prs = opened(tmp_path / "t.pptx")
    table, = tables(prs.slides[0])
    return table, _full(faults), prs


BREAKS = {"long heads": [["Site", *["Responsibility"] * 14], ["Leeds", *["yes"] * 14]],
          "billions": [["Site", *[str(2010 + i) for i in range(12)]], ["Leeds", *["1,234,567,890"] * 12]],
          "long names": [["Verantwortlichkeitsbereich", *[f"M{i}" for i in range(14)]], ["Geschaeftsfuehrungssitzung", *["12,345"] * 14]]}


@pytest.mark.parametrize("name", BREAKS)
@pytest.mark.parametrize("look", [{}, {"rtl": True}], ids=["ltr", "rtl"])
def test_a_word_that_breaks_in_its_column_is_told_and_what_fits_is_not(tmp_path, name, look):
    table, faults, prs = _table(tmp_path, BREAKS[name], look)
    assert off_the_page(prs) == [] and bool(_broken(table)) == any("column of" in f for f in faults) and len(faults) <= 1


def test_a_narrow_column_takes_room_from_the_wide_ones(tmp_path):
    rows = [["Site", "What has to be done there before the first of March", *[f"M{i}" for i in range(6)]]] + [[n, "The lease is signed and the hall is cleared for the new machines", *["EUR 1,234,567"] * 6] for n in ("Leeds", "Hull", "York")]
    table, faults, _ = _table(tmp_path, rows)
    assert faults == [] and _broken(table) == []


def test_numbers_of_marked_rows_take_room_and_nothing_breaks(tmp_path):
    d = Deck()
    p = d.page("Leeds costs less than the other two in every month", source="Accounts, 2026")
    p.table(p.body, [["Site", *[f"M{i}" for i in range(14)]], *[[n, *["14,005"] * 14] for n in ("Leeds", "Hull", "York")]], title="Cost by month, EUR", mark=["Leeds", "Hull"])
    explained(p)
    faults, _ = save(d, tmp_path / "m.pptx")
    prs = opened(tmp_path / "m.pptx")
    assert _full(faults) == [] and _broken(tables(prs.slides[0])[0]) == [] and off_the_page(prs) == []


def test_an_address_may_break(tmp_path):
    _, faults, _ = _table(tmp_path, [["Site", "Where", "Mail"], ["Leeds", "https://example.com/" + "a-very-long-path/" * 9, "some.body@" + "example" * 12 + ".com"], ["Hull", "none", "none"]])
    assert faults == []
