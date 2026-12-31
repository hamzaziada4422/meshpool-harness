"""Whole decks with the files behind them, to measure how well the figures of a deck are traced: right decks that must
raise nothing, and wrong numbers planted in some of them. test_deck_trace_bench.py runs a quick part of them and
testkit/deck_trace_bench.py all. All companies, places and figures are invented.

A case is plain data. files: what the person sent (a text, or Book, Doc and Pdf below). pages: (title, parts). A part is
("table", title, rows), ("bars" | "stack" | "line" | "pie", title, names, {series: values}), ("bridge", title, steps),
("numbers", items) or ("words", items). made: "deck.py", or "plain" for a deck by hand in python-pptx.
A Plant changes one place of a right deck. clear=False: the item does not stand in the source under a label a reader would
call the same, so nobody can prove the figure wrong; "not traced" is the best answer there.
The cases were written before the matcher was run on them. A case is never dropped because it fails."""
from __future__ import annotations

import copy
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

SLIDES = Path(__file__).resolve().parents[1] / "defaults" / "skills" / "slides"
sys.path.insert(0, str(SLIDES))


class Book(dict):
    """A workbook: {sheet: rows}. A cell (value, number format) carries its format."""


class Doc(list):
    """A Word file: texts, and lists of rows for tables."""


class Pdf(list):
    """A PDF: the same."""


@dataclass
class Plant:
    kind: str            # value | unit | period | swap
    page: int
    part: int            # which part of the page; -1 is the page's title
    where: tuple         # table: (row, column) names; chart: (series, name); numbers: (label,); words and title: ()
    right: object
    wrong: object
    should: str = ""     # what the source says, for the report
    clear: bool = True


@dataclass
class Case:
    name: str
    trade: str
    lang: str
    files: dict
    pages: list
    plants: list = field(default_factory=list)
    made: str = "deck.py"
    chat: str = ""
    rtl: bool = False
    source: str = "Company figures"
    claims: dict = field(default_factory=dict)        # d.figures(...) of a script
    unread: tuple = ()                                 # files that must be named as not read


def P(kind, page, part, where, right, wrong, should="", clear=True):
    return Plant(kind, page, part, where if isinstance(where, tuple) else (where,), right, wrong, should or str(right), clear)


def swap(page, part, one, two, a, b):
    """Two rows whose figures stand in each other's place: two wrong numbers."""
    return [P("swap", page, part, one, a, b), P("swap", page, part, two, b, a)]


def pct(v, places=1):
    return v, "0%" if not places else "0." + "0" * places + "%"


CASES: list[Case] = []


def case(*a, **k):
    CASES.append(Case(*a, **k))


# ------------------------------------------------------------------ twelve decks with a wrong twin

case("retail_board", "retail", "en", {
    "trading.xlsx": Book({
        "P&L": [["Harbour & Finch, trading results"], ["EUR k"], [], ["", "2023", "2024", "2025"],
                ["Net sales", 118420, 126905, 134210], ["Online sales", 14210, 19035, 25500], ["Gross profit", 47368, 49493, 53684],
                ["Staff costs", 21316, 22209, 23084], ["Rent", 11842, 12183, 12616], ["EBITDA", 9474, 10152, 12079]],
        "Stores": [["Region", "Stores", "Sales per sq m (EUR)", "Like-for-like"], ["North", 48, 5210, pct(.031)], ["Centre", 61, 4870, pct(.014)],
                   ["South", 37, 4120, pct(-.023)], ["Total", 146]]}),
    "survey.md": "# Customer survey, October 2025\n\n1,840 shoppers answered.\n\n- 62% say delivery within two days matters most\n"
                 "- 27% returned at least one item\n- Net promoter score: 41 (2024: 36)\n"},
    [("Sales grew 5.8% in 2025 and margins came back", [
        ("numbers", [("EUR 134.2m", "net sales", "2025"), ("9.0%", "EBITDA margin", "2025"), ("146", "stores", "end of 2025")]),
        ("table", "Results, EUR m", [["EUR m", "2023", "2024", "2025"], ["Net sales", "118.4", "126.9", "134.2"], ["Gross profit", "47.4", "49.5", "53.7"],
                                     ["Staff costs", "21.3", "22.2", "23.1"], ["EBITDA", "9.5", "10.2", "12.1"]])]),
     ("Online sales nearly doubled in two years", [
         ("line", "Online sales, EUR m", ["2023", "2024", "2025"], {"Online sales": [14.2, 19.0, 25.5]}),
         ("words", ["**Delivery:** 62% of shoppers say delivery within two days matters most", "**Loyalty:** the net promoter score rose from 36 to 41",
                    "**Returns:** 27% returned at least one item"])]),
     ("The south lost sales while the north grew", [
         ("bars", "Like-for-like sales by region, %", ["North", "Centre", "South"], {"Like-for-like": [3.1, 1.4, -2.3]}),
         ("table", "Stores by region", [["Region", "Stores", "Sales per sq m (EUR)"], ["North", "48", "5,210"], ["Centre", "61", "4,870"], ["South", "37", "4,120"]])])],
    [P("unit", 1, 0, "net sales", "EUR 134.2m", "EUR 134.2bn", "134,210 (EUR k)"), P("value", 1, 1, ("Gross profit", "2025"), "53.7", "57.3"),
     P("period", 1, 1, ("EBITDA", "2025"), "12.1", "10.2"), P("value", 2, 0, ("Online sales", "2024"), 19.0, 19.9),
     P("value", 2, 1, (), "62%", "26%"), P("value", 2, 1, (), "from 36 to 41", "from 36 to 47", "41"),
     P("value", 3, 0, ("Like-for-like", "South"), -2.3, -3.2), *swap(3, 1, ("North", "Stores"), ("Centre", "Stores"), "48", "61")])

case("bank_quarter", "banking", "en", {
    "q3.xlsx": Book({
        "Income": [["USD m", "Q3 2025", "Q2 2025", "Q3 2024"], ["Net interest income", 412.6, 405.1, 388.9], ["Fee income", 131.4, 128.0, 119.7],
                   *[[n, *[(v, "#,##0.0;(#,##0.0)") for v in vs]] for n, *vs in (("Operating costs", -268.3, -262.4, -255.0), ("Loan losses", -37.2, -29.8, -24.5))],
                   ["Profit before tax", 238.5, 240.9, 229.1]],
        "Ratios": [["Ratio", "Q3 2025", "Q2 2025"], ["CET1 ratio", pct(.142), pct(.139)], ["Cost to income ratio", pct(.493), pct(.492)],
                   ["Liquidity coverage ratio", pct(1.51, 0), pct(1.47, 0)], ["Non-performing loans", pct(.021), pct(.019)]]}),
    "notes.docx": Doc(["Notes to the third quarter", "Loan losses rose because two property borrowers in the harbour district stopped paying.",
                       "Management expects a net interest margin of 2.85% in the fourth quarter.", "The board proposes a dividend of USD 0.42 a share."])},
    [("Profit held at USD 238.5m although loan losses rose", [
        ("table", "Income statement, USD m", [["USD m", "Q3 2024", "Q2 2025", "Q3 2025"], ["Net interest income", "388.9", "405.1", "412.6"], ["Fee income", "119.7", "128.0", "131.4"],
                                              ["Operating costs", "(255.0)", "(262.4)", "(268.3)"], ["Loan losses", "(24.5)", "(29.8)", "(37.2)"], ["Profit before tax", "229.1", "240.9", "238.5"]])]),
     ("Capital and liquidity stay well above the rules", [
         ("numbers", [("14.2%", "CET1 ratio", "Q3 2025"), ("151%", "Liquidity coverage ratio", "Q3 2025"), ("2.1%", "Non-performing loans", "Q3 2025")]),
         ("words", ["Management expects a net interest margin of 2.85% in the fourth quarter", "The board proposes a dividend of USD 0.42 a share",
                    "Loan losses reached USD 37.2m, up from USD 29.8m in the second quarter"])]),
     ("Both sources of income grew", [
         ("bars", "Income by source, USD m", ["Q3 2024", "Q2 2025", "Q3 2025"], {"Net interest income": [388.9, 405.1, 412.6], "Fee income": [119.7, 128.0, 131.4]})])],
    [P("value", 1, -1, (), "USD 238.5m", "USD 283.5m"), P("value", 1, 0, ("Loan losses", "Q3 2025"), "(37.2)", "37.2", "(37.2)"),
     P("period", 1, 0, ("Fee income", "Q3 2025"), "131.4", "119.7"), *swap(1, 0, ("Net interest income", "Q3 2024"), ("Fee income", "Q3 2024"), "388.9", "119.7"),
     P("value", 2, 0, "Liquidity coverage ratio", "151%", "115%"), P("value", 2, 1, (), "2.85%", "2.58%"), P("unit", 2, 1, (), "USD 37.2m", "USD 37.2k"),
     P("value", 3, 0, ("Fee income", "Q2 2025"), 128.0, 182.0)], made="plain")

case("energy_solar", "energy", "en", {
    "generation.csv": "Site,Capacity (MW),Output 2024 (GWh),Output 2025 (GWh),Availability 2025\nAlder Ridge,42,88.2,91.6,98.1%\nBrook Farm,18,34.7,33.9,96.4%\n"
                      "Cedar Flats,65,141.0,149.5,98.8%\nDune Point,30,61.4,58.2,93.7%\nTotal,155,325.3,333.2,\n",
    "site report.pdf": Pdf(["Site report 2025", "An inverter fault at Dune Point cost 4.1 GWh in July.",
                            "The average selling price was EUR 61.50 per MWh, against EUR 68.20 per MWh in 2024.",
                            "Battery project: an investment of EUR 23.5 million, paid back in 7.5 years.",
                            [["Cost, EUR k", "2024", "2025"], ["Operations", "3,940", "4,115"], ["Insurance", "612", "655"], ["Land lease", "1,080", "1,102"]]])},
    [("Output rose to 333.2 GWh although Dune Point had a fault", [
        ("bars", "Output by site, GWh", ["Alder Ridge", "Brook Farm", "Cedar Flats", "Dune Point"], {"2024": [88.2, 34.7, 141.0, 61.4], "2025": [91.6, 33.9, 149.5, 58.2]}),
        ("words", ["**Fault:** Dune Point lost 4.1 GWh to an inverter fault in July", "**Availability:** 98.8% at Cedar Flats and 93.7% at Dune Point"])]),
     ("Prices fell faster than output grew", [
         ("numbers", [("EUR 61.50", "average selling price per MWh", "2025"), ("155 MW", "capacity", "four sites")]),
         ("table", "Costs, EUR k", [["EUR k", "2024", "2025"], ["Operations", "3,940", "4,115"], ["Insurance", "612", "655"], ["Land lease", "1,080", "1,102"]])]),
     ("A battery would move sales into the evening", [
         ("table", "Sites", [["Site", "Capacity (MW)", "Availability 2025"], ["Alder Ridge", "42", "98.1%"], ["Brook Farm", "18", "96.4%"], ["Cedar Flats", "65", "98.8%"], ["Dune Point", "30", "93.7%"]]),
         ("words", ["**Battery project:** an investment of EUR 23.5m, paid back in 7.5 years", "**Evening:** prices are highest after sunset, when the panels stand still"])])],
    [P("value", 1, 0, ("2025", "Brook Farm"), 33.9, 39.3), P("value", 1, 1, (), "4.1 GWh", "1.4 GWh"),
     P("swap", 1, 1, (), "98.8% at Cedar", "93.7% at Cedar", "98.8%"), P("swap", 1, 1, (), "93.7% at Dune", "98.8% at Dune", "93.7%"),
     P("period", 2, 0, "average selling price per MWh", "EUR 61.50", "EUR 68.20"), P("unit", 2, 0, "capacity", "155 MW", "155 GW"),
     P("value", 2, 1, ("Insurance", "2025"), "655", "565"), *swap(3, 0, ("Alder Ridge", "Capacity (MW)"), ("Brook Farm", "Capacity (MW)"), "42", "18"),
     P("unit", 3, 1, (), "EUR 23.5m", "EUR 23.5bn")])

