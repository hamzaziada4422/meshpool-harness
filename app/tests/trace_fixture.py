"""Small decks and the sources behind them, for the tests that trace every figure of a deck (test_deck_trace_*.py,
test_deck_by_name.py). Each case has a right deck and most have a wrong twin: the same page with one figure changed.
All companies are invented. The pages are laid out so that save() has nothing else to say about them, so a right deck
must give exactly []."""
from __future__ import annotations

import contextlib
import io
import re
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
SLIDES = APP / "defaults" / "skills" / "slides"
sys.path.insert(0, str(SLIDES))
from deck import Deck  # noqa: E402

FACTS = """FreshCart research, 2025
Private label is 18% of sales; US grocery average 26%.
Gross margin: private label 38%, national brands 29%.
Sales growth 2022-25 a year: private label 9%, national brands 2%.
64% of shoppers would buy more private label if quality matched; 41% say it is hard to find (n = 1,200).
Private label share by category: dairy 31%, snacks 0%, frozen 0%. Snacks and frozen are 16% of sales.
Two peers took 4-5 years and invested about $40M each to reach 30% of sales.
Current co-manufacturers add about 1.5 points of share a year.
"""

# The owner's test as it stands: "python build.py" makes the right deck, "python build.py bad" the wrong one.
BUILD = '''import sys; from deck import Deck
bad = len(sys.argv) > 1
d = Deck(colors={"main": "2251FF", "dark": "051C2C", "mark": "C8553D"})
d.given("facts.md")
f = d.figures({"share": "18%", "us": "26%", "gap": ("8 points", "26 - 18"), "pl margin": "38%", "nb margin": "29%",
               "want": "64%", "hard": "41%", "dairy": "31%", "peer cost": "$40M", "peer share": "30%"})
d.cover("Raise private label to the US average by 2031", "FreshCart, discussion document for the CEO")
p = d.page("Private label is 18% of our sales, 8 points below the US average", source="FreshCart research, 2025")
t, l = p.body.rows(1, 1.4)
p.numbers(t, (f["share"], "of FreshCart sales", "2025"), (f["us"], "US grocery average", "2025"), (f["gap"], "gap to close", ""))
p.table(l, [["Category", "Private label share"], ["Dairy", "31%"], ["Snacks", "12%" if bad else "0%"], ["Frozen", "0%"]], title="Share by category")
p = d.page("Private label earns more and grows faster than national brands", source="FreshCart research, 2025")
a, b = p.body.cols(1, 1)
p.bars(a, ["Private label", "National brands"], {"Gross margin": [38, 24 if bad else 29]}, title="Gross margin, % of sales")
p.bars(b, ["Private label", "National brands"], {"Growth": [9, 2]}, title="Sales growth a year, 2022-25, %")
p = d.page("Current suppliers alone reach the US average only in 2031", source="FreshCart research, 2025; team projection at 1.5 points a year")
a, b = p.body.cols(3, 2)
p.line(a, ["2025", "2026", "2027", "2028", "2029", "2030", "2031"],
       {"Private label": [18, 19.5, 21, 22.5, 24, 28.5 if bad else 25.5, 27], "US average": [26] * 7}, title="Private label share of sales, %")
p.bullets(b, "**Pace:** suppliers add about 1.5 points a year", "**Peers:** two needed 4 to 5 years and about $40M each to reach 30%")
d.save("bad.pptx" if bad else "good.pptx")
'''

WORDS = ["**Demand:** orders came back in spring, first in the north and then along the coast, as the new contracts started",
         "**Prices:** the list was raised once, in January, and customers stayed because delivery got shorter over the summer",
         "**Costs:** the plant ran without a long stop, so overtime fell and fewer loads went out by road at short notice"]

HEAD = ["EUR m", "2025", "2026"]
ROWS = [["Revenue", "7.6", "8.9"], ["EBITDA", "1.2", "1.6"], ["Net debt", "3.1", "2.8"], ["Capital spending", "0.4", "0.7"]]
CSV = "EUR m,2025,2026\nRevenue,7.62,8.94\nEBITDA,1.21,1.63\nNet debt,3.08,2.79\nCapital spending,0.41,0.68\n"


