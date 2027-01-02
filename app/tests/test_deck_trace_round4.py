"""What the fourth review of the check of the figures found (defaults/skills/slides/deck.py). "Wrong" needs a complete proof, "traced" needs
the slide to say what the source says, and whatever is guessed is "not traced". All companies and figures are invented."""
import deck_trace_cases as K
import pytest
from test_deck_trace_breaker import D, _trace, _wrong, here          # noqa: F401 (a fixture)

YEARS = ["2023", "2024", "2025"]
ACCOUNTS = {"accounts.csv": "EUR m,2023,2024,2025\nRevenue,212.4,231.0,247.7\nCosts,178.5,189.8,203.1\nEBITDA,33.9,41.2,44.6\n"}


def _said(t):
    return [(x.item.shown, x.item.label, x.state, x.why) for x in t.found]


def _states(t):
    return [(x.item.shown, x.state) for x in t.found]


def _none(t, state, *shown):
    """None of the figures is in that state; shown: only these are looked at."""
    hit = [x for x in t.found if x.state == state and (not shown or x.item.shown in shown)]
    assert t.found and not hit, _said(t)


# ------------------------------------------------------------------------------- 1, 38, 21: a total that is not the sum of what stands over it
@pytest.mark.parametrize("over,rows", [
    ("Costs, EUR m", [["", "2025"], ["Wages", "0.8"], ["Rent", "0.4"], ["Total", "1.3"]]),
    ("Net debt, EUR m", [["", "2025"], ["Bank loans", "84.0"], ["Bonds", "40.0"], ["Cash", "19.0"], ["Total net debt", "105.0"]]),
    ("Sales by unit, EUR m", [["", "2025"], ["Mill", "61.0"], ["Trading", "22.0"], ["Total, internal sales counted once", "74.0"]]),
    ("The merged group, EUR m", [["", "2025"], ["Alder", "120.0"], ["Birch", "80.0"], ["Total after the merger", "188.0"]]),
    ("Score", [["", "Points"], ["Price", "30"], ["Quality", "45"], ["Service", "20"], ["Total", "85"]]),
    ("Price of a basket, EUR", [["", "2025"], ["Bread", "2.40"], ["Milk", "1.10"], ["Total basket", "14.90"]]),
], ids=["a row is missing", "cash is taken off", "internal sales", "merger", "weighted score", "basket"])
def test_a_total_that_its_rows_do_not_make_is_told_and_accuses_nobody(here, over, rows):
    t = _trace({"notes.md": "Notes of the meeting in May.\n"}, ("table", over, rows))
    _none(t, "differs")


def test_a_total_that_its_rows_do_not_make_is_not_wrong(here):
    t = _trace({"notes.md": "Notes of the meeting in May.\n"}, ("table", "Sales, EUR m", [["", "2025"], ["Lyon", "5.2"], ["Metz", "2.6"], ["Total", "7.1"]]))
    assert not t.wrong and not t.traced, _said(t)                # the rows are not added up


def test_a_total_is_compared_at_its_own_rounding(here):
    t = _trace({"notes.md": "Notes.\n"}, ("table", "Costs, EUR m", [["", "2025"], ["Wages", "0.812"], ["Rent", "0.440"], ["Total", "1.3"]]))
    assert not t.wrong and not any("add up" in x.why for x in t.found), _said(t)


# ------------------------------------------------------------------------------- 2, 8, 13, 24, 30: a budget, a forecast, a plant or a rival
BUDGET = {"budget 2025.csv": "EUR m,2025\nRevenue,260.0\nEBITDA,48.5\n"}
PLANTS = {"p.xlsx": K.Book({"Plant Oslo": [["EUR m", 2024, 2025], ["Revenue", 88.1, 84.6], ["EBITDA", 9.4, 7.7]]})}


@pytest.mark.parametrize("files,rows", [
    (BUDGET, [["", "2025"], ["Revenue", "247.7"], ["EBITDA", "44.6"]]),
    (PLANTS, [["", "2024", "2025"], ["Revenue", "231.0", "247.7"], ["EBITDA", "41.2", "44.6"]]),
], ids=["the file is a budget", "the sheet is a plant"])
def test_a_source_that_calls_itself_something_else_accuses_nobody(here, files, rows):
    _none(_trace(files, ("table", "Group, EUR m", rows)), "differs")


