"""What the third review of the check of the figures found (defaults/skills/slides/deck.py). All companies and figures are invented."""
import deck_trace_cases as K
import pytest
from test_deck_trace_breaker import D, _trace, _wrong, here          # noqa: F401 (a fixture)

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
    ("Revenue was USD 87.9m in 2025", "untraced"), ("Revenue was USD 261.0m in 2025", "untraced"),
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
    assert not t.wrong and [x.item.shown for x in t.untraced] == ["18.3%"] and "8.3%" in t.untraced[0].why, _states(t)          # worked out, so it is asked about and not called wrong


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
    assert not t.wrong and [x.item.shown for x in t.untraced] == ["51%"], _states(t)
    t = _trace(SHOPS, ("table", "Share of sales", [["", "Share of sales"], ["Gent", "50%"], ["Bruges", "73.5%"], ["Leuven", "12.5%"]]))
    assert not t.wrong and [x.item.shown for x in t.untraced] == ["73.5%"] and "800" in t.untraced[0].why, _states(t)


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


# ------------------------------------------------------------------------------- two amounts in one cell, and cards of numbers
def test_the_second_amount_of_a_cell_is_not_called_wrong(here):
    """"247.7 / 231.0" under 2025: nothing says what the second is, and it was called a wrong 247.7."""
    _all_traced(_trace(PL, ("table", "Key figures, EUR m", [["", "2025"], ["Revenue", "247.7 / 231.0"], ["EBITDA", "44.6 / 41.2"]])))
    t = _trace(PL, ("table", "Key figures, EUR m", [["", "2025"], ["Revenue", "274.7 / 231.0"], ["EBITDA", "44.6 / 14.2"]]))
    assert _states(t) == {"274.7": "wrong", "231.0": "traced", "44.6": "traced", "14.2": "untraced"}, _wrong(t)


@pytest.mark.parametrize("over", [True, False])
@pytest.mark.parametrize("swap", [False, True])
def test_the_number_of_a_card_belongs_to_its_own_label(here, over, swap):
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    cards = [("EUR 247.7m", "Revenue, 2025"), ("EUR 44.6m", "EBITDA, 2025")]
    if swap:
        cards = [(cards[1][0], cards[0][1]), (cards[0][0], cards[1][1])]
    for i, (number, label) in enumerate(cards):
        for text, y in ((label, 2 if over else 2.8), (number, 2.8 if over else 2)):
            s.shapes.add_textbox(Inches(.5 + 3 * i), Inches(y), Inches(2.8), Inches(.8)).text_frame.text = text
    K.write_files(here, PL)
    with D._books_open():
        t = D._trace(prs, [D._Source("pl.csv", "pl.csv")])
    assert {x.state for x in t.found} == {"wrong" if swap else "traced"}, [(x.item.shown, x.item.label, x.state, x.why) for x in t.found]


# ------------------------------------------------------------------------------- a row among hundreds, by its full name
def test_the_rows_of_a_long_list_are_found_by_name_and_year(here):
    rows = [["Shop", "Year", "Sales EUR k", "Staff"]]
    for i in range(1, 301):
        rows += [[f"Shop {i}", y, 1000 + (i * 37 + y * 11) % 7000, 3 + (i * 7 + y) % 50] for y in (2024, 2025)]
    by = {(r[0], r[1]): r for r in rows[1:]}
    page = [["Shop", "Sales 2024, EUR k", "Sales 2025, EUR k", "Staff 2025"]]
    for i in (4, 31, 90, 122, 207, 288):
        a, b = by[f"Shop {i}", 2024], by[f"Shop {i}", 2025]
        page.append([a[0], f"{a[2]:,}", f"{b[2]:,}", str(b[3])])
    _all_traced(_trace({"s.xlsx": K.Book({"Shops": rows})}, ("table", "Sales by shop", page)))


# ------------------------------------------------------------------------------- what a heading says of the unit
@pytest.mark.parametrize("head", ["Tonnes 2025 (000)", "Tonnes 2025 (000s)", "Tonnes 2025 in 000s", "Tonnes 2025, 000"])
def test_three_noughts_in_a_heading_are_thousands(here, head):
    t = _trace({"q.xlsx": K.Book({"Output": [["Plant", head], ["Lyon", 612], ["Metz", 418]]})}, ("table", "Output 2025, thousand tonnes", [["Plant", "Tonnes"], ["Lyon", "612"], ["Metz", "418"]]))
    _all_traced(t)


