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
    ({"stores.csv": "Sales (EUR k),Store 1,Store 2,Store 3\nMar 2025,204,457,920\n"}, ("table", "Sales in March 2025, EUR k", [["Store", "Sales"], ["Store 1", "457"], ["Store 2", "204"], ["Store 3", "920"]]), 0),          # the source names its money, and the reader of this table does not: open
], ids=["raw series", "german right", "german wrong", "rows by year swapped", "stores swapped"])
def test_what_has_to_stay_as_it_is(here, files, part, wrong):
    t = _trace(files, part)
    assert "stores.csv" not in files or [x.item.shown for x in t.traced] == ["920"], [(x.item.shown, x.state) for x in t.found]          # swapped, and not passed
    assert len(t.wrong) == wrong, _wrong(t)


# =============================================================================== the second review
def _pages(files, pages):
    """The trace of a whole deck by hand."""
    from pptx import Presentation
    K.write_files(os.getcwd(), files)
    path = K.make(K.Case("many", "", "", {}, pages, made="plain", source="Files of the person"), os.getcwd())
    with D._books_open():
        return D._trace(Presentation(str(path)), [D._Source(n, n) for n in files], ())


def _by_hand(files, build):
    """The trace of one slide that build(slide) fills, for what the cases can't draw: raised marks and joined cells."""
    from pptx import Presentation
    K.write_files(os.getcwd(), files)
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[5])
    slide.shapes.title.text = "How the year went"
    build(slide)
    prs.save("hand.pptx")
    with D._books_open():
        return D._trace(Presentation("hand.pptx"), [D._Source(n, n) for n in files], ())


COSTS = {"co.csv": "EUR k,2024,2025\nMaterials,41200,43900\nWages,28700,30150\nTransport,9400,8800\nTotal,79300,82850\n"}
COST_PAGE = ("Costs rose 4.5% in 2025", [("table", "Costs, EUR m", [["EUR m", "2024", "2025"], ["Materials", "41.2", "43.9"], ["Wages", "28.7", "30.2"], ["Transport", "9.4", "8.8"], ["Total", "79.3", "82.9"]])])
OTHER_MEASURES = [
    ("We now buy from 211 suppliers instead of 243", "By item", {"Materials": [212, 187], "Transport": [31, 24]}),
    ("The savings programme nearly doubled its result in 2025", "EUR m", {"Materials": [1.1, 2.4], "Wages": [0.4, 0.6], "Transport": [0.8, 1.3]}),
    ("Unpaid invoices are building up at our suppliers", "EUR m", {"Materials": [3.9, 4.4], "Transport": [1.2, 1.0]}),
    ("Our closest rival spends more on every item", "EUR m", {"Materials": [52.0, 55.1], "Wages": [30.3, 31.9], "Transport": [7.7, 7.9]}),
    ("A tonne costs more than a year ago", "EUR", {"Materials": [318, 331], "Wages": [221, 227], "Transport": [73, 66]}),
    ("The Lyon site keeps its costs flat", "EUR m", {"Materials": [11.2, 12.0], "Wages": [8.1, 8.4], "Transport": [2.6, 2.2]}),
]


@pytest.mark.parametrize("kind", ["bars", "table"])
@pytest.mark.parametrize("title,head,rows", OTHER_MEASURES, ids=["suppliers", "savings", "invoices", "a rival", "per tonne", "one site"])
def test_a_measure_that_only_the_page_title_names(here, kind, title, head, rows):
    """The title says what is shown and the chart is headed "EUR m", as most decks are built. Every figure was held against the costs."""
    part = ("bars", head, ["2024", "2025"], rows) if kind == "bars" else ("table", head, [["", "2024", "2025"], *[[n, *(f"{v:,}" for v in vs)] for n, vs in rows.items()]])
    t = _pages(COSTS, [COST_PAGE, (title, [part])])
    assert not t.wrong, _wrong(t)