@pytest.mark.parametrize("title,over", [
    ("How the year went", "Aldra, EUR m"), ("Our rival Aldra keeps growing", "Key figures, EUR m"), ("How the year went", "Budget, EUR m"),
])
@pytest.mark.parametrize("ebitda", ["44.6", "46.4", "51.0"])
def test_a_table_about_a_rival_or_a_budget_is_neither_traced_nor_wrong(here, title, over, ebitda):
    t = _trace(ACCOUNTS, ("table", over, [["", "2024", "2025"], ["Revenue", "231.0", "247.7"], ["EBITDA", "41.2", ebitda]]), title)
    _none(t, "traced")
    _none(t, "differs")


@pytest.mark.parametrize("over", ["To budget, EUR m", "Against budget, EUR m", "Gegen Budget, Mio. EUR", "After the sale of the mill, EUR m"])
@pytest.mark.parametrize("ebitda", ["46.4", "51.0"])
def test_a_table_against_a_budget_or_after_a_sale_is_not_the_actual_one(here, over, ebitda):
    t = _trace(ACCOUNTS, ("table", over, [["", "2024", "2025"], ["Revenue", "231.0", "247.7"], ["EBITDA", "41.2", ebitda]]))
    _none(t, "differs")
    assert t.found[-1].state == "untraced" and "accounts.csv, line 4" in t.found[-1].why, _said(t)          # and the writer still sees the line of the source


@pytest.mark.parametrize("over", ["With the new tariff, EUR m", "At constant exchange rates, EUR m", "Like for like, EUR m", "New tariff, EUR m", "The merged group, EUR m",
                                  "Nordic segment, EUR m", "Stress test, EUR m", "Chiffres retraités, Mio. EUR"])
@pytest.mark.parametrize("ebitda", ["46.4", "51.0"])
def test_a_table_under_a_title_that_is_not_understood_is_told_with_both_values(here, over, ebitda):
    """The three figures beside it are the source's own. Whether the fourth differs on purpose nobody here knows: the sentence says what each has."""
    t = _trace(ACCOUNTS, ("table", over, [["", "2024", "2025"], ["Revenue", "231.0", "247.7"], ["EBITDA", "41.2", ebitda]]))
    assert [x.item.shown for x in t.differs] == [ebitda] and "44.6" in _wrong(t)[0] and "accounts.csv" in _wrong(t)[0], _said(t)


def test_the_same_table_under_a_plain_title_is_traced_and_its_wrong_figure_is_named(here):
    """The other side of it: titles that say no more than the source are no reason to look away."""
    t = _trace(ACCOUNTS, ("table", "Key figures, EUR m", [["", "2024", "2025"], ["Revenue", "231.0", "247.7"], ["EBITDA", "41.2", "46.4"]]))
    assert len(t.traced) == 3 and len(t.wrong) == 1 and "44.6" in _wrong(t)[0], _said(t)


# ------------------------------------------------------------------------------- 3, 28: shares and margins of a row
def test_a_share_worked_out_of_a_count_is_not_called_nought(here):
    """28 of 40 stores are 70%. The column "Stores" was taken for the share."""
    files = {"s.csv": "Region,Stores,Stores with a cafe\nNorth,40,28\nSouth,25,10\n"}
    t = _trace(files, ("table", "Stores", [["Region", "Stores", "With a cafe, %"], ["North", "40", "70%"], ["South", "25", "40%"]]))
    _none(t, "differs")


# ------------------------------------------------------------------------------- 4, 14, 25, 26, 39: growth on other terms
GROWTH = {"g.csv": "EUR m,Q4 2024,Q3 2025,Q4 2025\nOnline,40.0,46.0,48.8\nShops,90.0,88.0,85.5\n"}


@pytest.mark.parametrize("over,head", [("Sales, EUR m", "Growth on the year"), ("Sales, EUR m", "Like for like"), ("Organic growth", "Change"), ("Sales at constant exchange rates, EUR m", "Change")])
def test_growth_on_other_terms_accuses_nobody(here, over, head):
    t = _trace(GROWTH, ("table", over, [["", "Q3 2025", "Q4 2025", head], ["Online", "46.0", "48.8", "19%"], ["Shops", "88.0", "85.5", "-7%"]]))
    _none(t, "differs")