case("hospital_wards", "health", "en", {
    "ops.xlsx": Book({
        "Wards": [["Ward", "Beds", "Admissions 2024", "Admissions 2025", "Occupancy", "Average stay (days)"], ["Surgery", 64, 4310, 4525, pct(.873), 4.2],
                  ["Medicine", 88, 6120, 6044, pct(.931), 6.8], ["Maternity", 32, 2905, 2788, pct(.714), 2.6], ["Children", 40, 3377, 3516, pct(.782), 3.1], ["Total", 224, 16712, 16873]],
        "Emergency": [["Month", "Median wait (minutes)", "Seen within four hours"], ["July", 142, pct(.71, 0)], ["August", 138, pct(.73, 0)], ["September", 126, pct(.78, 0)], ["October", 117, pct(.81, 0)]]}),
    "staff.docx": Doc(["Staffing, 2025", "Nurse vacancies fell from 58 to 41 posts over the year.", "Agency staff cost GBP 3.2 million in 2025, down from GBP 4.6 million in 2024.",
                       "The patient survey had 2,150 answers."])},
    [("Medicine fills 93.1% of its beds and has the longest stays", [
        ("table", "Wards in 2025", [["Ward", "Beds", "Admissions 2025", "Occupancy", "Average stay (days)"], ["Surgery", "64", "4,525", "87.3%", "4.2"], ["Medicine", "88", "6,044", "93.1%", "6.8"],
                                    ["Maternity", "32", "2,788", "71.4%", "2.6"], ["Children", "40", "3,516", "78.2%", "3.1"]])]),
     ("The emergency room got faster every month", [
         ("line", "Median wait, minutes", ["July", "August", "September", "October"], {"Median wait": [142, 138, 126, 117]}),
         ("words", ["81% were seen within four hours in October, against 71% in July", "Nurse vacancies fell from 58 to 41 posts", "Agency staff cost GBP 3.2m in 2025, down from GBP 4.6m in 2024"])]),
     ("More children, fewer births", [
         ("numbers", [("16,873", "admissions", "2025"), ("224", "beds", ""), ("2,150", "answers to the patient survey", "")]),
         ("bars", "Admissions by ward", ["Surgery", "Medicine", "Maternity", "Children"], {"2024": [4310, 6120, 2905, 3377], "2025": [4525, 6044, 2788, 3516]})])],
    [*swap(1, 0, ("Surgery", "Average stay (days)"), ("Maternity", "Average stay (days)"), "4.2", "2.6"), P("value", 1, 0, ("Maternity", "Occupancy"), "71.4%", "74.1%"),
     P("value", 2, 0, ("Median wait", "September"), 126, 162), P("period", 2, 1, (), "81% were seen within four hours in October", "81% were seen within four hours in September", "78%"),
     P("value", 2, 1, (), "from 58 to 41 posts", "from 58 to 14 posts", "41"), P("unit", 2, 1, (), "GBP 3.2m", "GBP 3.2k"),
     P("value", 3, 0, "admissions", "16,873", "16,783"), P("value", 3, 1, ("2025", "Children"), 3516, 3156)], made="plain")

case("ministry_budget", "public sector", "ar", {
    "budget.csv": "مليون ريال,2024,2025,2026\nالتعليم,4120,4385,4610\nالصحة,3275,3540,3890\nالنقل,1860,1795,2240\nالإسكان,980,1125,1310\nالمجموع,10235,10845,12050\n",
    "memo.docx": Doc(["مذكرة الميزانية", "بلغت نسبة الإنجاز في مشاريع النقل 64% حتى نهاية يونيو 2026.", "عدد المدارس الجديدة 38 مدرسة في 2026 مقابل 29 مدرسة في 2025.", "متوسط انتظار المرضى 17 يوما."])},
    [("ترتفع الميزانية إلى 12,050 مليون ريال في 2026", [
        ("table", "الميزانية حسب القطاع، مليون ريال", [["مليون ريال", "٢٠٢٥", "٢٠٢٦"], ["التعليم", "٤٬٣٨٥", "٤٬٦١٠"], ["الصحة", "٣٬٥٤٠", "٣٬٨٩٠"], ["النقل", "١٬٧٩٥", "٢٬٢٤٠"],
                                                       ["الإسكان", "١٬١٢٥", "١٬٣١٠"], ["المجموع", "١٠٬٨٤٥", "١٢٬٠٥٠"]])]),
     ("النقل يأخذ أكبر زيادة هذا العام", [
         ("bars", "الميزانية حسب القطاع، مليون ريال", ["التعليم", "الصحة", "النقل", "الإسكان"], {"2025": [4385, 3540, 1795, 1125], "2026": [4610, 3890, 2240, 1310]}),
         ("words", ["**الإنجاز:** بلغت نسبة الإنجاز في مشاريع النقل 64% حتى نهاية يونيو 2026", "**المدارس:** 38 مدرسة جديدة في 2026 مقابل 29 مدرسة في 2025", "**الانتظار:** متوسط انتظار المرضى 17 يوما"])])],
    [P("unit", 1, -1, (), "12,050 مليون ريال", "12,050 مليار ريال"), P("value", 1, 0, ("الصحة", "٢٠٢٦"), "٣٬٨٩٠", "٣٬٩٨٠"), P("value", 1, 0, ("النقل", "٢٠٢٦"), "٢٬٢٤٠", "٢٬٤٢٠"),
     *swap(2, 0, ("2025", "الصحة"), ("2025", "النقل"), 3540, 1795), P("value", 2, 1, (), "64%", "46%"),
     P("period", 2, 1, (), "38 مدرسة جديدة في 2026", "29 مدرسة جديدة في 2026", "38"), P("value", 2, 1, (), "17 يوما", "71 يوما")], rtl=True)

case("saas_board", "software", "en", {
    "metrics.csv": "Quarter,ARR ($k),Customers,Net revenue retention,Churned customers,Cash ($k)\nQ4 2024,18250,412,108%,9,22400\nQ1 2025,19640,431,109%,7,20150\n"
                   "Q2 2025,21380,455,111%,8,18300\nQ3 2025,23510,487,113%,6,16900\n",
    "board.md": "# Board notes\n\n| Segment | ARR ($m) | Share |\n|---|---|---|\n| Enterprise | 13.2 | 56% |\n| Mid-market | 7.1 | 30% |\n| Small business | 3.2 | 14% |\n\n"
                "- Gross margin was 78% in Q3 2025, up from 74% a year earlier.\n- Payback on new customers: 14 months.\n- Burn was $1.4m in Q3 2025.\n- Plan for Q4 2025: ARR of $25.5m.\n"},
    [("ARR reached $23.5m in the third quarter of 2025", [
        ("line", "ARR, $m", ["Q4 2024", "Q1 2025", "Q2 2025", "Q3 2025"], {"ARR": [18.3, 19.6, 21.4, 23.5]}),
        ("numbers", [("113%", "net revenue retention", "Q3 2025"), ("487", "customers", "Q3 2025"), ("$16.9m", "cash", "Q3 2025")])]),
     ("Enterprise is more than half of ARR", [
         ("pie", "Share of ARR, %", ["Enterprise", "Mid-market", "Small business"], {"Share": [56, 30, 14]}),
         ("table", "ARR by segment", [["Segment", "ARR ($m)", "Share"], ["Enterprise", "13.2", "56%"], ["Mid-market", "7.1", "30%"], ["Small business", "3.2", "14%"]])]),
     ("Growth pays for itself in 14 months", [
         ("table", "Customers", [["Quarter", "Customers", "Churned customers"], ["Q4 2024", "412", "9"], ["Q1 2025", "431", "7"], ["Q2 2025", "455", "8"], ["Q3 2025", "487", "6"]]),
         ("words", ["Gross margin was 78% in Q3 2025, up from 74% a year earlier", "New customers pay back in 14 months", "Burn was $1.4m in the quarter, so the cash lasts about 12 quarters", "The plan for Q4 2025 is ARR of $25.5m"])])],
    [P("value", 1, 0, ("ARR", "Q2 2025"), 21.4, 24.1), P("value", 1, 1, "customers", "487", "478"), P("unit", 1, 1, "cash", "$16.9m", "$16.9k"),
     P("value", 2, 0, ("Share", "Mid-market"), 30, 20), *swap(2, 1, ("Mid-market", "ARR ($m)"), ("Small business", "ARR ($m)"), "7.1", "3.2"),
     P("value", 3, 0, ("Q1 2025", "Customers"), "431", "413"), P("period", 3, 1, (), "78% in Q3 2025", "74% in Q3 2025", "78%"), P("value", 3, 1, (), "ARR of $25.5m", "ARR of $22.5m", "$25.5m")], made="plain")