@pytest.mark.parametrize("title", ["Customer metrics by year", "Metrics, EUR thousand unless stated"])
@pytest.mark.parametrize("sheet", ["KPI", "M", "S", "K"])
def test_a_rate_under_a_title_or_a_sheet_name_keeps_its_worth(here, title, sheet):
    """A sheet called "M" made millions of a repeat rate, and "metrics by year" made years of it."""
    book = {"q.xlsx": K.Book({sheet: [[title], ["Metric", 2024, 2025], ["Net repeat rate", 1.104, 1.117], ["Order value, EUR", 340, 371]]})}
    t = _trace(book, ("table", "Repeat customers", [["", "2024", "2025"], ["Net repeat rate", "110.4%", "111.7%"]]))
    _all_traced(t)
    t = _trace(book, ("table", "Repeat customers", [["", "2024", "2025"], ["Net repeat rate", "110.4%", "117.1%"]]))
    assert [x.item.shown for x in (t.wrong if title.startswith("Customer") else t.untraced)] == ["117.1%"], _states(t)          # 1.104 is 110.4% beside it, so 1.117 is 111.7%


@pytest.mark.parametrize("sheet", ["Budget", "Plan", "Money"])
def test_the_name_of_a_sheet_does_not_settle_which_year_is_meant(here, sheet):
    """The same sentence came out traced or not by the name of the sheet alone. The grant of 2025 is another one, whatever the sheet is called."""
    t = _trace({"b.xlsx": K.Book({sheet: [["GBP thousand", 2023, 2024, 2025], ["Grant", 3710000, 3904000, 4027000], ["Repair cost", 4120, 4675, 3840]]})}, ("words", ["The grant is £3,904m"]))
    assert [x.state for x in t.found] == ["untraced"] and "2024" in t.found[0].why, _states(t)


@pytest.mark.parametrize("say", ["4,985 guests came from abroad", "Guests from abroad came to 4,985", "4,985 guests from abroad"])
def test_from_abroad_is_no_comparison(here, say):
    t = _trace({"g.csv": "Season,2023,2024,2025\nGuests from abroad,4210,4985,5870\n"}, ("words", [say]))
    assert [x.state for x in t.found] == ["untraced"] and "5870" in t.found[0].why.replace(",", ""), [(x.state, x.why) for x in t.found]


# ------------------------------------------------------------------------------- the digits of another row or column
SURVEY = ("Country,Question,Answer,Share,Respondents\nSpain,Main reason to switch,Price,0.46,820\nSpain,Main reason to switch,Service,0.31,820\nSpain,Main reason to switch,Coverage,0.23,820\n"
          "Poland,Main reason to switch,Price,0.58,760\nPoland,Main reason to switch,Service,0.19,760\nPoland,Main reason to switch,Coverage,0.23,760\n")


def test_a_share_of_another_answer_is_not_traced(here):
    rows = [["Reason to switch", "Spain", "Poland"], ["Price", "46%", "58%"], ["Service", "31%", "19%"], ["Coverage", "23%", "23%"]]
    _all_traced(_trace({"s.csv": SURVEY}, ("table", "", rows)))
    _all_traced(_trace({"s.csv": SURVEY}, ("bars", "Main reason to switch, % of respondents", ["Spain", "Poland"], {"Price": [46, 58], "Service": [31, 19], "Coverage": [23, 23]})))
    rows[2] = ["Service", "31%", "23%"]
    t = _trace({"s.csv": SURVEY}, ("table", "", rows))
    assert [(x.item.label, "0.19" in x.why) for x in t.untraced] == [("Service, Poland", True)], [(x.item.label, x.item.shown, x.state) for x in t.found]