def test_growth_on_the_same_quarter_of_the_year_before_is_not_wrong(here):
    """The slide shows Q3 and Q4 2025, and "YoY" is Q4 on Q4 2024, which only the source has: 48.8 on 40.0 is 22%. It is not worked out."""
    t = _trace(GROWTH, ("table", "Sales, EUR m", [["", "Q3 2025", "Q4 2025", "YoY"], ["Online", "46.0", "48.8", "22%"], ["Shops", "88.0", "85.5", "-5%"]]))
    assert not t.wrong and len(t.traced) == 4 and t.total == 6, _said(t)


# ------------------------------------------------------------------------------- 23: an average of more rows than the slide shows
SITES = {"sites.csv": "Site,Sales per shop (EUR k)\nLyon,4100\nMetz,3900\nLille,3700\nNantes,2900\nTours,2655\n"}


@pytest.mark.parametrize("average,traced", [("3,451", False), ("3,900", False), ("3,120", False)])
def test_the_average_of_all_sites_under_the_three_largest(here, average, traced):
    t = _trace(SITES, ("table", "Sales per shop, EUR k", [["Site", "Sales per shop"], ["Lyon", "4,100"], ["Metz", "3,900"], ["Lille", "3,700"], ["Average of all sites", average]]))
    last = t.found[-1]
    assert not t.wrong and (last.state == "traced") is traced, _said(t)


# ------------------------------------------------------------------------------- 5: what the person says in the chat
@pytest.mark.parametrize("chat,say", [("Use EUR 249.0m for revenue in 2025, the accounts are out of date.", "Revenue was EUR 249.0m in 2025"),
                                      ("Der Umsatz 2025 beträgt EUR 249,0 Mio., bitte nimm diese Zahl.", "Revenue was EUR 249.0m in 2025"),
                                      ("الإيرادات في 2025 هي 249.0 مليون يورو", "Revenue was EUR 249.0m in 2025")])
def test_a_word_of_the_person_is_never_called_wrong(here, chat, say):
    import os

    from pptx import Presentation
    K.write_files(os.getcwd(), ACCOUNTS)
    path = K.make(K.Case("one", "", "", {}, [("How the year went", [("words", [say])])], made="plain", source="Company figures"), os.getcwd())
    with D._books_open():
        t = D._trace(Presentation(str(path)), [D._Source("accounts.csv", "accounts.csv"), D._Source("the chat", text=chat, accuse=False, kind="chat")], ())
    _none(t, "differs")


# ------------------------------------------------------------------------------- 6, 18: years that are told by a word
@pytest.mark.parametrize("head,right", [(["Last year", "This year"], True), (["PY", "CY"], True), (["Before", "Now"], True), (["This year", "Last year"], False), (["CY", "PY"], False), (["Now", "Before"], False)])
def test_columns_in_each_others_place_are_not_traced(here, head, right):
    files = {"c.csv": "EUR m,2024,2025\nRevenue,11.2,18.3\nCosts,9.1,12.7\n"}
    t = _trace(files, ("table", "Key figures, EUR m", [["", *head], ["Revenue", "11.2", "18.3"], ["Costs", "9.1", "12.7"]]))
    _none(t, "differs" if right else "traced")


@pytest.mark.parametrize("say", ["Revenue was EUR 18.3m last year and EUR 11.2m this year", "Revenue was EUR 11.2m"])
def test_the_value_of_the_year_before_is_not_told_as_that_of_today(here, say):
    t = _trace({"c.md": "Revenue was EUR 18.3m in 2025, up from EUR 11.2m a year earlier.\n"}, ("words", [say]))
    _none(t, "traced", "EUR 11.2m")


@pytest.mark.parametrize("say,state", [("The portfolio is valued at GBP 612m in 2025", "traced"), ("The portfolio was valued at GBP 641m in 2025", "untraced"), ("The portfolio is valued at GBP 641m", "untraced")])
def test_a_year_in_the_heading_is_not_that_of_the_value_before(here, say, state):
    said = "# Report for 2025\n\nThe portfolio is valued at GBP 612m, down from GBP 641m a year earlier.\n"
    assert [x.state for x in _trace({"l.md": said}, ("words", [say])).found] == [state]


def test_the_value_before_is_traced_for_the_year_that_its_sentence_names(here):
    said = "# Report for 2025\n\nThe portfolio is valued at GBP 612m, down from GBP 641m in 2024.\n"
    assert [x.state for x in _trace({"l.md": said}, ("words", ["The portfolio was valued at GBP 641m in 2024"])).found] == ["traced"]