case("fleet_fr", "logistics", "fr", {
    "flotte.csv": "Dépôt;Véhicules;Livraisons 2024 (k);Livraisons 2025 (k);Ponctualité 2025;Coût par colis (EUR)\nLyon;124;1 860,5;1 972,4;96,2 %;4,35\nLille;98;1 412,0;1 388,7;93,8 %;4,72\n"
                  "Nantes;76;1 050,3;1 164,9;97,1 %;4,10\nToulouse;61;884,6;921,0;94,5 %;4,58\nTotal;359;5 207,4;5 447,0;;\n",
    "rapport.docx": Doc(["Rapport annuel 2025", "Le prix moyen du gazole est passé de 1,62 EUR à 1,71 EUR le litre.", "La part des véhicules électriques atteint 18 % du parc fin 2025, contre 11 % fin 2024.",
                         "Le chiffre d'affaires 2025 est de 31,4 M EUR, pour un résultat d'exploitation de 2,9 M EUR."])},
    [("Nantes livre le plus à l'heure, Lille recule", [
        ("bars", "Ponctualité 2025, %", ["Lyon", "Lille", "Nantes", "Toulouse"], {"Ponctualité": [96.2, 93.8, 97.1, 94.5]}),
        ("table", "Dépôts", [["Dépôt", "Véhicules", "Livraisons 2025 (k)", "Coût par colis (EUR)"], ["Lyon", "124", "1 972,4", "4,35"], ["Lille", "98", "1 388,7", "4,72"], ["Nantes", "76", "1 164,9", "4,10"], ["Toulouse", "61", "921,0", "4,58"]])]),
     ("Les véhicules électriques gagnent du terrain", [
         ("numbers", [("31,4 M EUR", "chiffre d'affaires", "2025"), ("2,9 M EUR", "résultat d'exploitation", "2025"), ("18 %", "véhicules électriques", "fin 2025")]),
         ("words", ["**Gazole :** le prix moyen est passé de 1,62 EUR à 1,71 EUR le litre", "**Parc :** les véhicules électriques font 18 % du parc fin 2025, contre 11 % fin 2024", "**Volumes :** 5 447,0 k livraisons en 2025, contre 5 207,4 k en 2024"])])],
    [P("value", 1, 0, ("Ponctualité", "Lille"), 93.8, 98.3), P("value", 1, 1, ("Toulouse", "Coût par colis (EUR)"), "4,58", "5,48"), *swap(1, 1, ("Lyon", "Véhicules"), ("Nantes", "Véhicules"), "124", "76"),
     P("unit", 2, 0, "chiffre d'affaires", "31,4 M EUR", "31,4 k EUR"), P("value", 2, 0, "résultat d'exploitation", "2,9 M EUR", "9,2 M EUR"), P("value", 2, 1, (), "1,71 EUR", "1,17 EUR"),
     P("period", 2, 1, (), "contre 11 % fin 2024", "contre 18 % fin 2024", "11 %")])

case("property_portfolio", "property", "en", {
    "portfolio.xlsx": Book({"Assets": [["Marlow Estates, portfolio at 31 December 2025"], [], ["Asset", "Area (sq m)", "Rent (GBP k)", "Occupancy", "Valuation (GBP m)", "Net yield"],
                                       ["Dock House", 12400, 3720, pct(.97, 0), 58.4, pct(.0575, 2)], ["Mill Court", 8150, 1956, pct(.88, 0), 29.1, pct(.061, 2)], ["Quay Park", 21900, 4380, pct(.92, 0), 66.7, pct(.0595, 2)],
                                       ["Rowan Yard", 5600, 1064, pct(.79, 0), 13.3, pct(.072, 2)], ["Total", 48050, 11120, None, 167.5]]}),
    "valuation.pdf": Pdf(["Valuation and debt", "The portfolio was valued at GBP 161.2 million in December 2024.", "Debt stands at GBP 72.0 million, a loan to value of 43%.",
                          "Interest cover is 3.4 times; the covenant asks for 2.0 times.", "The average lease length is 6.8 years.",
                          [["Leases expiring", "Share of rent"], ["2026", "12%"], ["2027", "21%"], ["2028", "9%"], ["Later", "58%"]]])},
    [("The portfolio is worth GBP 167.5m, 3.9% more than a year ago", [
        ("table", "Assets at the end of 2025", [["Asset", "Area (sq m)", "Rent (GBP k)", "Occupancy", "Valuation (GBP m)"], ["Dock House", "12,400", "3,720", "97%", "58.4"], ["Mill Court", "8,150", "1,956", "88%", "29.1"],
                                                ["Quay Park", "21,900", "4,380", "92%", "66.7"], ["Rowan Yard", "5,600", "1,064", "79%", "13.3"]])]),
     ("A third of the rent comes up for renewal by the end of 2027", [
         ("bars", "Leases expiring, share of rent, %", ["2026", "2027", "2028", "Later"], {"Share of rent": [12, 21, 9, 58]}),
         ("words", ["**Cover:** interest cover is 3.4 times, and the covenant asks for 2.0 times", "**Leases:** the average lease length is 6.8 years", "**Debt:** debt stands at GBP 72.0m, a loan to value of 43%"])]),
     ("The smallest asset has the highest yield", [
         ("numbers", [("48,050 sq m", "area", "four assets"), ("GBP 11.1m", "rent a year", "")]),
         ("bars", "Net yield, %", ["Dock House", "Mill Court", "Quay Park", "Rowan Yard"], {"Net yield": [5.75, 6.10, 5.95, 7.20]})])],
    [P("value", 1, 0, ("Mill Court", "Valuation (GBP m)"), "29.1", "21.9"), *swap(1, 0, ("Dock House", "Rent (GBP k)"), ("Quay Park", "Rent (GBP k)"), "3,720", "4,380"),
     P("value", 1, 0, ("Dock House", "Occupancy"), "97%", "79%"), P("period", 2, 0, ("Share of rent", "2027"), 21, 12), P("value", 2, 1, (), "6.8 years", "8.6 years"), P("unit", 2, 1, (), "GBP 72.0m", "GBP 72.0k"),
     P("value", 3, 0, "area", "48,050 sq m", "45,080 sq m"), P("value", 3, 1, ("Net yield", "Rowan Yard"), 7.20, 2.70)])

case("telecom_plan", "telecoms", "en", {
    "kpis.csv": "KPI,Unit,2023,2024,2025\nMobile subscribers,thousand,8420,8795,9130\nFibre households,thousand,640,815,1045\nRevenue,SAR m,6310,6725,7240\nEBITDA,SAR m,2460,2690,2970\n"
                "Capital spending,SAR m,1120,1340,1275\nARPU,SAR a month,52.4,53.1,54.6\nMonthly churn,%,1.9,1.7,1.5\nEmployees,people,4310,4265,4190\n",
    "plan.xlsx": Book({"Plan": [["SAR m", "2026", "2027", "2028"], ["Revenue", 7700, 8160, 8600], ["EBITDA", 3200, 3450, 3690], ["Capital spending", 1350, 1250, 1150]]})},
    [("Revenue passed SAR 7.2bn in 2025", [
        ("table", "Results, SAR m", [["SAR m", "2023", "2024", "2025"], ["Revenue", "6,310", "6,725", "7,240"], ["EBITDA", "2,460", "2,690", "2,970"], ["Capital spending", "1,120", "1,340", "1,275"]])]),
     ("Fibre grows fastest", [
         ("bars", "Fibre households, thousand", ["2023", "2024", "2025"], {"Fibre households": [640, 815, 1045]}),
         ("numbers", [("9.13m", "mobile subscribers", "2025"), ("SAR 54.6", "ARPU a month", "2025"), ("1.5%", "monthly churn", "2025")])]),
     ("The plan takes EBITDA to SAR 3.69bn in 2028", [
         ("line", "Plan, SAR m", ["2025", "2026", "2027", "2028"], {"Revenue": [7240, 7700, 8160, 8600], "EBITDA": [2970, 3200, 3450, 3690]}),
         ("words", ["Capital spending falls from SAR 1,350m in 2026 to SAR 1,150m in 2028", "The headcount fell to 4,190 in 2025"])])],
    [P("unit", 1, -1, (), "SAR 7.2bn", "SAR 7.2m", "7,240 (SAR m)"), P("value", 1, 0, ("EBITDA", "2024"), "2,690", "2,960"), P("period", 1, 0, ("Capital spending", "2025"), "1,275", "1,340"),
     *swap(1, 0, ("Revenue", "2023"), ("EBITDA", "2023"), "6,310", "2,460"), P("value", 2, 0, ("Fibre households", "2024"), 815, 851), P("unit", 2, 1, "mobile subscribers", "9.13m", "9.13bn", "9,130 thousand"),
     P("value", 2, 1, "ARPU a month", "SAR 54.6", "SAR 56.4"), P("value", 3, 0, ("Revenue", "2027"), 8160, 8610), P("period", 3, 1, (), "SAR 1,350m in 2026", "SAR 1,350m in 2027", "1,250"),
     P("value", 3, 1, (), "4,190 in 2025", "4,910 in 2025", "4,190 (Employees)", clear=False)], made="plain")

case("insurance_results", "insurance", "en", {
    "report.pdf": Pdf(["Northgate Mutual, results for 2025", [["Line of business", "Premiums (USD m)", "Claims ratio", "Expense ratio"], ["Motor", "412.0", "71.3%", "24.1%"], ["Home", "265.5", "58.9%", "27.6%"],
                                                             ["Travel", "48.2", "62.4%", "35.0%"], ["Total", "725.7", "", ""]],
                       "The combined ratio was 93.2% in 2025, against 97.5% in 2024.", "Storm claims cost USD 31.6 million.", "Solvency ratio: 188%."]),
    "market.md": "Market growth is 3-4% a year.\nNorthgate has 6.2% of the motor market and 4.8% of the home market.\n"},
    [("The combined ratio improved to 93.2% in 2025", [
        ("table", "Lines of business", [["Line of business", "Premiums (USD m)", "Claims ratio", "Expense ratio"], ["Motor", "412.0", "71.3%", "24.1%"], ["Home", "265.5", "58.9%", "27.6%"], ["Travel", "48.2", "62.4%", "35.0%"]]),
        ("numbers", [("USD 725.7m", "premiums", "2025"), ("188%", "solvency ratio", "2025")])]),
     ("Travel spends the most on selling", [
         ("stack", "Claims and expenses, % of premiums", ["Motor", "Home", "Travel"], {"Claims ratio": [71.3, 58.9, 62.4], "Expense ratio": [24.1, 27.6, 35.0]})]),
     ("A slow market leaves share as the way to grow", [
         ("words", ["Storm claims cost USD 31.6m", "Market growth is 3-4% a year", "Northgate has 6.2% of the motor market and 4.8% of the home market", "The combined ratio was 93.2% in 2025, against 97.5% in 2024"])])],
    [P("value", 1, 0, ("Travel", "Premiums (USD m)"), "48.2", "42.8"), P("value", 1, 1, "solvency ratio", "188%", "118%"), P("value", 2, 0, ("Claims ratio", "Home"), 58.9, 59.8), P("unit", 3, 0, (), "USD 31.6m", "USD 31.6bn"),
     P("value", 3, 0, (), "3-4%", "3-6%", "4%"), P("swap", 3, 0, (), "6.2% of the motor", "4.8% of the motor", "6.2%"), P("swap", 3, 0, (), "4.8% of the home", "6.2% of the home", "4.8%"),
     P("period", 3, 0, (), "93.2% in 2025", "97.5% in 2025", "93.2%"), P("period", 3, 0, (), "97.5% in 2024", "93.2% in 2024", "97.5%")], made="plain")

