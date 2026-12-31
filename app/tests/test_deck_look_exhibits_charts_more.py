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


# -------------------------------------------------------------------------------------------------------- shares of a whole
def test_shares_that_were_given_as_shares_stay_as_they_are_with_their_rounding(tmp_path):
    given = {"Rent": [30.1, 33.3, 25], "Staff": [50, 33.3, 25], "Energy": [20, 33.3, 50]}                                  # 100.1, 99.9 and 100
    slide, faults, remarks = _exhibit(tmp_path, "bars", YEARS[:3], given, title="Mix of cost", stacked="100%")
    assert (faults, remarks) == ([], []) and dict(real_series(charts(slide)[0])) == given
    assert sorted(f for _, f in items(_prs(slide))) == sorted(f"{v:.1f}%" for vs in given.values() for v in vs)          # and no total of 100.1%
    slide, faults, _ = _exhibit(tmp_path, "bars", YEARS[:2], {"Rent": [0.29, 0.4], "Staff": [0.71, 0.6]}, title="Share of cost, %", stacked="100%", fmt="0%")
    assert faults == [] and dict(real_series(charts(slide)[0])) == {"Rent": [0.29, 0.4], "Staff": [0.71, 0.6]} and [f for _, f in items(_prs(slide))] == ["29%", "40%", "71%", "60%"]


def test_a_part_that_never_changes_is_a_part_of_the_whole_and_no_limit(tmp_path):
    slide, faults, _ = _exhibit(tmp_path, "bars", YEARS, {"Rent": [30, 30, 30, 30], "Staff": [50, 48, 45, 41], "Energy": [20, 22, 25, 29]}, title="Share of cost, %", stacked="100%")
    chart = charts(slide)[0]
    assert faults == [] and len(chart._chartSpace.findall(".//" + qn("c:barChart") + "/" + qn("c:ser"))) == 3 and chart._chartSpace.find(".//" + qn("c:lineChart")) is None


@pytest.mark.parametrize("fmt", ["", "0", "0.0", "0%", '0"%"', "EUR 0.0m", "#,##0"])
def test_shares_are_never_written_as_money(tmp_path, fmt):
    slide, faults, _ = _exhibit(tmp_path, "bars", ["2022", "2023"], {"Rent": ["EUR 3m", "EUR 4m"], "Staff": ["EUR 9m", "EUR 4m"]}, title="Share of cost, %", stacked="100%", fmt=fmt)
    got = [plain(i.shown) for i in _slide_items(_prs(slide))]
    assert faults == [] and [re.sub(r"\.0|%", "", g) for g in got] == ["25", "50", "75", "50"], got
    assert {i.unit for i in _slide_items(_prs(slide))} == {"%"}


def test_twelve_parts_and_a_wrong_length_and_one_part(tmp_path):
    many = {f"Part {c}": [i + 1.0, 14.0 - i, 6.0] for i, c in enumerate("ABCDEFGHIJKL")}
    slide, _, _ = _exhibit(tmp_path, "bars", YEARS[:3], many, title="Share of cost, %", stacked="100%")
    assert all(sum(c) == pytest.approx(100, abs=1e-6) for c in zip(*dict(real_series(charts(slide)[0])).values()))
    with pytest.raises(ValueError, match="Rent.*4 values for 3 names"):
        _exhibit(tmp_path, "bars", YEARS[:3], {"Rent": [1, 2, 3, 4], "Staff": [1, 2, 3]}, title="Share of cost, %", stacked="100%")
    slide, faults, _ = _exhibit(tmp_path, "bars", ["Rent", "Staff", "Energy"], {"Share": [25, 45, 30]}, title="Share of cost, %", stacked="100%")
    assert faults == [] and real_series(charts(slide)[0]) == [("Share", [25, 45, 30])]                                   # the bars are the parts


def test_shares_of_a_table_with_a_total_are_traced_to_it(tmp_path):
    from openpyxl import Workbook
    book = Workbook()
    for row in (["Cost by kind, EUR m", 2022, 2023, 2024], ["Rent", 3, 4, 5], ["Power", 9, 7, 6], ["Total", 12, 11, 11]):
        book.active.append(row)
    book.save(tmp_path / "cost.xlsx")
    for wrong in (False, True):
        d = Deck()
        d.given(str(tmp_path / "cost.xlsx"))
        p = d.page("Rent takes a larger share of the cost in each year", source="Accounts 2024")
        p.bars(p.body, [2022, 2023, 2024], {"Rent": [3, 4, 5], "Power": [9, 7, 6 + 2 * wrong]}, title="Share of cost, %", stacked="100%")
        save(d, tmp_path / "x.pptx")
        assert len(d._trace.traced) == (4 if wrong else 6), d._trace.untraced


def test_a_part_of_a_stack_that_never_changes_is_no_limit(tmp_path):
    """It was drawn as a dashed line across the columns and left out of the total over them."""
    for flat in ("Post", "Rent"):
        slide, faults, _ = _exhibit(tmp_path, "bars", YEARS, {flat: [2, 2, 2, 2], "Staff": [5, 5, 6, 6]}, title="Cost, EUR m", stacked=True)
        chart = charts(slide)[0]
        assert faults == [] and len(chart._chartSpace.findall(".//" + qn("c:barChart") + "/" + qn("c:ser"))) == 2 and dict(real_series(chart))["Total"] == [7, 7, 8, 8]
    for limit in ({"Most we may spend": [9] * 4}, {"Budget": [4] * 4}, {"Capacity": [8] * 4}, {"الحد الأعلى": [9] * 4}, {"Loan": [12] * 4}):
        slide, faults, _ = _exhibit(tmp_path, "bars", YEARS, {"Rent": [3, 3, 4, 4], "Staff": [5, 5, 6, 6], **limit}, title="Cost, EUR m", stacked=True)
        assert faults == [] and len(charts(slide)[0]._chartSpace.findall(".//" + qn("c:barChart") + "/" + qn("c:ser"))) == 2
