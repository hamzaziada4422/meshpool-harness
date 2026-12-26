"""A growth arrow belongs on an amount over real, evenly read periods, and an average never stands in a row of years.
Seen on a real page: the arrow ran over a coverage ratio whose middle bar was an average."""
from __future__ import annotations

from pathlib import Path

import pytest
from pptx import Presentation

from engines.forge import chart_auto as CA

YEARS = ["FY23", "FY24", "FY25", "FY26"]


def column(vals, cats=YEARS, name="Revenue", **more):
    return {"kind": "column", "categories": list(cats), "series": [{"name": name, "values": list(vals)}], **more}


def drawn(tmp_path, chart, design="", **more):
    """What stands on the drawn page, and the names of its shapes."""
    slide = {"archetype": "bar_takeaway", "layout": "chart", "title": "Meridian Foods passes its test in every year", "chart": chart,
             "takeaway": {"text": "Room under the test"}, "bullets": [{"text": "The plan holds in all years"}], **more}
    p = tmp_path / "d.pptx"
    if design == "strict":
        from engines.forge.strict import render_strict
        render_strict([slide], str(p), str(Path(__file__).parents[2] / "testkit" / "masters" / "hrc_master.potx"))
    else:
        from engines.forge.render import render
        render([slide], str(p))
    shapes = [sh for s in Presentation(str(p)).slides for sh in s.shapes]
    return " | ".join(sh.text_frame.text for sh in shapes if sh.has_text_frame), " ".join(sh.name for sh in shapes), shapes


def arrow(names):
    return "Cagr" in names


RATIOS = [column([2.4, 2.1, 1.9, 1.6], name="Interest cover", unit="x"),
          column([2.4, 2.1, 1.9, 1.6], name="DSCR"),                                       # nothing says what it is: no arrow on a guess
          column([18, 19, 21, 24], name="EBITDA margin", unit="%"),
          column([18, 19, 21, 24], name="EBITDA margin"),
          column([148, 160, 171, 185], name="Spread", unit="bps"),
          column([4.6, 4.9, 5.3, 5.8], name="Net initial yield")]


@pytest.mark.parametrize("chart", RATIOS)
def test_no_growth_arrow_over_a_ratio(chart):
    assert CA.growth_years(chart) is None
    for asked in (True, {"from": "FY23", "to": "FY26", "style": "arrow"}):
        said = CA.annotate_slide({"title": "Cover", "chart": {**chart, "cagr": asked}})["chart"]
        assert said["cagr"] is False or chart["series"][0]["name"] == "DSCR"               # asked for, and nothing says it is a ratio


def test_a_page_that_writes_the_value_with_an_x_says_it_is_a_ratio():
    c = column([4, 3, 3, 2], name="Interest cover")
    assert CA.annotate_slide({"title": "Interest cover falls to 2x by FY26", "chart": c})["chart"]["cagr"] is False
    assert CA.annotate_slide({"title": "Stores fall to 2 by FY26", "chart": column([4, 3, 3, 2], name="Stores", measure="count")})["chart"].get("cagr") is not False
    assert CA.annotate_slide({"title": "Fees fall to $2m by FY26", "chart": column([4, 3, 3, 2], name="Fees")})["chart"].get("cagr") is not False


@pytest.mark.parametrize("design", ["", "strict"])
def test_the_drawn_ratio_has_no_arrow_and_the_drawn_amount_has_one(tmp_path, design):
    text, names, _ = drawn(tmp_path, {**RATIOS[0], "cagr": True}, design)
    assert not arrow(names) and "p.a." not in text
    text, names, _ = drawn(tmp_path, column([210, 228, 247, 269], unit="$m", cagr=True), design)
    assert arrow(names) and "8" in text


@pytest.mark.parametrize("cats, vals, years", [
    (["FY23", "FY24", "FY25"], [210, 228, 247], 2), (["2021", "2023", "2025"], [210, 228, 247], 4),
    (["2020", "2024", "2025"], [210, 228, 247], None),                                      # four years, then one, drawn as equal steps
    (["FY23", "FY24-25", "FY26"], [210, 228, 247], None),                                   # one bar for two years
    (["FY23", "Average", "FY25"], [210, 228, 247], None), (["2023", "2024 average", "2025"], [210, 228, 247], None),
    (["FY23", "FY24", "LTM"], [210, 228, 247], None), (["FY23", "FY24", "Total"], [210, 228, 438], None)])
def test_the_periods_are_real_and_evenly_read(cats, vals, years):
    c = column(vals, cats, unit="$m")
    assert CA.growth_years(c) == years
    if not any("verage" in x for x in cats):                                                 # an average leaves the row, and the years stay
        assert (CA.annotate_slide({"title": "Revenue", "chart": {**c, "cagr": True}})["chart"]["cagr"] is not False) == bool(years)


def test_a_price_and_an_amount_per_share_can_grow():
    assert CA.growth_years(column([2.11, 2.34, 2.62, 2.95], name="Earnings per share", unit="$")) == 3
    assert CA.growth_years(column([84.2, 88.1, 91.4, 95.0], name="Average rent per unit, EUR")) == 3