case("hotel_fr", "hospitality", "fr", {
    "hotel.xlsx": Book({
        "Exploitation": [["", "2023", "2024", "2025"], ["Chambres disponibles", 240, 240, 252], ["Taux d'occupation", pct(.684), pct(.712), pct(.749)], ["Prix moyen par chambre (EUR)", 132, 139, 147],
                         ["RevPAR (EUR)", 90.3, 99.0, 110.1], ["Chiffre d'affaires (k EUR)", 9870, 10940, 12615]],
        "Clients": [["Origine", "Part des nuitées"], *[[n, pct(v, 0)] for n, v in (("France", .46), ("Royaume-Uni", .18), ("Allemagne", .14), ("Espagne", .09), ("Autres", .13))]]})},
    [("Le taux d'occupation atteint 74,9 % en 2025", [
        ("table", "Exploitation", [["", "2023", "2024", "2025"], ["Taux d'occupation", "68,4 %", "71,2 %", "74,9 %"], ["Prix moyen par chambre (EUR)", "132", "139", "147"], ["RevPAR (EUR)", "90,3", "99,0", "110,1"]])]),
     ("Près de la moitié des nuitées viennent de France", [
         ("pie", "Part des nuitées par origine, %", ["France", "Royaume-Uni", "Allemagne", "Espagne", "Autres"], {"Part des nuitées": [46, 18, 14, 9, 13]}),
         ("words", ["Le chiffre d'affaires atteint 12,6 M EUR en 2025, contre 10,9 M EUR en 2024", "L'hôtel compte 252 chambres disponibles en 2025"])])],
    [P("value", 1, -1, (), "74,9 %", "79,4 %"), P("period", 1, 0, ("Taux d'occupation", "2023"), "68,4 %", "71,2 %"), P("value", 1, 0, ("RevPAR (EUR)", "2024"), "99,0", "90,9"),
     *swap(2, 0, ("Part des nuitées", "Allemagne"), ("Part des nuitées", "Espagne"), 14, 9), P("unit", 2, 1, (), "12,6 M EUR", "12,6 k EUR", "12 615 (k EUR)"), P("value", 2, 1, (), "252 chambres", "225 chambres")], made="plain")

case("food_group_mixed", "food", "en+ar", {
    "sales.xlsx": Book({"Sales": [["Category / الفئة", "2024 (AED m)", "2025 (AED m)", "Margin 2025 / هامش 2025"], ["Dairy / الألبان", 318.0, 342.5, pct(.214)], ["Bakery / المخبوزات", 205.4, 221.8, pct(.187)],
                                  ["Juice / العصائر", 142.6, 139.9, pct(.252)], ["Frozen / المجمدات", 96.0, 118.3, pct(.163)], ["Total / المجموع", 762.0, 822.5]]}),
    "notes.md": "حصة السوق في الألبان 23% في 2025.\nNew plant in Al Ain: AED 85 million, opens in March 2027.\n"},
    [("Sales grew 7.9% to AED 822.5m in 2025", [
        ("table", "Sales by category, AED m", [["AED m", "2024", "2025"], ["Dairy", "318.0", "342.5"], ["Bakery", "205.4", "221.8"], ["Juice", "142.6", "139.9"], ["Frozen", "96.0", "118.3"]])]),
     ("Juice earns the most on each sale", [
         ("bars", "Margin 2025 / هامش 2025, %", ["الألبان", "المخبوزات", "العصائر", "المجمدات"], {"هامش 2025": [21.4, 18.7, 25.2, 16.3]}),
         ("words", ["**حصة السوق:** حصة السوق في الألبان 23% في 2025", "**New plant:** the new plant in Al Ain costs AED 85m and opens in March 2027"])])],
    [P("value", 1, -1, (), "AED 822.5m", "AED 852.2m"), P("value", 1, 0, ("Juice", "2025"), "139.9", "193.9"), *swap(1, 0, ("Dairy", "2024"), ("Bakery", "2024"), "318.0", "205.4"),
     P("value", 2, 0, ("هامش 2025", "المجمدات"), 16.3, 13.6), P("value", 2, 1, (), "23%", "32%"), P("unit", 2, 1, (), "AED 85m", "AED 85k")])

# ------------------------------------------------------------------ right decks only

case("developer_arabic_from_english", "property", "ar", {
    "projects.xlsx": Book({"Projects": [["Project", "Units", "Sold", "Price per sq m (AED)", "Handover"], ["Palm Court", 420, pct(.86, 0), 14250, "2026"], ["Creek Side", 315, pct(.64, 0), 17800, "2027"], ["Garden Row", 188, pct(.93, 0), 11900, "2025"]]})},
    [("بيعت معظم الوحدات قبل التسليم", [
        ("table", "المشاريع", [["المشروع", "الوحدات", "المباع", "السعر للمتر المربع (درهم)"], ["بالم كورت", "420", "86%", "14,250"], ["كريك سايد", "315", "64%", "17,800"], ["غاردن رو", "188", "93%", "11,900"]]),
        ("words", ["**البيع:** بيع 93% من وحدات غاردن رو", "**السعر:** يبلغ سعر المتر في كريك سايد 17,800 درهم"])])], rtl=True)

case("restated_and_two_units", "manufacturing", "en", {
    "accounts v1.xlsx": Book({"P&L": [["EUR k", "2023", "2024", "2025"], ["Revenue", 41200, 43810, 46390], ["Operating profit", 3310, 3720, 4180], ["Net debt", 12400, 11150, 9800]]}),
    "accounts v2.xlsx": Book({"P&L (restated)": [["EUR m", "2023", "2024", "2025"], ["Revenue", 41.2, 43.5, 46.4], ["Operating profit", 3.3, 3.6, 4.2], ["Net debt", 12.4, 11.2, 9.8]]})},
    [("Revenue rose while debt came down", [
        ("table", "Key figures, EUR m", [["EUR m", "2023", "2024", "2025"], ["Revenue", "41.2", "43.5", "46.4"], ["Operating profit", "3.3", "3.6", "4.2"], ["Net debt", "12.4", "11.2", "9.8"]]),
        ("words", ["**Restated:** revenue of 2024 is EUR 43.5m after the change in the accounts, EUR 43.8m before it", "**Debt:** net debt fell to EUR 9.8m in 2025"])])])

case("stacked_by_hand_de", "manufacturing", "de", {
    "werke.csv": "Werk;Lohn (Mio. EUR);Material (Mio. EUR);Energie (Mio. EUR);Summe (Mio. EUR)\nKassel;12,4;31,8;5,6;49,8\nUlm;9,7;24,1;4,2;38,0\nTrier;6,3;15,9;3,5;25,7\n"},
    [("Material ist der größte Posten in jedem Werk", [
        ("stack", "Kosten je Werk, Mio. EUR", ["Kassel", "Ulm", "Trier"], {"Lohn": [12.4, 9.7, 6.3], "Material": [31.8, 24.1, 15.9], "Energie": [5.6, 4.2, 3.5]}),
        ("table", "Kosten je Werk", [["Werk", "Lohn (Mio. EUR)", "Material (Mio. EUR)", "Energie (Mio. EUR)", "Summe (Mio. EUR)"], ["Kassel", "12,4", "31,8", "5,6", "49,8"], ["Ulm", "9,7", "24,1", "4,2", "38,0"], ["Trier", "6,3", "15,9", "3,5", "25,7"]])])], made="plain")

case("steel_kilotonnes", "steel", "en", {
    "production.csv": "Product,2024 (t),2025 (t)\nHot rolled coil,1284500,1312700\nPlate,402300,377900\nLong products,655100,689400\nTotal,2341900,2380000\n",
    "energy.md": "Energy use was 5.4 GWh per kt in 2024 and 5.1 GWh per kt in 2025.\nScrap makes up 38% of the metal charged.\n"},
    [("Output rose 1.6% to 2.38 million tonnes", [
        ("bars", "Production, kt", ["Hot rolled coil", "Plate", "Long products"], {"2024": [1285, 402, 655], "2025": [1313, 378, 689]}),
        ("words", ["**Energy:** use fell from 5.4 to 5.1 GWh per kt", "**Scrap:** scrap makes up 38% of the metal charged", "**Plate:** output of plate fell by 24 kt"])])], made="plain")

case("university_places", "education", "en", {
    "students.xlsx": Book({"Intake": [["Faculty", "Applications", "Offers", "Enrolled", "Dropout in year one"], ["Engineering", 5120, 1840, 612, pct(.118)], ["Law", 3275, 990, 402, pct(.064)], ["Medicine", 7410, 560, 318, pct(.021)], ["Arts", 2860, 1630, 540, pct(.143)]]}),
    "notes.docx": Doc(["About 40 students share one tutor; the aim is 25 to 30.", "The library is open 98 hours a week."])},
    [("Medicine has thirteen applicants for every offer", [
        ("table", "Intake by faculty", [["Faculty", "Applications", "Offers", "Enrolled", "Dropout in year one"], ["Engineering", "5,120", "1,840", "612", "11.8%"], ["Law", "3,275", "990", "402", "6.4%"], ["Medicine", "7,410", "560", "318", "2.1%"], ["Arts", "2,860", "1,630", "540", "14.3%"]])]),
     ("More tutors would keep more students", [
         ("bars", "Dropout in year one, %", ["Engineering", "Law", "Medicine", "Arts"], {"Dropout": [11.8, 6.4, 2.1, 14.3]}),
         ("words", ["**Tutors:** about 40 students share one tutor, and the aim is 25 to 30", "**Library:** open 98 hours a week"])])])

case("city_volunteers", "public sector", "en", {
    "report.md": "# Volunteers in Larkfield\n\n- 40 volunteers, 31 of them are over 65\n- 12 drivers cover 85 households a week\n- The council gave GBP 48,000 in 2025 and GBP 36,000 in 2024\n- Under 5 minutes to answer a call, on average 3\n",
    "wards.csv": "Ward,Residents,Over 65,Living alone\nEast,18420,3130,2210\nHill,12975,2985,1890\nQuay,9310,1210,1465\n"},
    [("Most helpers are pensioners themselves", [
        ("words", ["31 of the 40 volunteers are over 65", "12 drivers reach 85 households a week", "The council raised its grant from GBP 36,000 to GBP 48,000", "A call is answered in 3 minutes on average"]),
        ("table", "Residents by ward", [["Ward", "Residents", "Over 65", "Living alone"], ["East", "18,420", "3,130", "2,210"], ["Hill", "12,975", "2,985", "1,890"], ["Quay", "9,310", "1,210", "1,465"]])]),
     ("The hill has the oldest residents", [
         ("bars", "Residents over 65, % of the ward", ["East", "Hill", "Quay"], {"Over 65": [17.0, 23.0, 13.0]})])])