@pytest.mark.parametrize("files,say", [
    ({"p.csv": "EUR m,2024,2025\nRevenue,231.0,247.7\nEBITDA,41.2,44.6\n"}, "Revenue grew by EUR 16.7m in 2025, EBITDA by EUR 3.4m"),
    ({"p.csv": "EUR m,2024,2025\nRevenue,231.0,247.7\nEBITDA,41.2,44.6\n"}, "Revenue: EUR 16.7m up in 2025; EBITDA: EUR 3.4m up"),
    ({"p.csv": "M€;2024;2025\nChiffre d'affaires;231,0;247,7\nEBITDA;41,2;44,6\n"}, "Le chiffre d'affaires a progressé de 16,7 M€ en 2025, l'EBITDA de 3,4 M€"),
    ({"p.csv": "Mio. EUR;2024;2025\nUmsatz;231,0;247,7\nEBITDA;41,2;44,6\n"}, "Der Umsatz stieg 2025 um 16,7 Mio. EUR, das EBITDA um 3,4 Mio. EUR"),
    ({"p.csv": "مليون ريال,2024,2025\nالمبيعات,12.4,13.2\nالرواتب,4.3,4.7\n"}, "زادت المبيعات 0.8 مليون ريال في 2025، والرواتب 0.4 مليون ريال"),
], ids=["english", "up", "french", "german", "arabic"])
def test_the_second_of_two_changes_has_no_verb_of_its_own(here, files, say):
    t = _trace(files, ("words", [say]))
    assert not t.wrong, _wrong(t)


@pytest.mark.parametrize("say", ["Sales to June 2025: EUR 2,000k", "Sales up to June 2025 were EUR 2.0m", "Until June 2025 sales came to EUR 2.0m", "Sales by June 2025: EUR 2.0m"])
def test_sales_up_to_a_month_are_not_the_sales_of_that_month(here, say):
    t = _trace({"m.csv": "EUR k,Jan 2025,Feb 2025,Mar 2025,Apr 2025,May 2025,Jun 2025\nSales,310,290,330,340,360,370\n"}, ("words", [say]))
    assert not t.wrong, _wrong(t)


def test_sales_up_to_a_quarter_are_not_the_sales_of_that_quarter(here):
    t = _trace({"q.csv": "USD m,Q1 2025,Q2 2025,Q3 2025,Q4 2025\nSales,10,12,11,15\n"}, ("words", ["Sales up to Q3 2025: USD 33m"]))
    assert not t.wrong, _wrong(t)


@pytest.mark.parametrize("title,head", [
    ("Savings add up to EUR 9.3m over three years", "Savings, EUR m"),
    ("By 2026 we will have saved EUR 9.3m", "Savings, EUR m"),
    ("How the year went", "Savings so far, EUR m"),
    ("How the year went", "Overall savings, EUR m"),
])
def test_a_running_total_in_other_words(here, title, head):
    """2.0, 5.1 and 9.3 are the sums of 2.0, 3.1 and 4.2: adding up says it without a list of words."""
    t = _trace({"s.csv": "EUR m,2024,2025,2026\nSavings,2.0,3.1,4.2\n"}, ("bars", head, ["2024", "2025", "2026"], {"Savings": [2.0, 5.1, 9.3]}), title)
    assert not t.wrong, _wrong(t)


@pytest.mark.parametrize("files,say", [
    ({"r.csv": "Region,Sales 2025 (EUR m),Growth 2025\nNorth,132,10.0%\nSouth,84,5.0%\nWest,59,18.0%\nTotal,275,10.0%\n"}, "The North gave 48% of the growth"),
    ({"r.csv": "Region,Sales 2025 (EUR m),Growth 2025\nNorth,132,10.0%\nSouth,84,5.0%\nWest,59,18.0%\nTotal,275,10.0%\n"}, "The West made 36% of the growth of 2025 with 21% of sales"),
    ({"w.csv": "Metric,2024,2025\nConversion rate,2.0%,2.4%\nOccupancy,70.0%,77.0%\n"}, "The conversion rate is up 20% on 2024"),
    ({"w.csv": "Metric,2024,2025\nConversion rate,2.0%,2.4%\nOccupancy,70.0%,77.0%\n"}, "Occupancy is up 10% on 2024"),
], ids=["share of growth", "share of growth and of sales", "up on a rate", "up on occupancy"])
def test_a_per_cent_of_a_per_cent(here, files, say):
    """A share of the growth is not the growth, and a rate that is up 20% is not 20%."""
    t = _trace(files, ("words", [say]))
    assert not t.wrong, _wrong(t)


