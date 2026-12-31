"""More kinds of charts, the inputs beside those of test_deck_look_exhibits_charts.py: what breaks in the same way, and right
charts that must raise nothing."""
import re

import pytest
from pptx.oxml.ns import qn

from deck_look import (IDS, SIDES, Colours, charts, crossing, drawn_right, faint, items, named, off_the_page, opened, pinned, plain, point_fill,
                       real_series, save, series_name, series_xml, shapes, val, words_over_words, workbook)
import deck as D
from deck import Deck, _slide_items
from test_deck_look_exhibits_charts import MIX, YEARS, _exhibit, _many, _prs


# ------------------------------------------------------------------------------------------------------------- small figures
@pytest.mark.parametrize("values,told", [([0.1, 50, 9e9], "0.1"), ([-0.04, 1200, 3400], "-0.04"), ([0.004, 0.31, 0.62], "0.004"), ([1250, 3e6, 0.3], "0.3")])
@pytest.mark.parametrize("more", [{}, {"across": True}])
def test_no_figure_is_written_as_nothing(tmp_path, values, told, more):
    slide, faults, _ = _exhibit(tmp_path, "bars", ["Leeds", "Hull", "York"], {"Value": values}, title="Value, EUR", **more)
    got = [f for _, f in items(_prs(slide))]
    assert faults == [] and told in got and not {"0", "-0", "0.0", "0.00"} & set(got), got


def test_a_small_figure_beside_a_limit_and_in_a_stack_and_at_the_end_of_a_line_keeps_its_places(tmp_path):
    for part, series, more in [("bars", {"Value": [0.2, 1500, 1500, 1200], "Least": [1600] * 4}, {}), ("bars", {"A": [2000, 900, 0, 1100], "B": [3000, 1, 2, 0.3]}, {"across": True, "stacked": True}),
                               ("line", {"Value": [4000, 1500, 700, 0.3]}, {})]:
        slide, _, _ = _exhibit(tmp_path, part, YEARS, series, title="Value, EUR", **more)
        got = [f for _, f in items(_prs(slide))]
        assert ("0.2" in got or "0.3" in got) and got.count("0") == [v for vs in series.values() for v in vs].count(0), (part, got)


def test_a_sign_that_is_only_written_does_not_make_a_figure_a_hundred_times_larger():
    assert D._say('0"%"', 25) == "25%" and D._say("0%", 0.25) == "25%"
    assert D._finer('0"%"', 0.4) == '0.0"%"' == D._finer('0"%"', 0.41) and D._finer("0%", 0.004) == "0.0%" and D._finer("#,##0", 12) == "#,##0"


def test_a_true_nothing_stays_a_nothing(tmp_path):
    slide, faults, _ = _exhibit(tmp_path, "bars", YEARS, {"Value": [0, 21, 24, 27]})
    assert faults == [] and [f for _, f in items(_prs(slide))] == ["0", "21", "24", "27"]