case("cooperative_fr", "farming", "fr", {
    "recolte.csv": "Culture;Surface (ha);Rendement 2024 (q/ha);Rendement 2025 (q/ha);Prix (EUR/t)\nBlé tendre;1 240;71,5;78,2;212\nMaïs;860;94,0;88,6;198\nColza;410;33,1;35,4;465\n",
    "ag.docx": Doc(["Assemblée générale", "La coopérative compte 184 adhérents, soit 12 de plus qu'en 2024.", "La ristourne est de 9 EUR par tonne livrée."])},
    [("Le blé compense le recul du maïs", [
        ("bars", "Rendement, q/ha", ["Blé tendre", "Maïs", "Colza"], {"2024": [71.5, 94.0, 33.1], "2025": [78.2, 88.6, 35.4]}),
        ("words", ["**Adhérents :** 184 adhérents, soit 12 de plus qu'en 2024", "**Ristourne :** 9 EUR par tonne livrée", "**Prix :** le colza se vend 465 EUR la tonne"])]),
     ("Le blé occupe la moitié des surfaces", [
         ("table", "Surfaces et prix", [["Culture", "Surface (ha)", "Prix (EUR/t)"], ["Blé tendre", "1 240", "212"], ["Maïs", "860", "198"], ["Colza", "410", "465"]])])])

case("construction_forecast", "construction", "en", {
    "cost report.xlsx": Book({"Cost": [["Package", "Budget (GBP k)", "Committed (GBP k)", "Forecast (GBP k)", "Complete"], ["Groundworks", 2150, 2240, 2310, pct(1, 0)], ["Frame", 4800, 4715, 4760, pct(.85, 0)],
                                       ["Envelope", 3920, 3100, 4150, pct(.4, 0)], ["Services", 5230, 2870, 5290, pct(.15, 0)], ["Total", 16100, 12925, 16510]]}),
    "minutes.docx": Doc(["Site meeting 14, 3 November 2025", "The contingency left is GBP 620,000.", "The frame is two weeks late; handover stays on 30 June 2026.", "There were 3 near misses in October."])},
    [("The forecast is GBP 410k over budget", [
        ("bridge", "From budget to forecast, GBP k", [("Budget", 16100), ("Groundworks", 160), ("Frame", -40), ("Envelope", 230), ("Services", 60), ("Forecast", 16510)]),
        ("words", ["**Contingency:** GBP 620k is left, more than the overrun", "**Programme:** the frame is two weeks late, and handover stays on 30 June 2026"])]),
     ("The envelope carries most of the risk", [
         ("table", "Packages, GBP k", [["Package", "Budget", "Committed", "Forecast", "Complete"], ["Groundworks", "2,150", "2,240", "2,310", "100%"], ["Frame", "4,800", "4,715", "4,760", "85%"], ["Envelope", "3,920", "3,100", "4,150", "40%"],
                                       ["Services", "5,230", "2,870", "5,290", "15%"], ["Total", "16,100", "12,925", "16,510", ""]])])])

case("market_sizing", "consulting", "en", {
    "market.md": "# Pet care market\n\nThe market was worth USD 6.4bn in 2024 and grows 5% a year.\nPremium food is 22-25% of it.\nThree chains hold 48% of sales; the largest has 21%.\nA store costs USD 0.9m to open and breaks even after 18 months.\n"},
    [("The market reaches about USD 8.6bn in 2030", [
        ("line", "Market size, USD bn", ["2024", "2025", "2026", "2027", "2028", "2029", "2030"], {"Pet care market": [6.4, 6.7, 7.1, 7.4, 7.8, 8.2, 8.6]}),
        ("words", ["**Growth:** the market grows 5% a year from USD 6.4bn in 2024", "**Premium:** premium food is 22-25% of it", "**Chains:** three chains hold 48% of sales, and the largest has 21%"])]),
     ("Twenty stores need USD 18m", [
         ("numbers", [("USD 0.9m", "to open a store", ""), ("18 months", "to break even", ""), ("USD 18m", "for twenty stores", "20 x USD 0.9m")])])],
    claims={"stores": ("USD 18m", "20 * 0.9")})

case("restaurants_mixed_sources", "restaurants", "en", {
    "sites.csv": "Site,Covers a week,Average bill (USD),Delivery share\nHarbor St,2140,31.50,18%\nUnion Sq,2875,27.80,34%\nEast Mall,1630,22.40,41%\n",
    "p&l.xlsx": Book({"Q3": [["USD thousands", "July", "August", "September", "Q3"], ["Food sales", 612, 587, 634, 1833], ["Drinks", 188, 201, 179, 568], ["Food cost", 184, 179, 187, 550], ["Labor", 236, 232, 239, 707]]})},
    [("Delivery is highest where the bill is lowest", [
        ("table", "Sites", [["Site", "Covers a week", "Average bill (USD)", "Delivery share"], ["Harbor St", "2,140", "31.50", "18%"], ["Union Sq", "2,875", "27.80", "34%"], ["East Mall", "1,630", "22.40", "41%"]])]),
     ("Food cost was 30% of food sales in the quarter", [
         ("bars", "Sales by month, USD k", ["July", "August", "September"], {"Food sales": [612, 587, 634], "Drinks": [188, 201, 179]}),
         ("numbers", [("$2.4m", "food and drinks", "Q3"), ("$707k", "labor", "Q3"), ("30%", "food cost, share of food sales", "Q3")])])], made="plain")

case("airline_units", "aviation", "en", {
    "traffic.csv": "Metric,2024,2025\nPassengers (m),14.8,16.1\nASK (bn),31.2,33.9\nRPK (bn),26.1,28.8\nLoad factor,83.7%,85.0%\nYield (US cents per RPK),7.92,7.81\nFuel (USD per tonne),842,768\n"},
    [("Fuller planes made up for lower fares", [
        ("table", "Traffic", [["", "2024", "2025"], ["Passengers (m)", "14.8", "16.1"], ["ASK (bn)", "31.2", "33.9"], ["Load factor", "83.7%", "85.0%"], ["Yield (US cents per RPK)", "7.92", "7.81"]]),
        ("words", ["**Load factor:** up 1.3 points to 85.0%", "**Passengers:** 16.1 million in 2025, 1.3 million more than in 2024", "**Fuel:** USD 768 per tonne, 9% less than in 2024"])])])

case("trial_results", "pharma", "en", {
    "trial.docx": Doc(["Study NCT-204, week 24", [["Arm", "Patients", "Responders", "Response rate", "Serious events"], ["Placebo", "212", "53", "25%", "7"], ["10 mg", "208", "83", "40%", "8"], ["20 mg", "214", "109", "51%", "15"]],
                       "The difference between 20 mg and placebo was 26 points (95% CI 17 to 35, p < 0.001).", "634 patients at 41 sites took part."])},
    [("Half of the patients on 20 mg responded", [
        ("table", "Results at week 24", [["Arm", "Patients", "Responders", "Response rate", "Serious events"], ["Placebo", "212", "53", "25%", "7"], ["10 mg", "208", "83", "40%", "8"], ["20 mg", "214", "109", "51%", "15"]]),
        ("words", ["20 mg beat placebo by 26 points (95% CI 17 to 35, p < 0.001)", "634 patients at 41 sites took part", "Serious events doubled on 20 mg, 15 against 7"])]),
     ("The higher dose works better", [("bars", "Response rate at week 24, %", ["Placebo", "10 mg", "20 mg"], {"Response rate": [25, 40, 51]})])], made="plain")

case("charity_lakh", "charity", "en", {
    "books.csv": "Rs lakh,2023-24,2024-25\nDonations,418,506\nGovernment grants,275,240\nProgrammes,531,602\nFundraising,62,71\n",
    "note.md": "We reached 1,20,000 children in 2024-25, up from 95,000.\nOne school kit costs Rs 850.\n"},
    [("Donations made up for smaller grants", [
        ("table", "Income and spending, Rs crore", [["Rs crore", "2023-24", "2024-25"], ["Donations", "4.18", "5.06"], ["Government grants", "2.75", "2.40"], ["Programmes", "5.31", "6.02"], ["Fundraising", "0.62", "0.71"]]),
        ("words", ["**Reach:** 1,20,000 children in 2024-25, up from 95,000", "**Kits:** one school kit costs Rs 850"])])])

case("buyout_returns", "private equity", "en", {
    "model.xlsx": Book({
        "Returns": [["EUR m", "Entry 2025", "Exit 2030"], ["EBITDA", 24.0, 38.5], ["EV/EBITDA", (9.5, '0.0"x"'), (10.0, '0.0"x"')], ["Enterprise value", 228.0, 385.0], ["Net debt", 114.0, 62.0], ["Equity value", 114.0, 323.0]],
        "Output": [["Measure", "Value"], ["MOIC", (2.83, '0.0"x"')], ["IRR", pct(.232)], ["Debt / EBITDA at entry", (4.75, '0.00"x"')]]})},
    [("Equity grows 2.8x over five years", [
        ("table", "Entry and exit, EUR m", [["EUR m", "Entry 2025", "Exit 2030"], ["EBITDA", "24.0", "38.5"], ["EV/EBITDA", "9.5x", "10.0x"], ["Enterprise value", "228.0", "385.0"], ["Net debt", "114.0", "62.0"], ["Equity value", "114.0", "323.0"]]),
        ("numbers", [("23.2%", "IRR", "base case"), ("2.8x", "MOIC", "base case"), ("4.75x", "debt / EBITDA at entry", "")])]),
     ("Most of the gain comes from profit growth", [
         ("bridge", "Equity value, EUR m", [("Entry", 114.0), ("EBITDA growth", 137.75), ("Higher multiple", 19.25), ("Debt paid down", 52.0), ("Exit", 323.0)])])])

case("staff_survey", "human resources", "en", {
    "survey.csv": "Statement,Agree,Neutral,Disagree\nI know what is expected of me,81%,12%,7%\nI get useful feedback,54%,27%,19%\nI would recommend working here,66%,21%,13%\n",
    "hr.md": "The survey had 1,312 answers, a response rate of 74%.\nStaff turnover: 11.4% in 2025, 13.9% in 2024.\n"},
    [("People know their job but want more feedback", [
        ("stack", "Answers, %", ["I know what is expected of me", "I get useful feedback", "I would recommend working here"], {"Agree": [81, 54, 66], "Neutral": [12, 27, 21], "Disagree": [7, 19, 13]}),
        ("words", ["74% answered, 1,312 people in all", "Staff turnover fell from 13.9% to 11.4%", "Only 54% get useful feedback"])])], made="plain")

case("water_targets", "utilities", "en", {
    "performance.xlsx": Book({"KPIs": [["Measure", "Target 2025", "Actual 2025", "Actual 2024"], ["Leakage (Ml/d)", 142, 149, 156], ["Supply interruptions (min)", 5.0, 6.7, 8.2], ["Water quality index", 2.0, 1.8, 2.4], ["Complaints per 10,000", 12, 9.5, 11.2]]})},
    [("Leakage missed its target although it fell", [
        ("table", "Performance against target", [["Measure", "Target 2025", "Actual 2025"], ["Leakage (Ml/d)", "142", "149"], ["Supply interruptions (min)", "5.0", "6.7"], ["Water quality index", "2.0", "1.8"], ["Complaints per 10,000", "12", "9.5"]]),
        ("words", ["**Leakage:** 149 Ml/d against a target of 142 and 156 a year earlier", "**Complaints:** 9.5 per 10,000, better than the target of 12"])])])