# ------------------------------------------------------------------------------- 7, 17: a statement turned round
@pytest.mark.parametrize("source,say", [
    ("Revenue rose 7.2% in 2025.", "Revenue fell 7.2% in 2025"), ("Capital spending fell 19% in 2025.", "Capital spending rose 19% in 2025"), ("Churn fell from 9.1% in 2024 to 7.4% in 2025.", "Churn rose from 7.4% to 9.1%"),
    ("Rent is EUR 40,000 a year.", "Rent is EUR 40,000 a month"), ("Prices rose 12% in 2025.", "Prices rose 12% over three years"), ("The board approved EUR 4.0m for Lyon and rejected EUR 6.5m for Metz.", "The board approved EUR 6.5m for Metz"),
    ("64% of the shoppers would buy it again.", "64% of the shoppers would not buy it again"), ("The deal closed at EUR 21m.", "The deal did not close at EUR 21m"), ("Margins may not fall below 12%.", "Margins may not rise above 12%"),
])
def test_the_opposite_of_what_the_source_says_is_not_traced(here, source, say):
    t = _trace({"r.md": source + "\n"}, ("words", [say]))
    _none(t, "traced")


@pytest.mark.parametrize("source,say", [
    ("Revenue rose 7.2% in 2025.", "Revenue rose 7.2% in 2025"), ("Churn fell from 9.1% in 2024 to 7.4% in 2025.", "Churn fell from 9.1% to 7.4%"), ("Rent is EUR 40,000 a year.", "Rent is EUR 40,000 a year"),
    ("The board approved EUR 4.0m for Lyon and rejected EUR 6.5m for Metz.", "The board approved EUR 4.0m for Lyon"), 
])
def test_and_what_it_does_say_is_traced(here, source, say):
    t = _trace({"r.md": source + "\n"}, ("words", [say]))
    assert not t.untraced and not t.wrong, _said(t)


def test_a_rise_where_the_row_of_the_source_falls_is_not_traced(here):
    files = {"c.csv": "KPI,2023,2024,2025\nChurn,8.0%,9.1%,7.4%\nStaff,300,310,350\n"}
    assert _states(_trace(files, ("words", ["Churn fell to 7.4%", "Staff rose to 350"]))) == [("7.4%", "traced"), ("350", "traced")]
    t = _trace(files, ("words", ["Churn went up to 7.4%"]))
    assert _states(t) == [("7.4%", "untraced")] and "the other way" in t.found[0].why, _said(t)


# ------------------------------------------------------------------------------- 9, 34: what is counted
def test_the_second_count_of_a_sentence_is_a_figure_too(here):
    t = _trace({"r.md": "We run 38 shops in Spain and 12 in France.\n"}, ("words", ["We run 38 shops in Spain and 21 in France"]))
    assert [x.item.shown for x in t.found] == ["38", "21"], _said(t)
    _none(t, "traced", "21")


@pytest.mark.parametrize("source,say,shown", [("The site has 210 staff.", "The site has 210 parking spaces", "210"), ("We added 48 new shops.", "We added 48 new seats", "48")])
def test_the_count_of_something_else_is_not_traced(here, source, say, shown):
    t = _trace({"r.md": source + "\n"}, ("words", [say]))
    _none(t, "traced")
    assert any(x.item.shown.startswith(shown) for x in t.found), _said(t)


# ------------------------------------------------------------------------------- 12: small words that change the thing
@pytest.mark.parametrize("name,row", [("Stores", "Stores closed"), ("Invoices", "Invoices outstanding"), ("Exams", "Exams passed"), ("Orders", "Orders ended")])
@pytest.mark.parametrize("last", ["120", "102", "57"])
def test_a_word_that_says_which_part_is_meant_is_not_passed_over(here, name, row, last):
    t = _trace({"s.csv": f"Count,2024,2025\n{name},118,120\nStaff,40,45\n"}, ("table", "In numbers", [["", "2024", "2025"], [row, "118", last], ["Staff", "40", "45"]]))
    mine = [x for x in t.found if x.item.label.startswith(row)]
    assert mine and all(x.state == "untraced" for x in mine), _said(t)


# ------------------------------------------------------------------------------- 15, 16: a step, a limit
def test_a_limit_is_traced_with_its_own_number_only(here):
    files = {"loan.md": "The banks allow at most 55% of value. Interest must be covered at least 2.5 times.\n"}
    assert _states(_trace(files, ("words", ["The banks allow at most 55% of value"]))) == [("55%", "traced")]
    for say in ("The banks allow at most 50% of value", "The banks allow at most 60% of value"):
        _none(_trace(files, ("words", [say])), "traced")


