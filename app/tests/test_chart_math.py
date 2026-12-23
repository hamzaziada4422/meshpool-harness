"""The one reader of dates and the arithmetic behind chart marks (engines/forge/chart_math.py, chart_words.py)."""
from __future__ import annotations

import pytest

from engines.forge import chart_auto as CA
from engines.forge import chart_math as CM
from engines.forge import chart_levels as CL


@pytest.mark.parametrize("a,b,years", [
    ("2023", "2030 target", 7), ("FY24A", "FY30", 6), ("FY2024", "2030E", 6), ("Q1 2020", "2025 Q1", 5),
    ("1Q24", "Q3'26", 2.5), ("H1 2023", "H2 2024", 1.5), ("Jan 2023", "Jul-25", 2.5), ("2022/23", "2025/26", 3),
    ("Year 1", "Year 4", 3), ("\u0662\u0660\u0662\u0660", "\u0662\u0660\u0662\u0665", 5), ("\u0627\u0644\u0631\u0628\u0639 \u0627\u0644\u0623\u0648\u0644 2022", "\u0627\u0644\u0631\u0628\u0639 \u0627\u0644\u0623\u0648\u0644 2025", 3)])
def test_time_between_two_labels(a, b, years):
    assert CM.years_between([a, b], 0, 1) == pytest.approx(years)


@pytest.mark.parametrize("a,b", [("North", "South"), ("Q1", "Q4"), ("2024", "2024 YTD"), ("2015-2020", "2025"), ("2025", "2024"),
                                 ("Q1 2024", "2026"), ("Year 1", "2028"), ("Phase 1", "Phase 3")])
def test_labels_with_no_time_between_them(a, b):
    assert CM.years_between([a, b], 0, 1) is None


@pytest.mark.parametrize("name", ["North", "Marketing", "IT", "Top 3", "5-10%", "Mayor", "Phase 2", "Under 30", "2028 revenue"])
def test_names_are_not_periods(name):
    assert not CM.is_period(name)


def test_a_rate_says_what_it_is():
    say = lambda cats, *v: CM.growth_label(CM.growth(cats, *v, 0, len(cats) - 1))      # noqa: E731
    assert say(["2020", "2025"], 100, 150) == "CAGR +8.4%"
    assert say(["2025", "2030 target"], 763, 488) == "\u22128.6% a year needed"
    assert say(["Q1", "Q2", "Q3"], 100, 121) == "+10.0% a quarter"
    assert say(["Jan 2025", "Feb 2025"], 100, 110) == "+10.0% a month"
    assert say(["2024", "2025"], 100, 112) == "+12.0%"                                 # one year: the change itself


@pytest.mark.parametrize("cats,vals,unit", [
    (["2023", "2024", "2025", "2030 target"], [842, 801, 763, 488], "kt"),             # a target has not happened
    (["2026", "2027", "2028"], [21, 27, 16], "$m"), (["2020", "2021", "2022"], [50, 20, 60], ""),   # a turn between
    (["Q1 2024", "Q2 2024", "Q3 2024"], [1, 2, 3], ""), (["2023", "2024", "2025"], [12, 14, 15], "%"),
    (["Year 1", "Year 2", "Year 3"], [14, 33, 48], "$m"), (["North", "South", "East"], [1, 2, 3], "")])
def test_no_growth_arrow_by_itself(cats, vals, unit):
    assert CM.auto_growth(cats, vals, unit) is None


def test_a_label_the_writer_gave_has_to_be_what_the_bars_give():
    assert CM.change_holds("\u221262%", 1250, 480, 0) and not CM.change_holds("\u221256%", 1250, 480, 0)
    assert CM.change_holds("2.4x", 100, 240, 0) and CM.change_holds("12 months faster", 30, 19, 0)
    assert CM.change_holds("+21%", 4.2, 5.1, 1)                                        # within the bars' own rounding
    assert CM.rate_holds("CAGR 7.5%", ["2023", "2030"], 842, 488, 0, 1, 0)
    assert not CM.rate_holds("CAGR 16.6%", ["2023", "2030"], 842, 488, 0, 1, 0)


def chart(cats, vals, unit="$m", kind="bar", **kw):
    return {"kind": kind, "unit": unit, "categories": cats, "series": [{"name": "Value", "values": vals}], **kw}