def book(path, rows, fmt=None, sheet="Model"):
    """A workbook of one sheet. fmt: the number format of every figure in it."""
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet
    for r in rows:
        ws.append(r)
    if fmt:
        for row in ws.iter_rows(min_row=2, min_col=2):
            for c in row:
                c.number_format = fmt
    wb.save(str(path))
    return Path(path)


def _but(rows, **change):
    """The rows with single cells changed: _but(ROWS, Revenue={2: "8.8"})."""
    out = [list(r) for r in rows]
    for name, cells in change.items():
        row = next(r for r in out if r[0] == name.replace("_", " "))
        for c, v in cells.items():
            row[c] = v
    return out


def _say(first):
    return [first, *WORDS[1:]]


PCT = [["Margin", "2025", "2026"], ["Gross margin", 0.381, 0.392], ["EBITDA margin", 0.158, 0.183], ["Net margin", 0.071, 0.064],
       ["Return on capital", 0.112, 0.127]]
PCT_ROWS = [["Gross margin", "38.1%", "39.2%"], ["EBITDA margin", "15.8%", "18.3%"], ["Net margin", "7.1%", "6.4%"], ["Return on capital", "11.2%", "12.7%"]]
BIG = [["EUR k", "2025", "2026"], ["Revenue", 7620, 8940], ["EBITDA", 1210, 1630], ["Net debt", 3080, 2790], ["Capital spending", 410, 680]]
LOSS = [["EUR k", "2025", "2026"], ["Revenue", 7620, 8940], ["Net result", 640, -1250], ["Interest", 210, 245], ["Tax", 115, 90]]
LOSS_ROWS = [["Revenue", "7,620", "8,940"], ["Net result", "640", "(1,250)"], ["Interest", "210", "245"], ["Tax", "115", "90"]]
FR = "M EUR;2025;2026\nChiffre d'affaires;7,6;8,9\nRésultat brut;3,1;3,4\nDette nette;2,2;1,8\nInvestissements;0,4;0,7\n"
FR_ROWS = [["Chiffre d'affaires", "7,6", "8,9"], ["Résultat brut", "3,1", "3,4"], ["Dette nette", "2,2", "1,8"], ["Investissements", "0,4", "0,7"]]
AR = "مليون يورو,2025,2026\nالإيرادات,7.6,8.9\nالربح التشغيلي,1.2,1.6\nصافي الدين,3.1,2.8\nالاستثمارات,0.4,0.7\n"
AR_ROWS = [["الإيرادات", "٧٫٦", "٨٫٩"], ["الربح التشغيلي", "١٫٢", "١٫٦"], ["صافي الدين", "٣٫١", "٢٫٨"], ["الاستثمارات", "٠٫٤", "٠٫٧"]]
AR_WORDS = ["**الطلب:** عادت الطلبات في الربيع، أولا في الشمال ثم على طول الساحل، مع بدء العقود الجديدة",
            "**الأسعار:** رفعت القائمة مرة واحدة في يناير، وبقي العملاء لأن التسليم صار أسرع خلال الصيف",
            "**التكاليف:** عمل المصنع دون توقف طويل، فانخفض العمل الإضافي وقلت الشحنات العاجلة على الطرق"]
LAKH = "Rs lakh,2025,2026\nRevenue,45,52\nWages,12,14\nRent,8,9\nMarketing,3,4\n"
LAKH_ROWS = [["Revenue", "4.5", "5.2"], ["Wages", "1.2", "1.4"], ["Rent", "0.8", "0.9"], ["Marketing", "0.3", "0.4"]]