def test_a_plan_is_not_what_was_reached(here):
    book = {"p.xlsx": K.Book({"Headcount": [["Function", "Dec 2024", "Dec 2025"], ["Engineering", 352, 371], ["Sales", 221, 198]], "Plan": [["Function", "Dec 2025 plan", "Dec 2026 plan"], ["Engineering", 380, 410], ["Sales", 230, 215]]})}
    _all_traced(_trace(book, ("table", "Heads", [["Function", "Actual", "Plan"], ["Engineering", "371", "380"], ["Sales", "198", "230"]])))
    t = _trace(book, ("table", "Heads", [["Function", "Actual", "Plan"], ["Engineering", "410", "380"], ["Sales", "198", "230"]]))
    assert "410" not in [x.item.shown for x in t.traced], [(x.item.shown, x.fact and x.fact.place) for x in t.traced]


# ------------------------------------------------------------------------------- the one point of a line that is not in the row of the others
MONTHS = K.Book({"Site by month": [["Sales EUR", "Jan", "Feb", "Mar", "Apr"], ["Harbour", 60100, 58200, 51300, 55000], ["Hill", 51200, 49800, 47400, 53100]], "Overview": [["Site", "Sales EUR"], ["Harbour", 224600], ["Hill", 201500]]})


@pytest.mark.parametrize("march,wrong", [(47.4, []), (51.2, ["51.2"]), (44.7, ["44.7"])])
def test_a_line_named_only_in_the_title_is_held_against_its_row(here, march, wrong):
    t = _trace({"w.xlsx": MONTHS}, ("line", "Hill: sales by month, €k", ["Jan", "Feb", "Mar", "Apr"], {"Sales": [51.2, 49.8, march, 53.1]}))
    assert [x.item.shown for x in t.wrong] == wrong and len(t.traced) == 4 - len(wrong), [(x.item.shown, x.state, x.why) for x in t.found]
    if wrong:
        assert t.wrong[0].fact.place == "Site by month!D3"


@pytest.mark.parametrize("axis", [["31.12.2023", "31.12.2024", "31.12.2025"], ["31 Dec 2023", "31 Dec 2024", "31 Dec 2025"], ["2023-12-31", "2024-12-31", "2025-12-31"]])
def test_an_axis_of_year_ends_is_one_of_years(here, axis):
    source = {"p.csv": "EUR m,2023,2024,2025\nRevenue,210.5,231.0,247.7\nCash at year end,20.1,18.4,25.2\n"}
    _all_traced(_trace(source, ("line", "Cash, EUR m", axis, {"Cash": [20.1, 18.4, 25.2]})))
    t = _trace(source, ("line", "Cash, EUR m", axis, {"Cash": [20.1, 14.8, 25.2]}))
    assert [(x.item.shown, "18.4" in x.why) for x in t.untraced] == [("14.8", True)], [(x.item.shown, x.state, x.why) for x in t.found]


def test_a_whole_value_beside_exact_ones_is_exact(here):
    """The price of the peers, 3.0 in a chart beside 2.35, was found as a rounded 2.71."""
    water = {"w.md": "Aqua Verna report\n\nThe price is CHF 2.35 per m3, against CHF 2.71 at the average of six peers.\n"}
    t = _trace(water, ("bars", "Price per m3, CHF", ["Aqua Verna", "Peers"], {"Price": [2.35, 3.0]}))
    assert "3" not in [x.item.shown for x in t.traced], [(x.item.shown, x.fact.quote) for x in t.traced]


def test_one_very_long_line_is_read_in_a_moment(here):
    """A line of 320,000 characters without a full stop took 25 seconds: each figure was held against all that stood before it."""
    import time
    line = "In 2025 the plant sold " + ", ".join(f"{i % 97 + 3}.{i % 10} tonnes of part {i} to buyer {i}" for i in range(3000)) + "."
    t0 = time.process_time()
    _trace({"w.md": line}, ("words", ["In 2025 the plant sold 3.0 tonnes of part 0"]))
    assert time.process_time() - t0 < 8