def _raised(paragraph, *parts):
    for text, up in parts:
        run = paragraph.add_run()
        run.text = text
        if up:
            run._r.get_or_add_rPr().set("baseline", "30000")


def test_a_footnote_mark_hides_no_figure(here):
    """"EUR 274.7m" with a raised 1 after it was no figure at all: the source says 247.7, and the person read "The one figure is traced"."""
    from pptx.util import Inches

    def build(slide):
        for i, parts in enumerate([[("Revenue rose to EUR 274.7m", 0), ("1", 1), (" in 2025", 0)], [("EBITDA rose to EUR 44.6m in 2025", 0)]]):
            _raised(slide.shapes.add_textbox(Inches(1), Inches(2 + i), Inches(8), Inches(.6)).text_frame.paragraphs[0], *parts)
    t = _by_hand({"p.csv": "EUR m,2024,2025\nRevenue,231.0,247.7\nEBITDA,41.2,44.6\n"}, build)
    assert t.total == 2 and len(t.traced) == 1


def test_a_footnote_mark_is_no_digit(here):
    from pptx.util import Inches

    def build(slide):
        _raised(slide.shapes.add_textbox(Inches(1), Inches(2), Inches(8), Inches(.6)).text_frame.paragraphs[0], ("The company has 1,310", 0), ("2", 1), (" staff in 2025", 0))
    t = _by_hand({"p.csv": "Metric,2024,2025\nStaff,1200,1310\n"}, build)
    assert not t.wrong, _wrong(t)


def test_rows_under_a_joined_cell_belong_to_it(here):
    """The valves of the south stand under "North", which is one cell over two rows: they were traced to the south."""
    from pptx.util import Inches
    rows = [["Region", "Product", "2024", "2025"], ["North", "Pumps", "40", "44"], ["", "Valves", "12", "16"], ["South", "Pumps", "33", "35"], ["", "Valves", "21", "19"]]

    def build(slide):
        table = slide.shapes.add_table(5, 4, Inches(1), Inches(2), Inches(8), Inches(3)).table
        for i, row in enumerate(rows):
            for j, text in enumerate(row):
                table.cell(i, j).text = text
        table.cell(1, 0).merge(table.cell(2, 0))
        table.cell(3, 0).merge(table.cell(4, 0))
    t = _by_hand({"r.csv": "Region,Product,2024,2025\nNorth,Pumps,40,44\nNorth,Valves,21,19\nSouth,Pumps,33,35\nSouth,Valves,12,16\n"}, build)
    assert len(t.traced) == 4, [(x.item.shown, x.fact.quote) for x in t.traced]


@pytest.mark.parametrize("say", ["Research cost EUR 2.9m", "The Tarn plant wastes 18,400 t a year", "Three retailers pay a margin of 31.7%", "58% of sales go abroad"])
def test_a_statement_no_source_makes_is_not_traced(here, say):
    """The digits are in the file, for another thing."""
    text = "Brannock Foods sold EUR 64.3m in 2025. Its gross margin was 31.7%. The Tarn plant makes 18,400 t a year. Marketing cost EUR 2.9m. 58% of sales go to three retailers.\n"
    t = _trace({"f.md": text}, ("words", [say]))
    assert not t.traced, t.traced[0].fact.quote


@pytest.mark.parametrize("title", ["Rolling out the new tills lifted sales", "Our cost index is 100 this year", "The run-rate is better than the year shows"])
def test_a_word_in_the_page_title_does_not_excuse_a_table(here, title):
    """The table is headed "Key figures, EUR m" and one of its six figures is wrong. "Rolling" in the title made it only not traced."""
    files = {"p.csv": "EUR m,2023,2024,2025\nRevenue,212.4,231.0,247.7\nEBITDA,33.9,41.2,44.6\nNet debt,88.0,91.5,79.3\n"}
    t = _trace(files, ("table", "Key figures, EUR m", [["EUR m", "2024", "2025"], ["Revenue", "231.0", "274.7"], ["EBITDA", "41.2", "44.6"], ["Net debt", "91.5", "79.3"]]), title)
    assert [x.item.shown for x in t.wrong] == ["274.7"]