def test_a_comparison_whose_figure_is_not_the_bars_gets_no_arrow():
    c = chart(["Alpha", "Gamma", "Beta"], [140, 120, 100])
    assert CA.auto_annotate(c, {"title": "Alpha costs 40% more than Beta"})["delta"] == {
        "from": "Beta", "to": "Alpha", "format": "pct"}
    assert "delta" not in CA.auto_annotate(c, {"title": "Alpha costs 55% more than Beta"})
    assert "delta" not in CA.auto_annotate(c, {"title": "Costs differ", "takeaway": "Alpha costs more than Beta"})


def test_two_bars_in_a_list_are_not_compared():
    c = chart(["Egypt", "Kenya", "Ghana", "Morocco"], [14, 6, 5, 9], "%")
    assert "delta" not in CA.auto_annotate(c, {"title": "Every region beat the plan, with Kenya and Ghana the closest"})
    assert "delta" in CA.auto_annotate(c, {"title": "The gap between Kenya and Egypt is 8 points"})


def test_a_share_of_the_total_gets_no_sum_bracket():
    c = chart(["Labour", "Logistics", "Marketing", "Rent"], [168, 74, 52, 41])
    assert "brackets" not in CA.auto_annotate(c, {"title": "Labour and logistics together make up 72% of cost"})
    assert CA.auto_annotate(c, {"title": "x", "takeaway": "The top two hold $242M"})["brackets"] == [
        {"from": "Labour", "to": "Logistics"}]
    assert "brackets" not in CA.auto_annotate(c, {"title": "x", "takeaway": "The top two hold $260M"})


def test_one_comparing_mark_per_chart():
    c = chart(["Falcon", "Alpha", "Beta", "Gamma"], [12, 9, 10, 11], "x")
    out = CA.auto_annotate(c, {"title": "Falcon trades 3x above Alpha", "takeaway": "The peer average is 10.6x"})
    assert "delta" in out and "value_line" not in out
    assert "value_line" not in CA.auto_annotate(dict(c, brackets=[{"from": "Alpha", "to": "Beta"}]),
                                                {"title": "Falcon trades above the peer average of 10.6x"})


@pytest.mark.parametrize("text,unit", [
    ("Repairs take an average of 12 days longer than before", "days"), ("The average is 12% above last year", "$m"),
    ("Sales reached the target of 12 out of 15 shops", ""), ("Customers stay above the average of 12 years", "$m"),
    ("The programme is above its target of 48", "$m")])
def test_a_figure_about_something_else_is_no_reference_line(text, unit):
    assert CL.reference(text, list("abcd"), [10, 14, 15, 16], unit) is None


def test_a_bridge_highlights_the_step_the_title_names():
    c = chart(["Start", "Price", "Volume", "Cost", "End"], [100, 10, 30, -15, 125], kind="waterfall")
    assert CA.auto_annotate(c, {"title": "Cost took back half of the gain"})["highlight_categories"] == ["Cost"]


def test_the_turn_the_title_names_is_the_bar_to_look_at():
    c = chart(["2026", "2027", "2028"], [21, 27, 16], kind="column")
    assert CA.auto_annotate(c, {"title": "Investment peaks in 2027"})["highlight_categories"] == ["2027"]
    assert "highlight_categories" not in CA.auto_annotate(c, {"title": "Investment has changed since 2026"})


@pytest.mark.parametrize("title,series", [
    ("Online has overtaken retail", "Online"), ("Online and retail both grew", None),
    ("Retail is flat while online grows", None), ("Retail holds steady", None), ("Sales are growing", None)])
def test_the_growth_arrow_is_on_the_one_series_the_title_is_about(title, series):
    c = {"kind": "column", "unit": "$m", "categories": ["2022", "2023", "2024", "2025"], "series": [
        {"name": "Online", "values": [10, 14, 18, 25]}, {"name": "Retail", "values": [18, 19, 20, 22]}]}
    assert (CA.auto_annotate(c, {"title": title}).get("cagr") or {}).get("series") == series


def test_the_difference_arrow_ends_on_the_bar_the_slide_looks_at():
    c = chart(["Enterprise", "Mid-market", "Small business"], [118, 111, 98], "%", highlight_categories=["Small business"])
    d = CA.auto_annotate(c, {"title": "Enterprise retains best while small business trails"})["delta"]
    assert d == {"from": "Enterprise", "to": "Small business"}