@pytest.mark.parametrize("say", ["Revenue grew 9% in 2025", "Revenue grew 14% in 2025", "Revenue rose by EUR 4.3m in 2025"])
def test_a_step_that_is_not_that_of_the_row_is_not_traced(here, say):
    _none(_trace({"c.csv": "EUR m,2024,2025\nRevenue,37.0,40.7\n"}, ("words", [say])), "traced")


# ------------------------------------------------------------------------------- 22, 27, 31, 32: worked out in a way that is only guessed
def test_costs_that_are_taken_off_accuse_nobody_whatever_their_sign(here):
    files = {"r.csv": "EUR m,2025\nRevenue,120.0\nMaterials,-48.0\nWages,-31.0\nOther income,2.5\nResult,43.5\n"}
    for rows in ([["Revenue", "120.0"], ["Materials", "48.0"], ["Wages", "31.0"], ["Other income", "2.5"], ["Result", "43.5"]], [["Revenue", "120.0"], ["Less materials", "48.0"], ["Less wages", "(31.0)"], ["Left over", "41.0"]]):
        _none(_trace(files, ("table", "Result, EUR m", [["", "2025"], *rows])), "differs")


def test_a_difference_needs_both_of_its_figures_in_a_source(here):
    files = {"m.csv": "Market,Shops,Sales EUR m\nAland,40,61.0\nBorneo,55,72.0\n"}
    t = _trace(files, ("words", ["Borneo sells EUR 32m more than Aland"]))          # 72.0 less 40 shops is 32
    _none(t, "traced")


# ------------------------------------------------------------------------------- 20: one basis for a column
def test_the_columns_of_three_years_are_on_one_basis(here):
    t = _trace(ACCOUNTS, ("table", "Key figures, EUR m", [["", *YEARS], ["Revenue", "212.4", "231.0", "247.7"], ["Growth, %", "", "8.8%", "7.2%"], ["EBITDA", "33.9", "41.2", "44.6"], ["EBITDA margin, %", "16.0%", "17.8%", "18.0%"]]))
    assert not t.wrong and [x.item.shown for x in t.untraced] == ["8.8%", "7.2%"], _said(t)          # a row called only "Growth" names nothing


# ------------------------------------------------------------------------------- 29: the value alone
def test_a_value_that_stands_somewhere_else_is_not_traced(here):
    t = _trace({"c.csv": "EUR m,2024,2025\nFuel,21.4,23.8\nWages,30.1,31.6\n"}, ("table", "Costs, EUR m", [["", "2024", "2025"], ["Wages", "21.4", "23.8"]]))
    _none(t, "traced")


# ------------------------------------------------------------------------------- 33: numbers as French, German and Arabic write them
@pytest.mark.parametrize("comma,arabic,want", [(False, False, "12,400.5"), (True, False, "12.400,5")])
def test_a_number_is_said_in_the_writing_of_the_slide(here, comma, arabic, want):
    files = {"g.csv": "TEUR;2024;2025\nUmsatz;11.950,0;12.400,5\nPersonal;4.300,0;4.710,0\n"} if comma else {"g.csv": 'EUR k,2024,2025\nSales,"11,950.0","12,400.5"\nStaff,"4,300.0","4,710.0"\n'}
    names = ("TEUR", "Umsatz", "Personal") if comma else ("EUR k", "Sales", "Staff")
    slide = ("11.950,0", "14.200,5", "4.300,0", "4.710,0") if comma else ("11,950.0", "14,200.5", "4,300.0", "4,710.0")
    t = _trace(files, ("table", names[0], [[names[0], "2024", "2025"], [names[1], *slide[:2]], [names[2], *slide[2:]]]), "Zahlen" if comma else "Figures")
    assert len(t.wrong) == 1 and want in _wrong(t)[0], _said(t)


@pytest.mark.parametrize("raw,shown,want", [(12400.5, "9.300,5", "12.400,5"), (12400.5, "9 300,5", "12 400,5"), (12400.5, "٩٬٣٠٠٫٥", "١٢٬٤٠٠٫٥"), (12400.5, "9,300.5", "12,400.5"), (12400.5, "9'300.5", "12'400.5"), (12400.5, "(9,300.5)", "12,400.5")],
                         ids=["de", "fr", "ar", "en", "ch", "in brackets"])