def test_a_long_report_beside_a_right_deck_is_read_in_time(here):
    """480 short paragraphs with an amount and two counts each, and 20 slides: 0.7 s before the first review was fixed, 10 s after it."""
    import time
    names = [f"{a} {b}" for a in ("Alder", "Birch", "Cedar", "Dorn", "Elm", "Fir", "Gale", "Holt", "Iver", "Juno", "Kite", "Lark") for b in ("Works", "Mill", "Yard", "Dock", "Farm", "Lodge", "House", "Park", "Quay", "Hall")]
    worth = {(n, y, k): 100 + (i * 7919 + y * 31 + len(k) * 977) % 9900 for i, n in enumerate(names) for y in (2024, 2025) for k in ("sales", "costs")}
    text = "\n\n".join(f"In {y} {k} of {n} came to EUR {v:,}k, and the team there planned for another year of steady work with {3 + v % 90} people in {2 + v % 8} rooms." for (n, y, k), v in worth.items())
    pages = [(f"{names[i]} kept its pace", [("table", "Sales and costs, EUR k", [["EUR k", "2024", "2025"], *[[f"{k.capitalize()} of {names[i + j]}", f"{worth[names[i + j], 2024, k]:,}", f"{worth[names[i + j], 2025, k]:,}"]
                                                                                                         for j in range(3) for k in ("sales", "costs")]])]) for i in range(20)]
    start = time.process_time()
    t = _pages({"report.md": text}, pages)
    assert not t.wrong and time.process_time() - start < 4, f"{time.process_time() - start:.1f} s for {t.total} figures"


# ------------------------------------------------------------------------------- from the third review
PL = {"p.csv": "EUR m,2023,2024,2025\nRevenue,212.4,231.0,247.7\nEBITDA,33.9,41.2,44.6\n"}
SITES = {"r.csv": "Region,Sales EUR m,Margin,Staff\nNorth,42,12%,210\nSouth,31,9%,160\nWest,25,15%,120\n"}
CASES = {"plan.xlsx": K.Book({"Base": [["EUR m", "2026", "2027", "2028"], ["Revenue", 50.0, 54.0, 58.3]], "Downside": [["EUR m", "2026", "2027", "2028"], ["Revenue", 46.0, 47.4, 48.8]]})}
DOLLARS = {"fx.csv": "USD m,2024,2025\nRevenue,310.0,342.0\n"}
BUDGET = {"b.xlsx": K.Book({"2025": [["EUR k", "Budget", "Actual"], ["Sales", 8400, 8120], ["Wages", 3100, 3240]]})}


@pytest.mark.parametrize("source,say", [
    ("Revenue rose to EUR 247.7m in 2025 (2024: EUR 231.0m).", "Revenue was EUR 247.7m in 2025, up from EUR 231.0m"),
    ("2025 revenue: EUR 247.7m; 2024: EUR 231.0m", "Revenue was EUR 247.7m in 2025, up from EUR 231.0m"),
    ("Der Umsatz stieg 2025 auf 247,7 Mio. EUR (Vorjahr: 231,0 Mio. EUR).", "Der Umsatz lag 2025 bei 247,7 Mio. EUR nach 231,0 Mio. EUR"),
], ids=["brackets", "semicolon", "german"])
def test_the_year_before_in_brackets_in_a_report(here, source, say):
    """An annual report writes it like this. 231.0 stood in the very sentence that was quoted against it."""
    t = _trace({"report.md": f"# Annual report 2025\n\n{source}\n"}, ("words", [say]))
    assert not t.wrong, _wrong(t)