# id: files, the page that is right, and for the wrong twin what is changed, how the slide writes it and what the source says.
# rows and head make a table; line or bars make a chart; say is the words beside it.
CASES = {
    "rounding": dict(files={"accounts.csv": CSV}, rows=ROWS,
                     bad=dict(rows=_but(ROWS, Revenue={2: "8.8"})), shown="8.8", should="8.94"),
    "percent_from_a_decimal": dict(files={"margins.xlsx": (PCT, "0.0%")}, head=["Margin", "2025", "2026"], rows=PCT_ROWS, title="Margins",
                                   bad=dict(rows=_but(PCT_ROWS, Gross_margin={2: "32.9%"})), shown="32.9%", should="39.2%"),
    "millions_from_thousands": dict(files={"model.xlsx": (BIG, "#,##0")}, rows=ROWS,
                                    say=_say("**Demand:** revenue reached EUR 8.9m in 2026, first in the north and then along the coast"),
                                    bad=dict(say=_say("**Demand:** revenue reached EUR 8.9bn in 2026, first in the north and then along the coast")),
                                    shown="8.9bn", should="8,940"),
    "brackets_are_minus": dict(files={"model.xlsx": (LOSS, "#,##0;(#,##0)")}, head=["EUR k", "2025", "2026"], rows=LOSS_ROWS, title="Key figures, EUR k",
                               bad=dict(rows=_but(LOSS_ROWS, Net_result={2: "1,250"})), shown="1,250", should="1,250"),
    "about": dict(files={"accounts.csv": CSV, "survey.md": "Survey, May 2026\n38.7% of buyers would pay more for next-day delivery.\n"}, rows=ROWS,
                  say=_say("**Demand:** about 40% of buyers would pay more for next-day delivery, first in the north and then on the coast"),
                  bad=dict(say=_say("**Demand:** about 60% of buyers would pay more for next-day delivery, first in the north and then on the coast")),
                  shown="60%", should="38.7%"),
    "a_range": dict(files={"accounts.csv": CSV, "notes.md": "Notes\nCustomer churn is 10-15% a year.\n"}, rows=ROWS,
                    say=_say("**Demand:** customer churn is 10-15% a year, lower in the north than along the coast, where contracts are short"),
                    bad=dict(say=_say("**Demand:** customer churn is 10-25% a year, lower in the north than along the coast, where contracts are short")),
                    shown="25%", should="15%"),
    "swapped_rows": dict(files={"accounts.csv": CSV}, rows=ROWS,
                         bad=dict(rows=_but(ROWS, EBITDA={2: "2.8"}, Net_debt={2: "1.6"})), shown="2.8", should="1.63"),
    "wrong_year": dict(files={"accounts.csv": CSV}, rows=ROWS,
                       bad=dict(rows=_but(ROWS, Revenue={1: "8.9"})), shown="8.9", should="7.62"),
    "one_number_two_meanings": dict(files={"accounts.csv": CSV, "staff.md": "Staff\nStaff turnover was 12% in 2026.\nThe price increase was 4% in 2026.\n"}, rows=ROWS,
                                    say=_say("**Demand:** staff turnover was 12% in 2026 and the price increase was 4%, so service held up along the coast"),
                                    bad=dict(say=_say("**Demand:** staff turnover was 12% in 2026 and the price increase was 12%, so service held up along the coast")),
                                    shown="12%", should="4%"),
    "decimal_commas_in_french": dict(files={"comptes.csv": FR}, head=["M EUR", "2025", "2026"], rows=FR_ROWS, title="Chiffres clés, M EUR",
                                     bad=dict(rows=_but(FR_ROWS, Dette_nette={2: "8,1"})), shown="8,1", should="1,8"),
    "arabic_digits": dict(files={"accounts.csv": AR}, head=["مليون يورو", "٢٠٢٥", "٢٠٢٦"], rows=AR_ROWS, title="الأرقام الرئيسية، مليون يورو", rtl=True, say=AR_WORDS,
                          page="ارتفعت الإيرادات", bad=dict(rows=[*AR_ROWS[:1], ["الربح التشغيلي", "١٫٢", "٦٫١"], *AR_ROWS[2:]]), shown="٦٫١", should="1.6"),
    "lakh_as_millions": dict(files={"books.csv": LAKH}, head=["Rs m", "2025", "2026"], rows=LAKH_ROWS, title="Key figures, Rs m",
                             bad=dict(rows=_but(LAKH_ROWS, Revenue={2: "52"})), shown="52", should="52"),
    "axis_above_zero_and_a_limit": dict(
        files={"service.csv": "Orders on time (%),2023,2024,2025,2026\nOn time,95.1,96.4,97.2,97.9\nTarget,97,97,97,97\n"},
        line=(["2023", "2024", "2025", "2026"], {"On time": [95.1, 96.4, 97.2, 97.9], "Target": [97] * 4}, "Orders on time, %"),
        bad=dict(line=(["2023", "2024", "2025", "2026"], {"On time": [95.1, 94.6, 97.2, 97.9], "Target": [97] * 4}, "Orders on time, %")), shown="94.6", should="96.4"),
    "bars_by_region": dict(files={"regions.csv": "Region,Sales (EUR m)\nNorth,4.0\nSouth,4.9\nWest,1.1\n"},
                           bars=(["North", "South", "West"], {"Sales": [4.0, 4.9, 1.1]}, "Sales, EUR m"),
                           bad=dict(bars=(["North", "South", "West"], {"Sales": [4.0, 4.9, 1.7]}, "Sales, EUR m")), shown="1.7", should="1.1"),
    # ---- right only: here nothing proves a figure wrong, whatever it is
    "nearly_the_same_name": dict(files={"accounts.csv": CSV, "web.md": "Web\nOnline sales grew 12%.\nOnline sales excluding returns grew 9%.\n"}, rows=ROWS,
                                 say=_say("**Demand:** online sales grew 12%, and online sales excluding returns grew 9%, first in the north")),
    "restated_year": dict(files={"accounts.csv": CSV, "restated.csv": CSV.replace("7.62", "7.41")}, rows=ROWS),
    "two_sources_disagree": dict(files={"facts.md": "Gross margin was 29% in 2026.\n", "board.md": "Gross margin was 31% in 2026.\n", "accounts.csv": CSV}, rows=ROWS,
                                 say=_say("**Demand:** gross margin was 31% in 2026, as orders came back first in the north and then along the coast")),
    "names_and_dates_are_no_figures": dict(files={"accounts.csv": CSV}, rows=ROWS,
                                           say=_say("**Demand:** ISO 27001 was renewed on 14 March 2026; call +44 20 7946 0958 or see page 12 for the north")),
    "arabic_deck_from_an_english_source": dict(files={"accounts.csv": CSV}, head=["مليون يورو", "2025", "2026"], rtl=True, say=AR_WORDS, page="ارتفعت الإيرادات",
                                               rows=[[a[0], *r[1:]] for a, r in zip(AR_ROWS, ROWS)], title="الأرقام الرئيسية، مليون يورو"),
    "the_person_said_it_in_the_chat": dict(files={"accounts.csv": CSV}, chat="We run 45 shops and want 60 by 2028.", rows=ROWS,
                                           say=_say("**Demand:** 45 shops today and 60 by 2028, first in the north and then along the coast")),
}
WRONG = [k for k, c in CASES.items() if "bad" in c]


