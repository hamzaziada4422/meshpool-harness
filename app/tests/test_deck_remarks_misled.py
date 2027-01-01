import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP / "defaults" / "skills" / "slides"))
from deck import Deck, _chart_says_nothing_new, _figure_told_thrice, _measures_left_out, _money_without_currency  # noqa: E402


@pytest.mark.parametrize("last, expected", [("Repairs cost 4.5m", 1), ("Repairs cost EUR 4.5m", None),
                                           ("Repairs cost 4.5m TRY", None), ("Repairs cost €4.5m", None), ("Repairs are due", None),
                                           ("Repairs cost ALL 4.5m", None), ("Repairs cost 4.5m TOP", None)])
def test_currency_remark_keeps_the_threshold_and_named_currency(last, expected):
    d = Deck()
    p = d.page("Annual spending")
    p.bullets(p.body, "Rent cost 1.2m", "Power cost 2.3m", "Materials cost 3.4m", "Delivery cost 4.2m", last)
    assert _money_without_currency(d.pages) == expected


@pytest.mark.parametrize("headlines", [
    (("12k tonnes", "Delivered"), ("4k members", "Enrolled"), ("21k tonnes", "Stored"), ("7k members", "Renewed"), ("3k tonnes", "Shipped")),
    (("12k", "Tonnes delivered"), ("4k", "Members enrolled"), ("21k", "Tonnes stored"), ("7k", "Members renewed"), ("3k", "Tonnes shipped")),
    (("4k members", "Enrolled"), ("21k members", "Eligible"), ("7k members", "Renewed"), ("3k members", "Left"), ("6k members", "Joined")),
])
def test_currency_remark_ignores_headline_counts(headlines):
    d = Deck()
    p = d.page("Deliveries and enrollments")
    top, bottom = p.body.rows(1, 1)
    p.numbers(top, *headlines[:3])
    p.numbers(bottom, *headlines[3:])
    assert _money_without_currency(d.pages) is None


@pytest.mark.parametrize("last", ["Staff costs 4.5m", "4.5m staff costs", "We try to keep repair costs below 4.5m", "MAD and TRY are mentioned; repairs cost 4.5m",
                                  "Repairs cost usd 4.5m", "We list all the costs; repairs cost 4.5m",
                                  "Repairs cost 4.5m. The mad rush sent costs to the top."])
def test_currency_remark_counts_costs_without_a_currency(last):
    d = Deck()
    p = d.page("Annual spending")
    p.bullets(p.body, "Rent cost 1.2m", "Power cost 2.3m", "Materials cost 3.4m", "Delivery cost 4.2m", last)
    assert _money_without_currency(d.pages) == p.n


def test_currency_remark_skips_both_ends_of_a_range_with_a_unit():
    d = Deck()
    p = d.page("Loads and spending")
    p.bullets(p.body, "Rent cost 1.2m", "Power cost 2.3m", "Materials cost 3.4m", "Delivery cost 4.2m", "We expect 12-15k tonnes")
    assert _money_without_currency(d.pages) is None


def _comparison(names):
    d = Deck()
    d._blob = "\n".join(f"{name} | {v} | {v + 12} | {v + 27}" for name, v in zip(names, (14, 36, 58, 62)))
    p = d.page("Loads by yard")
    p.bars(p.body, names, {"Loads": [14, 36, 58, 62]})
    return _measures_left_out(d, d.pages)


@pytest.mark.parametrize("name", ["May", "Jun", "Sept", "Jan 26", "March", "Yard 28"])
def test_comparison_remark_skips_dates_and_names_with_digits(name):
    assert _comparison([name, "Birch Yard", "Pine Yard", "Maple Yard"]) is None


def test_comparison_remark_checks_other_measures_for_plain_names():
    names = ["Elm Yard", "Birch Yard", "Pine Yard", "Maple Yard"]
    assert _comparison(names) == (1, names)


def test_comparison_remark_keeps_names_that_begin_like_months():
    names = ["Maygrove Yard", "Junction Yard", "Marketing Yard", "Decor Yard"]
    assert _comparison(names) == (1, names)