@pytest.mark.parametrize("part", [
    ("table", "Key figures, EUR m", [["", "2025 (2024)"], ["Revenue", "247.7 (231.0)"], ["EBITDA", "44.6 (41.2)"]]),
    ("table", "Key figures, EUR m", [["", "2025 (previous year)"], ["Revenue", "247.7 (231.0)"], ["EBITDA", "44.6 (41.2)"]]),
    ("words", ["Revenue 2025: EUR 247.7m (2024: EUR 231.0m)"]),
    ("words", ["Revenue of EUR 247.7m (231.0) and EBITDA of EUR 44.6m (41.2) in 2025"]),
], ids=["heading with both years", "previous year", "words with both years", "words, bare brackets"])
def test_the_year_before_in_brackets_on_a_slide(here, part):
    t = _trace(PL, part)
    assert not t.wrong, _wrong(t)


@pytest.mark.parametrize("files,say", [
    (CASES, "The downside costs EUR 9.5m of revenue by 2028"),
    (CASES, "Revenue in the downside is EUR 9.5m lower in 2028"),
    (BUDGET, "Wages ran EUR 140k over in 2025"),
    (DOLLARS, "Revenue of USD 342.0m is EUR 316.7m at 1.08"),
    (DOLLARS, "Revenue in 2025: EUR 316.7m (1.08)"),
    ({"v.csv": "USD m,Value\nEnterprise value,412.0\nEquity value,343.5\nShares (m),27.4\n"}, "At USD 14.00 a share, equity costs USD 384m"),
], ids=["gap of two cases", "lower than the other case", "over budget", "rate", "rate in brackets", "at another price"])
def test_a_gap_a_rate_and_an_offer_are_not_the_figure_itself(here, files, say):
    t = _trace(files, ("words", [say]))
    assert not t.wrong, _wrong(t)


@pytest.mark.parametrize("files,sums,say", [
    (BUDGET, {"over": ("EUR 140k", "3240 - 3100")}, "Wages ran {over} over in 2025"),
    (DOLLARS, {"rate": ("1.08", "assumed"), "eur": ("EUR 316.7m", "342.0 / 1.08")}, "Revenue of USD 342.0m is {eur} at {rate}"),
], ids=["right sum", "stated rate"])
def test_a_figure_by_name_with_its_sum_is_no_fault(here, files, sums, say):
    """The writer did all that the guide asks, and save() still listed the figure as wrong."""
    K.write_files(here, files)
    d = Deck()
    d.given(*files)
    d.figures(sums)
    p = d.page("What the year brought", source="Files of the person")
    p.bullets(p.body, say)
    d.save("x.pptx")
    assert not [f for f in d.faults if "says" in str(f)]


def _xy(slide, title, points, bubble=False):
    from pptx.chart.data import BubbleChartData, XyChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches
    data = BubbleChartData() if bubble else XyChartData()
    for name, *values in points:
        data.add_series(name).add_data_point(*values)
    kind = XL_CHART_TYPE.BUBBLE if bubble else XL_CHART_TYPE.XY_SCATTER
    chart = slide.shapes.add_chart(kind, Inches(1), Inches(2), Inches(8), Inches(4), data).chart
    chart.has_title = True
    chart.chart_title.text_frame.text = title


@pytest.mark.parametrize("bubble", [False, True], ids=["points", "bubbles"])
def test_margin_against_sales_in_one_chart(here, bubble):
    """Sales across and margin up, both named in the title only: the margin 0.12 was held against the sales of 42."""
    points = [("North", 42, .12, 210), ("South", 31, .09, 160), ("West", 25, .15, 120)]
    t = _by_hand(SITES, lambda s: _xy(s, "Sales (EUR m) and margin", [p if bubble else p[:3] for p in points], bubble))
    assert not t.wrong, _wrong(t)


# wrong figures that are counted as traced
FIRMS = {"alder.csv": "EUR m,2024,2025\nRevenue,120.4,131.9\nEBITDA,18.2,21.7\n", "boreal.csv": "EUR m,2024,2025\nRevenue,88.1,84.6\nEBITDA,9.4,7.7\n"}
SHEETS = {"g.xlsx": K.Book({"Alder": [["EUR m", "2024", "2025"], ["Revenue", 120.4, 131.9], ["EBITDA", 18.2, 21.7]], "Boreal": [["EUR m", "2024", "2025"], ["Revenue", 88.1, 84.6], ["EBITDA", 9.4, 7.7]]})}
ALDERS = ("table", "Key figures, EUR m", [["EUR m", "2024", "2025"], ["Revenue", "120.4", "131.9"], ["EBITDA", "18.2", "21.7"]])