COVER = column([2.4, 2.1, 1.93, 1.6, 1.62], ["FY23", "FY24", "Average", "FY25", "FY26"], name="Interest cover", unit="x", highlight_categories=["Average", "FY26"])


def test_an_average_leaves_the_row_of_years_and_becomes_a_line():
    c = CA.annotate_slide({"title": "Cover", "chart": COVER})["chart"]
    assert c["categories"] == YEARS and c["series"][0]["values"] == [2.4, 2.1, 1.6, 1.62] and c["highlight_categories"] == ["FY26"]
    assert c["value_line"]["value"] == 1.93 and c["value_line"]["label"] == "Average 1.93x"
    assert COVER["categories"][2] == "Average"                                              # the plan itself is not touched
    peers = column([2.4, 2.1, 1.9], ["North", "South", "Average"], name="Cover", unit="x")   # names, not years: a bar beside them is right
    assert CA.annotate_slide({"title": "Cover", "chart": peers})["chart"]["categories"] == peers["categories"]


def test_an_average_of_several_series_goes_under_the_chart():
    two = {"kind": "column", "unit": "$m", "categories": ["2023", "2024", "2025", "3-year average"],
           "series": [{"name": "Revenue", "values": [210, 228, 247, 228.3]}, {"name": "Costs", "values": [150, 160, 170, 160]}]}
    s = CA.annotate_slide({"title": "Revenue and costs", "chart": two})
    assert s["chart"]["categories"] == ["2023", "2024", "2025"] and [len(x["values"]) for x in s["chart"]["series"]] == [3, 3]
    assert any("3-year average" in str(f) and "228.3" in str(f) and "160" in str(f) for f in s["footnotes"])


@pytest.mark.parametrize("design", ["", "strict"])
def test_the_average_is_drawn_as_a_line_beside_the_years(tmp_path, design):
    text, names, shapes = drawn(tmp_path, COVER, design)
    ch = next(sh for sh in shapes if sh.has_chart).chart
    assert [str(c) for c in ch.plots[0].categories] == YEARS and "Average 1.93x" in text and not arrow(names)


UNKNOWN = [("Interest cover", ""), ("DSCR", ""), ("Interest cover", "times"), ("Loan to value", ""), ("Loan to value", "% of value"), ("ROE", ""), ("Taux de marge", ""),
           ("Marge brute", ""), ("هامش الربح", ""), ("Spread", "basis points"), ("Spread", "Basispunkte"), ("Bad loans", "percent"), ("Days sales outstanding", "days"),
           ("Prices", "index")]


@pytest.mark.parametrize("name, unit", UNKNOWN)
def test_what_is_not_known_for_an_amount_or_a_count_gets_no_arrow_asked_or_not(name, unit):
    """An independent reader put these through the old rule, which drew an arrow unless a word of the name was on a list."""
    c = column([8, 9, 11, 12], name=name, unit=unit)
    assert CA.growth_years(c) is None and CA.growth_years(c, asked=True) is None
    assert CA.annotate_slide({"title": "T", "chart": dict(c, cagr=True)})["chart"]["cagr"] is False


@pytest.mark.parametrize("name, more", [("Chiffre d'affaires", {"unit": "M€"}), ("Umsatz", {"unit": "Mio. €"}), ("الإيرادات", {"unit": "مليون ريال"}), ("Rent, EUR", {}),
                                        ("Customers", {"unit": "thousand"}), ("Stores", {"measure": "count"}), ("متاجر", {"measure": "count"})])
def test_a_known_amount_or_count_gets_it_in_any_language(name, more):
    assert CA.growth_years(column([200, 240, 300, 400], name=name, **more)) == 3


@pytest.mark.parametrize("cats", [["2023", "2024", "2025 YTD"], ["2023", "2024", "9M 2025"], ["2023", "2024", "LTM Sep-25"], ["2023", "2024", "2025 budget"]])
def test_a_part_of_a_year_is_no_year(cats):
    assert CA.growth_years(column([10, 12, 15], cats, unit="$m"), asked=True) is None


@pytest.mark.parametrize("vals", [[-20, 10, 30, 60], [60, 30, 10, -20], [-60, -30, -20, -10], [0, 30, 20, 10]])
def test_no_growth_from_or_to_a_loss(vals):
    assert CA.growth_years(column(vals, unit="$m"), asked=True) is None


@pytest.mark.parametrize("name", ["Average", "Moyenne", "Durchschnitt", "المتوسط", "Promedio", "Ø"])
def test_an_average_is_known_by_its_value_in_any_language(name):
    c = CA.annotate_slide({"title": "T", "chart": column([10, 12, 15, 12.3], ["2023", "2024", "2025", name], unit="$m")})["chart"]
    assert c["categories"] == ["2023", "2024", "2025"] and c["value_line"] == {"value": 12.3, "label": f"{name} 12.3"}
    other = CA.annotate_slide({"title": "T", "chart": column([10, 12, 15, 16.1], ["2023", "2024", "2025", name], unit="$m")})["chart"]
    assert len(other["categories"]) == 4 and other["cagr"] is False
