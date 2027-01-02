"""A workbook and the report that arrives for it, pair by pair: what must be said, what must not be said, and which cells may be written.

Each pair stands with its years oldest first and newest first, alone on its sheet and above a balance sheet. Whatever a pair says, three things hold for
all of them: a typed figure is replaced only where the pair says so, a printed figure goes only under its own year, and no figure is told under a
year that isn't its own. Every repair of the door (engines.sheets.new_report) is run against the whole table: no row may get worse. The company is invented."""
import datetime as dt
import re
from dataclasses import dataclass, field

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.utils import get_column_letter as L

import report_pages as P
from engines.forge.common import find_soffice
from engines.sheets import graph as G, new_report as N, words as W

pytestmark = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")

PL = [("Revenue", 42000, 39000), ("Cost of sales", -25200, -23600), ("Gross profit", 16800, 15400), ("Selling expenses", -5320, -5000), ("Administrative expenses", -2350, -2400),
      ("Impairment of goodwill", -600, 0), ("Operating profit", 8530, 8000), ("Finance costs", -1480, -1500), ("Profit before tax", 7050, 6500), ("Income tax", -1721, -1600),
      ("Profit for the year", 5329, 4900)]
SAME = [(a, *v) for a, *v in P.change(PL, **{"Administrative expenses": (-2950, -2400)}) if a != "Impairment of goodwill"]         # the same totals, and no new line
STOPPED = [*[r for r in P.change(SAME, **{"Administrative expenses": (-2350, -2400), "Operating profit": (9130, 8000), "Profit before tax": (7650, 6500)}) if r[0] != "Profit for the year"],
           ("Profit for the year from continuing operations", 5929, 4900), ("Loss from discontinued operations", -900, 0), ("Profit for the year", 5029, 4900)]
NO_DEBT = [*SAME[:3], ("Selling expenses", -5320, -5000), ("Administrative expenses", -2950, -2400), ("Operating profit", 8530, 8000), ("Finance costs", -1480, 0), ("Profit before tax", 7050, 8000)]
BS = [("Property, plant and equipment", 6000, 5600), ("Inventories", 1500, 1400), ("Trade receivables", 1800, 1700), ("Cash and cash equivalents", 700, 500), ("Total assets", 10000, 9200),
      ("Share capital", 3000, 3000), ("Retained earnings", 3400, 2800), ("Total equity", 6400, 5800), ("Borrowings", 2000, 2000), ("Trade payables", 1600, 1400),
      ("Total liabilities", 3600, 3400), ("Total equity and liabilities", 10000, 9200)]
SALE = [*BS[:4], ("Assets held for sale", 400, 0), ("Total assets", 10400, 9200), *P.change(BS[5:], **{"Retained earnings": (3800, 2800), "Total equity": (6800, 5800), "Total equity and liabilities": (10400, 9200)})]

Y3, BEHIND = (2023, 2024, 2025), (2022, 2023, 2024)
COMMON, PRINTED = ("EBIT", "PBT", "Net income"), ("Operating profit", "Profit before tax", "Profit for the year")
BRACKETS, LOSS = ("Operating profit (EBIT)", "Profit before tax (PBT)", "Net income"), ("Operating profit/(loss)", "Profit/(loss) before tax", "Profit/(loss) for the year")
ADJUSTED, OWN = ("Adjusted EBIT", "Adjusted PBT", "Adjusted net income"), ("Trading profit", "B", "C")
KNOWN = {"common": COMMON, "printed": PRINTED, "brackets": BRACKETS, "loss": LOSS, "loss in brackets": ("Operating profit (loss)", "Profit (loss) before tax", "Profit (loss) for the year")}
TOP = [("Revenue", 36000, 39000), ("Cost of sales", -22000, -23600), ("Gross profit", "=[Revenue]+[Cost of sales]"), ("Selling expenses", -4700, -5000), ("Administrative expenses", -2300, -2400)]
COSTS = "[Gross profit]:[Administrative expenses]"