@pytest.mark.parametrize("files,part,title", [
    (FIRMS, ("words", ["Boreal: revenue of EUR 131.9m in 2025"]), "The two firms"),
    (FIRMS, ("table", "Key figures 2025", [["EUR m", "Alder", "Boreal"], ["Revenue", "84.6", "131.9"], ["EBITDA", "7.7", "21.7"]]), "The two firms"),
    (FIRMS, ALDERS, "Boreal lost ground in 2025"),
    (SHEETS, ALDERS, "Boreal lost ground in 2025"),
    ({"2024.csv": "EUR m,Sales\nNorth,41.2\nSouth,22.8\n", "2025.csv": "EUR m,Sales\nNorth,44.9\nSouth,21.4\n"}, ("table", "Sales, EUR m", [["Region", "2024", "2025"], ["North", "44.9", "41.2"], ["South", "21.4", "22.8"]]), "Two years"),
    ({"budget.csv": "EUR k,2025\nSales,8400\nWages,3100\n", "actual.csv": "EUR k,2025\nSales,8120\nWages,3240\n"}, ("table", "2025, EUR k", [["", "Budget", "Actual"], ["Sales", "8,120", "8,400"], ["Wages", "3,240", "3,100"]]), "Budget and actual"),
], ids=["firm in words", "firms as columns", "firm in the title", "sheet in the title", "year", "budget and actual"])
def test_one_file_or_sheet_for_each_firm_year_or_plan(here, files, part, title):
    """Only the name of the file or sheet says whose figures they are. The figures of the other one were traced."""
    t = _trace(files, part, title)
    assert not t.traced, [(x.item.shown, x.item.label, x.fact.quote) for x in t.traced]


def test_invented_arabic_figures_beside_a_long_english_list(here):
    """With names in another script, a figure that stands anywhere in 3,600 rows was traced to that row, also to the wages."""
    import random
    rnd = random.Random(9)
    rows = "\n".join(f"{a} {b} {i},{y},{rnd.randint(50, 9900)},{rnd.randint(50, 9900)}" for i in range(10) for a in ("Alder", "Birch", "Cedar", "Dorn", "Elm", "Fir", "Gale", "Holt", "Iver", "Juno", "Kite", "Lark")
                     for b in ("Works", "Mill", "Yard", "Dock", "Farm", "Lodge", "House", "Park", "Quay", "Hall") for y in (2023, 2024, 2025))
    cities = "الرياض جدة الدمام مكة المدينة أبها تبوك حائل نجران جازان الطائف ينبع".split()
    table = [["الفرع", "2024", "2025"], *[[f"فرع {c}", str(rnd.randint(50, 9900)), str(rnd.randint(50, 9900))] for c in cities]]
    t = _trace({"list.csv": f"Site,Year,Revenue EUR k,Wages EUR k\n{rows}\n"}, ("table", "الإيرادات، ألف يورو", table))
    assert not t.traced, [(x.item.shown, x.item.label, x.fact.quote) for x in t.traced]


# ------------------------------------------------------------------------------- fourth review
# right figures that are called wrong: the rows of a table do not always add up to its last row
SPEND = {"sp.csv": "Item,EUR k 2025\nWages,644\nRent,214\nEnergy,394\n"}
DEBT = {"bs.csv": "EUR m,2024,2025\nBank loans,60,52\nBonds,40,40\nCash,15,21\n"}
SHOPS = {"b.csv": "Shop,Visits (k),Basket EUR\nLyon,42,31\nMetz,35,27\n"}
MATRIX = {"mx.csv": "EUR m,Online,Stores,Total\nNorth,12,28,40\nSouth,9,26,35\nTotal,21,54,75\n"}


