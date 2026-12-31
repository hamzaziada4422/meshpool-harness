"""Faults the standing hunt found in edits of workbooks and decks, round 1: each test does what the person did."""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

import openpyxl
import pytest
from pptx import Presentation

from engines.forge import edits
from meshpool_harness.agent import office_mcp_server as S

sys.path.insert(0, str(Path(S.__file__).parents[2] / "defaults" / "skills" / "slides"))
from deck import Deck  # noqa: E402


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    monkeypatch.setattr(S._CALL, "project", str(tmp_path), raising=False)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def edit(name: str, *steps) -> str:
    said, failed = S.edit_office_file(name, list(steps))[:2]
    assert not failed, said
    return said


# ------------------------------------------------------------------------------------------------ figures under a rate

def book(folder, *above):
    """A workbook whose sheet Plan holds `above` in A1:B1, and B1's number format."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Plan"
    if above:
        ws["A1"], ws["B1"], ws["B1"].number_format = above
    wb.save(folder / "plan.xlsx")


def column_b(folder) -> list:
    ws = openpyxl.load_workbook(folder / "plan.xlsx")["Plan"]
    return [(c.value, c.number_format) for c in ws["B"]]


@pytest.mark.parametrize("price, units", [("1,250.5", "300"), ("١٬٢٥٠٫٥", "٣٠٠")])
def test_a_figure_under_a_percentage_is_not_shown_as_one(folder, price, units):
    book(folder)
    edit("plan.xlsx", {"op": "set_range", "sheet": "Plan", "range": "A1:B3",
                       "values": [["Growth", "10%"], ["Price", price], ["Units", units]]})
    (rate, rate_fmt), (p, p_fmt), (u, u_fmt) = column_b(folder)
    assert (rate, p, u) == (0.1, 1250.5, 300)
    assert "%" in rate_fmt and "%" not in p_fmt and "%" not in u_fmt


@pytest.mark.parametrize("step", [
    {"op": "set_cell", "sheet": "Plan", "cell": "B2", "value": "(500)"},
    {"op": "add_row", "sheet": "Plan", "values": ["Loss", "(500)"]},
    {"op": "set_range", "sheet": "Plan", "range": "A2:B2", "values": [["Loss", "(500)"]]}])
@pytest.mark.parametrize("fmt", ["0%", '0.0"%"'])
def test_it_is_the_same_in_every_step_and_under_a_rate_that_was_there(folder, step, fmt):
    book(folder, "Growth", 0.1, fmt)
    edit("plan.xlsx", step)
    value, shown = column_b(folder)[1]
    assert value == -500 and "%" not in shown


def test_a_rate_under_an_amount_is_shown_as_a_rate(folder):
    book(folder)
    edit("plan.xlsx", {"op": "set_range", "sheet": "Plan", "range": "A1:B2",
                       "values": [["Price", "1,250"], ["Growth", "10%"]]})
    assert column_b(folder) == [(1250, "#,##0"), (0.1, "0%")]


def test_a_new_line_among_rates_keeps_their_format_when_it_can_be_a_rate(folder):
    book(folder, "North", 0.12, "0.0%")
    edit("plan.xlsx", {"op": "add_row", "sheet": "Plan", "values": ["South", "0.14"]},
         {"op": "add_row", "sheet": "Plan", "values": ["East", "9%"]})
    assert column_b(folder) == [(0.12, "0.0%"), (0.14, "0.0%"), (0.09, "0.0%")]


def test_formats_that_fit_are_still_taken_from_above(folder):
    for above, typed, want in ((0.1, "12.5%", (0.125, "0%")), (1250, "980", (980, '"€"#,##0'))):
        book(folder, "First", above, want[1])
        edit("plan.xlsx", {"op": "set_cell", "sheet": "Plan", "cell": "B2", "value": typed})
        assert column_b(folder)[1] == want
    wb = openpyxl.load_workbook(folder / "plan.xlsx")         # and a cell made for a rate keeps its own format
    wb["Plan"]["B3"].number_format = "0.0%"
    wb.save(folder / "plan.xlsx")
    edit("plan.xlsx", {"op": "set_cell", "sheet": "Plan", "cell": "B3", "value": "0.2"})
    assert column_b(folder)[2] == (0.2, "0.0%")


# ------------------------------------------------------------------------------------------------ slides

def deck(folder, name="d.pptx", n=6):
    prs = Presentation()
    for i in range(1, n + 1):
        prs.slides.add_slide(prs.slide_layouts[5]).shapes.title.text = f"Slide {i}"
    prs.save(folder / name)


def titles(path) -> list:
    return [s.shapes.title.text for s in Presentation(path).slides]


@pytest.mark.parametrize("steps, want", [
    ([{"op": "delete_slide", "slide": 3}, {"op": "duplicate_slide", "slide": 4}], [1, 2, 4, 5, 5, 6]),
    ([{"op": "delete_slide", "slide": 3}, {"op": "add_slide", "after": 1, "title": "Slide 9"}], [1, 9, 2, 4, 5, 6]),
    ([{"op": "delete_slide", "slide": 6}, {"op": "delete_slide", "slide": 1}, {"op": "duplicate_slide", "slide": 4},
      {"op": "add_slide", "title": "Slide 9"}, {"op": "duplicate_slide", "slide": 1}], [2, 2, 3, 4, 5, 5, 9])])
def test_a_slide_made_after_one_was_deleted_is_the_right_one(folder, steps, want):
    deck(folder)
    edit("d.pptx", *steps)
    assert titles(folder / "d.pptx") == [f"Slide {i}" for i in want]
    names = zipfile.ZipFile(folder / "d.pptx").namelist()
    assert len(names) == len(set(names))


def own_deck(folder):
    """A deck of meshpool's own slide kit: a cover, a divider and two pages."""
    d = Deck()
    d.cover("Shop plan 2027", "For the board")
    d.section("Where we stand")
    for title in ("Sales rose in every shop", "Costs held"):
        p = d.page(title)
        p.bullets(p.body, "One", "Two")
    d.save(str(folder / "own.pptx"))