case("dollars_from_euros", "machinery", "en", {
    "offer.md": "The press line costs EUR 4.2m. Service is EUR 180,000 a year.\nExchange rate used: 1 EUR = 1.10 USD.\n",
    "orders.csv": "Customer,Order (EUR m)\nVarga,4.2\nLindqvist,2.6\nOkafor,1.5\n"},
    [("The press line costs USD 4.62m at today's rate", [
        ("table", "Orders", [["Customer", "Order (EUR m)"], ["Varga", "4.2"], ["Lindqvist", "2.6"], ["Okafor", "1.5"]]),
        ("words", ["**Price:** EUR 4.2m is USD 4.62m at 1 EUR = 1.10 USD", "**Service:** EUR 180k a year, USD 198k"])])],
    claims={"price in dollars": ("USD 4.62m", "4.2 * 1.10"), "service in dollars": ("USD 198k", "180 * 1.10")})

case("twelve_files", "retail", "en", {
    **{f"{n.lower()}.csv": f"{n},2024,2025\nSales (EUR k),{a},{b}\nStaff,{s},{t}\n" for n, a, b, s, t in
       (("Aarhus", 1210, 1295, 14, 15), ("Bergen", 980, 1015, 11, 11), ("Cork", 1530, 1488, 17, 16), ("Delft", 760, 842, 9, 10), ("Evora", 645, 690, 8, 8), ("Fulda", 1105, 1172, 13, 13),
        ("Ghent", 1390, 1450, 15, 16), ("Horsens", 870, 861, 10, 10), ("Izola", 540, 602, 7, 7), ("Jena", 1015, 1088, 12, 12), ("Kuopio", 730, 755, 9, 9), ("Lucca", 895, 940, 10, 11))}},
    [("Ten of twelve shops grew in 2025", [
        ("table", "Sales, EUR k", [["Shop", "2024", "2025"], ["Aarhus", "1,210", "1,295"], ["Bergen", "980", "1,015"], ["Cork", "1,530", "1,488"], ["Delft", "760", "842"], ["Evora", "645", "690"], ["Fulda", "1,105", "1,172"]])]),
     ("The smaller shops grew fastest", [
         ("bars", "Sales, EUR k", ["Ghent", "Horsens", "Izola", "Jena", "Kuopio", "Lucca"], {"2024": [1390, 870, 540, 1015, 730, 895], "2025": [1450, 861, 602, 1088, 755, 940]})])])

case("long_brief_no_files", "events", "en", {}, [
    ("The fair pays for itself from 9,000 visitors", [
        ("numbers", [("EUR 310k", "total cost", ""), ("EUR 34", "average ticket", ""), ("9,000", "visitors needed", "")]),
        ("words", ["**Hall:** the hall costs EUR 185k for four days", "**Exhibitors:** 140 stands, 95 of them sold", "**Last year:** 8,200 visitors came"])])],
    chat="hi, pls make a slide or two for the comittee on the spring fair. some facts: hall costs EUR 185k for four days, total cost EUR 310k all in. last year we had 8,200 visitors. avg ticket is 34 euros. "
         "we need 9,000 visitors to brake even. 140 stands, 95 sold already. keep it simple, the comitee has old people. thx")

case("change_of_mind", "banking", "en", {
    "model.csv": "Assumption,Value\nDiscount rate,8%\nTerminal growth,2%\nTax rate,25%\n", "cash.csv": "EUR m,2026,2027,2028\nFree cash flow,14.2,15.8,17.1\n"},
    [("The value rests on a discount rate of 9%", [
        ("table", "Assumptions", [["Assumption", "Value"], ["Discount rate", "9%"], ["Terminal growth", "2%"], ["Tax rate", "25%"]]),
        ("bars", "Free cash flow, EUR m", ["2026", "2027", "2028"], {"Free cash flow": [14.2, 15.8, 17.1]})])],
    chat="Use 9% instead for the discount rate, the 8% in the file is old.")

case("forty_slides_no_results", "holding", "en", {
    "group.xlsx": Book({"Units": [["Unit", "Revenue 2025 (EUR m)", "Staff"], *[[f"Unit {a}{b}", f"=B{i + 2}*1", 20 + i] for i, (a, b) in enumerate((a, b) for a in "ABCDEFGH" for b in "KLMNP")]]})},
    [(f"Unit {a}{b} kept its place in the group", [("table", "Key figures", [["", "Unit"], ["Revenue 2025 (EUR m)", f"{3.1 + i * .7:.1f}"], ["Staff", str(20 + i)]])])
     for i, (a, b) in enumerate((a, b) for a in "ABCDEFGH" for b in "KLMNP")], made="plain", unread=("group.xlsx",))

case("scan_only", "legal", "en", {"lease.pdf": Pdf([])},
     [("The lease ends in 2029", [("table", "Lease terms", [["Term", "Value"], ["Rent a year (EUR k)", "240"], ["Area (sq m)", "1,150"], ["Notice (months)", "12"]]),
                                 ("words", ["Rent rises by 2% a year", "The deposit is EUR 60k"])])], unread=("lease.pdf",))

case("near_names", "consumer goods", "en", {
    "sales.csv": "Channel,Net sales 2025 (USD m),Gross sales 2025 (USD m),Growth\nOnline,84.1,97.6,12%\nOnline excluding returns,79.3,88.0,9%\nWholesale,142.7,150.2,3%\nWholesale export,38.4,40.9,-4%\n",
    "peers.md": "Peers grew 6% online. The market for wholesale grew 1%.\nTarget for online in 2027: USD 110m.\n"},
    [("Online grew 12%, twice as fast as peers", [
        ("bars", "Net sales 2025, USD m", ["Online", "Wholesale", "Wholesale export"], {"Net sales": [84.1, 142.7, 38.4]}),
        ("words", ["**Online:** grew 12% against 6% at peers, and 9% excluding returns", "**Wholesale:** 3% growth, export fell 4%", "**Target:** USD 110m online in 2027, from USD 84.1m in 2025"])])])

case("cloud_costs_html", "software", "en", {
    "costs.html": "<html><body><h1>Cloud costs</h1><table><tr><th>Service</th><th>May 2025 ($)</th><th>June 2025 ($)</th></tr><tr><td>Compute</td><td>48,210</td><td>41,960</td></tr><tr><td>Storage</td><td>12,340</td><td>12,905</td></tr>"
                  "<tr><td>Network</td><td>6,120</td><td>5,870</td></tr></table><p>Uptime was 99.95% in June 2025. We run 212 servers in 3 regions.</p></body></html>"},
    [("Compute costs fell 13% in a month", [
        ("table", "Cloud costs, $k", [["$k", "May 2025", "June 2025"], ["Compute", "48.2", "42.0"], ["Storage", "12.3", "12.9"], ["Network", "6.1", "5.9"]]),
        ("words", ["**Uptime:** 99.95% in June 2025", "**Servers:** 212 in 3 regions"])])])

case("clinic_json", "health", "en", {
    "clinic.json": '{"clinic": "Elm Street", "year": 2025, "visits": 18420, "no_show_rate": "7.8%", "doctors": 9, "average_wait_days": 11.5, "revenue_usd": 2940000}\n',
    "ages.csv": "Age group,Share of visits\n0-17,21%\n18-64,48%\n65 and over,31%\n"},
    [("The clinic saw 18,420 visits in 2025", [
        ("numbers", [("7.8%", "no-show rate", "2025"), ("11.5 days", "average wait", "2025"), ("$2.94m", "revenue", "2025")]),
        ("bars", "Share of visits by age group, %", ["0-17", "18-64", "65 and over"], {"Share of visits": [21, 48, 31]})])])


# ------------------------------------------------------------------ the kinds of deck that the first review found
# Written before the check was run on them, like the others.
case("two_measures", "building materials", "en", {
    "sites.xlsx": Book({"Sales": [["Region, EUR m", 2024, 2025], ["Northfield", 41.2, 44.6], ["Eastmarch", 28.7, 27.9], ["Lowmoor", 19.4, 22.3], ["Total", 89.3, 94.8]]})},
    [("Sales grew in two of three regions", [
        ("table", "Sales, EUR m", [["Region", "2024", "2025"], ["Northfield", "41.2", "44.6"], ["Eastmarch", "28.7", "27.9"], ["Lowmoor", "19.4", "22.3"], ["Total", "89.3", "94.8"]])]),
     ("Northfield has most of the people too", [
         ("table", "Employees", [["Region", "2024", "2025"], ["Northfield", "212", "221"], ["Eastmarch", "168", "160"], ["Lowmoor", "97", "104"], ["Total", "477", "485"]])]),
     ("Lowmoor ships the most tonnes", [
         ("bars", "Tonnes shipped, thousand", ["Northfield", "Eastmarch", "Lowmoor"], {"2024": [310, 244, 391], "2025": [322, 238, 416]})])],
    [P("value", 1, 0, ("Eastmarch", "2025"), "27.9", "29.7"), P("value", 1, 0, ("Total", "2024"), "89.3", "83.9"), *swap(1, 0, ("Northfield", "2025"), ("Lowmoor", "2025"), "44.6", "22.3")])

case("part_of_the_whole", "logistics", "en", {
    "sites.csv": "Site,Drivers,Budget EUR k,Spent EUR k\nMarl,131,900,610\nTorv,79,400,390\nPell,60,350,205\n"},
    [("Marl has 131 of 270 drivers", [
        ("words", ["Torv has spent EUR 390k of its EUR 400k", "Marl still has EUR 290k of its budget", "79 of 270 drivers work in Torv"]),
        ("bars", "Drivers", ["Marl", "Torv", "Pell"], {"Drivers": [131, 79, 60]})])],
    [P("value", 1, 1, ("Drivers", "Torv"), 79, 97), P("value", 1, 0, (), "EUR 390k of", "EUR 350k of")])

case("worked_out_series", "retail", "en", {
    "sales.csv": "EUR m,2021,2022,2023,2024,2025\nSales,80,88,100,104,122\nStaff cost,31,33,36,39,41\n"},
    [("Sales grew faster than what the staff cost", [
        ("line", "Index, 2021 = 100", ["2021", "2022", "2023", "2024", "2025"], {"Sales": [100, 110, 125, 130, 152.5], "Staff cost": [100, 106.5, 116.1, 125.8, 132.3]})]),
     ("The five years brought in EUR 494m", [
         ("bars", "Cumulative sales, EUR m", ["2021", "2022", "2023", "2024", "2025"], {"Sales": [80, 168, 268, 372, 494]}),
         ("words", ["Sales came to EUR 122m in 2025", "The staff cost EUR 41m in 2025"])])],
    [P("value", 2, 1, (), "EUR 122m", "EUR 112m"), P("value", 2, 1, (), "EUR 41m", "EUR 14m")])