# ------------------------------------------------------------------------------- two sources that speak of different times
def test_half_a_year_and_a_year_are_no_two_sources_that_differ(here):
    from pptx import Presentation
    files = {"branches.csv": "2025,\"Income, CHF m\"\nZurich,151.9\nBern,86.7\nVaud,83.2\n"}
    K.write_files(here, files)
    path = K.make(K.Case("one", "", "", {}, [("Most regions earned half of the year by June", [("bars", "First half of 2025, CHF m", ["Zurich", "Bern", "Vaud"], {"Income": [75.0, 43.0, 41.0]})])], made="plain", source="Files"), here)
    said = D._Source("the chat", text="First half income, CHF m: Zurich 75.0, Bern 43.0, Vaud 41.0.", accuse=False, kind="chat")
    with D._books_open():
        t = D._trace(Presentation(str(path)), [D._Source("branches.csv", "branches.csv"), said])
    assert not t.wrong and not any(x.others for x in t.found), [(x.item.shown, [o.quote for o in x.others]) for x in t.found]


# ------------------------------------------------------------------------------- the unit of a whole table, and the money of a sentence
SITES = {"mix.csv": "EUR m,Sales 2024,Sales 2025,EBITDA 2025\nLyon,81.0,88.4,9.7\nMetz,40.2,43.9,4.1\n"}


@pytest.mark.parametrize("unit", ["EUR k", "EUR bn", "CHF m"])
def test_a_table_in_the_wrong_unit_is_told_once(here, unit):
    rows = [["", "Sales 2025", "EBITDA 2025"], ["Lyon", "88.4", "9.7"], ["Metz", "43.9", "4.1"]]
    t = _trace(SITES, ("table", f"Sales and EBITDA, {unit}", rows))
    first = t.found[0]                                           # another scale of the same money is proven, and other money is not: it may have been changed
    assert first.state == ("wrong" if "EUR" in unit else "untraced") and len(t.wrong) < 2 and not t.traced, [(x.item.shown, x.state, x.why) for x in t.found]
    assert "all 4 figures" in (first.whole or first.why) and "EUR m" in (first.whole or first.why), first
    _all_traced(_trace(SITES, ("table", "Sales and EBITDA, EUR m", rows)))
    _all_traced(_trace(SITES, ("table", "Sales and EBITDA, EUR k", [rows[0], ["Lyon", "88,400", "9,700"], ["Metz", "43,900", "4,100"]])))


def test_the_same_digits_in_other_money_are_not_passed(here):
    source = {"fx.csv": "USD m,2024,2025\nRevenue,310.0,342.0\n"}
    assert _states(_trace(source, ("words", ["Revenue was EUR 342.0m in 2025"]))) == {"EUR 342.0m": "untraced"}
    assert not _trace(source, ("words", ["Revenue was USD 342.0m, or EUR 316.7m, in 2025"])).wrong


# ------------------------------------------------------------------------------- who or what a sentence is about
@pytest.mark.parametrize("source,say,state", [
    ("The project ends in 2026. Phase 1 takes 4 months and costs EUR 310,000. Phase 3 takes 6 months and costs EUR 480,000.\n", "Phase 1 costs EUR 310,000", "traced"),
    ("The project ends in 2026. Phase 1 takes 4 months and costs EUR 310,000. Phase 3 takes 6 months and costs EUR 480,000.\n", "Phase 1 costs EUR 130,000", "untraced"),
    ("Revenue is EUR 5.2m and costs EUR 3.1m.\n", "Costs are EUR 3.1m", "traced"),
    ("We may borrow up to EUR 30m from the bank.\n", "We borrow EUR 30m", "untraced"),
    ("We may borrow up to EUR 30m from the bank.\n", "We may borrow up to EUR 30m", "traced"),
])
def test_a_sentence_with_two_verbs_has_one_subject(here, source, say, state):
    t = _trace({"r.md": source}, ("words", [say]))
    assert [x.state for x in t.found if x.item.cur] == [state], [(x.item.shown, x.state, x.why) for x in t.found]


BRIDGE = {"b.xlsx": K.Book({"Bridge": [["USD m", "Amount"], ["EBITDA 2024", 191], ["Price", 14], ["Savings", 12.8], ["EBITDA 2025", 208]], "Ops": [["", "2024", "2025"], ["Copper sold kt", 112.4, 106.9]]})}


@pytest.mark.parametrize("say,state", [
    ("Price and savings lifted EBITDA to $208m", "traced"), ("Price and savings lifted EBITDA to $208bn", "untraced"),
    ("Lower grades cut copper sold to 106.9 kt", "traced"), ("Lower grades cut copper sold to 112.4 kt", "untraced"),
])
def test_the_figure_is_of_what_was_moved_and_not_of_what_moved_it(here, say, state):
    t = _trace(BRIDGE, ("words", [say]))
    assert [x.state for x in t.found] == [state], [(x.item.shown, x.state, x.why) for x in t.found]