@pytest.mark.parametrize("words, expected", [
    (("Yield rose by 26%", "The gain was 26%", "A gain of 26%"), "26%"),
    (("We lost EUR 4.4m", "The loss was EUR 4.4m", "Losses totalled EUR 4.4m"), "EUR 4.4m"),
    (("We shipped 1,200", "The target was 1,200", "Orders hit 1,200"), "1,200"),
    (("Spend fell by EUR 4.4m", "Savings were EUR 4.4m", "Costs fell"), ""),
    (("In 2037 records changed", "In 2037 the lease ended", "In 2037 the yard closed"), ""),
    (("Signed on 14 March", "Revised on 14 March", "Filed on 14 March"), ""),
    (("We added 7 staff", "We trained 7 staff", "We kept 7 staff"), ""),
    (("See page 120 for details", "Read page 120 for terms", "Open page 120 for dates"), ""),
    (("Phase 120 starts", "Phase 120 ends", "Phase 120 closes"), ""),
    (("We hired 120 staff", "We bought 120 desks", "We moved 120 crates"), ""),
    (("We saw 120 in the tent", "We had 120 in the shed", "We kept 120 in the yard"), ""),
    (("We hired 1,200 staff", "We bought 1,200 desks", "We moved 1,200 crates"), ""),
    (("We trained 1 200 staff", "The first shift had 200 staff", "The second shift had 200 staff"), ""),
    (("There are 1,150 free bench hours", "The yard has 1,150 hours", "Use 1,150 hours first"), "1,150"),
    (("Rent is 1,310,400 EUR a year", "It was 1,310,400 vs 1,290,000", "EUR 1,310,400 is due"), "1,310,400 EUR"),
    (("Closing costs £0.72m", "The loss is £0.72m", "Exactly £0.720m is lost"), "£0.72m"),
    (("Share fell to 0.725%", "It was 0.725% in the yard", "At 0.725% it holds"), "0.725%"),
])
def test_figure_remark_keeps_qualified_repeats_and_skips_other_numbers(words, expected):
    d = Deck()
    p = d.page(words[0])
    p.bullets(p.body, *words[1:])
    assert _figure_told_thrice(p) == expected


@pytest.mark.parametrize("count, noun", [(120, "staff"), (12, "pens")])
def test_figure_remark_counts_the_same_bare_number_and_noun_on_the_slide(count, noun):
    d = Deck()
    p = d.page(f"We counted {count} {noun}")
    top, bottom = p.body.rows(1, 1)
    p.numbers(top, (str(count), noun))
    p.bullets(bottom, f"We still have {count} {noun.upper()}.")
    assert _figure_told_thrice(p) == f"{count} {noun}"


def _bars(names, values):
    d = Deck()
    p = d.page("Loads dropped on the east sequence")
    top, bottom = p.body.rows(1, 1)
    p.bars(top, names, {"Loads": values}, title="Loads by yard")
    return p, bottom


def test_chart_remark_keeps_short_and_repeated_charts():
    names = ["Birch Yard", "Pine Yard", "Maple Yard"]
    p, _ = _bars(names[:2], [31, 19])
    assert _chart_says_nothing_new(p)

    p, bottom = _bars(names, [31, 19, 13])
    p.table(bottom, [["Yard", "Rank", "Loads"], *zip(names, [1, 2, 3], [31, 19, 13])])
    assert _chart_says_nothing_new(p)

    p, bottom = _bars(names, [31, 19, 13])
    p.numbers(bottom, *[(str(value), name) for name, value in zip(names, [31, 19, 13])])
    assert _chart_says_nothing_new(p)


def test_two_bars_over_the_whole_page_are_its_comparison():
    d = Deck()
    p = d.page("The offer pays 9.1 times EBITDA, and peers trade at 7.7 times")
    p.bars(p.body, ["Peers", "Offer"], {"Multiple": [7.7, 9.1]}, title="Value to EBITDA, times")
    assert not _chart_says_nothing_new(p)
    p = d.page("The offer pays 9.1 times EBITDA")
    p.bars(p.body, ["Offer"], {"Multiple": [9.1]}, title="Value to EBITDA, times")
    assert _chart_says_nothing_new(p)


def test_chart_remark_keeps_a_chart_that_plots_the_ranks_in_the_table():
    d = Deck()
    p = d.page("The yards changed places")
    top, bottom = p.body.rows(1, 1)
    names, ranks = ["Birch Yard", "Pine Yard", "Maple Yard"], [1, 2, 3]
    p.bars(top, names, {"Rank": ranks}, title="Yard standings")
    p.table(bottom, [["Yard", "Rank"], *zip(names, ranks)])
    assert _chart_says_nothing_new(p)


@pytest.mark.parametrize("heading, transposed", [("Rank", False), ("#", False), ("Rank", True)])
def test_chart_remark_ignores_positions_in_a_ranking_table(heading, transposed):
    names = ["Birch Yard", "Pine Yard", "Maple Yard"]
    p, bottom = _bars(names, [3, 2, 1])
    rows = [["Yard", heading], *zip(names, [1, 2, 3])]
    p.table(bottom, list(zip(*rows)) if transposed else rows)
    assert not _chart_says_nothing_new(p)


def test_chart_remark_is_silent_for_an_empty_table():
    p, bottom = _bars(["Birch Yard", "Pine Yard", "Maple Yard"], [31, 19, 13])
    p.made.append(("table", bottom, {"rows": []}))
    assert not _chart_says_nothing_new(p)


@pytest.mark.parametrize("named", ["Costs in EUR m", "All amounts in USD", "Costs, million euros", "Paid in pounds"])
def test_a_currency_named_away_from_the_amounts_is_named(named):
    d = Deck()
    p = d.page("Annual spending")
    top, bottom = p.body.rows(1, 1)
    p.table(top, [["Yard", named], ["Birch", "4.5"]])
    p.bullets(bottom, "Rent cost 1.2m", "Power cost 2.3m", "Materials cost 3.4m", "Delivery cost 4.2m", "Repairs cost 4.5m")
    assert _money_without_currency(d.pages) is None