case("german_thousands", "machinery", "de", {
    "guv.csv": "TEUR;2024;2025\nUmsatz;12.400;13.150\nPersonalkosten;4.300;4.710\nMaterial;5.120;5.365\n"},
    [("Der Umsatz stieg auf 13,2 Mio. EUR", [
        ("table", "Kennzahlen, Mio. EUR", [["Mio. EUR", "2024", "2025"], ["Umsatz", "12,4", "13,2"], ["Personalkosten", "4,3", "4,7"], ["Material", "5,1", "5,4"]])])],
    [P("value", 1, 0, ("Personalkosten", "2025"), "4,7", "7,4"), P("period", 1, 0, ("Umsatz", "2025"), "13,2", "12,4"), P("value", 1, 0, ("Material", "2024"), "5,1", "1,5")])

case("cjk_scales", "electronics", "ja", {
    "業績.csv": "百万円,2024,2025\n売上,41200,44650\n営業利益,3890,4120\n"},
    [("Sales rose to JPY 44.65bn in 2025", [
        ("table", "JPY bn", [["JPY bn", "2024", "2025"], ["売上", "41.2", "44.7"], ["営業利益", "3.9", "4.1"]])])], source="業績.csv")

case("price_and_multiples", "finance", "en", {
    "bikes.csv": "Model,Sales (EUR m),Units\nTourer,24,12000\nScooter,9,18000\n", "peers.csv": "Company,EV/EBITDA,P/E\nNorda,9.4,15.1\nVelt,11.2,18.3\nOrsa,7.9,12.6\n"},
    [("A tourer sells for EUR 2,000 and a scooter for EUR 500", [
        ("table", "What we sell", [["Model", "Sales, EUR m", "Units", "Price, EUR"], ["Tourer", "24", "12,000", "2,000"], ["Scooter", "9", "18,000", "500"]]),
        ("table", "Listed peers", [["Company", "EV/EBITDA", "P/E"], ["Norda", "9.4x", "15.1x"], ["Velt", "11.2x", "18.3x"], ["Orsa", "7.9x", "12.6x"]])])],
    [P("value", 1, 1, ("Velt", "EV/EBITDA"), "11.2x", "12.1x"), P("value", 1, 0, ("Scooter", "Units"), "18,000", "81,000"), *swap(1, 1, ("Norda", "P/E"), ("Orsa", "P/E"), "15.1x", "12.6x")])

case("goals_and_requirements", "banking", "en", {
    "bank.md": "The CET1 ratio is 14.2% (requirement 10.5%). Costs were 61% of income.\nThe bank has 48 branches and 1,310 employees. 91% of the complaints were answered in time.\n"},
    [("The bank is well funded", [
        ("words", ["The CET1 ratio of 14.2% is 3.7 points above the requirement of 10.5%", "48 branches with 1,310 employees"])]),
     ("What we want to reach by 2028", [("words", ["Complaints answered in time: 97%", "Costs at 55% of income", "42 branches"])])],
    [P("value", 1, 0, (), "14.2% is", "12.4% is"), P("value", 1, 0, (), "1,310 employees", "1,130 employees")])

case("age_bands", "wholesale", "en", {
    "ageing.csv": "Age,EUR k\nNot due,27502\n1-30 days,8038\n31-60 days,3808\nOver 60 days,2962\n"},
    [("Two thirds of what customers owe is not due yet", [
        ("table", "Receivables by age, EUR m", [["Age", "EUR m"], ["Not due", "27.5"], ["1-30 days", "8.0"], ["31-60 days", "3.8"], ["Over 60 days", "3.0"], ["Total", "42.3"]])])],
    [*swap(1, 0, ("1-30 days", "EUR m"), ("31-60 days", "EUR m"), "8.0", "3.8"), P("value", 1, 0, ("Not due", "EUR m"), "27.5", "25.7")])

# ------------------------------------------------------------------ the kinds of deck that the second review found, on other companies

case("dairy_halves", "food", "en", {
    "months.csv": "EUR k,Jan 2025,Feb 2025,Mar 2025,Apr 2025,May 2025,Jun 2025\nMilk,4120,3980,4310,4275,4460,4390\nCheese,2210,2185,2340,2405,2380,2450\nButter,905,930,960,945,980,1010\n",
    "plan.md": "# Dairy plan\n\nWe assume that milk prices rise 3% in 2026.\n\nThe bank asks for a net debt below 3.5x EBITDA; we stand at 2.6x.\n\nOn-time delivery is 88%, and it has to reach 94% by 2027.\n"},
    [("Milk brought in most of the first half", [
        ("table", "First half of 2025, EUR k", [["EUR k", "Q1 2025", "Q2 2025", "H1 2025"], ["Milk", "12,410", "13,125", "25,535"], ["Cheese", "6,735", "7,235", "13,970"], ["Butter", "2,795", "2,935", "5,730"]])]),
     ("The balance sheet leaves room", [
         ("words", ["**Debt:** net debt stands at 2.6x EBITDA, and the bank asks for less than 3.5x", "**Delivery:** on-time delivery has to rise from 88% to 94%",
                    "**Prices:** we assume that milk prices rise 3% in 2026"])]),
     ("Cheese kept growing through the spring", [
         ("line", "Cheese, EUR k", ["Jan 2025", "Feb 2025", "Mar 2025", "Apr 2025", "May 2025", "Jun 2025"], {"Cheese": [2210, 2185, 2340, 2405, 2380, 2450]})])],
    [P("value", 1, 0, ("Cheese", "Q2 2025"), "7,235", "7,325"), P("value", 1, 0, ("Milk", "H1 2025"), "25,535", "23,535"),
     P("value", 2, 0, (), "at 2.6x", "at 2.9x", "2.6x"), P("value", 2, 0, (), "88%", "83%"),
     P("value", 3, 0, ("Cheese", "Mar 2025"), 2340, 2430)], made="plain")

case("clinic_groups", "health", "en", {
    "sites.xlsx": Book({"Sites": [["Site", "Area", "Year", "Visits", "Fees (GBP k)", "Staff"],
                                  ["Ashby", "North", 2024, 18420, 2310, 41], ["Ashby", "North", 2025, 19360, 2495, 43], ["Corwen", "West", 2024, 12110, 1540, 29], ["Corwen", "West", 2025, 11870, 1498, 28],
                                  ["Dunmore", "South", 2024, 22750, 2980, 52], ["Dunmore", "South", 2025, 24180, 3215, 55]]}),
    "accounts.csv": "GBP k,Budget 2025,Actual 2025\nFees,7000,7208\nPay,4650,4815\nSurplus / (deficit),310,-145\n"},
    [("Good places to be treated", [
        ("words", ["Visitors came back where the waiting was short"]),
        ("table", "Where people go", [["Site", "Visits 2024", "Visits 2025", "Fees 2025, GBP k"], ["Ashby", "18,420", "19,360", "2,495"], ["Corwen", "12,110", "11,870", "1,498"], ["Dunmore", "22,750", "24,180", "3,215"]])]),
     ("The year closed below the budget", [
         ("words", ["The group closed 2025 with a deficit of GBP 145k", "Fees beat the budget by GBP 208k", "Pay came to GBP 4,815k", "Visits in Dunmore rose by 1,430"])]),
     ("Dunmore brings in the most fees", [
         ("bars", "Fees, GBP k", ["Ashby", "Corwen", "Dunmore"], {"2025": [2495, 1498, 3215]})])],
    [P("value", 1, 1, ("Ashby", "Visits 2025"), "19,360", "19,630"), P("value", 1, 1, ("Dunmore", "Fees 2025, GBP k"), "3,215", "3,512"),
     P("value", 2, 0, (), "GBP 145k", "GBP 154k", "145"), P("value", 2, 0, (), "GBP 208k", "GBP 280k"), P("value", 2, 0, (), "GBP 4,815k", "GBP 4,518k", "4815"),
     P("value", 2, 0, (), "1,430", "1,340"), P("value", 3, 0, ("2025", "Corwen"), 1498, 1948)], made="plain")

case("kantone_de", "banking", "de", {
    "regions.xlsx": Book({"Network": [["Region", "Income 2024 (CHF k)", "Income 2025 (CHF k)", "Costs 2025 (CHF k)", "Cost/income 2025"],
                                      ["Geneva", 96300, 98750, 61200, pct(.620)], ["Lucerne", 54200, 53100, 40250, pct(.758)], ["Basel", 71800, 74650, 47900, pct(.642)], ["Total", 222300, 226500, 149350, pct(.659)]]}),
    "notes.md": "The board wants a cost/income ratio of 60% by 2028.\n"},
    [("Genf und Basel tragen das Ergebnis", [
        ("table", "Mio. CHF", [["Region", "Ertrag 2024", "Ertrag 2025", "Kosten 2025"], ["Genf", "96,3", "98,8", "61,2"], ["Luzern", "54,2", "53,1", "40,3"], ["Basel", "71,8", "74,7", "47,9"]])]),
     ("Kein Standort erreicht das Ziel", [
         ("bars", "Cost/income ratio by region against the goal, %", ["Geneva", "Lucerne", "Basel"], {"2025": [62.0, 75.8, 64.2], "Goal": [60, 60, 60]})]),
     ("Der Ertrag je Region", [
         ("table", "By region", [["Region", "Income, CHF m"], ["Geneva", "98.8"], ["Lucerne", "53.1"], ["Basel", "74.7"]]),
         ("bars", "Share of income, 2025, %", ["Geneva", "Lucerne", "Basel"], {"2025": [44, 23, 33]})])],
    [*swap(1, 0, ("Genf", "Ertrag 2025"), ("Basel", "Ertrag 2025"), "98,8", "74,7"), P("value", 2, 0, ("2025", "Basel"), 64.2, 46.2), P("value", 3, 0, ("Lucerne", "Income, CHF m"), "53.1", "51.3"),
     P("value", 3, 1, ("2025", "Basel"), 33, 38)], made="plain")


# ------------------------------------------------------------------ the files

def write_files(folder, files):
    for name, body in files.items():
        path = Path(folder) / name
        if isinstance(body, Book):
            _book(path, body)
        elif isinstance(body, Doc):
            _doc(path, body)
        elif isinstance(body, Pdf):
            _pdf(path, body)
        else:
            path.write_text(body, encoding="utf-8")


def _book(path, sheets):
    import openpyxl
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for r, row in enumerate(rows, 1):
            for c, v in enumerate(row, 1):
                value, fmt = v if isinstance(v, tuple) else (v, "#,##0" if isinstance(v, int) else None)
                cell = ws.cell(r, c, value)
                if fmt:
                    cell.number_format = fmt
    wb.save(str(path))