def test_a_loss_is_the_result_below_zero(here):
    source = {"r.csv": "USD m,Revenue 2025,Operating result 2025\nLisbon - Rome,41.2,4.4\nLisbon - Paris,28.8,-1.3\n"}
    assert _states(_trace(source, ("words", ["Lisbon - Paris lost USD 1.3m"]))) == {"USD 1.3m": "traced"}
    t = _trace(source, ("words", ["Lisbon - Paris lost USD 3.1m"]))
    assert _states(t) == {"USD 3.1m": "untraced"} and "−1.3" in t.found[0].why, t.found[0].why


@pytest.mark.parametrize("say,state", [
    ("2025 wurden 8,9 Mio. Teile ausgeliefert", "traced"), ("2025 wurden 9,8 Mio. Teile ausgeliefert", "untraced"),
    ("Die Investitionen lagen 2024 bei 56,6 Mio. €", "traced"), ("Die Investitionen lagen 2024 bei 66,5 Mio. €", "untraced"),
    ("لدينا 58 فرعا في 2025", "traced"), ("لدينا 85 فرعا في 2025", "untraced"), ("بلغت الإيرادات 342.0 مليون ريال في 2025", "traced"), ("بلغت الإيرادات 342.0 ألف ريال في 2025", "wrong"),
])
def test_sentences_in_german_and_arabic(here, say, state):
    german = {"g.csv": "Mio. €,2023,2024,2025\nInvestitionen,51.2,56.6,60.1\nAusgelieferte Teile (Mio.),8.1,8.6,8.9\n"}
    arabic = {"a.csv": "مليون ريال,2024,2025\nالإيرادات,310.0,342.0\nالفروع,51,58\n"}
    t = _trace(german if say.isascii() or "€" in say or "wurden" in say else arabic, ("words", [say]))
    assert [x.state for x in t.found] == [state], [(x.item.shown, x.state, x.why) for x in t.found]


# ------------------------------------------------------------------------------- where to look
def test_a_figure_that_is_not_found_is_told_what_stands_under_its_name(here):
    """"No source was found" was said of figures whose own line was in the source."""
    q = {"q.csv": "USD m,Q1 2024,Q2 2024,Q3 2024,Q4 2024,Q1 2025,Q2 2025,Q3 2025,Q4 2025\nSales,40.1,42.6,39.8,51.0,44.2,46.9,45.1,57.3\nReturns,2.1,2.0,2.3,3.9,2.4,2.2,2.6,4.4\n"}
    series = {"2024": [40.1, 42.6, 39.8, 51.0], "2025": [44.2, 46.9, 45.1, 57.3]}
    _all_traced(_trace(q, ("bars", "Sales, USD m", ["Q1", "Q2", "Q3", "Q4"], series)))
    series["2024"][2] = 38.9
    t = _trace(q, ("bars", "Sales, USD m", ["Q1", "Q2", "Q3", "Q4"], series))
    assert [x.item.shown for x in t.wrong] == ["38.9"] and len(t.traced) == 7, [(x.item.shown, x.state, x.why) for x in t.found]
    t = _trace({"sv.csv": "Question,Agree,Neutral,Disagree\nI know the strategy,34%,28%,38%\nI would recommend us,49%,30%,21%\n"}, ("words", ["Only 34% would recommend us"]))
    assert t.untraced and "49%" in t.untraced[0].why and "line 3" in t.untraced[0].why, [(x.state, x.why) for x in t.found]


def test_the_cell_that_holds_the_figure_is_named_and_not_one_that_rounds_to_it(here):
    book = {"p.xlsx": K.Book({"Headcount": [["Function", "Dec 2024", "Dec 2025"], ["Support", 163, 180], ["Sales", 221, 198]], "Plan": [["Function", "Dec 2025 plan"], ["Support", 175], ["Sales", 230]]})}
    t = _trace(book, ("words", ["Support has 180 people"]))
    assert [x.fact.place for x in t.traced] == ["Headcount!C2"], [(x.state, x.fact) for x in t.found]