def _down(names, form="=SUM({})"):
    a, b, c = names
    sums = (COSTS, f"[{a}]:[Finance costs]", f"[{b}]:[Income tax]")
    first, second, third = (form.format(s) for s in sums)
    return [*TOP, (a, first), ("Finance costs", -1400, -1500), (b, second), ("Income tax", -1400, -1600), (c, third)]


SHEET = [("Property, plant and equipment", 5200, 5600), ("Inventories", 1300, 1400), ("Trade receivables", 1500, 1700), ("Cash and cash equivalents", 400, 500),
         ("Total assets", "=SUM([Property, plant and equipment]:[Cash and cash equivalents])")]


@dataclass
class Table:
    rows: list
    years: tuple = Y3
    first: str | None = "Income statement"
    over: tuple = ()                      # rows between the title and the years
    gap: bool = True                      # an empty row above it
    heads: tuple | None = None            # what stands over the columns, where it isn't the plain years


@dataclass
class Pair:
    tables: list
    pl: list = field(default_factory=lambda: SAME)
    bs: list = field(default_factory=lambda: BS)
    must: tuple = ()
    never: tuple = ()
    replaced: dict = field(default_factory=dict)          # {(line, year): the printed figure} of typed ones that may be replaced
    full: bool = True                                      # every empty cell with a printed figure has to be filled; else silence is right, too
    given: dict | None = None
    alone: bool = False                                    # holds its second table already
    told: bool = True                                      # every figure is told under its own year or under none


ENDS = lambda *ys: tuple(dt.date(y, 12, 31) for y in ys)
ASK = ("may be the years",)
QUIET = ("works out to", "none of the lines", "No printed total", "Should", "in common", "restated")
NEW = ("none of the lines: Impairment of goodwill",)


def _off(names, *pairs):
    return tuple(f"{re.escape(n)} 2025 works out to {a} .*{b} is printed" for n, (a, b) in zip(names, pairs))


def _if(names):
    return _down(names, "=IF([Revenue]=0,0,SUM({}))")


PAIRS = {}
for key, ns in KNOWN.items():
    PAIRS[f"a new line, totals {key}"] = Pair([Table(_down(ns))], PL, must=(*NEW, *_off(ns, ("9,130", "8,530"), ("7,650", "7,050"), ("5,929", "5,329"))))
    PAIRS[f"a new line, totals {key} by IF"] = Pair([Table(_if(ns))], PL, must=(*NEW, *_off(ns, ("9,130", "8,530"), ("7,650", "7,050"), ("5,929", "5,329"))))
    PAIRS[f"all agrees, totals {key}"] = Pair([Table(_down(ns))], never=QUIET)
    PAIRS[f"discontinued operations, totals {key}"] = Pair([Table(_down(ns))], STOPPED, must=("none of the lines: Loss from discontinued operations", *_off(ns[2:], ("5,929", "5,029"))), never=tuple(f"{re.escape(n)} 2025 works" for n in ns[:2]))
    PAIRS[f"ends before tax, a first finance cost, totals {key}"] = Pair([Table([*TOP, (ns[0], f"=SUM({COSTS})"), (ns[1], f"=[{ns[0]}]")])], NO_DEBT, must=("none of the lines: Finance costs", *_off(ns[1:2], ("8,530", "7,050"))))
    PAIRS[f"without debt so far, its interest has a row, totals {key}"] = Pair([Table([*TOP, (ns[0], f"=SUM({COSTS})"), ("Finance costs", -200, 0), (ns[1], f"=[{ns[0]}]+[Finance costs]")])], NO_DEBT, never=("works out to", "none of the lines"))
