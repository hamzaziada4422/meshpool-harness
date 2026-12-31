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


# ------------------------------------------------------------------------------- a figure of a year, and a source by quarter
QUARTERS = {"air.csv": "USD m,Q1 2025,Q2 2025,Q3 2025,Q4 2025\nRevenue,55.0,61.2,53.5,87.9\nOperating result,-3.0,6.9,20.1,-1.8\n"}


@pytest.mark.parametrize("say,state", [
    ("Revenue grew to USD 257.6m", "traced"), ("Revenue was USD 257.6m in 2025", "traced"), ("Revenue was USD 87.9m in Q4 2025", "traced"),
    ("Revenue was USD 87.9m in 2025", "wrong"), ("Revenue was USD 261.0m in 2025", "wrong"),
])
def test_a_year_is_the_sum_of_its_quarters_and_never_one_of_them(here, say, state):
    t = _trace(QUARTERS, ("words", [say]))
    assert [x.state for x in t.found if x.item.cur] == [state], [(x.state, x.why) for x in t.found]
    if state == "wrong":
        assert "257.6" in t.wrong[0].should and "line 2" in t.wrong[0].why


# ------------------------------------------------------------------------------- growth columns, and a value that moves
@pytest.mark.parametrize("rows", [
    [["", "Open roles", "Heads to add"], ["Sales", "12", "30"], ["Service", "7", "18"]],
    [["", "Market growth", "Our sales growth"], ["2025", "6%", "11%"], ["2024", "4%", "9%"]],
    [["", "Stores", "New stores"], ["North", "120", "9"], ["South", "80", "4"]],
    [["", "Revenue", "EBITDA", "YoY"], ["Alder", "247.7", "44.6", "8.3%"], ["Boreal", "131.9", "21.7", "9.6%"]],
])
def test_columns_of_unlike_things_are_no_growth(here, rows):
    t = _trace(PL, ("table", "Overview", rows))
    assert not t.wrong, _wrong(t)


def test_a_growth_column_over_two_years_is_still_worked_out(here):
    rows = [["EUR m", "2024", "2025", "Change"], ["Revenue", "231.0", "247.7", "7.2%"], ["EBITDA", "41.2", "44.6", "18.3%"]]
    t = _trace(PL, ("table", "Key figures, EUR m", rows))
    assert [x.item.shown for x in t.wrong] == ["18.3%"], _wrong(t)


NOW = {"kpi.csv": "Measure,2025\nCost ratio (%),58.1\nOccupancy (%),70.1\n"}


@pytest.mark.parametrize("say", ["Occupancy rose from 63.8% to 70.1%", "Occupancy: von 63,8 % auf 70,1 %", "Occupancy : de 63,8 % à 70,1 %", "Occupancy: من 63.8% إلى 70.1%"])
def test_the_value_before_is_not_held_against_that_of_today(here, say):
    t = _trace(NOW, ("words", [say]))
    assert not t.wrong, _wrong(t)
    assert any(x.item.shown.startswith("70") and x.state == "traced" for x in t.found), [(x.item.shown, x.state, x.why) for x in t.found]


# ------------------------------------------------------------------------------- shares and ratios
SHOPS = {"shops.csv": "EUR k,Sales,Staff cost,Profit\nGent,400,120,100\nBruges,300,90,45\nLeuven,100,40,30\nTotal,800,250,175\n"}


def test_margins_and_shares_of_each_row_are_worked_out_from_that_row(here):
    _all_traced(_trace(SHOPS, ("table", "Profit margin by shop", [["", "Profit margin"], ["Gent", "25%"], ["Bruges", "15%"], ["Leuven", "30%"]])))
    _all_traced(_trace(SHOPS, ("table", "Staff cost, % of sales", [["", "2025"], ["Gent", "30%"], ["Bruges", "30%"], ["Leuven", "40%"]])))
    _all_traced(_trace(SHOPS, ("table", "Share of sales", [["", "Share of sales"], ["Gent", "50%"], ["Bruges", "37.5%"], ["Leuven", "12.5%"]])))
    t = _trace(SHOPS, ("table", "Profit margin by shop", [["", "Profit margin"], ["Gent", "25%"], ["Bruges", "51%"], ["Leuven", "30%"]]))
    assert [x.item.shown for x in t.wrong] == ["51%"], _wrong(t)
    t = _trace(SHOPS, ("table", "Share of sales", [["", "Share of sales"], ["Gent", "50%"], ["Bruges", "73.5%"], ["Leuven", "12.5%"]]))
    assert [x.item.shown for x in t.wrong] == ["73.5%"] and "800" in t.wrong[0].why, _wrong(t)


@pytest.mark.parametrize("title", ["Gent drags the group down", "If Gent closes, the group earns less", "Sales by shop"])
def test_a_name_in_the_title_does_not_rename_the_rows(here, title):
    t = _trace(SHOPS, ("table", "EUR k", [["", "Sales", "Profit"], ["Bruges", "300", "45"], ["Group", "800", "175"]]), title)
    assert not t.wrong, _wrong(t)