@pytest.mark.parametrize("say,state", [
    ("The operating loss was GBP 1.2m in 2024", "traced"), ("The operating loss was GBP 2.1m in 2024", "untraced"), ("The operating loss was GBP 2.2m lower in 2024", "untraced"), ("The operating loss fell by GBP 2.2m in 2024", "untraced"),
])
def test_the_loss_of_a_company_and_by_how_much_it_fell(here, say, state):
    t = _trace({"ls.csv": "GBP m,2023,2024\nRevenue,18.2,21.0\nOperating result,-3.4,-1.2\n"}, ("words", [say]))
    assert [x.state for x in t.found] == [state], [(x.item.shown, x.state, x.why) for x in t.found]


def test_a_figure_that_agrees_with_its_line_is_not_told_as_another_one(here):
    """2,301 in EUR k and a cell of 2,301,200 in a sheet that never says "sales"."""
    book = {"w.xlsx": K.Book({"Site by month": [["Site", "Jan", "Feb"], ["Harbour", 2301200, 2411300], ["Hill", 2010100, 2099800]]})}
    t = _trace(book, ("bars", "Harbour: sales by month, €k", ["Jan", "Feb"], {"Sales": [2301, 2114]}))
    said = {x.item.shown: x.why for x in t.found}
    assert not t.wrong and "has this figure" in said["2,301"] and "2,411,300" in said["2,114"] and "has this figure" not in said["2,114"], said


def test_no_name_of_the_module_is_given_twice():
    """A second _YEAR_END took the place of the first one, without a word."""
    import ast
    names = [x for n in ast.parse(open(D.__file__, encoding="utf-8").read()).body
             for x in ([n.name] if isinstance(n, (ast.FunctionDef, ast.ClassDef)) else [t.id for t in n.targets if isinstance(t, ast.Name)] if isinstance(n, ast.Assign) else [])]
    assert not {x for x in names if names.count(x) > 1}


# ------------------------------------------------------------------------------- what may be called wrong at all
SURE = {"a.csv": "EUR m,2024,2025\nRevenue,231.0,247.7\nEBITDA,41.2,44.6\n"}


@pytest.mark.parametrize("source,say,state", [
    (SURE, "Revenue was EUR 274.7m in 2025", "wrong"),                                                # name, time, unit and money on both sides, and nothing else
    (SURE, "Revenue was EUR 274.7m", "wrong"),                                                        # whichever of the two years is meant
    (SURE, "Revenue reached a record EUR 274.7m in 2025", "untraced"),                                # the source says nothing of a record
    (SURE, "Revenue was EUR 274.7m in 2025, before the sale of the harbour site", "untraced"),
    (SURE, "Revenue in the north was EUR 274.7m in 2025", "untraced"),
    (SURE, "Revenue was 274.7 in 2025", "untraced"),
    ({"n.md": "National brands have a margin of 29%.\n"}, "National brands have a margin of 24%", "wrong"),          # word for word, and another number
    ({"n.md": "National brands have a margin of 29%, before discounts.\n"}, "National brands have a margin of 24%", "untraced"),
    ({"n.md": "Gross margin: private label 38%, national brands 29%.\n"}, "Gross margin of national brands: 24%", "wrong"),          # a list whose every word belongs to one of its figures
])
def test_only_a_complete_proof_calls_a_figure_wrong(here, source, say, state):
    """Three rounds each brought right figures called wrong in new wordings. No wording is listed here: a word that neither the name, the
    time nor the figure accounts for leaves the matter open."""
    t = _trace(source, ("words", [say]))
    assert [x.state for x in t.found] == [state], [(x.item.shown, x.state, x.why) for x in t.found]
    assert state == "wrong" or "247.7" not in t.found[0].why or "not for sure" in t.found[0].why, t.found[0].why


def test_the_rows_of_one_table_that_do_not_make_its_total_are_told_without_a_source(here):
    """Both stand on the slide itself, so nothing about them is a guess."""
    rows = [["Site", "2025"], ["Lyon", "88.4"], ["Metz", "43.9"], ["Total", "152.3"]]
    t = _trace({}, ("table", "Sales, EUR m", rows))
    assert not t.wrong and "add up to 132.3" in t.found[-1].why and t.found[-1].remark, [(x.item.shown, x.state, x.why) for x in t.found]


