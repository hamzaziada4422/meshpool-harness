"""Cases made to break the check of the figures (defaults/skills/slides/deck.py), from the first review: right slides that were called
wrong, and wrong ones that were counted as traced. All companies and figures are invented."""
import os

import deck_trace_cases as K
import pytest
from trace_fixture import Deck, saved

import deck as D

YEARS = ["2023", "2024", "2025"]
BOOK = {"s.csv": "EUR m,2023,2024,2025\nSales,80,88,100\nCosts,60,63,69\n"}
MONTHS = {"m.csv": "EUR k,Jan 2025,Feb 2025,Mar 2025,Apr 2025\nSales,310,290,330,340\n"}


@pytest.fixture()
def here(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _trace(files, part, title="How the year went"):
    """The trace of one slide by hand. part: ("words", [..]), ("table", title, rows) or ("line" | "bars", title, names, series)."""
    from pptx import Presentation
    K.write_files(os.getcwd(), files)
    path = K.make(K.Case("one", "", "", {}, [(title, [part])], made="plain", source="Files of the person"), os.getcwd())
    with D._books_open():
        return D._trace(Presentation(str(path)), [D._Source(n, n) for n in files], ())


def _wrong(t):
    return [D._wrong_said(x) for x in t.wrong]


# ------------------------------------------------------------------------------- right figures that are called wrong
@pytest.mark.parametrize("files,part", [
    (BOOK, ("line", "Index, 2023 = 100", YEARS, {"Sales": [100, 110, 125], "Costs": [100, 105, 115]})),
    (BOOK, ("line", "Rebased to 100 in 2023", YEARS, {"Sales": [100, 110, 125], "Costs": [100, 105, 115]})),
    (BOOK, ("line", "Indice, base 100 en 2023", YEARS, {"Sales": [100, 110, 125]})),
    (BOOK, ("table", "Sales, 2023 = 100", [["", *YEARS], ["Sales", "100", "110", "125"]])),
    (BOOK, ("bars", "Cumulative sales, EUR m", YEARS, {"Sales": [80, 168, 268]})),
    (MONTHS, ("line", "Sales since the start of the year, EUR k", ["Jan 2025", "Feb 2025", "Mar 2025"], {"Sales": [310, 600, 930]})),
    (MONTHS, ("line", "Sales, three-month average, EUR k", ["Mar 2025", "Apr 2025"], {"Sales": [310, 320]})),
    (BOOK, ("bars", "Sales at 2023 prices, EUR m", YEARS, {"Sales": [80, 85.4, 94.1]})),
], ids=["index", "rebased", "french index", "index in a table", "cumulative", "year to date", "moving average", "constant prices"])
def test_a_series_made_from_the_sources_is_not_the_series_itself(here, files, part):
    """What stands over the chart says that the figures were worked out, and each was held against the raw figure of its year."""
    t = _trace(files, part)
    assert not t.wrong, _wrong(t)


@pytest.mark.parametrize("sums,title", [
    ({"a": ("100", "80 / 80 * 100"), "b": ("110", "88 / 80 * 100"), "c": ("125", "100 / 80 * 100")}, "Index, 2023 = 100"),
    ({"a": ("EUR 80m", "80"), "b": ("EUR 168m", "80 + 88"), "c": ("EUR 268m", "80 + 88 + 100")}, "Cumulative sales, EUR m"),
], ids=["index", "cumulative"])
def test_a_figure_with_a_right_sum_is_not_called_wrong(here, sums, title):
    """The writer gives each sum in d.figures(), it is right, and the chart takes the figures by name: there is nothing more to do."""
    K.write_files(here, BOOK)
    d = Deck()
    d.given("s.csv")
    d.figures(sums)
    p = d.page("Sales grew faster than costs", source="Accounts")
    p.line(p.body, YEARS, {"Sales": ["a", "b", "c"]}, title=title)
    saved(d, "sums.pptx")
    assert not d._trace.wrong, _wrong(d._trace)


@pytest.mark.parametrize("name,rows", [
    ("c.csv", "TEUR;2024;2025\nUmsatz;12.400;13.150\nPersonalkosten;4.300;4.710\n"),
    ("c.docx", K.Doc(["Kennzahlen in TEUR", [["TEUR", "2024", "2025"], ["Umsatz", "12.400", "13.150"], ["Personalkosten", "4.300", "4.710"]]])),
], ids=["csv", "docx"])
def test_points_between_thousands_without_a_comma_in_the_file(here, name, rows):
    """13.150 under TEUR was read as 13.15 thousand when no decimal comma stands in the file."""
    t = _trace({name: rows}, ("table", "Kennzahlen, Mio. EUR", [["Mio. EUR", "2024", "2025"], ["Umsatz", "12,4", "13,2"], ["Personalkosten", "4,3", "4,7"]]), "Der Umsatz steigt")
    assert not t.wrong, _wrong(t)


@pytest.mark.parametrize("source,say", [
    ("Metric,2025\nRevenue (EUR m),48\nEmployees,320\n", "320 employees made EUR 48m"),
    ("Item,2025\nPatients,2400\nBeds,120\nCost (EUR k),6100\n", "2,400 patients cost EUR 6.1m"),
])
def test_an_amount_of_money_is_not_held_against_a_count(here, source, say):
    t = _trace({"p.csv": source}, ("words", [say]))
    assert not t.wrong, _wrong(t)


@pytest.mark.parametrize("files,title,part", [
    ({"q.csv": "Metric,Value\nOn-time delivery,91%\nComplaints per month,41\n"}, "What we want to reach by 2027", ("words", ["On-time delivery: 96%", "Complaints per month: 20"])),
    ({"q.md": "20% of customers leave each year. We have 1,500 customers.\n"}, "What happens in a year", ("words", ["We lose 300 customers a year", "1,200 customers stay"])),
    ({"e.md": "CET1 ratio 14.2% (requirement 10.5%).\n"}, "The bank is well funded", ("words", ["The CET1 ratio of 14.2% is 3.7 points over the requirement of 10.5%"])),
    ({"orders.csv": "Order,Customer,Product,Amount (EUR)\n1001,Alder,Pump,1200\n1002,Birch,Pump,900\n1003,Alder,Valve,300\n1004,Cedar,Valve,450\n"}, "Who buys",
     ("table", "Orders by customer", [["Customer", "Orders"], ["Alder", "2"], ["Birch", "1"], ["Cedar", "1"]])),
], ids=["goals", "those who stay", "a requirement", "a count of rows"])
def test_another_figure_about_the_same_item_is_not_called_wrong(here, files, title, part):
    t = _trace(files, part, title)
    assert not t.wrong, _wrong(t)


# ------------------------------------------------------------------------------- wrong figures that are counted as traced
@pytest.mark.parametrize("kind", ["table", "bars"])
@pytest.mark.parametrize("days", [("10.10.2025", "09.10.2025"), ("2025-10-10", "2025-10-09")], ids=["days", "iso days"])
def test_swapped_rows_of_a_list_by_day_are_not_traced(here, kind, days):
    """The 59 of the west was the proof for the centre, and the line under the reply said "All 2 figures traced"."""
    files = {"tx.csv": f"Date,Region,Product,Units\n{days[0]},Centre,Pump,43\n{days[1]},West,Valve,59\n"}
    part = ("table", "Units sold, 2025", [["Region", "Units"], ["Centre", "59"], ["West", "43"]]) if kind == "table" else ("bars", "Units sold, 2025", ["Centre", "West"], {"Units": [59, 43]})
    assert not _trace(files, part).traced


def test_the_figure_of_another_numbered_store_is_no_source(here):
    t = _trace({"stores.csv": "Sales (EUR k),Store 1,Store 2,Store 3,Store 4\nMar 2025,204,457,920,317\nApr 2025,211,460,931,322\n"}, ("words", ["Sales of store 3 were EUR 204k in March 2025"]))
    assert not t.traced, t.traced[0].fact.label


@pytest.mark.parametrize("source,say", [("The team has 24 engineers and 11 designers.\n", "24% of the team are engineers"), ("Women in the team: 38. Staff: 120.\n", "38% of the team are women")])
def test_a_count_is_no_source_for_a_share(here, source, say):
    """24 of 35 are 69%."""
    assert not _trace({"h.md": source}, ("words", [say])).traced


def test_a_wrong_term_after_for_is_counted(here):
    """"Lasts 25 years" is counted and named. After "runs for" the 25 years were left out, and the count said that all is traced."""
    t = _trace({"r.md": "The lease runs for 15 years and costs GBP 820,000 a year.\n"}, ("words", ["The lease runs for 25 years and costs GBP 820,000 a year"]))
    assert t.total == 2 and len(t.traced) == 1


# ------------------------------------------------------------------------------- the same shapes where the check is right today
@pytest.mark.parametrize("files,part,wrong", [
    (BOOK, ("line", "Sales, EUR m", YEARS, {"Sales": [80, 98, 100]}), 1),
    ({"c.csv": "TEUR;2024;2025\nUmsatz;12.400;13.150\nMarge in %;4,3;4,7\n"}, ("table", "Kennzahlen, Mio. EUR", [["Mio. EUR", "2024", "2025"], ["Umsatz", "12,4", "13,2"]]), 0),
    ({"c.csv": "TEUR;2024;2025\nUmsatz;12.400;13.150\nMarge in %;4,3;4,7\n"}, ("table", "Kennzahlen, Mio. EUR", [["Mio. EUR", "2024", "2025"], ["Umsatz", "12,4", "15,2"]]), 1),
    ({"tx.csv": "Year,Region,Units\n2025,Centre,43\n2025,West,59\n"}, ("table", "Units sold, 2025", [["Region", "Units"], ["Centre", "59"], ["West", "43"]]), 2),
    ({"stores.csv": "Sales (EUR k),Store 1,Store 2,Store 3\nMar 2025,204,457,920\n"}, ("table", "Sales in March 2025, EUR k", [["Store", "Sales"], ["Store 1", "457"], ["Store 2", "204"], ["Store 3", "920"]]), 2),
], ids=["raw series", "german right", "german wrong", "rows by year swapped", "stores swapped"])
def test_what_has_to_stay_as_it_is(here, files, part, wrong):
    t = _trace(files, part)
    assert len(t.wrong) == wrong, _wrong(t)