@pytest.mark.parametrize("say", ["Gent makes up 50% of sales", "Gent brings 50% of sales", "Leuven makes up 12.5% of sales"])
def test_makes_up_is_a_share(here, say):
    t = _trace(SHOPS, ("words", [say]))
    assert not t.wrong, _wrong(t)


@pytest.mark.parametrize("say", ["Repair cost is down to 6.6% of sales, from 8.5%", "Repair cost is 6.6% of sales, against 8.5% in 2024", "Repair cost fell to 6.6% of sales vs 8.5%"])
def test_a_share_with_that_of_the_year_before(here, say):
    t = _trace({"r.csv": "EUR k,2024,2025\nSales,20000,25000\nRepair cost,1700,1650\n"}, ("words", [say]))
    assert not t.wrong, _wrong(t)
    assert _states(t)["6.6%"] == "traced", [(x.item.shown, x.why) for x in t.untraced]


@pytest.mark.parametrize("say", ["Six peers trade at CHF 3.0 a share", "Peers: CHF 3.0", "Peer average CHF 3.0"])
def test_the_price_of_the_peers_is_not_ours(here, say):
    t = _trace({"price.md": "The share price is CHF 2.71.\n"}, ("words", [say]))
    assert not t.wrong, _wrong(t)
    assert not t.traced


# ------------------------------------------------------------------------------- other money, other cases, other files
FX = {"fx.csv": "USD m,2024,2025\nRevenue,310.0,342.0\nEBITDA,50.1,61.2\n"}


@pytest.mark.parametrize("say", ["Revenue of USD 342.0m is EUR 316.7m at 1.08", "Revenue in 2025: EUR 316.7m (1.08)", "Revenue in 2025: USD 342.0m (AED 1,256m at 3.6725)"])
def test_a_bare_rate_beside_two_amounts_is_worked_out(here, say):
    _all_traced(_trace(FX, ("words", [say])))


def test_a_rate_that_does_not_fit_is_not_traced(here):
    t = _trace(FX, ("words", ["Revenue of USD 342.0m is EUR 361.7m at 1.08"]))
    assert _states(t)["EUR 361.7m"] != "traced" and _states(t)["1.08"] != "traced"


@pytest.mark.parametrize("say", ["Wages ran EUR 140k over", "Wages were EUR 140k above plan", "Wages overshot the budget by EUR 140k"])
def test_how_far_over_budget(here, say):
    source = {"b.csv": "EUR k,Budget,Actual\nWages,3100,3240\nRent,610,612\n"}
    _all_traced(_trace(source, ("words", [say])))
    assert not _trace(source, ("words", [say.replace("140", "410")])).traced


def test_names_of_a_long_list_that_no_source_has_are_not_traced_by_value(here):
    rows = "".join(f"Alder {i},{1000 + 37 * i % 9000},{2000 + 53 * i % 8000}\n" for i in range(600))
    t = _trace({"sites.csv": "Site,Visitors,Orders\n" + rows}, ("table", "Branches", [["", "Visitors", "Orders"], ["Branch C", "1370", "5021"], ["Branch D", "4182", "2106"], ["Branch E", "2221", "7300"]]))
    assert not t.traced, [(x.item.shown, x.fact and x.fact.quote) for x in t.traced]
    assert not t.wrong, _wrong(t)


# ------------------------------------------------------------------------------- the unit of a cell
def _cell(here, rows, ref, form):
    import deck
    K.write_files(".", {"b.xlsx": K.Book({"S": rows})})
    return str(deck.Deck().figures({"x": ("b.xlsx", ref, form)})["x"])


@pytest.mark.parametrize("rows,ref", [
    ([["EUR m"], ["Plant", "Tonnes (000)", "Sales 2025"], ["Total", 1679, 257.6]], "S!C3"),
    ([["EUR m unless stated"], ["Plant", "Pay (EUR k)", "Sales 2025"], ["Total", 61, 257.6]], "S!C3"),
    ([["EUR m", "Sales 2025", "Volume (000 t)"], ["Total", 257.6, 1679]], "S!B2"),
    ([["EUR k"], ["Plant", "Heads", "Sales 2025 (EUR m)"], ["Total", 12, 257.6]], "S!C3"),
])
def test_the_unit_of_another_column_is_not_that_of_the_cell(here, rows, ref):
    assert _cell(here, rows, ref, "EUR 0.0m") == "EUR 257.6m"


def test_two_notes_that_differ_ask_for_the_unit(here):
    with pytest.raises(ValueError, match="two different things"):
        _cell(here, [["EUR m"], ["EUR k"], ["Plant", "Sales 2025"], ["Total", 257.6]], "S!B4", "EUR 0.0m")
