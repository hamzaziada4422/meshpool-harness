"""0.0.34: long titles cut to their lead clause, half-empty charts drawn as figures, figure slides and hub cycles
offered to the library, layouts with another meaning kept off, short bar charts fill their column."""
import re

from engines.forge import library_pick as LP
from engines.forge import parts as PT
from engines.forge import render as R


def test_long_title_is_cut_to_a_clause_that_keeps_its_figure():
    t = ("Groundwater decline has accelerated in 30% of regional aquifers, and rapid drops are most common in dry "
         "regions with extensive cropland irrigation")
    assert R._short_title(t, 11.11) == "Groundwater decline has accelerated in 30% of regional aquifers"


def test_short_title_is_kept_and_a_list_is_never_cut_in_two():
    assert R._short_title("Revenue grew 12% in 2025 as volumes recovered", 11.11) == ""
    t = "EBITDA margin expands from 18% to 24% by 2030, driven by pricing, mix and lower input costs across all plants"
    assert R._short_title(t, 11.11) == "EBITDA margin expands from 18% to 24% by 2030"


def test_title_cut_switch(monkeypatch):
    monkeypatch.setenv("MH_TITLE_WORDS", "40")
    assert R._short_title("Plants return 99% of the water they draw up to the air, so forests and crops shape the "
                          "water cycle", 11.11) == ""


def test_two_bars_one_zero_is_drawn_as_the_figure():
    c = {"kind": "column", "categories": ["Land plants", "Oceans"], "series": [{"name": "Share", "values": [99, 0]}],
         "unit": "%"}
    assert any("zero" in p for p in R.chart_problems(c))
    items = R.stat_stack(c)["items"]
    assert len(items) == 1 and items[0]["value"].startswith("99")


def test_bar_chart_may_grow_only_as_far_as_its_bars_are_drawn(monkeypatch):
    """0.0.41: a bar chart's region grows no further than the frame its bars are drawn in (R._chart_box keeps bars a
    set thickness); a region 2in taller than its chart left a hole under it."""
    part = {"type": "chart", "chart": {"kind": "bar", "categories": [f"A long category label number {i}" for i in range(6)],
                                       "series": [{"name": "x", "values": [48, 40, 37, 20, 15, 12]}]}}
    lo, nat, hi = PT.measure(part, 7.0, "editorial")
    drawn = R._chart_box("bar", 6, 1, 0, 0, 7.0, 99)[3]
    assert lo == nat and nat <= hi <= max(nat, drawn) + 0.01
    monkeypatch.setenv("MH_BAR_GROW", "0")
    assert PT.measure(part, 7.0, "editorial")[2] == PT.measure(part, 7.0, "editorial")[1]


def test_figure_slide_reads_as_figures_with_the_value_apart():
    s = {"archetype": "grid", "layout": "halves", "title": "t",
         "parts": [{"type": "stats", "items": [{"value": "30%", "label": "of aquifers"},
                                               {"value": "170,000", "label": "wells"}]},
                   {"type": "text", "lead": "Why it matters", "bullets": ["one", "two"]}]}
    kind, units, side = LP.units_of(s)
    assert kind == "figures" and units[0]["value"] == "30%" and units[0]["head"] == "of aquifers"
    assert side["bullets"][-2:] == ["one", "two"]          # 0.0.34: a lead share is a dot grid; the other figures
    assert side["bullets"][0]["text"] == "170,000: wells"  # lead the notes beside it


def test_hub_cycle_is_offered_and_meanings_are_kept_apart():
    s = {"archetype": "cycle", "title": "t", "center": "Water cycle",
         "steps": [{"title": f"Step {i}", "text": "x"} for i in range(5)]}
    assert LP.units_of(s)[0] == "cycle"
    assert LP.OFF_MEANING["summary"].search("diagrams pyramids core elements")
    assert LP.OFF_MEANING["figures"].search("team introductions contact")
    assert not LP.OFF_MEANING["text"].search("text boxes")