for key, ns in {"adjusted": ADJUSTED, "their own": OWN}.items():
    PAIRS[f"a new line, totals {key}"] = Pair([Table(_down(ns))], PL, must=NEW, never=("works out to",))
    PAIRS[f"a new line, totals {key} by IF"] = Pair([Table(_if(ns))], PL, must=(*NEW, f"No printed total could be found.*{'.*'.join(ns)}"), never=("works out to",))
    PAIRS[f"all agrees, totals {key}"] = Pair([Table(_down(ns))], never=QUIET)
    PAIRS[f"all agrees, totals {key} by IF"] = Pair([Table(_if(ns))], never=QUIET)
for name in ("Adjusted EBIT", "Operating result", "EBITDA", "EBIT (adjusted)", "Trading profit"):
    for how, f in {"sum": f"=SUM({COSTS})", "ROUND": f"=ROUND(SUM({COSTS}),0)", "times 1": "=([Gross profit]+[Selling expenses]+[Administrative expenses])*1"}.items():
        PAIRS[f"ends at {name} by {how}, a new line"] = Pair([Table([*TOP, (name, f)])], PL, must=NEW)
        PAIRS[f"ends at {name} by {how}, all agrees"] = Pair([Table([*TOP, (name, f)])], never=QUIET)
PAIRS |= {
    "no total after the gross profit, a new line": Pair([Table(TOP)], PL, must=NEW),
    "no total after the gross profit, all agrees": Pair([Table(TOP)], never=QUIET),
    "ends at the gross profit": Pair([Table(TOP[:3])], PL, never=QUIET),
    "before the impairment, and after it": Pair([Table([*TOP, ("EBIT before impairment", f"=SUM({COSTS})"), ("Impairment of goodwill", 0, 0), ("Operating profit", "=[EBIT before impairment]+[Impairment of goodwill]")])], PL, never=QUIET),
    "adjusted in brackets, and as printed": Pair([Table([*TOP, ("EBIT (adjusted)", f"=SUM({COSTS})"), ("Impairment of goodwill", 0, 0), ("Operating profit", "=[EBIT (adjusted)]+[Impairment of goodwill]")])], PL, never=QUIET),
    "continuing operations, and the whole": Pair([Table([*_down(("EBIT", "PBT", "Profit for the year from continuing operations")), ("Loss from discontinued operations", 0, 0),
                                                         ("Net income", "=[Profit for the year from continuing operations]+[Loss from discontinued operations]")])], STOPPED, never=QUIET),
    "earnings a share": Pair([Table(_down(COMMON))], [*SAME, ("Earnings per share", 1.25, 1.1)], never=QUIET),
    "owners and minorities": Pair([Table(_down(COMMON))], [*SAME, ("Profit attributable to owners", 5000, 4700), ("Non-controlling interests", 329, 200)], never=QUIET),
    "margins and growth": Pair([Table([*_down(COMMON), ("EBIT margin", "=[EBIT]/[Revenue]"), ("Cost ratio", "=-[Cost of sales]/[Revenue]"), ("Tax rate", "=-[Income tax]/[PBT]")])], never=QUIET),
    "two printed lines in one of theirs": Pair([Table(_down(COMMON))], PL, never=QUIET, given={"Administrative expenses": ["Administrative expenses", "Impairment of goodwill"]}, full=False),
    "a contribution that nothing prints": Pair([Table([*_down(COMMON), ("Contribution", "=[Revenue]+[Selling expenses]")])], must=("No printed total could be found.*Contribution",), never=("works out to", "none of the lines")),
    "a line under another name": Pair([Table([("Distribution costs", *r[1:]) if r[0] == "Selling expenses" else (r[0], *(str(v).replace("[Selling expenses]", "[Distribution costs]") if isinstance(v, str) else v for v in r[1:])) for r in _down(COMMON)])],
                                      must=("Distribution costs 2025 stays empty", "Selling expenses", *_off(COMMON[2:], ("10,649", "5,329")))),
    "a right result of last year moves": Pair([Table([*_down(COMMON)[:4], ("Administrative expenses", -2300, -2565), ("Other income", 0, 165), *[(a, *(str(v).replace("[Administrative expenses]", "[Other income]") if isinstance(v, str) else v for v in vs)) for a, *vs in _down(COMMON)[5:]]])],
                                              must=("Net income 2024 works out to 5,065 .*4,900 is printed.*was the printed figure before",), replaced={("Administrative expenses", 2024): -2400}),
    "restated, and a new line": Pair([Table(_down(COMMON))], P.change(PL, **{"Administrative expenses": (-2350, -2300), "Operating profit": (8530, 8100), "Profit before tax": (7050, 6600), "Profit for the year": (5329, 5000)}),
                                     must=(*NEW, "restated"), replaced={("Administrative expenses", 2024): -2300}),
    "restated alone": Pair([Table(_down(COMMON))], P.change(SAME, **{"Revenue": (42000, 39500), "Gross profit": (16800, 15900), "Operating profit": (8530, 8500), "Profit before tax": (7050, 7000), "Profit for the year": (5329, 5400)}),
                           must=("1 figure is restated: Revenue 2024",), never=("works out to", "none of the lines"), replaced={("Revenue", 2024): 39500}),
    "assets held for sale": Pair([Table(_down(COMMON)), Table([*SHEET[:4], ("Balance sheet total", SHEET[4][1])], first="Balance sheet")], bs=SALE, must=("none of the lines: Assets held for sale",), alone=True),
    "assets and liabilities in one line": Pair([Table(_down(COMMON)), Table([*SHEET[:4], ("Deferred tax assets/(liabilities)", -200, -150), ("Balance sheet total", "=SUM([Property, plant and equipment]:[Deferred tax assets/(liabilities)])")], first="Balance sheet")],
                                               bs=[*BS[:4], ("Deferred tax assets", 90, 80), ("Total assets", 10090, 9280), *BS[5:-1], ("Total equity and liabilities", 10090, 9280)], must=("Deferred tax assets/",), alone=True),
    "a balance sheet under its own total": Pair([Table(_down(COMMON)), Table([*SHEET[:4], ("Balance sheet total", SHEET[4][1])], first="Balance sheet")], never=QUIET, alone=True),
}
# what stands over or before the years
for key, over in {"Audited over each year": ((None, "Audited", "Audited", "Audited"),), "the unit over each year": ((None, *["EUR thousand"] * 3),), "the unit in the corner": (("EUR thousand",),), "the unit over the first year": ((None, "EUR thousand"),),
                  "a title over the years": (("Consolidated income statement",),), "Actual, Actual, Actual": ((None, "Actual", "Actual", "Actual"),)}.items():
    for first in ("Line", None, "EUR thousand", "Income statement"):
        PAIRS[f"{key}, before them {first}"] = Pair([Table(_down(COMMON), first=first, over=over)], never=QUIET)