def _doc(path, blocks):
    import docx
    d = docx.Document()
    for i, b in enumerate(blocks):
        if isinstance(b, str):
            d.add_paragraph(b) if i else d.add_heading(b, 1)
        else:
            t = d.add_table(rows=len(b), cols=len(b[0]))
            for row, cells in zip(t.rows, b):
                for cell, v in zip(row.cells, cells):
                    cell.text = v
    d.save(str(path))


def _pdf(path, blocks):
    """With reportlab, as a report program writes it. No blocks: a page that is only a picture, as a scanner gives it."""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.pdfgen.canvas import Canvas
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table
    if not blocks:
        c = Canvas(str(path), pagesize=A4)
        c.rect(80, 80, 300, 500, fill=1)
        c.showPage()
        return c.save()
    style = getSampleStyleSheet()
    out = []
    for i, b in enumerate(blocks):
        out += [Paragraph(b, style["BodyText" if i else "Heading1"]) if isinstance(b, str) else Table(b), Spacer(1, 10)]
    SimpleDocTemplate(str(path), pagesize=A4).build(out)


# ------------------------------------------------------------------ the decks

def planted(c, plants=None):
    """The pages of the case with its plants in them. A plant that does not find the right figure is a mistake in the case."""
    pages = copy.deepcopy(c.pages)
    for p in c.plants if plants is None else plants:
        title, parts = pages[p.page - 1]
        if p.part < 0:
            assert title.count(p.right) == 1, (c.name, p)
            pages[p.page - 1] = (title.replace(p.right, p.wrong), parts)
            continue
        part = parts[p.part]
        if part[0] == "table":
            rows = part[2]
            r, k = next(i for i, row in enumerate(rows) if i and row[0] == p.where[0]), rows[0].index(p.where[1])
            assert rows[r][k] == p.right, (c.name, p)
            rows[r][k] = p.wrong
        elif part[0] in ("bars", "stack", "line", "pie"):
            i = part[2].index(p.where[1])
            assert part[3][p.where[0]][i] == p.right, (c.name, p)
            part[3][p.where[0]][i] = p.wrong
        elif part[0] == "numbers":
            i = next(i for i, it in enumerate(part[1]) if it[1] == p.where[0])
            assert part[1][i][0] == p.right, (c.name, p)
            part[1][i] = (p.wrong, *part[1][i][1:])
        else:
            i = [i for i, t in enumerate(part[1]) if p.right in t]
            assert len(i) == 1 and part[1][i[0]].count(p.right) == 1, (c.name, p)
            part[1][i[0]] = part[1][i[0]].replace(p.right, p.wrong)
    return pages


def make(c, folder, pages=None, name="deck.pptx"):
    """Write the files of the case and its deck into the folder, which must be the current one. A deck with deck.py comes
    back as the Deck, not saved; one by hand is saved and its path comes back."""
    write_files(folder, c.files)
    pages = c.pages if pages is None else pages
    return _with_the_kit(c, pages) if c.made == "deck.py" else _by_hand(c, pages, Path(folder) / name)


def _with_the_kit(c, pages):
    from deck import Deck
    d = Deck(rtl=c.rtl)
    d.given(*c.files, text=c.chat)
    if c.claims:
        d.figures(c.claims)
    for title, parts in pages:
        p = d.page(title, source=c.source)
        kinds = [part[0] for part in parts]
        boxes = [p.body] if len(parts) == 1 else p.body.rows(1, 2.2) if kinds[0] == "numbers" else p.body.cols(1, 1)
        for box, (kind, *a) in zip(boxes, parts):
            if kind == "table":
                p.table(box, a[1], title=a[0])
            elif kind in ("bars", "stack", "line"):
                (p.line if kind == "line" else p.bars)(box, a[1], a[2], title=a[0], **({"stacked": True} if kind == "stack" else {}))
            elif kind == "bridge":
                p.bridge(box, a[1], title=a[0])
            elif kind == "numbers":
                p.numbers(box, *a[0])
            else:
                p.bullets(box, *a[0])
    return d


def _by_hand(c, pages, path):
    """The same pages as somebody writes them with python-pptx alone: title placeholders, text boxes, and charts with their
    own labels. Every second page says things another way: a table with a heading box, a headline figure in one box."""
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE as T
    from pptx.util import Inches, Pt
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.33), Inches(7.5)

    def box(slide, x, y, w, h, *paras, size=16):
        tf = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h)).text_frame
        tf.word_wrap = True
        for i, t in enumerate(paras):
            par = tf.paragraphs[0] if not i else tf.add_paragraph()
            par.text = re.sub(r"\*\*", "", str(t))
            par.font.size = Pt(size)

    for n, (title, parts) in enumerate(pages):
        s = prs.slides.add_slide(prs.slide_layouts[5])
        s.shapes.title.text = title
        wide = 12.3 / len(parts) - 0.2
        for i, (kind, *a) in enumerate(parts):
            x = 0.5 + i * (wide + 0.2)
            if kind == "table":
                box(s, x, 1.5, wide, 0.4, a[0], size=14)
                t = s.shapes.add_table(len(a[1]), len(a[1][0]), Inches(x), Inches(2), Inches(wide), Inches(0.4 * len(a[1]))).table
                for r, row in enumerate(a[1]):
                    for k, v in enumerate(row):
                        t.cell(r, k).text = v
            elif kind in ("bars", "stack", "line", "pie"):
                data = CategoryChartData()
                data.categories = a[1]
                for name, values in a[2].items():
                    data.add_series(name, values)
                what = {"bars": T.COLUMN_CLUSTERED, "stack": T.BAR_STACKED, "line": T.LINE_MARKERS, "pie": T.PIE}[kind]
                ch = s.shapes.add_chart(what, Inches(x), Inches(1.9), Inches(wide), Inches(4.8), data).chart
                if n % 2:
                    ch.has_title = False
                    box(s, x, 1.5, wide, 0.4, a[0], size=14)
                else:
                    ch.has_title = True
                    ch.chart_title.text_frame.text = a[0]
                ch.has_legend = len(a[2]) > 1 or kind == "pie"
                ch.plots[0].has_data_labels = True
            elif kind == "numbers":
                for j, (big, what, *more) in enumerate(a[0]):
                    y, under = 1.6 + 1.7 * j, ", ".join([what, *[m for m in more if m]])
                    if n % 2:
                        box(s, x, y, wide, 0.8, big, size=36)
                        box(s, x, y + 0.8, wide, 0.4, under, size=14)
                    else:
                        box(s, x, y, wide, 1.3, big, under, size=24)
            else:
                box(s, x, 1.9, wide, 4.5, *a[0])
        box(s, 0.5, 7.0, 12, 0.3, f"Source: {c.source}", size=10)
    prs.save(str(path))
    return path


# ------------------------------------------------------------------ the measuring

@dataclass
class Judged:
    """What became of one plant: wrong (caught, a fault) | untraced (the person is told which slide) | traced or unread (missed)."""
    plant: Plant
    state: str
    said: str = ""       # the fault as the person reads it, or what the figure was traced to
    shown: str = ""


def trace_of(c, folder, pages=None, finished=False):
    """The trace of the case's deck, as save() makes it for a script and as the end of a turn makes it for a finished file.
    finished=True: a deck from a script is read from its file as well, without what the script knows."""
    import contextlib
    import io

    import deck as D
    from pptx import Presentation
    made = make(c, folder, pages)
    if c.made == "deck.py" and not finished:
        with contextlib.redirect_stdout(io.StringIO()):
            made.save(Path(folder) / "deck.pptx")
        assert made._trace is not None, f"{c.name}: the check of the figures broke"
        return made._trace
    if c.made == "deck.py":
        with contextlib.redirect_stdout(io.StringIO()):
            made.save(Path(folder) / "deck.pptx")
    sources = [D._Source(n, str(Path(folder) / n)) for n in c.files] + [D._Source("the chat", text=c.chat, accuse=False, kind="chat")] * bool(c.chat)
    with D._books_open():
        return D._trace(Presentation(str(Path(folder) / "deck.pptx")), sources, ())


_ARABIC = str.maketrans("٠١٢٣٤٥٦٧٨٩٫", "0123456789.", "٬")
_FIGURE = re.compile(r"\d[\d,.\u00a0]*(?: \d{3}(?!\d)[\d,.]*)*")


def digits(text):
    """The figures of a text without their commas and spaces, in a way that 7.20, 7,2 and 7.2 are one."""
    out = []
    for m in _FIGURE.finditer(str(text).translate(_ARABIC)):
        s = re.sub(r"[ \u00a0]", "", m[0]).strip(".,")
        head, sep, tail = s.rpartition("," if "," in s and "." not in s else ".")
        if sep and not (sep == "," and len(tail) == 3):
            s = f"{re.sub(r'[.,]', '', head)}.{tail}".rstrip("0").rstrip(".")
        out.append(re.sub(",", "", s))
    return out


def judge(c, trace):
    """([Judged] for every plant, [the figures called wrong that nobody planted]). A plant is found on its slide by its digits."""
    import deck as D
    left, out = list(trace.found), []
    for p in c.plants:
        right, wrong = digits(p.right), digits(p.wrong)
        turned = [w for i, w in enumerate(wrong) if i >= len(right) or right[i] != w]
        number = next((w for w in turned if not re.fullmatch(r"20[12]\d", w)), wrong[0])
        part = "" if p.part < 0 else c.pages[p.page - 1][1][p.part][0]
        kind = {"table": "table", "bars": "bars", "stack": "stack", "line": "line", "pie": "pie"}.get(part, ("words", "headline"))
        hits = [t for t in left if t.item.slide == p.page and number in (*digits(t.item.shown)[:1], f"{abs(t.item.raw):.10g}")          # a chart may show 39.3 as 39
                and t.item.group.partition("/")[2].startswith(kind)]
        said = lambda text: re.sub(r"\W+", " ", str(text).translate(_ARABIC).lower()).strip()
        names = [re.sub(r"\W+", " ", str(w).translate(_ARABIC).lower()).strip() for w in p.where]
        about = lambda t: re.sub(r"\W+", " ", f"{t.item.label} {t.item.where} {t.item.period} {' '.join(reversed(t.item.period.split()))}".translate(_ARABIC).lower())
        hits.sort(key=lambda t: (-sum(n in about(t) for n in names), said(t.item.label) not in said(p.wrong) and said(p.wrong) not in said(t.item.label) if kind[0] == "words" else False, t.item.shown.lstrip().startswith(("(", "-")) != str(p.wrong).lstrip().startswith(("(", "-"))))
        if not hits:
            out.append(Judged(p, "unread"))
            continue
        t = hits[0]
        left = [x for x in left if x is not t]
        out.append(Judged(p, t.state, D._wrong_said(t) if t.state == "differs" else f"{t.by}: {t.fact.file}, {t.fact.place}, {t.fact.quote[:90]}" if t.state == "traced" and t.fact else t.by or t.why, t.item.shown))
    return out, [D._wrong_said(t) for t in left if t.state == "differs"]