def test_a_worked_out_number_is_written_like_the_one_beside_it(raw, shown, want):
    from types import SimpleNamespace
    item = SimpleNamespace(shown=shown, value=9300.5, raw=9300.5, step=0.1, unit="", cur="")
    said = D._num(raw, item)
    assert said.replace("\u00a0", " ").replace("\u202f", " ") == want, said


# ------------------------------------------------------------------------------- 40, 41, 42, 43, 44: wrong figures that a complete proof does show
@pytest.mark.parametrize("sheet,rows,over,table,wrong,right", [
    ("Mill", [["Measure", 2023, 2024, 2025], ["Kiln use", .713, .742, .768], ["Scrap rate", .041, .038, .035]], "Mill", [["Measure", *YEARS], ["Kiln use", "71.3%", "72.4%", "76.8%"], ["Scrap rate", "4.1%", "3.8%", "3.5%"]], "72.4%", "0.742"),
    ("Sales", [["USD thousand", 2024, 2025], ["Kiln A", 31200, 33900], ["Kiln B", 18700, 17400]], "Sales", [["$m", "2024", "2025"], ["Kiln A", "31.2", "33.9"], ["Kiln B", "18.7", "14.7"]], "14.7", "17,400"),
    ("KPI", [["USD thousand", 2024, 2025], ["Orders taken", 41200, 45900], ["Clients", 512, 537], ["Staff", 88, 91]], "Clients and staff", [["", "2024", "2025"], ["Clients", "512", "573"], ["Staff", "88", "91"]], "573", "537"),
], ids=["a decimal for a percentage", "a sign for a code", "a count on a sheet of money"])
def test_a_wrong_cell_among_right_ones_is_named(here, sheet, rows, over, table, wrong, right):
    t = _trace({"b.xlsx": K.Book({sheet: rows})}, ("table", over, table), "The year in figures")
    assert [x.item.shown for x in t.wrong] == [wrong] and right in _wrong(t)[0] and not t.untraced, _said(t)


def test_a_wrong_cell_of_a_row_that_two_sheets_have(here):
    files = {"h.xlsx": K.Book({"Heads": [["Team", 2024, 2025], ["Kiln", 312, 328], ["Yard", 146, 151]], "Sick days": [["Team", 2024, 2025], ["Kiln", 941, 1012], ["Yard", 602, 488]]})}
    t = _trace(files, ("table", "Sick days", [["Team", "2024", "2025"], ["Kiln", "941", "1,012"], ["Yard", "602", "848"]]), "The year in figures")
    assert [x.item.shown for x in t.wrong] == ["848"] and "488" in _wrong(t)[0], _said(t)


ENERGY = {"p.xlsx": K.Book({"Mill": [["EUR thousand", 2023, 2024, 2025], ["Energy cost", 5210, 5940, 5380]]})}


@pytest.mark.parametrize("say,state", [("Energy cost was EUR 5.4m", "traced"), ("Energy cost was EUR 4.5m", "differs"), ("Energy cost was EUR 5.4bn", "differs"), ("Energy cost was EUR 4.5m in 2025", "differs"), ("Energy cost was EUR 5.9m", "untraced")])
def test_a_sentence_without_a_year_is_held_against_every_year(here, say, state):
    t = _trace(ENERGY, ("words", [say]), "The year in figures")
    assert [x.state for x in t.found] == [state], _said(t)
    assert state != "differs" or "5,380" in _wrong(t)[0], _wrong(t)


# ------------------------------------------------------------------------------- 19, 45, 46, 48: a reason that is true
QUARTERS = {"q.xlsx": K.Book({"Quarters": [["USD thousand", "Q1 2025", "Q2 2025", "Q3 2025", "Q4 2025"], ["Backlog", 20100, 21400, 22900, 24700]]})}


def test_one_fourth_quarter_in_the_file_is_the_one_that_is_meant(here):
    assert _states(_trace(QUARTERS, ("words", ["Backlog was $24.7m in Q4"]), "The year in figures")) == [("$24.7m", "traced")]
    for say in ("Backlog was $24.7bn in Q4", "Backlog was $22.9m in Q4"):
        t = _trace(QUARTERS, ("words", [say]), "The year in figures")
        assert len(t.wrong) == 1 and "24,700" in _wrong(t)[0], _said(t)


