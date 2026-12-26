"""Growth rates and average lines the deck engine adds by itself (D1 and D3, seen in 0.0.51 and 0.0.52): a rate runs over
the years the labels name, never the number of bars, and an average never contradicts the one the slide states."""
from __future__ import annotations

import pytest
from pptx import Presentation

from engines.forge import chart_auto as CA
from engines.forge import chartforms as CF
from engines.forge.common import label_year, rate_years


@pytest.mark.parametrize("cats, vals, years", [
    (["1980", "2000", "2024"], [80, 120, 178], 44),            # was "+30.5%" a year
    (["2021", "2022", "2023", "2024"], [10, 12, 13, 15], 3),
    (["FY21", "FY23", "FY26E"], [10, 12, 15], 5),
    (["2023", "2025", "2030 target"], [842, 700, 488], None),    # up to a target; was "-16.6%"
    (["2021", "2022", "2023"], [21, 27, 16], None),              # the peak is in the middle; was "-12.7%"
    (["Q1 2024", "Q2 2024", "Q3 2024"], [10, 11, 12], None), (["Q1", "Q2", "Q3"], [10, 11, 12], None),
    (["H1 2023", "H2 2023", "H1 2024"], [10, 11, 12], None),
    (["2023", "2024", "Peers"], [10, 11, 12], None), (["2024", "2023", "2022"], [10, 11, 12], None),
    (["2023", "2024"], [10, 11], None), (["2021", "2022", "2023"], [0, 11, 12], None),
    (["2021", "2022", "2023"], [10, None, 12], None)])
def test_the_years_a_rate_runs_over_are_read_from_the_labels(cats, vals, years):
    assert rate_years(cats, vals) == years


def test_a_label_names_its_year():
    assert [label_year(x) for x in ("2024", "FY24", "FY2024E", "2030 target", "cy 98", 2024)] == [2024, 2024, 2024, 2030, 1998, 2024]
    assert [label_year(x) for x in ("Q1 2024", "2024 Q1", "2024 H2", "24", "Peers", "", "2023/24")] == [None] * 7
    assert CF._years(["FY23", "FY25", "FY28"], 0, 2) == 5


def _texts(tmp_path, chart, **more):
    from engines.forge.render import render
    p = tmp_path / "d.pptx"
    render([{"layout": "chart", "title": "Sales over the years", "chart": chart, **more}], str(p))
    return " | ".join(sh.text_frame.text for s in Presentation(str(p)).slides for sh in s.shapes if sh.has_text_frame)


@pytest.mark.parametrize("cats, vals, shows", [(["1980", "2002", "2024"], [80, 120, 178], "1.8%"), (["1980", "2000", "2024"], [80, 120, 178], ""), (["2023", "2025", "2030 target"], [842, 700, 488], ""),
                                               (["2021", "2022", "2023"], [21, 27, 16], "")])
def test_the_drawn_slide_has_the_right_rate_or_none(tmp_path, cats, vals, shows):
    t = _texts(tmp_path, {"kind": "column", "unit": "$m", "categories": cats, "series": [{"name": "Sales", "values": vals}]})
    assert ("CAGR" in t or "p.a." in t) == bool(shows) and shows in t, t


def test_several_series_get_the_same_rule():
    c = {"kind": "column", "unit": "$m", "categories": ["1980", "2002", "2024"], "series": [{"name": "A", "values": [80, 120, 178]}, {"name": "B", "values": [1, 2, 3]}]}
    assert CA.auto_annotate(c, {"title": "Growth"}).get("cagr")
    assert not CA.auto_annotate({**c, "categories": ["2023", "2025", "2030 target"]}, {"title": "Growth"}).get("cagr")


def test_an_added_average_never_contradicts_the_slide():
    c = {"kind": "column", "categories": ["North", "South", "East", "West"], "series": [{"name": "Score", "values": [6.0, 4.0, 4.5, 4.7]}],
         "highlight_categories": ["North"]}
    assert "4.4" in CA.auto_annotate(c, {"title": "North is well above the average"})["value_line"]["label"]
    assert "value_line" not in CA.auto_annotate(c, {"title": "North leads the company average of 4.2"})
    assert "value_line" in CA.auto_annotate(c, {"title": "North leads the average of 4.4"})