# a second table with years of its own: nothing of it goes under the years of the first
OLD = [("Inventories", 4800, 5000, 5480), ("Trade receivables", 1900, 2000, 2100), ("Cash and cash equivalents", 2200, 2400, 2960)]
PRINT = P.change(BS, **{"Inventories": (5900, 5480), "Trade receivables": (2300, 2100), "Cash and cash equivalents": (3100, 2960)})
for first in ("Balance sheet", "Earlier years", "Income statement", None, "EUR thousand", "Net income"):
    for gap in (True, False):
        where = f"headed {first}{'' if gap else ', no empty row'}"
        PAIRS[f"a second table a year behind, {where}"] = Pair([Table(_down(COMMON)), Table(OLD, (2022, 2023, 2024), first, gap=gap)], bs=PRINT, never=("works out to", "restated"), full=False, alone=True)
        PAIRS[f"a second table of old years, {where}"] = Pair([Table(_down(COMMON)), Table(OLD, (2019, 2020, 2021), first, gap=gap)], bs=PRINT, never=("works out to", "restated"), full=False, alone=True)
        PAIRS[f"a second table of fewer years, {where}"] = Pair([Table(_down(COMMON)), Table([(a, *v[1:]) for a, *v in OLD], (2023, 2024), first, gap=gap)], bs=PRINT, never=("works out to", "restated"), full=False, alone=True)
        PAIRS[f"a second table a year behind with one restated, {where}"] = Pair([Table(_down(COMMON)), Table(OLD, (2022, 2023, 2024), first, gap=gap)], bs=P.change(PRINT, Inventories=(5900, 5400)), never=("works out to",),
                                                                                 replaced={("Inventories", 2024): 5400}, full=False, alone=True)