def write_files(folder, files):
    for name, body in files.items():
        if isinstance(body, tuple):
            book(Path(folder) / name, *body)
        else:
            (Path(folder) / name).write_text(body, encoding="utf-8")


def deck_of(name, folder, wrong=False, words=None):
    """The deck of a case, not saved yet; its sources are written into the folder, which must be the current one. The wrong one has no
    bullets unless words=True: free words beside a figure may say why it differs, and then it is "not traced"."""
    case = {**CASES[name], **(CASES[name].get("bad", {}) if wrong else {})}
    write_files(folder, case["files"])
    d = Deck(rtl=case.get("rtl", False))
    d.given(*case["files"], text=case.get("chat", ""))
    p = d.page(case.get("page", "The year held up"), source="Management accounts")
    a, b = p.body.cols(1, 1)
    for kind in ("line", "bars"):
        if kind in case:
            names, series, title = case[kind]
            getattr(p, kind)(a, names, series, title=title)
    if "rows" in case:
        p.table(a, [case.get("head", HEAD), *case["rows"]], title=case.get("title", "Key figures, EUR m"))
    if words or not wrong:
        p.bullets(b, *case.get("say", WORDS), head="" if case.get("rtl") else "What moved")
    return d


def saved(d, path):
    """(the faults, what save() printed)."""
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        faults = list(d.save(path))
    return faults, said.getvalue()


def all_traced(said):
    """How many figures save() says it traced, when it says that this is all of them; else 0."""
    m = re.search(r"^(\d+) figures traced", said, re.M)
    return int(m[1]) if m else 0


TWO_VALUES = re.compile(r"has .+ for .+; .*\d")


def two_values(faults):
    """The remarks of save() on a figure that has another value in a source: "has 8.8 for Revenue, 2026; accounts.csv, line 2 has 8.94"."""
    return [w for _, w in faults if TWO_VALUES.match(w)]


def points_at(faults, *words, slide=None):
    """The faults that hold every one of the words, on that slide. 8940 and 8,940 are one word."""
    def flat(text):
        return re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text)
    return [w for n, w in faults if all(flat(x) in flat(w) for x in words) and slide in (None, n)]