@pytest.mark.parametrize("files,part", [
    (SPEND, ("table", "Spend", [["Item", "2025"], ["Wages", "EUR 644k"], ["Rent", "EUR 214k"], ["Energy", "EUR 394k"], ["Total", "EUR 1.3m"]])),
    (DEBT, ("table", "Net debt, EUR m", [["EUR m", "2024", "2025"], ["Bank loans", "60", "52"], ["Bonds", "40", "40"], ["Cash", "15", "21"], ["Total", "85", "71"]])),
    (SHOPS, ("table", "Shops", [["Shop", "Visits (k)", "Basket, EUR"], ["Lyon", "42", "31"], ["Metz", "35", "27"], ["Total", "77", "29"]])),
    ({"s.csv": "Site,Satisfaction 2025 (1-10)\nNorth,7.4\nSouth,6.9\n"}, ("table", "Satisfaction by site", [["Site", "2025"], ["North", "7.4"], ["South", "6.9"], ["Total", "7.2"]])),
    ({"m.csv": "EUR m,Alder,Boreal\nWages,30,20\nRent,8,6\n"}, ("table", "Costs once merged, EUR m", [["EUR m", "Alder", "Boreal", "Total"], ["Wages", "30", "20", "46"], ["Rent", "8", "6", "12"]])),
    ({"d.csv": "Site,Days\nLyon,41\nMetz,39\nGent,38\nTrier,22\nBasel,20\nUlm,19\nBern,10\n"}, ("table", "The three slowest sites, days", [["Site", "Days"], ["Lyon", "41"], ["Metz", "39"], ["Gent", "38"], ["Average", "27"]])),
], ids=["total in another scale", "cash taken off", "average basket", "score", "savings of a merger", "average of all sites"])
def test_a_last_row_that_is_no_plain_sum(here, files, part):
    """644, 214 and 394 thousand are 1.3 million; cash is taken off debt; nobody adds up baskets or scores."""
    t = _trace(files, part)
    assert not t.wrong, _wrong(t)


@pytest.mark.parametrize("files,part", [
    ({"q.csv": "EUR m,Dec 2024,Nov 2025,Dec 2025\nLyon,36,40,44\nMetz,19,20,22\n"}, ("table", "Sales, EUR m", [["Unit", "Nov 2025", "Dec 2025", "YoY"], ["Lyon", "40", "44", "22%"], ["Metz", "20", "22", "16%"]])),
    ({"y.csv": "EUR m,2023,2024,2025 to September\nSales,40,44,33\n"}, ("table", "Sales, EUR m", [["EUR m", "2023", "2024", "2025 to September"], ["Sales", "40", "44", "33"], ["Growth, %", "", "10%", "4%"]])),
], ids=["on the year before", "nine months"])
def test_growth_that_is_not_from_the_column_beside_it(here, files, part):
    t = _trace(files, part)
    assert not t.wrong, _wrong(t)


@pytest.mark.parametrize("part", [
    ("stack", "Share of sales, %", ["North", "South"], {"Online": [30, 26], "Stores": [70, 74]}),
    ("table", "Share of sales", [["", "Online", "Stores"], ["North", "30%", "70%"], ["South", "26%", "74%"]]),
], ids=["chart", "table"])
def test_shares_of_a_row(here, part):
    """"the slide says 70%, but 28 of 40 is 0%". This was right before the third review."""
    t = _trace(MATRIX, part)
    assert not t.wrong, _wrong(t)


@pytest.mark.parametrize("files", [
    {"plan.xlsx": K.Book({"Budget": [["EUR m", "2025"], ["Revenue", 250.0]]})},
    {"b.xlsx": K.Book({"Data": [["Lyon plant"], ["EUR m", "2025"], ["Revenue", 50.0]]})},
    {"b.xlsx": K.Book({"Data": [["Source: Aldra annual report"], ["EUR m", "2025"], ["Revenue", 50.0]]})},
    {"r.md": "# Our rival Aldra\n\nRevenue was EUR 50.0m in 2025.\n"},
    {"forecast.csv": "EUR m,2025\nRevenue,250.0\n"},
], ids=["sheet of the budget", "title of one plant", "title of a rival", "heading of a rival", "file of a forecast"])
def test_whose_figure_the_source_has_is_part_of_the_proof(here, files):
    """The heading, the sheet or the file says that the figure is a budget, one plant's or a rival's. The slide speaks of none of them."""
    t = _trace(files, ("words", ["Revenue was EUR 247.7m in 2025"]), "The group as a whole had a good year")
    assert not t.wrong, _wrong(t)


