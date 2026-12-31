"""P35: a title's "most" or "half" is held against a bar only when that bar is certainly what has the share."""
import pytest

from engines.forge import quantifiers as Q

SPLIT = {"kind": "column", "categories": ["2021", "2022", "2023", "2024", "2025"],
         "series": [{"name": "Retail", "values": [40, 46, 52, 60, 70]}, {"name": "SME", "values": [10, 14, 20, 28, 40]}]}
WITH_TOTAL = dict(SPLIT, series=SPLIT["series"] + [{"name": "Total", "values": [50, 60, 72, 88, 110]}])
WAIT = {"kind": "bar", "categories": ["Desk", "Waiting room", "Nurse", "Doctor"], "series": [{"name": "Minutes", "values": [6, 31, 9, 12]}]}
SALES = {"kind": "bar", "categories": ["Retail", "SME", "Export"], "series": [{"name": "Revenue", "values": [40, 35, 25]}]}
STATUS = {"kind": "stacked_bar", "categories": ["North", "South"], "series": [
    {"name": "Green", "values": [5, 4]}, {"name": "Amber", "values": [3, 3]}, {"name": "Red", "values": [2, 3]}]}


@pytest.mark.parametrize("chart, title", [
    (WAIT, "Most of the wait happens before the nurse calls"),                       # desk and waiting room: 37 of 58
    (WAIT, "Half the wait is gone before the nurse"),
    (WAIT, "Most of the wait falls between desk and nurse"),
    (WAIT, "Most patients are happy with the nurse"),
    (SPLIT, "Retail and SME drove nearly all of the growth"),                        # together
    (SPLIT, "Price, volume, and Retail drove most of the growth"),
    (SPLIT, "In 2023, Retail drove most of the growth"),                             # 6 of 12: not the whole run
    (SPLIT, "SME drove most of the growth in 2025"),                                 # 12 of 22
    (SPLIT, "Revenue grew 22 in 2025, and SME drove most of that growth"),
    (SPLIT, "Retail contributed most of the growth after the merger"),
    (SPLIT, "Retail drove nearly all of the growth, but only until 2022"),
    (WITH_TOTAL, "SME drove half of the growth"),                                    # the total is no third part
    (WITH_TOTAL, "Retail drove more than a third of the growth"),
    (SALES, "Retail drove most of the growth"),                                      # the chart shows no growth
    (SALES, "Retail brings a quarter of the revenue"),                               # the chart may leave some of it out
    (STATUS, "Most projects in Cairo are red"),
    (STATUS, "In Cairo, most projects are red"),
    (STATUS, "Most projects are red, but only in Cairo"),
    (STATUS, "Most projects are not red"),
    (STATUS, "Most projects are red or late"),
])
def test_nothing_is_said_when_the_bar_is_not_certainly_the_subject(chart, title):
    assert Q.title_issues(title, chart) == []


@pytest.mark.parametrize("chart, title, how", [
    (WAIT, "Nurse takes most of the minutes", "Nurse is 9 of 58"),
    (WAIT, "Most of the minutes are Nurse", "Nurse is 9 of 58"),
    (SALES, "Export brings most of the revenue", "Export is 25 of 100"),
    (STATUS, "Costs fell by a tenth, and most projects are red", "Red is"),
    (SPLIT, "Retail drove most of the growth", "30 of the 60"),
    (SPLIT, "Revenue grew 22 in 2025; Retail drove most of that growth", "30 of the 60"),
])
def test_a_bar_that_is_the_subject_is_still_held_to_its_share(chart, title, how):
    got = Q.title_issues(title, chart)
    assert len(got) == 1 and how in got[0], got