PAIRS["a second table with its title in a row of its own"] = Pair([Table(_down(COMMON)), Table(OLD, (2022, 2023, 2024), None, over=(("Balance sheet",),))], bs=PRINT, never=("works out to", "restated"), full=False, alone=True)
# empty templates, and a history above a forecast
EMPTY = [(a, v[0] if isinstance(v[0], str) else None) for a, *v in _down(COMMON)]
for years in (Y3, (2022, 2023, 2024), (2024, 2025)):
    for first in ("Balance sheet", "Income statement", None):
        for gap in (True, False):
            PAIRS[f"an empty template, its second table {years[0]} to {years[-1]} headed {first}{'' if gap else ', no empty row'}"] = Pair([Table(EMPTY), Table([(a, None) for a, *_ in OLD], years, first, gap=gap)], never=("works out to",), full=years == Y3, alone=True,
                                                                                                                                                              must=ASK if years == BEHIND and first == "Balance sheet" else ())
# a second table whose years are told otherwise, or can't be told (a fresh pair of eyes, 2 Jan 2027)
ODD = ("one year alone", "one date alone", "years in no order", "years far apart", "years with captions below")       # the trace takes these for a line, as it always did; nothing is written by it
for key, (years, heads, sure) in {
        "dates": (BEHIND, ENDS(*BEHIND), True), "dates of the same years": (Y3, ENDS(*Y3), True), "FY": (BEHIND, ("FY2022", "FY2023", "FY2024"), True), "the years above less one": (BEHIND, ("={a}3-1",) * 3, True),
        "one year alone": ((2024,), None, False), "one date alone": ((2024,), ENDS(2024), False), "years in no order": ((2024, 2022, 2023), None, False), "years far apart": ((2010, 2024), None, False),
        "years with captions below": ((2021, 2022, 2024), ("2021A", "2022A", "2024A"), False)}.items():
    for first in ("Balance sheet", None):
        for gap in (True, False):
            where = f"{key}, headed {first}{'' if gap else ', no empty row'}"
            rows = [(a, *(dict(zip(BEHIND, v)).get(y, v[0]) if y != 2025 else None for y in years)) for a, *v in OLD]
            PAIRS[f"a second table of {where}"] = Pair([Table(_down(COMMON)), Table(rows, years, first, gap=gap, heads=heads)], bs=PRINT, never=("works out to", "restated"), full=sure, alone=True, told=key not in ODD)
            PAIRS[f"an empty template, its second table of {where}"] = Pair([Table(EMPTY), Table([(a, None) for a, *_ in OLD], years, first, gap=gap, heads=heads)], bs=PRINT, never=("works out to",), full=sure, alone=True, told=key not in ODD)
PAIRS["the years of the first table by formula"] = Pair([Table(_down(COMMON), heads=(2023, "={z}3+1", "={z}3+1"))], never=QUIET)
for words in (("31 December",) * 3, ("Year ended 31 December",) * 3, ("Dec",) * 3):
    PAIRS[f"{words[0]} over each year"] = Pair([Table(_down(COMMON), over=((None, *words),))], never=QUIET)
    PAIRS[f"{words[0]} over each year of the second table"] = Pair([Table(_down(COMMON)), Table(SHEET, first="Balance sheet", over=((None, *words),))], never=QUIET, alone=True)