@pytest.mark.parametrize("said", [
    "Der Umsatz 2025 ist nach der Prüfung 249,1 Mio. EUR", "Le chiffre d'affaires 2025 est de 249,1 M€ après l'audit", "Turnover for 2025 is EUR 249.1m after the audit",
], ids=["german", "french", "other word"])
def test_what_the_person_wrote_wins_in_any_language(here, said):
    from pptx import Presentation
    K.write_files(os.getcwd(), PL)
    path = K.make(K.Case("one", "", "", {}, [("The year", [("words", ["Revenue was EUR 249.1m in 2025"])])], made="plain", source="Files of the person"), os.getcwd())
    with D._books_open():
        t = D._trace(Presentation(str(path)), [D._Source("p.csv", "p.csv"), D._Source("the chat", text=said, accuse=False, kind="chat")], ())
    assert not t.wrong, _wrong(t)


# wrong figures that are counted as traced
@pytest.mark.parametrize("heads", [["Last year", "This year"], ["PY", "CY"], ["Before", "Now"]], ids=["last and this year", "PY and CY", "before and now"])
def test_two_years_in_each_others_place_without_their_numbers(here, heads):
    t = _trace(PL, ("table", "Key figures, EUR m", [["EUR m", *heads], ["Revenue", "247.7", "231.0"], ["EBITDA", "44.6", "41.2"]]))
    assert not t.traced, [(x.item.shown, x.item.label, x.fact.quote) for x in t.traced]


@pytest.mark.parametrize("files,say", [
    (PL, "Revenue fell by 7.2% in 2025"),
    ({"c.csv": "EUR m,2024,2025\nCapex,9.1,7.4\n"}, "Capex rose 19% in 2025"),
    ({"c.csv": "EUR m,2024,2025\nCapex,9.1,7.4\n"}, "We spend EUR 7.4m a month on capex"),
    (PL, "Over three years revenue was EUR 247.7m"),
    ({"m.md": "Churn fell from 9.1% in 2024 to 7.4% in 2025.\n"}, "Churn rose from 7.4% to 9.1%"),
    ({"m.md": "The board approved EUR 4.0m for Lyon and rejected EUR 6.5m for Metz.\n"}, "The board approved EUR 6.5m for Metz"),
    ({"m.csv": "Question,Men,Women,All\nWould buy again,61%,72%,66%\n"}, "66% would not buy again"),
], ids=["fell for rose", "rose for fell", "a month", "three years", "from and to", "approved for rejected", "not"])
def test_a_statement_that_turns_the_source_round_is_not_traced(here, files, say):
    t = _trace(files, ("words", [say]))
    assert not t.traced, [(x.item.shown, x.item.label, x.why or x.fact.quote) for x in t.traced]


@pytest.mark.parametrize("over,title", [("Aldra, EUR m", "Aldra is as large as we are"), ("Key figures, EUR m", "Our rival Aldra earns less on more"), ("Budget, EUR m", "How the year went")],
                         ids=["rival over the table", "rival in the title", "budget"])
def test_our_figures_under_another_name_are_not_traced(here, over, title):
    t = _trace(PL, ("table", over, [["EUR m", "2024", "2025"], ["Revenue", "231.0", "247.7"], ["EBITDA", "41.2", "44.6"]]), title)
    assert not t.traced, [(x.item.shown, x.item.label, x.fact.quote) for x in t.traced]


def test_two_counts_in_each_others_place_in_a_sentence(here):
    """38 is traced to France, and the 21 is not counted at all."""
    t = _trace({"m.md": "We have 38 shops in France and 21 in Spain.\n"}, ("words", ["We have 38 shops in Spain and 21 in France"]))
    assert t.total == 2 and not t.traced, [(x.item.shown, x.state) for x in t.found]
