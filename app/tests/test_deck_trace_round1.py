"""What the first review found in the check of the figures (defaults/skills/slides/deck.py): right slides called wrong, and wrong or
invented ones counted as traced. Each case holds the reviewer's own example or others that break the same way, by hand in python-pptx.
All companies and figures are invented."""
import os

import deck_trace_cases as K
import pytest
from trace_fixture import Deck, saved

import deck as D


@pytest.fixture()
def here(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return tmp_path


def trace(files, pages, chat="", claims=()):
    """The trace of a finished deck in the current folder, as the end of a turn makes it."""
    from pptx import Presentation
    path = K.make(K.Case("one", "", "", files, pages, made="plain", source="Company figures"), os.getcwd())
    sources = [D._Source(n, n) for n in files] + [D._Source("the chat", text=chat, accuse=False, kind="chat")] * bool(chat)
    with D._books_open():
        return D._trace(Presentation(str(path)), sources, claims)


def W(*lines, title="How the year went"):
    return [(title, [("words", list(lines))])]


def T(head, rows, title="How the year went"):
    return [(title, [("table", head, rows)])]


def C(kind, head, names, series, title="How the year went"):
    return [(title, [(kind, head, names, series)])]


CASES = []


def case(group, name, files, pages, chat="", **want):
    """want: right=True, no figure may be called wrong. wrong / traced / open_: the figures as they are shown that have to come out
    so (open_: not traced), each once unless it stands there more often; whatever else is called wrong is a false alarm."""
    CASES.append(pytest.param(files, pages, chat, want, id=f"{group}: {name}"))


def verdict(t, want):
    """What is not as it has to be, as text; "" when all is."""
    left, bad = list(t.found), []
    for state, key in (("differs", "wrong"), ("traced", "traced"), ("untraced", "open_")):
        for shown in want.get(key, ()):
            hit = next((x for x in left if x.item.shown == shown and x.state == state), None) or next((x for x in left if x.item.shown == shown), None)
            if hit is None:
                bad.append(f"{shown} is not counted at all")
                continue
            left.remove(hit)
            if hit.state != state:
                bad.append(f"{shown} is {hit.state} and not {state}: {D._wrong_said(hit) if hit.state == 'differs' else hit.why or (hit.fact and hit.fact.quote)}")
    bad += [f"called wrong: {D._wrong_said(x)}" for x in left if x.state == "differs"]
    return "\n".join(bad)


# ---- a series that was worked out
BOOK = {"s.csv": "EUR m,2023,2024,2025\nSales,80,88,100\nCosts,60,63,69\n"}
YEARS = ["2023", "2024", "2025"]
for name, head, vals in (("indexed", "Sales, indexed (2023: 100)", [100, 110, 125]), ("german", "Umsatz kumuliert, Mio. EUR", [80, 168, 268]), ("rolling", "Sales, rolling two years, EUR m", [80, 168, 188]),
                         ("real terms", "Sales in real terms, EUR m", [80, 85, 94]), ("running total", "Sales, running total, EUR m", [80, 168, 268]), ("french", "Ventes cumulées, M EUR", [80, 168, 268])):
    case("worked out", name, BOOK if "Umsatz" not in head and "Ventes" not in head else {"s.csv": BOOK["s.csv"].replace("Sales", "Umsatz" if "Umsatz" in head else "Ventes")},
         C("line", head, YEARS, {"Umsatz" if "Umsatz" in head else "Ventes" if "Ventes" in head else "Sales": vals}), right=True)
case("worked out", "an index is worked out again", BOOK, C("line", "Index, 2023 = 100", YEARS, {"Sales": [100, 110, 125]}), traced=["100", "110", "125"])
case("worked out", "a running total is worked out again", BOOK, C("bars", "Cumulative sales, EUR m", YEARS, {"Sales": [80, 168, 268]}), traced=["80", "168", "268"])
case("worked out", "an average in the source is still held", {"s.csv": "EUR,2024,2025\nAverage order value,61,64\n"}, T("Average order value, EUR", [["EUR", "2024", "2025"], ["Average order value", "61", "46"]]), wrong=["46"])
case("worked out", "an index in the source is still held", {"s.csv": "Index,2024,2025\nPrice index,104,109\n"}, T("Price index", [["", "2024", "2025"], ["Price index", "104", "190"]]), wrong=["190"])

# ---- points between thousands
for name, files, pages in (
    ("a text", {"b.md": "Bericht\n\nDer Umsatz betrug 12.400 TEUR im Jahr 2024 und 13.150 TEUR im Jahr 2025.\n"}, W("Der Umsatz betrug 13,2 Mio. EUR im Jahr 2025")),
    ("only semicolons", {"c.csv": "k EUR;2024;2025\nVentes;12.400;13.150\nLoyer;4.300;4.710\n"}, T("Ventes, M EUR", [["M EUR", "2024", "2025"], ["Ventes", "12,4", "13,2"], ["Loyer", "4,3", "4,7"]])),
    ("nothing says which", {"c.csv": "EUR k,2024,2025\nSales,12.400,13.150\nRent,4.300,4.710\n"}, T("Sales, EUR m", [["EUR m", "2024", "2025"], ["Sales", "12.4", "13.2"], ["Rent", "4.3", "4.7"]])),
    ("three places are meant", {"c.csv": "EUR m,2024,2025\nSales,12.400,13.150\nRent,4.300,4.710\n"}, T("Sales, EUR m", [["EUR m", "2024", "2025"], ["Sales", "12.4", "13.2"], ["Rent", "4.3", "4.7"]]))):
    case("points", name, files, pages, right=True)
case("points", "tonnes in a German file", {"c.csv": "Tonnen;2024;2025\nStahl;12.400;13.150\n"}, T("Stahl in Tonnen", [["Tonnen", "2024", "2025"], ["Stahl", "12.400", "13.150"]]), traced=["12.400", "13.150"])
case("points", "a wrong one in a German file", {"c.csv": "TEUR;2024;2025\nUmsatz;12.400;13.150\n"}, T("Umsatz, Mio. EUR", [["Mio. EUR", "2024", "2025"], ["Umsatz", "12,4", "15,3"]]), traced=["12,4"], wrong=["15,3"])

# ---- money, counts and shares are three kinds
case("kinds", "tickets and euros", {"p.csv": "Metric,2025\nTickets,5400\nTicket sales (EUR k),216\n"}, W("5,400 tickets brought EUR 216k"), right=True)
case("kinds", "staff and wages", {"p.csv": "Site,Staff\nLyon,131\nGent,79\n"}, W("The staff in Lyon cost EUR 6.4m a year"), right=True)
case("kinds", "money without a sign in the source", {"p.csv": "Item,2025\nRevenue,48200\nCosts,41100\n"}, W("Revenue was EUR 48.2k in 2025"), right=True)
case("kinds", "a count and a share", {"h.md": "The board has 12 members, 5 of them women.\n"}, W("12% of the board are women"), open_=["12%"])
case("kinds", "the same digits of a list", {"p.csv": "Answer,People\nYes,64\nNo,41\n"}, T("What people say", [["Answer", "Share"], ["Yes", "64%"], ["No", "41%"]]), open_=["64%", "41%"])
case("kinds", "a heading that says per cent", {"p.csv": "Answer,Share\nYes,64\nNo,36\n"}, T("What people say", [["Answer", "Share"], ["Yes", "64%"], ["No", "36%"]]), traced=["64%", "36%"])

# ---- another figure about the same item
case("another figure", "aims in a title", {"q.csv": "Metric,Value\nChurn,8%\nNet promoter score,31\n"}, W("Churn: 5%", "Net promoter score: 45", title="Our ambition for 2028"), right=True)
case("another figure", "those who do not", {"q.md": "Of 900 members, 30% come every week.\n"}, W("630 members do not come every week"), right=True)
case("another figure", "a limit in the same line", {"e.md": "Leverage is 2.4x (covenant 3.5x).\n"}, W("Leverage of 2.4x leaves room under the covenant of 3.5x"), open_=["2.4x", "3.5x"])          # "leaves room" is more than the source says
case("another figure", "rows counted", {"calls.csv": "Call,Agent,Minutes\n1,Alder,12\n2,Birch,31\n3,Alder,9\n"}, T("Calls by agent", [["Agent", "Calls"], ["Alder", "2"], ["Birch", "1"]]), right=True)

# ---- lists with a day, and names with a number
case("another row", "a list with two names", {"tx.csv": "Date,Region,Product,Units\n2025-10-10,Centre,Pump,43\n2025-10-09,West,Valve,59\n2025-10-08,East,Tap,71\n"},
     T("Units sold, 2025", [["Region", "Units"], ["Centre", "43"], ["West", "71"], ["East", "59"]]), traced=["43"], open_=["71", "59"])
case("another row", "line 2 is not line 4", {"l.csv": "Output (t),Line 1,Line 2,Line 4\nMar 2025,204,457,920\n"}, W("Line 2 made 920 t in March 2025"), open_=["920 t"])
case("another row", "line 2 is line 2", {"l.csv": "Output (t),Line 1,Line 2,Line 4\nMar 2025,204,457,920\n"}, W("Line 2 made 457 t in March 2025"), traced=["457 t"])
case("another row", "phase 1", {"l.md": "Phase 1 costs EUR 310k. Phase 2 costs EUR 450k.\n"}, W("Phase 1 costs EUR 450k"), open_=["EUR 450k"])
case("another row", "two languages", {"b.csv": "EUR m,2024,2025\nTicket income,31.5,34.2\nCatering income,8.9,9.8\n"},
     T("الإيرادات، مليون يورو", [["مليون يورو", "2024", "2025"], ["التذاكر", "٣١٫٥", "٩٫٨"], ["المطاعم", "٨٫٩", "٣٤٫٢"]]), open_=["٣١٫٥", "٨٫٩", "٩٫٨", "٣٤٫٢"])
case("another row", "two languages, right", {"b.csv": "EUR m,2024,2025\nTicket income,31.5,34.2\nCatering income,8.9,9.8\n"},
     T("الإيرادات، مليون يورو", [["مليون يورو", "2024", "2025"], ["التذاكر", "٣١٫٥", "٣٤٫٢"], ["المطاعم", "٨٫٩", "٩٫٨"]]), traced=["٣١٫٥", "٣٤٫٢", "٨٫٩", "٩٫٨"])

# ---- spans of time
case("terms", "after for", {"r.md": "The contract runs for 6 years and costs EUR 90,000 a year.\n"}, W("The contract runs for 9 years and costs EUR 90,000 a year"), wrong=["9 years"], traced=["EUR 90,000"])
case("terms", "in business", {"r.md": "The firm has been in business for 15 years.\n"}, W("The firm has been in business for 15 years"), traced=["15 years"])
case("terms", "a time frame", {"r.md": "Sales were EUR 4m.\n"}, W("Sales of EUR 4m have not moved for years", "In the next 3 years we open two shops"), open_=["EUR 4m"])
case("terms", "a cell of nearly nothing", {"c.xlsx": K.Book({"S": [["EUR k", "2025"], ["Churn rate", 1e-300]]})}, W("Churn rate 5% in 2025"), right=True)

# ---- two measures under one name
COST = {"baseline.xlsx": K.Book({"Cost baseline": [["Cost baseline"], ["EUR k unless stated"], [], ["Cost pool", "FY24A", "FY25A", "FTE Dec-25"], ["Procurement", 116080, 123400, 74], ["Logistics", 22140, 24310, 310],
                                                   ["Manufacturing overhead", 27950, 29180, 512], ["SG&A", 33420, 36110, 344], ["Total", 199590, 213000, 1240]]})}
PAGE1 = ("Costs reached EUR 213m", [("table", "Cost base, EUR m", [["EUR m", "FY24A", "FY25A"], ["Procurement", "116.1", "123.4"], ["Logistics", "22.1", "24.3"], ["Manufacturing overhead", "28.0", "29.2"], ["SG&A", "33.4", "36.1"], ["Total", "199.6", "213.0"]])])
for name, part in (
    ("units", ("table", "Units by region", [["Units sold, thousand", "2024", "2025"], ["Germany", "42", "45"], ["France", "31", "33"], ["Others", "23", "26"], ["Total", "96", "104"]])),
    ("units, a bar for all", ("bars", "Units sold, thousand", ["Germany", "France", "Others", "Total"], {"2025": [45, 33, 26, 104]})),
    ("units, only the total", ("table", "Units", [["Units sold, thousand", "2024", "2025"], ["Total", "96", "104"], ["of which export", "38", "41"]])),
    ("capital spending", ("table", "Capital spending", [["Capex, EUR m", "2024", "2025"], ["Lyon", "4.1", "5.2"], ["Gent", "3.3", "2.6"], ["Total", "7.4", "7.8"]])),
    ("capital spending by pool", ("table", "Capital spending", [["Capex, EUR m", "2024", "2025"], ["Logistics", "4.1", "5.2"], ["SG&A", "0.3", "0.6"]])),
    ("jobs", ("table", "Jobs", [["Employees", "2024", "2025"], ["Total", "1,630", "1,690"], ["Women", "610", "640"]])),
    ("revenue", ("table", "Revenue by country", [["Revenue, EUR m", "2024", "2025"], ["Total", "229.5", "241.3"], ["of which Germany", "141.0", "150.2"]])),
    ("accidents", ("bars", "Accidents a year", ["Logistics", "Manufacturing overhead"], {"2024": [14, 9], "2025": [11, 6]})),
    ("accidents with a total", ("table", "Safety", [["Accidents", "2024", "2025"], ["Logistics", "14", "11"], ["Manufacturing overhead", "9", "6"], ["Total", "23", "17"]])),
    ("sick days", ("bars", "Sick days per head", ["2024", "2025"], {"Logistics": [14.2, 15.1], "SG&A": [8.1, 7.7]})),
    ("tonnes", ("table", "Freight", [["Tonnes moved, thousand", "2024", "2025"], ["Logistics", "410", "432"], ["Total", "410", "432"]])),
    ("peers", ("table", "Cost at peers", [["Peer costs, EUR m", "2024", "2025"], ["Logistics", "18.4", "19.0"], ["SG&A", "29.9", "30.2"], ["Total", "171.0", "176.5"]])),
    ("employees who left", ("bars", "Employees who left", ["2024", "2025"], {"Logistics": [24, 31], "SG&A": [12, 17]}))):
    case("two measures", name, COST, [PAGE1, ("The other side of it", [part])], right=True)
case("two measures", "the costs again, wrong", COST, [PAGE1, ("Two pools make most of it", [("table", "Costs by pool, EUR m", [["EUR m", "FY24A", "FY25A"], ["Logistics", "22.1", "24.3"], ["SG&A", "33.4", "31.6"]])])], wrong=["31.6"])
case("two measures", "the total again, without the rows it is made of", COST, [PAGE1, ("Two pools make most of it", [("table", "Costs, EUR m", [["EUR m", "FY24A", "FY25A"], ["Total", "199.6", "231.0"]])])], open_=["231.0"])

# ---- a figure that is only near
KPI = {"databook.xlsx": K.Book({
    "KPIs": [["Northwind, KPIs"], ["", "FY23A", "FY24A", "FY25A", "FY26A"], ["ARR (USD m)", 31.4, 39.6, 48.7, 53.2], ["Net revenue retention", *[(v, "0%") for v in (1.12, 1.10, 1.08, 1.07)]], ["Customers", 412, 486, 541, 566],
             ["Gross margin", *[(v, "0.0%") for v in (.762, .771, .783, .786)]], ["CAC payback (months)", 19, 21, 24, 26]],
    "Cohorts": [["Segment", "ARR share", "NRR", "Logo churn"], ["Enterprise", (.58, "0%"), (1.14, "0%"), (.032, "0.0%")], ["Mid-market", (.29, "0%"), (1.02, "0%"), (.081, "0.0%")], ["SMB", (.13, "0%"), (.88, "0%"), (.197, "0.0%")]]})}
FYS = ["FY23A", "FY24A", "FY25A", "FY26A"]
case("rounded to ten", "a rate in a table", KPI, T("Retention at Northwind", [["", *FYS], ["Net revenue retention", "110%", "110%", "110%", "110%"]]), traced=["110%"], open_=["110%", "110%", "110%"])          # one figure of four from this sheet does not show that the table is made of it
case("rounded to ten", "customers in a table", KPI, T("Customers of Northwind", [["", *FYS], ["Customers", "410", "486", "541", "566"]]), wrong=["410"], traced=["486", "541", "566"])
case("rounded to ten", "every one of them", KPI, T("Customers", [["", *FYS], ["Customers", "410", "490", "540", "570"]]), right=True)
case("rounded to ten", "about", KPI, W("The company serves about 570 customers in FY26A"), traced=["570"])
case("rounded to ten", "hundreds in a sentence", {"s.md": "The site employs 1,187 people.\n"}, W("The site employs 1,200 people"), traced=["1,200"])
case("rounded to ten", "a rate in words", KPI, W("Net revenue retention holds at 110% in FY26A", title="Northwind keeps its customers"), open_=["110%"])
case("rounded to ten", "a rate in a cohort", KPI, T("Net retention by segment", [["Segment", "NRR"], ["Enterprise", "110%"], ["Mid-market", "100%"], ["SMB", "88%"]], title="Cohorts"), open_=["110%", "100%"], traced=["88%"])

# ---- a subject that no source has
LEVERS = {"levers.xlsx": K.Book({"Cost baseline": [["EUR k", "FY25A", "FTE Dec-25"], ["Logistics", 24310, 310], ["SG&A", 36110, 344], ["Total", 213000, 1240]],
                                 "Levers": [["Lever", "Run-rate savings (EUR m)", "One-off cost (EUR m)"], ["Supplier consolidation", 5.2, 1.1], ["Network redesign", 2.4, 4.6], ["Spans and layers", 2.3, 3.5]]})}
for say, shown in (("IT costs EUR 4.6m", "EUR 4.6m"), ("Energy costs EUR 24.3m", "EUR 24.3m"), ("Every month of delay costs EUR 1.1m", "EUR 1.1m"), ("The competitor runs with 1,240 FTE", "1,240"), ("Inflation costs EUR 5.2m", "EUR 5.2m"),
                   ("The French plant has 310 FTE", "310"), ("Marketing costs EUR 36.1m", "EUR 36.1m"), ("Rent savings are EUR 2.3m", "EUR 2.3m")):
    case("no such subject", say, LEVERS, W(say), open_=[shown])
for say, shown in (("Kvist serves 541 customers", "541"), ("Peers reach a gross margin of 78.3%", "78.3%"), ("The leader's ARR is USD 48.7m", "USD 48.7m"), ("Kvist has a net revenue retention of 114%", "114%"), ("Peers have a CAC payback of 24 months", "24 months")):
    case("no such subject", say, KPI, W(say), open_=[shown])
case("no such subject", "a column of a rival", KPI, T("Benchmarks, FY26A", [["", "Northwind", "Kvist"], ["Net revenue retention", "107%", "112%"], ["Gross margin", "78.6%", "77.1%"]]), open_=["107%", "78.6%", "112%", "77.1%"])          # "Benchmarks" are no word of the source
case("no such subject", "said in other words", LEVERS, W("Redesigning the network costs EUR 4.6m once", "Consolidating suppliers saves EUR 5.2m a year", "Logistics cost us EUR 24.3m"), open_=["EUR 4.6m", "EUR 5.2m", "EUR 24.3m"])
case("no such subject", "we", KPI, W("We serve 566 customers in FY26A", "Our gross margin reached 78.6%"), traced=["566", "78.6%"])

# ---- totals of rows that are only some of them
case("part of a total", "jobs", COST, T("Jobs by country", [["Employees", "2024", "2025"], ["Germany", "610", "640"], ["France", "420", "400"], ["Total", "1,630", "1,690"]]), right=True)
case("part of a total", "two bars", COST, C("bars", "Units sold, thousand", ["Germany", "France", "Total"], {"2025": [45, 33, 104]}), right=True)
case("part of a total", "trucks", COST, T("Trucks", [["Trucks", "2025"], ["Own", "64"], ["Leased", "12"], ["Total", "101"]]), right=True)
case("part of a total", "the parts are more than it", {"n.md": "Notes\n"}, T("Capex, EUR m", [["EUR m", "2025"], ["Lyon", "5.2"], ["Gent", "2.6"], ["Total", "7.1"]]), open_=["7.1"])
case("part of a total", "two digits changed places", {"n.md": "Notes\n"}, T("Capex, EUR m", [["EUR m", "2025"], ["Lyon", "15.2"], ["Gent", "12.6"], ["Hull", "31.4"], ["Total", "52.9"]]), open_=["52.9"])

# ---- the person's own words
SAID = "Units sold, thousand: Germany 42 in 2024 and 45 in 2025, France 31 and 33, others 23 and 26, so 96 and 104 in all. Accidents: logistics 14 in 2024 and 11 in 2025, manufacturing overhead 9 and 6."
case("the chat", "two years named once", COST, [PAGE1, ("Volumes grew", [("table", "Units by region", [["Units sold, thousand", "2024", "2025"], ["Germany", "42", "45"], ["France", "31", "33"], ["Others", "23", "26"], ["Total", "96", "104"]])]),
                                               ("Accidents fell", [("bars", "Accidents a year", ["Logistics", "Manufacturing overhead"], {"2024": [14, 9], "2025": [11, 6]})])], chat=SAID,
     traced=["42", "45", "31", "33", "23", "26", "14", "9", "11", "6"], open_=["96", "104"])          # totals are not added up
case("the chat", "millions said once", {}, T("Sales, EUR m", [["EUR m", "2024", "2025"], ["Shops", "12.1", "13.4"], ["Web", "3.2", "4.9"]]), chat="Sales in EUR m: shops 12.1 in 2024 and 13.4 in 2025, web 3.2 and 4.9.", traced=["12.1", "13.4", "3.2", "4.9"])

# ---- names that hold numbers
AGING = {"wc.xlsx": K.Book({"Aging": [["Bucket", "EUR k", "Share"], ["Not due", 27502, (.65, "0%")], ["1-30 days", 8038, (.19, "0%")], ["31-60 days", 3808, (.09, "0%")], ["Over 60 days", 2962, (.07, "0%")], ["Total", 42310, (1, "0%")]]})}
case("bands", "age of receivables", AGING, C("bars", "Receivables by age, EUR m", ["Not due", "1-30 days", "31-60 days", "Over 60 days"], {"Receivables": [27.5, 8.0, 3.8, 3.0]}), open_=["27.5", "8", "3.8", "3"])          # no word of the book says that these are receivables
case("bands", "in words", AGING, W("The 31-60 days bucket holds EUR 3.8m"), traced=["EUR 3.8m"], count=1)
case("bands", "swapped", AGING, T("Receivables by age, EUR k", [["Bucket", "EUR k"], ["1-30 days", "3,808"], ["31-60 days", "8,038"]]), wrong=["3,808", "8,038"])
case("bands", "ages", {"v.csv": "Age,Visitors\n18-29,410\n30-44,655\n45-64,820\n65+,390\n"}, C("bars", "Visitors by age", ["18-29", "30-44", "45-64", "65+"], {"Visitors": [410, 655, 820, 390]}), traced=["410", "655", "820", "390"])

# ---- worked out on the page
WC = {"wc.xlsx": K.Book({"NWC": [["Days", "Dec-24", "Dec-25", "Peer median"], ["DSO", 58, 61, 48], ["DIO", 71, 78, 64], ["DPO", 52, 50, 57]]})}
case("on the page", "a gap to peers", WC, T("Working capital in days", [["Days", "Dec-24", "Dec-25", "Peers", "Gap"], ["DSO", "58", "61", "48", "13"], ["DIO", "71", "78", "64", "14"], ["DPO", "52", "50", "57", "(7)"]]), traced=["58", "61", "48"], open_=["13", "14", "(7)"])          # a column of gaps is not worked out again
case("on the page", "a gap that is wrong", WC, T("Working capital in days", [["Days", "Dec-24", "Dec-25", "Peer median", "Gap"], ["DSO", "58", "61", "48", "13"], ["DIO", "71", "78", "64", "41"], ["DPO", "52", "50", "57", "(7)"]]), open_=["41"])
case("on the page", "growth and a share in the title", {"b.csv": "EUR k,FY24A,FY25A,Addressable FY25\nLogistics,22140,24310,4862\nSG&A,33420,36110,2889\nTotal,199590,213000,40943\n"},
     T("Cost base, EUR m", [["EUR m", "FY24A", "FY25A", "Addressable"], ["Logistics", "22.1", "24.3", "4.9"], ["SG&A", "33.4", "36.1", "2.9"], ["Total", "199.6", "213.0", "40.9"]], title="Costs grew 7% to EUR 213m, and 19% of them can be addressed"), traced=["EUR 213m"])

# ---- why a figure is not traced, and exact cells
case("exact cells", "the figure stands further right", KPI, W("Gross margin rose 240 bps in three years, from 76.2% to 78.6%"), traced=["76.2%", "78.6%"], open_=["240 bps"])
case("exact cells", "a typed 12 is not 12.2", {"l.xlsx": K.Book({"L": [["Lever", "Savings (EUR m)"], ["Suppliers", (6.9, "0.0")], ["Network", (5.1, "0.0")], ["Total", (12.0, "0.0")]]})}, T("Savings, EUR m", [["Lever", "Savings"], ["Suppliers", "6.9"], ["Network", "5.1"], ["Total", "12.2"]]), open_=["12.2"])

# ---- the whole beside its part: the part is traced, and the whole is neither wrong nor added up
SITES = {"staff.csv": "Site,Staff,Sick days\nLyon,131,410\nTurin,79,260\nPorto,60,95\n"}
SPENT = {"p.csv": "Project,Budget EUR k,Spent EUR k\nAtlas,900,610\nBoreas,400,390\nCygnus,1200,1310\n"}
for name, files, say, more in (
    ("staff", SITES, "Lyon has 131 of 270 staff", dict(traced=["131"], open_=["270"])), ("employs", SITES, "Lyon employs 131 of our 270 people", {}), ("out of", SITES, "Porto: 95 out of 765 sick days", dict(traced=["95"], open_=["765"])),
    ("beds", {"w.csv": "Ward,Beds\nA,24\nB,18\nC,30\n"}, "Ward A has 24 of 72 beds", dict(traced=["24"], open_=["72"])), ("a budget", SPENT, "Boreas has spent EUR 390k of EUR 400k", dict(traced=["EUR 390k"], open_=["EUR 400k"])),
    ("leased", {"g.md": "The fleet has 31 aircraft, of which 12 are leased.\n"}, "12 of the 31 aircraft are leased", dict(traced=["12"], open_=["31"])),
    ("payroll", {"i.csv": "Item,USD\nMarketing,184230\nPayroll,1262900\nTravel,38410\n"}, "Payroll is USD 1.26m of USD 1.49m in costs", dict(traced=["USD 1.26m"], open_=["USD 1.49m"])),
    ("german", {"w.csv": "Werk;Mitarbeiter\nKiel;131\nUlm;79\n"}, "Kiel hat 131 von 210 Mitarbeitern", dict(traced=["131"], open_=["210"])),
    ("a slash", SPENT, "Boreas EUR 390k / EUR 400k", {}), ("what is left", SPENT, "Atlas still has EUR 290k of its budget", {}), ("remaining", SPENT, "Remaining budget of Atlas: EUR 290k", {}), ("left", SPENT, "Atlas has EUR 290k left", {})):
    case("the whole", name, files, W(say), **{"right": True, **more})
    case("the whole", f"{name}, as a title", files, W("Orders came back in spring", title=say), right=True)
case("the whole", "the part is wrong", SITES, W("Lyon has 113 of 270 staff"), wrong=["113"])

# ---- what one of them costs
SOLD = {"b.csv": "Item,EUR m,Units\nBikes,24,12000\nScooters,9,18000\nHelmets,1.5,60000\n"}
for say in ("A bike brings EUR 2,000, a scooter EUR 500", "A scooter costs EUR 500", "Helmets go for EUR 25", "Scooters are EUR 500", "Bikes sell for EUR 2,000 each"):
    case("a price", say, SOLD, W(say), right=True)
case("a price", "a wrong total", SOLD, T("Sales, EUR m", [["Item", "EUR m"], ["Bikes", "24"], ["Scooters", "19"], ["Helmets", "1.5"]]), wrong=["19"])

# ---- units at the end of a heading
for head in ("EV/EBITDA", "EV/EBITDA multiple", "P/E", "EV/Sales"):
    case("units", head, {"d.csv": f"Company,{head}\nNorda,9.4\nVelt,11.2\nOrsa,7.9\n"}, T("Peers", [["Company", head], ["Norda", "9.4x"], ["Velt", "12.2x"], ["Orsa", "7.9x"]]), traced=["9.4x", "7.9x"], wrong=["12.2x"])
case("units", "Output GWh", {"d.csv": "Plant,Output GWh\nNorth,310\nSouth,240\nEast,512\n"}, C("bars", "Output by plant, GWh", ["North", "South", "East"], {"Output, GWh": [310, 420, 512]}), traced=["310", "512"], wrong=["420"])
case("units", "Volume kt", {"d.csv": "Year,Volume kt,Price EUR/t\n2023,410,212\n2024,395,230\n2025,432,221\n"}, T("Volume", [["", "2023", "2024", "2025"], ["Volume, kt", "410", "359", "432"]]), traced=["410", "432"], wrong=["359"])
case("units", "Distance km", {"d.csv": "Route,Distance km\nA1,310\nB2,240\n"}, T("Routes", [["Route", "Distance, km"], ["A1", "310"], ["B2", "240"]]), traced=["310", "240"])
case("units", "a letter is no unit", {"d.csv": "Plant,Tonnes at site T\nNorth,310\n"}, T("Tonnes at site T", [["Plant", "Tonnes at site T"], ["North", "310"]]), traced=["310"])

case("one sentence", "debt less cash", {"g.md": "Gross debt EUR 84m, cash EUR 19m, net debt EUR 65m. EBITDA EUR 26m.\n"}, W("Debt of EUR 84m less cash of EUR 19m leaves EUR 65m"), traced=["EUR 19m"], open_=["EUR 84m", "EUR 65m"])
case("one sentence", "bought and sold", {"g.md": "The fund bought shares for EUR 48m and sold bonds for EUR 31m, a net EUR 17m.\n"}, W("The fund put EUR 48m into shares and took EUR 31m out of bonds"), open_=["EUR 48m", "EUR 31m"])

# ---- a year that belongs to the comparison
TRAM = {"tram.csv": "Metric,2023,2024,2025\nPassengers,1310000,1405000,1498000\n"}
for say in ("Passengers climbed to 1.50 million, the most since 2023", "Passengers reached 1.50 million, a gain of 14% on 2023", "Passengers: 1.50 million, following 1.41 million in 2024", "Passengers came to 1.50 million, after 1.41 million in 2024",
            "Passengers stand at 1.50 million, well above their 2023 level", "With 1.50 million passengers we are past 2023", "Passengers came to 1.50 million, the best year since 2023"):
    case("a year to compare", say, TRAM, W(say), **{"open_" if "level" in say or "past" in say else "traced": ["1.50 million"]})
case("a year to compare", "its own year", TRAM, W("Passengers came to 1.31 million in 2024"), wrong=["1.31 million"])
case("a year to compare", "fell below", {"t.csv": "Metric,2023,2025\nComplaints,612,488\n"}, W("Complaints fell to 488, below their 2023 level"), traced=["488"])

# ---- scales the reader has to know, and those it does not
for head, on, a, b in (("百万円", "億円", "27,350", "273.5"), ("万元", "亿元", "2735", "0.2735"), ("千円", "百万円", "273500", "273.5")):
    case("scales", f"{head} and {on}", {"a.xlsx": K.Book({"S": [[head, "2025"], ["売上高", float(a.replace(",", ""))]]})}, T(on, [[on, "2025"], ["売上高", b]]), traced=[b])
for unit, small in (("tys. PLN", "mln PLN"), ("тыс. руб.", "млн руб."), ("tkr", "mkr"), ("천원", "백만원")):
    case("scales", unit, {"a.csv": f"{unit},2025\nABC,27350\n"}, T(small, [[small, "2025"], ["ABC", "27.35"]]), right=True)
for head, on, names, rows in (("Milliers d'euros", "k€", "2024;2025", [("Ventes", "4 310", "4 720"), ("Loyer", "812", "835")]), ("R$ mil", "R$ mil", "2024;2025", [("Receita", "4.310", "4.720")]), ("Bin TL", "Bin TL", "2024;2025", [("Gelir", "4.310", "4.720")])):
    case("scales", head, {"a.csv": f"{head};{names}\n" + "".join(";".join(r) + "\n" for r in rows)}, T(f"{rows[0][0]}, {on}", [[on, "2024", "2025"], *[list(r) for r in rows]]), traced=[v for r in rows for v in r[1:]])
case("scales", "R$ milhões", {"a.csv": "R$ mil;2025\nReceita;4.310\nCusto;1.250\n"}, T("Receita, R$ milhões", [["R$ milhões", "2025"], ["Receita", "4,3"], ["Custo", "1,3"]]), traced=["4,3", "1,3"])
case("scales", "Milyon TL", {"a.csv": "Bin TL;2025\nGelir;4.310\nGider;1.250\n"}, T("Gelir, Milyon TL", [["Milyon TL", "2025"], ["Gelir", "4,3"], ["Gider", "1,3"]]), traced=["4,3", "1,3"])
case("scales", "bilhão in words", {"a.md": "A receita foi de R$ 1,05 bilhão em 2025.\n"}, W("Receita de R$ 1,05 bilhão em 2025"), traced=["R$ 1,05 bilhão"])
case("scales", "the sign first", {"a.md": "2025 yılında doluluk %74,8 oldu.\n"}, W("Doluluk 2025 yılında %74,8"), traced=["%74,8"])

# ---- a total and its parts in one sentence
BUDGET = {"notes.md": "The budget is EUR 52.6 million, including EUR 21.3 million for glass and EUR 7.8 million for heating.\n"}
case("parts in a sentence", "a table", BUDGET, T("What it is spent on", [["Part", "Budget, EUR m"], ["Glass", "21.3"], ["Heating", "7.8"]]), traced=["21.3", "7.8"])
case("parts in a sentence", "bars", BUDGET, C("bars", "Budget, EUR m", ["Glass", "Heating"], {"Budget": [21.3, 7.8]}), traced=["21.3", "7.8"])
case("parts in a sentence", "of which", {"n.md": "The order is worth USD 9.4m, of which glass USD 3.1m and frames USD 2.2m.\n"}, T("The order", [["Part", "Order, USD m"], ["Glass", "3.1"], ["Frames", "2.2"]]), traced=["3.1", "2.2"])
case("parts in a sentence", "the total is wrong", BUDGET, W("The budget is EUR 56.2 million"), open_=["EUR 56.2 million"])

# ---- a share of the total, and one of its own
RESORT = {"r.csv": "Region,Visits,Sales EUR,Cost EUR,Margin\nAlps,41000,5200000,3224000,0.38\nCoast,30000,4100000,2870000,0.30\nLakes,17000,2230000,1650200,0.26\nTotal,88000,11530000,7744200,0.33\n"}
for say in ("Alps keeps 38.0% of sales as profit", "Alps keeps 38.0% of its sales", "The Coast earns 30% of sales", "Lakes: 26% of its sales are left as margin"):
    case("a share", say, RESORT, W(say), right=True)
case("a share", "of the total, right", RESORT, W("Alps brings 45% of total sales"), traced=["45%"])
case("a share", "of the total, wrong", RESORT, W("Alps brings 54% of total sales"), open_=["54%"])

# ---- a year that has two columns
TWICE = {"g.csv": "EUR k,2023,2024 first published,2024 restated,2025\nRevenue,54100,58300,57200,61400\nOperating profit,7030,7900,7050,8600\n"}
for say in ("Operating margin is 14.0%, against 12.3%", "Operating margin rose to 14.0% from 12.3%", "Operating margin was 14.0% in 2025, against 13.6% a year earlier", "Operating margin is 14.0%, up from 12.3%"):
    case("two versions of a year", say, TWICE, W(say), right=True)

# ---- the words that hold the check back
THEATRE = {"t.csv": "EUR m,2024,2025\nTicket income,310.2,341.8\nCatering,41.0,44.6\nSurplus before tax,60.4,71.9\n"}
TABLE = [["EUR m", "2024", "2025"], ["Ticket income", "310.2", "314.8"], ["Catering", "41.0", "44.6"]]
case("held back", "before tax in the title", THEATRE, T("Income, EUR m", TABLE, title="Surplus before tax is EUR 71.9m"), traced=["EUR 71.9m"], wrong=["314.8"])
case("held back", "after tax in the title", THEATRE, T("Income, EUR m", TABLE, title="The result after income tax held up"), wrong=["314.8"])
case("held back", "before the move", THEATRE, T("Before the move, EUR m", TABLE), wrong=["314.8"])          # the other rows are the source's own: both values are told, and whether the move is the reason nobody here knows
for sheet in ("Budget", "Plan", "Spending"):
    case("held back", f"a sheet called {sheet}", {"b.xlsx": K.Book({sheet: [["EUR m", "2024/25", "2025/26"], ["Parks", 218.4, 231.9], ["Roads", 402.7, 410.3], ["Schools", 512.1, 520.6]]})},
         T("Key figures, EUR m", [["EUR m", "2024/25", "2025/26"], ["Parks", "218.4", "239.1"], ["Roads", "402.7", "410.3"], ["Schools", "512.1", "520.6"]]), wrong=["239.1"])
case("held back", "the plan beside the actual figures", {"b.xlsx": K.Book({"Budget": [["EUR m", "2025"], ["Parks", 231.9], ["Roads", 410.3]], "Actual": [["EUR m", "2025"], ["Paths", 12.0], ["Bridges", 31.5]]})},
     T("Spending by department, EUR m", [["EUR m", "2025"], ["Parks", "239.1"], ["Roads", "410.3"]]), open_=["239.1"])
DE = {"t.csv": "Mio. EUR;2024;2025\nEintrittskarten;31,2;34,2\nGastronomie;8,1;9,8\nPersonalkosten;21,0;22,7\n"}
for title in ("Das Theater nahm mit den Karten mehr ein", "Mehr als im Jahr zuvor", "Der Betrieb kostet mehr als im Vorjahr"):
    case("held back", title, DE, T("Zahlen, Mio. EUR", [["Mio. EUR", "2024", "2025"], ["Eintrittskarten", "31,2", "34,2"], ["Gastronomie", "8,1", "22,7"], ["Personalkosten", "21,0", "9,8"]], title=title), wrong=["22,7", "9,8"])
case("held back", "a town in a German title", DE, T("Zahlen Hamburg, Mio. EUR", [["Mio. EUR", "2024", "2025"], ["Gastronomie", "3,1", "3,8"]], title="In Hamburg läuft es anders"), right=True)

# ---- a decimal that is a percentage
RATES = {"o.csv": "Metric,2024,2025\nOccupancy,0.744,0.768\nFill rate,0.744,0.768\nCollection,0.981,1.104\nRooms,120,124\n"}
case("decimals", "right", RATES, T("How full we are", [["", "2024", "2025"], ["Occupancy", "74.4%", "76.8%"], ["Fill rate", "74.4%", "76.8%"], ["Collection", "98.1%", "110.4%"]]), traced=["74.4%", "76.8%", "74.4%", "76.8%", "98.1%", "110.4%"])
case("decimals", "wrong", RATES, T("Key figures", [["", "2024", "2025"], ["Occupancy", "47.4%", "76.8%"], ["Fill rate", "47.4%", "76.8%"]]), wrong=["47.4%", "47.4%"], traced=["76.8%", "76.8%"])

# ---- names in sentences
OURS = {"k.csv": '"Metric","2023","2024","2025","LTM Jun-26"\nNet revenue retention,112%,110%,108%,107%\nEBITDA margin,11.2%,13.1%,14.8%,15.8%\nGross margin,76.2%,77.1%,78.3%,78.6%\n'}
case("no such subject", "of somebody else", OURS, W("The net revenue retention of peers is 112%", "The gross margin of Kvist was 78.3%", title="They do better"), open_=["112%", "78.3%"])
case("no such subject", "a year to come", OURS, T("Forecast", [["", "2027", "2028"], ["Net revenue retention", "107%", "108%"], ["EBITDA margin", "15.8%", "18%"]]), open_=["107%", "108%", "15.8%", "18%"])
case("no such subject", "the same twelve months", OURS, T("KPIs", [["", "2025", "LTM Jun-26"], ["Net revenue retention", "108%", "107%"], ["EBITDA margin", "14.8%", "15.8%"]]), traced=["107%", "15.8%"])
case("rounded to ten", "a ratio over one", {"k.csv": "Metric,2024,2025\nNet revenue retention rate,1.12,1.08\n"}, T("KPIs", [["", "2024", "2025"], ["Net revenue retention rate", "112%", "118%"]]), wrong=["118%"])
PLANT = {"p.csv": "Metric,2024,2025\nBottles filled,7512000,7864000\nEmployees,802,874\n", "m.csv": "EUR m,2024,2025\nTicket income,310.2,341.8\nCatering income,41.0,44.6\n"}
case("names in sentences", "a verb for the noun", PLANT, W("The plant filled 7.86 million bottles in 2025", "The site employs 874 people in 2025"), traced=["7.86 million", "874"])
case("names in sentences", "swapped digits", PLANT, W("The plant filled 7.68 million bottles in 2025"), open_=["7.68 million"])
case("names in sentences", "employs", PLANT, W("The site employs 847 people in 2025"), open_=["847"])
case("names in sentences", "only the unit differs", PLANT, W("Tickets brought in EUR 341.8bn in 2025"), open_=["EUR 341.8bn"])
case("names in sentences", "another subject with the digits", PLANT, W("The market is worth EUR 341.8bn in 2025"), right=True)

# ---- a figure without a year
REJECTS = {"q.csv": "Metric,2024,2025\nReject rate,3.4%,2.7%\nOutput (t),5400,5900\n"}
case("no year", "fell to", REJECTS, W("The reject rate fell to 3.4%"), open_=["3.4%"])
case("no year", "is", REJECTS, W("The reject rate is 3.4%"), open_=["3.4%"])
case("no year", "the newest", REJECTS, W("The reject rate fell to 2.7%", "Output is 5,900 t"), traced=["2.7%", "5,900 t"])
case("no year", "from the older one", REJECTS, W("The reject rate fell from 3.4% to 2.7%"), traced=["3.4%", "2.7%"])
case("no year", "a year on the page", REJECTS, W("The reject rate was 3.4%", title="Where we stood in 2024"), open_=["3.4%"])          # the writer is asked to name the year


@pytest.mark.parametrize("files,pages,chat,want", CASES)
def test_the_first_review(here, files, pages, chat, want):
    t = trace(files, pages, chat)
    assert not verdict(t, want)
    if "count" in want:
        assert t.total == want["count"], [x.item.shown for x in t.found]


# ------------------------------------------------------------------------------- what the script itself says of a figure
def _made(figures, rows, title="Sales index, 2023 = 100", files=("s.csv",)):
    d = Deck()
    d.given(*files)
    d.figures(figures)
    p = d.page("How sales went", source="Company figures")
    p.table(p.body, rows, title=title)
    return d


def _s(text="EUR m,2023,2024,2025\nSales,80,88,100\n"):
    with open("s.csv", "w", encoding="utf-8") as f:
        f.write(text)


@pytest.mark.parametrize("figures,rows,title", [
    ({"in 2024": ("110", "88 / 80 * 100"), "in 2025": ("125", "100 / 80 * 100")}, [["", "2024", "2025"], ["Sales", "110", "125"]], "Sales against 2023"),
    ({"in 2024": ("168", "80 + 88"), "in 2025": ("268", "80 + 88 + 100")}, [["", "2024", "2025"], ["Sales", "168", "268"]], "Sales since the opening, EUR m"),
    ({"in 2024": ("96", "assumed"), "in 2025": ("104", "assumed")}, [["", "2024", "2025"], ["Sales", "96", "104"]], "Sales with the new shop, EUR m")])
def test_a_figure_with_a_right_sum_or_an_assumption_is_no_fault(here, figures, rows, title):
    """The writer did all that the guide asks, and could clear the fault only by changing a right figure."""
    _s()
    faults, said = saved(_made(figures, rows, title), "claimed.pptx")
    assert not [w for _, w in faults if "the slide says" in w], faults
    assert "s.csv says" in said, said                            # that the source has another value under the name is still told


@pytest.mark.parametrize("claim", ["88 / 80 * 90", "80 + 80", ""])
def test_a_wrong_sum_clears_nothing(here, claim):
    """A stated sum that does not give the figure is no excuse for it."""
    _s()
    faults, said = saved(_made({"in 2024": ("89", claim)} if claim else {}, [["EUR m", "2024", "2025"], ["Sales", "89", "100"]], "Sales, EUR m"), "wrong.pptx")
    assert any("89" in w and "88" in w for _, w in faults), (faults, said)


def test_given_adds_to_what_was_given_before(here):
    """The second call dropped the files and the words of the first one."""
    _s()
    with open("c.csv", "w", encoding="utf-8") as f:
        f.write("EUR m,2024,2025\nCosts,61,64\n")
    d = Deck()
    d.given("s.csv", text="Staff: 41 people")
    d.given("c.csv", "s.csv", text="Shops: 12")
    assert d.material == ["s.csv", "c.csv"] and "41 people" in d._given_text and "Shops: 12" in d._given_text
    p = d.page("How the year went", source="Books")
    p.table(p.body, [["EUR m", "2024", "2025"], ["Sales", "88", "100"], ["Costs", "61", "64"]], title="Sales and costs, EUR m")
    faults, said = saved(d, "two.pptx")
    assert not [w for _, w in faults if "the slide says" in w] and said.splitlines()[-1] == "4 figures traced.", (faults, said)


def test_one_figure_is_said_as_one(here):
    assert D._count_said(trace({"s.csv": "EUR m,2025\nSales,100\n"}, W("Sales came to EUR 100m in 2025")), [1])[0] == "The one figure is traced."
    assert D._count_said(trace({"s.csv": "EUR m,2025\nSales,100\n"}, W("Bakers earn EUR 77m in 2025")), [1])[0] == "The one figure is not traced. Look at slide 1."
