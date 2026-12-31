"""What the third review of the check of the figures found (defaults/skills/slides/deck.py). All companies and figures are invented."""
import deck_trace_cases as K
import pytest
from test_deck_trace_breaker import _trace, _wrong, here          # noqa: F401 (a fixture)

PL = {"pl.csv": "EUR m,2023,2024,2025\nRevenue,212.4,231.0,247.7\nEBITDA,33.9,41.2,44.6\n"}


def _states(t):
    return {x.item.shown: x.state for x in t.found}


def _all_traced(t):
    assert not t.wrong, _wrong(t)
    assert not t.untraced, [(x.item.shown, x.item.label, x.why) for x in t.untraced]


# ------------------------------------------------------------------------------- the year before in brackets
@pytest.mark.parametrize("said", [
    "Revenue rose to EUR 247.7m in 2025 (2024: EUR 231.0m).", "Revenue was EUR 247.7m in 2025 (previous year: EUR 231.0m).", "Revenue: EUR 247.7m (2024: 231.0m)", "2025 revenue: EUR 247.7m; 2024: EUR 231.0m",
    "Revenue 2025/2024: EUR 247.7m / EUR 231.0m", "In 2025 revenue reached EUR 247.7m (prior year EUR 231.0m), up 7.2%.", "Revenue for 2025 of EUR 247.7m (EUR 231.0m) was in line with the plan.",
])
def test_a_report_with_the_year_before_in_brackets_traces_both(here, said):
    source = {"report.md": f"# Annual report 2025\n\n{said}\n"}
    _all_traced(_trace(source, ("table", "Key figures, EUR m", [["", "2024", "2025"], ["Revenue", "231.0", "247.7"]])))
    _all_traced(_trace(source, ("words", ["Revenue in 2024 was EUR 231.0m"])))
    t = _trace(source, ("words", ["Revenue in 2025 was EUR 231.0m"]))
    assert not t.traced, "the year before was traced as this year"


@pytest.mark.parametrize("head", ["2025 (2024)", "2025 (previous year)", "2025 (vs 2024)", "2025 (py)", "2025 / 2024", "2025, last year in brackets"])
def test_a_column_with_two_years_holds_both(here, head):
    _all_traced(_trace(PL, ("table", "Key figures, EUR m", [["", head], ["Revenue", "247.7 (231.0)"], ["EBITDA", "44.6 (41.2)"]])))


def test_a_wrong_figure_of_the_year_before_in_brackets_is_still_named(here):
    t = _trace(PL, ("table", "Key figures, EUR m", [["", "2025 (2024)"], ["Revenue", "247.7 (213.0)"], ["EBITDA", "44.6 (41.2)"]]))
    assert [x.item.shown for x in t.wrong] == ["213.0"], _states(t)
    t = _trace(PL, ("words", ["Revenue 2025: EUR 247.7m (2024: EUR 213.0m)"]))
    assert [x.item.shown for x in t.wrong] == ["EUR 213.0m"], _states(t)


def test_a_rate_or_other_money_in_brackets_is_not_the_year_before(here):
    t = _trace({"fx.csv": "USD m,2024,2025\nRevenue,310.0,342.0\n"}, ("words", ["Revenue in 2025: USD 342.0m (EUR 316.7m)", "Revenue of USD 342.0m (1.08) in 2025"]))
    assert not t.wrong, _wrong(t)
    assert {"EUR 316.7m", "1.08"} <= {x.item.shown for x in t.untraced}