PAIRS["Actual, Restated, As reported over the years"] = Pair([Table(_down(COMMON), over=((None, "Actual", "Restated", "As reported"),))], never=("works out to",), full=False)
# a count in an empty template, and one with a year missing: no figure goes under another year, and it is asked
for count in ((2024, 2025, 2026), (2026, 2025, 2024), (2022, 2023, 2024), (2023, 2024, None)):
    for at in (1, 2):
        for form, rows in (("an empty template", EMPTY), ("a workbook", _down(COMMON))):
            PAIRS[f"{form} with {count} stores in row {at + 1}"] = Pair([Table([*rows[:at], ("Stores", *count), *rows[at:]])], never=("restated",), must=ASK if form != "a workbook" else (), full=False, told=form == "a workbook")
# what the totals are called in the print
LOST = [("Revenue", 20000, 39000), ("Cost of sales", -25200, -44600), ("Gross loss", -5200, -5600), ("Selling expenses", -5320, -5000), ("Administrative expenses", -2350, -2400), ("Impairment of goodwill", -600, 0),
        ("Operating loss", -13470, -13000), ("Finance costs", -1480, -1500), ("Loss before tax", -14950, -14500), ("Income tax", -100, -100), ("Loss for the year", -15050, -14600)]
PAIRS["losses in the print, a new line"] = Pair([Table([(a, *({"Cost of sales": (-22000, -44600), "Income tax": (-90, -100)}.get(a, v))) for a, *v in _down(COMMON)])], LOST,
                                               must=(*NEW, *_off(COMMON, ("-12,870", "-13,470"), ("-14,350", "-14,950"), ("-14,450", "-15,050"))))
for name in ("Results from operating activities", "Trading profit"):
    PAIRS[f"a new line, {name} in the print"] = Pair([Table(_down(COMMON))], [(name if a == "Operating profit" else a, *v) for a, *v in PL], must=NEW)
    PAIRS[f"all agrees, {name} in the print"] = Pair([Table(_down(COMMON))], [(name if a == "Operating profit" else a, *v) for a, *v in SAME], never=QUIET)
PAIRS["the profit from continuing operations all along"] = Pair([Table(_down(COMMON))], [*[r for r in STOPPED if "discontinued" not in r[0] and r[0] != "Profit for the year"], ("Loss from discontinued operations", -900, -300), ("Profit for the year", 5029, 4600)],
                                                                never=("works out to", "No printed total"))
PAIRS["a history and a forecast"] = Pair([Table([("Inventories", 1100, 1200, 1300)], (2021, 2022, 2023), "History"), Table([("Inventories", 1400, None, 1700)], (2024, 2025, 2026), "Forecast")], never=("works out to", "restated"), full=False, alone=True)
# a count that looks like a year is no heading: what stands below it keeps its year, or is left alone
for count in ((2010, 2011, 2012), (2024, 2025, 2026), (2026, 2025, 2024), (2012, 2011, 2010)):
    for at in (0, 2, 5):
        rows = _down(COMMON)
        rows[at:at] = [("Employees", *count)]
        for gap in (False, True):
            PAIRS[f"{count[0]} to {count[-1]} employees in row {at + 1}{' after an empty row' * gap}"] = Pair([Table([*rows[:at], *([None] if gap else []), *rows[at:]])], never=("restated",), full=False,
                                                                                                                             told=not gap)       # after an empty row it looks like "Forecast | 2024 | 2025 | 2026": the trace takes it for one, and nothing is written by it


