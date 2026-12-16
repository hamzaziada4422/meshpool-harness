"""0.0.37: the figure gate called the Edita deck's own figures unsourced: an EBITDA margin the workbook keeps as
0.1879, a gap between two values on the page, and a growth rate across the years the page names."""
from engines.forge import deck_gates as G


def test_a_gap_between_two_figures_on_the_page():
    assert G._page_pct(1.4, "1.4", "The exit multiple gives EGP 41.34, within 1.4% of the EGP 40.78 Gordon value")


def test_growth_across_the_years_the_page_names():
    assert G._page_pct(39, "39", "Revenue rose from EGP 4.02bn in FY2020 to EGP 20.92bn in FY2025, +39% a year")


def test_growth_needs_the_years():
    assert not G._page_pct(39, "39", "Revenue rose from EGP 4.02bn to EGP 20.92bn, +39% a year")


def test_an_unrelated_percent_is_not_derived():
    assert not G._page_pct(17, "17", "The exit multiple gives EGP 41.34 against EGP 40.78")