def test_alone_is_only_said_of_a_value_that_agrees(here):
    t = _trace(QUARTERS, ("words", ["Backlog came to $19.3m in 2025"]), "The year in figures")
    assert not t.traced and not any("alone" in x.why for x in t.found), _said(t)


def test_the_reason_names_the_line_that_has_the_value(here):
    files = {"o.csv": "Count,2024,2025\nOpenings,4,7\nStores,118,125\n", "f.md": "The portfolio is valued at GBP 612m, down from GBP 641m a year earlier.\n"}
    t = _trace(files, ("table", "Stores", [["", "2025"], ["Stores opened", "7"], ["Stores", "125"]]))
    assert "Openings" in t.found[0].why and "7" in t.found[0].why and not t.wrong, _said(t)
    t = _trace(files, ("words", ["The property is worth GBP 641m"]))
    assert not t.traced and "GBP 641m" in t.found[0].why and "f.md" in t.found[0].why, _said(t)
    t = _trace(files, ("words", ["The property is worth GBP 777m"]))
    assert not t.traced and "no source" in t.found[0].why, _said(t)


def test_a_month_is_not_held_against_the_sum_of_the_year(here):
    months = ["Jan", "Feb", "Mar", "Apr"]
    files = {"w.xlsx": K.Book({"Overview": [["Name", "Orders", "Sales EUR"], ["Hill", 4100, 193553.5], ["Moor", 3900, 181200.1]], "Site by month": [["Sales EUR", *months, "Year"], ["Hill", 59600.2, 38900.4, 47400.3, 47652.6, 193553.5], ["Moor", 41000.5, 50100.2, 44900.8, 45198.6, 181200.1]]})}
    right = _trace(files, ("line", "Hill: sales by month, €k", months, {"Sales": [59.6, 38.9, 47.4, 47.7]}), "Hill sold more in April")
    assert not right.wrong and not right.untraced, _said(right)
    t = _trace(files, ("line", "Hill: sales by month, €k", months, {"Sales": [59.6, 38.9, 51.2, 47.7]}), "Hill sold more in April")
    off = next(x for x in t.found if x.item.shown == "51.2")
    assert off.state != "traced" and "193" not in f"{off.why} {off.fact.quote if off.fact else ''}" and len(t.traced) == 3, _said(t)


def test_a_figure_of_an_older_year_is_asked_about_and_no_value_is_handed_out(here):
    t = _trace(ENERGY, ("words", ["Energy cost was EUR 5.9m"]), "The year in figures")
    assert "name the year" in t.found[0].why and "take the newest" not in t.found[0].why, _said(t)


# ------------------------------------------------------------------------------- 47: a minus that was lost
def test_a_loss_without_its_brackets_beside_one_that_has_them_is_not_traced(here):
    files = {"p.xlsx": K.Book({"P&L": [["EUR thousand", 2024, 2025], ["Sales", 61200, 63900], ["Write-downs", -3400, -2900]]})}
    head = ["EUR m", "2024", "2025"]
    assert not _trace(files, ("table", "Result", [head, ["Sales", "61.2", "63.9"], ["Write-downs", "(3.4)", "(2.9)"]]), "The year in figures").untraced
    assert not _trace(files, ("table", "Result", [head, ["Sales", "61.2", "63.9"], ["Write-downs", "3.4", "2.9"]]), "The year in figures").untraced
    t = _trace(files, ("table", "Result", [head, ["Sales", "61.2", "63.9"], ["Write-downs", "(3.4)", "2.9"]]), "The year in figures")
    assert [x.item.shown for x in t.untraced] == ["2.9"] and "minus" in t.untraced[0].why, _said(t)


# ------------------------------------------------------------------------------- titles that name a month of their own chart
def test_a_claim_about_a_month_over_a_chart_of_months(here):
    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun"]
    files = {"o.xlsx": K.Book({"Site by month": [["Sales USD", *months], ["Quay", 412113, 390113, 445113, 461113, 403113, 488113], ["Mole", 512113, 498113, 530113, 541113, 560113, 533113]]})}
    t = _trace(files, ("line", "Quay: sales by month, $k", months, {"Sales": [412, 390, 445, 461, 403, 488]}), "Quay sold more in June")
    assert not t.wrong and not t.untraced, _said(t)
    t = _trace(files, ("line", "Quay: sales by month, $k", months, {"Sales": [412, 390, 454, 461, 403, 488]}), "Quay sold more in June")
    assert [x.item.shown for x in t.wrong] == ["454"], _said(t)