def _book(path, tables, newest):
    """The workbook, and {(line, year): cell} of its figures."""
    wb = Workbook()
    ws = wb.active
    ws.title, at, r = "P&L", {}, 1
    ws.cell(1, 1, "Group accounts"), ws.cell(2, 1, "EUR thousand")
    r = 3
    for n, t in enumerate(tables):
        r += bool(n and t.gap)
        years = t.years[::-1] if newest else t.years
        for row in t.over:
            for c, v in enumerate((row[0], *row[:0:-1]) if newest and len(row) == 4 else row[:len(years) + 1], 1):
                ws.cell(r, c, v)
            r += 1
        ws.cell(r, 1, t.first)
        for c, y in enumerate((t.heads[::-1] if newest else t.heads) if t.heads else years, 2):
            x = ws.cell(r, c, y.format(a=L(c), z=L(c + 1 if newest else c - 1)) if isinstance(y, str) else y)
            if isinstance(y, dt.date):
                x.number_format = "dd.mm.yyyy"
        r += 1
        here = {row[0]: r + k for k, row in enumerate(t.rows) if row}
        for row in t.rows:
            if row:
                ws.cell(r, 1, row[0])
                for c, y in enumerate(years, 2):
                    col, vs = L(c), row[1:]
                    v = re.sub(r"\[([^\]]+)\]", lambda m: f"{col}{here[m[1]]}", vs[0]) if isinstance(vs[0], str) else dict(zip(t.years, vs)).get(y)
                    if v is not None:
                        ws.cell(r, c, v)
                    at[row[0], y] = f"{col}{r}"
            r += 1
    wb.save(path)
    return at


def _wrong(p: Pair, newest, two, tmp_path) -> list:
    """What is not as it should be."""
    tables = [*p.tables, Table(SHEET, first="Balance sheet")] if two and not p.alone else p.tables
    src, out = tmp_path / "m.xlsx", tmp_path / "o.xlsx"
    at = _book(src, tables, newest)
    fin = P.report("AR 2025.pdf", (2025, 2024), p.pl, p.bs, units="(EUR thousand)")
    bad = []
    try:
        got = N.bring_in([fin], str(src), str(out), p.given)
    except ValueError as e:
        got = {"xlsx": "", "notes": [str(e)]}
    said = " ".join(got["notes"])
    was = load_workbook(src)["P&L"]
    now = load_workbook(got["xlsx"])["P&L"] if got["xlsx"] else was
    printed = {(a, y): v for a, *vs in [*p.pl, *p.bs] for y, v in zip((2025, 2024), vs)}
    sheets = load_workbook(got["xlsx"]) if got["xlsx"] else None
    for (line, y), cell in at.items():
        a, z = was[cell].value, now[cell].value
        if a is None and (m := re.fullmatch(r"='As printed'!([A-Z]+\d+)", str(z))):
            z = sheets["As printed"][m[1]].value
        if a != z and a is not None and p.replaced.get((line, y)) != z:
            bad.append(f"WRITTEN OVER: {line} {y} from {a} to {z}")
        if a != z and a is None and printed.get((line, y)) != z and p.given is None:
            bad.append(f"WRONG FILL: {line} {y} {z}")
        if line.startswith("Deferred tax assets/") and a != z:
            bad.append(f"ANOTHER LINE: {line} {y} {z}")
        if a is None and z is None and p.full and (line, y) in printed:
            bad.append(f"left empty: {line} {y}")
    b = G.Book(load_workbook(src))
    for (line, y), cell in at.items():
        x = b.cells.get(("P&L", was[cell].row, was[cell].column))
        h = b.header("P&L", x.r, x.c) if x is not None else None
        of = {"Y": lambda n: n, "M": lambda n: (n - 1) // 12, "D": lambda n: dt.date.fromordinal(n).year}
        if p.told and h is not None and h.period and of.get(h.period[0], lambda n: 0)(h.period[1]) != y:
            bad.append(f"WRONG YEAR: {line} {y} is told as {h.text}")
    bad += [f"not said: {m}" for m in p.must if not re.search(m, said)] + [f"said: {m}" for m in p.never if re.search(m, said)]
    return bad and [*bad, said]


@pytest.mark.parametrize("two", [False, True], ids=["one table", "two tables"])
@pytest.mark.parametrize("newest", [False, True], ids=["oldest first", "newest first"])
@pytest.mark.parametrize("name", list(PAIRS))
def test_pair(name, newest, two, tmp_path):
    if two and PAIRS[name].alone:
        pytest.skip("has its second table")
    assert not (bad := _wrong(PAIRS[name], newest, two, tmp_path)), "\n".join(bad)