def test_a_line_under_the_same_name_is_a_place_to_look_and_no_value_to_put_in(here):
    t = _trace({"n.md": "The members of the Surat and Thane branches are 49% of all.\n"}, ("words", ["Surat and Thane have 67% of the members"]))
    assert not t.wrong and [x.item.shown for x in t.untraced] == ["67%"]
    assert t.found[0].why.startswith("it may be the figure of n.md, line 1") and not t.found[0].should, t.found[0].why


def test_an_average_is_not_sent_to_the_figure_itself(here):
    """"Average order, EUR 2,236" was told that it may be the 4,210 orders."""
    t = _trace({"w.csv": "Shop,Orders\nHarbour,4210\nHill,3907\n"}, ("table", "Harbour, 2025", [["", "2025"], ["Average order", "EUR 2,236"]]))
    assert [x.state for x in t.found] == ["untraced"] and "4210" not in t.found[0].why.replace(",", ""), t.found[0].why


# ------------------------------------------------------------------------------- whose table it is, and which way it went
def _firm(name, *rows):
    return K.Book({"P&L": [[f"{name} SpA, EUR m"], ["", "2024", "2025"], *rows]})


FIRMS = {"a.xlsx": _firm("Alder", ["Revenue", 120.4, 131.9], ["EBITDA", 18.2, 21.7]), "b.xlsx": _firm("Boreal", ["Revenue", 88.1, 84.6], ["EBITDA", 9.4, 7.7])}


@pytest.mark.parametrize("rows,state", [((["Revenue", "120.4", "131.9"], ["EBITDA", "18.2", "21.7"]), "untraced"), ((["Revenue", "88.1", "84.6"], ["EBITDA", "9.4", "7.7"]), "traced")])
def test_the_name_over_the_table_of_a_workbook_says_whose_figures_they_are(here, rows, state):
    """a.xlsx and b.xlsx, each with its company in the line over the table: a page on Boreal was "4 of 4 traced" to Alder's workbook."""
    t = _trace(FIRMS, ("table", "Key figures, EUR m", [["EUR m", "2024", "2025"], *rows]), title="Boreal lost ground in 2025")
    assert [x.state for x in t.found] == [state] * 4, [(x.item.shown, x.state, x.why) for x in t.found]


def test_the_company_of_a_sentence_goes_for_its_second_figure_too(here):
    files = {"alder.csv": "EUR m,2024,2025\nRevenue,120.4,131.9\nEBITDA,18.2,21.7\n", "boreal.csv": "EUR m,2024,2025\nRevenue,88.1,84.6\nEBITDA,9.4,7.7\n"}
    t = _trace(files, ("words", ["Boreal made revenue of EUR 131.9m and EBITDA of EUR 21.7m in 2025"]))
    assert not t.traced, [(x.item.shown, x.state, x.why) for x in t.found]
    t = _trace(files, ("words", ["Boreal made revenue of EUR 84.6m and EBITDA of EUR 7.7m in 2025", "Alder made revenue of EUR 131.9m, against EUR 84.6m at Boreal"]))
    assert len(t.traced) == t.total == 4, [(x.item.shown, x.state, x.why) for x in t.found]


@pytest.mark.parametrize("sales,state", [("280", "untraced"), ("(280)", "traced")])
def test_a_difference_with_the_sign_of_the_other_way_is_not_traced(here, sales, state):
    rows = [["", "Budget", "Actual", "Difference"], ["Sales", "8,400", "8,120", sales], ["Wages", "3,100", "3,240", "140"], ["Rent", "610", "612", "2"], ["Marketing", "450", "390", "(60)"]]
    t = _trace({"ba.csv": "EUR k,Budget,Actual\nSales,8400,8120\nWages,3100,3240\nRent,610,612\nMarketing,450,390\n"}, ("table", "Budget and actual, EUR k", rows))
    got = {x.item.shown: x.state for x in t.found}
    assert got[sales] == state and got["140"] == got["(60)"] == "traced" and not t.wrong, got