@pytest.mark.parametrize("after", [None, 0, 1, 2, 3])
def test_a_slide_added_to_a_deck_of_our_own_is_a_page_not_a_cover(folder, after):
    own_deck(folder)
    edit("own.pptx", {"op": "add_slide", "after": after, "title": "What to pack", "body": "One mailer\nOne label"})
    new = next(s for s in Presentation(folder / "own.pptx").slides if s.shapes.title.text == "What to pack")
    assert new.slide_layout.name == "Page"
    assert "One mailer\nOne label" in [s.text_frame.text for s in new.shapes if s.has_text_frame]


@pytest.mark.parametrize("beside, want", [
    ("Title Slide", "Title and Content"), ("Section Header", "Title and Content"), ("Title Only", "Title and Content"),
    ("Two Content", "Two Content")])
def test_the_layout_of_a_slide_added_to_an_ordinary_deck(folder, beside, want):
    prs = Presentation()
    prs.slides.add_slide(next(x for x in prs.slide_layouts if x.name == beside)).shapes.title.text = "First"
    prs.save(folder / "d.pptx")
    edit("d.pptx", {"op": "add_slide", "title": "What to pack", "body": "One mailer"})
    assert Presentation(folder / "d.pptx").slides[1].slide_layout.name == want


# ------------------------------------------------------------------------------------------------ charts

def chart_of(path, slide=0):
    return next(s.chart for s in Presentation(path).slides[slide].shapes if s.has_chart)


def ends(path) -> tuple:
    axis = chart_of(path).value_axis
    return axis.minimum_scale, axis.maximum_scale


@pytest.mark.parametrize("kind, figures, low", [
    ("column", [3.1, 2.6], 0), ("bar", [3.1, None], 0), ("stacked_column", [980, 1010], 0), ("stacked_bar", [0, 5], 0),
    ("column", [3.1, -2.6], None), ("line", [3.1, 2.6], None), ("area", [3.1, 2.6], None)])
def test_columns_and_bars_start_at_zero(folder, kind, figures, low):
    deck(folder, n=1)
    edits.add_chart(str(folder / "d.pptx"), 1, kind, ["2025", "2026"], {"Debt / EBITDA": figures}, 1, 1, 8, 5)
    assert ends(folder / "d.pptx") == (low, None)


def test_new_figures_are_not_cut_off_by_the_axis_of_the_old_ones(folder):
    d = Deck()
    p = d.page("Debt fell")
    p.line(p.body, ["2025", "2026"], {"Debt": [3.1, 2.6]})
    d.save(str(folder / "line.pptx"))
    assert None not in ends(folder / "line.pptx")
    deck(folder, n=1)
    edits.add_chart(str(folder / "d.pptx"), 1, "stacked_column", ["2025", "2026"], {"A": [3, 2], "B": [1, 1]}, 1, 1, 8, 5)

    def give(name, series):
        edit(name, {"op": "set_chart_data", "slide": 1, "categories": ["2025", "2026"], "series": series})
        return ends(folder / name)
    assert None not in give("line.pptx", {"Debt": [3.0, 2.7]})        # they fit: the axis stays as it was made
    assert give("line.pptx", {"Debt": [31, 26]}) == (None, None)
    assert give("d.pptx", {"A": [30, 20], "B": [10, 10]}) == (0, None)
    assert give("d.pptx", {"A": [3, 2], "B": [1, -1]}) == (None, None)
