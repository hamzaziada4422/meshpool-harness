"""Financial statements read from a scanned or picture PDF, as a spread: statements by year, each number with where it
came from and whether it is sure, mapped onto the standard lines a DCF needs (revenue, EBITDA pieces, D&A, capex,
working capital, cash, debt, shares).

    fin = read_financials("annual_report.pdf")           # Financials
    fin.value("revenue", 2024), fin.cell("revenue", 2024).source     # "scanned p.54, model and local OCR agree"
    fin.reply_note()                                       # "2 numbers were hard to read; they are highlighted in yellow, please check them against page 4."
    res = build_dcf(fin, "out/dcf.xlsx")                   # Historicals (blue inputs, comments with source and flags),
                                                           # Inputs, DCF, Checks; res["unsure"] lists doubtful cells

Nothing is guessed: an unsure cell keeps the most likely reading as a flagged input (yellow, with both readings in its
comment) and is listed for the user. Values stay in the units the statements use (thousands, millions); the DCF converts
to millions of the reporting currency.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from meshpool_harness import numnorm as N
from engines.sheets import statement_checks as SC

# standard line key -> (label, statement, wanted sign handling)
LINES = [
    ("revenue", "Revenue", "pl"), ("cogs", "Cost of sales", "pl"), ("gross_profit", "Gross profit", "pl"),
    ("operating_income", "Operating profit", "pl"), ("interest_expense", "Finance costs", "pl"),
    ("pretax_income", "Profit before tax", "pl"), ("income_tax", "Income tax and zakat", "pl"),
    ("net_income", "Profit for the year", "pl"), ("eps", "Earnings per share", "pl"), ("shares", "Weighted average shares", "pl"),
    ("cash", "Cash and cash equivalents", "bs"), ("receivables", "Trade receivables", "bs"), ("inventory", "Inventories", "bs"),
    ("total_current_assets", "Total current assets", "bs"), ("ppe", "Property, plant and equipment", "bs"),
    ("total_assets", "Total assets", "bs"), ("payables", "Trade payables", "bs"),
    ("short_debt", "Short-term borrowings", "bs"), ("total_current_liabilities", "Total current liabilities", "bs"),
    ("long_debt", "Long-term borrowings", "bs"), ("total_liabilities", "Total liabilities", "bs"),
    ("total_equity", "Total equity", "bs"), ("total_liab_equity", "Total liabilities and equity", "bs"),
    ("da", "Depreciation and amortisation", "cf"), ("cfo", "Cash from operating activities", "cf"),
    ("capex", "Capital expenditure", "cf"), ("cfi", "Cash from investing activities", "cf"),
    ("dividends", "Dividends paid", "cf"), ("cff", "Cash from financing activities", "cf"),
    ("net_change_cash", "Net change in cash", "cf"),
    ("cash_begin", "Cash at beginning of year", "cf"), ("cash_end", "Cash at end of year", "cf"),
    ("sga", "Selling, general and administrative expenses", "pl"), ("other_income", "Other income", "pl"),
    ("finance_income", "Finance income", "pl"), ("fx_differences", "Foreign exchange differences", "pl"),
    ("associates_income", "Share of profit of associates", "pl"),
    ("rou_da", "Depreciation of right-of-use assets", "cf"), ("disposal_gains", "Gains on disposals", "pl"),
    ("total_noncurrent_assets", "Total non-current assets", "bs"), ("intangibles", "Intangible assets and goodwill", "bs"),
    ("total_noncurrent_liabilities", "Total non-current liabilities", "bs"), ("lease_liab", "Lease liabilities", "bs"),
    ("employee_benefits", "Employee end-of-service benefits", "bs"),
    ("nci", "Non-controlling interests", "bs"), ("associates", "Investments in associates and joint ventures", "bs"),
    ("fin_investments", "Other financial investments", "bs"),
    ("share_capital", "Share capital", "bs"), ("retained_earnings", "Retained earnings", "bs"), ("reserves", "Reserves", "bs"),
]
LINE = {k: (lab, st) for k, lab, st in LINES}
# EBITDA from the statements. With an operating profit line: operating profit + D&A. Many Egyptian income statements
# have none: then pre-tax profit, plus finance costs, less finance income, less other income, exchange differences
# and the share of associates' profit (none of them operating) as far as they were read, plus D&A. The label says what
# was taken out and what could not be.
NONOP = (("finance_income", "finance income", True), ("disposal_gains", "gains on disposals", False),
         ("other_income", "other income", False),
         ("fx_differences", "exchange differences", False), ("associates_income", "share of associates' profit", False))


def ebitda_route(have) -> tuple | None:
    """(label, expr) for the lines in have, or None. Signed lines (other income, exchange differences, associates) are
    taken out as reported, gains positive; finance income and costs by size."""
    have = set(have)
    rou = "+ABS({rou_da})" if "rou_da" in have else ""          # IFRS 16: right-of-use depreciation is D&A too
    if {"operating_income", "da"} <= have:
        return ("EBITDA (operating profit + depreciation and amortisation" + (", right-of-use included" if rou else "")
                + ")"), "={operating_income}+ABS({da})" + rou
    if not {"pretax_income", "da"} <= have:
        return None
    expr, out, miss = "={pretax_income}", [], []
    if "interest_expense" in have:
        expr += "+ABS({interest_expense})"
    else:
        miss.append("finance costs not added back")
    for k, lab, by_size in NONOP:
        if k in have:
            expr += f"-ABS({{{k}}})" if by_size else f"-N({{{k}}})"
            out.append(lab)
        elif k in ("finance_income", "other_income"):
            miss.append(f"{lab} not read, so included")
    expr += "+ABS({da})" + rou
    lab = ("EBITDA (no operating profit line: pre-tax profit + finance costs"
           + ("".join(f" - {x}" for x in out)) + " + D&A" + (" + right-of-use depreciation" if rou else "")
           + ("; " + "; ".join(miss) if miss else "") + ")")
    return lab, expr


def ebitda_of(fin, y):
    """EBITDA for year y by the same route the Historicals tab uses (ebitda_route), from the lines read."""
    rt = ebitda_route(fin.cells.keys())
    if rt is None:
        return None
    expr = rt[1].lstrip("=")
    vals = {}
    for k in re.findall(r"\{(\w+)\}", expr):
        v = fin.value(k, y)
        if v is None:                                 # as the Historicals tab: no EBITDA for a year missing a line
            return None
        vals[k] = v
    py = re.sub(r"\{(\w+)\}", lambda m: repr(float(vals[m.group(1)])), expr).replace("ABS(", "abs(").replace("N(", "(")
    return float(eval(py, {"__builtins__": {}}, {"abs": abs}))  # noqa: S307 - numbers, +, - and abs only


_ROLE_TO_KEY: dict = {}
FRIENDLY = {k: lab.lower() for k, lab, _ in LINES}
FRIENDLY.update({"revenue": "revenue", "net_income": "profit for the year", "da": "depreciation and amortisation"})
_CUR = [(re.compile(r"(?i)\bsar\b|riyal|ريال|ر\.س"), "SAR"), (re.compile(r"(?i)\baed\b|dirham|درهم"), "AED"),
        (re.compile(r"(?i)\begp\b|جنيه|egyptian"), "EGP"), (re.compile(r"(?i)\bkwd\b|كويتي"), "KWD"),
        (re.compile(r"(?i)\bqar\b|قطري"), "QAR"), (re.compile(r"(?i)\bomr\b|عماني"), "OMR"),
        (re.compile(r"(?i)\bbhd\b|بحريني"), "BHD"), (re.compile(r"(?i)\bjod\b|اردني|أردني"), "JOD"),
        (re.compile(r"(?i)\busd\b|us\$|\bdollars?\b|دولار|\$"), "USD"), (re.compile(r"(?i)\beur\b|euro|€"), "EUR"),
        (re.compile(r"(?i)\bgbp\b|£|sterling"), "GBP")]


@dataclass
class FCell:
    key: str
    year: int
    value: float | None
    status: str                       # agree | check | single | unsure
    source: str
    why: str = ""
    alts: list = field(default_factory=list)      # printed readings, ASCII digits
    page: int = 0                     # 1-based page number
    label: str = ""                   # the row label as printed
    rows: list = field(default_factory=list)      # the rows of the page that it is made of
    file: str = ""                    # the report it comes from, when that is not the newest one

    @property
    def unsure(self) -> bool:
        return self.status == "unsure"

    @property
    def confidence(self) -> str:
        return {"agree": "high (every reading agrees)", "check": "medium (the readings differed; the totals decided)",
                "single": "low (read once; the totals around it add up)" if self.why != "unchecked" else "low (read once)",
                "unsure": "unsure"}.get(self.status, self.status)


@dataclass
class Financials:
    path: str
    years: list                       # ascending
    cells: dict                       # key -> {year: FCell}
    pages: list = field(default_factory=list)     # scanread PageData
    scale: float = 1.0                # reported unit -> 1 (thousands = 1000)
    unit_words: str = ""
    currency: str = ""
    notes: list = field(default_factory=list)
    findings: list = field(default_factory=list)  # plain-words failed checks
    other_unsure: list = field(default_factory=list)   # unsure cells of rows that are not standard lines
    unmapped: list = field(default_factory=list)       # {"page", "label", "values": {year: printed}, "why", "unsure"}
    share_scale: float = 1.0          # the share count's own unit (a label saying thousands: 1000)
    printed: dict = field(default_factory=dict)        # every printed line of the reports merged so far, see _printed
    restated: list = field(default_factory=list)       # figures that a later report prints otherwise: {"line", "year", "before", "now", "file_before", "page_before", ...}
    left: list = field(default_factory=list)           # what the statements file holds and no line takes up, as open points

    def cell(self, key: str, year: int) -> FCell | None:
        return self.cells.get(key, {}).get(year)

    def value(self, key: str, year: int):
        c = self.cell(key, year)
        return c.value if c else None

    def unsure_cells(self) -> list:
        out = [c for d in self.cells.values() for c in d.values() if c.unsure]
        return sorted(out + self.other_unsure, key=lambda c: (c.page, c.key, c.year))

    def reply_note(self) -> str:
        """One plain sentence for the user: how many numbers to confirm, that they are yellow, and on which page."""
        u = self.unsure_cells()
        tail = ""
        if self.unmapped:
            n = len(self.unmapped)
            tail = f" {n} line{'s' if n != 1 else ''} did not match a standard line and {'are' if n != 1 else 'is'} listed as printed at the bottom of the Historicals sheet."
        if self.restated:
            n, r = len(self.restated), self.restated[0]
            tail += (f" {n} figure{'s are' if n != 1 else ' is'} printed otherwise in the later report ({r['line']} {r['year']}: {r['before']:,.10g} in {r['file_before']}, "
                     f"{r['now']:,.10g} in {r['file_now']}); the later one is used, and all are listed at the bottom of the Historicals sheet.")
        if not u:
            return tail.strip()
        pages = sorted({c.page for c in u if c.page})
        where = ""
        if pages:
            where = " against page " + str(pages[0]) if len(pages) == 1 else " against pages " + ", ".join(map(str, pages[:-1])) + " and " + str(pages[-1])
        n = len(u)
        return (f"{n} number{'s were' if n != 1 else ' was'} hard to read; {'they are' if n != 1 else 'it is'} highlighted in yellow, "
                f"please check {'them' if n != 1 else 'it'}{where}." + tail)

    def to_dict(self) -> dict:
        return {"years": self.years, "unit": self.unit_words, "currency": self.currency,
                "lines": {k: {str(y): {"value": c.value, "status": c.status, "source": c.source, "readings": c.alts}
                              for y, c in d.items()} for k, d in self.cells.items()},
                "unsure": [{"line": c.key or c.label, "year": c.year, "readings": c.alts} for c in self.unsure_cells()],
                "checks": self.findings}

    def markdown(self) -> str:
        head = [f"Statements read from {Path(self.path).name}"
                + (f" (amounts in {self.currency + ' ' if self.currency else ''}{self.unit_words or 'units'})" if self.years else "")]
        if not self.years:
            return head[0] + ": no statement columns with years were found."
        head.append("| Line | " + " | ".join(str(y) for y in self.years) + " |")
        head.append("|---|" + "---:|" * len(self.years))
        for k, lab, _ in LINES:
            if k in self.cells:
                row = []
                for y in self.years:
                    c = self.cell(k, y)
                    row.append("" if c is None or c.value is None else (f"{c.value:,.2f}" if abs(c.value) < 100 and not float(c.value).is_integer()
                                                                       else f"{c.value:,.0f}") + (" (unsure)" if c.unsure else ""))
                head.append(f"| {lab} | " + " | ".join(row) + " |")
        if self.reply_note():
            head += ["", self.reply_note()]
        return "\n".join(head)


# ---------- reading ----------------------------------------------------------------------------------------------------

def _how(pg, cell) -> str:
    srcs = set(cell.reads)
    if cell.status == "unsure":
        return "UNSURE: " + " or ".join(dict.fromkeys(_show(a) for a in cell.alts()))
    if cell.status == "check":
        return "readings differed; the one that makes the page add up was used"
    if "local" in srcs and "vision" in srcs and cell.status == "agree":
        return "model and local OCR agree"
    if cell.status == "agree":
        return "read more than once, readings agree"
    return "read once, numbers around it add up"


def _show(s: str) -> str:
    return N.digits(s or "").replace("،", ",")


def _currency(text: str) -> str:
    for rx, code in _CUR:
        if rx.search(text or ""):
            return code
    return ""


# lines that are the sum of parts printed separately, with what a printed total of them looks like
_SUM_KEYS = {"da": re.compile(r"depreciation.{0,40}amorti[sz]ation|amorti[sz]ation.{0,40}depreciation|"
                              r"اهلاك.{0,20}استهلاك|استهلاك.{0,20}اهلاك"),
             "short_debt": re.compile(r"^total (short.?term |current )?(borrowings|loans|debt)"),
             "lease_liab": re.compile(r"^total lease liabilit"),
             # 0.0.34 (Edita FY2025): treasury bills 3,445 m and money-market funds at fair value 579 m are two lines;
             # the second was dropped as a duplicate and the bridge missed 579 m of liquid assets
             "fin_investments": re.compile(r"^total (financial )?(investments|assets at)")}
_ONE_THING = ("share_capital", "receivables", "payables")          # the par value and the trade lines: a second line of the kind is something else
_NCI_LINE = re.compile(r"^(?:total )?non.?controlling interests?\W*$|^minority interests?\W*$")


_OI_START = re.compile(r"^gross (profit|loss)")
_OI_END = re.compile(r"^(net )?finance|^interest (income|expense|paid|received)|^foreign exchange|^share of|"
                     r"^gain on derecognition|^(gain|loss) on disposal of (financial|investment)|^(profit|loss) before|"
                     r"^fair value (gain|loss)")


def _oi_num(txt: str):
    t = (txt or "").strip().replace(",", "").replace(" ", "")
    if t in ("", "-", "–", "—"):
        return 0.0
    neg = t.startswith("(") and t.endswith(")")
    try:
        v = float(t.strip("()"))
    except ValueError:
        return None
    return -v if neg else v


def _derive_operating_income(fin, pages) -> None:
    """Operating profit where the income statement prints no such line (0.0.34, Edita FY2022-23: the lines run from
    gross profit straight to finance income, so EBITDA was blank for those years): gross profit plus every line under it
    down to the first finance, share-of-results or profit-before-tax line, said in the cell."""
    for p in sorted(pages, key=lambda x: x.index):
        if p.kind != "pl" or not p.rows or re.search(r"(?i)comprehensive", p.title or ""):
            continue
        labs = [SC.fold(r.label) for r in p.rows]
        gi = next((i for i, l in enumerate(labs) if _OI_START.match(l)), None)
        if gi is None:
            continue
        fi = next((i for i in range(gi + 1, len(labs)) if _OI_END.match(labs[i])), None)
        if fi is None or fi - gi < 2:
            continue
        ycol = year_columns(p.columns)
        for c, y in ycol.items():
            if not y or y not in fin.years or fin.cell("operating_income", y) is not None:
                continue
            vals = []
            for r in p.rows[gi:fi]:
                v = _oi_num(r.cells[c].pick) if c < len(r.cells) else None
                if v is None:
                    vals = None
                    break
                vals.append(v)
            if not vals:
                continue
            fin.cells.setdefault("operating_income", {})[y] = FCell(
                "operating_income", y, sum(vals), "single", f"scanned p.{p.index + 1}, derived",
                "no operating profit line is printed: gross profit and the lines under it, before finance items",
                [], p.index + 1, "Operating profit (gross profit less the operating lines, before finance items)")


_OPENING_COL = re.compile(r"(?i)\bjan(?:uary)?\.?\s*0?1\b|\b0?1\s*jan(?:uary)?\b|\bopening\b|\bbeginning\b|"
                          r"\bas at 1\b|\u064a\u0646\u0627\u064a\u0631")


def year_columns(columns) -> dict:
    """{column: year} for a statement page's headings, one column per year. A restated balance sheet prints the
    restated comparative year twice: "December 31, 2020" and "January 1, 2020" (the opening balance, which is the
    year before's close). The year is the period-end column; the opening column is left out. Without such a mark the
    first column of a repeated year is kept. 0.0.35 (Edita FY2021 report): the January 1 column was read as FY2020,
    so FY2020's balance sheet was the end of 2019 and the cash flow did not tie."""
    out: dict = {}
    seen: dict = {}
    for c, h in enumerate(columns or []):
        y = N.year_of(h)
        if not y:
            out[c] = None
            continue
        if y in seen:
            first = seen[y]
            if _OPENING_COL.search(str(columns[first] or "")) and not _OPENING_COL.search(str(h or "")):
                out[first], out[c], seen[y] = None, y, c       # the earlier one was the opening balance
            else:
                out[c] = None
            continue
        seen[y] = c
        out[c] = y
    return out


_SECOND_COLS = re.compile(r"^\[\s*(?:second|next|another) table columns?\s*:\s*(.+?)\]?\s*$", re.I)


def _cf_note_subtable(p, cf_note):
    """The cash-generated-from-operations table when it is a later table on a notes page with a generic title: the rows
    after its heading, with the years from the reader's '[Second table columns: ...]' line (the note's D&A and add-backs).
    None when the page has no such table or its years cannot be read."""
    hi = next((i for i, r in enumerate(p.rows) if r.is_head and cf_note.search(r.label or "")
               and not re.search(r"(?i)^net cash", r.label or "")), None)
    if hi is None:
        return None
    cols, start = None, hi + 1
    for j in range(hi + 1, min(hi + 3, len(p.rows))):
        m = _SECOND_COLS.match((p.rows[j].label or "").strip())
        if m:
            cols = [c.strip() for c in m.group(1).split("|") if N.year_of(c.strip())]
            start = j + 1
            break
    if not cols:
        return None
    q = __import__("copy").copy(p)
    q.columns = cols
    q.rows = p.rows[start:]
    q.title = p.rows[hi].label
    return q


def _under(st, i: int) -> list:
    """[(the row of the first printed total below row i that adds up with it, the rows it adds up from)], for each column where one does. A line has
    one place in every year: what one column proves holds for the others, where a digit may be misread."""
    out = []
    for c in range(max(len(r.vals) for r in st.rows)):
        for t in range(i + 1, len(st.rows)):
            if SC.row_kind(st.rows[t]) == "total" and i in (m := SC.foot_members(st.rows, t, c) or ()):
                out.append((t, m))
                break
    return out


def _second_line(st, old: FCell, i: int) -> str:
    """What a page proves of a second line for one standard line: "part": the next printed total adds up only with both; "total": it is the printed
    total of the first; "" when neither."""
    if not old.rows or any(SC.row_kind(st.rows[j]) == "total" for j in old.rows):
        return ""
    if SC.row_kind(st.rows[i]) == "total":
        return "total" if any(set(old.rows) <= set(SC.foot_members(st.rows, i, c) or ()) for c in range(len(st.rows[i].vals))) else ""
    return "part" if any(set(old.rows) <= set(m) for _, m in _under(st, i)) else ""


def financials_from_pages(path: str, pages: list) -> Financials:
    """Map read pages (scanread.PageData) to standard lines by year."""
    cells: dict = {}
    years: set = set()
    fin = Financials(path=path, years=[], cells=cells, pages=list(pages))
    units_text = " ".join(p.units for p in pages if p.units)
    fin.scale, fin.unit_words = SC.detect_units(units_text)
    fin.currency = _currency(units_text)
    prefer: dict = {}                                  # key -> statement kind that wins when two pages carry it
    last_cols: dict = {}                               # statement kind -> (page index, {column: year}) of its last page
    from meshpool_harness import scanread as SR
    from meshpool_harness.scanread import CF_NOTE
    for p in sorted(pages, key=lambda x: x.index):
        kind_ = p.kind
        if kind_ == "notes" and CF_NOTE.search(p.title or ""):
            kind_ = "cf"                   # the note behind the cash flow's first line: D&A and the other add-backs
        elif kind_ == "notes" and p.rows:
            sub = _cf_note_subtable(p, CF_NOTE)
            if sub is not None:            # 0.0.34 (Edita FY2021 p.61): the note is the page's second table
                p, kind_ = sub, "cf"
        if kind_ not in ("pl", "bs", "cf") or not p.rows:
            continue
        p = p if kind_ == p.kind else __import__("copy").copy(p)
        p.kind = kind_
        ycol = year_columns(p.columns)
        prev_ = last_cols.get(p.kind)
        if not any(ycol.values()) and prev_ and prev_[0] == p.index - 1 and len(prev_[1]) == len(p.columns):
            # 0.0.34 (Edita FY2025, page 14): the cash flow statement runs over two pages and the second repeats no
            # headings; its columns are the page before's, so financing (dividends, borrowings) is not lost
            ycol = dict(prev_[1])
            fin.notes.append(f"Page {p.index + 1} ({LINE_KIND.get(p.kind, p.kind)}) continues page {p.index}: its "
                             "columns take that page's years.")
        if not any(ycol.values()):
            fin.notes.append(f"Page {p.index + 1} ({LINE_KIND.get(p.kind, p.kind)}) has no year in its column headings, so it was not mapped.")
            continue
        last_cols[p.kind] = (p.index, ycol)
        st = SR.stmt_of(p)
        for c in range(len(p.columns)):
            style = N.column_style([r.cells[c].pick for r in p.rows if c < len(r.cells) and r.cells[c].pick])
            for i, r in enumerate(p.rows):
                if c >= len(r.cells) or not r.cells[c].pick:
                    continue
                cell = r.cells[c]
                y = ycol.get(c)
                if not y:
                    continue
                num = N.parse(cell.pick, style)
                if num is None:
                    continue
                role = SC.role_of(r.label)
                key = _key_for(role, p.kind)
                if key == "long_debt" and any(SC.role_of(st.rows[t].label) == "total_current_liabilities" for t, _ in _under(st, i)):
                    key = "short_debt"              # "Borrowings" once more, under the current liabilities
                if key is None:
                    if cell.status == "unsure":
                        fin.other_unsure.append(FCell("", y, num.value, "unsure", "", cell.why, [_show(a) for a in cell.alts()], p.index + 1, r.label))
                    if not SC.is_total(r.label) or not role:
                        _note_unmapped(fin, p, r, y, cell, "no standard line matches this label" if not role else "not a line the spread keeps")
                    continue
                val = num.value
                if key == "shares":
                    fin.share_scale = SC.detect_units(r.label)[0]
                if key == "eps" and abs(val) > 1000:
                    continue
                fc = FCell(key, y, val, cell.status, f"scanned p.{p.index + 1}, {_how(p, cell)}", cell.why,
                           [_show(a) for a in cell.alts()], p.index + 1, r.label, [i])
                if key == "short_debt" and p.kind == "bs" and re.search(r"\boverdrafts?\b", SC.fold(r.label)):
                    # kept apart too (it stays in short_debt): IAS 7 counts it in the cash flow's cash, so the cash
                    # check needs it in every year, the merged older reports' years included
                    cells.setdefault("overdraft", {}).setdefault(y, FCell("overdraft", y, abs(val), cell.status, fc.source,
                                                                          cell.why, [], p.index + 1, r.label))
                old = cells.get(key, {}).get(y)
                if old is not None and old.page == p.index + 1 and old.label != r.label and key == "income_tax" \
                        and _TAX_TOTAL.search(SC.fold(r.label)) and not _TAX_TOTAL.search(SC.fold(old.label)):
                    old = None                      # "income tax for the year" is the sum of the current and deferred lines above it: the total is the line the rate comes from
                if old is not None and old.page == p.index + 1 and old.label != r.label and key in _SUM_KEYS:
                    # 0.0.34 (Edita FY2025): depreciation and amortisation are two lines and the second replaced the
                    # first (D&A 12.7 m, amortisation alone, against 478 m); an overdraft and the current portion
                    # of borrowings, a lease's current and non-current parts, are parts of one claim. Parts add up;
                    # a line that is itself the total replaces them.
                    whole = _SUM_KEYS[key]
                    if whole.search(SC.fold(old.label)) and not whole.search(SC.fold(r.label)):
                        continue                    # the total came first: the parts under it are its breakdown
                    if not whole.search(SC.fold(r.label)):
                        fc = FCell(key, y, old.value + val, "unsure" if (old.unsure or fc.unsure) else old.status,
                                   old.source, (old.why + " " + fc.why).strip(), fc.alts, old.page,
                                   f"{old.label} + {r.label}", [*old.rows, i])
                    cells.setdefault(key, {})[y] = fc
                    years.add(y)
                    continue
                if key == "nci" and old is not None and old.page == p.index + 1 and _NCI_LINE.match(SC.fold(r.label)) \
                        and not _NCI_LINE.match(SC.fold(old.label)):
                    old = None                      # the line called non-controlling interest(s), not a reserve with NCI in it
                if old is not None and old.page == p.index + 1 and old.rows != [i] and key not in ("net_income", "da"):
                    more = _second_line(st, old, i) if key not in _ONE_THING else ""
                    if more:                        # "Selling expenses" and "Administrative expenses": the print adds them up
                        cells[key][y] = fc if more == "total" else FCell(
                            key, y, old.value + val, "unsure" if (old.unsure or fc.unsure) else old.status, old.source, (old.why + " " + fc.why).strip(),
                            [], old.page, f"{old.label} + {r.label}", [*old.rows, i])
                        continue
                    _note_unmapped(fin, p, r, y, cell, f"a second line also matched {LINE.get(key, (key,))[0].lower()}; the first was kept", key)
                    continue
                if key == "net_income" and old is not None and p.kind == "cf":
                    continue                        # the income statement's figure stays; the cash flow's is a cross-check
                if old is not None and prefer.get(key) == "cf" and p.kind != "cf":
                    continue
                if old is not None and old.unsure is False and fc.unsure:
                    continue
                if old is not None and old.page != p.index + 1 and not (old.unsure and not fc.unsure) and (prefer.get(key), p.kind) in (("pl", "pl"), ("bs", "bs")):
                    continue                        # the statement itself comes first; a later page that repeats the line (the comprehensive income page, a note) is a cross-check
                cells.setdefault(key, {})[y] = fc
                prefer[key] = p.kind
                years.add(y)
    fin.years = sorted(years)
    _derive_operating_income(fin, pages)
    # the units of the share count are on its own label ('000); keep statement units otherwise
    for p in pages:
        for f in p.findings:
            if f not in fin.findings:
                fin.findings.append(f)
    return fin


def _note_unmapped(fin, p, r, y, cell, why: str, key: str = "") -> None:
    for u in fin.unmapped:
        if u["page"] == p.index + 1 and u["label"] == r.label:
            u["values"][y] = _show(cell.pick)
            u["unsure"] = u["unsure"] or cell.status == "unsure"
            return
    fin.unmapped.append({"page": p.index + 1, "label": r.label, "values": {y: _show(cell.pick)}, "why": why,
                         "unsure": cell.status == "unsure", "key": key})


LINE_KIND = {"pl": "income statement", "bs": "balance sheet", "cf": "cash flow statement"}


_TAX_TOTAL = re.compile(r"(for the (year|period)|total|عن (العام|الفتره|السنه)|للعام|للسنه|للفتره|اجمالي|جمله)")


def _key_for(role: str, kind: str):
    if not role:
        return None
    if role in _ROLE_TO_KEY:
        return _ROLE_TO_KEY[role]
    if role == "da":
        return "da" if kind == "cf" else ("da_pl" if kind == "pl" else None)
    if role == "net_income":
        return "net_income" if kind in ("pl", "cf") else None
    if role == "cash":
        return "cash" if kind == "bs" else None
    if role in LINE:
        return role if LINE[role][1] == kind else None
    return None


HISTORY_CORE = ("revenue", "operating_income", "da", "capex")
_LINE_ALIASES = {"operating_profit": "operating_income", "ebit": "operating_income", "depreciation": "da",
                 "depreciation_amortisation": "da", "depreciation_and_amortization": "da", "d&a": "da",
                 "capital_expenditure": "capex", "capital_expenditures": "capex", "finance_cost": "interest_expense",
                 "finance_costs": "interest_expense", "net_sales": "revenue", "sales": "revenue",
                 "profit_before_tax": "pretax_income", "pbt": "pretax_income", "tax": "income_tax",
                 "trade_receivables": "receivables", "inventories": "inventory", "trade_payables": "payables",
                 "cash_and_equivalents": "cash", "net_profit": "net_income", "profit": "net_income",
                 "shares_outstanding": "shares", "weighted_average_shares": "shares", "cogs": "cogs",
                 "d_and_a": "da", "depreciation_and_amortisation": "da",
                 "minority_interest": "nci", "minority_interests": "nci", "non_controlling_interest": "nci",
                 "non_controlling_interests": "nci", "equity": "total_equity", "shareholders_equity": "total_equity",
                 "revenues": "revenue", "turnover": "revenue", "income_tax_expense": "income_tax",
                 "pre_tax_income": "pretax_income", "profit_before_income_tax": "pretax_income",
                 "operating_cash_flow": "cfo", "shares_m": "shares"}
_DROPPED_LINES = {"ebitda", "ebitda_margin", "gross_margin", "net_debt", "total_debt", "tax_rate", "effective_tax_rate",
                  "notes", "note", "comment", "comments", "ebit_margin", "net_margin", "margin", "growth",
                  "change_in_nwc", "nwc_change", "working_capital_change", "fcf", "free_cash_flow", "net_cash"}


_BLOCK_KEYS = {"income_statement", "income", "statement_of_income", "profit_and_loss", "pl", "p_l", "is",
               "balance_sheet", "balance", "statement_of_financial_position", "financial_position", "bs",
               "cash_flow", "cash_flows", "cash_flow_statement", "cashflow", "cf"}
_SPEC_META = {"currency", "unit", "units", "source", "sources", "line_sources", "years", "period", "form", "filing_date",
              "link", "url", "notes", "note", "company", "ticker", "fiscal_year_end"}


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _line_key(k) -> str:
    import re as _re
    kk = _re.sub(r"[^a-z&_]+", "_", str(k).lower()).strip("_")
    return _LINE_ALIASES.get(kk, kk)


def _by_year(spec: dict) -> dict | None:
    """Statements the agent gave in another shape, as {year: {line: value}}: one object per statement keyed by year
    ({"income_statement": {"2025": {...}}, "balance_sheet": {...}}), or one object per line keyed by year ({"revenue":
    {"2024": 80, "2025": 100}, "cash": 11200}, a single figure being the last year's). Oriental Weavers, 11 Dec 2026:
    both shapes were refused as "fewer than two fiscal years" four times, and the turn ended with no DCF."""
    import re as _re
    yrs: dict = {}
    single: dict = {}
    for k, v in spec.items():
        if str(k).lower() in _SPEC_META:
            continue
        if isinstance(v, dict) and v and all(_re.search(r"(19|20)\d\d", str(y)) for y in v):
            for y, row in v.items():
                y4 = _re.search(r"(19|20)\d\d", str(y)).group(0)
                if isinstance(row, dict):                      # a statement block: {year: {line: value}}
                    for kk, x in row.items():
                        yrs.setdefault(y4, {}).setdefault(kk, x)
                elif _line_key(k) not in _BLOCK_KEYS:          # a line: {year: value}
                    yrs.setdefault(y4, {}).setdefault(k, row)
        elif _num(v):
            single[k] = v
    if not yrs:
        return None
    last = max(yrs)
    for k, v in single.items():                                # a lone balance (cash, debt, minorities): the last year's
        kk = _line_key(k)
        if kk in LINE or kk in ("debt", "total_debt", "borrowings", "total_borrowings", "gross_debt"):
            yrs[last].setdefault(k, v)
    return yrs


def _tidy_spec(spec: dict) -> dict:
    """The agent's statements in the shape the engine reads. Years may be a list ([{"year": 2025, ...}]), keyed "FY2025"
    / "2025A", or given per statement or per line (_by_year); common line names map to ours; derived or free-text lines
    (EBITDA, net debt, notes) are dropped, not an error: operating profit comes from EBITDA less D&A when it is not
    given, and pre-tax profit and tax from net income at the tax rate given."""
    import re as _re
    out = dict(spec)
    if isinstance(out.get("source"), dict):                     # {"name", "form", "filing_date", "link"}: one line
        out["source"] = "; ".join(str(v) for v in out["source"].values() if v not in (None, ""))
    yrs = spec.get("years")
    if yrs is None:
        yrs = _by_year(spec)
    if isinstance(yrs, list):
        yrs = {str(r.get("year") or r.get("fy") or r.get("fiscal_year")): {k: v for k, v in r.items()
                                                                            if k not in ("year", "fy", "fiscal_year")}
               for r in yrs if isinstance(r, dict)}
    rate = spec.get("tax_rate")
    rate = float(rate) / (100 if float(rate) > 1 else 1) if _num(rate) and 0 < float(rate) < 100 else None
    derived: list = []
    left: dict = {}                                             # {line that is worked out here, so the one given is not read: {year: value}}
    if isinstance(yrs, dict):
        clean: dict = {}
        for y, row in yrs.items():
            m = _re.search(r"(19|20)\d\d", str(y))
            if not m or not isinstance(row, dict):
                clean[y] = row
                continue
            tidy: dict = {}
            total_debt = ebitda = row_rate = None
            unread: dict = {}
            for k, v in row.items():
                kk = _line_key(k)
                if kk in ("debt", "total_debt", "borrowings", "total_borrowings", "gross_debt"):
                    total_debt = v if total_debt is None else total_debt      # one borrowings figure: kept as long-term debt
                    continue
                if kk == "ebitda":
                    ebitda = v
                if kk in ("tax_rate", "effective_tax_rate") and _num(v):
                    row_rate = float(v) / (100 if float(v) > 1 else 1)
                if kk in _DROPPED_LINES:
                    if _num(v):
                        unread[kk] = v
                    continue
                tidy.setdefault(kk, v)
            if total_debt is not None and "short_debt" not in tidy and "long_debt" not in tidy:
                tidy["long_debt"] = total_debt
            elif _num(total_debt):
                unread["total_debt"] = total_debt
            y4 = m.group(0)
            if not _num(tidy.get("operating_income")) and _num(ebitda) and _num(tidy.get("da")):
                tidy["operating_income"] = float(ebitda) - abs(float(tidy["da"]))
                derived.append(f"FY{y4} operating profit is EBITDA less D&A")
                unread.pop("ebitda", None)
            ni, tx, pt = tidy.get("net_income"), tidy.get("income_tax"), tidy.get("pretax_income")
            r_ = row_rate if row_rate is not None else rate
            if not _num(pt) and _num(ni) and _num(tx):
                tidy["pretax_income"] = float(ni) + abs(float(tx))
                derived.append(f"FY{y4} pre-tax profit is net income plus tax")
            elif _num(pt) and not _num(tx) and _num(ni):
                tidy["income_tax"] = float(pt) - float(ni)
                derived.append(f"FY{y4} tax is pre-tax profit less net income")
            elif not _num(pt) and not _num(tx) and _num(ni) and r_ is not None and r_ < 1:
                tidy["pretax_income"] = float(ni) / (1 - r_)
                tidy["income_tax"] = tidy["pretax_income"] - float(ni)
                derived.append(f"FY{y4} pre-tax profit and tax are derived from net income at the {r_:.1%} tax rate given")
                for k in ("tax_rate", "effective_tax_rate"):
                    unread.pop(k, None)
            for k, v in unread.items():
                left.setdefault(k, {})[y4] = v
            clean[y4] = tidy
        out["years"] = clean
    if derived:
        out["_derived"] = derived
    out["_left"] = _not_read(spec, left)
    return out


def _not_read(spec: dict, left: dict) -> list:
    """The open points for the figures of a statements file that no line of the model takes up."""
    from engines.sheets.given import not_used
    out = []
    if left:
        said = [f"{k} ({', '.join(f'{v:g} in {y}' for y, v in sorted(by.items()))})" for k, by in left.items()]
        out.append(f"Not used: {'; '.join(said[:12])}{f' and {len(said) - 12} more lines' if len(said) > 12 else ''}. The model works these out from the other lines, so compare them with its own.")
    known = _SPEC_META | {"tax_rate"}
    if spec.get("years") is None:                               # then a line or a statement at the top is read (_by_year)
        known |= {str(k).lower() for k, v in spec.items() if isinstance(v, (dict, list)) or _line_key(k) in LINE or _line_key(k) in ("debt", "total_debt", "borrowings", "total_borrowings", "gross_debt")}
    return out + not_used({k: v for k, v in spec.items() if str(k).lower() not in known and (_num(v) or isinstance(v, (dict, list)))}, {}, {}, {})


SPEC_NEEDS = ("revenue", "operating_income", "da", "capex", "cash", "income_tax", "pretax_income")
SPEC_FORMAT = ('financials={"currency": "USD", "unit": "m", "source": "<filing, date, link>", "years": {"2024": '
               '{"revenue": ..., "operating_income": ..., "pretax_income": ..., "income_tax": ..., "da": ..., '
               '"capex": ..., "cash": ..., "short_debt": ..., "long_debt": ..., "receivables": ..., "inventory": ..., '
               '"payables": ..., "shares": ..., "interest_expense": ...}, "2025": {...}}, "line_sources": {"<line>": "<where>"}}')


def financials_from_spec(spec: dict, path: str | Path) -> tuple[Financials | None, list]:
    """Financials from researched statements (an agent's or a user's), so the DCF engine builds a company with no
    scanned report: {"currency", "unit" ("m", "k" or "units"), "source", "years": {"2024": {line: value}},
    "line_sources": {line: source}}. Lines are LINES keys. Returns (financials, problems); any problem means None:
    the engine never builds on a statement it cannot source or a year with no revenue."""
    probs: list = []
    if not isinstance(spec, dict):
        return None, ["financials must be an object: " + SPEC_FORMAT]
    spec = _tidy_spec(spec)
    years = spec.get("years") or {}
    src = str(spec.get("source") or "").strip()
    if not src:
        probs.append("financials.source is missing: name the filing (form, period, filing date) and its link")
    try:
        ys = sorted(int(y) for y in years)
    except (TypeError, ValueError):
        return None, ["financials.years keys must be fiscal years like \"2025\""]
    if len(ys) < 2:
        probs.append("give at least two fiscal years of statements (three is better)")
    unknown = sorted({k for row in years.values() if isinstance(row, dict) for k in row if k not in LINE})
    if unknown:
        probs.append(f"unknown lines {unknown}: use {sorted(LINE)}")
    last = years.get(str(ys[-1])) if ys else None
    if ys and isinstance(last, dict):
        miss = [k for k in SPEC_NEEDS if not isinstance(last.get(k), (int, float))]
        if miss:
            probs.append(f"FY{ys[-1]} lacks {miss}: the DCF needs them; research them from the filing")
        keep = [ys[-1]]
        dropped = []
        for y in reversed(ys[:-1]):          # earlier years carry the same core lines (M33); one that does not is left out
            row = years.get(str(y)) or {}
            gap = [k for k in HISTORY_CORE if isinstance(last.get(k), (int, float)) and not isinstance(row.get(k), (int, float))]
            if gap:
                dropped.append((y, gap))
            else:
                keep.append(y)
        if dropped and len(keep) >= 2:
            ys = sorted(keep)            # build with the years that are complete; the notes below name the ones left out
            spec["_dropped"] = dropped
        elif dropped:
            y, gap = dropped[0]
            probs.append(f"FY{y} lacks {gap} that FY{ys[-1]} has (and no other complete earlier year is given): the filing "
                         "or results release shows the prior year beside the current one; read them there")
        # no interest line: the cost of debt then comes from the researched rate (answers cost_of_debt), not an error
    if probs:
        return None, probs
    lsrc = spec.get("line_sources") or {}
    cells: dict = {}
    for y in ys:
        for k, v in (years.get(str(y)) or {}).items():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                cells.setdefault(k, {})[y] = FCell(k, y, float(v), "single", str(lsrc.get(k) or src), label=LINE[k][0])
    unit = str(spec.get("unit") or "m").lower()
    words = {"m": "millions", "mn": "millions", "k": "thousands", "bn": "billions"}.get(unit, unit)
    mult = {"m": 1e6, "mn": 1e6, "k": 1e3, "bn": 1e9, "b": 1e9}.get(unit, 1.0)      # statement unit -> 1 (as a scan's header)
    fin = Financials(path=str(path), years=ys, cells=cells, currency=str(spec.get("currency") or ""),
                     unit_words=words, scale=mult, share_scale=mult)
    fin.notes.append(f"Statements researched from {src}; not read from a scanned page.")
    md = re.search(r"(\d{1,2})-(\d{1,2})$", str(spec.get("fiscal_year_end") or "").strip()[:10])
    if md:                                         # "2026-01-31" or "01-31": the last year's balance-sheet date
        import datetime as _dt
        try:
            fin.period_end = _dt.date(ys[-1], int(md.group(1)), int(md.group(2))).isoformat()
        except ValueError:
            pass
    fin.left = list(spec.get("_left") or [])
    for d_ in spec.get("_derived", [])[:4]:
        fin.notes.append(d_ + ".")
    for y, gap in spec.get("_dropped", []):
        fin.notes.append(f"FY{y} is left out: the statements give no {', '.join(gap)} for it.")
    return fin, []


def read_financials(path: str | Path, pages: str | None = None, statements_only: bool = False) -> Financials:
    """The statements in a PDF (scanned, picture or text pages) or a picture of a page, read page by page, checked, and
    mapped to standard lines. `pages` like "3-5,9" (1-based) limits the pages."""
    from meshpool_harness import docread, pdfpages as PP, scanread as SR
    path = Path(path)
    if path.suffix.lower() in docread.IMAGE_EXT:
        pg = SR.read_image_file(path)
        fin = financials_from_pages(str(path), [pg])
        SR.settle_document({pg.index: pg})
        return fin
    idx = docread._page_set(pages, 10 ** 6) if pages else None
    infos = PP.classify(path, idx)
    # statements that are text pages are read as pictures too: the numbers are checked the same way
    for i in infos:
        nums = len([x for x in re.findall(r"\d[\d,.]{3,}|\d{1,3}(?: \d{3})+", i.text)      # 1,234,567 or 1 234 567,
                    if not re.fullmatch(r"(19|20)\d\d", x)])                               # not a year
        if i.kind == "text" and not i.needs_reading and SR.kind_of_text(i.text) in ("pl", "bs", "cf") and nums >= 6:
            i.kind, i.reason = "scan", "a text page whose numbers are checked by reading it as a picture"
        elif i.kind == "text" and not i.needs_reading and i.images and nums < 6 and SR.statement_titles(i.text):
            # the titles and labels are text but the figures are a picture (Oriental Weavers 2023: the balance sheet
            # and the income statement were never read, and the DCF had no revenue to forecast from)
            i.kind, i.reason = "scan", "a statement whose figures are a picture inside a text page"
            i.hint = ",".join(SR.statement_titles(i.text))
    for i in infos:
        i.images = [] if i.kind == "scan" else i.images
    doc = SR.read_pdf(path, infos=infos, want_pictures=not statements_only, explicit_pages=bool(pages),
                      statements_only=statements_only)
    fin = financials_from_pages(str(path), doc.all_pages())
    fin.notes += doc.notes
    return fin


def _unit_slip(newest: "Financials", o: "Financials", k: float) -> float:
    """1000 (or 1/1000) when the newer report's figures, on its read unit, are about a thousand times the older
    report's on the same lines and nearest years; else 0. Judged on lines that do not swing 1000x in a year."""
    ratios = []
    for key in ("revenue", "total_assets", "total_equity", "total_liab_equity", "cogs"):
        ny = [y for y in sorted(newest.cells.get(key, {})) if isinstance(newest.value(key, y), (int, float))]
        oy = [y for y in sorted(o.cells.get(key, {})) if isinstance(o.value(key, y), (int, float))]
        if not ny or not oy:
            continue
        shared = [y for y in ny if y in oy]
        a, b = (shared[0], shared[0]) if shared else (ny[0], oy[-1])
        if abs(a - b) > 2:
            continue
        nv, ov = newest.value(key, a), o.value(key, b) * k
        if nv and ov and (nv > 0) == (ov > 0):
            ratios.append(abs(nv / ov))
    if not ratios:
        return 0.0
    ratios.sort()
    r = ratios[len(ratios) // 2]
    if 250 <= r <= 4000:
        return 1e3
    if 1 / 4000 <= r <= 1 / 250:
        return 1e-3
    return 0.0


@dataclass
class Line:
    """A line of a statement as a report prints it."""
    kind: str
    label: str
    page: int                         # 1-based
    row: int
    total: bool
    values: dict                      # {year: figure}
    unsure: set
    file: str


def printed_lines(fin: "Financials") -> list:
    """Every line with figures of the income statement, the balance sheet and the cash flow, as printed."""
    out, last = [], {}
    for p in sorted(fin.pages, key=lambda x: x.index):
        if p.kind not in ("pl", "bs", "cf"):
            continue
        ycol, before = year_columns(p.columns), last.get(p.kind)
        if not any(ycol.values()) and before and before[0] == p.index - 1 and len(before[1]) == len(p.columns):
            ycol = before[1]                        # the statement goes on over the page
        last[p.kind] = p.index, ycol
        style = {c: N.column_style([r.cells[c].pick for r in p.rows if c < len(r.cells) and r.cells[c].pick]) for c in ycol}
        for i, r in enumerate(p.rows):
            got = {y: (num.value, r.cells[c].status == "unsure") for c, y in ycol.items()
                   if y and c < len(r.cells) and r.cells[c].pick and (num := N.parse(r.cells[c].pick, style[c])) is not None}
            if got:
                out.append(Line(p.kind, r.label, p.index + 1, i, SC.is_total(r.label), {y: v for y, (v, _) in got.items()}, {y for y, (_, u) in got.items() if u}, Path(fin.path).name))
    return out


def _step(values) -> float:
    """The last place that a print shows: 1 for whole figures, 0.1 for 11.3."""
    return 10.0 ** -max((len(repr(round(v, 6)).partition(".")[2].rstrip("0")) for v in values), default=0)


def print_step(fin: "Financials", lines: list) -> float:
    return _step([v for ln in lines for v in ln.values.values() if SC.role_of(ln.label) != "eps"])


def same_print(a: float, b: float, room: float, total: bool) -> bool:
    """Whether two prints say the same: the difference is one of rounding, or a cost stands once with and once without brackets."""
    return abs(a - b) <= room * 1.001 or not total and (a < 0) != (b < 0) and abs(abs(a) - abs(b)) <= room * 1.001


def _printed(fin: "Financials", k: float = 1.0) -> dict:
    """{(statement, label): {year: (figure times k, last place, line)}} of the labels that a report prints once in a statement."""
    lines = printed_lines(fin)
    step, out, twice = print_step(fin, lines) * k, {}, set()
    for ln in lines:
        at = ln.kind, SC.fold(ln.label)
        if at in out or not at[1] or SC.role_of(ln.label) in ("eps", "shares"):
            twice.add(at)
        out[at] = {y: (v * k, step, ln) for y, v in ln.values.items()}
    return {at: v for at, v in out.items() if at not in twice}


def _restate(newest: "Financials", o: "Financials", k: float, ks: float) -> None:
    """Notes the figures that an older report prints otherwise for the same line and year, in the unit of the newest."""
    steps = {id(f): print_step(f, printed_lines(f)) for f in (newest, o)}
    done = set()

    def note(line, y, before, now, a, b, sure):
        newest.restated.append({"line": line, "year": y, "before": before, "now": now, "file_before": a[0], "page_before": a[1], "file_now": b[0], "page_now": b[1],
                                "sure": sure, "key": b[2]})
    for key, row in o.cells.items():
        for y, c in row.items():
            n = newest.cell(key, y)
            if key not in LINE or n is None or not _num(n.value) or not _num(c.value):
                continue
            kk = 1.0 if key == "eps" else ks if key == "shares" else k
            room = (_step([c.value]) + _step([n.value])) if key == "eps" else 1 + kk if key == "shares" else steps[id(newest)] + steps[id(o)] * k
            done |= {(LINE[key][1], SC.fold(lab), y) for x in (n, c) for lab in x.label.split(" + ")}
            if not same_print(c.value * kk, n.value, room / 2 * max(1, len(c.rows), len(n.rows)), SC.is_total(n.label)):
                note(n.label or LINE[key][0], y, c.value * kk, n.value, (c.file or Path(o.path).name, c.page), (n.file or Path(newest.path).name, n.page, key), not (c.unsure or n.unsure))
    newest.printed = newest.printed or _printed(newest)
    for at, row in _printed(o, k).items():
        have = newest.printed.setdefault(at, {})
        for y, (v, step, ln) in row.items():
            if y not in have:
                have[y] = v, step, ln
            elif (*at, y) not in done and not same_print(v, have[y][0], (step + have[y][1]) / 2, ln.total):
                now = have[y][2]
                note(now.label, y, v, have[y][0], (ln.file, ln.page), (now.file, now.page, ""), y not in ln.unsure | now.unsure)


def merge_financials(newest: "Financials", older: list) -> "Financials":
    """One history from several annual reports, the newest first: a year and line the newer report printed wins
    (comparatives restated there replace the older report's own figures); a year only an older report has is added
    with its own page as the source. Amounts are put on the newest report's unit. 0.0.34: five years back need the
    FY-1, FY-3 and FY-5 reports (Edita: one report gave FY2024 and FY2025 only)."""
    for o in older or []:
        if o is None or not o.years:
            continue
        if newest.currency and o.currency and o.currency.upper() != newest.currency.upper():
            newest.notes.append(f"{Path(o.path).name} is in {o.currency}, not {newest.currency}: not merged.")
            continue
        k = (o.scale or 1.0) / (newest.scale or 1.0)
        off = _unit_slip(newest, o, k)
        if off and not 1.0 <= (newest.scale or 1.0) / off <= 1e9:
            k *= off                       # the newer unit cannot move that way: the older report's unit was misread
            newest.notes.append(f"{Path(o.path).name} was read in other units than its figures are: put on "
                                f"{newest.unit_words or 'units'} from the years {Path(newest.path).name} also prints.")
        elif off:
            # 0.0.37: one report's unit header was misread (Edita FY2025 printed in EGP, read as EGP '000), so FY2024-25
            # sat 1,000x above FY2020-23 on one sheet: the newer report's unit is set from the years both reports print
            newest.scale = (newest.scale or 1.0) / off
            newest.unit_words = {1e9: "billions", 1e6: "millions", 1e3: "thousands"}.get(newest.scale, "")
            newest.notes.append(f"{Path(newest.path).name} was read as {'smaller' if off > 1 else 'larger'} units than its "
                                f"figures are: put on {newest.unit_words or 'units'} from the years "
                                f"{Path(o.path).name} also prints.")
            k = (o.scale or 1.0) / (newest.scale or 1.0)
        ks = (o.share_scale or 1.0) / (newest.share_scale or 1.0)
        _restate(newest, o, k, ks)
        added = set()
        for key, row in o.cells.items():
            kk = 1.0 if key == "eps" else ks if key == "shares" else k     # per-share amounts carry no unit
            for y, c in row.items():
                if newest.cell(key, y) is not None:
                    continue
                newest.cells.setdefault(key, {})[y] = FCell(
                    c.key, y, (c.value * kk) if isinstance(c.value, (int, float)) else c.value, c.status,
                    c.source if c.source and Path(o.path).name in c.source else f"{Path(o.path).name} {c.source}".strip(),
                    why=c.why, alts=c.alts, page=c.page, label=c.label, rows=c.rows, file=c.file or Path(o.path).name)
                added.add(y)
        if added:
            newest.years = sorted(set(newest.years) | added)
            newest.notes.append(f"FY{', FY'.join(str(y) for y in sorted(added))} from {Path(o.path).name}.")
        newest.findings += [f"{Path(o.path).name}: {x}" for x in (o.findings or [])]
        newest.unmapped += [{**u, "why": f"{Path(o.path).name}: {u.get('why', '')}"} for u in (o.unmapped or [])
                            if u.get("label")]
    return newest


def fill_from_spec(fin: "Financials", spec_fin: "Financials") -> list:
    """Lines the audited statements did not carry, taken from statements the agent researched, each said in its cell;
    a line the audited statements printed is never replaced. Returns [(line, year)] filled."""
    out = []
    if spec_fin is None:
        return out
    k = (spec_fin.scale or 1.0) / (fin.scale or 1.0)
    for key, row in spec_fin.cells.items():
        for y, c in row.items():
            if y not in fin.years or fin.cell(key, y) is not None or not isinstance(c.value, (int, float)):
                continue
            fin.cells.setdefault(key, {})[y] = FCell(key, y, c.value * k, "single", "researched by the agent",
                                                     why="not in the audited statements read: " + (c.source or "research"),
                                                     label=c.label or FRIENDLY.get(key, key))
            out.append((key, y))
    if out:
        fin.notes.append(f"{len(out)} figure(s) the audited statements did not print were taken from the agent's research "
                         "and are marked so in their cells.")
    return out


# ---------- the workbook --------------------------------------------------------------------------------------------------
# what each cost-of-capital input can be: a value outside (or not a number) is set aside with the reason, never built
# with (a fuzz of the build: terminal_growth=-5 raised a math domain error, a list or true crashed the market check)
ASSUMPTION_RANGES = {"risk_free": (-0.02, 0.5), "risk_free_terminal": (-0.02, 0.5), "crp_fade": (0.0, 0.3),
                     "ds_fade": (0.0, 0.3), "equity_risk_premium": (0.0, 0.3),
                     "beta_unlevered": (0.05, 5.0), "cost_of_debt": (0.0, 0.5), "debt_weight": (0.0, 0.95),
                     "terminal_growth": (-0.10, 0.2), "exit_multiple": (0.5, 200.0), "wacc_step": (0.0005, 0.05),
                     "g_step": (0.0005, 0.05), "exit_step": (0.1, 20.0), "ronic_spread": (-0.5, 0.5)}


def _clean_assumptions(assumptions) -> tuple:
    """(the assumptions with every range-checked input a real number in its range, [{key, given, why}] set aside)."""
    import math as _m
    if not isinstance(assumptions, dict):
        return {}, ([{"key": "assumptions", "given": assumptions, "why": "assumptions must be key: value pairs"}]
                    if assumptions not in (None, "", [], {}) else [])
    out, bad = {}, []
    for k, v in assumptions.items():
        rng = ASSUMPTION_RANGES.get(k)
        if rng is None:
            out[k] = v
            continue
        x = None if isinstance(v, bool) else v if isinstance(v, (int, float)) else None
        if x is None and isinstance(v, str):
            try:
                x = float(v.strip().rstrip("%")) / (100 if v.strip().endswith("%") else 1)
            except ValueError:
                x = None
        if x is not None and k in RATE_ASSUMPTIONS and _m.isfinite(x) and x > 1 and not \
                (isinstance(v, str) and v.strip().endswith("%")):
            x = x / 100                          # a rate written as a whole-number percent: 5.5 is 5.5%, never 550%
        if x is None or not _m.isfinite(x) or not rng[0] <= x <= rng[1]:
            bad.append({"key": k, "given": v, "why": f"must be a number between {rng[0]:g} and {rng[1]:g}"})
            continue
        out[k] = float(x)
    return out, bad


RATE_ASSUMPTIONS = ("risk_free", "risk_free_terminal", "equity_risk_premium", "cost_of_debt", "debt_weight",
                    "terminal_growth")
INPUT_ASSUMPTIONS = {"risk_free": 0.045, "equity_risk_premium": 0.05, "beta_unlevered": 0.9, "cost_of_debt": 0.06,
                     "debt_weight": 0.3, "terminal_growth": 0.025, "exit_multiple": 8.0, "wacc_step": 0.005, "g_step": 0.005,
                     "exit_step": 1.0}


def _runs(idx: list) -> list:
    """Consecutive row numbers grouped into (first, last) runs."""
    out: list = []
    for j in sorted(idx):
        if out and j == out[-1][1] + 1:
            out[-1][1] = j
        else:
            out.append([j, j])
    return [tuple(x) for x in out]


def _sum_expr(col: str, base: int, members: list, rows: list, total_flipped: bool = False) -> str:
    """The formula of a total from the rows it adds up: SUM of runs of rows, a run of costs printed without brackets
    subtracted (their printed numbers are positive; the total is the printed sales less the printed costs)."""
    runs: list = []                                   # [sign, first, last]
    for j in sorted(members):
        sg = (-1 if rows[j].flipped else 1) * (-1 if total_flipped else 1)
        if runs and runs[-1][0] == sg and j == runs[-1][2] + 1:
            runs[-1][2] = j
        else:
            runs.append([sg, j, j])
    out = ""
    for k, (sg, a, b) in enumerate(runs):
        term = f"SUM({col}{base + a}:{col}{base + b})" if b > a else f"{col}{base + a}"
        out += (("-" if sg < 0 else ("+" if k else "")) + term)
    return out


def _spread_rows(spread: dict, key: str, fc) -> list:
    """The rows of the Spread tab that a figure is made of."""
    if len(fc.rows) > 1 and fc.page in spread["base"]:
        at = [spread["base"][fc.page] + i for i in fc.rows]
        held = {r: v for (_, _, y), vs in spread["held"].items() if y == fc.year for v, r in vs}
        return at if abs(sum(held.get(r, 0) for r in at) - fc.value) <= 1e-9 * abs(fc.value) else []
    at = _spread_row(spread, key, fc)
    return [at] if at else []


def _spread_row(spread: dict, key: str, fc) -> int | None:
    """The row of the Spread tab that holds this figure. One page can print the same words twice ("Borrowings", non-current and current),
    and researched statements have neither page nor printed label: then the line itself or the figure says which row it is."""
    if key in spread["keys"]:
        return spread["keys"][key]
    held = spread["held"].get((fc.page, fc.label, fc.year), ())
    return next((r for v, r in held if fc.value is not None and abs(abs(v) - abs(fc.value)) <= 1e-9 * abs(v)), None) or spread["loc"].get((fc.page, fc.label))


def write_spread(ws, fin: Financials, row: int = 3) -> dict:
    """Spread tab: every printed line of each statement page, years across. Line items are blue inputs (the page, the
    row as printed, the confidence and every reading in a cell note; yellow when unsure). A total that adds up from the
    lines above it is a live SUM of them, with the printed total kept beside it as an input and a check that the two
    agree; a total that does not add up as read stays the printed number, yellow, and says so. The original label is
    kept next to the standard line it was mapped to; lines that match no standard line are marked as such."""
    from openpyxl.comments import Comment
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter as L
    from meshpool_harness import scanread as SR
    from engines.sheets import builder as B
    wb = ws.parent
    n = len(fin.years)
    ycol = {y: L(3 + i) for i, y in enumerate(fin.years)}
    pcol = {y: L(3 + n + i) for i, y in enumerate(fin.years)}
    src = L(3 + 2 * n)
    ncols = 3 + 2 * n
    unit = f"{fin.currency + ' ' if fin.currency else ''}{fin.unit_words or 'units'}"
    B.title(ws, f"Spread of the statements read from {Path(fin.path).name} (amounts in {unit}). Blue: read from the page. "
                f"Black: formula. Yellow: hard to read or does not add up.", 1)
    B.header(ws, row, ["Line as printed", "Standard line"] + [f"FY{y}A" for y in fin.years]
             + [f"FY{y} total as printed" for y in fin.years] + ["Source and notes"])
    B.freeze(ws, f"C{row + 1}")
    yellow = PatternFill("solid", fgColor="FFF2A8")
    r = row + 1
    loc: dict = {}
    base_of: dict = {}                              # page -> the row of its first printed line
    keys, held = {}, {}                             # line -> row of researched statements; (page, label, year) -> [(figure, row)]
    formula_rows: list = []
    flagged_totals: list = []
    unmapped_lines = 0
    for p in sorted(fin.pages, key=lambda x: x.index):
        if p.kind not in ("pl", "bs", "cf") or not p.rows:
            continue
        cmap: dict = {}
        for c, y in year_columns(p.columns).items():
            if y and y in ycol and y not in cmap:
                cmap[y] = c
        if not cmap:
            continue
        st = SR.stmt_of(p)
        styles = {c: N.column_style([x.cells[c].pick for x in p.rows if c < len(x.cells) and x.cells[c].pick]) for c in cmap.values()}
        B.section(ws, r, f"{LINE_KIND[p.kind].capitalize()} (page {p.index + 1})", ncols)
        r += 1
        base = base_of[p.index + 1] = r
        members: dict = {}
        for i, sr in enumerate(st.rows):
            if SC.row_kind(sr) != "total":
                continue
            cols = [c for c in cmap.values() if c < len(sr.vals) and sr.vals[c] is not None]
            for c0 in cols[:1]:
                m = SC.foot_members(st.rows, i, c0, also=tuple(cols[1:]))
                if m and all(abs(sum((st.rows[j].vals[c] if c < len(st.rows[j].vals) and st.rows[j].vals[c] is not None else 0) for j in m)
                                 - sr.vals[c]) <= SC._tol(sr.vals[c]) for c in cols):
                    members[i] = m
        for i, pr in enumerate(p.rows):
            rr = base + i
            ws.cell(row=rr, column=1, value=pr.label)
            vals = [(y, c, pr.cells[c]) for y, c in cmap.items() if c < len(pr.cells) and pr.cells[c].pick]
            is_total = SC.row_kind(st.rows[i]) == "total" and any(v is not None for k in range(i) for v in st.rows[k].vals)
            if not vals:
                ws.cell(row=rr, column=1).font = Font(name=ws.cell(row=rr, column=1).font.name, bold=True)
                continue
            role = SC.role_of(pr.label)
            key = _key_for(role, p.kind)
            ws.cell(row=rr, column=2, value=LINE[key][0] if key in LINE else ("(not mapped)" if not is_total else "(subtotal, not a DCF line)"))
            if key is None and not is_total:
                unmapped_lines += 1
            loc.setdefault((p.index + 1, pr.label), rr)
            notes: list = []
            for y, c, cell in vals:
                num = N.parse(cell.pick, styles[c])
                if num is None:
                    ws[f"{ycol[y]}{rr}"] = _show(cell.pick)
                    notes.append(f"FY{y}: not a number as read ({_show(cell.pick)})")
                    continue
                held.setdefault((p.index + 1, pr.label, y), []).append((num.value, rr))
                fmt = "num2" if key == "eps" else "int"
                ref = f"{ycol[y]}{rr}"
                note = f"{_how(p, cell)}\nPage {p.index + 1}, row as printed: {pr.label}\nConfidence: " + FCell(
                    key or "", y, num.value, cell.status, "", cell.why).confidence + (
                    f"\nReadings: {', '.join(dict.fromkeys(_show(a) for a in cell.alts()))}" if len(set(cell.alts())) > 1 else "")
                if i in members:
                    pref = f"{pcol[y]}{rr}"
                    B.input_cell(ws, pref, num.value, fmt)
                    ws[pref].comment = Comment("Printed total, kept to check the sum.\n" + note, "meshpool")
                    expr = _sum_expr(ycol[y], base, members[i], st.rows, st.rows[i].flipped)
                    B._f(ws, ref, expr, fmt, total=True)
                    if cell.status == "unsure":
                        ws[pref].fill = yellow
                        ws[pref].comment = Comment("UNSURE. " + ws[pref].comment.text, "meshpool")
                else:
                    B.input_cell(ws, ref, num.value, fmt)
                    if is_total:
                        ws[ref].font = Font(name=ws[ref].font.name, bold=True, color=ws[ref].font.color)
                    if cell.status == "unsure":
                        ws[ref].fill = yellow
                        note = "UNSURE. " + note
                    ws[ref].comment = Comment(note, "meshpool")
            if i in members:
                formula_rows.append((p.index + 1, pr.label, rr, [y for y, _, _ in vals]))
                notes.append(f"adds up from {len(members[i])} lines above; page {p.index + 1}")
            elif is_total and vals:
                flagged_totals.append((p.index + 1, pr.label))
                notes.append(f"page {p.index + 1}: this total does not add up from the lines above as read; the printed number is kept")
            else:
                notes.append(f"page {p.index + 1}")
            ws[f"{src}{rr}"] = "; ".join(notes)
        r = base + len(p.rows) + 1
    if not loc and fin.cells:                    # statements researched by the agent, not scanned: spread each line it gave
        B.section(ws, r, "Statements as researched (each line with its source)", ncols)
        r += 1
        for st_ in ("pl", "bs", "cf"):
            for key, lab_, kind_ in LINES:
                if kind_ != st_ or key not in fin.cells or not any(c.value is not None for c in fin.cells[key].values()):
                    continue
                first = sorted(fin.cells[key].values(), key=lambda c: (c.page, c.year))[0]
                ws.cell(row=r, column=1, value=first.label or lab_)
                ws.cell(row=r, column=2, value=LINE[key][0] if key in LINE else lab_)
                for y in fin.years:
                    fc = fin.cell(key, y)
                    if fc is not None and fc.value is not None:
                        B.input_cell(ws, f"{ycol[y]}{r}", fc.value, "num2" if key == "eps" else "int")
                ws[f"{src}{r}"] = "; ".join(dict.fromkeys(str(c.source) for c in fin.cells[key].values() if c.source))[:300]
                keys[key] = loc[(first.page, first.label)] = r
                r += 1
    if "Checks" in wb.sheetnames:
        for pg, lab, rr, ys in formula_rows:
            terms = "+".join(f"ABS({ycol[y]}{rr}-{pcol[y]}{rr})" for y in ys)
            B.add_check(wb, f"Spread page {pg}: {lab} adds up to the printed total", "=" + terms, sheet=ws.title)
    ws.column_dimensions["A"].width = 46
    ws.column_dimensions["B"].width = 30
    for c in list(ycol.values()) + list(pcol.values()):
        ws.column_dimensions[c].width = 14
    ws.column_dimensions[src].width = 60
    return {"loc": loc, "base": base_of, "keys": keys, "held": held, "ycol": ycol, "sheet": ws.title, "formula_rows": len(formula_rows), "flagged_totals": flagged_totals,
            "unmapped_lines": unmapped_lines, "next_row": r}


BREAKDOWN = "Revenue breakdown"


def breakdown_pages(fin: Financials) -> list:
    """The read notes pages that break revenue down (the revenue note, segment reporting), with a table."""
    from meshpool_harness.scanread import REVENUE_NOTE
    def heading(p) -> str:
        """Its title, the note heading from the title strip, and a first line that is a numbered note heading ("36
        Segment reporting"); not the lines under it (Edita: "Charged to cost of sales" under the fixed asset note,
        "Average sales growth rate" under goodwill), and never "cost of sales"."""
        first = (p.rows[0].label or "") if p.rows else ""
        h = " ".join([p.title or "", getattr(p, "note_title", "") or "", first if re.match(r"\s*\d{1,2}\b", first) else ""])
        return re.sub(r"(?i)cost of sales|sales growth", "", h)
    return [p for p in sorted(getattr(fin, "pages", None) or [], key=lambda x: x.index)
            if (p.kind == "notes" or getattr(p, "note_title", "")) and p.rows and REVENUE_NOTE.search(heading(p))]


def _grouped_heads(p, cols: list) -> list:
    """Column headings of a table whose years repeat in groups (Edita's segment note: revenue, gross profit and
    operating profit, each 2025 and 2024): the group names printed above the table, read as lines without numbers,
    go in front of the years ("Revenue 2025"). As printed when the groups cannot be told for sure."""
    n = len(cols)
    seq = [c for c in cols if c]
    if n < 4 or len(set(seq)) == len(seq):
        return cols
    width = next((w for w in range(1, n // 2 + 1) if n % w == 0 and cols == cols[:w] * (n // w)), 0)
    if not width:
        return cols
    k = n // width
    names = []
    for r in p.rows:
        if any(c.pick for c in r.cells):
            break                                   # the table's numbers start: the group names are above them
        lab = (r.label or "").strip()
        if lab and not re.match(r"\d{1,2}\b", lab):
            names.append(lab)
    if len(names) < k:
        return cols
    return [f"{names[i // width]} {c}" for i, c in enumerate(cols)]


NOTES_TAB = "Notes"


def notes_pages(fin: Financials) -> list:
    """The other notes pages read with a table of numbers (borrowings and their maturities, leases, fixed assets,
    provisions, tax): the build takes them from here instead of reading the report again (0.0.35 live run: the agent
    downloaded the report and read its debt notes again, about seven minutes)."""
    rev = {id(p) for p in breakdown_pages(fin)}
    return [p for p in sorted(getattr(fin, "pages", None) or [], key=lambda x: x.index)
            if (p.kind == "notes" or getattr(p, "note_title", "")) and id(p) not in rev and p.rows
            and any(c.pick and N.parse(c.pick) is not None for r in p.rows for c in r.cells)]


def write_notes(ws, fin: Financials, row: int = 3) -> int:
    """Notes tab: every other note table read, as printed, each under its heading and page."""
    return write_breakdown(ws, fin, row, pages=notes_pages(fin),
                           head="Notes to the statements, as printed (each table with its page). Blue: read from "
                                "the page. Yellow: hard to read.")


def write_breakdown(ws, fin: Financials, row: int = 3, pages: list | None = None, head: str = "") -> int:
    """Revenue breakdown tab: each revenue or segment note table as printed (by product, segment, market or customer),
    its own columns across, blue inputs with the page and the reading in a cell note, yellow when unsure. The model's
    revenue build links to these lines. Returns the next free row."""
    from openpyxl.comments import Comment
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter as L
    from engines.sheets import builder as B
    from meshpool_harness.scanread import REVENUE_NOTE
    yellow = PatternFill("solid", fgColor="FFF2A8")
    unit = f"{fin.currency + ' ' if fin.currency else ''}{fin.unit_words or 'units'}"
    if row <= 3:
        B.title(ws, head or "Revenue breakdown from the notes, as printed. Blue: read from the page. Yellow: hard to "
                "read.", 1)
    r = row
    widest = 2
    for p in (breakdown_pages(fin) if pages is None else pages):
        cols = list(p.columns) or [f"Column {i + 1}" for i in range(max(len(x.cells) for x in p.rows))]
        cols = _grouped_heads(p, [str(c) for c in cols])
        widest = max(widest, len(cols) + 2)
        hd = (lambda t: REVENUE_NOTE.search(t)) if pages is None else (lambda t: re.match(r"\s*\d{1,2}\b", t))
        name = next((t for t in (getattr(p, "note_title", ""), p.title, p.rows[0].label if p.rows else "")
                     if t and hd(t)), getattr(p, "note_title", "") or p.title)
        B.section(ws, r, f"{name} ({Path(fin.path).name}, page {p.index + 1}; amounts in {p.units or unit})",
                  len(cols) + 2)
        r += 1
        B.header(ws, r, ["Line as printed"] + [str(c) for c in cols] + ["Source"])
        r += 1
        styles = {c: N.column_style([x.cells[c].pick for x in p.rows if c < len(x.cells) and x.cells[c].pick])
                  for c in range(len(cols))}
        for pr in p.rows:
            ws.cell(row=r, column=1, value=pr.label)
            got = False
            for c in range(len(cols)):
                if c >= len(pr.cells) or not pr.cells[c].pick:
                    continue
                cell = pr.cells[c]
                ref = f"{L(2 + c)}{r}"
                num = N.parse(cell.pick, styles[c])
                if num is None:
                    ws[ref] = _show(cell.pick)
                    continue
                got = True
                B.input_cell(ws, ref, num.value, "int")
                note = f"{_how(p, cell)}\nPage {p.index + 1}, row as printed: {pr.label}"
                if cell.status == "unsure":
                    ws[ref].fill = yellow
                    note = "UNSURE. " + note
                ws[ref].comment = Comment(note, "meshpool")
            if not got:
                ws.cell(row=r, column=1).font = Font(name=ws.cell(row=r, column=1).font.name, bold=True)
            else:
                ws.cell(row=r, column=len(cols) + 2, value=f"page {p.index + 1}")
            r += 1
        r += 1
    ws.column_dimensions["A"].width = 46
    for i in range(2, widest + 1):
        ws.column_dimensions[L(i)].width = 14
    return r


RECON_LABEL = "Reconciling item to the cash flow's closing cash"


def _cash_items(fin: Financials, spread: dict | None, wb) -> list | None:
    """The printed lines that take balance-sheet cash to the cash flow's closing cash, when the two differ: the lines
    printed under the closing cash (Oriental Weavers: cash, plus treasury bills, less those due after three months, =
    closing cash). [(label, {year: spread formula})]; [] when the two agree in every year; None when they differ and
    the statements do not print a breakdown that explains it to the unit (the Checks tab then shows the gap)."""
    years = [y for y in fin.years if fin.value("cash", y) is not None and fin.value("cash_end", y) is not None]
    tol = lambda v: max(1.0, 1e-7 * abs(v))  # noqa: E731 - half a unit as printed, rounded up
    if not any(abs(fin.value("cash_end", y) - fin.value("cash", y)) > tol(fin.value("cash", y)) for y in years):
        return []
    if not spread or spread.get("sheet") not in wb.sheetnames:
        return None
    sp, ycol = wb[spread["sheet"]], spread["ycol"]
    fc = next((fin.cell("cash_end", y) for y in years), None)
    at = _spread_row(spread, "cash_end", fc) if fc else None
    bs_at = {y: _spread_row(spread, "cash", fin.cell("cash", y)) for y in years}
    if not at or not all(bs_at.values()) or not all(y in ycol for y in years):
        return None
    od = _overdraft_item(fin, sp, ycol, years, tol, spread["sheet"])
    if od:                                    # IFRS: the cash flow's cash is net of bank overdrafts repayable on demand
        return od
    rows = []
    for r in range(at + 1, at + 10):          # the lines printed under the closing cash, not standard lines
        if sp.cell(r, 2).value != "(not mapped)":
            break
        rows.append(r)

    def num(r, y):
        v = sp[f"{ycol[y]}{r}"].value
        return v if isinstance(v, (int, float)) else 0.0
    for k in range(len(rows), 1, -1):         # rows[:k] add up to the closing cash (a repeated total line dropped)
        comp = rows[:k]
        if all(abs(sum(num(r, y) for r in comp) - fin.value("cash_end", y)) <= tol(fin.value("cash_end", y))
               for y in years):
            break
        if all(abs(num(comp[-1], y) - fin.value("cash_end", y)) <= tol(fin.value("cash_end", y)) for y in years) \
                and all(abs(sum(num(r, y) for r in comp[:-1]) - fin.value("cash_end", y)) <= tol(fin.value("cash_end", y))
                        for y in years):
            comp = comp[:-1]
            break
    else:
        return None
    lab = lambda r: str(sp.cell(r, 1).value or "").strip()  # noqa: E731
    cash_r = next((r for r in comp if re.search(r"\bcash\b", lab(r), re.I)
                   and not re.search(r"treasury|bill|deposit|overdraft|restricted", lab(r), re.I)), None)
    if cash_r is None or len(comp) < 2:
        return None
    q = f"'{spread['sheet']}'"
    items = [(f"{RECON_LABEL}: {lab(r)} (page {fc.page}, as printed)", {y: f"={q}!{ycol[y]}{r}" for y in years})
             for r in comp if r != cash_r]
    if any(abs(num(cash_r, y) - fin.value("cash", y)) > tol(fin.value("cash", y)) for y in years):
        items.append((f"{RECON_LABEL}: cash in the cash-flow note less balance-sheet cash (both printed; the "
                      "statements do not explain the difference, often an allowance for credit losses on bank balances)",
                      {y: f"={q}!{ycol[y]}{cash_r}-{q}!{ycol[y]}{bs_at[y]}" for y in years}))
    return items


def _overdraft_item(fin, sp, ycol, years, tol, sheet) -> list | None:
    """[(label, {year: formula})] when balance-sheet cash less a bank overdraft line on the Spread tab is the cash
    flow's closing cash in every year (IAS 7.8: overdrafts repayable on demand are part of cash in the cash flow).
    0.0.34: a food maker's Checks tab went red for this in both years though the statements tie to the unit."""
    for r in range(1, sp.max_row + 1):
        if not re.search(r"\boverdrafts?\b", str(sp.cell(r, 1).value or ""), re.I):
            continue
        vals = {y: sp[f"{ycol[y]}{r}"].value for y in years}
        if not all(isinstance(v, (int, float)) for v in vals.values()):
            continue
        if all(abs(fin.value("cash", y) - abs(vals[y]) - fin.value("cash_end", y)) <= tol(fin.value("cash_end", y))
               for y in years):
            q = f"'{sheet}'"
            return [(f"{RECON_LABEL}: less bank overdrafts (part of cash in the cash flow statement, IAS 7)",
                     {y: f"=-ABS({q}!{ycol[y]}{r})" for y in years})]
    return None


def write_historicals(ws, fin: Financials, row: int = 3, spread: dict | None = None) -> dict:
    """Historicals tab: one row per standard line, years across, every number a blue input with a comment (source and
    flags); unsure cells are yellow and say so; derived lines are formulas."""
    from openpyxl.comments import Comment
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    from engines.sheets import builder as B
    wb = ws.parent
    cols = [get_column_letter(2 + i) for i in range(len(fin.years))]
    src = get_column_letter(2 + len(fin.years))
    unit = f"{fin.currency + ' ' if fin.currency else ''}{fin.unit_words or 'units'}"
    B.title(ws, f"Historical financial statements read from {Path(fin.path).name} (amounts in {unit})", 1)
    printed = get_column_letter(3 + len(fin.years))
    B.header(ws, row, ["Line item"] + [f"FY{y}A" for y in fin.years] + ["Source", "As printed in the document"])
    B.freeze(ws, f"B{row + 1}")
    yellow = PatternFill("solid", fgColor="FFF2A8")
    r = row + 1
    where: dict = {}
    names: dict = {}
    recon_rows: list = []
    cash_tie = None                                    # True: ties (with the printed items), False: a gap stands
    cash_ok: set = set()                               # years that tie when others do not
    for st in ("pl", "bs", "cf"):
        B.section(ws, r, {"pl": "Income statement", "bs": "Balance sheet", "cf": "Cash flow statement"}[st], len(cols) + 2)
        r += 1
        for key, lab, kind in LINES:
            if kind != st or key not in fin.cells:
                continue
            ws.cell(row=r, column=1, value=lab)
            where[key] = r
            pages = sorted({c.page for c in fin.cells[key].values()})
            for c, y in zip(cols, fin.years):
                fc = fin.cell(key, y)
                if fc is None or fc.value is None:
                    continue
                fmt = "num2" if key == "eps" else "int"
                at = spread and _spread_rows(spread, key, fc)
                if at and y in spread["ycol"]:
                    # several reports merged: page 9 "Revenue" of an older report is another report's page 9 too.
                    # Link only to a Spread cell that holds this very number (0.0.34: FY2020-21 revenue showed 0)
                    other = Path(str(fin.path)).name
                    if fc.source and ".pdf" in fc.source.lower() and other not in fc.source:
                        at = None                  # the cell came from another report merged in: its own value
                if at and y in spread["ycol"]:
                    B._f(ws, f"{c}{r}", "=" + "+".join(f"{B._q(spread['sheet'])}!{spread['ycol'][y]}{q}" for q in at), fmt)
                else:
                    B.input_cell(ws, f"{c}{r}", fc.value, fmt)
                note = f"{fc.source}\nPage {fc.page}, row as printed: {fc.label}\nConfidence: {fc.confidence}" + (
                    f"\nReadings: {', '.join(fc.alts)}" if len(fc.alts) > 1 else "") + "".join(
                    f"\nRestated: {x['before']:,.10g} in {x['file_before']}, page {x['page_before']}" for x in fin.restated if (x["key"], x["year"]) == (key, y))
                if fc.unsure:
                    ws[f"{c}{r}"].fill = yellow
                    note = "UNSURE. " + note
                ws[f"{c}{r}"].comment = Comment(note, "meshpool")
                nm = f"h_{key}_{y}"
                B.define_name(wb, nm, f"{B._q(ws.title)}!${c}${r}")
                names[(key, y)] = nm
            first = sorted(fin.cells[key].values(), key=lambda c: (c.page, c.year))[0]
            ws[f"{printed}{r}"] = first.label
            flags = [f"FY{c.year}: {c.source}" for c in fin.cells[key].values() if c.unsure]
            files: dict = {}
            for fc in fin.cells[key].values():
                files.setdefault(fc.file, set()).add(fc.page)
            told = "; ".join(f"{f or Path(str(fin.path)).name} page{'s' if len(ps) != 1 else ''} {', '.join(map(str, sorted(ps)))}" for f, ps in sorted(files.items()))
            ws[f"{src}{r}"] = (told if len(files) > 1 else f"scanned page{'s' if len(pages) != 1 else ''} {', '.join(map(str, pages))}") + (
                "; UNSURE " + "; ".join(flags) if flags else "") + "".join(
                f"; not in it: {u['label']}, page {u['page']}, listed below" for u in fin.unmapped if u.get("key") == key)
            r += 1
        if st == "cf" and "cash" in where and "cash_end" in where:
            recon = _cash_items(fin, spread, wb)
            if recon:                          # the printed bridge from balance-sheet cash to the closing cash
                for lab_, fs_ in recon:
                    ws.cell(row=r, column=1, value=lab_)
                    for c, y in zip(cols, fin.years):
                        if y in fs_:
                            B._f(ws, f"{c}{r}", fs_[y], "int")
                    ws[f"{src}{r}"] = "Printed under the closing cash on the cash flow (Spread tab)"
                    recon_rows.append(r)
                    r += 1
            if recon is None:                  # IAS 7: cash less bank overdrafts in every year (merged years too)
                yrs = [y for y in fin.years if fin.value("cash", y) is not None and fin.value("cash_end", y) is not None]
                od = {y: fin.value("overdraft", y) for y in yrs}
                ties = [y for y in yrs if od[y] is not None and abs(fin.value("cash", y) - od[y] - fin.value("cash_end", y))
                        <= max(1.0, 1e-6 * abs(fin.value("cash", y)))]
                od = {y: od[y] for y in ties}           # a year that still does not tie keeps its failed check
                if ties and fin.years[-1] in ties:
                    ws.cell(row=r, column=1, value=f"{RECON_LABEL}: less bank overdrafts (part of cash in the cash flow "
                                                   "statement, IAS 7)")
                    for c, y in zip(cols, fin.years):
                        if y in od:
                            B.input_cell(ws, f"{c}{r}", -od[y], "int")
                    ws[f"{src}{r}"] = "Balance sheet: bank overdrafts (also in short-term borrowings)"
                    recon_rows.append(r)
                    r += 1
                    recon = [] if len(ties) == len(yrs) else None
                    cash_ok = set(ties)
            cash_tie = recon is not None
        r += 1
    # derived lines
    B.section(ws, r, "Derived", len(cols) + 2)
    r += 1
    eb = ebitda_route(where.keys())
    for key, lab, expr in ((("ebitda",) + eb) if eb else (None, "", "{none}"),
                           ("total_debt", "Total borrowings (short-term + long-term)", "={short_debt}+{long_debt}")):
        need = re.findall(r"\{(\w+)\}", expr)
        if key is None or not all(k in where for k in need):
            continue
        ws.cell(row=r, column=1, value=lab)
        where[key] = r
        for c, y in zip(cols, fin.years):
            # 0.0.34 (Edita FY2020-21): right-of-use depreciation is optional by year; where it is blank the D&A line
            # is the combined figure (or there were no leases), so N() of the blank adds nothing
            if any(fin.value(k, y) is None for k in need if k != "rou_da"):
                continue
            e = re.sub(r"\{(\w+)\}", lambda m: f"N({c}{where[m.group(1)]})", expr)
            B._f(ws, f"{c}{r}", e, "usd")
            B.define_name(wb, f"h_{key}_{y}", f"{B._q(ws.title)}!${c}${r}")
            names[(key, y)] = f"h_{key}_{y}"
        ws[f"{src}{r}"] = "Derived from the lines above"
        r += 1
    for key, lab, num, den in (("gross_margin", "Gross margin", "gross_profit", "revenue"),
                               ("operating_margin", "Operating margin", "operating_income", "revenue"),
                               ("ebitda_margin", "EBITDA margin", "ebitda", "revenue"),
                               ("net_margin", "Net margin", "net_income", "revenue")):
        if num not in where or den not in where:
            continue
        ws.cell(row=r, column=1, value=lab)
        for c, y in zip(cols, fin.years):
            if fin.value(den, y) is None or (num != "ebitda" and fin.value(num, y) is None):
                continue
            B._f(ws, f"{c}{r}", f'=IF(N({c}{where[den]})=0,"",N({c}{where[num]})/N({c}{where[den]}))', "pct")
        ws[f"{src}{r}"] = f"{lab} = {FRIENDLY.get(num, num)} / {FRIENDLY.get(den, den)}, by formula"
        r += 1
    for key, lab, base_key in (("revenue_growth", "Revenue growth", "revenue"), ("net_income_growth", "Profit growth", "net_income")):
        if base_key not in where:
            continue
        ws.cell(row=r, column=1, value=lab)
        for k, (c, y) in enumerate(zip(cols, fin.years)):
            if k and fin.value(base_key, y) is not None and fin.value(base_key, fin.years[k - 1]) is not None:
                pc = cols[k - 1]
                B._f(ws, f"{c}{r}", f'=IF(N({pc}{where[base_key]})=0,"",N({c}{where[base_key]})/N({pc}{where[base_key]})-1)', "pct")
        ws[f"{src}{r}"] = f"Year-on-year change in {FRIENDLY.get(base_key, base_key)}, by formula"
        r += 1
    u = fin.unsure_cells()
    confirm = None
    if u:
        r += 1
        B.section(ws, r, "Check before sending: numbers that were hard to read", len(cols) + 2)
        r += 1
        # one blue input per number: 1 once it is checked against the page. The Checks tab counts those still at 0
        # (a count typed into the check, "=48", could never clear and kept the master check red)
        for i_, t_ in enumerate(("Number to confirm (page)", "Readings", "Confirmed (1 = checked against the page)")):
            ws.cell(row=r, column=1 + i_, value=t_).font = Font(name=B.FONT, bold=True)
        r += 1
        first = r
        for c in u:
            ws.cell(row=r, column=1, value=f"{FRIENDLY.get(c.key) or c.label} FY{c.year} (page {c.page})")
            ws.cell(row=r, column=2, value=" or ".join(c.alts) if c.alts else "")
            B.input_cell(ws, f"C{r}", 0, "int")
            ws.cell(row=r, column=3 + len(fin.years), value=c.label)
            r += 1
        confirm = f"{B._q(ws.title)}!C{first}:C{r - 1}"
    if fin.restated:
        r = _write_restated(ws, fin, r + 1, where, dict(zip(fin.years, cols)), src)
    if fin.unmapped:
        r += 1
        B.section(ws, r, "Lines that were not matched to a standard line (as printed, not used in the DCF)", len(cols) + 2)
        r += 1
        for um in fin.unmapped:
            ws.cell(row=r, column=1, value=um["label"])
            for c, y in zip(cols, fin.years):
                if y in um["values"]:
                    ws[f"{c}{r}"] = um["values"][y]
            ws[f"{src}{r}"] = f"page {um['page']}: {um['why']}" + ("; UNSURE" if um["unsure"] else "")
            r += 1
    ws.column_dimensions["A"].width = 52
    for c in cols:
        ws.column_dimensions[c].width = 14
    ws.column_dimensions[src].width = 60
    ws.column_dimensions[printed].width = 44
    return {"rows": where, "cols": dict(zip(fin.years, cols)), "names": names, "next_row": r + 2,
            "recon_rows": recon_rows, "cash_tie": cash_tie, "cash_ok": cash_ok, "confirm": confirm}


def _write_restated(ws, fin: Financials, r: int, where: dict, ycol: dict, src: str) -> int:
    """The figures that a later report prints otherwise: before, now and where each stands."""
    from openpyxl.styles import Alignment, Font
    from engines.sheets import builder as B
    n = len(ycol) + 3
    B.section(ws, r, "Restated: figures that the later report prints otherwise (the later one is used)", n)
    r += 1
    for c, t in (("A", "Line and year"), ("B", "Before"), ("C", "Now"), (src, "Where each is printed")):
        if c != src or src > "C":
            ws[f"{c}{r}"] = t
            ws[f"{c}{r}"].font = Font(name=B.FONT, bold=True)
            ws[f"{c}{r}"].alignment = Alignment(horizontal="right" if t in ("Before", "Now") else "left")
    for x in fin.restated:
        r += 1
        fmt = "num2" if x["key"] == "eps" or not float(x["before"]).is_integer() else "int"
        ws[f"A{r}"] = f"{x['line']}, FY{x['year']}"
        B.input_cell(ws, f"B{r}", x["before"], fmt)
        if x["key"] in where and fin.value(x["key"], x["year"]) == x["now"]:
            B._f(ws, f"C{r}", f"={ycol[x['year']]}{where[x['key']]}", fmt)
        else:
            B.input_cell(ws, f"C{r}", x["now"], fmt)
        ws[f"{src}{r}"] = (f"Before: {x['file_before']}, page {x['page_before']}. Now: {x['file_now']}, page {x['page_now']}."
                           + ("" if x["sure"] else " One of the two was hard to read, so this may be a misreading: check it against the page."))
    return r + 1


def how_to_read(wb, fin: Financials) -> None:
    """A short note on the first tab: what the colours mean and what to do about the yellow cells."""
    from openpyxl.styles import Alignment, Font
    c = wb["Cover"]
    r = c.max_row + 2
    c.cell(row=r, column=2, value="How to read this").font = Font(bold=True, size=12)
    lines = ["Blue numbers were taken from your document. The page they came from is noted beside each one.",
             "Black numbers are formulas. They change by themselves if you change a blue number.",
             "Yellow cells were hard to read. Please check them against the page shown, then type the right number over them.",
             "The Checks tab should show OK on every line. If one does not, a number on that statement was probably misread."]
    for k, t in enumerate(lines, start=1):
        cell = c.cell(row=r + k, column=2, value=t)
        cell.alignment = Alignment(wrap_text=False)
    n = len(fin.unsure_cells())
    if n:
        c.cell(row=r + len(lines) + 1, column=2, value=fin.reply_note()).font = Font(bold=True, color="9C5700")


_FIN_FIRMS = (   # (words in the industry given, Damodaran's industry): the first that matches
    (r"non.?bank|lend|leasing|microfinance|consumer financ|mortgage financ|factoring|diversified financ|"
     r"financial serv|financial svcs|nbfi", "Financial Svcs. (Non-bank & Insurance)"),
    (r"invest\w* bank|brokerage|securities|broker", "Brokerage & Investment Banking"),
    (r"asset manag|investment manag|fund manag|wealth manag", "Investments & Asset Management"),
    (r"reinsur", "Reinsurance"),
    (r"insur|takaful", "Insurance (General)"),
    (r"\bbank", "Banks (Regional)"),
)


def financial_industry(industry) -> str | None:
    """Damodaran's financial industry for a lender, bank, broker, asset manager or insurer named in free text, or None.
    "Diversified financial services (investment banking + non-bank lending)" (CI Capital) matched no industry, was
    valued on the whole market and so by EBITDA and free cash flow to the firm, the wrong method for a lender."""
    import re as _re
    low = str(industry or "").strip().lower()
    if not low:
        return None
    from engines.valuation import fetchers as _VF
    if _VF.industry_matched(low):
        name = _VF.industry_row(low)[0]
        return name if any(name == lab for _, lab in _FIN_FIRMS) or name == "Bank (Money Center)" else None
    for rx, lab in _FIN_FIRMS:
        if _re.search(rx, low):
            return lab
    return None


class NoRevenue(ValueError):
    """The statements gave no revenue for any year: the caller answers with what to pass instead (financials)."""


def _with_years(fin: Financials, years: list) -> Financials:
    """A copy of the statements limited to `years` (the cells of the other years left out)."""
    import copy as _copy
    out = _copy.copy(fin)
    out.years = list(years)
    out.cells = {k: {y: c for y, c in d.items() if y in years} for k, d in fin.cells.items()}
    out.notes = list(fin.notes)
    return out


def _why_no_years(fin: Financials) -> str:
    """What the reader said about the pages (no OCR and no vision model, no year in the headings): without it the user
    was only told nothing could be read (0.0.32 audit)."""
    notes = [n for n in dict.fromkeys(fin.notes or []) if n][:4]
    return (". What the reader found: " + " ".join(n.rstrip(".") + "." for n in notes) if notes else ".") + ENGLISH_ARABIC


ENGLISH_ARABIC = " Statements are read in English and Arabic; the figures of a report in another language have to be given."


def build_spread(fin: Financials, out_path: str | Path, company: str = "") -> dict:
    """A workbook with the spread only: Spread (line items as blue inputs with their source page, totals as formulas),
    Historicals (standard lines linked to the spread, margins and growth by formula) and Checks (each total against the
    printed total, the balance sheet balance, and a count of the numbers that were hard to read)."""
    from engines.sheets import builder as B
    if not fin.years:
        raise ValueError("no statement years were read, so there is nothing to spread" + _why_no_years(fin))
    wb = B.banker_workbook(f"{company or Path(fin.path).stem}: spread of the financial statements",
                           f"Read from {Path(fin.path).name}. Blue cells were read from the page; black cells are formulas.",
                           middle=("Spread", "Historicals"))
    spread = write_spread(wb["Spread"], fin, 3)
    hist = write_historicals(wb["Historicals"], fin, 3, spread)
    if breakdown_pages(fin):                          # the revenue and segment notes, next to the spread
        write_breakdown(wb.create_sheet(BREAKDOWN, wb.sheetnames.index("Spread") + 1), fin, 3)
    if notes_pages(fin):                              # the other notes the model is built from, after the history
        write_notes(wb.create_sheet(NOTES_TAB, wb.sheetnames.index("Historicals") + 1), fin, 3)
    _balance_checks(wb, fin, hist)
    how_to_read(wb, fin)
    for ws in wb.worksheets:                          # borrowings in EGP read "$2,000"
        _in_currency(ws, fin.currency, labels=False)
    from meshpool_harness import fsio as _FS
    _FS.save_office(wb, out_path)                     # never a half-written file under the user's name
    return {"path": str(out_path), "unsure": [c.__dict__ for c in fin.unsure_cells()], "note": fin.reply_note(),
            "historicals": hist, "spread": spread}


CHECKS_RED = "The Checks tab shows ERROR (its master check is red)"


def _balance_checks(wb, fin: Financials, hist: dict) -> list:
    """The checks on the statements as read: the balance sheet balances, the cash flow's closing cash is the balance
    sheet's (with the printed reconciling items), and the hard-to-read numbers are confirmed (a REVIEW until each is
    set to 1, not an arithmetic ERROR). Returns the labels of the checks the numbers as read already fail, so the
    Cover can say so first: a workbook must not go out with its master check red and nothing in front saying why."""
    from engines.sheets import builder as B
    rows, cols = hist["rows"], hist["cols"]
    red = []
    tol = (wb["Checks"]["I3"].value if "check_tolerance" in wb.defined_names else None) or 0.01
    for y in fin.years:
        c = cols[y]
        if "total_assets" in rows and "total_liab_equity" in rows and fin.value("total_assets", y) is not None \
                and fin.value("total_liab_equity", y) is not None:
            lab = f"Historicals FY{y}: total assets equal total liabilities and equity"
            B.add_check(wb, lab, f"=Historicals!{c}{rows['total_assets']}-Historicals!{c}{rows['total_liab_equity']}")
            if abs(fin.value("total_assets", y) - fin.value("total_liab_equity", y)) > tol:
                red.append(lab)
        if "cash" in rows and "cash_end" in rows and fin.value("cash", y) is not None \
                and fin.value("cash_end", y) is not None:
            rec = hist.get("recon_rows") or []
            lab = (f"Historicals FY{y}: closing cash on the cash flow equals balance-sheet cash"
                   + (" plus the printed reconciling items" if rec else ""))
            B.add_check(wb, lab, f"=Historicals!{c}{rows['cash_end']}-Historicals!{c}{rows['cash']}"
                        + "".join(f"-Historicals!{c}{r}" for r in rec))
            if hist.get("cash_tie") is False and y not in (hist.get("cash_ok") or ()):
                red.append(lab)
    if fin.unsure_cells() and hist.get("confirm"):
        n = len(fin.unsure_cells())
        at = B.add_check(wb, f"Historicals: {n} number(s) were hard to read (yellow cells); set each to 1 under "
                         "'Check before sending' on the Historicals tab once confirmed against the document",
                         f"=ROWS({hist['confirm']})-SUM({hist['confirm']})")
        r = at.rpartition("C")[2]
        ck = wb["Checks"]                      # to confirm, not an arithmetic error: REVIEW, like the market checks
        ck[f"C{r}"] = ck[f"C{r}"].value.replace('"ERROR"', '"REVIEW"')
    return red


def build_dcf(fin: Financials, out_path: str | Path, assumptions: dict | None = None, forecast_years: int = 5,
              company: str = "", market: dict | None = None, statements_url: str = "", brief: str = "") -> dict:
    """build_dcf in its own build scope (engines/valuation/budget.py): one fetch deadline for every source this build
    reads, the job's model calls and cache when a job is running, and the notes of what failed or fell back on the way
    (res["build_notes"], said in the reply)."""
    from engines.valuation import budget
    with budget.build_scope() as J:
        res = _build_dcf(fin, out_path, assumptions=assumptions, forecast_years=forecast_years, company=company,
                         market=market, statements_url=statements_url, brief=brief)
        if isinstance(res, dict):
            res["build_notes"] = list(J.notes)
        return res


EXIT_ASK = re.compile(r"(?i)\bexit[- ]multiple|\bexit[- ]value\b|terminal[- ]multiple|\bexit[- ](ev|ebitda)\b|"
                      r"\bmultiple[- ]based terminal")


def wants_exit_method(brief: str = "", assumptions: dict | None = None) -> bool:
    """The exit-multiple method is built only when asked for: in the request (brief), as a given exit_multiple, or
    with MH_EXIT_MULTIPLE=1. It prices the business at what peers trade at instead of valuing its cash flows, so by
    default the value is the present value of the free cash flow alone (owner, Dec 2026)."""
    if os.environ.get("MH_EXIT_MULTIPLE", "") == "1":
        return True
    if (assumptions or {}).get("exit_multiple") is not None:
        return True
    return bool(EXIT_ASK.search(brief or ""))


def _build_dcf(fin: Financials, out_path: str | Path, assumptions: dict | None = None, forecast_years: int = 5,
               company: str = "", market: dict | None = None, statements_url: str = "", brief: str = "") -> dict:
    """A DCF workbook from scanned historicals: Cover, Inputs, Spread, Historicals, DCF, Checks. Forecast drivers are taken
    from the history (last growth, margin, D&A, capex, tax) as live links, so they are visible and changeable; the cost of
    capital inputs are placeholders (source: assumption) to be replaced. No model call.

    market: what the market thinks, all optional (see market_check.resolve): market_price, consensus_target, ticker,
    market_file, country, industry, shares_outstanding_m, consensus_ev_ebitda, consensus_pe, and lookup=True to let a
    public ticker's price (and the Treasury yield) be looked up. The workbook always gets the Market check tab; without a
    price it says so and asks for one. The result carries res["market"], the same numbers in Python."""
    from engines.sheets import builder as B
    assumptions, bad_assumptions = _clean_assumptions(assumptions)
    A = {**INPUT_ASSUMPTIONS, **{k: v for k, v in (assumptions or {}).items() if not str(k).startswith("_")}}
    A["_exit_method"] = wants_exit_method(brief, assumptions)
    A["_given_keys"] = sorted(k for k in (assumptions or {}) if not str(k).startswith("_") and k not in ("wacc_step", "g_step", "exit_step"))
    if not fin.years:
        raise NoRevenue("no statement years were read, so there is nothing to build a DCF from" + _why_no_years(fin))
    stmt_gaps: list = []
    if not fin.value("revenue", fin.years[-1]):
        have = [y for y in fin.years if fin.value("revenue", y)]
        if not have:
            raise NoRevenue("revenue was not read for any year, so there is nothing to forecast from"
                            + _why_no_years(fin))
        late = [y for y in fin.years if y > have[-1]]
        fin = _with_years(fin, [y for y in fin.years if y <= have[-1]])     # never a build that dies for one line
        stmt_gaps.append({"key": "statements", "ask": f"Revenue for FY{', FY'.join(str(y) for y in late)} was not read "
                          f"from {Path(fin.path).name}, so the build starts from FY{have[-1]}, the last year with "
                          "revenue. Give the later year's statements with their source (financials) to bring it up to "
                          "date.", "used": f"FY{have[-1]} as the last actual year"})
    market = dict(market or {})
    mix = market.pop("revenue_mix", None)                 # where revenue is earned: weights the country risk premium
    rb_in = market.pop("revenue_build", None)
    segs_ = None
    if isinstance(rb_in, dict) and rb_in.get("segments"):          # the reported segments, each with its own growth (M1)
        from engines.sheets import revenue_segments as _RS
        segs_, why_s = _RS.spec(rb_in["segments"])
        if segs_ and not _RS.reconciles(segs_, abs(fin.value("revenue", fin.years[-1])) * fin.scale / 1e6):
            segs_, why_s = None, ("the segments' revenue does not add up to the reported revenue within 3%: use the "
                                  "segment note of the same year")
        rb_in = _RS.aggregate(segs_) if segs_ else {"_segments_why": why_s}
    rbuild, rbuild_why = _revenue_build_spec(rb_in)   # volume x price (MD rubric M1)
    if segs_ is None and isinstance(rb_in, dict) and rb_in.get("_segments_why"):
        rbuild, rbuild_why = None, rb_in["_segments_why"]
    answers = market.pop("answers", None)                 # the user's answers to the questions a first build asked
    if not isinstance(answers, dict):
        if answers not in (None, "", [], {}):
            bad_assumptions.append({"key": "answers", "given": answers, "why": "answers must be key: value pairs"})
        answers = {}
    answers = dict(answers)
    if rbuild is None and not rbuild_why:          # no build given: the value drivers' own (insight hook)
        from engines.valuation import insight as _IN
        rbuild, A["_vrec"], A["_value_notes"] = _IN.pre_build(fin, market, answers, company, brief, _revenue_build_spec)
    if not isinstance(answers.get("_by_model", {}), dict):
        answers.pop("_by_model")
    if market.get("shares_outstanding_m") is not None and answers.get("shares_outstanding_m") is not None:
        market.pop("shares_outstanding_m")      # one count: the answer, checked; the argument does not override it
    if market.get("shares_outstanding_m") is not None and answers.get("shares_outstanding_m") is None:
        # a share count in the arguments is the user's too: the same checks and the same lever as an answer
        answers["shares_outstanding_m"] = market.pop("shares_outstanding_m")
    home, given_cur = _country_of_currency(fin.currency), _currency_of_country(market.get("country"))
    if not market.get("country") and home:        # one country for the spread, the premium and the tax, never half
        market["country"] = home
    country_mismatch = (market.get("country"), fin.currency, home) if home and given_cur and given_cur != \
        str(fin.currency or "").upper() else None
    from engines.valuation import answers as _AN
    prov = _provenance(out_path)                      # what the model found or judged, and the gap a reason was for
    bm = dict(prov.get("by_model") or {})
    bm.update(answers.get("_by_model") or {})
    # a value the model gave stays the model's, even when an answer is resent without its record (same value)
    answers["_by_model"] = {k: v for k, v in bm.items() if k in answers and _same(answers.get(k), prov.get("values", {}).get(k, answers.get(k)))}
    _fye = _valuation_dates(fin, {})[1]
    answers, bad_answers = _AN.clean_answers(answers, fin, _fye)
    bad_answers.extend(bad_assumptions)
    from engines.valuation import partner as _PTv     # only records the model signed on this device count as its own
    answers["_by_model"] = {k: r for k, r in (answers.get("_by_model") or {}).items()
                            if k in answers and _PTv.verify(k, answers[k], r)}
    # whatever the file or the company is called: the model's values for these statements are kept on this device, so
    # the same value (within 2%, however it is written) sent without its record is still the model's
    import time as _time
    for k, rec in (_ledger_read().get(_ledger_key(company, fin)) or {}).items():
        if _time.time() - float(rec.get("at") or 0) > LEDGER_DAYS * 86400:
            continue                                     # a judgement this old is no longer the model's last word
        if k in answers and k not in answers.get("_by_model", {}) and _near(answers.get(k), rec.get("value")):
            answers.setdefault("_by_model", {})[k] = dict(rec.get("record") or {"how": "found"})
    if answers.get("listed") is False and (market.get("ticker") or market.get("market_price") or answers.get("market_price")):
        bad_answers.append({"key": "listed", "given": False, "why": "a ticker or a share price was given, so it is listed"})
        answers.pop("listed")
    if answers.get("market_price") and not market.get("market_price"):
        market["market_price"] = answers["market_price"]          # the price asked for, answered
        A["_price_typed"] = True
    if answers.get("local_yield") is not None:       # a yield the references cannot support is asked again
        lo_y, why_y = _yield_floor(market.get("country"), fin.currency)
        if lo_y and answers["local_yield"] < lo_y:
            bad_answers.append({"key": "local_yield", "given": answers.pop("local_yield"), "why": why_y})
    if answers.get("valuation_date") and not market.get("valuation_date"):
        market["valuation_date"] = answers["valuation_date"]      # the same checks as the argument
    vd_raw = market.get("valuation_date")
    if vd_raw:
        vd_ok = _AN._date(vd_raw)
        import datetime as _dtv
        if vd_ok is not None and vd_ok > _dtv.date.today():
            bad_answers.append({"key": "valuation_date", "given": vd_raw, "why": "a date after today values a target "
                                "price, not today's value, so today's date was used"})
            market.pop("valuation_date", None)
        elif vd_ok is None or vd_ok < _fye:
            bad_answers.append({"key": "valuation_date", "given": vd_raw, "why": "not a date on or after the last year "
                                f"end ({_fye})" if vd_ok is None or vd_ok < _fye else ""})
            market.pop("valuation_date", None)
        else:
            market["valuation_date"] = vd_ok.isoformat()
    A["_answers"] = answers
    from engines.valuation import fetchers as _VFm
    ind_raw = str(market.get("industry") or answers.get("industry") or "").strip()
    if isinstance(answers.get("industry"), str) and _VFm.industry_matched(answers["industry"]) and \
            not _VFm.industry_matched(str(market.get("industry") or "")):
        market["industry"] = answers["industry"]          # the answer to the industry question
    ind_given = str(market.get("industry") or answers.get("industry") or "").strip()
    ind_fetch = market.pop("industry_fetch", None)
    tick_ = str(market.get("ticker") or "").strip()
    if tick_ and not (ind_given and (_VFm.industry_matched(ind_given) or financial_industry(ind_given))):
        auto_ = _industry_for_ticker(tick_, market, ind_fetch, ind_given)   # a listed company: its listing's industry
        if auto_:
            market["industry"] = ind_given = auto_[0]
            A["_industry_note"] = auto_[1]
    fin_label = financial_industry(ind_given)          # a lender, bank, broker or insurer: valued on its equity
    book_fetch = market.pop("book_fetch", None)
    if fin_label and not isinstance(fin.value("total_equity", fin.years[-1]), (int, float)):
        got_ = _book_equity_for(fin, market, book_fetch)
        if got_:
            fin.notes.append(got_)
            A["_book_note"] = got_
    if fin_label:
        if isinstance(fin.value("total_equity", fin.years[-1]), (int, float)):
            market["industry"] = ind_given = fin_label  # the excess-return path (engines/sheets/financial.py)
        else:                                          # no book equity to value it on: FCFF, said to be indicative
            market["industry"], ind_given = None, ""
            A["_financial_note"] = (
                f"{company or 'The company'} is a financial firm ({ind_raw or fin_label}): "
                "for a lender or an investment bank debt is raw material, not financing, so EBITDA and free cash flow "
                "to the firm do not measure what it earns, and this FCFF value is indicative only. The method that "
                "fits is excess return on book equity (book value plus the present value of the return on equity "
                "above the cost of equity), cross-checked by price to book against return on equity: give "
                "total_equity and nci for the last two years in financials and it is valued that way.")
    if ind_given and not _VFm.industry_matched(ind_given):
        close_ = _VFm.industry_close(ind_given)
        # a listed company is never valued on the whole market: the closest industry stands until answered
        market["industry"] = close_[0] if tick_ and close_ else None
        several = len(_VFm._industry_hits(ind_given)) > 1
        questions_pre_ind = [{"key": "industry", "ask": f"The industry \"{ind_given}\" matches "
                              + ("several" if several else "none") + " of Damodaran's industries, so "
                              + (f"the closest, {close_[0]}, was used" if market["industry"] else
                                 "the whole market's figures were used") + ". Which is it"
                              + (f" (closest: {', '.join(close_)})" if close_ else "") + "?",
                              "used": (f"{close_[0]}: a draft until given" if market["industry"] else
                                       "the whole market's figures: a draft until given")}]
    else:
        questions_pre_ind = []
    # a financial firm is not asked for its industry (it was recognised; the whole market's beta stands, said on the Cover)
    if not ind_given and not str(market.get("industry") or "").strip() and answers.get("industry") is None \
            and not fin_label:
        questions_pre = [{"key": "industry", "ask": "What industry is the company in (one of Damodaran's "
                          "industries, for example Machinery, Retail (General) or Software)? It sets the beta, the debt weight and the margin the forecast moves toward.",
                          "used": "the whole market's figures: a draft until given"}]
    else:
        questions_pre = []
    nwc_miss = [k for k in ("receivables", "inventory", "payables") if fin.value(k, fin.years[-1]) is None]
    if nwc_miss and answers.get("nwc_long_run") is None:
        # without every working capital line the industry level stands in: a draft until the level is given
        questions_pre.append({"key": "nwc_long_run", "ask": "The " + ", ".join(nwc_miss) + " line"
                              + ("s were" if len(nwc_miss) > 1 else " was") + " not read, so working capital is the "
                              "industry's level. What is the company's working capital as a share of revenue (for "
                              "example 0.15 for 15%)?", "used": "the industry level: a draft until given"})
    if isinstance(answers.get("industry"), str) and not market.get("industry"):
        market["industry"] = answers["industry"]
    A["_country_mismatch"] = country_mismatch
    A["_prov"] = prov
    if isinstance(answers.get("revenue_mix"), dict) and not mix:
        mix = answers["revenue_mix"]
    A["_mix_user"] = bool(mix)          # a split given in the arguments or the answers: the user's, measured as a lever
    if answers.get("shares_outstanding_m") and not market.get("shares_outstanding_m"):
        market["shares_outstanding_m"] = answers["shares_outstanding_m"]
    questions: list = [{"key": b["key"], "ask": f"The answer given for {b['key']} ({b['given']}) was not used: {b['why']}. "
                         "What is it?", "used": "the estimate, as before the answer"} for b in bad_answers] + questions_pre \
        + questions_pre_ind + stmt_gaps
    if answers.get("other_income_operating") is True and "other_income" in fin.cells:
        oi_, rv_ = fin.value("other_income", fin.years[-1]), fin.value("revenue", fin.years[-1])
        A["_oi_share"] = abs(oi_) / abs(rv_) if oi_ and rv_ else None      # what it adds to the margin, measured
        import copy as _copy                      # the user says it recurs (export subsidies): it stays in EBITDA
        fin = _copy.copy(fin)
        fin.cells = {k: v for k, v in fin.cells.items() if k != "other_income"}
    elif "other_income" in fin.cells and answers.get("other_income_operating") is None:
        oi_v, rv = fin.value("other_income", fin.years[-1]), fin.value("revenue", fin.years[-1])
        if oi_v and rv and abs(oi_v) / abs(rv) > 0.01:
            questions.append({"key": "other_income_operating", "ask": f"Other income of "
                              f"{abs(oi_v) * fin.scale / 1e6:,.0f} m ({abs(oi_v) / abs(rv):.1%} of revenue) was taken "
                              "out of EBITDA as not operating. Is it recurring operating income, such as export "
                              "subsidies? Answer true to keep it in.", "used": "taken out of EBITDA"})
    A["_stub"] = stub_years(fin, market)                  # the value is rolled forward from the year end to today
    A["_vd"] = _valuation_dates(fin, market)[0]
    guidance_docs = [d for d in (market.pop("guidance_docs", None) or []) if d]   # presentations found with the filing
    last = fin.years[-1]
    prev = fin.years[-2] if len(fin.years) > 1 else None
    cur = fin.currency or "the reporting currency"
    import datetime as _dtc
    wb = B.banker_workbook(f"{_display_name(company, fin)}: discounted cash flow valuation",
                           f"Historicals read from the statements ({Path(fin.path).name}); forecast and valuation by formula.",
                           author="meshpool (built from the statements and sourced research)",
                           date=(_valuation_dates(fin, market)[0] if market.get("valuation_date") else _dtc.date.today()).isoformat(),
                           middle=("Inputs", "Assumption research", "Spread", "Historicals", "DCF", "Market check", "Reverse DCF"))
    hs, ins, dcf = wb["Historicals"], wb["Inputs"], wb["DCF"]
    spread = write_spread(wb["Spread"], fin, 3)
    hist = write_historicals(hs, fin, 3, spread)
    names = hist["names"]
    mkt = _market_inputs(fin, A, market or {})            # what the user gave, or looked up; read before the Inputs tab is built
    from engines.sheets import market_check as MC
    srcs: dict = {}
    cref = MC.country_ref(mkt[0].country, fin.currency)
    if cref and cref["name"].lower() != "united states":   # the country's own rates, not dollar placeholders
        for k, (v, why) in MC.country_defaults(cref, mkt[1]).items():
            if k not in (assumptions or {}):
                A[k], srcs[k] = round(v, 4), why
    # researched assumptions (engines/valuation): every value with its source, date and reason; the user's own inputs
    # still win. Banks and insurers go to the excess return model (financial.py): an FCFF DCF would be wrong for them.
    from engines.valuation import research_assumptions, to_dcf_inputs
    from engines.valuation.workbook import write_research_tab
    client = _review_client() if (_analyst_on() or _review_on() or _segments_on()) else None
    seg = None
    if not isinstance(mix, dict) and client is not None and _segments_on():   # where revenue is earned, from the notes
        seg = _segment_mix(fin, client, statements_url, company, guidance_docs)
        if seg:
            mix = seg["mix"]
    aset = research_assumptions(fin, company=company or Path(fin.path).stem, country=mkt[0].country,
                                ticker=mkt[0].ticker, industry=mkt[0].industry, years=forecast_years,
                                statements_url=statements_url, revenue_mix=mix if isinstance(mix, dict) else None,
                                given=_merge_given({k: v for k, v in (assumptions or {}).items() if k != "risk_free"},
                                                   _rf_from_answer(answers, mkt[0].country, fin.currency)))
    if seg and aset.get("country_risk_premium") is not None:
        from engines.valuation.records import Severity as _Sev
        c = aset["country_risk_premium"]
        c.evidence += [f for f in seg["figures"] if f not in c.evidence]
        c.reason += (" The split is read from the segment note of the statements"
                     + (f" (FY{seg['year']})" if seg.get("year") else "") + "; each share is quoted in the evidence.")
        aset.checks["revenue_by_geography"] = {"mix": seg["mix"], **seg["checks"]}
        gap = seg["checks"].get("gap_to_revenue")
        if gap is not None and gap > 0.05:
            c.flag("segments_vs_revenue", _Sev.INFO,
                   f"The segment amounts add to {seg['checks']['parts_sum']:,.0f}, {gap:.0%} away from the revenue read "
                   "from the income statement: the note may be for another year or basis; only the shares are used.")
    rf_a = aset.get("risk_free")
    if rf_a is not None and rf_a.method in ("inflation_differential", "policy_rate_less_default_spread") \
            and "risk_free" not in (assumptions or {}):
        questions.append({"key": "local_yield", "ask": f"What is the latest yield on the 10-year {cur} government bond "
                          "(for example 0.21 for 21%)? Today's local rate could not be read.",
                          "used": f"{rf_a.at(0):.2%}, " + ("the policy rate less the default spread"
                                  if rf_a.method.startswith("policy") else "the US yield carried over with long-run "
                                  "inflation (low when local yields are high)")})
    crp_a = aset.get("country_risk_premium")
    if crp_a is not None and any(f.code == "crp_exposure" for f in crp_a.flags):
        questions.append({"key": "revenue_mix", "ask": "Roughly what share of revenue is earned in each country or "
                          "region (for example local 40%, Europe 35%, US 25%)? The country risk premium is weighted "
                          "by it.", "used": "the whole home-country premium (the cautious choice)"})
    if aset.route.get("path") == "financial":            # banks and insurers: equity valued by excess returns
        from engines.sheets import financial as FN
        aset._brief = brief or ""
        if _review_on():
            from engines.valuation import review as RV
            bv0 = ((fin.value("total_equity", fin.years[-1]) or 0) - (fin.value("nci", fin.years[-1]) or 0)) * fin.scale / 1e6

            def _pv(a):
                pp = FN.params_from(a, bv0)
                v = FN.value(pp) if pp is not None and pp.ke > pp.g else None
                return {k: x for k, x in (v or {}).items() if k != "rows"}
            RV.review_loop(aset, _pv, client or _review_client(), yardsticks=getattr(aset, "_yardsticks", None))
        res_f = FN.build(fin, out_path, aset, company=company, market=mkt[0], assumptions=assumptions)
        if not res_f.get("gate"):          # the excess-return model has no release gate of its own yet: a draft
            res_f["gate"] = {"passed": True, "status": "draft", "score": 0, "block": [], "metrics": {},
                             "review": [{"code": "financial_ungated", "message": "Valued as a financial firm by "
                                         "excess returns; this model has no release gate yet, so it stays a draft "
                                         "for a person to check."}]}
        for code_, note_ in (("rolled_forward", getattr(fin, "rolled_note", "")), ("book_equity", A.get("_book_note")),
                             ("industry_listing", A.get("_industry_note"))):
            if note_:                      # where the latest year and the book equity came from, said on the Cover
                res_f["gate"].setdefault("review", []).insert(0, {"code": code_, "message": note_})
        if any(fin.value(k, fin.years[-1]) for k in ("inventory", "cogs")):
            res_f["gate"]["review"].append({"code": "financial_route_check", "message": "The statements carry "
                                            "inventory or cost of sales, which a bank or insurer does not: check the "
                                            "industry given, or value it as an operating company."})
        res_f.setdefault("questions", [])
        return res_f
    if "placeholder" in (mkt[2] or ""):                    # the market check's yardsticks: the real US rate, dated
        from engines.valuation.engine import reference_us_rate
        us = reference_us_rate()
        if us is not None:
            mkt = (mkt[0], us.value, f"{us.note} ({us.source.url})")
    aset._brief = brief or ""
    targets = []
    if client is not None:
        targets = _guidance_and_targets(aset, fin, client, statements_url, guidance_docs, company, mkt)
    if _analyst_on():                                    # judgement on this business and this ask, on top of the evidence
        from engines.valuation import analyst as AN
        from engines.valuation import rules as RU
        import copy as _copy
        before = (_copy.deepcopy(aset.assumptions), forecast_years)
        from engines.valuation import budget as _BG
        from engines.valuation.review import material as _MAT
        _ev_ids = tuple(sorted((e, k) for e, (k, _f) in _MAT(aset)[1].items()))   # citations stay valid only on these
        _dec = _BG.memo(("analyst", company, str(fin.path), brief[:500], forecast_years, _ev_ids),
                        lambda: AN.decide(aset, brief, _company_context(fin, company, mkt, aset), client))
        if (_dec or {}).get("status") not in (None, "ok"):
            _BG.note("The analyst's read of the business did not run (" + str((_dec or {}).get("why") or "no answer")[:100]
                     + "): the forecast is the researched baseline.")
        dec = AN.apply(aset, _dec, forecast_years)
        forecast_years = dec["years"]
        pv = _preview(aset, fin, names, A, assumptions, forecast_years, mkt)
        if dec["applied"]:                  # the forecast before the analyst: its choices are measured against it
            A["_pre_analyst"] = _forecast_points(before[0], before[1])
        if dec["applied"] and (pv["terminal_fcf_m"] <= 0 or pv["enterprise_value_m"] <= 0):
            A.pop("_pre_analyst", None)
            # a going concern whose cash flow never turns positive is not a credible forecast: back to the baseline
            seen = aset.checks.get("analyst", {})
            aset.assumptions, forecast_years = before
            for k in ("revenue_growth", "ebitda_margin", "capex_pct_revenue", "nwc_pct_revenue"):
                if aset.get(k) is not None:
                    aset[k].flag("analyst_reverted", RU.Severity.REVIEW if hasattr(RU, "Severity") else "review",
                                 "The analyst's forecast left the last year's free cash flow at or below zero "
                                 f"({pv['terminal_fcf_m']:,.0f} m), so the baseline was kept; the analyst's view: "
                                 f"{seen.get('headline', '')}")
            aset.checks["analyst"] = dict(seen, reverted=True, applied=[])
        if getattr(aset, "_yardsticks", None) is not None:
            RU.recheck(aset, aset._yardsticks)
    from engines.valuation import derive as _DVs
    npts = _nwc_points(fin)
    if isinstance(answers.get("nwc_long_run"), (int, float)) and npts and answers["nwc_long_run"] < 0.6 * min(npts) - 1e-9:
        questions.append({"key": "nwc_long_run", "ask": f"The answer given for nwc_long_run ({answers['nwc_long_run']:.0%})"
                          f" was not used: it is under 0.6 times the lowest level in the statements ({min(npts):.0%})."
                          " What is it?", "used": "today's level"})
        answers.pop("nwc_long_run")
    if isinstance(answers.get("nwc_long_run"), (int, float)) and aset.get("nwc_pct_revenue") is not None:
        aset["nwc_pct_revenue"]._end = float(answers["nwc_long_run"])     # steady state reinvests at that level
        if [k for k in ("receivables", "inventory", "payables") if fin.value(k, fin.years[-1]) is None]:
            # with a working capital line unread, today's level was the industry's: the answer is today's level too,
            # so no build-up or release between the two is invented
            w_a = aset["nwc_pct_revenue"]
            A["_nwc_industry"] = w_a.at(0) if w_a.value is not None else None
            w_a.value = float(answers["nwc_long_run"])
            w_a.low = w_a.high = w_a.value
            w_a.status = _DVs.Status.USER
            w_a.reason += f" The company's level, given by the user: {w_a.value:.1%} of revenue."
    from engines.valuation import derive as _DV
    em_a, em_v = aset.get("ebitda_margin"), answers.get("ebitda_margin_end")
    if isinstance(em_v, float) and em_a is not None:     # the user's long-run margin: within what the company or its
        hist_m = [f.value for f in em_a.evidence if f.source.source_id == "statements" and isinstance(f.value, float)]
        hi_m = max(hist_m + [em_a.path[-1]]) if hist_m else 0.0   # its best year or the researched end, never more
        if hist_m and em_v > hi_m + 0.0005:
            questions.append({"key": "ebitda_margin_end", "ask": f"The answer given for ebitda_margin_end ({em_v:.1%}) "
                              f"was not used: it is above the company's best year and the researched end ({hi_m:.1%}). "
                              "What is it?", "used": f"the researched {em_a.path[-1]:.1%}"})
            answers.pop("ebitda_margin_end")
        else:
            A["_margin_was"] = em_a.path[-1]
            em_a.value = _DV._ramp(em_a.path[0], em_v, forecast_years)
            em_a.low, em_a.high = min(em_a.value), max(em_a.value)
            em_a.status = _DV.Status.USER
            em_a.reason += f" The last forecast year's margin is the user's: {em_v:.1%}."
    A["_infl_long"] = _long_inflation(market.get("country"), fin.currency)
    tg_a, tg_v = aset.get("terminal_growth"), answers.get("terminal_growth")
    if isinstance(tg_v, float) and tg_a is not None:
        cap_g = tg_a.at(0)
        il_ = A.get("_infl_long")
        if il_ is not None and tg_v < il_ - 0.02 - 1e-9:
            questions.append({"key": "terminal_growth", "ask": f"The answer given for terminal_growth ({tg_v:.1%}) was "
                              f"not used: it is more than two points under long-run inflation ({il_:.1%}), a real "
                              "decline every year for ever. What is it?", "used": f"the cap, {cap_g:.1%}"})
            answers.pop("terminal_growth")
        elif tg_v > cap_g + 1e-6:
            questions.append({"key": "terminal_growth", "ask": f"The answer given for terminal_growth ({tg_v:.1%}) was "
                              f"not used: it is above the cap ({cap_g:.1%}, long-run nominal GDP and the rate). What is "
                              "it?", "used": f"the cap, {cap_g:.1%}"})
            answers.pop("terminal_growth")
        else:
            A["_growth_was"] = cap_g
            tg_a.value, tg_a.low, tg_a.high = tg_v, tg_v, tg_v
            tg_a.status = _DV.Status.USER
            tg_a.reason += f" The user's terminal growth: {tg_v:.1%} (the cap was {cap_g:.1%})."
    fixed0 = _fixed_intensity(fin)                      # fixed assets per unit of revenue today, for the capex floor
    fixed, fl = fixed0, answers.get("fixed_long_run")
    if isinstance(fl, float):
        if fixed0 and fl < 0.6 * fixed0:
            questions.append({"key": "fixed_long_run", "ask": f"The answer given for fixed_long_run ({fl:.0%}) was not "
                              f"used: it is under 0.6 times today's {fixed0:.0%} of revenue, which needs the plants "
                              "sold or leased back. What is it?", "used": f"today's {fixed0:.0%}"})
            answers.pop("fixed_long_run")
        else:
            fixed = fl
    A["_fixed"], A["_fixed0"] = fixed, fixed0
    floor_c = _capex_floor(aset, fixed)
    if isinstance(answers.get("capex_end"), float) and floor_c and answers["capex_end"] < floor_c - 0.002:
        questions.append({"key": "capex_end", "ask": f"The answer given for capex_end ({answers['capex_end']:.1%}) was "
                          f"not used: it is under {floor_c:.1%} of revenue, the capex that keeps fixed assets at "
                          f"{(fixed or 0):.0%} of revenue as revenue grows, and the terminal year cannot shrink them for "
                          "ever. If the business will need fewer fixed assets per unit of revenue in the long run, give "
                          "fixed_long_run (fixed assets / revenue"
                          + (f", at least {0.6 * fixed0:.0%}" if fixed0 else "") + ").",
                          "used": "the steady-state capex"})
        answers.pop("capex_end")
    ceil_c = _capex_ceiling(fin, market.get("industry") or answers.get("industry"))
    if isinstance(answers.get("capex_end"), float) and ceil_c and answers["capex_end"] > ceil_c[0]:
        questions.append({"key": "capex_end", "ask": f"The answer given for capex_end ({answers['capex_end']:.1%} of "
                          f"revenue) was not used: it is over three times the company's highest year "
                          f"({ceil_c[1]:.1%}) and over the {ceil_c[2]:.0%} {ceil_c[3]} spends (a whole number is read as "
                          "a percent: 70 is 70%, so 0.7% is written 0.007). What is it?",
                          "used": "the researched capex"})
        answers.pop("capex_end")
    nw_c = _ratio_ceiling(fin, "nwc")
    if isinstance(answers.get("nwc_long_run"), float) and nw_c and answers["nwc_long_run"] > nw_c[0]:
        questions.append({"key": "nwc_long_run", "ask": f"The answer given for nwc_long_run ({answers['nwc_long_run']:.0%} "
                          f"of revenue) was not used: it is over three times the company's highest year ({nw_c[1]:.0%}) "
                          "and over half of revenue (a whole number is read as a percent: 30 is 30%). What is it?",
                          "used": "today's level"})
        answers.pop("nwc_long_run")
    cx_miss = aset.get("capex_pct_revenue") is None or aset["capex_pct_revenue"].status.value == "missing" \
        or aset["capex_pct_revenue"].value is None
    if isinstance(answers.get("capex_end"), float) and cx_miss:
        # no capex was researched (Oriental Weavers, 11 Dec 2026: the answer was there, a 5% placeholder shipped):
        # the answer is the path, from today's level where the statements give one
        cx0, rv0 = fin.value("capex", fin.years[-1]), fin.value("revenue", fin.years[-1])
        h0 = abs(cx0) / abs(rv0) if isinstance(cx0, (int, float)) and rv0 else None
        p0 = h0 if isinstance(h0, (int, float)) and 0 < h0 < 0.5 else answers["capex_end"]
        from engines.valuation.records import Assumption as _As
        path_ = _DV._ramp(p0, answers["capex_end"], forecast_years)
        aset.add(_As("capex_pct_revenue", path_, unit="pct", method="user", status=_DV.Status.USER,
                     reason="Capex as a share of revenue: " + (f"today's {p0:.1%} moving to " if p0 != answers["capex_end"]
                                                               else "") + f"the answer's {answers['capex_end']:.1%} in "
                     "the last forecast year (no capex path could be researched).", low=min(path_), high=max(path_)))
    elif isinstance(answers.get("capex_end"), float) and aset.get("capex_pct_revenue") is not None:
        cx_a = aset["capex_pct_revenue"]          # the user's last-year capex: the input itself, so nothing is solved
        p0 = cx_a.path[0] if isinstance(cx_a.value, list) else cx_a.at(0)
        cx_a.value = _DV._ramp(p0, answers["capex_end"], forecast_years)
        cx_a.low, cx_a.high = min(cx_a.value), max(cx_a.value)
        cx_a.status = _DV.Status.USER
        cx_a.reason += f" The last forecast year's capex is the user's: {answers['capex_end']:.1%} of revenue."
    mc_ = answers.get("market_cagr")
    if isinstance(mc_, float) and aset.get("revenue_growth") is not None and aset.get("terminal_growth") is not None:
        rg_a = aset["revenue_growth"]             # growth starts from the blended market view; history is the sanity check
        rg_a.value = _DV._fade(mc_, aset["terminal_growth"].at(0), forecast_years)
        rg_a.low, rg_a.high = min(rg_a.value), max(rg_a.value)
        rg_a.reason = (f"Year 1 growth is the blended market growth of {mc_:.1%} ({_ans_label('market_cagr', answers)}), "
                       f"not the company's own past; it fades to terminal growth by year {forecast_years}. "
                       + ("Method: " + answers["revenue_method"] + " " if answers.get("revenue_method") else "")
                       + ("Triangulation: " + answers["market_triangulation"] + " " if answers.get("market_triangulation") else "")
                       + "Reported history is a sanity check on this rate, not its source.")
        rg_a._source_label = _ans_label("market_cagr", answers)
        rg_a.status = _DV.Status.USER
    y1_ = answers.get("year1_revenue_m")           # the current year's evidence: guidance midpoint or year-to-date run rate
    rv0_ = fin.value("revenue", fin.years[-1]) if fin.years else None
    if (isinstance(y1_, (int, float)) and rv0_ and aset.get("revenue_growth") is not None
            and aset.get("terminal_growth") is not None and len(str(answers.get("year1_revenue_m_source") or "").strip()) >= 30):
        g1_ = float(y1_) / (abs(rv0_) * fin.scale / 1e6) - 1
        if -0.5 < g1_ < 2.0:
            rg1 = aset["revenue_growth"]            # year 1 sits on the evidence for it; the fade to terminal growth follows
            rg1.value = _DV._fade(g1_, aset["terminal_growth"].at(0), forecast_years)
            rg1.low, rg1.high = min(rg1.value), max(rg1.value)
            rg1.reason = (f"Year 1 revenue is anchored on {float(y1_):,.0f} m ({g1_:.1%} growth): "
                          f"{str(answers['year1_revenue_m_source']).strip()[:300]}. It fades to terminal growth by year "
                          f"{forecast_years}. " + (f"Market view for the years after: {mc_:.1%}. " if isinstance(mc_, float) else ""))
            rg1._source_label = _ans_label("year1_revenue_m", answers)
            rg1.status = _DV.Status.USER
    ronic_ = _ronic_for(fin, answers, aset)
    if ronic_ and "ronic_spread" not in A and "ronic_spread" not in (assumptions or {}):
        from engines.valuation import rules as _RU0
        w_t = _RU0._wacc_terminal(aset)
        if w_t is not None and ronic_ > w_t + 1e-6:
            A["ronic_spread"] = round(ronic_ - w_t, 6)
            A["_ronic_how"] = (_ans_label("ronic", answers) if isinstance(answers.get("ronic"), (int, float)) else
                               "Statements: operating ROIC (NOPAT over fixed assets plus trade working capital), faded "
                               "halfway to the cost of capital, capped at 40%")
    elif ronic_ is None and "ronic_spread" not in A and "ronic_spread" not in (assumptions or {}) and \
            os.environ.get("MH_DCF_RONIC_DEFAULT", "1") != "0" and _capital_unread(fin):
        # no return on capital could be read (a live run, 10 Dec 2026: Apple's invested capital was not read, the
        # terminal year reinvested nothing and the gate blocked "growth for free"): new capital earns its cost in
        # perpetuity, Damodaran's stable-growth default, so growth is paid for and adds no value of its own
        A["ronic_spread"] = 0.0
        A["_ronic_how"] = ("The cost of capital: in stable growth new investment earns what it costs (Damodaran), "
                           "because the company's own return on capital could not be read")
    A["_kd_basis"] = aset._kd_basis = kd_basis(aset, getattr(mkt[0], "country", None) or _country_of_currency(fin.currency))
    _kd_floor_aset(aset, fin, bool(A.get("_financial_note")), assumptions, A["_kd_basis"])   # the reviewer sees the model's rate
    _market_debt_weight(aset, fin, mkt[0], assumptions)   # 0.0.34: the company's own market leverage over an industry average
    ss0 = _DV.steady_state(aset, forecast_years, fixed=fixed, ronic=ronic_)     # the reviewer judges the model as it will ship
    if _review_on():                                     # held to the references: the user's, then the model library
        from engines.valuation import review as RV
        pre_rv = {k: aset[k].value for k in REVIEW_KEYS if aset.get(k) is not None and not isinstance(aset[k].value, list)}
        RV.review_loop(aset, lambda a: _preview(a, fin, names, A, assumptions, forecast_years, mkt),
                       client, yardsticks=getattr(aset, "_yardsticks", None))
        moved = {k: v for k, v in pre_rv.items() if aset.get(k) is not None and aset[k].value != v}
        if moved:
            A["_pre_review"] = moved                # the reviewer's moves, measured against the values before it
    from engines.valuation import derive as _DV
    ss = _DV.steady_state(aset, forecast_years, fixed=fixed, ronic=ronic_)     # the terminal year reinvests what growth needs
    if ss and ss.get("changed"):
        aset.checks["steady_state"] = ss
    elif ss0:                                        # the first solve's record: what the research had, what it became
        aset.checks["steady_state"] = ss0 if ss0.get("changed") else (ss or ss0)
    R = aset.values()
    for k, v in to_dcf_inputs(aset).items():
        if k not in (assumptions or {}) and (k in A or k in ("risk_free_terminal", "crp_fade", "ds_fade")):
            a = aset.get(k) or (aset.get("terminal_risk_free") if k == "risk_free_terminal" else None) or aset.get("risk_free")
            A[k], srcs[k] = round(v, 6), _research_note(a, aset, k)
    _terminal_rate(A, srcs, assumptions)
    _rates_consistent(A, srcs, assumptions, fin)
    rf_a0 = aset.get("risk_free")
    if rf_a0 is not None and rf_a0.method in ("local_bond_less_default_spread", "usd_peg", "us_treasury_10y") \
            and "risk_free" not in (assumptions or {}):
        A["_rf_obs"], A["_rf_obs_note"] = rf_observed(aset, "Today's local government bond yield")   # the band's base
    if answers.get("local_yield") is not None and rf_a0 is not None:
        A["_rf_obs"], A["_rf_obs_note"] = rf_observed(aset, "The 10-year yield the user gave")
        rf_a0.reason = (f"The 10-year {cur} government bond yield "
                        + ("the user gave" if _who(answers, "local_yield").startswith("Given") else "the agent researched")
                        + f" ({_rf_pct(answers['local_yield'])}), less "
                        "the sovereign default spread (Damodaran) so default risk is not counted twice once the country "
                        "risk premium is added."
                        + (f" Sourced: {str(answers['local_yield_source']).strip()[:300]}"
                           if len(str(answers.get("local_yield_source") or "").strip()) >= 30 else ""))
        rf_a0._source_label = _ans_label("local_yield", answers) + ": 10-year yield less the default spread"
    for k, src in (("_crp", "country_risk_premium"), ("_erp", "equity_risk_premium")):
        if R.get(src) is not None and not isinstance(R[src], list):
            A[k] = R[src]
    if "exit_multiple" in srcs and "exit_multiple" not in (assumptions or {}):
        em_a = aset.get("exit_multiple")
        raw = next((e.value for e in (em_a.evidence if em_a else []) if e.unit == "x"), None)
        A["_ind_mult"] = raw or A["exit_multiple"]          # the band and the market check: the sector's own multiple
        A["_ind_mult_scaled"] = A["exit_multiple"]
        A["_ind_mult_basis"] = "the Emerging Markets industry average (Damodaran)"
    _prebuild(aset, fin, names, A, assumptions, forecast_years, mkt, srcs, answers)

    def h(key, year=last):
        return names.get((key, year)) or ("h_" + key + f"_{year}" if (key, year) in names else None)
    B.title(ins, "Inputs: assumptions (blue) and links to the history", 1)
    book = B.assumption_book(ins, 3)
    book.section("Units")
    scale_m = fin.scale / 1e6
    book.add(f"Statement amounts to millions of {cur}", scale_m, "0.000000", "h_to_m", "Statement header",
             f"The statements are in {fin.unit_words or 'units'}; the DCF is in millions.")

    def link(label, expr, fmt, name, src, why="", fallback=None):
        # no line to link to: the placeholder is a blue labelled input, never a number typed into a formula ("=0.05"
        # on Inputs was flagged as a hardcode by the workbook check)
        if expr is None:
            book.add(label, fallback, fmt, name, "assumption", why or "Placeholder: the statements do not show this "
                     "line, so it is an assumption to replace.")
        else:
            book.link(label, expr, fmt, name, src, why)

    def researched(key, label, name, fmt="pct", value=None, low=None, high=None):
        a = aset.get(key)
        v = R[key] if value is None else value
        book.add(label, round(v, 6), fmt, name, _research_source(a, end="last" in label.lower()), _research_note(a, aset, key),
                 a.low if low is None and a else low, a.high if high is None and a else high)
    book.section("From the historical statements (links)")
    rev, ebitda_ok = h("revenue"), h("ebitda") is not None
    if not rev:
        raise ValueError("revenue was not found on the income statement pages, so there is no base for a forecast")
    link(f"Revenue, FY{last} (millions)", f"={rev}*h_to_m", "usd", "revenue_base", f"Historicals, scanned page {fin.cell('revenue', last).page}")
    g = f"=({h('revenue')}/{h('revenue', prev)}-1)" if prev and h("revenue", prev) else None
    link("Revenue growth, last historical year", g, "pct", "growth_hist", "Historicals", fallback=0.05)
    fc: dict = {}
    has_m = "ebitda_margin" in R
    if ebitda_ok:
        link("EBITDA margin, last historical year", f"={h('ebitda')}/{rev}", "pct",
             "ebitda_margin_hist" if has_m else "ebitda_margin", "Historicals")
    elif not has_m:
        book.add("EBITDA margin", 0.2, "pct", "ebitda_margin", "assumption", "EBITDA could not be built from the scans.")
    da = h("da") or h("da_pl")
    has_da = "da_pct_revenue" in R
    rou = h("rou_da")                  # IFRS 16: right-of-use depreciation is D&A, and new leases capex at that rate
    link("Depreciation and amortisation / revenue" + (", last historical year" if has_da else "")
         + (" (right-of-use included)" if rou else ""),
         (f"=(ABS({da})" + (f"+ABS({rou})" if rou else "") + f")/{rev}") if da else None, "pct",
         "da_pct_hist" if has_da else "da_pct", "Historicals", fallback=0.04)
    cap = h("capex")
    has_cx = "capex_pct_revenue" in R
    link("Capital expenditure / revenue" + (", last historical year" if has_cx else "")
         + (" (new leases at right-of-use depreciation included)" if rou else ""),
         (f"=(ABS({cap})" + (f"+ABS({rou})" if rou else "") + f")/{rev}") if cap else None, "pct",
         "capex_pct_hist" if has_cx else "capex_pct", "Historicals", fallback=0.05)
    has_nw = "nwc_pct_revenue" in R
    if not has_nw:
        nwc = [h(k) for k in ("receivables", "inventory", "payables")]
        if all(nwc) and prev and all(h(k, prev) for k in ("receivables", "inventory", "payables")):
            n1 = f"({h('receivables')}+{h('inventory')}-{h('payables')})"
            n0 = f"({h('receivables', prev)}+{h('inventory', prev)}-{h('payables', prev)})"
            link("Working capital / change in revenue", f"=({n1}-{n0})/({rev}-{h('revenue', prev)})", "pct", "nwc_pct", "Historicals")
        else:
            book.add("Working capital / change in revenue", 0.15, "pct", "nwc_pct", "assumption", "Not enough balance sheet lines were read.")
    pt, tx = h("pretax_income"), h("income_tax")
    has_tx = "tax_rate" in R and "tax_rate" not in (assumptions or {})
    link("Tax rate" + (", effective, last historical year" if has_tx else ""),
         f"=MAX(0,MIN({B.model_constant(book.ws.parent, 'tax_rate_cap', 'Highest effective tax rate read from the statements (%)', 0.4, 'pct')},ABS({tx})/{pt}))" if pt and tx else None, "pct", "tax_rate_hist" if has_tx else "tax_rate",
         "Historicals", fallback=0.2)
    book.section("Forecast drivers (researched: source and reasoning in each comment and on the Assumption research tab)")
    yt = ytd_anchor(fin, answers, last)
    if yt and rbuild:              # the volume growth that makes volume x price land on the year-to-date anchor
        gv = (1 + yt["g"]) / (1 + rbuild["price_growth"]) - 1
        if abs((1 + rbuild["volume_growth"]) * (1 + rbuild["price_growth"]) - 1 - yt["g"]) > 0.005 and -0.5 < gv < 1.0:
            rbuild = {**rbuild, "volume_growth": round(gv, 6), "volume_source": rbuild["volume_source"] + (
                f"; set so FY{yt['year']} lands on the {yt['months']}M actuals ({yt['g']:.1%} revenue growth; the "
                f"given {rbuild['volume_growth']:.1%} volume growth would not)")}
    if rbuild:                     # rev_growth comes from the volume x price build below
        book.add("Growth fades to terminal growth by the last year (1 = yes)", 1, "int", "growth_fade", "method",
                 "Volume growth fades so that volume and price growth together reach terminal growth by the last "
                 "forecast year, a steady state.")
    elif "revenue_growth" in R:
        path = R["revenue_growth"] if isinstance(R["revenue_growth"], list) else [R["revenue_growth"]]   # one rate given
        if yt:
            path = [round(yt["g"], 6)] + list(path[1:])
        researched("revenue_growth", "Revenue growth, first forecast year", "rev_growth", value=path[0])
        book.add("Growth fades to terminal growth by the last year (1 = yes)", 1, "int", "growth_fade", "method",
                 "Growth fades log-linearly from the first-year rate to terminal growth, so the last forecast year is a "
                 "steady state.")
        fc.update(g=path[0], fade=1)
    else:
        book.add("Revenue growth, each forecast year", 0.05, "pct", "rev_growth", "assumption",
                 "Placeholder: replace with a driver-based view. The last historical growth is shown above.", 0.02, 0.09)
        book.add("Growth fades to terminal growth by the last year (1 = yes)", 0, "int", "growth_fade", "method",
                 "Off: the growth placeholder is held flat.")
    book.add("Forecast years", forecast_years, "int", "forecast_years", "convention")
    if rbuild:                     # revenue = volume x price: total growth is the two together, fading the same way
        _revenue_build_inputs(book, link, rbuild, last, cur, aset, fc)
    link("Revenue, first forecast year (millions)", "=revenue_base*(1+rev_growth)", "usd", "rev_start", "Computed")
    if yt:
        _ytd_rows(book, link, yt, cur)
    if has_m:
        mp = R["ebitda_margin"]
        researched("ebitda_margin", "EBITDA margin, first forecast year", "ebitda_margin", value=mp[0])
        researched("ebitda_margin", "EBITDA margin, last forecast year", "ebitda_margin_end", value=mp[-1])
        fc.update(m=mp[0], m_end=mp[-1])
    else:
        link("EBITDA margin, last forecast year", "=ebitda_margin", "pct", "ebitda_margin_end", "Held flat")
    if has_da:
        researched("da_pct_revenue", "Depreciation and amortisation / revenue", "da_pct")
        fc["da"] = R["da_pct_revenue"]
    if has_cx:
        cp = R["capex_pct_revenue"]
        researched("capex_pct_revenue", "Capital expenditure / revenue, first forecast year", "capex_pct", value=cp[0])
        researched("capex_pct_revenue", "Capital expenditure / revenue, last forecast year", "capex_pct_end", value=cp[-1])
        fc.update(capex=cp[0], capex_end=cp[-1])
    else:
        link("Capital expenditure / revenue, last forecast year", "=capex_pct", "pct", "capex_pct_end", "Held flat")
    if has_da:                                     # the terminal capex in two parts an MD can read (M31)
        link("Terminal capex, maintenance part (equal to D&A, % of revenue)", "=MIN(capex_pct_end,da_pct)", "pct",
             "capex_maint_end", "Computed", "Replaces the assets the business uses up: equal to depreciation.")
        link("Terminal capex, growth part (% of revenue)", "=capex_pct_end-capex_maint_end", "pct", "capex_growth_end",
             "Computed", "What funds terminal growth at the return on new capital (RONIC on this tab): reinvestment "
             "rate = growth / RONIC. Growth beyond maintenance is why capex sits above D&A in the last year.")
    if has_nw:
        researched("nwc_pct_revenue", "Working capital / revenue (level; the cash flow is its change)", "nwc_pct")
        fc["nwc"] = R["nwc_pct_revenue"]
    if isinstance(answers.get("nwc_long_run"), (int, float)):
        A["nwc_end"] = float(answers["nwc_long_run"])
        hist_nwc = [f.value for f in (aset.get("nwc_pct_revenue").evidence if aset.get("nwc_pct_revenue") else [])
                    if f.source.source_id == "statements" and isinstance(f.value, (int, float))]
        if hist_nwc and not 0.6 * min(hist_nwc) <= A["nwc_end"] <= max(hist_nwc):
            from engines.valuation.records import Severity as _SevN
            aset["nwc_pct_revenue"].flag("nwc_answer_far", _SevN.REVIEW,
                                         f"The long-run working capital given ({A['nwc_end']:.0%}) is outside 0.6 to 1.0 "
                                         f"times the history ({min(hist_nwc):.0%} to {max(hist_nwc):.0%}): say what will "
                                         "free that much capital.")
            A["_nwc_far"] = True
        book.add("Working capital / revenue, long run (reached by the last forecast year)", A["nwc_end"], "pct",
                 "nwc_end", _ans_label("nwc_long_run", answers), "The level moves in a straight line from today's; the perpetuity ties "
                 "up working capital at this level.")
    if has_tx:
        ps = getattr(aset.get("tax_rate"), "_profit_share", 0.0) or 0.0
        researched("tax_rate", "Tax rate (statutory, marginal)" if not ps else
                   "Tax and employee profit share (combined rate on operating profit)", "tax_rate")
        fc["tax"] = R["tax_rate"]
        A["_profit_share"] = ps
        # one rate throughout: interest also saves the profit share, which is paid out of profit after interest
        eff = _effective_tax(fin)
        if eff:                                              # on the same basis as the marginal rate: profit share in
            eff = (eff[0] + ps * (1 - eff[0]), eff[1] + (f", plus the {ps:.1%} employee profit share" if ps else ""))
        if eff and eff[0] < R["tax_rate"] - 0.02:          # today's effective rate, moving to the marginal rate
            A["tax_rate_start"] = round(eff[0], 6)
            book.add("Tax rate, first forecast year (effective, moving to the marginal rate)", A["tax_rate_start"], "pct",
                     "tax_rate_start", "judgement: the effective rate from the statements, the incentive behind it "
                     "assumed to end over the forecast", f"Income tax / pre-tax profit, {eff[1]}. The rate moves in a "
                     "straight line to the marginal rate by the last forecast year, which also prices the debt tax "
                     "shield and the terminal value: an incentive is not assumed to last forever (Damodaran).")
    A["_forecast"] = fc
    book.section("Balance sheet claims")
    td = h("total_debt")
    if answers.get("debt_m") is not None:
        A["_debt_m"] = float(answers["debt_m"])
        read = sum(abs(fin.value(k, last) or 0) for k in ("short_debt", "long_debt")) * fin.scale / 1e6 if td else None
        if read is not None and abs(A["_debt_m"] - read) > 0.05 * max(read, 1.0):
            A.setdefault("_overrides", []).append(("debt_m", read, A["_debt_m"]))
        elif read is None:
            A["_debt_line_missing"] = True
            est_d, _how_d = _debt_workaround(fin, R)
            if est_d and abs(A["_debt_m"] - est_d) > 0.05 * max(est_d, 1.0):
                # debt away from what the finance costs imply, either way: measured against that estimate
                A.setdefault("_overrides", []).append(("debt_m", est_d, A["_debt_m"]))
        book.add("Debt (millions)", A["_debt_m"], "usd", "total_debt", _ans_label("debt_m", answers),
                 "Total borrowing the user gave (bank loans, bonds and overdrafts, not leases)"
                 + (f"; the statements read {read:,.0f} m" if read is not None else "") + ".")
    elif td:
        link("Debt (millions)", f"={td}*h_to_m", "usd", "total_debt", "Historicals")
    else:
        est, how = _debt_workaround(fin, R)
        A["_debt_m"] = est
        book.add("Debt (millions)", round(est, 6), "usd", "total_debt", "estimate (not in the statements read)", how)
        questions.append({"key": "debt_m", "ask": f"What is {company or 'the company'}'s total borrowing (bank loans, "
                          f"bonds and overdrafts, not leases) at the end of FY{last}, in millions of {cur}?",
                          "used": f"{est:,.0f} m ({how})"})
    def bridge(label, key, expr, name, why, ask, read=None):
        """A bridge item: the statements' line, else the user's answer, else zero with a question (never refused). An
        answer given where the statements have the line wins, and when it differs by more than 5% it must be confirmed
        with a reason (one rule for every item)."""
        if expr and answers.get(key) is not None and read is not None:
            A["_" + key] = float(answers[key])
            A["_ov" + key] = True
            if abs(A["_" + key] - read) > 0.05 * max(abs(read), 1.0) and key != "nci_m":
                A.setdefault("_overrides", []).append((key, read, A["_" + key]))   # minorities: valued at their share
            book.add(label, A["_" + key], "usd", name, _ans_label(key, answers), why + f" The statements read {read:,.0f} m.")
        elif expr:
            link(label, expr, "usd", name, "Historicals", why)
        elif answers.get(key) is not None:
            room = _asset_room(fin) if key in ("cash_m", "investments_m") else None
            if room is not None and float(answers[key]) > room + 1.0:
                # an asset line the statements lack cannot exceed what the balance sheet leaves room for
                questions.append({"key": key, "ask": f"The answer given for {key} ({float(answers[key]):,.0f} m) was "
                                  f"not used: the balance sheet leaves room for at most {room:,.0f} m once the lines "
                                  "read are counted. What is it?", "used": "0"})
                A["_" + key] = 0.0
                A.setdefault("_zeroed", []).append(label.split(" (")[0])
                book.add(label, 0, "usd", name, "answer set aside: zero until answered", why)
                return
            A["_" + key] = float(answers[key])
            if key in ("cash_m", "investments_m") and A["_" + key] > 0:
                A.setdefault("_bridge_answered", []).append((key, A["_" + key]))   # measured with the levers
            elif key == "leases_m" and A["_" + key] > 0:
                # a claim for a line the statements lack: an override of zero, measured either way like the others
                A.setdefault("_overrides", []).append((key, 0.0, A["_" + key]))
            book.add(label, A["_" + key], "usd", name, _ans_label(key, answers), why)
        else:
            A["_" + key] = 0.0
            A.setdefault("_zeroed", []).append(label.split(" (")[0])
            book.add(label, 0, "usd", name, "not read: zero until answered", why)
            questions.append({"key": key, "ask": ask, "used": "0 (not in the statements read)"})
    bridge("Cash (millions)", "cash_m", f"={h('cash')}*h_to_m" if h("cash") else "", "cash", "Cash and deposits at the "
           "year end.", f"How much cash and short-term deposits did the company hold at the end of FY{last}, in millions "
           f"of {cur}?", read=_read_m(fin, ("cash",)))
    bridge("Non-controlling interests (millions, book value)", "nci_m", f"={h('nci')}*h_to_m" if h("nci") else "",
           "nci_claims", "Consolidated EBITDA includes 100% of subsidiaries, so the outside shareholders' share is "
           "subtracted. At book value: when a subsidiary is material, value its stake at market.",
           f"What are the non-controlling (minority) interests in equity at the end of FY{last}, in millions of {cur} "
           "(0 if none)?", read=_read_m(fin, ("nci",)))
    te = fin.value("total_equity", last)
    nl = fin.value("nci", last)
    # a minority line read as about zero (a dash taken for 0) is no line: an answer for it is the user's, measured
    nci_absent = nl is None or (te and abs(nl) < 0.01 * abs(te))
    nci_v = nl if not nci_absent else A.get("_nci_m")
    if nl is not None and not nci_absent and answers.get("nci_m") is not None and \
            abs(float(answers["nci_m"]) - abs(nl) * fin.scale / 1e6) > 0.05 * max(abs(nl) * fin.scale / 1e6, 1.0):
        questions.append({"key": "nci_m", "ask": f"The answer given for nci_m ({float(answers['nci_m']):,.0f} m) was not "
                          f"used for the value: the statements show {abs(nl) * fin.scale / 1e6:,.0f} m, and the "
                          "minorities are valued at that share of equity. Is the statements' figure wrong?",
                          "used": "the statements' figure"})
    if nci_v and te and abs(te) > 0:
        if nci_absent:
            A["_nci_answered"] = True           # the minorities' share rests on an answer: measured as a lever
        nb = abs(nci_v) * (fin.scale / 1e6 if not nci_absent else 1.0)
        A["_nci_share"] = round(min(0.9, nb / (abs(te) * fin.scale / 1e6)), 12)
        book.add("Minorities' share of the equity value (their book share of total equity)", A["_nci_share"], "pct",
                 "nci_share", _ans_label("nci_m", answers) if nci_absent else "Statements", f"Non-controlling interests {nb:,.0f} m over total equity "
                 f"{abs(te) * fin.scale / 1e6:,.0f} m at the end of FY{last}. The minorities are valued at this share "
                 "of the DCF's equity, not at book, so the claim moves with the value; book value stays above for the "
                 "distress test.")
    inv = [h(k) for k in ("associates", "fin_investments") if h(k)]
    bridge("Associates and financial investments (millions)", "investments_m",
           "=(" + "+".join(inv) + ")*h_to_m" if inv else "", "non_op_investments",
           "Their income is not in operating EBITDA, so they are added to enterprise value at book (fair value where "
           "the statements carry it).",
           f"What are investments in associates and financial investments at the end of FY{last}, in millions of {cur} "
           "(0 if none)?", read=_read_m(fin, ("associates", "fin_investments")))
    if True:
        bridge("Lease liabilities (millions, IFRS 16)", "leases_m", f"={h('lease_liab')}*h_to_m"
           if h("lease_liab") else "", "lease_liabilities",
           "EBITDA is after IFRS 16, before lease costs (right-of-use depreciation is added back with D&A, and new "
           "leases are capex at that rate), so the lease liabilities are a claim like debt; their interest is in it.",
           f"What are the lease liabilities (current plus non-current, IFRS 16) at the end of FY{last}, in millions of "
           f"{cur} (0 if none)?", read=_read_m(fin, ("lease_liab",)))
    if h("employee_benefits"):          # 0.0.34: end-of-service and pension obligations are a debt-like claim
        bridge("Employee benefit obligations (millions: end-of-service, pensions)", "staff_obligations_m",
               f"={h('employee_benefits')}*h_to_m", "staff_obligations",
               "Owed to staff for service already given and not in free cash flow, so a claim like debt (net of any "
               "plan assets the statements show).",
               f"What are the employee benefit obligations (end-of-service, pensions) at the end of FY{last}, in "
               f"millions of {cur}?", read=_read_m(fin, ("employee_benefits",)))
    sh = h("shares")
    est_sh = _shares_from_capital(fin) if not mkt[0].shares_m else None
    cs = getattr(fin, "capital_since", None)
    if cs and cs[0] > 1.005 and mkt[0].shares_m and re.search(r"(?i)share capital|issued capital|par value|\bpar\b",
                                                               str(answers.get("shares_outstanding_m_source") or
                                                                   A.get("_shares_src") or _ans_label("shares_outstanding_m", answers))):
        # the count given was worked out from the year-end capital; capital was issued since (bonus or rights issue)
        old_sh = mkt[0].shares_m
        ye = _shares_from_capital(fin)
        if ye and abs(old_sh / ye[0] - 1) > 0.10:
            cs = None                              # the count given is not the year-end one: already adjusted
    if cs and cs[0] > 1.005 and mkt[0].shares_m and re.search(r"(?i)share capital|issued capital|par value|\bpar\b",
                                                               str(answers.get("shares_outstanding_m_source") or
                                                                   A.get("_shares_src") or _ans_label("shares_outstanding_m", answers))):
        mkt[0].shares_m = round(old_sh * cs[0], 6)
        questions.append({"key": "shares_outstanding_m", "ask": f"The share count given ({old_sh:,.1f} m) came from the "
                          f"year-end capital; the interim statements show capital issued since ({cs[1]}), so "
                          f"{mkt[0].shares_m:,.1f} m is used. Confirm today's count net of treasury shares.",
                          "used": f"{mkt[0].shares_m:,.1f} m"})
    if est_sh and cs and cs[0] > 1.005:                 # capital raised after the year end (interim statements)
        est_sh = (est_sh[0] * cs[0], est_sh[1].split("; the par")[0] + f", times {cs[0]:.4f} for the issued capital "
                  f"since the year end ({cs[1]}): {est_sh[0] * cs[0]:,.1f} m shares. Give shares_outstanding_m to "
                  "replace it.")
    if est_sh:                                          # the period-end count, found in the statements: no question
        est_sh = (round(est_sh[0], 6), est_sh[1])
        A["_shares_m"] = est_sh[0]
    if not sh and not mkt[0].shares_m and not est_sh:
        questions.append({"key": "shares_outstanding_m", "ask": "How many shares does the company have outstanding, in "
                          "millions? The enterprise and equity values stand without it; the value per share needs it.",
                          "used": "1 (so the value per share is the equity value until the count is given)"})
    if est_sh and not mkt[0].shares_m:                # issued capital over par: the period-end count, ahead of the average
        questions.append({"key": "shares_outstanding_m", "ask": "How many shares are outstanding today, in millions, "
                          "net of treasury shares and with options or convertibles in the money? The statements give "
                          "issued capital, not treasury shares or dilution.",
                          "used": f"{est_sh[0]:,.1f} m (issued capital / par value, from the statements)"})
        book.add("Shares (millions): issued capital / par value, at the year end", round(est_sh[0], 6), "num",
                 "diluted_shares", "Statements", est_sh[1])
    elif mkt[0].shares_m:                               # a count the user gave (period-end, diluted) wins over the average
        book.add("Diluted shares (millions)", mkt[0].shares_m, "num", "diluted_shares", _ans_label("shares_outstanding_m", answers),
                 "The count given is used: the statements give only the weighted average for the year."
                 if sh else "The statements' weighted average share count was not read, so the count given is used.")
    else:
        link("Shares (millions): the year's weighted average, not the period-end diluted count", (f"={sh}" if fin.share_scale == 1e6 else f"={sh}*{fin.share_scale / 1e6:g}") if sh else "=1",
             "num", "diluted_shares", "Historicals (weighted average shares)" if sh else "not read",
             "Give shares_outstanding_m (period-end, less treasury shares, plus options and convertibles in the money) "
             "to replace it." if sh else "")
    _scenario_cases(book, aset, fc, rbuild)            # base / bull / bear behind one switch (MD rubric M20)
    book.section("Cost of capital and terminal value (researched unless marked placeholder)")
    _local_rf = kd_basis(aset, mkt[0].country) == (0.0, 0.0) and _local_policy()
    A["_local_rf"] = _local_rf
    for name, lab, fmt in (("risk_free", "Risk-free rate: the local government yield (country risk is in it; no "
                            "premium added)" if _local_rf else "Risk-free rate (country risk premium included)", "pct"),
                           ("risk_free_terminal", "Terminal risk-free rate (long-run inflation plus the default "
                            "spread left in perpetuity)" if _local_rf else
                            "Terminal risk-free rate (long-run inflation, country risk included)", "pct"),
                           ("crp_fade", "Country risk premium fade by perpetuity, on equity (today's less terminal)",
                            "pct"),
                           ("ds_fade", "Sovereign default spread fade by perpetuity, on debt (its share of the premium "
                            "fade)", "pct"),
                           ("equity_risk_premium", "Equity risk premium", "pct"),
                           ("beta_unlevered", "Unlevered beta", "num"), ("cost_of_debt", "Pre-tax cost of debt", "pct"),
                           ("debt_weight", "Debt weight in the capital structure", "pct"), ("terminal_growth", "Terminal growth", "pct"),
                           ("exit_multiple", "Exit multiple, EV / EBITDA (x)", "x"), ("wacc_step", "WACC step in the grid", "pct"),
                           ("g_step", "Growth step in the grid", "pct"),
                           ("exit_step", "Exit multiple step in the grid (x)", "x"),
                           ("ronic_spread", "Return on new capital in perpetuity, less the terminal WACC", "pct")):
        if name in ("exit_multiple", "exit_step") and not A.get("_exit_method"):
            continue                       # the exit-multiple method is built only when asked for
        if name == "ronic_spread" and name not in A:
            continue                                   # given only: the default terminal value follows the last year
        if name in ("crp_fade", "ds_fade"):
            if not A.get("crp_fade"):
                continue                               # no fade: the terminal rate carries today's premium
            t_ = aset.get("terminal_country_risk_premium")
            c_ = aset.get("country_risk_premium")
            if name in (assumptions or {}):
                book.add(lab, A[name], fmt, name, _ans_label(name, answers),
                         str(((assumptions or {}).get("_why") or {}).get(name, "")))
            elif name == "crp_fade" and t_ is not None and c_ is not None:
                book.add(lab, A[name], fmt, name, _research_source(t_) + f" (today's {c_.at(0):.2%} less terminal "
                         f"{t_.at(0):.2%})", t_.reason)
            else:
                book.add(lab, A[name], fmt, name, "derived",
                         f"The premium fade times the sovereign default spread's share of the premium "
                         f"({float(getattr(t_, '_debt_share', 0) or 0):.0%}, Damodaran: the premium is the default "
                         "spread scaled by equity to bond volatility). The cost of debt carries the default spread, "
                         "not the equity premium, so it falls by this much only.")
            continue
        if name in (assumptions or {}):
            why_ = str(((assumptions or {}).get("_why") or {}).get(name, ""))
            if name == "cost_of_debt" and A.get("_kd_floor_note"):     # the floor, said where the value is
                why_ = (A["_kd_floor_note"] + " " + why_).strip()
            book.add(lab, A[name], fmt, name, _ans_label(name, answers) + (", floored" if name == "cost_of_debt" and
                     str(A.get("_kd_floor_note") or "").startswith("Floored") else ""), why_)
        elif name == "exit_multiple" and name not in srcs and _developed_country(market, answers):
            # no developed-market peer multiple was given: the exit method stands on the multiple the Gordon value implies, so
            # the two methods cannot disagree by construction until a named peer set replaces it (audit M46, M27 flags it)
            book.add("Exit multiple when the Gordon value implies none, EBITDA at or below zero (x)", 8.0, "x",
                     "exit_multiple_fallback", "placeholder, not researched",
                     "Used only when final-year EBITDA is zero or negative, so no multiple is implied.")
            book.link(lab, '=IF(ISNUMBER(dcf_impl_mult),dcf_impl_mult,exit_multiple_fallback)', fmt, name, "placeholder, not researched",
                      "The Emerging Markets industry multiple does not apply to a developed-market company, and no named peer "
                      "set was given, so this is the multiple the Gordon value implies. Replace it with a peer median "
                      "(answers exit_multiple and exit_multiple_source).")
        elif name in srcs:
            rk = "terminal_risk_free" if name == "risk_free_terminal" else name
            a = aset.get(rk)
            src = _research_source(a) if a and rk in R and a.method != "same_as_today" else "assumption"
            crp_ = aset.get("country_risk_premium")
            if name == "risk_free_terminal" and A.get("_local_rf") and a is not None and a.value is not None:
                src += (f" (long-run rate {a.value:.2%} plus the default spread left in the local yield in perpetuity "
                        f"= {A[name]:.2%}; no country premium on top)")
            elif name == "risk_free_terminal" and a is not None and crp_ is not None and crp_.value and a.value is not None:
                # the research tab shows the long-run rate alone; the input adds country risk, so say both (one rate, one story)
                src += f" (long-run rate {a.value:.2%} plus country risk premium {crp_.value:.2%} = {A[name]:.2%})"
            book.add(lab, A[name], fmt, name, src if name != "risk_free_terminal" or src != "assumption"
                     else "convention", srcs[name])
        elif name in ("wacc_step", "g_step", "exit_step"):
            book.add(lab, A[name], fmt, name, "convention", "Step between columns of the sensitivity grid.")
        elif name == "ronic_spread":
            book.add(lab, A[name], fmt, name, A.get("_ronic_how") or _ans_label("ronic", answers),
                     "In stable growth excess returns fade to zero: new capital earns the terminal cost of capital, so "
                     "the terminal value reinvests g / RONIC of NOPAT and growth neither adds nor destroys value. Raise "
                     "it only for a lasting advantage, and say what it is.")
        else:
            book.add(lab, A[name], fmt, name, "assumption", "Placeholder, not from the scans: replace and cite a source.")
    book.add("Mid-year discounting (1 = on)", 1, "int", "mid_year", "convention")
    vd, fye = _valuation_dates(fin, market)
    book.add("Valuation date", vd, "date", "valuation_date", "Given by the user" if market.get("valuation_date")
             else "the day the model was built", "Cash flows are discounted to this date.")
    book.add("Last financial year end", fye, "date", "fy_end", "Statements", "The balance sheet date: debt and cash "
             "are as at this date, and the cash generated since stays in the cash flows.")
    book.link("Years from the year end to the valuation date (stub)", "=MAX(0,MIN(1,(valuation_date-fy_end)/365.25))",
              "num", "stub_years", "Computed", "The cash flows are valued at the year end, where the debt and cash are; "
              "the equity is then rolled to the valuation date at the cost of equity, up to one year.")
    if A["_stub"] > 0:
        dvs = _dividends_since(fin, answers, A["_stub"], A.get("_profit_share"))
        if answers.get("dividends_since_m") is not None:     # the estimate without the answer, to measure it against
            A["_div_default"] = _dividends_since(fin, {}, A["_stub"], A.get("_profit_share"))[0]
        A["_div_stub"] = dvs[0]
        book.add("Dividends paid since the year end (millions)", round(dvs[0], 6), "usd", "dividends_since_fye",
                 dvs[1], "Cash paid to shareholders after the balance sheet date left the company, so it comes off the "
                 "rolled-forward equity.")
        if dvs[2]:
            questions.append({"key": "dividends_since_m", "ask": f"How much has the company paid in dividends since "
                              f"{_valuation_dates(fin, market)[1]:%d %B %Y}, in millions of {cur}?", "used": dvs[2]})
    years = [last + i for i in range(1, forecast_years + 1)]
    gform = ("=EXP(LN(1+rev_growth)+growth_fade*(LN(1+terminal_growth)-LN(1+rev_growth))*({t}-1)"
             "/MAX(1,forecast_years-1))-1")
    if rbuild:   # volume growth fades so that volume x price growth reaches terminal growth by the last year: the
        # total path is the same closed form as one growth rate, so the reverse DCF and the market check still tie
        vform = ("=EXP(LN(1+vol_growth)+growth_fade*(LN(1+terminal_growth)-LN(1+price_growth)-LN(1+vol_growth))*({t}-1)"
                 "/MAX(1,forecast_years-1))-1")
        drivers = [{"key": "gv", "label": f"{rbuild['volume_label']}: growth (%)", "formula": vform, "fmt": "pct"},
                   {"key": "vol", "label": rbuild["volume_label"], "start": "vol_start", "growth": "{gv}", "fmt": "num"},
                   {"key": "price", "label": rbuild["price_label"], "start": "price_start", "growth": "price_growth",
                    "fmt": "usd2"}]
        if rbuild.get("price_growth_end") is not None:     # both fade: the total is still the one closed form
            vform = vform.replace("LN(1+price_growth)", "LN(1+price_growth_end)")
            pform = ("=EXP(LN(1+price_growth)+growth_fade*(LN(1+price_growth_end)-LN(1+price_growth))*({t}-1)"
                     "/MAX(1,forecast_years-1))-1")
            drivers = [{"key": "gv", "label": f"{rbuild['volume_label']}: growth (%)", "formula": vform, "fmt": "pct"},
                       {"key": "vol", "label": rbuild["volume_label"], "start": "vol_start", "growth": "{gv}",
                        "fmt": "num"},
                       {"key": "gp", "label": f"{rbuild['price_label']}: growth (%)", "formula": pform, "fmt": "pct"},
                       {"key": "price", "label": rbuild["price_label"], "start": "price_start", "growth": "{gp}",
                        "fmt": "usd2"}]
        rev_expr = "{vol}*{price}"
    else:
        drivers = [{"key": "g", "label": "Revenue growth (driver)", "formula": gform, "fmt": "pct"},
                   {"key": "rev", "label": "Revenue (driver)", "start": "rev_start", "growth": "{g}", "fmt": "usd"}]
        rev_expr = "{rev}"
    out = B.dcf_block(dcf, 3, years, drivers,
                      revenue=rev_expr, margin=("ebitda_margin", "ebitda_margin_end"), title_text="DCF",
                      capex=("capex_pct", "capex_pct_end"),
                      names={"minorities": "nci_claims", "investments": "non_op_investments",
                             **({"nci_share": "nci_share"} if A.get("_nci_share") else {}),
                             "rf_terminal": "risk_free_terminal", "stub": "stub_years", "show_ronic": True,
                             **({"crp_fade": "crp_fade", "ds_fade": "ds_fade"} if A.get("crp_fade") else {}),
                             **({"div_stub": "dividends_since_fye"} if A["_stub"] > 0 else {}),
                             **({"ronic_spread": "ronic_spread"} if "ronic_spread" in A else {}),
                             "leases": "lease_liabilities",
                             **({"pensions": "staff_obligations"} if "staff_obligations" in wb.defined_names else {}),
                             **({"nwc_end": "nwc_end"} if "nwc_end" in A else {}),
                             **({"tax_shield": "tax_shield_rate"} if "tax_shield_rate" in A else {}),
                             **({"tax_start": "tax_rate_start"} if "tax_rate_start" in A else {})})
    for rr in dcf.iter_rows(min_col=1, max_col=1):
        c = rr[0]
        if isinstance(c.value, str) and "($m" in c.value:
            c.value = c.value.replace("($m", f"({fin.currency or 'currency'} m")
        elif isinstance(c.value, str) and "($)" in c.value:
            c.value = c.value.replace("($)", f"({fin.currency or 'currency'})")
    pd_ = R.get("distress_probability") or 0.0
    if pd_ > 0:                                          # rating BB or worse: weight the value for failing first
        from engines.valuation import fetchers as _VF
        dd = _VF._json("distress.json")
        book.section("Distress (synthetic rating BB or worse)")
        researched("distress_probability", "Probability of distress within ten years", "distress_prob")
        book.add("Distress sale value of assets other than cash, share of book", dd["distress_sale_fraction"], "pct",
                 "distress_sale_fraction", "convention", dd["distress_sale_note"])
        ta = h("total_assets")
        link("Total assets (millions)", f"={ta}*h_to_m" if ta else "=0", "usd", "total_assets_m",
             "Historicals" if ta else "not read")
        r0 = dcf.max_row + 2
        B.section(dcf, r0, "Distress-weighted value (Damodaran): going concern x survival + distress sale x failure", 6)
        eqn = "dcf_equity_vd" if "dcf_equity_vd" in wb.defined_names else "dcf_equity"   # at the valuation date
        rows = [("Distress sale value of the firm", "=cash+distress_sale_fraction*(total_assets_m-cash)", "usd",
                 "distress_firm_value"),
                ("Equity left after lenders, lessors and minorities in a distress sale (never above the going concern)",
                 f"=MIN({eqn},MAX(0,distress_firm_value-total_debt-nci_claims-lease_liabilities))", "usd",
                 "distress_equity"),
                ("Equity value, weighted for distress", f"={eqn}*(1-distress_prob)+distress_equity*distress_prob",
                 "usd", "dcf_equity_distress"),
                ("Value per share, weighted for distress", "=dcf_equity_distress/diluted_shares", "usd2",
                 "dcf_per_share_distress")]
        for i, (lab, expr, fmt, nm) in enumerate(rows, 1):
            dcf.cell(row=r0 + i, column=1, value=lab)
            B.formula(dcf, f"B{r0 + i}", expr, fmt)
            B.define_name(wb, nm, f"'DCF'!$B${r0 + i}")
    hist["red_checks"] = _balance_checks(wb, fin, hist)
    notes = []
    u = fin.unsure_cells()
    from engines.valuation import insight as _IN
    _IN.events_pre(wb, fin, A, A.get("_answers") or answers)    # corporate events: bridge lines before the checks
    gate = _release_gate(wb, aset, fin, hist, A, h, mkt, sh, forecast_years, questions)   # before the market check's rows
    mc = _market_check(wb, fin, A, hist, out, forecast_years, mkt,
                       shares_known=bool(sh) or bool(mkt[0].shares_m) or bool(A.get("_shares_m")))
    distress = None
    if pd_ > 0 and mc.get("dcf_per_share") is not None:
        pp = mc["ctx"]["params"]
        m = fin.scale / 1e6
        cash_m = (fin.value("cash", last) or 0) * m if fin.value("cash", last) is not None else float(A.get("_cash_m") or 0)
        ta_m = (fin.value("total_assets", last) or 0) * m
        fv = cash_m + dd["distress_sale_fraction"] * (ta_m - cash_m)
        # the same claims the sheet subtracts: debt as linked, given or estimated; minorities; leases
        nci_m = float(A.get("_nci_m") or 0) if A.get("_nci_answered") or fin.value("nci", last) is None \
            else abs(fin.value("nci", last) or 0) * m
        nci_m += abs(fin.value("lease_liab", last) or 0) * m if fin.value("lease_liab", last) is not None \
            else float(A.get("_leases_m") or 0)
        debt_m = float(A["_debt_m"]) if A.get("_debt_m") is not None else \
            sum(abs(fin.value(k, last) or 0) for k in ("short_debt", "long_debt")) * m
        gc = mc["dcf_per_share"] * pp.shares
        de = min(gc, max(0.0, fv - debt_m - nci_m))     # a forced sale is never worth more than the going concern
        w = gc * (1 - pd_) + de * pd_
        distress = {"probability": pd_, "going_concern_per_share": mc["dcf_per_share"],
                    "distress_equity_m": de, "per_share": w / pp.shares if pp.shares else None}
        aset.checks["distress"] = distress
    _save_provenance(out_path, A.get("_answers") or {}, A.get("_gap_mkt"))
    _ledger_save(_ledger_key(company, fin), A.get("_answers") or {})
    p = mc["ctx"]["params"]
    eva, fcff = MC.ev_excess_return(p, ic0=0.0), MC.ev_fcff_year_end(p)
    if eva is not None and fcff:
        aset.checks["fcff_vs_excess_return"] = {"fcff": fcff, "excess_return": eva, "gap": abs(eva - fcff) / abs(fcff)}
    aset.checks["tv_share"] = MC.tv_share_of(p)
    write_research_tab(wb, aset)
    if rbuild and rbuild.get("segments"):
        try:
            from engines.sheets import revenue_segments as _RS2
            _RS2.write_sheet(wb, rbuild["segments"], last, forecast_years, fin.currency or "")
        except Exception as _e:  # noqa: BLE001 - the tab is the evidence; the DCF stands on its chain without it
            from meshpool_harness.core.swallowed import swallowed
            swallowed(_e, "engines.sheets.scanned.revenue_segments")
    try:                                       # 0.0.34: fixed assets, debt, working capital and cost structure
        from engines.sheets import schedules as _SCH
        _SCH.add_schedules(wb, fin, forecast_years)
        _SCH.add_notes(wb, fin)
    except Exception as _e:  # noqa: BLE001 - the schedules support the DCF; it stands without them
        from meshpool_harness.core.swallowed import swallowed
        swallowed(_e, "engines.sheets.scanned.schedules")
    try:                                # 0.0.34: revenue by segment, volume and price, from the latest results release
        from engines.sheets import segments_tab as _SEGT
        _docs = list(guidance_docs or []) + sorted(Path(str(fin.path)).parent.glob("*.pdf"))
        _SEGT.add_revenue_build(wb, _docs, forecast_years)
    except Exception as e:  # noqa: BLE001 - the DCF stands without the segment build
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "engines.sheets.scanned.revenue_build")
    try:
        from engines.sheets import multiples as _MU
        _MU.write_multiples_tabs(wb, A.get("_answers") or {})
    except Exception as _e:  # noqa: BLE001 - the extra tabs are findings, not a reason to stop the build
        from meshpool_harness.core.swallowed import swallowed
        swallowed(_e, "engines.sheets.scanned.multiples")
    try:                                       # the cash-flow basis, decided by the framework and said on the Summary
        from engines.valuation import cash_flow_basis as _CFB
        _nd = (A["_debt_m"] - A["_cash_m"]) if A.get("_debt_m") is not None and A.get("_cash_m") is not None else None
        try:
            _eb = ebitda_of(fin, fin.years[-1])
        except Exception:  # noqa: BLE001 - no EBITDA read: the rule falls to the debt weight
            _eb = None
        A["_cf_basis"] = _CFB.choose(str(A.get("industry") or (market or {}).get("industry") or ""), brief or "",
                                     _nd, _eb, A.get("debt_weight"))
        if A["_cf_basis"]["basis"] != "fcff":
            from engines.valuation import budget as _BGN
            _BGN.note(
                f"The framework prefers {A['_cf_basis']['label'].lower()} here ({A['_cf_basis']['why'][0]}); this "
                "workbook values free cash flow to the firm at WACC, so read it as the cross-check.")
    except Exception as _e:  # noqa: BLE001 - the basis note is a reading aid
        from meshpool_harness.core.swallowed import swallowed
        swallowed(_e, "engines.sheets.scanned.cf_basis")
    try:
        write_summary_tab(wb, company, bool(getattr(mkt[0], 'price', None)), A.get("_answers") or {},
                          currency=fin.currency or "", basis=A.get("_cf_basis"))
    except Exception as _e:  # noqa: BLE001 - the summary is a reading aid; the model stands without it
        from meshpool_harness.core.swallowed import swallowed
        swallowed(_e, "engines.sheets.scanned.summary")
    from engines.valuation import insight as _IN
    ins = _IN.post_build(wb, fin, A, out, mc, gate, bool(rbuild), A.get("_answers") or answers,
                         cover_points=_cover_points)          # calibration, tornado, returns, ratios, substance gate
    how_to_read(wb, fin)
    for ws in wb.worksheets:
        _in_currency(ws, fin.currency, labels=False)
    from meshpool_harness import fsio as _FS
    _FS.save_office(wb, out_path)                     # never a half-written file under the user's name
    from engines.sheets import assumption_log as _AL
    _AL.record(out_path)                              # the key assumptions as built: a later hand edit gives its basis
    return {"path": str(out_path), "unsure": [c.__dict__ for c in u], "note": fin.reply_note(), "names": out,
            "historicals": hist, "notes": notes, "market": mc, "assumptions": aset.to_dict(), "distress": distress,
            "broker_targets": targets, "gate": gate, "prebuild": aset.checks.get("prebuild"), "questions": questions,
            "revenue_build": {"used": bool(rbuild), "why": rbuild_why}, **ins}


def _scenario_cases(book, aset, fc, rbuild) -> None:
    """Bull and bear on the drivers the value turns on: revenue growth (volume growth when revenue is built from
    volume x price) and the EBITDA margin path, each at the ends of its researched range (or base +/- a standard step
    when research gave no range). The base stays the researched case, selected by default, so every tie (market
    check, reverse DCF) holds on the base."""
    def rng(key, base, step):
        a = aset.get(key) if aset is not None else None
        lo, hi = getattr(a, "low", None), getattr(a, "high", None)
        ok = isinstance(lo, (int, float)) and isinstance(hi, (int, float)) and lo < base < hi
        return (hi, lo, "Research range (Assumption research tab)") if ok else \
            (base + step, base - step, f"Base {'+/-'} {step:.0%} (no researched range)")
    cases = []
    if rbuild:
        b = rbuild["volume_growth"]
        hi, lo, src = b + 0.03, b - 0.03, "Base +/- 3% (volume growth)"
        cases.append({"name": "vol_growth", "label": "Volume growth, first forecast year", "bull": round(hi, 6),
                      "bear": round(lo, 6), "fmt": "pct", "source": src})
    else:
        b = fc.get("g", 0.05)
        hi, lo, src = rng("revenue_growth", b, 0.03)
        cases.append({"name": "rev_growth", "label": "Revenue growth, first forecast year", "bull": round(hi, 6),
                      "bear": round(lo, 6), "fmt": "pct", "source": src})
    if "m" in fc:
        m0, m1 = fc["m"], fc.get("m_end", fc["m"])
        hi, lo, src = rng("ebitda_margin", m0, 0.02)
        for nm, lab, v in (("ebitda_margin", "EBITDA margin, first forecast year", m0),
                           ("ebitda_margin_end", "EBITDA margin, last forecast year", m1)):
            cases.append({"name": nm, "label": lab, "bull": round(v + (hi - m0), 6), "bear": round(v - (m0 - lo), 6),
                          "fmt": "pct", "source": src})
    book.scenarios(cases)


def _revenue_build_spec(spec) -> tuple[dict | None, str]:
    """The revenue build the caller gave (dcf_from_scanned revenue_build), checked: ({...}, "") or (None, why). Shape:
    {"volume_label": "Subscriptions (m)", "volume": 4.1, "volume_growth": 0.06, "price_label": "Revenue per
    subscription", "price_growth": 0.04, "source": "10-K FY2025 p.38", "rationale": "..."} with the last actual year's
    volume; the price is revenue / volume, so the build ties to the reported revenue. volume_source / price_source
    override source per driver."""
    if not spec:
        return None, ""
    if not isinstance(spec, dict):
        return None, "revenue_build must be an object"
    def num(k):
        v = spec.get(k)
        try:
            return float(str(v).replace(",", "").rstrip("%")) / (100 if str(v).strip().endswith("%") else 1)
        except (TypeError, ValueError):
            return None
    vol, gv, gp = num("volume"), num("volume_growth"), num("price_growth")
    if not vol or vol <= 0:
        return None, "revenue_build needs volume: the last actual year's volume (units, customers, subscribers)"
    if gv is None or gp is None or not -0.5 < gv < 1.0 or not -0.3 < gp < 0.5:
        return None, "revenue_build needs volume_growth and price_growth as rates (0.06 for 6%)"
    src = str(spec.get("source") or "").strip()
    vs, ps = str(spec.get("volume_source") or src).strip(), str(spec.get("price_source") or src).strip()
    if not vs or not ps:
        return None, "revenue_build needs a source for the volume and the price growth (document, page, date)"
    return {"volume": vol, "volume_growth": gv, "price_growth": gp,
            "volume_label": str(spec.get("volume_label") or "Volume (units)")[:60],
            "price_label": str(spec.get("price_label") or "Revenue per unit")[:60],
            "volume_source": vs, "price_source": ps, "rationale": str(spec.get("rationale") or "")[:400],
            **({"price_growth_end": pe} if (pe := num("price_growth_end")) is not None and -0.3 < pe < 0.5 else {}),
            **({"segments": spec["segments"]} if spec.get("segments") else {})}, ""


def _revenue_build_inputs(book, link, rb, last, cur, aset, fc) -> None:
    """The volume x price inputs on the Inputs tab, and rev_growth as their product (replacing the researched rate,
    which stays on the Assumption research tab as the cross-check)."""
    a = aset.get("revenue_growth") if aset is not None else None
    researched = getattr(a, "value", None)
    researched = researched[0] if isinstance(researched, (list, tuple)) and researched else researched
    book.section("Revenue build: volume x price (each driver sourced)")
    book.add(f"{rb['volume_label']}, FY{last}", rb["volume"], "num", "vol_base", rb["volume_source"],
             rb["rationale"] or "The volume the company reports, last actual year.")
    link(f"{rb['price_label']} (revenue in {cur} m / volume), FY{last}", "=revenue_base/vol_base",
         "num2", "price_base", "Computed", "Revenue / volume, so the build ties to the reported revenue.")
    book.add(f"{rb['volume_label']}: growth, first forecast year", rb["volume_growth"], "pct", "vol_growth",
             rb["volume_source"], "Fades so that volume and price growth together reach terminal growth by the last year.")
    if rb.get("price_growth_end") is not None:   # value drivers: price fades to long-run inflation (insight hook)
        book.add(f"{rb['price_label']}: growth, first forecast year", rb["price_growth"], "pct", "price_growth",
                 rb["price_source"], "Pricing, mix and inflation now; fades to long-run inflation by the last year.")
        book.add(f"{rb['price_label']}: growth, last forecast year (long-run inflation)", rb["price_growth_end"], "pct",
                 "price_growth_end", "Long-run inflation of the currency (country reference)",
                 "In the long run the price grows with inflation; volume carries the real growth.")
    else:
        book.add(f"{rb['price_label']}: growth per year", rb["price_growth"], "pct", "price_growth", rb["price_source"],
                 "Held flat: pricing, mix and inflation.")
    link("Revenue growth, first forecast year: (1 + volume growth) x (1 + price growth) - 1",
         "=(1+vol_growth)*(1+price_growth)-1", "pct", "rev_growth", "Computed",
         "From the build." + (f" The researched total growth was {researched:.1%} (Assumption research tab): the "
                              "cross-check." if isinstance(researched, (int, float)) else ""))
    link(f"{rb['volume_label']}, first forecast year", "=vol_base*(1+vol_growth)", "num", "vol_start", "Computed")
    link(f"{rb['price_label']}, first forecast year", "=price_base*(1+price_growth)", "num2", "price_start", "Computed")
    fc.update(g=(1 + rb["volume_growth"]) * (1 + rb["price_growth"]) - 1, fade=1)


def ytd_anchor(fin, answers: dict | None, last) -> dict | None:
    """The first forecast year anchored on the months already reported: {year, months, rev, prior, fy, rest, anchor,
    g, src}. From the interim statements read (fin.ytd) or the answers ytd_revenue_m, ytd_revenue_prior_m, ytd_months,
    ytd_source; None when neither gives the current year. 0.0.34 (the owner's Edita review): FY2026E revenue of 25,800
    implied the fourth quarter up 1% while nine months were up 32.6%. The rest of the year is last year's rest at the
    year-to-date growth; amounts in millions."""
    a = answers or {}
    yt = dict(getattr(fin, "ytd", None) or {})
    if a.get("ytd_revenue_m") is not None and a.get("ytd_revenue_prior_m") is not None:
        yt = {"rev": a["ytd_revenue_m"], "prior": a["ytd_revenue_prior_m"], "months": a.get("ytd_months", 9),
              "year": a.get("ytd_year", int(str(last)[:4]) + 1),
              "src": str(a.get("ytd_source") or _ans_label("ytd_revenue_m", a))}
    try:
        rev, prior, months, year = float(yt["rev"]), float(yt["prior"]), int(yt.get("months") or 9), int(yt["year"])
    except (KeyError, TypeError, ValueError):
        return None
    fy = fin.value("revenue", last)
    if fy is None or year != int(str(last)[:4]) + 1 or not (0 < months < 12) or prior <= 0 or rev <= 0:
        return None
    fy_m = abs(fy) * fin.scale / 1e6
    if not 0.4 * fy_m * months / 12 < prior < 1.05 * fy_m:          # the prior year-to-date must sit inside its year
        return None
    rest = (fy_m - prior) * rev / prior
    anchor = rev + rest
    if rest <= 0 or not -0.5 < anchor / fy_m - 1 < 1.5:            # an impossible year: the figures do not fit
        return None
    return {"year": year, "months": months, "rev": rev, "prior": prior, "fy": fy_m, "rest": rest, "anchor": anchor,
            "g": anchor / fy_m - 1, "src": str(yt.get("src") or "interim statements")}


def _ytd_rows(book, link, yt: dict, cur: str) -> None:
    m, y = yt["months"], yt["year"]
    book.section(f"FY{y}: anchored on the {m} months already reported")
    book.add(f"Revenue, {m}M FY{y}, reported ({cur} m)", round(yt["rev"], 3), "usd", "ytd_rev", yt["src"],
             "The months already reported: the first forecast year starts from them.")
    book.add(f"Revenue, {m}M FY{y - 1}, reported ({cur} m)", round(yt["prior"], 3), "usd", "ytd_rev_prior", yt["src"],
             "The same months a year earlier (the comparative column).")
    link(f"Rest of FY{y}: the rest of FY{y - 1} grown at the {m}-month rate ({cur} m)",
         "=(revenue_base-ytd_rev_prior)*ytd_rev/ytd_rev_prior", "usd", "ytd_rest", "Computed",
         "Seasonality kept: the last months take the same share of the year as a year earlier.")
    link(f"FY{y} revenue anchored on the actuals ({cur} m)", "=ytd_rev+ytd_rest", "usd", "ytd_anchor_rev", "Computed")
    link(f"First forecast year against the anchor (0% = on it)", "=rev_start/ytd_anchor_rev-1", "pct", "ytd_gap",
         "Check", "The build's first year is set to the anchor; a gap here means an input was changed by hand.")


def _effective_tax(fin):
    """(average effective tax rate, the years) over the last three years with a profit, from the statements."""
    yrs = [y for y in fin.years[-3:] if (fin.value("pretax_income", y) or 0) > 0 and fin.value("income_tax", y) is not None]
    if not yrs:
        return None
    r = [abs(fin.value("income_tax", y)) / fin.value("pretax_income", y) for y in yrs]
    v = max(0.0, min(0.6, sum(r) / len(r)))
    return v, ("FY" + str(yrs[0]) if len(yrs) == 1 else f"average of FY{yrs[0]} to FY{yrs[-1]}")


PARS = (0.01, 0.1, 0.2, 0.25, 0.5, 1.0, 2.0, 2.5, 5.0, 10.0, 20.0, 25.0, 50.0, 100.0)


def _shares_from_capital(fin):
    """(shares in millions at the year end, how) from the issued capital line: capital / par value, the par chosen as
    the one whose count is nearest to profit / basic EPS (within 30%). None when the lines are not there."""
    last = fin.years[-1]
    cap, eps, ni = (fin.value(k, last) for k in ("share_capital", "eps", "net_income"))
    if not cap or not eps or not ni or eps <= 0 or ni <= 0:
        return None
    capc, nic = abs(cap) * fin.scale, ni * fin.scale
    implied = nic / eps
    par = min(PARS, key=lambda x: abs(capc / x / implied - 1))
    n = capc / par
    how = f"({nic / 1e6:,.1f} m / {eps:g} = {implied / 1e6:,.1f} m"
    ie = getattr(fin, "interim_eps", None)
    if ie:
        # the latest interim's own profit / EPS: the year's weighted average can sit far from the year-end count (Edita
        # FY2025: 1,154 m weighted against 1,400 m at the year end after a bonus issue and a buyback, so par 0.25 read
        # 1,120 m and the value per share came out a quarter too high); the interim, restated for any issue since,
        # agrees with the capital it prints (418.9 m / 0.2 = 2,094 m against 2,089 m implied)
        icap, iimp, iname = ie
        ipar = min(PARS, key=lambda x: abs(icap / x / iimp - 1))
        if abs(icap / ipar / iimp - 1) <= 0.10:
            par, n = ipar, capc / ipar
            how = (f"in {iname}: issued capital {icap / 1e6:,.1f} m at {ipar:g} = {icap / ipar / 1e6:,.1f} m against "
                   f"{iimp / 1e6:,.1f} m implied; FY{last}'s own {nic / 1e6:,.1f} m / {eps:g} = {implied / 1e6:,.1f} m")
            implied = n
    if abs(n / implied - 1) > 0.30:
        return None
    return n / 1e6, (f"Issued and paid-up capital {capc / 1e6:,.1f} m at a par value of {par:g} = {n / 1e6:,.1f} m shares "
                     f"at the end of FY{last}; the par is the one that agrees with profit / basic EPS "
                     f"{how}, which uses the weighted average and profit "
                     "after appropriations). Treasury shares and dilution were not read: give shares_outstanding_m to "
                     "replace it.")


WEIGHTY_PREFIX = ("valuation_date", "rate_step", "exit_multiple", "market_gap", "capex_solve", "shares_check",
                  "dividends_zero", "fixed_long_run", "unlisted", "nwc_long_run", "ebitda_margin_end",
                  "terminal_growth", "local_yield")


GROUNDS = {   # why a weighty item can stand: one of these, and a sentence
    "valuation_date": ("no_material_change", "interim_checked"),
    "rate_step": ("curve_inverted", "policy_easing", "inflation_target"),
    "exit_multiple": ("higher_cost_of_capital", "lower_returns", "smaller_than_peers", "slower_growth"),
    "market_gap": ("market_prices_recovery", "market_overvalues", "information_not_in_statements"),
    "capex_solve": ("maintenance_only", "asset_light", "capacity_in_place"),
    "fixed_long_run": ("outsourcing", "assets_sold_or_leased", "asset_light_shift"),
    "unlisted": ("private_company", "delisted", "listing_suspended"),
    "local_yield": ("auction_result", "market_quote"),
    "nwc_long_run": ("inventory_programme", "terms_renegotiated", "mix_shift"),
    "ebitda_margin_end": ("cost_programme", "pricing_recovery", "mix_shift", "management_guidance"),
    "terminal_growth": ("real_growth_lower", "market_shrinking", "conservative_case"),
    "shares_check": ("treasury_shares", "dilution", "period_end_versus_average"),
    "dividends_zero": ("no_dividend_declared", "dividend_cancelled"),
    "override": ("statements_misread", "later_figure", "restated"),
}


GROUNDS["judgement"] = ("agree_with_reasoning", "own_analysis", "management_guidance")
_NUM = re.compile(r"-?\d+(?:[.,]\d+)?")


UNITS = {"rate_step": r"\s*(%|per ?cent|points?|pts?|pp|percentage points?)",
         "exit_multiple": r"\s*(x|times)\b", "valuation_date": r"\s*months?\b",
         "market_gap": r"\s*(%|per ?cent)", "capex_solve": r"\s*(%|per ?cent)", "fixed_long_run": r"\s*(%|per ?cent)",
         "nwc_long_run": r"\s*(%|per ?cent)", "ebitda_margin_end": r"\s*(%|per ?cent)",
         "terminal_growth": r"\s*(%|per ?cent)", "local_yield": r"\s*(%|per ?cent)",
         "shares_check": r"\s*(m\b|mn\b|million|%|per ?cent)"}
_NUMU = re.compile(r"(?<![\w.])(-?\d+(?:[.,]\d+)?)")


def _cites(why: str, targets, unit: str | None = None, others=()) -> bool:
    """Whether the sentence names the figure it confirms, as the question shows it: a number within 15% (or the
    absolute tolerance) of a target, written with its unit (2.2x, 5.7 points, 11 months, 7.8%). A sentence of more
    than three numbers, or whose figure is another item's too, confirms nothing: a list of numbers is not a reason."""
    txt = str(why or "")
    hits = list(_NUMU.finditer(txt))
    if len(hits) > 3:
        return False
    for h in hits:
        t = h.group(1)
        try:
            n = float(t.replace(",", ".") if t.count(",") == 1 and len(t.split(",")[1]) != 3 else t.replace(",", ""))
        except ValueError:
            continue
        if unit and not re.match(unit, txt[h.end():], re.I):
            continue
        err = lambda ts: min((abs(n - v) / max(0.15 * abs(v), tol, 1e-9) for v, tol in ts), default=9.0)  # noqa: E731
        if err(targets) <= 1 and err(targets) <= err(others):
            return True
    return False


GROUND_WORDS = {   # a ground counts only with a sentence about it
    "no_material_change": r"interim|quarter|month|half.year|h1|q[1-4]", "interim_checked": r"interim|quarter|month|q[1-4]",
    "curve_inverted": r"curve|yield", "policy_easing": r"cut|easing|policy|central bank", "inflation_target": r"inflation",
    "higher_cost_of_capital": r"cost of capital|funding|wacc|rate|risk", "lower_returns": r"return|margin",
    "smaller_than_peers": r"small|peer|size", "slower_growth": r"growth",
    "market_prices_recovery": r"recover", "market_overvalues": r"overval|expensive|sentiment|bubble",
    "information_not_in_statements": r"announc|disclos|news|contract|deal|not in the statements",
    "maintenance_only": r"maint|replac|worn", "asset_light": r"lease|outsourc|asset", "capacity_in_place": r"capacity|utili[sz]",
    "treasury_shares": r"treasury|buy.?back", "dilution": r"option|convertib|dilut", "period_end_versus_average": r"average|period",
    "no_dividend_declared": r"dividend|agm|declar", "dividend_cancelled": r"dividend|cancel",
    "statements_misread": r"read|page|note|statement", "later_figure": r"later|interim|quarter|update", "restated": r"restat",
    "outsourcing": r"outsourc|contract", "assets_sold_or_leased": r"sold|sale|lease", "asset_light_shift": r"asset|lease|light",
    "private_company": r"private|unlisted|not listed", "delisted": r"delist", "listing_suspended": r"suspend",
    "inventory_programme": r"inventor|stock", "terms_renegotiated": r"terms|days|supplier|customer|receivab|payab",
    "mix_shift": r"mix|segment|export|product", "cost_programme": r"cost|efficien|saving", "pricing_recovery": r"pric",
    "management_guidance": r"guid|management|target", "real_growth_lower": r"real|volume|population|growth",
    "market_shrinking": r"declin|shrink|matur", "conservative_case": r"conservativ|prudent|downside",
    "agree_with_reasoning": r"agree|because|reason", "own_analysis": r"analys|our|my|we",
    "auction_result": r"auction|tender", "market_quote": r"quote|screen|bloomberg|reuters|traded|secondary market", }


GROUND_WORDS = {k: r"\b(?:" + v + ")" for k, v in GROUND_WORDS.items()}
for _k, _v in (("higher_cost_of_capital", r"\b(?:cost of capital|funding|wacc|rates?\b|risk)"),
               ("real_growth_lower", r"\b(?:real\b|volume|population|growth)"),
               ("own_analysis", r"\b(?:analys|our\b|my\b|we\b)"),
               ("inventory_programme", r"\b(?:inventor|stock (?:days|levels?|turn))")):
    GROUND_WORDS[_k] = _v


def _confirmed(conf, figures: dict | None = None, judged=(), facts: dict | None = None,
               why_not: dict | None = None) -> set:
    """The codes a person confirmed. A list is enough for light items. The weighty ones (the age of the balance sheet,
    the fall in the rate, the terminal multiple, the gap to the market, the capex solve, an override of the
    statements, the model's judgements) count only as confirm={code: {"ground": one of GROUNDS, "why": a sentence}},
    and the sentence must name the figure confirmed (figures[code]), so a confirmation is tied to its size: when the
    figure moves, the old sentence no longer confirms it. why_not, when given, collects why each was not counted."""
    if isinstance(conf, dict):
        items = conf.items()
    elif isinstance(conf, (list, tuple, set)):
        items = ((c, "") for c in conf)
    else:
        return set()
    from engines.valuation.answers import substantive
    figures, out = figures or {}, set()
    wn = why_not if why_not is not None else {}
    for c, why in items:
        c = str(c)
        heavy = c.startswith("override_") or c in WEIGHTY_PREFIX or c in judged
        if not heavy:
            out.add(c)
            continue
        g = GROUNDS.get("override" if c.startswith("override_") else c, ()) + (GROUNDS["judgement"] if c in judged else ())
        if not isinstance(why, dict) or why.get("ground") not in g:
            wn[c] = "it needs {\"ground\": one of " + ", ".join(g) + ", \"why\": a sentence}"
            continue
        if not substantive(why.get("why")):
            wn[c] = "the sentence is too short to say why (at least four different words of four letters or more)"
            continue
        gr = why["ground"]
        if (facts or {}).get(c, {}).get(gr) is False:      # the model says the ground does not hold here
            wn[c] = f"the model's own figures contradict {gr} here"
            continue
        if GROUND_WORDS.get(gr) and not re.search(GROUND_WORDS[gr], str(why.get("why")), re.I):
            wn[c] = f"the sentence does not speak to {gr.replace('_', ' ')}"
            continue
        if figures.get(c):
            unit = UNITS.get(c) or (r"\s*(%|per ?cent)" if c in judged else None)
            others = [t for k, ts in figures.items() if k != c and UNITS.get(k) == UNITS.get(c) for t in ts]
            if not _cites(why.get("why"), figures[c], unit, others):
                wn[c] = "the sentence does not name the figure with its unit" + _figure_text(c, figures)
                continue
        out.add(c)
    return out


def _figure_text(c: str, figures: dict) -> str:
    t = figures.get(c)
    u = {"rate_step": " points", "exit_multiple": "x", "valuation_date": " months", "market_gap": "%",
         "capex_solve": "%", "fixed_long_run": "%", "nwc_long_run": "%", "ebitda_margin_end": "%",
         "terminal_growth": "%"}.get(c, "")
    return f" [name {t[0][0]:g}{u} in the why]" if t else ""


def _yield_floor(country, currency):
    """The lowest local 10-year yield the references can support: above long-run inflation (IMF) plus one point,
    and above the sovereign default spread (Damodaran) plus two points, else the risk-free rate would be negative or
    below inflation."""
    from engines.valuation import fetchers as _VF
    try:
        name = _VF.country_name(country or "") if country else ""
        row = (_VF.imf()["rows"].get(name.lower()) or {}) if name else {}
        if not row and currency:
            row = next((r for r in _VF.imf()["rows"].values() if r.get("currency") == str(currency).upper()), {})
            name = next((n for n, r in _VF.imf()["rows"].items() if r is row), name)
        sp = float((_VF.damodaran()["countries"]["rows"].get(name.title() if name else "", {}) or
                    _VF.damodaran()["countries"]["rows"].get(name, {}) or {}).get("default_spread") or 0.0)
    except Exception:  # noqa: BLE001
        return None, ""
    infl = float(row.get("inflation") or 0.0)
    lo = max(infl + sp + 0.005, sp + 0.02)
    return lo, (f"a 10-year yield under {lo:.1%} would put the risk-free rate below long-run inflation ({infl:.1%}) "
                f"once the {sp:.1%} default spread is taken off: a local government cannot borrow for ten years at a "
                "negative real rate after its default risk")


def _lever_questions(p, aset, A, ans, base) -> list:
    """When growth destroys value, the inputs that decide it, each as a question with its bound and the value it
    would give at that bound: the long-run margin, the fixed assets each unit of revenue needs, terminal growth."""
    import copy as _c
    from engines.sheets import market_check as MC
    out = []
    if not p.shares:
        return out
    cur = p.capex + p.dcx

    def val(q):
        try:
            return MC.price_of(q)
        except Exception:  # noqa: BLE001
            return None
    em = aset.get("ebitda_margin")
    if em is not None and "ebitda_margin_end" not in ans:
        hist = [f.value for f in em.evidence if f.source.source_id == "statements" and isinstance(f.value, float)]
        hi = max(hist) if hist else None
        if hi and hi > em.path[-1] + 0.001:
            q = _c.copy(p)
            q.dm = hi - q.m
            v = val(q)
            out.append({"key": "ebitda_margin_end", "ask": f"What long-run EBITDA margin can the business earn? The "
                        f"forecast ends at {em.path[-1]:.1%}; at most {hi:.1%} (its best year), which "
                        f"would give about {v:,.2f} a share" + (f" against {base:,.2f}" if base else "") + ". Say why with "
                        "the figure (cost programme, pricing recovery, mix).", "used": f"{em.path[-1]:.1%}"})
    f0 = A.get("_fixed0")
    if f0 and "fixed_long_run" not in ans:
        lo = 0.6 * f0
        q = _c.copy(p)
        q.dcx = max(_floor_at(p.da, lo, p.gt), cur if cur > _floor_at(p.da, A.get("_fixed"), p.gt) + 1e-4 else 0) - q.capex
        v = val(q)
        out.append({"key": "fixed_long_run", "ask": f"Fixed assets are {f0:.0%} of revenue today. What will they be in "
                    f"the long run? At least {lo:.0%}, which would give about {v:,.2f} a share"
                    + (", with capex_end lowered to match (the capex you gave governs now)"
                       if cur > _floor_at(p.da, A.get("_fixed"), p.gt) + 1e-4 else "")
                    + ". Say how (outsourcing, assets sold or leased) with the figure.", "used": f"{f0:.0%}"})
    il = A.get("_infl_long")
    if il is not None and "terminal_growth" not in ans and p.gt > il + 0.001:
        q = _c.copy(p)
        q.gt = il
        if q.gtf is not None:
            q.gtf = il
        q.dcx = max(_floor_at(p.da, A.get("_fixed"), il), p.da * (1 + il)) - q.capex if cur <= \
            _floor_at(p.da, A.get("_fixed"), p.gt) + 1e-4 else q.dcx
        v = val(q)
        out.append({"key": "terminal_growth", "ask": f"What terminal growth should the perpetuity use? It is "
                    f"{p.gt:.1%}; with no real growth it is long-run inflation, {il:.1%}, which would give about {v:,.2f} "
                    "a share.", "used": f"{p.gt:.1%}"})
    return out


REVIEW_KEYS = ("tax_rate", "terminal_growth", "da_pct_revenue", "nwc_pct_revenue")
LEVER_LIMIT = 0.50     # a long-run lever adding more than this to the value needs a ground the model can verify
MISSING_LIMIT = 0.15   # answers for lines the statements lack, raising the value over the estimates, together
DOWN_LIMIT = 0.25      # an unverified claim cutting the value by more than this is measured like one raising it
INDUSTRY_LIMIT = 0.25  # the industry argument has no ground the model can check: a tighter limit
YIELD_PREMIUM = 0.03   # today's local yield over the long-run rate plus default risk, as a reference when none is read


def _shares_line_m(fin) -> float | None:
    v = fin.value("shares", fin.years[-1])
    return abs(v) * getattr(fin, "share_scale", fin.scale) / 1e6 if v else None


def _forecast_points(assumptions: dict, years: int) -> dict:
    """The points of a forecast the value mirror needs: first-year growth, the margin path's ends, the working capital
    level, first-year capex and the number of years."""
    def ends(k):
        a = assumptions.get(k)
        if a is None or a.value is None:
            return None, None
        pth = a.path if isinstance(a.value, list) else [a.at(0)]
        return pth[0], pth[-1]
    g0, _ = ends("revenue_growth")
    m0, m1 = ends("ebitda_margin")
    w0, _ = ends("nwc_pct_revenue")
    c0, c1 = ends("capex_pct_revenue")
    return {"g": g0, "m0": m0, "m1": m1, "nwc": w0, "capex": c0, "capex_end": c1, "n": years}


def _lever_value(p, A, ans, applied: set):
    """The value per share with only these long-run levers at the user's answers and the rest at the researched
    figures: margin, terminal growth (and the growth fade), fixed asset intensity (through the capex floor) and
    long-run working capital. Capex at its floor moves with the floor; a capex the user gave above it stays."""
    import copy as _c
    from engines.sheets import market_check as MC
    q = _c.copy(p)
    prv = A.get("_pre_review") or {}
    if prv and "review" not in applied:        # the reviewer's moves undone
        if "tax_rate" in prv:
            q.tax = prv["tax_rate"]
        if "terminal_growth" in prv:
            q.gt = prv["terminal_growth"]
        if "da_pct_revenue" in prv:
            q.da = prv["da_pct_revenue"]
        if "nwc_pct_revenue" in prv:
            q.nwc = prv["nwc_pct_revenue"]
    pre = A.get("_pre_analyst")
    if pre and "analyst" not in applied:       # the analyst's choices undone: the forecast as researched
        if pre.get("g") is not None:
            q.g = pre["g"]
        if pre.get("m0") is not None and pre.get("m1") is not None:
            q.m, q.dm = pre["m0"], pre["m1"] - pre["m0"]
        if pre.get("nwc") is not None:
            q.nwc = pre["nwc"]
        if pre.get("capex") is not None:
            q.capex = pre["capex"]
        if pre.get("n"):
            q.n = int(pre["n"])
    if "ebitda_margin_end" not in applied and A.get("_margin_was") is not None:
        q.dm = A["_margin_was"] - q.m
    g_base = prv["terminal_growth"] if ("review" not in applied and "terminal_growth" in prv) else p.gt
    g = g_base if ("terminal_growth" in applied or A.get("_growth_was") is None) else A["_growth_was"]
    q.gt = g
    if q.gtf is not None and (g != p.gt):
        q.gtf = g                               # the growth fade moves with the terminal growth it fades to
    f_user, f0 = A.get("_fixed"), A.get("_fixed0")
    f = f_user if "fixed_long_run" in applied else f0     # unread PP&E: no fixed capital, as without the answer
    cur = p.capex + p.dcx
    at_floor = abs(cur - _floor_at(p.da, f_user, p.gt)) < 1e-4     # capex actually at its floor, however it got there
    if pre and "analyst" not in applied and pre.get("capex_end") is not None and not at_floor:
        cur = pre["capex_end"]                  # the last-year capex before the analyst, not its top-up
    new = _floor_at(q.da, f, g)
    q.dcx = (new if at_floor else max(cur, new)) - q.capex
    if "nwc_long_run" not in applied:
        q.nwc_end = None
        if A.get("_nwc_industry") is not None:
            q.nwc = A["_nwc_industry"]          # the industry level the build used before the answer
    if "revenue_mix" not in applied and A.get("_crp_shift"):
        q.rf += A["_crp_shift"]                 # the whole home-country premium, as without the split
        if q.rft is not None:
            q.rft += A["_crp_shift"]
    if "other_income_operating" not in applied and A.get("_oi_share"):
        q.m -= A["_oi_share"]                   # other income out of EBITDA, as researched
    for k_, read_, v_ in A.get("_overrides") or []:     # the statements' figure where the user overrode it
        if f"override_{k_}" in applied:
            continue
        if k_ in ("debt_m", "leases_m"):
            q.debt += read_ - v_
        elif k_ == "cash_m":
            q.cash += read_ - v_
        elif k_ == "investments_m":
            q.cash += read_ - v_                # the value counts investments with cash (and in the minorities' share)
            q.inv += read_ - v_
    for k_, v_ in A.get("_bridge_answered") or []:     # a line the statements lack, answered: as without the answer
        if f"answer_{k_}" not in applied:
            q.cash -= v_
            if k_ == "investments_m":
                q.inv -= v_
    if "industry" not in applied and A.get("_beta_market") is not None:
        q.bu = A["_beta_market"]                 # the market's beta and debt weight, as without the industry
        if A.get("_dw_market") is not None and 0 <= A["_dw_market"] < 1:
            q.dw = A["_dw_market"]
        if "ebitda_margin_end" not in applied and A.get("_margin_cf_end") is not None:
            q.dm = A["_margin_cf_end"] - q.m     # the margin moving toward the market's margin, not the industry's
    if "local_yield" not in applied and A.get("_yield_low"):
        d_ = A["_yield_low"][1] - A["_yield_low"][0]
        q.rf += d_                               # the long-run rate plus default risk, as without the low yield
        if q.rft is not None:
            q.rft += d_
    if "answer_dividends_since_m" not in applied and A.get("_div_default") is not None:
        q.div = A["_div_default"]               # the dividend the statements imply, as without the answer
    if "answer_nci_m" not in applied and A.get("_nci_answered"):
        q.nci_s, q.nci_b = 0.0, 0.0             # no minorities, as without the answer
    if "shares_outstanding_m" not in applied and A.get("_shares_read") and A.get("_shares_used_lever"):
        q.shares = A["_shares_read"]            # the shares the statements give
    try:
        return MC.price_of(q) if q.shares else None
    except Exception:  # noqa: BLE001
        return None


def _default_spread(country) -> float:
    from engines.valuation import fetchers as _VF
    try:
        return float((_VF.damodaran()["countries"]["rows"].get(_VF.country_name(country)) or {}).get("default_spread")
                     or 0.0) if country else 0.0
    except Exception:  # noqa: BLE001
        return 0.0


def _crp_shift(aset, country) -> float | None:
    """How far the revenue split lowered the country risk premium below the home country's (Damodaran)."""
    from engines.valuation import fetchers as _VF
    c = aset.get("country_risk_premium")
    if c is None or c.value is None or not country:
        return None
    try:
        home = (_VF.damodaran()["countries"]["rows"].get(_VF.country_name(country)) or {}).get("crp")
    except Exception:  # noqa: BLE001
        return None
    return (float(home) - c.at(0)) if home is not None else None


def _real_decline_years(fin, infl) -> int:
    """The longest run of years in which revenue grew less than long-run inflation (a real decline)."""
    if infl is None:
        return 0
    ys = sorted(fin.years)
    run = best = 0
    for a, b in zip(ys, ys[1:]):
        ra, rb = fin.value("revenue", a), fin.value("revenue", b)
        if ra and rb and rb / ra - 1 < infl:
            run += 1
            best = max(best, run)
        else:
            run = 0
    return best


def _fixed_trend(fin) -> float | None:
    """The change in fixed assets / revenue over the years read (negative: falling)."""
    ys = sorted(fin.years)
    pts = [(abs(fin.value("ppe", y)) / abs(fin.value("revenue", y))) for y in ys
           if fin.value("ppe", y) and fin.value("revenue", y)]
    # two years prove nothing: under inflation historical-cost assets fall against revenue on their own; and the
    # assets themselves must fall in nominal terms, not only against an inflated revenue
    ppe = [abs(fin.value("ppe", y)) for y in ys if fin.value("ppe", y)]
    if len(pts) < 3 or not all(b < a for a, b in zip(ppe, ppe[1:])):
        return None if len(pts) < 3 else 0.0
    return pts[-1] - pts[0]


def _nwc_points(fin) -> list:
    out = []
    for y in sorted(fin.years):
        r, i, rc, py = (fin.value(k, y) for k in ("revenue", "inventory", "receivables", "payables"))
        if r and i is not None and rc is not None and py is not None:
            out.append((abs(i) + abs(rc) - abs(py)) / abs(r))
    return out


def _trend_reach(pts: list) -> float | None:
    """How far a falling history supports going: the last level plus the fall the history shows once more, and never
    under 0.6 times the lowest level. None unless the series fell every year over three years or more."""
    if len(pts) < 3 or not all(b < a for a, b in zip(pts, pts[1:])):
        return None
    return max(0.6 * min(pts), pts[-1] + (pts[-1] - pts[0]))


def _nwc_trend(fin) -> float | None:
    """The change in working capital / revenue over three years or more (negative: falling every year)."""
    ys = sorted(fin.years)
    pts = []
    for y in ys:
        r, i, rc, py = (fin.value(k, y) for k in ("revenue", "inventory", "receivables", "payables"))
        if r and i is not None and rc is not None and py is not None:
            pts.append((abs(i) + abs(rc) - abs(py)) / abs(r))
    if len(pts) < 3:
        return None
    return pts[-1] - pts[0] if all(b < a for a, b in zip(pts, pts[1:])) else 0.0


def _long_inflation(country, currency) -> float | None:
    """Long-run inflation (IMF) for the country, or the reporting currency's country."""
    from engines.valuation import fetchers as _VF
    try:
        name = _VF.country_name(country) if country else _country_of_currency(currency)
        v = (_VF.imf()["rows"].get(str(name or "").lower()) or {}).get("inflation")
        return float(v) if v is not None else None
    except Exception:  # noqa: BLE001
        return None


def _floor_at(da, fixed, g) -> float:
    fx = fixed * g / (1 + g) if fixed and fixed > 0 else 0.0
    return max(da * (1 + g), da + fx)


CAPITAL_INTENSIVE = re.compile(r"(?i)util|power|electric|telecom|oil|gas|energy|mining|metal|steel|shipping|airline|air "
                               r"transport|semiconductor|real estate|reit|construction|cement|building material|chemical|"
                               r"paper|auto|rail|trucking|transport|infrastructure|hotel|lodging|cable|water|fertili")


def _history_ratio(fin, key: str) -> float | None:
    """The company's highest year of key / revenue (capex, or working capital for "nwc"), from the statements."""
    best = None
    for y in fin.years:
        rev = fin.value("revenue", y)
        if not rev:
            continue
        if key == "nwc":
            parts = [fin.value(k, y) for k in ("receivables", "inventory", "payables")]
            if all(v is None for v in parts):
                continue
            v = (parts[0] or 0) + (parts[1] or 0) - abs(parts[2] or 0)
        else:
            v = fin.value(key, y)
            if v is None:
                continue
            v = abs(v)
        r = v / abs(rev)
        best = r if best is None else max(best, r)
    return best


def _capex_ceiling(fin, industry) -> tuple | None:
    """(ceiling, the highest year, the industry limit, who) for a last-year capex answer: above three times the
    company's highest year AND above 15% of revenue (40% for a capital-intensive industry) it is a unit slip (Autodesk,
    11 Dec 2026: 70 for 0.7% built capex at 70% of revenue and halved the value), not a plan."""
    try:
        hmax = _history_ratio(fin, "capex")
    except Exception:  # noqa: BLE001 - no history: no ceiling
        return None
    if not hmax:
        return None
    heavy = bool(CAPITAL_INTENSIVE.search(str(industry or "")))
    lim = 0.40 if heavy else 0.15
    return max(3 * hmax, lim), hmax, lim, "a capital-intensive business" if heavy else "a business outside the " \
        "capital-intensive industries"


def _ratio_ceiling(fin, key: str) -> tuple | None:
    try:
        hmax = _history_ratio(fin, key)
    except Exception:  # noqa: BLE001
        return None
    if not hmax or hmax <= 0:
        return None
    return max(3 * hmax, 0.5), hmax


def _capex_floor(aset, fixed) -> float | None:
    """The last-year capex that keeps the fixed assets in step with revenue: D&A plus fixed x g / (1 + g), and never
    under D&A grown by terminal growth (see derive.steady_state)."""
    try:
        g, da = aset["terminal_growth"].at(0), aset["da_pct_revenue"].at(0)
    except (KeyError, TypeError, AttributeError):
        return None
    if g is None or da is None:
        return None
    fx = fixed * g / (1 + g) if fixed and fixed > 0 else 0.0
    return max(da * (1 + g), da + fx)


def _country_of_currency(currency) -> str | None:
    """The country a local reporting currency belongs to, when exactly one does (EGP: Egypt; EUR or USD: none)."""
    from engines.valuation import fetchers as _VF
    try:
        hits = [n for n, r in _VF.imf()["rows"].items() if r.get("currency") == str(currency or "").upper()]
        return _VF.country_name(hits[0]) if len(hits) == 1 else None
    except Exception:  # noqa: BLE001
        return None


def _currency_of_country(country) -> str | None:
    from engines.valuation import fetchers as _VF
    if not country:
        return None
    try:
        return (_VF.imf()["rows"].get(_VF.country_name(country).lower()) or {}).get("currency")
    except Exception:  # noqa: BLE001
        return None


def _asset_room(fin) -> float | None:
    """Millions of total assets not taken by the asset lines read: the most an unread cash or investments line can be."""
    last = fin.years[-1]
    ta = fin.value("total_assets", last)
    if not ta:
        return None
    used = sum(abs(fin.value(k, last) or 0) for k in ("ppe", "receivables", "inventory", "cash", "fin_investments",
                                                       "associates", "rou_asset"))
    return max(0.0, (abs(ta) - used) * fin.scale / 1e6)


def _fixed_intensity(fin) -> float | None:
    """Net fixed assets per unit of revenue at the last year end: property, plant and equipment, plus the right-of-use
    assets when right-of-use depreciation is in D&A (taken at the lease liability when no asset line was read, the two
    being close for a running lease book). None when PP&E or revenue was not read."""
    last = fin.years[-1]
    ppe, rev = fin.value("ppe", last), fin.value("revenue", last)
    if not ppe or not rev:
        return None
    rou = 0.0
    if fin.value("rou_da", last):
        rou = abs(fin.value("rou_asset", last) or fin.value("lease_liab", last) or 0)
    return (abs(ppe) + rou) / abs(rev)


def _read_m(fin, keys) -> float | None:
    """The statements' value of these lines at the last year end, millions; None when none was read."""
    last = fin.years[-1]
    vals = [fin.value(k, last) for k in keys if fin.value(k, last) is not None]
    return sum(abs(v) for v in vals) * fin.scale / 1e6 if vals else None


def _provenance(out_path) -> dict:
    """The provenance kept beside the workbook: what the model found or judged (with the values), and the gap to the
    market each reason was written for. Read on every rebuild, so it does not depend on the caller sending it back."""
    import json as _json
    f = Path(str(out_path) + ".provenance.json")
    try:
        return _json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


LEDGER_DAYS = 90


def _ledger_file() -> Path:
    from meshpool_harness import config as _C
    return _C.home() / "valuation" / "model_values.json"


def _ledger_key(company: str, fin) -> str:
    """The statements themselves, not a name that can be retyped: last year, revenue and total assets."""
    last = fin.years[-1]
    rev, ta = fin.value("revenue", last), fin.value("total_assets", last)
    if rev:
        return f"{last}|{abs(rev) * fin.scale:.0f}|{abs(ta or 0) * fin.scale:.0f}"
    return f"{_display_name(company, fin).strip().lower()}|{last}"


def _near(a, b) -> bool:
    """The same value as the model's, however written: within 2.5 points for a rate, 2% for an amount."""
    try:
        a, b = float(a), float(b)
    except (TypeError, ValueError):
        return a == b
    return abs(a - b) <= (0.025 if abs(b) <= 1 else 0.02 * abs(b))


def _ledger_read() -> dict:
    import json as _json
    try:
        d = _json.loads(_ledger_file().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _ledger_save(key: str, answers: dict) -> None:
    """What the model found or judged for this company (value and record), on this device only, under the app's data
    folder: nothing leaves the machine, and a later build recognises the model's values by company, not file path."""
    import json as _json
    bm = answers.get("_by_model") or {}
    if not bm:
        return
    d = _ledger_read()
    cur = d.setdefault(key, {})
    for k, rec in bm.items():
        if k in answers and not k.startswith("_"):
            if not (cur.get(k) and _near(cur[k].get("value"), answers.get(k))):
                cur[k] = {"value": answers.get(k), "record": rec, "at": __import__("time").time()}
    try:
        f = _ledger_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(_json.dumps(d, default=str), encoding="utf-8")
    except OSError:
        pass


def _save_provenance(out_path, answers: dict, gap) -> None:
    import json as _json
    bm = answers.get("_by_model") or {}
    d = {"by_model": bm, "values": {k: answers.get(k) for k in bm},
         "reason_market": answers.get("reason_market"), "gap_for_reason": gap}
    old = _provenance(out_path)
    if old.get("reason_market") == answers.get("reason_market") and old.get("gap_for_reason") is not None:
        d["gap_for_reason"] = old["gap_for_reason"]          # the gap the reason was first written for
    try:
        Path(str(out_path) + ".provenance.json").write_text(_json.dumps(d, default=str), encoding="utf-8")
    except OSError:
        pass


def _same(a, b) -> bool:
    try:
        return abs(float(a) - float(b)) <= 1e-9 * max(1.0, abs(float(b)))
    except (TypeError, ValueError):
        return a == b


def _display_name(company: str, fin) -> str:
    """The company's name for the cover: the one given, else the file name made readable (never a raw file stem)."""
    if company and company.strip():
        return company.strip()
    stem = re.sub(r"[_\-]+", " ", Path(fin.path).stem)
    stem = re.sub(r"(?i)\b(consolidated|financial|statements?|statment|report|annual|fy)\b|\d{1,2}[ .]\d{1,2}[ .]\d{2,4}", "",
                  stem)
    return re.sub(r"\s+", " ", stem).strip() or "The company"


def _ronic_for(fin, answers: dict, aset) -> float | None:
    """The return on new capital for the terminal year: the agent's sourced answer, else the cost of capital (the
    engine's default, Damodaran's stable growth). A history-based default was tried and moves the value-driver terminal
    value off the sheet's own tie-out (X2), so it stays an answer."""
    r = answers.get("ronic")
    if isinstance(r, (int, float)) and 0.02 <= float(r) <= 0.6:
        return float(r)
    if os.environ.get("MH_DCF_RONIC_DEFAULT", "1") == "0":
        return None
    try:                          # the company's own operating ROIC, faded halfway to the cost of capital, capped at 40%
        last = fin.years[-1]
        oi, rev = fin.value("operating_income", last), fin.value("revenue", last)
        ppe = abs(fin.value("ppe", last) or 0)
        nwc = sum(abs(fin.value(k, last) or 0) for k in ("receivables", "inventory")) - abs(fin.value("payables", last) or 0)
        ic = ppe + max(nwc, 0)
        tax = aset.get("tax_rate").at(0) if aset.get("tax_rate") is not None else 0.25
        if not oi or not rev or ic <= 0 or oi <= 0:
            return None
        roic = oi * (1 - tax) / ic
        from engines.valuation import rules as _RU
        w = _RU._wacc_terminal(aset)
        if w is None or roic <= w:
            return None
        return min(0.40, w + 0.5 * (roic - w))
    except Exception:  # noqa: BLE001 - no history to read: the cost of capital stands
        return None


def _capital_unread(fin) -> bool:
    """True when the statements give no invested capital to judge the return on (no revenue, or neither fixed assets
    nor trade working capital read). A return read and found below the cost of capital is not this: the gate blocks
    that and asks about the working capital, so the default never hides it."""
    try:
        last = fin.years[-1]
        if not fin.value("revenue", last):
            return True
        ppe = abs(fin.value("ppe", last) or 0)
        nwc = sum(abs(fin.value(k, last) or 0) for k in ("receivables", "inventory")) - abs(fin.value("payables", last) or 0)
        return ppe + max(nwc, 0) <= 0
    except Exception:  # noqa: BLE001 - nothing to read
        return True


def _ans_label(key: str, answers: dict) -> str:
    """"Given by the user", or where the model found it, or that it is the model's judgement to confirm."""
    from engines.valuation import partner as _PT
    return _PT.label(key, answers)


def _rf_pct(y) -> str:
    y = float(y)
    return f"{(y / 100 if y > 1 else y):.2%}"


def _who(answers: dict, key: str) -> str:
    from engines.valuation import partner as _PT
    return _PT.by_whom(key, answers)


_FEEDS = (("revenue|volume|price|subscri|growth, first|fade", "Revenue build (DCF tab)"),
          ("ebitda margin|margin", "EBITDA margin schedule"), ("depreciation|amortis", "D&A schedule"),
          ("capital expenditure|capex", "Capex schedule"), ("working capital", "Working capital schedule"),
          ("tax rate", "Tax on EBIT"), ("risk-free|beta|equity risk|cost of debt|debt weight|wacc|size premium",
                                          "WACC build"),
          ("terminal growth|exit multiple|return on new capital", "Terminal value (Gordon growth)"),
          ("shares|debt|cash|interests|associates|lease", "EV to equity bridge and per-share value"),
          ("mid-year|valuation date|year end", "Discounting"), ("scenario|bull|bear", "Scenario switch"))


def write_summary_tab(wb, company: str = "", price_given: bool = False, answers: dict | None = None,
                      currency: str = "", basis: dict | None = None) -> None:
    """Summary, placed right after the Cover: the value against the market first, the drivers that matter, a football
    field, then the map of every assumption with its value, source and reason and where it enters the forecast. Every
    figure is a live link to the model, so the page cannot disagree with it."""
    from openpyxl.styles import Alignment, Font
    from engines.sheets import builder as B
    if "Summary" in wb.sheetnames:
        return
    ws = wb.create_sheet("Summary", 1 if "Cover" in wb.sheetnames else 0)
    nm = {k.lower() for k in wb.defined_names.keys()}

    def has(n):
        return n in nm
    B.title(ws, f"Valuation summary{': ' + company if company else ''}", 1)
    B.section(ws, 3, "What the model says", 4)
    mp = '=mc_price' if has("mc_price") and price_given else '="not given"'
    rows = [("Value per share, Gordon growth", "=dcf_per_share" if has("dcf_per_share") else '="n/a"', "usd2"),
            ("Value per share, exit multiple", "=dcf_per_share_exit" if has("dcf_per_share_exit") else None, "usd2"),
            ("Market price", mp, "usd2")]
    rows = [x for x in rows if x[1] is not None]
    r = 4
    at = {}
    for lab, f, fmt in rows:
        ws.cell(row=r, column=1, value=lab)
        B._f(ws, f"B{r}", f, fmt)
        at[lab] = r
        r += 1
    up = r                     # rows found by label: the exit-multiple row is there only when it was asked for
    ws.cell(row=r, column=1, value="Upside / (downside) to the market, Gordon value")
    B._f(ws, f"B{r}", f'=IFERROR(B{at["Value per share, Gordon growth"]}/B{at["Market price"]}-1,"n/a")', "pct")
    ws.cell(row=r + 1, column=1, value="Reading").font = Font(name=B.FONT, bold=True)
    ws.cell(row=r + 1, column=2, value=(
        (f'=IF(ISNUMBER(B{up}),IF(ABS(B{up})<=mc_gap_limit,"Within the market-check limit of "&TEXT(mc_gap_limit,"0%")&": the model and the market broadly agree.",'
         '"Beyond the market-check limit of "&TEXT(mc_gap_limit,"0%")&": read the written reason on the Assumption research tab before using the value."),'
         '"No market price was given, so there is no market cross-check.")') if has("mc_gap_limit") else
        "No market-check limit on this workbook: compare the value with the market price above."))
    ws.cell(row=r + 1, column=2).alignment = Alignment(wrap_text=True, vertical="top")
    r += 3
    if basis:
        B.section(ws, r, "How the value is measured", 4)
        r += 1
        ws.cell(row=r, column=1, value="Cash-flow basis")
        ws.cell(row=r, column=2, value=f"{basis['label']}: gives {basis['gives']}")
        r += 1
        for w_ in basis.get("why") or []:
            ws.cell(row=r, column=1, value="Why")
            ws.cell(row=r, column=2, value=w_).alignment = Alignment(wrap_text=True, vertical="top")
            r += 1
        r += 1
    B.section(ws, r, "The drivers that move the value", 4)
    r += 1
    drivers = [("WACC", "dcf_wacc", "pct"), ("Terminal growth", "terminal_growth", "pct"), ("Exit multiple, EV / EBITDA", "exit_multiple", "x"),
               ("Terminal value share of EV", "dcf_tv_share", "pct"), ("Enterprise value ($m)", "dcf_ev", "int")]
    for lab, name, fmt in drivers:
        if has(name):
            ws.cell(row=r, column=1, value=lab)
            B._f(ws, f"B{r}", f"={name}", fmt)
            r += 1
    for ws_in in (wb["Inputs"],) if "Inputs" in wb.sheetnames else ():
        for rr in range(1, ws_in.max_row + 1):
            lab = ws_in.cell(rr, 1).value
            if isinstance(lab, str) and re.match(r"(revenue growth, first forecast|ebitda margin, (first|last) forecast|capital expenditure / revenue, last forecast)", lab, re.I) and not re.search(r": (bull|bear|selected)", lab):
                ws.cell(row=r, column=1, value=lab)
                B._f(ws, f"B{r}", f"=Inputs!B{rr}", "pct")
                r += 1
    r += 1
    methods = []
    if has("dcf_per_share") and has("dcf_per_share_exit"):
        methods.append({"label": "DCF: Gordon growth to exit multiple", "low": "=MIN(dcf_per_share,dcf_per_share_exit)",
                        "high": "=MAX(dcf_per_share,dcf_per_share_exit)"})
    for lab, lo, hi in (("Trading multiples of named peers", "mv_low", "mv_high"), ("Precedent transactions", "pt_low", "pt_high")):
        if has(lo) and has(hi):
            methods.append({"label": lab, "low": f"=MIN({lo},{hi})", "high": f"=MAX({lo},{hi})"})
    for lab, key, lo, hi in (("52-week trading range", "price_range_52w", "p52_low", "p52_high"),
                             ("Broker target price range", "broker_targets", "bt_low", "bt_high")):
        if isinstance((answers or {}).get(key), dict):
            methods.append({"label": lab, "low": f"={lo}", "high": f"={hi}"})
    if methods:
        info = B.football_field(ws, r, methods, marker={"label": "Market price", "value": "=mc_price"} if has("mc_price") and price_given else None,
                                anchor=f"F3")
        r = info["last_row"] + (4 if info.get("marker") else 2)
    from engines.sheets import multiples as _MU2
    r = _MU2.write_triangulation(ws, wb, r, answers or {})
    r = _MU2.write_market_reference(ws, wb, r, answers or {})
    B.section(ws, r, "Assumptions and drivers: value, source, reason, and where each enters the forecast", 5)
    r += 1
    B.header(ws, r, ["Assumption", "Value", "Source", "Reason", "Feeds"])
    r += 1
    if "Inputs" in wb.sheetnames:
        wi = wb["Inputs"]
        for rr in range(1, wi.max_row + 1):
            lab, val = wi.cell(rr, 1).value, wi.cell(rr, 2).value
            if not isinstance(lab, str) or isinstance(val, bool) or not isinstance(val, (int, float)) and not (isinstance(val, str) and val.startswith("=")):
                continue
            for col in range(1, 5):                     # links to another tab are green (the audit's convention)
                ws.cell(row=r, column=col, value=f"=Inputs!{'ABCD'[col - 1]}{rr}").font = B.LINK_FONT
            ws.cell(row=r, column=2).number_format = wi.cell(rr, 2).number_format
            feeds = next((t for rx, t in _FEEDS if re.search(rx, lab, re.I)), "Model")
            ws.cell(row=r, column=5, value=feeds)
            r += 1
    ws.column_dimensions["A"].width = 52
    ws.column_dimensions["B"].width = 16
    ws.column_dimensions["C"].width = 44
    ws.column_dimensions["D"].width = 70
    ws.column_dimensions["E"].width = 38
    B.freeze(ws, "A3")
    _in_currency(ws, currency)


def _in_currency(ws, currency: str, labels: bool = True) -> None:
    """A tab in the statements' currency: the shared builders write "$" labels and "$" number formats, which on
    an EGP model read "Value per share ($)" and "$40.43" (Edita DCF, Dec 2026). The labels are changed on the tabs our
    builders write in full, the formats on every tab. USD (or an unknown currency) keeps the dollar sign."""
    cur = str(currency or "").strip().upper()
    if not cur or cur in ("USD", "US$", "$"):
        return
    for row in ws.iter_rows():
        for c in row:
            if labels and isinstance(c.value, str) and not c.value.startswith("="):
                if "($m" in c.value or "($)" in c.value or "($/" in c.value:
                    c.value = c.value.replace("($m", f"({cur} m").replace("($)", f"({cur})").replace("($/", f"({cur}/")
            fmt = c.number_format or ""
            if "$" in fmt:
                c.number_format = fmt.replace('"$"', "").replace("$", "")


def _merge_given(a: dict, b: dict) -> dict:
    """Two given-assumption dicts, with the reasons (_why) of both kept."""
    out = {**a, **b}
    if isinstance(a.get("_why"), dict) or isinstance(b.get("_why"), dict):
        out["_why"] = {**(a.get("_why") or {}), **(b.get("_why") or {})}
    return out


def _rf_from_answer(answers: dict, country: str, currency: str) -> dict:
    """The local 10-year yield the user gave, as the risk-free rate: less the sovereign default spread (Damodaran), so
    default risk is not counted twice once the country risk premium is added."""
    y = answers.get("local_yield")
    if not isinstance(y, (int, float)):
        return {}
    y = float(y) / 100 if y > 1 else float(y)
    from engines.valuation import engine as _EN
    if _EN.rate_policy() == "local":         # 0.0.34: the yield as published, no spread off and no premium on top
        out = {"risk_free": round(y, 6)}
        src = str(answers.get("local_yield_source") or "").strip()
        if len(src) >= 30:
            out["_why"] = {"risk_free": f"{_who(answers, 'local_yield')}, sourced: {src[:400]}"}
        return out
    from engines.valuation import fetchers as _VF
    try:
        name = _VF.country_name(country)
        row = _VF.damodaran()["countries"]["rows"].get(name) or {}
    except Exception:  # noqa: BLE001 - no spread known: the yield stands as given
        row = {}
    out = {"risk_free": round(y - float(row.get("default_spread") or 0.0), 6)}
    src = str(answers.get("local_yield_source") or "").strip()
    if len(src) >= 30:
        out["_why"] = {"risk_free": f"{_who(answers, 'local_yield')}, sourced: {src[:400]}"}
    return out


def _valuation_dates(fin, market: dict) -> tuple:
    """(valuation date, last year end): the date given (market["valuation_date"], ISO), else today; the year end of
    the last statement year (31 December unless the statements said otherwise)."""
    import datetime as _dt
    end = getattr(fin, "period_end", None)
    try:
        fye = _dt.date.fromisoformat(str(end)[:10]) if end else _dt.date(int(str(fin.years[-1])[:4]), 12, 31)
    except ValueError:
        fye = _dt.date(int(str(fin.years[-1])[:4]), 12, 31)
    try:
        vd = _dt.date.fromisoformat(str(market.get("valuation_date"))[:10]) if market.get("valuation_date") else _dt.date.today()
    except ValueError:
        vd = _dt.date.today()
    return vd, fye


def _dividends_since(fin, answers: dict, stub: float, prof_share: float = 0.0) -> tuple:
    """(dividends paid since the year end, source, what the question says was used, or "" when answered)."""
    if answers.get("dividends_since_m") is not None:
        return float(answers["dividends_since_m"]), _ans_label("dividends_since_m", answers), ""
    last = fin.years[-1]
    ds = getattr(fin, "div_since", None)
    if ds:                          # 0.0.34: the interim cash flow statement says what was paid since the year end
        return round(float(ds[0]), 3), f"{ds[1]} (as printed: the dividend paid to the company's shareholders)", ""
    d = fin.value("dividends", last)
    if d is None:
        return 0.0, "not read: zero until answered", "0 (no dividend line was read)"
    v = abs(d) * fin.scale / 1e6
    if stub < 0.4:
        return 0.0, "the AGM dividend is not yet due", "0 (this year's AGM dividend is not yet due)"
    # the parent's ordinary dividend only: the cash flow line also carries payments to minorities (already a claim in
    # the bridge) and, in Egypt, the employees' profit share paid with the dividend
    nci, te = fin.value("nci", last), fin.value("total_equity", last)
    parent = 1 - abs(nci) / abs(te) if nci and te else 1.0
    v = v * parent
    how = (f"FY{last} dividends paid were {abs(d) * fin.scale / 1e6:,.0f} m, the parent's share "
           f"{v:,.0f} m ({parent:.0%}, by equity; the line may also carry the employees' profit share)")
    # not assumed: a full extra year of dividends came off the equity value on a guess. Zero until the user says.
    return 0.0, "not yet entered: zero until answered", f"0, not yet entered ({how}; say what was actually paid since)"


def stub_years(fin, market: dict) -> float:
    vd, fye = _valuation_dates(fin, market)
    return max(0.0, min(1.0, (vd - fye).days / 365.25))


def _rates_consistent(A: dict, srcs: dict, given, fin=None) -> None:
    """Rates that were researched one after another can disagree once an answer moves one of them (Edita r6: risk-free
    28.1% with a cost of debt of 25.5%, terminal growth 22.7% above the 18.4% terminal rate, so the Gordon value was #N/A
    on 43 cells). A cost of debt is never under the risk-free rate plus the company's default spread (kd_floor), whoever
    gave it: the agent's sourced 18.0% and 17.5% sat under the 22.1% and 25.8% risk-free rates of the Egyptian builds of
    11 Dec 2026, passed as sourced inputs. A rate the user typed stands, said on Inputs. Growth in perpetuity is never
    over the terminal rate; a growth the user typed is left alone."""
    given = given or {}
    rf, kd = A.get("risk_free"), A.get("cost_of_debt")
    if kd is not None and rf is not None:
        basis = A.get("_kd_basis")
        lo, how = kd_floor(fin, rf, financial=bool(A.get("_financial_note") or A.get("_financial")), basis=basis)
        low_ = kd < gov_yield(rf, basis)[0] + KD_MIN_SPREAD - 1e-9 and kd < lo - 1e-9
        if low_ and _kd_user_typed(given):
            A["_kd_floor_note"] = (f"Under the floor of {lo:.1%} ({how}); kept because you gave it. No borrower pays "
                                   "less than its government plus its own default spread: check it against the loan notes.")
        elif low_:
            A["cost_of_debt"] = lo
            note = (f"Floored at {lo:.1%}: {how}. The {kd:.1%} "
                    + ("given" if "cost_of_debt" in given else "researched") + " was under the risk-free rate plus that "
                    "spread (the government's own rate), and no borrower pays less than its government plus its own "
                    "default spread; replace with the rate in the loan notes if it is higher.")
            srcs["cost_of_debt"] = note
            A["_kd_floor_note"] = note
    rft, g = A.get("risk_free_terminal", rf), A.get("terminal_growth")
    if g is not None and rft is not None and "terminal_growth" not in given and g > rft - 0.005:
        A["terminal_growth"] = round(max(0.0, rft - 0.005), 6)
        srcs["terminal_growth"] = (f"Capped half a point under the terminal risk-free rate ({rft:.1%}): the researched "
                                   f"{g:.1%} would make the perpetuity worth more than the whole economy")


def _terminal_rate(A: dict, srcs: dict, given) -> None:
    """The terminal risk-free rate: researched (long-run inflation), else today's rate. Never above today's rate, and
    today's rate when the user gave the rate but not the terminal one, so a typed rate is used throughout."""
    given = given or {}
    if "risk_free" in given and "crp_fade" not in given:
        A.pop("crp_fade", None)              # a rate the user typed is used throughout: no researched fade on top
        A.pop("ds_fade", None)
    if "risk_free_terminal" in given:
        A["risk_free_terminal"] = min(float(given["risk_free_terminal"]), A["risk_free"])
        return
    if "risk_free" in given or "risk_free_terminal" not in srcs:
        A["risk_free_terminal"] = A["risk_free"]
        srcs["risk_free_terminal"] = ("Today's risk-free rate: " + ("the rate given is used in perpetuity too."
                                      if "risk_free" in given else "it already sits on long-run inflation, or the "
                                      "long-run rate could not be read."))
    A["risk_free_terminal"] = min(A["risk_free_terminal"], A["risk_free"])


# ------------------------------------------------------------------- rolling old statements forward with a results release
_REL_COL = re.compile(r"(?i)(?<![\w])(?:(?:[1-4]Q|Q[1-4]|9M|6M|[12]H|H[12])\s*'?\s*(?:20)?\d{2}|FY\s*'?\s*(?:20)?\d{2}|"
                      r"QoQ|YoY|Y-o-Y|Q-o-Q)(?![\w])")
_REL_NUM = re.compile(r"(?<![\w.])\(?-?\d[\d,]*(?:\.\d+)?\)?%?(?![\w])")
_REL_UNIT = re.compile(r"\b([A-Z]{3})\s*(m|mn|million|bn|billion|000|'000|thousands?)\b", re.I)
# the lines a release's summary tables carry that the model uses (EBITDA is kept as released, not a statement line)
_REL_KEYS = ("revenue", "gross_profit", "net_income", "cash", "receivables", "inventory", "ppe", "total_assets",
             "short_debt", "long_debt", "payables", "total_liabilities", "total_equity", "cfo", "cfi", "capex", "ebitda")


def _rel_year(tok: str):
    m = re.fullmatch(r"(?i)FY\s*'?\s*((?:20)?\d{2})", tok.strip())
    if not m:
        return None
    y = int(m.group(1))
    return y + 2000 if y < 100 else y


def _rel_scale(word: str) -> float:
    w = word.lower().strip("'")
    return 1e9 if w in ("bn", "billion") else 1e3 if w in ("000", "thousand", "thousands") else 1e6


def _rel_num(s: str):
    s = s.strip()
    neg = s.startswith("(") and s.endswith(")") or s.startswith("-")
    try:
        v = float(s.strip("()-%").replace(",", ""))
    except ValueError:
        return None
    return -v if neg else v


def release_years(path) -> dict:
    """Full-year figures from a results release that prints its summary tables as text (Oriental Weavers' "EGP m 4Q 24
    3Q 25 4Q 25 QoQ YoY FY 24 FY 25 YoY"): {"years": {year: {key: (value in currency units, label, page)}},
    "currency"}. Only the full-year columns are taken (quarters, changes and percentages are not), and a capex chart
    (a line of amounts over a line of FY headings, titled Capex) when the tables have none."""
    from meshpool_harness import pdfpages as PP
    from engines.sheets import statement_checks as SC
    out: dict = {"years": {}, "currency": ""}

    def put(y, key, v, label, page):
        if y and key in _REL_KEYS and v is not None:
            out["years"].setdefault(y, {}).setdefault(key, (v, label, page))
    for info in PP.classify(path):
        lines = [x.strip() for x in str(getattr(info, "text", "") or "").splitlines() if x.strip()]
        cols, scale = [], 1e6
        for k, ln in enumerate(lines):
            toks = [m.group(0) for m in _REL_COL.finditer(ln)]
            rest = _REL_COL.sub("", _REL_UNIT.sub("", ln)).strip(" |:-")
            if len(toks) >= 2 and any(_rel_year(t) for t in toks) and not rest:     # a table's column headings
                if not _REL_NUM.search(lines[k - 1] if k else "") or _REL_UNIT.search(ln):
                    um = _REL_UNIT.search(ln)
                    cols, scale = toks, (_rel_scale(um.group(2)) if um else 1e6)
                    out["currency"] = out["currency"] or (um.group(1).upper() if um else "")
                if k and k + 1 < len(lines) and re.match(r"(?i)capex\b", lines[k + 1]) \
                        and all(_rel_year(t) for t in toks):                       # the capex chart
                    nums = _REL_NUM.findall(lines[k - 1])
                    um = _REL_UNIT.search(lines[k + 1])
                    if len(nums) == len(toks) and um and "%" not in lines[k - 1]:
                        for t, n in zip(toks, nums):
                            v = _rel_num(n)
                            put(_rel_year(t), "capex", -abs(v) * _rel_scale(um.group(2)) if v is not None else None,
                                lines[k + 1], info.index + 1)
                continue
            if not cols:
                continue
            nums = list(_REL_NUM.finditer(ln))
            if len(nums) < len(cols):
                continue
            tail = nums[-len(cols):]
            label = ln[:tail[0].start()].strip(" :.-")
            if not re.search(r"[A-Za-z\u0600-\u06FF]", label) or re.search(r"(?i)adjusted|margin|%|per share|\beps\b", label):
                continue
            role = "ebitda" if re.fullmatch(r"(?i)ebitda", label) else SC.role_of(label)
            for t, m in zip(cols, tail):
                if _rel_year(t) and "%" not in m.group(0):
                    v = _rel_num(m.group(0))
                    put(_rel_year(t), role, v * scale if v is not None else None, label, info.index + 1)
    return out


def roll_forward(fin, path, url: str = "") -> list:
    """The years after the statements' last one, from a results release (release_years), added to fin so the model
    starts from the latest full year (Oriental Weavers, 11 Dec 2026: the 2023 annual report was the newest the finder
    could read, so the valuation date sat 35 months after the last statements while FY2024 and FY2025 were published
    in the results releases). EBITDA is kept as released: operating profit is EBITDA less D&A in every year (so the
    Historicals tab takes one route), D&A of a released year at the last statement year's share of revenue, the
    minorities at their last share of equity, long-term borrowing and the share count carried; each estimate is
    said in its cell. Returns the years added ([] when the release adds none)."""
    got = release_years(path)
    if not fin.years:
        return []
    last = fin.years[-1]
    if fin.currency and got["currency"] and got["currency"].upper() != str(fin.currency).upper():
        return []
    new = sorted(y for y, d in got["years"].items() if y > last and "revenue" in d and "ebitda" in d)
    if not new:
        return []
    name = Path(str(path)).name
    m = fin.scale or 1.0
    rv0 = fin.value("revenue", last)
    est = lambda k, y, v, why: fin.cells.setdefault(k, {}).__setitem__(      # noqa: E731
        y, FCell(k, y, v, "single", "estimated", why=why, label=FRIENDLY.get(k, k)))
    # one EBITDA route for every year: operating profit = EBITDA less D&A (computed before any line is added)
    old = {y: ebitda_of(fin, y) for y in fin.years}
    dkeys = [k for k in ("da", "rou_da") if fin.value(k, last) is not None]
    if "operating_income" not in fin.cells:
        for y, e in old.items():
            if e is not None:
                v = e - sum(abs(fin.value(k, y) or 0) for k in dkeys)
                fin.cells.setdefault("operating_income", {})[y] = FCell(
                    "operating_income", y, v, "single", "derived", label="EBITDA less D&A",
                    why="EBITDA as the Historicals tab builds it from the statements, less D&A, so the released years "
                        "and these take one route")
    for y in new:
        d = got["years"][y]
        for k, (v, lab, pg) in d.items():
            if k != "ebitda" and fin.value(k, y) is None:
                fin.cells.setdefault(k, {})[y] = FCell(k, y, v / m, "single", f"{name} p{pg}", why="results release",
                                                       label=lab)
        rv = d["revenue"][0] / m
        da = 0.0
        for k in dkeys:
            sh = abs(fin.value(k, last)) / abs(rv0) if rv0 else 0.0
            da += sh * abs(rv)
            est(k, y, sh * abs(rv), f"not in the release: FY{last}'s {sh:.1%} of revenue")
        fin.cells.setdefault("operating_income", {})[y] = FCell(
            "operating_income", y, d["ebitda"][0] / m - da, "single", f"{name} p{d['ebitda'][2]}",
            why="EBITDA as released less the estimated D&A", label="EBITDA less D&A")
        te, nci0 = fin.value("total_equity", y), fin.value("nci", last)
        ta0, tl0 = fin.value("total_assets", last), fin.value("total_liabilities", last)
        te0 = ta0 - tl0 if ta0 is not None and tl0 is not None else fin.value("total_equity", last)
        if te is not None and nci0 is not None and te0:     # the release's equity is the total, minorities in it
            est("nci", y, te * abs(nci0) / abs(te0), f"not in the release: FY{last}'s {abs(nci0) / abs(te0):.1%} of "
                "total equity")
        if fin.value("long_debt", last) is not None and fin.value("long_debt", y) is None and "short_debt" in d:
            est("long_debt", y, fin.value("long_debt", last), f"not in the release: FY{last}'s long-term borrowing "
                "carried (the release prints the bank facilities only)")
        if fin.value("shares", last) is not None and fin.value("shares", y) is None:
            est("shares", y, fin.value("shares", last), f"not in the release: FY{last}'s share count carried")
    fin.years = sorted(set(fin.years) | set(new))
    pe = str(getattr(fin, "period_end", "") or "")
    fin.period_end = f"{new[-1]}-{pe[5:10] if len(pe) >= 10 else '12-31'}"
    fin.rolled_note = (f"FY{new[0]}" + (f" and FY{new[-1]}" if len(new) == 2 else f" to FY{new[-1]}" if len(new) > 2 else "")
                       + f" {'are' if len(new) > 1 else 'is'} taken from the results release {name}"
                       + (f" ({url})" if url else "") + f": the newest statements that could be read are FY{last}'s. "
                       "Revenue, EBITDA, profit and the balance sheet and cash flow summaries are as released; D&A is "
                       f"at FY{last}'s share of revenue" + (", minorities at their share of equity" if fin.value("nci", last) is not None else "")
                       + ". Check them against the audited statements when those can be read.")
    fin.notes.append(fin.rolled_note)
    return new


def _industry_for_ticker(ticker: str, market: dict, fetch=None, given: str = "") -> tuple | None:
    """(Damodaran's industry, what to say) from the listing of a ticker (Yahoo Finance's sector and industry), when
    the industry was not given or matched none of Damodaran's: Etsy (11 Dec 2026), given as "E-commerce marketplace",
    was valued with the whole market's beta. None when it cannot be looked up (offline, no listing)."""
    sym = _yahoo_symbol(ticker, market.get("country") or "")
    if not sym or not (market.get("lookup") or fetch):
        return None
    try:
        from engines.sheets import market_check as MC
        from engines.valuation import fetchers as _VF
        got = MC.lookup_industry(sym, fetch)
        name, how = _VF.industry_of_listing(got["industry"], got["sector"])
    except Exception as e:  # noqa: BLE001 - no listing to be had: the industry given (or the question) stands
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "sheets.scanned.industry_for_ticker")
        return None
    if not name:
        return None
    return name, (f"Industry: Damodaran's {name}, from {how} on {got['source']}"
                  + (f"; the industry given, \"{given}\", matched none of his industries" if given else
                     "; no industry was given") + ". Give the industry to change it.")


def _yahoo_symbol(ticker: str, country: str = "") -> str:
    """"EGX: CICH", "CICH" with Egypt, or "CICH.CA" as the Yahoo symbol; "" when there is none."""
    t = str(ticker or "").strip()
    suf = {"egx": ".CA", "tadawul": ".SR", "adx": ".AD", "dfm": ".DU", "boursa kuwait": ".KW", "qse": ".QA"}
    ex = ""
    if ":" in t:
        ex, t = (x.strip() for x in t.split(":", 1))
    if t and "." not in t:
        t += suf.get(ex.lower(), "") or (".CA" if re.search(r"(?i)egypt", str(country or "")) else "")
    return t if re.fullmatch(r"[A-Za-z0-9.^=\-]{1,20}", t) else ""


def _book_equity_for(fin, market: dict, fetch=None) -> str:
    """A financial firm's book equity and minorities, when the statements read carried no equity line: total assets less
    total liabilities where both were read, else the listed company's annual balance sheet (Yahoo Finance). Filled into
    the statements as sourced lines so the excess-return model values it; returns what was done ("" for nothing)."""
    filled = []
    for y in fin.years:
        ta, tl = fin.value("total_assets", y), fin.value("total_liabilities", y)
        if fin.value("total_equity", y) is None and isinstance(ta, (int, float)) and isinstance(tl, (int, float)) \
                and ta > tl:
            fin.cells.setdefault("total_equity", {})[y] = FCell("total_equity", y, ta - tl, "single", "derived",
                                                               why="total assets less total liabilities")
            filled.append(y)
    if filled:
        return ("Book equity was not printed as a line, so it is total assets less total liabilities ("
                + ", ".join(f"FY{y}" for y in filled) + ").")
    sym = _yahoo_symbol(market.get("ticker") or "", market.get("country") or "")
    if not sym or not (market.get("lookup") or fetch):
        return ""
    try:
        from engines.sheets import market_check as MC
        got = MC.lookup_book_equity(sym, fetch)
    except Exception as e:  # noqa: BLE001 - no balance sheet to be had: the FCFF stays, said to be indicative
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "sheets.scanned.book_equity")
        return ""
    cur = str(fin.currency or "").upper()
    for y in fin.years:
        row = got["years"].get(int(str(y)[:4]))
        if not row or (cur and row.get("currency") and row["currency"].upper() != cur):
            continue
        src = f"{got['source']}, {row['date']}"
        nci = row.get("nci") or 0.0
        fin.cells.setdefault("total_equity", {})[y] = FCell("total_equity", y, (row["equity"] + nci) / fin.scale,
                                                           "single", src, why="parent's equity plus minorities")
        if fin.value("nci", y) is None:
            fin.cells.setdefault("nci", {})[y] = FCell("nci", y, nci / fin.scale, "single", src)
        filled.append(y)
    if not filled:
        return ""
    return (f"Book equity and minorities for {', '.join(f'FY{y}' for y in filled)} were not in the statements given, so "
            f"they are from {got['source']} ({got['url'].split('?')[0]}); check them against the filing.")


def _company_spread(fin, financial: bool = False) -> tuple:
    """(the company's default spread, how): Damodaran's synthetic rating for its interest coverage (EBIT over finance
    costs, the latest year with both) when both were read, else a stated 1.5% default spread."""
    def ebit_ie(y):
        oi = fin.value("operating_income", y)
        if oi is None and ebitda_of(fin, y) is not None and fin.value("da", y) is not None:
            oi = ebitda_of(fin, y) - abs(fin.value("da", y))
        return oi, fin.value("interest_expense", y)
    try:
        y = next((y for y in reversed(fin.years) if all(isinstance(x, (int, float)) for x in ebit_ie(y)) and ebit_ie(y)[1]),
                 fin.years[-1])
        oi, ie = ebit_ie(y)
        if isinstance(oi, (int, float)) and isinstance(ie, (int, float)) and ie:
            from engines.valuation import fetchers as _VF
            r = _VF.damodaran()["ratings"]
            cov = oi / abs(ie)
            table = r["financial" if financial else "large_nonfinancial"]
            band = next((b for b in table if b["low"] <= cov <= b["high"]), table[0] if cov < 0 else table[-1])
            return float(band["spread"]), (f"synthetic rating {band['rating']} for interest coverage {cov:.1f}x (EBIT "
                                           f"over finance costs FY{y}; A. Damodaran, NYU Stern, {r.get('as_of', '')})")
    except Exception as e:  # noqa: BLE001 - no table: the stated spread
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "sheets.scanned.company_spread")
    return 0.015, "a stated 1.5% default spread (interest coverage could not be measured from the statements)"


KD_MIN_SPREAD = 0.004     # Damodaran's AAA spread: a cost of debt under the risk-free rate plus this is not a borrowing rate
KD_STATED_SPREAD = 0.015  # the least spread a replaced rate gets (the convention before the synthetic rating was read)


def _local_policy() -> bool:
    from engines.valuation import engine as _EN
    return _EN.rate_policy() == "local"


def kd_basis(aset, country) -> tuple:
    """(country risk premium, sovereign default spread) that turn the workbook's risk-free cell into the local
    government's own borrowing rate: the cell is the local yield less the default spread plus the country risk premium
    (Damodaran's local-currency build), so the government yield is the cell less the premium plus the spread. (0, 0)
    for a dollar model or when no country premium was researched."""
    from engines.valuation import engine as _EN
    if _EN.rate_policy() == "local" and aset is not None and getattr(aset.get("risk_free"), "method", "") not in (
            "us_treasury_10y", "usd_peg", "inflation_differential"):
        return (0.0, 0.0)          # the cell is the local government yield itself (0.0.34 rate policy)
    crp_a = aset.get("country_risk_premium") if aset is not None else None
    crp = crp_a.value if crp_a is not None and isinstance(crp_a.value, (int, float)) else 0.0
    return (float(crp), _default_spread(country)) if crp else (0.0, 0.0)


def gov_yield(rf: float, basis=None) -> tuple:
    """(the local government's borrowing rate, how) from the workbook's risk-free cell and kd_basis."""
    crp, ds = basis or (0.0, 0.0)
    if not crp and not ds:
        return rf, f"the risk-free rate {rf:.1%}"
    v = round(rf - crp + ds, 6)
    return v, (f"the government's own borrowing rate {v:.1%} (the {rf - crp:.1%} risk-free rate plus the {ds:.1%} "
               f"sovereign default spread; the {crp:.1%} country risk premium in the Inputs risk-free cell is the "
               "equity's, not the lender's)")


def kd_floor(fin, rf: float, financial: bool = False, basis=None) -> tuple:
    """(the lowest pre-tax cost of debt, how): the local government's own borrowing rate plus the company's default
    spread. No borrower funds below its government: both Egyptian workbooks of 11 Dec 2026 carried a cost of debt under
    the risk-free rate (18.0% against 22.1%, 17.5% against 25.8%). The base is the government yield, not the Inputs
    risk-free cell: that cell carries the country risk premium, which belongs to the cost of equity, and building debt
    on it counted Egypt's default risk twice (Edita: 28.1% + 1.5% = 29.6% against a 24.7% government yield). Applied to
    a rate under that base plus KD_MIN_SPREAD; a rate above it is left alone."""
    base, base_how = gov_yield(rf, basis)
    sp, how = _company_spread(fin, financial) if fin is not None else (KD_STATED_SPREAD, "a stated 1.5% default spread")
    if sp < KD_STATED_SPREAD:              # one year's coverage is thin ground for a top rating: a rate that failed the
        how += f", held to the stated {KD_STATED_SPREAD:.1%} at least"     # check is never replaced by a near-AAA one
        sp = KD_STATED_SPREAD
    return round(base + sp, 6), f"{base_how} plus {how}"


def _kd_user_typed(given) -> bool:
    """Whether the cost of debt in `given` is the user's own figure, not one the agent researched and sourced (the
    DCF tool labels those "Researched by the agent")."""
    if "cost_of_debt" not in (given or {}):
        return False
    return not str(((given or {}).get("_why") or {}).get("cost_of_debt", "")).startswith("Researched by the agent")


def _kd_floor_aset(aset, fin, financial: bool = False, given=None, basis=None) -> None:
    """The researched (or agent-given) cost of debt held to kd_floor before the review, so the reviewer and the
    workbook judge the same rate against the same base (the government's own borrowing rate)."""
    from engines.valuation import to_dcf_inputs
    from engines.valuation.records import Severity as _Sev
    kd_a = aset.get("cost_of_debt")
    rf = to_dcf_inputs(aset).get("risk_free")
    if kd_a is None or isinstance(kd_a.value, list) or kd_a.value is None or rf is None:
        return
    lo, how = kd_floor(fin, rf, financial, basis)
    if _kd_user_typed(given):
        return                                         # the user's own rate stands (said on Inputs)
    gov = gov_yield(rf, basis)[0]
    if kd_a.value < gov + KD_MIN_SPREAD - 1e-9 and kd_a.value < lo - 1e-9:
        old = kd_a.value
        kd_a.value = lo
        if kd_a.high is not None:
            kd_a.high = max(kd_a.high, lo)
        if kd_a.low is not None:
            kd_a.low = max(kd_a.low, lo)
        kd_a.reason = f"{kd_a.reason} Floored at {lo:.1%} ({how}): the {old:.1%} was under it."
        kd_a.flag("kd_floor", _Sev.INFO, f"The cost of debt {old:.1%} was under the government's own rate {gov:.1%} "
                                          f"plus the company's default spread; {lo:.1%} is used ({how}).")


MARKET_DV_GAP = 0.05          # the company's own market weight replaces an industry average when they differ by more


def market_debt_weight(fin, mi) -> tuple | None:
    """(debt / (debt + market capitalisation), how) at today's price, from the last balance sheet's borrowings and
    leases; None when the price, the share count or the borrowings are not known, or the currencies differ."""
    price, sh = getattr(mi, "price", None), getattr(mi, "shares_m", None)
    if not price or not sh or price <= 0 or sh <= 0:
        return None
    cur = (getattr(mi, "currency", "") or "").upper()
    if cur and fin.currency and cur != fin.currency.upper():
        return None
    last, m = fin.years[-1], fin.scale / 1e6
    parts = {k: abs(fin.value(k, last) or 0) * m for k in ("short_debt", "long_debt", "lease_liab")}
    debt = sum(parts.values())
    if debt <= 0:
        return None
    cap = price * sh
    dv = debt / (debt + cap)
    how = (f"borrowings and leases {debt:,.0f} m at FY{last} against a market capitalisation of {cap:,.0f} m "
           f"({sh:,.1f} m shares at {price:,.2f})")
    return dv, how


def _market_debt_weight(aset, fin, mi, given=None) -> None:
    """Debt weight at the company's own market values today, in place of an industry average, when the price and the
    borrowings are known and the two differ by more than MARKET_DV_GAP (0.0.34, Edita: the Emerging Markets food
    average was 27.5% against Edita's own 10%, so the beta was relevered and the WACC weighted for leverage the company
    does not carry). The industry average stays as the range; a weight the user gave is never replaced."""
    if "debt_weight" in (given or {}):
        return
    a = aset.get("debt_weight")
    got = market_debt_weight(fin, mi)
    if a is None or got is None or isinstance(a.value, list) or a.value is None:
        return
    dv, how = got
    if not 0.0 < dv < 0.9 or abs(dv - a.value) <= MARKET_DV_GAP:
        return
    from engines.valuation.records import Severity as _Sev
    old = a.value
    a.value = round(dv, 6)
    a.low, a.high = min(a.value, old), max(a.value, old)
    a.reason = (f"Debt to capital at the company's own market values today: {how}, {dv:.1%}. The industry average "
                f"({old:.1%}) is the range's other end: {a.reason}")
    a._made_from = (f"market values: statements FY{fin.years[-1]} and the share price ("
                    f"{getattr(mi, 'price_source', '') or 'price lookup'}{', ' + mi.price_date if getattr(mi, 'price_date', '') else ''})")
    a.flag("market_debt_weight", _Sev.INFO, f"The debt weight is the company's own {dv:.1%} at market values, not the "
                                            f"industry's {old:.1%}; give a target structure if management states one.")


def _debt_workaround(fin, R: dict) -> tuple:
    """Debt the statements read did not show: finance costs over the researched cost of debt when finance costs were
    read; otherwise total liabilities less trade payables (the claims a lender would rank with), capped at half of
    total assets; otherwise zero. Each is said, and the user is asked for the real figure."""
    last = fin.years[-1]
    m = fin.scale / 1e6
    ie, kd = fin.value("interest_expense", last), R.get("cost_of_debt")
    if ie and kd:
        lease = abs(fin.value("lease_liab", last) or 0) * m * kd      # the leases' share of finance costs, taken out
        ie_b = max(0.0, abs(ie) * m - lease)
        return ie_b / kd, (f"finance costs {abs(ie) * m:,.0f} m" + (f" less {lease:,.0f} m on leases" if lease else "")
                           + f" over the {kd:.1%} researched cost of debt")
    tl, pay, ta = (fin.value(k, last) for k in ("total_liabilities", "payables", "total_assets"))
    if tl:
        v = max(0.0, (tl - abs(pay or 0)) * m)
        if ta:
            v = min(v, 0.5 * ta * m)
        return v, "total liabilities less trade payables, at most half of total assets"
    return 0.0, "no borrowing line, finance cost or liability total was read; zero until it is given"


def _review_points(aset) -> list:
    """What the reviewer said the model still lacks, one plain sentence each (the flags it left on the assumptions), so
    the file and the reply name the points, never a score."""
    out = []
    for f in [f for a in aset.assumptions.values() for f in a.flags] + list(aset.flags):
        if getattr(f, "code", "") == "reviewer" and getattr(f, "severity", None) is not None and \
                f.severity.value in ("review", "block"):
            msg = str(f.message).removeprefix("Reviewer: ").strip()
            if msg and msg not in out:
                out.append(msg)
    return out


def _plain_point(t: str) -> str:
    """A gate or reviewer point as the user reads it on the Cover and in the reply: no rubric codes, no tool syntax
    (a live run put "the rubric flags M27" and "Answer confirm={code: true}" on the front page)."""
    t = str(t or "").strip()
    m = re.search(r"Do you confirm these, or will you correct them\?.*?Items: (.*)$", t, re.S)
    if m:
        items = re.split(r";\s+(?=[a-z_]+: )", m.group(1))
        descs = []
        for it in items:
            d = re.sub(r"^[a-z_]+:\s*", "", it.strip())
            d = re.sub(r"\s*\[[^\]]*\]", "", d)                     # "[name 13.01% in the why]"
            d = re.sub(r"\s*\(used [^)]*\)\.?$|\s*Not counted.*$", "", d).strip(" .")
            if d:
                descs.append(d)
        t = ("Estimated until confirmed: " if t.startswith("Estimated") else "") + \
            "Confirm or correct the model's judgements: " + "; ".join(descs) + "."
    t = re.sub(r"\s*The rubric flags M\d+(?: and M\d+)*\s*(?:because\s+)?", " ", t)
    t = re.sub(r"\s*,?\s*and the rubric flags M\d+\.?", ".", t)
    t = re.sub(r"\s*\(rubric M\d+\)|\bM\d+:\s*", "", t)
    t = re.sub(r"\b(answers|confirm)=\{[^}]*\}\}?", "", t)
    t = re.sub(r"\s+([.,;])", r"\1", re.sub(r"\s{2,}", " ", t)).strip()
    t = re.sub(r"(^|[.!?]\s+)([a-z])", lambda x: x.group(1) + x.group(2).upper(), t)
    return t


def _cover_points(c, g: dict) -> None:
    """The Cover: the status on row 7, then one highlighted row per point to resolve before the file goes out (the
    owner, 10 Dec 2026: no score on the front page, each point on its own, highlighted). The rows below move down and
    the tab links follow them."""
    from openpyxl.styles import Alignment, Font, PatternFill
    from engines.sheets import builder as B
    from engines.valuation import gate as GT
    first = [x for x in g["review"] if x.get("code") == "financial_method"]      # the method itself is in doubt: first
    red = [x for x in g["block"] if x.get("code") == "checks_red" or str(x.get("message", "")).startswith(CHECKS_RED)]
    pts = list(dict.fromkeys(_plain_point(x["message"]) for x in (red + first + g["block"] + g["review"])
                             if x.get("message")))[:10]
    c["B7"] = "Status"
    c["C7"] = GT.headline(g) + (f": {len(pts)} point{'s' if len(pts) != 1 else ''} to resolve before it is sent"
                                if pts and g.get("status") != "ready" else "")
    c["C7"].alignment = Alignment(wrap_text=True, vertical="top")
    c["C7"].font = Font(name=B.FONT, bold=True, color={"ready": "1E7B34", "draft": "B54708"}.get(g["status"], "B42318"))
    if not pts:
        return
    c.insert_rows(8, len(pts))
    for row in c.iter_rows():                  # a link keeps pointing at its own cell once the rows moved
        for x in row:
            if x.hyperlink is not None:
                x.hyperlink.ref = x.coordinate
    fill = PatternFill("solid", fgColor="FCE4E4")
    width = max(40.0, float(c.column_dimensions["C"].width or 60))
    for i, t in enumerate(pts):
        r = 8 + i
        c.cell(r, 2, f"{i + 1}.").font = Font(name=B.FONT, bold=True)
        cl = c.cell(r, 3, t)
        cl.fill = fill
        cl.font = Font(name=B.FONT)
        cl.alignment = Alignment(wrap_text=True, vertical="top")
        c.row_dimensions[r].height = 15 * max(1, -(-len(t) // int(width * 1.1)))


def cover_status(path) -> tuple[str, list]:
    """(the Cover's status line, the highlighted points) of a workbook this engine built, ("", []) for any other file."""
    try:
        from openpyxl import load_workbook
        wb = load_workbook(path, read_only=False)
        c = wb["Cover"] if "Cover" in wb.sheetnames else None
        if c is None or str(c["B7"].value or "") != "Status":
            return "", []
        pts, r = [], 8
        while str(c.cell(r, 3).fill.fgColor.rgb or "").endswith("FCE4E4") and c.cell(r, 3).value:
            pts.append(str(c.cell(r, 3).value))
            r += 1
        return str(c["C7"].value or ""), pts
    except Exception:  # noqa: BLE001 - not one of ours, or unreadable
        return "", []


def _cover_edit(wb, pts) -> None:
    """The reviewer's points on the Cover, ahead of the gate's own: the highlighted rows replaced, no score."""
    c = wb["Cover"]
    old, r = [], 8
    while c.cell(r, 3).fill is not None and str(c.cell(r, 3).fill.fgColor.rgb or "").endswith("FCE4E4"):
        old.append(str(c.cell(r, 3).value or ""))
        r += 1
    if old:
        c.delete_rows(8, len(old))
    msgs = list(dict.fromkeys(pts + old))           # the reviewer's points first: the cover shows ten
    msgs = [m for m in msgs if m.startswith(CHECKS_RED)] + [m for m in msgs if not m.startswith(CHECKS_RED)]
    _cover_points(c, {"status": "blocked", "passed": False, "review": [],
                      "block": [{"code": "review", "message": m} for m in msgs]})


def checks_red_point(labels) -> str:
    """The Cover's first point when the Checks tab's master check is red: which checks fail, in their own words."""
    labels = [str(x) for x in labels if str(x).strip()]
    return (f"{CHECKS_RED}: {len(labels)} check{'s' if len(labels) != 1 else ''} fail"
            + (" (" + "; ".join(labels[:3]) + ("; ..." if len(labels) > 3 else "") + ")" if labels else "")
            + ". Fix the inputs or the numbers read before the file goes out, or say why each stands.")


def failing_checks(values) -> list:
    """The labels of the Checks tab rows that read ERROR (or an error value) in a recalculated, data-only workbook."""
    if values is None or "Checks" not in values.sheetnames:
        return []
    ws, out = values["Checks"], []
    for r in range(4, ws.max_row + 1):
        st = ws.cell(r, 3).value
        if isinstance(st, str) and (st.strip().upper() == "ERROR" or st.startswith("#")):
            out.append(str(ws.cell(r, 1).value or f"Checks row {r}"))
    return out


def cover_checks_red(path, values) -> bool:
    """A built workbook whose master check reads ERROR after recalculation: its Cover's first point says so (added
    when it is not there yet). True when the Cover now leads with it."""
    red = failing_checks(values)
    if not red:
        return False
    _, pts = cover_status(path)
    if pts and pts[0].startswith(CHECKS_RED):
        return True
    return cover_not_ready(path, [checks_red_point(red)])


def _recalc_before(path, d) -> Path | None:
    """The recalculated copy of the file as it is now (the grading's), copied into d, when one is cached."""
    if os.environ.get("MH_RECALC_CARRY", "1") == "0":
        return None
    try:
        from engines.forge.common import convert_cached
        from engines.sheets import qa
        from meshpool_harness.office_runtime import find_soffice
        exe = find_soffice()
        if not exe:
            return None
        got = Path(d) / "before.xlsx"
        return got if convert_cached(qa.recalc_key(str(path), exe), got) else None
    except Exception as e:  # noqa: BLE001 - the next check then recalculates the file itself
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "engines.sheets.scanned.recalc_before")
        return None


def _carry_recalc(path, before: Path, pts) -> None:
    """The Cover edit touches no formula, so the values the grading's recalculation found still hold: the same edit is
    made on that recalculated copy (values only, which is all its readers load) and kept under the edited file's key, so
    the finish gate and the review digest do not start LibreOffice again for a Cover change."""
    try:
        from openpyxl import load_workbook
        from engines.forge.common import convert_keep
        from engines.sheets import qa
        from meshpool_harness.office_runtime import find_soffice
        wv = load_workbook(str(before), data_only=True)
        _cover_edit(wv, pts)
        after = before.with_name("after.xlsx")
        wv.save(str(after))
        convert_keep(qa.recalc_key(str(path), find_soffice()), after)
    except Exception as e:  # noqa: BLE001 - the next check recalculates the file itself
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "engines.sheets.scanned.carry_recalc")


def cover_not_ready(path, points) -> bool:
    """A built workbook a reviewer did not sign off (below the bar, MD review): its Cover says "Not ready to send" and
    lists each point, highlighted, after the gate's own points. No score is written. False when the file can't be
    opened or saved (the reply still names the points). The recalculated copy the grading made is carried over to
    the edited file (_carry_recalc), so the change does not cost another LibreOffice run."""
    import tempfile
    from openpyxl import load_workbook
    pts = [str(x).strip() for x in points or [] if str(x).strip()]
    if not pts:
        return False
    with tempfile.TemporaryDirectory(prefix="cover_") as d:
        before = _recalc_before(path, d)
        try:
            wb = load_workbook(path)
            _cover_edit(wb, pts)
            wb.save(path)
        except Exception as e:  # noqa: BLE001 - the reply still says it is not ready
            from meshpool_harness.core.swallowed import swallowed
            swallowed(e, "engines.sheets.scanned.cover_not_ready")
            return False
        if before is not None:
            _carry_recalc(path, before, pts)
        return True


def _release_gate(wb, aset, fin, hist, A, h, mkt, sh, forecast_years, questions=()) -> dict:
    """The economic release gate (engines/valuation/gate.py) on the model's own inputs. Its blocks and reviews are
    flags on the Assumption research tab and lead the reply ("Not ready to send"). They join the Checks tab once the
    reference companies pass it (the Checks tab's "All checks OK" stays the arithmetic and the books for now)."""
    import math as _m
    from engines.sheets import builder as B
    from engines.sheets import market_check as MC
    from engines.valuation import gate as GT
    from engines.valuation.engine import PATH_KEYS
    p = MC.params_from_scanned(fin, hist["names"], A, forecast_years)    # the inputs the sheet links, as the market
    if getattr(mkt[0], "shares_m", None):          # check computes them
        p.shares = mkt[0].shares_m
    unread = []                                    # estimated or asked: reviews with the question, never a refusal
    em = A.get("exit_multiple")
    if em and p.shares and p.wacc_t > p.gt and not (A.get("_answers") or {}).get("reason_methods"):
        mult, band = MC.implied_exit_multiple(p), GT.sector_band(A.get("_ind_mult"))
        px_, pe_ = MC.price_of(p), None
        w0 = p.wacc
        pv0 = sum(MC._fcf(p, p.g, p.m, t) * _m.exp(-MC.disc_exp(p, t, w0)) for t in range(1, p.n + 1))
        ev_x0 = pv0 + MC._rev(p, p.g, p.n) * (p.m + p.dm) * em * _m.exp(-MC.disc_exp(p, p.n, w0, year_end=True))
        pe_ = MC.roll_equity(p, ev_x0 - p.debt + p.cash) / p.shares
        if mult is not None and px_ > 0 and pe_ > 0 and abs(px_ / pe_ - 1) > GT.METHODS_HARD \
                and not (band[0] <= mult <= band[1]):
            questions.append({"key": "reason_methods", "ask": f"The DCF's terminal value implies {mult:.1f}x EBITDA "
                              f"against {band[2]}, and the exit-multiple value per share ({pe_:,.2f}) is "
                              f"{abs(px_ / pe_ - 1):.0%} away from the DCF's ({px_:,.2f}). Why should the DCF value "
                              "stand (for example a higher cost of capital than the sector's, or lower returns)? One "
                              "sentence; it goes into the file.", "used": "no reason given: the gate blocks"})
    accepted = set((A.get("_answers") or {}).get("accept") or [])
    y = GT._year_n(p)                              # growth that destroys value in perpetuity: ask, do not guess
    if p.rs is None and y["nopat"] > 0 and y["reinvestment"] > 0 and "nwc_end" not in A and "ronic" not in accepted:
        ron = p.gt / (y["reinvestment"] / y["nopat"])
        if ron < p.wacc_t * 0.999:
            questions.append({"key": "nwc_long_run", "ask": f"Working capital is {p.nwc:.0%} of revenue, so in "
                              f"perpetuity new capital earns {ron:.1%} against a {p.wacc_t:.1%} cost of capital and growth "
                              "destroys value. What share of revenue do you expect working capital to be in the long "
                              "run (for example 0.30)? Or answer accept=[\"ronic\"] to keep today's level.",
                              "used": f"{p.nwc:.0%}, today's level"})
    missing = [k for k in PATH_KEYS["fcff"] if (aset.get(k) is None or aset[k].status.value == "missing")
               and not (k == "exit_multiple" and not A.get("_exit_method", True))]   # 0.0.33: only when asked for
    per_exit = None
    em = A.get("exit_multiple")
    if em and p.shares and p.wacc > p.gt:
        w = p.wacc
        pv = sum(MC._fcf(p, p.g, p.m, t) * _m.exp(-MC.disc_exp(p, t, w)) for t in range(1, p.n + 1))
        ebitda_n = MC._rev(p, p.g, p.n) * (p.m + p.dm)
        ev_x = pv + ebitda_n * em * _m.exp(-MC.disc_exp(p, p.n, w, year_end=True))
        per_exit = MC.roll_equity(p, ev_x - p.debt + p.cash) / p.shares
    rounds = aset.checks.get("review") or []
    score = next((r.get("overall") for r in reversed(rounds) if r.get("status") == "ok"), None)
    import datetime as _dt
    fy = max((int(str(y)[:4]) for y in getattr(aset, "_years", []) or []), default=None)
    stale = None
    try:
        last = int(str(aset.company.valuation_date or "")[:4] or 0) or None
    except ValueError:
        last = None
    yrs = [int(e.source.as_of[:4]) for a in aset.assumptions.values() for e in a.evidence
           if e.source.source_id == "statements" and (e.source.as_of or "")[:4].isdigit()]
    if yrs:
        end = _dt.date(max(yrs), 12, 31)
        vd = A.get("_vd") or _dt.date.today()     # measured to the valuation date, not to the day the file is built
        stale = max(0, int((vd - end).days / 30.44))   # whole months elapsed
    del fy, last
    ans_ = A.get("_answers") or {}
    # the figure each weighty confirmation must name, in the units the question shows: a confirmation is for a size
    ssr0, px0 = aset.checks.get("steady_state") or {}, getattr(mkt[0], "price", None)
    gap0 = (MC.price_of(p) / px0 - 1) if px0 and p.shares and MC.price_of(p) else None
    mx0 = MC.implied_exit_multiple(p)
    bm_ = ans_.get("_by_model") or {}
    judged = {k for k, b in bm_.items() if isinstance(b, dict) and b.get("how") == "judgement"}
    figures = {"rate_step": [(round(p.dwt_rf * 100, 2), 0.5)]} if p.dwt_rf > 0.001 else {}
    if ssr0.get("changed"):
        figures["capex_solve"] = [(round(ssr0["capex_end"] * 100, 2), 0.3)]
    for k_ in ("fixed_long_run", "nwc_long_run", "ebitda_margin_end", "terminal_growth"):
        if isinstance(ans_.get(k_), float):
            figures[k_] = [(round(ans_[k_] * 100, 1), 0.5)]
    if mx0 is not None:
        figures["exit_multiple"] = [(round(mx0, 2), 0.3)]
    if stale:
        figures["valuation_date"] = [(float(stale), 1.0)]
    if gap0 is not None:
        figures["market_gap"] = [(round(abs(gap0) * 100, 1), 3.0)]
    if ans_.get("_shares_check"):
        x_, imp_ = ans_["_shares_check"]
        figures["shares_check"] = [(round(x_, 1), 0.0), (round(abs(x_ / imp_ - 1) * 100, 1), 2.0)]
    for k_, read_, v_ in A.get("_overrides") or []:
        figures[f"override_{k_}"] = [(round(v_, 1), 0.0)]
    for k_ in judged:
        v_ = ans_.get(k_)
        if isinstance(v_, (int, float)) and not isinstance(v_, bool):
            figures[k_] = [(round(v_ * 100, 2), 1.0)] if abs(v_) <= 1 else [(round(v_, 2), 0.0)]
    # grounds the model can check: a cost of capital above the sector's shows as a risk-adjusted multiple under the
    # sector's; maintenance-only capex sits at D&A grown by terminal growth
    em_adj, em_raw = A.get("exit_multiple"), A.get("_ind_mult")
    facts = {"exit_multiple": {"higher_cost_of_capital": (em_adj < em_raw) if em_adj and em_raw else None}}
    if ssr0.get("changed"):
        facts["capex_solve"] = {"maintenance_only": ssr0["capex_end"] <= p.da * (1 + p.gt) + 0.005}
    import copy as _cp
    tg_ans = ans_.get("terminal_growth")
    if isinstance(tg_ans, float) and A.get("_growth_was") is not None:
        base_g, cap_v = (MC.price_of(p) if p.shares else None), None
        q_g = _cp.copy(p)
        q_g.gt = A["_growth_was"]
        if q_g.gtf is not None:
            q_g.gtf = A["_growth_was"]
        q_g.dcx = max(p.capex + p.dcx, _floor_at(p.da, A.get("_fixed"), q_g.gt)) - q_g.capex
        cap_v = MC.price_of(q_g) if p.shares else None
        raises = base_g is not None and cap_v is not None and base_g > cap_v
        infl_ = A.get("_infl_long")
        under = infl_ is not None and tg_ans < infl_ - 1e-4
        # a lower growth that raises the value is not conservative; under long-run inflation it is a shrinking market
        declining = _real_decline_years(fin, infl_) >= 3       # the statements show real revenue falling for years
        facts["terminal_growth"] = {"conservative_case": True if not under else False,   # zero real growth or more
                                    "real_growth_lower": None if not under else False,   # is a judgement, not a trick
                                    "market_shrinking": (True if declining else False) if raises or under else None}
    em_given, em_a2 = ans_.get("ebitda_margin_end"), aset.get("ebitda_margin")
    if isinstance(em_given, float) and em_a2 is not None:     # a margin the company has earned before is a recovery
        hm = [f.value for f in em_a2.evidence if f.source.source_id == "statements" and isinstance(f.value, float)]
        earned = sum(1 for x in hm if x >= em_given - 0.002) >= 2      # held for two years or more, not one good year
        facts["ebitda_margin_end"] = {"pricing_recovery": earned or None, "cost_programme": earned or None}
    if isinstance(ans_.get("fixed_long_run"), float):         # fixed assets already falling, over three years or more
        tr = _fixed_trend(fin)
        fpts = [abs(fin.value("ppe", y)) / abs(fin.value("revenue", y)) for y in sorted(fin.years)
                if fin.value("ppe", y) and fin.value("revenue", y)]
        reach_f = _trend_reach(fpts) if tr is not None and tr < 0 else None
        # history verifies a plan only as far as its own fall reaches, and never rules one out
        ok_ = True if reach_f is not None and ans_["fixed_long_run"] >= reach_f - 1e-9 else None
        facts["fixed_long_run"] = {"asset_light_shift": ok_, "outsourcing": ok_, "assets_sold_or_leased": ok_}
    nt = _nwc_trend(fin)                                      # working capital already falling, three years or more
    if isinstance(ans_.get("nwc_long_run"), float):
        reach_n = _trend_reach(_nwc_points(fin)) if nt is not None and nt < 0 else None
        okn = True if reach_n is not None and ans_["nwc_long_run"] >= reach_n - 1e-9 else None
        facts.setdefault("nwc_long_run", {}).update({"inventory_programme": okn, "terms_renegotiated": okn})
    rft_a = aset.get("terminal_risk_free")
    lr_ = getattr(rft_a, "_long", None)
    if isinstance(ans_.get("local_yield"), float) and lr_ is not None and "local_yield" not in bm_:
        sp_ = _default_spread(getattr(mkt[0], "country", None))
        ref_y = lr_ + sp_ + YIELD_PREMIUM          # a conservative reference for today's yield when none was read
        if ans_["local_yield"] < ref_y - 1e-4:
            A["_yield_low"] = (ans_["local_yield"], ref_y)
            figures["local_yield"] = [(round(ans_["local_yield"] * 100, 2), 0.2)]
    not_counted: dict = {}
    confirmed = _confirmed(ans_.get("confirm"), figures, judged, facts, not_counted)
    # what only a person can sign off: the model's findings and judgements, a solved capex, an old balance sheet, a
    # value far from the market. Each holds the file at draft until confirmed (answers={"confirm": [...]}) or answered.
    to_confirm = [k for k in (ans_.get("_by_model") or {}) if k not in confirmed]
    ssr = aset.checks.get("steady_state") or {}
    if ssr.get("changed") and abs(ssr.get("capex_end", 0) - ssr.get("was", 0)) > 0.015 and "capex_solve" not in confirmed:
        to_confirm.append("capex_solve")
    if stale and stale > 6 and "valuation_date" not in confirmed:
        to_confirm.append("valuation_date")
    if ans_.get("dividends_since_m") == 0 and (A.get("_stub") or 0) >= 0.4 and fin.value("dividends", fin.years[-1]) \
            and "dividends_zero" not in confirmed:
        to_confirm.append("dividends_zero")
    from engines.valuation import answers as _ANc
    _sc = _shares_from_capital(fin)
    sr_c = A["_shares_read"] = _sc[0] if _sc else (_ANc.implied_shares_m(fin) or _shares_line_m(fin))
    if sr_c and p.shares and abs(p.shares / sr_c - 1) > 0.15 and not ans_.get("_shares_check"):
        ans_ = {**ans_, "_shares_check": (p.shares, sr_c)}     # a count from any route, far from the statements
        figures["shares_check"] = [(round(p.shares, 1), 0.0), (round(abs(p.shares / sr_c - 1) * 100, 1), 2.0)]
        confirmed = _confirmed(ans_.get("confirm"), figures, judged, facts, not_counted)
    if ans_.get("_shares_check") and "shares_check" not in confirmed:
        to_confirm.append("shares_check")
    if not sr_c and not _shares_from_capital(fin) and p.shares and p.shares != 1.0 and \
            "shares_outstanding_m" not in (ans_.get("_by_model") or {}):
        A["_shares_unanchored"] = True          # nothing in the statements to check the count against
    f0_, fl_ = A.get("_fixed0"), ans_.get("fixed_long_run")
    if isinstance(fl_, float) and f0_ and fl_ < f0_ - 0.005 and "fixed_long_run" not in confirmed:
        to_confirm.append("fixed_long_run")     # fewer fixed assets per unit of revenue for ever: argued, with its figure
    if ans_.get("listed") is False and "unlisted" not in confirmed:
        to_confirm.append("unlisted")
    if A.get("_yield_low") and "local_yield" not in confirmed:
        to_confirm.append("local_yield")       # a yield under the long-run rate plus default risk: where and when
    nw0 = p.nwc                                         # working capital today; the long-run level well under it frees
    if p.nwc_end is not None and (p.nwc_end < nw0 - 0.05 or A.get("_nwc_far") or
                                  (A.get("_nwc_industry") is not None and p.nwc_end < A["_nwc_industry"] - 0.005)) \
            and "nwc_long_run" not in confirmed:
        to_confirm.append("nwc_long_run")
    if A.get("_margin_was") is not None and ans_.get("ebitda_margin_end", 0) > A["_margin_was"] + 0.005 \
            and "ebitda_margin_end" not in confirmed:
        to_confirm.append("ebitda_margin_end")
    if A.get("_growth_was") is not None and ans_.get("terminal_growth", 1) < A["_growth_was"] - 0.005 \
            and "terminal_growth" not in confirmed:
        to_confirm.append("terminal_growth")
    # what each judgement is worth: the value with the plug and without it, so a person sees what they confirm
    import copy as _cp
    effects = {}
    base_ps = MC.price_of(p) if p.shares else None
    if base_ps and ssr.get("changed") and ssr.get("was") is not None:
        q_ = _cp.copy(p)
        q_.dcx = ssr["was"] - q_.capex
        effects["capex_solve"] = MC.price_of(q_)
    if base_ps and p.nwc_end is not None:
        q_ = _cp.copy(p)
        q_.nwc_end = None
        effects["nwc_long_run"] = MC.price_of(q_)
    if base_ps and A.get("_margin_was") is not None:
        q_ = _cp.copy(p)
        q_.dm = A["_margin_was"] - q_.m
        effects["ebitda_margin_end"] = MC.price_of(q_)
    if base_ps and A.get("_growth_was") is not None:
        q_ = _cp.copy(p)
        q_.gt = A["_growth_was"]
        if q_.gtf is not None:
            q_.gtf = A["_growth_was"]             # the forecast fades to the cap too
        fl_g = _floor_at(p.da, A.get("_fixed"), q_.gt)
        q_.dcx = max(p.capex + p.dcx, fl_g) - q_.capex   # at the cap, capex is never under the floor the cap needs
        effects["terminal_growth"] = MC.price_of(q_)
    if base_ps and isinstance(ans_.get("fixed_long_run"), float) and A.get("_fixed0"):
        fl0 = _capex_floor(aset, A["_fixed0"])        # the value with today's fixed assets per unit of revenue
        if fl0 and fl0 > p.capex + p.dcx:
            q_ = _cp.copy(p)
            q_.dcx = fl0 - q_.capex
            effects["fixed_long_run"] = MC.price_of(q_)
    # the long-run levers the user moved, measured against the researched base with all of them reverted: each on its
    # own and all the unverified ones together, so stacking several modest ones does not slip under the limit. On a
    # depressed base the yardstick is half the market price, so an honest lever is not trapped by a tiny denominator.
    unverified = []
    conf_d = ans_.get("confirm") if isinstance(ans_.get("confirm"), dict) else {}
    A["_crp_shift"] = _crp_shift(aset, getattr(mkt[0], "country", None)) if A.get("_mix_user") else None
    lev = [k_ for k_ in ("terminal_growth", "ebitda_margin_end", "fixed_long_run", "nwc_long_run")
           if isinstance(ans_.get(k_), float) and (k_ != "nwc_long_run" or p.nwc_end is not None)]
    if (A.get("_crp_shift") or 0) > 0.001:
        lev.append("revenue_mix")              # a split that lowers the country premium is a lever too
        if (aset.checks.get("revenue_by_geography") or {}).get("mix") or "revenue_mix" in (ans_.get("_by_model") or {}):
            facts.setdefault("revenue_mix", {})["segment_note"] = True
            conf_d = {**conf_d, "revenue_mix": {"ground": "segment_note"}}
    if ans_.get("other_income_operating") is True and A.get("_oi_share"):
        lev.append("other_income_operating")
    from engines.valuation import fetchers as _VFi
    try:
        tot_b = float(_VFi.industry_row("")[1].get("bu_cash") or _VFi.industry_row("")[1].get("bu"))
    except Exception:  # noqa: BLE001
        tot_b = None
    # the industry sets the beta, the debt weight and the margin target: one lever, valued against the market's
    # beta and debt weight with the margin held at the company's own, and counted whenever it raises the value
    if tot_b:
        A["_beta_market"] = tot_b
        tot_row = _VFi.industry_row("")[1]
        try:
            A["_dw_market"] = float(tot_row.get("dv"))
        except (TypeError, ValueError):
            A["_dw_market"] = None
        em_r = aset.get("ebitda_margin")
        tm = tot_row.get("ebitda_margin")
        if em_r is not None and em_r.path and tm is not None:
            st_ = em_r.path[0]
            from engines.valuation.derive import MARGIN_CONVERGENCE as _MCV
            full = "loss-making" in (em_r.reason or "")     # the loss-making route goes all the way, for both
            A["_margin_cf_end"] = float(tm) if full else st_ + _MCV * (float(tm) - st_)
        lev.append("industry")
    if A.get("_yield_low"):
        lev.append("local_yield")
    lev += [f"answer_{k_}" for k_, v_ in A.get("_bridge_answered") or []]
    if A.get("_div_default") is not None and abs(p.div - A["_div_default"]) > 0.01 * max(abs(A["_div_default"]), 1.0):
        lev.append("answer_dividends_since_m")
    if A.get("_nci_answered") and p.nci_s:
        lev.append("answer_nci_m")
    if A.get("_pre_analyst"):
        lev.append("analyst")                   # the analyst model's choices, steered by the brief: measured
    if A.get("_pre_review"):
        lev.append("review")                    # the reviewer model's moves: measured the same way
    lev += [f"override_{k_}" for k_, read_, v_ in A.get("_overrides") or []
            if k_ in ("debt_m", "leases_m", "cash_m", "investments_m")]
    sr_ = _shares_from_capital(fin)
    from engines.valuation import answers as _ANs
    A["_shares_read"] = sr_[0] if sr_ else (_ANs.implied_shares_m(fin) if fin is not None else None) or \
        _shares_line_m(fin)
    if p.shares and A.get("_shares_read") and abs(p.shares / A["_shares_read"] - 1) > 0.01:
        A["_shares_used_lever"] = True          # any count not from the statements (an answer, an argument, a file)
        lev.append("shares_outstanding_m")
    base_set: set = set()
    if base_ps and "industry" in lev:           # an industry that lowers the value is part of the base, not a lever
        vi_, v0_ = _lever_value(p, A, ans_, {"industry"}), _lever_value(p, A, ans_, set())
        if vi_ is not None and v0_ is not None and vi_ <= v0_:
            base_set = {"industry"}
            lev.remove("industry")
    # a missing line's estimate is no researched figure: answers that raise the value over the estimates are held
    # together to a tighter limit (cuts are measured like any other)
    miss_lev = [k_ for k_ in lev if (k_ == "nwc_long_run" and A.get("_nwc_industry") is not None)
                or (k_ == "override_debt_m" and A.get("_debt_line_missing"))]
    A["_miss_lev"] = miss_lev
    user_lev = [k_ for k_ in lev if k_ != "industry"]
    if base_ps and lev:
        unv = [k_ for k_ in lev if facts.get(k_, {}).get(((conf_d.get(k_) or {}) if isinstance(conf_d.get(k_), dict)
                                                             else {}).get("ground")) is not True]
        ver = set(lev) - set(unv)               # verified levers raise the base; unverified ones are measured on top

        def fin_(v):
            return v if v is not None and _m.isfinite(v) else None
        v0r = fin_(_lever_value(p, A, ans_, base_set))            # the fully researched value
        v0 = fin_(_lever_value(p, A, ans_, base_set | ver))
        # the yardstick is the researched value itself; the market price never widens it (a base at or below zero
        # is caught by the rule below)
        ref = v0 if v0 and v0 > 0 else 0.0
        # an unverified industry that raises the value is measured from the market's value, which can itself sit above
        # the honest label's: the stack is then held to the market value less the industry's own limit
        ref_stack = ref / (1 + INDUSTRY_LIMIT) if "industry" in unv else ref
        if A.get("_beta_market") is not None:     # no industry, base or lever, widens the yardstick past the market
            v_mkt = fin_(_lever_value(p, A, ans_, ver))  # value less the industry's own limit
            if v_mkt and v_mkt > 0:
                ref_stack = min(ref_stack, v_mkt / (1 + INDUSTRY_LIMIT))
        flagged = set()

        def flag(keys):
            for k_ in keys:
                if k_ not in flagged:
                    flagged.add(k_)
                    unverified.append((k_, v0 if v0 is not None else 0.0))
        for k_ in unv:                          # each on its own; the industry, with no ground at all, more tightly
            vk = fin_(_lever_value(p, A, ans_, {k_} | base_set | ver))
            if vk is not None and ref > 0 and vk / ref - 1 > (INDUSTRY_LIMIT if k_ == "industry" else LEVER_LIMIT):
                flag([k_])
            elif vk is not None and ref > 0 and vk / ref - 1 < -DOWN_LIMIT and \
                    (k_.startswith(("override_", "answer_")) or k_ == "shares_outstanding_m"):
                flag([k_])                      # a claim the gate cannot check that cuts the value: measured too
        if unv:
            vall = fin_(_lever_value(p, A, ans_, set(lev) | base_set))
            for v_ in (vall, base_ps):          # all of them together, and the file's own value
                if v_ is not None and ref_stack > 0 and v_ / ref_stack - 1 > LEVER_LIMIT:
                    flag(unv)
            if vall is not None and ref > 0 and (vall / ref - 1 < -DOWN_LIMIT or
                                                  (v0r and v0r > 0 and vall / v0r - 1 < -DOWN_LIMIT)):
                # cuts measured together too: the ones that lower the value on their own are flagged
                flag([k_ for k_ in unv if (fin_(_lever_value(p, A, ans_, {k_} | base_set | ver)) or ref) < ref])
            ml = [k_ for k_ in (A.get("_miss_lev") or []) if k_ in unv]
            if ml and ref > 0:
                vm = fin_(_lever_value(p, A, ans_, set(ml) | base_set | ver))
                if vm is not None and vm / ref - 1 > MISSING_LIMIT:
                    flag(ml)                    # answers for missing lines that raise the value: a tighter limit
            if (v0r is None or v0r <= 0) and vall is not None and vall > 0:
                flag(unv)                       # from a researched value at or below zero, no unverified answer helps
        A["_lever_base"] = v0
        fr = (base_ps - v0) / (px0 - v0) if user_lev and px0 and v0 and v0 > 0 and base_ps and \
            abs(px0 - v0) > 0.02 * px0 else None   # the signed share of the gap to the price closed, overshoot included
        moved = base_ps / v0 - 1 if v0 and v0 > 0 and base_ps else 0.0
        if fr is not None and fr > 0.5 and abs(moved) > 0.05:
            A["_levers_close_gap"] = (v0, base_ps, px0)
            if unv and fr > 0.75 and abs(moved) > 0.15:
                A["_levers_close_gap_open"] = True      # unverified answers walked the value onto the price, or past
        if user_lev and unv and px0 and v0 and v0 > 0 and base_ps:
            # from at or near the price, crossing it by more than 15% either way on unverified answers is a draft too
            if (moved > 0.15 and base_ps >= px0 and v0 <= 1.02 * px0) or \
                    (moved < -0.15 and base_ps < px0 and v0 >= 0.98 * px0):
                A["_levers_close_gap"] = (v0, base_ps, px0)
                A["_levers_close_gap_open"] = True
    for k_, read_, v_ in A.get("_overrides") or []:      # an answer that overrides the statements: confirmed, argued
        if f"override_{k_}" not in confirmed:
            to_confirm.append(f"override_{k_}")
    if A.get("tax_rate_start") is not None and "tax_ramp" not in confirmed:
        to_confirm.append("tax_ramp")
    if p.dwt_rf > GT.RATE_STEP_DRAFT and "rate_step" not in confirmed:
        to_confirm.append("rate_step")
    if (mx := MC.implied_exit_multiple(p)) is not None and "exit_multiple" not in confirmed:
        bd = GT.sector_band(A.get("_ind_mult"))
        if not bd[0] <= mx <= bd[1] and GT.EXIT_MULTIPLE[0] <= mx <= GT.EXIT_MULTIPLE[1]:
            to_confirm.append("exit_multiple")     # a multiple outside the hard band blocks: nothing to confirm
    px_mkt = getattr(mkt[0], "price", None)
    gap_mkt = (MC.price_of(p) / px_mkt - 1) if px_mkt and p.shares and MC.price_of(p) else None
    pv_ = A.get("_prov") or {}
    if ans_.get("reason_market") and pv_.get("reason_market") == ans_.get("reason_market") and \
            pv_.get("gap_for_reason") is not None and gap_mkt is not None and abs(gap_mkt - pv_["gap_for_reason"]) > 0.10:
        ans_ = {**ans_, "reason_market": None}      # the gap moved by more than 10 points: the reason is asked again
    A["_gap_mkt"] = gap_mkt
    if not px_mkt and ans_.get("listed") is not False:
        questions.append({"key": "market_price", "ask": f"What is the share price today, in {fin.currency or 'the reporting currency'}"
                          "? It is the value's market cross-check. If the company is not listed, answer listed=false.",
                          "used": "no market price: no cross-check, a draft"})
    if gap_mkt is not None and abs(gap_mkt) > GT.MARKET_GAP and not ans_.get("reason_market") and "market_gap" not in confirmed:
        to_confirm.append("market_gap")
        questions.append({"key": "reason_market", "ask": f"The DCF value ({MC.price_of(p):,.2f}) is {gap_mkt:+.0%} from the "
                          f"market price ({px_mkt:,.2f}). In one sentence, what does the market see that the model does not, "
                          "or why is the market wrong? It goes into the file.", "used": "no reason given: a draft"})
    if to_confirm:
        what = {"capex_solve": "the solved last-year capex", "valuation_date": "debt and cash at the old year end",
                "market_gap": "the gap to the market price", "rate_step": "the fall from today's rate to the long-run one",
                "exit_multiple": "the terminal value's multiple outside the sector band",
                "tax_ramp": "the effective tax rate rising to the marginal one over the forecast (an incentive ending)",
                "shares_check": "a share count more than 15% from profit / EPS",
                "dividends_zero": "no dividend since the year end, though one was paid last year",
                "fixed_long_run": f"fixed assets falling from {(f0_ or 0):.0%} of revenue today to "
                                  f"{(fl_ or 0) if isinstance(fl_, float) else 0:.0%} in the long run",
                "unlisted": "the company is not listed, so the value has no market cross-check",
                "local_yield": f"your 10-year yield of {(A.get('_yield_low') or (0, 0))[0]:.1%}, under the "
                               f"{(A.get('_yield_low') or (0, 0))[1]:.1%} reference (the long-run rate, the default spread and "
                               "three points for today's inflation): name the auction or quote and its date",
                "nwc_long_run": f"working capital falling from {p.nwc:.0%} of revenue today to "
                                f"{(p.nwc_end or 0):.0%} in the long run",
                "ebitda_margin_end": f"the long-run EBITDA margin at {ans_.get('ebitda_margin_end') or 0:.1%} against "
                                     f"the researched {A.get('_margin_was') or 0:.1%}",
                "terminal_growth": f"terminal growth at {ans_.get('terminal_growth') or 0:.1%} against the cap of "
                                   f"{A.get('_growth_was') or 0:.1%}"}
        for k_, v_ in effects.items():
            if k_ in what:
                what[k_] += f" (value {base_ps:,.2f} a share with it, {v_:,.2f} without)"
        what.update({f"override_{k_}": f"your {k_} of {v_:,.0f} m against {read_:,.0f} m in the statements"
                     for k_, read_, v_ in A.get("_overrides") or []})
        questions.append({"key": "confirm", "ask": "Do you confirm these, or will you correct them? Answer "
                          "confirm={code: true} for light items, and for weighty ones confirm={code: {\"ground\": ..., "
                          "\"why\": \"a sentence\"}} with a ground from: "
                          + "; ".join(f"{k}: {', '.join(GROUNDS.get('override' if k.startswith('override_') else k, ()) + (GROUNDS['judgement'] if k in judged else ()))}"
                                      for k in to_confirm if k.startswith("override_") or k in WEIGHTY_PREFIX or k in judged)
                          + ". The why must name the figure it confirms. Items: "
                          + "; ".join(f"{k}: {what.get(k, 'judged by the model' if k in judged else 'found by the model')}"
                                      f"{_figure_text(k, figures)}" for k in to_confirm)
                          + ("".join(f" Not counted, {k}: {v}." for k, v in not_counted.items() if k in to_confirm)),
                          "used": "not confirmed: the file stays a draft"})
    lever_q = _lever_questions(p, aset, A, ans_, base_ps)
    g = GT.evaluate(p, aset, None, {"bridge_unread": unread, "missing": missing, "questions": questions, "per_share": MC.price_of(p) if p.shares else None,
                                    "confirmed": sorted(confirmed), "market_gap": gap_mkt, "plug_effects": effects,
                                    "supplied": [k for k in ("capex_end", "nwc_long_run", "fixed_long_run",
                                                             "ebitda_margin_end", "terminal_growth") if ans_.get(k) is not None]
                                                + (["capex_solve"] if ans_.get("capex_end") is not None else []),
                                    "per_share_base": base_ps,
                                    "implied_inflation": getattr(aset.get("revenue_growth"), "_implied", None)
                                    or (implied_inflation(aset) or (None,))[0],
                                    "reasons_market": ans_.get("reason_market"),
                                    "per_share_exit": per_exit, "review_score": score, "review_points": _review_points(aset), "stale_months": stale,
                                    "estimated_zero": A.get("_zeroed") or [],
                                    "nwc_far": bool(A.get("_nwc_far")),
                                    "sector_multiple": A.get("_ind_mult"),
                                    "reasons": {"methods": (A.get("_answers") or {}).get("reason_methods")},
                                    "by_model": (A.get("_answers") or {}).get("_by_model") or {},
                                    "country_mismatch": A.get("_country_mismatch"),
                                    "listed_no_price": not getattr(mkt[0], "price", None) and "unlisted" not in confirmed,
                                    "nwc_answered": "nwc_end" in A,
                                    "unverified": unverified,
                                    "shares_unanchored": bool(A.get("_shares_unanchored")),
                                    "given_keys": A.get("_given_keys") or [],
                                    "levers_close_gap": A.get("_levers_close_gap"),
                                    "levers_close_gap_open": bool(A.get("_levers_close_gap_open")),
                                    "fixed_unread": A.get("_fixed0") is None and not isinstance(ans_.get("fixed_long_run"), float),
                                    "accepted": sorted(accepted)})
    if any(b["code"] in ("ronic", "terminal_fcf") for b in g["block"]):
        for q in [q for q in lever_q if q["key"] not in {x["key"] for x in questions}]:
            questions.append(q)
            g["review"].append({"code": "question", "message": f"Estimated until answered: {q['ask']} (used {q['used']})."})
    del px_mkt
    if A.get("_financial_note"):                   # a financial firm valued by FCFF: indicative, said first
        g["review"].insert(0, {"code": "financial_method", "message": A["_financial_note"]})
        if g.get("status") == "ready":
            g["status"], g["passed"] = "draft", False
    for code_, note_ in (("industry_listing", A.get("_industry_note")), ("rolled_forward", getattr(fin, "rolled_note", ""))):
        if note_:                                  # where the latest years and the industry came from: on the Cover
            g["review"].insert(0, {"code": code_, "message": note_})
    g["metrics"] = {k: (None if isinstance(v, float) and not _m.isfinite(v) else v) for k, v in g["metrics"].items()}
    aset.checks["gate"] = g
    from engines.valuation.records import Flag, Severity
    for x in g["block"]:                           # on the Assumption research tab and in the reply
        aset.flags.append(Flag(f"gate_{x['code']}", Severity.BLOCK, "Release gate: " + x["message"]))
    for x in g["review"]:
        aset.flags.append(Flag(f"gate_{x['code']}", Severity.REVIEW, "Release gate: " + x["message"]))
    gaps_ = [str(t) for t in (ans_.get("_build_gaps") or [])]
    for i_, t_ in enumerate(gaps_):                # inputs the call left without a source were not used: say so, never hide it
        aset.flags.append(Flag(f"build_gap_{i_}", Severity.REVIEW, "Open item, left out of the build: " + t_))
    # the gate's verdict at the top of the Checks tab, beside "All checks" (which proves the arithmetic), and on the
    # Cover: the file cannot read as ready while the gate says no (owner's choice: a banner, not a check row)
    from openpyxl.styles import Font as _Font
    if "Checks" in wb.sheetnames:
        ck = wb["Checks"]
        ck["A2"] = "Release gate (economics): " + GT.headline(g).upper()
        ck["A2"].font = _Font(name=B.FONT, bold=True, color={"ready": "1E7B34", "draft": "B54708"}.get(g["status"], "B42318"))
        ck["B2"] = f"{len(g['block'])} blocking, {len(g['review'])} to review: see the Cover and the Assumption research tab"
        if gaps_:
            ck["C2"] = "Open items (inputs left out of the build, built with the model's own estimate): " + " | ".join(gaps_)[:600]
            ck["C2"].font = _Font(name=B.FONT, bold=True, color="B54708")
    red = hist.get("red_checks") or []
    if red:                                        # the master check will read ERROR: the Cover says so first
        g["block"].insert(0, {"code": "checks_red", "message": checks_red_point(red)})
        g["status"], g["passed"] = "blocked", False
    if "Cover" in wb.sheetnames:
        _cover_points(wb["Cover"], g)
    return g


def _segments_on() -> bool:
    import os
    return os.environ.get("MH_VALUATION_SEGMENTS", "1") != "0"


def _segment_mix(fin, client, statements_url, company, docs=()) -> dict | None:
    """The revenue split by geography from the statements document's segment note (engines/valuation/segments.py),
    then from the presentation found with it, verified word for word; None when neither has one to trust."""
    from engines.valuation import segments as SG
    from engines.valuation.records import SourceRef
    url = statements_url.split(" ")[0] if statements_url else ""
    src = SourceRef("issuer_ir", title=Path(str(fin.path)).name, url=url, as_of=f"{fin.years[-1]}-12-31", tier=1,
                    publisher=company or "the company")
    rev = fin.value("revenue", fin.years[-1])
    from engines.valuation import budget

    def read(i, d):
        return SG.from_file(str(d), client, src if not i else SourceRef("issuer_ir", title=Path(str(d)).name,
                                                                      as_of=src.as_of, tier=1, publisher=src.publisher),
                            revenue=abs(rev) if rev and not i else None, pages=fin.pages if not i else None)
    for i, d in enumerate([fin.path] + list(docs or [])):
        try:                             # read once per job: a partner round's rebuild reuses the first read
            got = budget.memo(("segments", str(d), i, company), lambda i=i, d=d: read(i, d))
        except Exception as e:  # noqa: BLE001 - without a split the home premium stands, flagged as before
            budget.note(f"The segment note of {Path(str(d)).name} could not be read ({type(e).__name__}): the whole "
                        "home-country risk premium is used.")
            got = None
        if got:
            return got
    return None


def _guidance_and_targets(aset, fin, client, statements_url, docs, company, mkt) -> list:
    """Management guidance from the statements and any presentation (evidence on the assumptions it concerns), and,
    when no target was given, broker targets from the press (a cross-check only). Each is verified word for word
    against its document (engines/valuation/guidance.py)."""
    from engines.valuation import budget
    from engines.valuation import guidance as GD
    from engines.valuation.records import SourceRef
    from engines.valuation import knobs        # a safe retry turns these off for its own build only
    if knobs.on("MH_VALUATION_GUIDANCE"):
        figs = []
        for d in [fin.path] + list(docs):
            url = statements_url.split(" ")[0] if d == fin.path and statements_url else ""
            src = SourceRef("issuer_ir", title=Path(str(d)).name, url=url, as_of=f"{fin.years[-1]}-12-31", tier=1,
                            publisher=company or "the company")
            try:                         # read once per job: a partner round's rebuild reuses it
                figs += budget.memo(("guidance", str(d), url, company), lambda d=d, src=src: GD.guidance_from_file(str(d), client, src))
            except Exception as e:  # noqa: BLE001 - guidance is extra evidence; the model stands without it
                budget.note(f"Management guidance in {Path(str(d)).name} could not be read ({type(e).__name__}).")
                continue
        rev = fin.value("revenue", fin.years[-1])
        GD.attach(aset, figs, base_revenue=abs(rev) * fin.scale if rev else None)
    targets = []
    if knobs.on("MH_VALUATION_TARGETS") and not getattr(mkt[0], "target", None) and company \
            and knobs.on("MH_VALUATION_LIVE"):
        try:
            targets = budget.memo(("broker_targets", company, getattr(mkt[0], "ticker", "") or ""),
                                  lambda: GD.broker_targets(company, client, ticker=getattr(mkt[0], "ticker", "") or "",
                                                            country=str(getattr(getattr(aset, "company", None), "exchange", "") or getattr(getattr(aset, "company", None), "country", "") or "")))
        except Exception as e:  # noqa: BLE001
            budget.note(f"Broker targets for {company} could not be searched ({type(e).__name__}).")
            targets = []
        if targets:
            aset.checks["broker_targets"] = targets
    return targets


def _analyst_on() -> bool:
    from engines.valuation import analyst as AN
    return AN.enabled()


def _company_context(fin, company, mkt, aset) -> str:
    """What the analyst knows about the business: who it is, its history in figures, and the market evidence."""
    lines = [f"{company or Path(fin.path).stem}; country {mkt[0].country or '?'}; industry {mkt[0].industry or '?'}; "
             f"reports in {fin.currency or '?'} ({fin.unit_words or 'units'}); model type "
             f"{aset.route.get('model_name') or aset.route.get('model_type') or 'corporate'}."]
    for y in fin.years:
        bits = [f"{k} {fin.value(k, y):,.0f}" for k in ("revenue", "gross_profit", "operating_income", "net_income",
                                                         "capex", "da", "inventory", "receivables")
                if fin.value(k, y) is not None]
        lines.append(f"FY{y}: " + "; ".join(bits))
    if mkt[0].price:
        lines.append(f"Market price {mkt[0].price} {fin.currency or ''}" + (f", consensus target {mkt[0].target}"
                                                                           if mkt[0].target else ""))
    for code, msg in aset.route.get("flags") or []:
        lines.append(f"Note: {msg}")
    return "\n".join(lines)


def _review_on() -> bool:
    from engines.valuation import review as RV
    return RV.enabled()


def _review_client():
    """The model client for the build's model steps, charged to the running DCF job's budget (budget.wrap) so the
    partner, the reviewer and the research share one count of calls and one clock."""
    try:
        from meshpool_harness.core.client import LiveClient
        from engines.valuation import budget
        return budget.wrap(LiveClient())
    except Exception:  # noqa: BLE001 - no model configured: the review is recorded as not run
        return None


def _forecast_of(R: dict, assumptions: dict | None) -> dict:
    """The researched forecast inputs as params_from_scanned reads them (the same mapping build_dcf types in)."""
    fc: dict = {}
    if "revenue_growth" in R:
        fc.update(g=R["revenue_growth"][0], fade=1)
    if "ebitda_margin" in R:
        fc.update(m=R["ebitda_margin"][0], m_end=R["ebitda_margin"][-1])
    if "da_pct_revenue" in R:
        fc["da"] = R["da_pct_revenue"]
    if "capex_pct_revenue" in R:
        fc.update(capex=R["capex_pct_revenue"][0], capex_end=R["capex_pct_revenue"][-1])
    if "nwc_pct_revenue" in R:
        fc["nwc"] = R["nwc_pct_revenue"]
    if "tax_rate" in R and "tax_rate" not in (assumptions or {}):
        fc["tax"] = R["tax_rate"]
    return fc


def _developed_country(market, answers) -> bool:
    from engines.valuation import derive as _D
    return _D.developed_market(str((market or {}).get("country") or ""))


def _prebuild(aset, fin, names, A, assumptions, forecast_years, mkt, srcs, answers=None) -> dict | None:
    """The pre-build check (engines/valuation/prebuild.py) on the inputs about to be written: a figure the gate's hard
    band rules out (and the user did not give) is fixed here, the rest is flagged, before the workbook is built. The
    result is on aset.checks["prebuild"] and in the reply. MH_DCF_PREBUILD=0 turns it off."""
    if os.environ.get("MH_DCF_PREBUILD", "1") == "0":
        return None
    from engines.sheets import market_check as MC
    from engines.valuation import budget as _BG
    from engines.valuation import prebuild as PB
    from engines.valuation.records import Flag, Severity
    try:
        p, A2 = _preview_params(aset, fin, names, A, assumptions, forecast_years, mkt, answers=answers or {})
        read = MC.params_from_scanned(fin, names, {k: v for k, v in A2.items() if k not in ("_debt_m", "_cash_m")},
                                      forecast_years)
        em0 = A2.get("exit_multiple")
        res = PB.check(p, A2, given=assumptions or {}, statements={"debt": read.debt, "cash": read.cash}, aset=aset,
                       market_price=getattr((mkt or (None,))[0], "price", None))
        if A2.get("exit_multiple") != em0:
            A["exit_multiple"] = A2["exit_multiple"]
    except Exception as e:  # noqa: BLE001 - the gate after the build still runs; the reply says this check did not
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "sheets.scanned.prebuild")
        _BG.note(f"The pre-build check of the assumptions could not run ({type(e).__name__}); the release gate after "
                 "the build still checks them.")
        return None
    if res["fixes"] and A.get("exit_multiple") != em0:
        srcs["exit_multiple"] = (str(srcs.get("exit_multiple") or "") + " " + res["fixes"][0]).strip()
        if "_ind_mult_scaled" in A:
            A["_ind_mult_scaled"] = A["exit_multiple"]
    aset.checks["prebuild"] = res
    for x in res["fixes"]:
        aset.flags.append(Flag("prebuild_fix", Severity.INFO, "Pre-build check: " + x))
    return res


def _preview_params(aset, fin, names, A, assumptions, forecast_years, mkt, answers=None):
    """(Params, the input dict) the model will be built from, mirrored in Python before the workbook is written: the
    researched forecast and rates over A, today's effective tax, the long-run working capital answered and the share
    count (given, else issued capital over par)."""
    from engines.sheets import market_check as MC
    from engines.valuation import to_dcf_inputs
    A2 = {**A, **{k: round(v, 6) for k, v in to_dcf_inputs(aset).items() if k not in (assumptions or {}) and
                  (k in A or k in ("risk_free_terminal", "crp_fade", "ds_fade"))}}
    _terminal_rate(A2, {"risk_free_terminal": ""} if "risk_free_terminal" in A2 else {}, assumptions)
    _rates_consistent(A2, {}, assumptions, fin)            # as the workbook will: one rate everywhere
    A2["_forecast"] = _forecast_of(aset.values(), assumptions)
    eff, tx = _effective_tax(fin), A2["_forecast"].get("tax")
    ps = getattr(aset.get("tax_rate"), "_profit_share", 0.0) or 0.0
    if eff and tx is not None and eff[0] + ps * (1 - eff[0]) < tx - 0.02:   # as the workbook will
        A2["tax_rate_start"] = round(eff[0] + ps * (1 - eff[0]), 6)
    if isinstance((answers or {}).get("nwc_long_run"), (int, float)) and "nwc_end" not in A2:
        A2["nwc_end"] = float(answers["nwc_long_run"])
    if answers is not None and not mkt[0].shares_m and not A2.get("_shares_m"):
        est = _shares_from_capital(fin)
        if est:
            A2["_shares_m"] = est[0]
    p = MC.params_from_scanned(fin, names, A2, forecast_years)
    if mkt[0].shares_m:
        p.shares = mkt[0].shares_m
    return p, A2


def _preview(aset, fin, names, A, assumptions, forecast_years, mkt) -> dict:
    """What the model makes of the assumption set, in Python (the same mirror the market check uses), for the reviewer."""
    from engines.sheets import market_check as MC
    p, _ = _preview_params(aset, fin, names, A, assumptions, forecast_years, mkt)
    ev = MC.ev_of(p)
    out = {"wacc": round(p.wacc, 4), "terminal_growth": round(p.gt, 4), "enterprise_value_m": round(ev, 1),
           "terminal_fcf_m": round(MC._fcf(p, p.g, p.m, p.n), 1),
           "terminal_value_share_of_ev": round(MC.tv_share_of(p), 3),
           "implied_exit_ev_ebitda": round(MC.implied_exit_multiple(p) or 0, 2)}
    if p.shares_read or mkt[0].shares_m:
        out["value_per_share"] = round(MC.price_of(p), 2)
    if mkt[0].price:
        out["market_price"] = mkt[0].price
    if mkt[0].target:
        out["consensus_target"] = mkt[0].target
    return out


def _research_source(a, end: bool = False) -> str:
    """Short source label for an input cell: how it was made, then the evidence that binds it. end: the cell is the
    last forecast year's value (a steady-state solve shows there)."""
    if a is None:
        return "assumption"
    if a.status.value == "user":
        return getattr(a, "_source_label", None) or "Given by the user"
    if getattr(a, "_made_from", None):                 # computed from the statements and the market, not researched
        return a._made_from
    ss = next((f for f in a.flags if f.code == "steady_state"), None)
    if ss is not None and end:                     # solved, not read: say so, and what it replaced
        return ("maintenance capex (equal to D&A) plus growth capex for terminal growth at the return on new capital: "
                "steady-state solve (" + ss.message.split(" so ")[0].replace("Last-year capex ", "capex in the last forecast year ") + ")")
    ev = [x for x in a.evidence if x.source.source_id != "derived"] or list(a.evidence)
    if not ev:
        return "research"
    e = ev[0]
    if a.key == "terminal_growth" and "risk-free" in (a.reason or "").split(".")[0]:
        e = ev[-1]                                 # capped by the rate: the rate's source binds, not the IMF's
    if e.source.source_id == "statements":        # several years: say which, not only the latest
        st = [x for x in ev if x.source.source_id == "statements"]
        yrs = sorted({str(x.source.as_of)[:4] for x in st if str(x.source.as_of)[:4].isdigit()})
        e = max(st, key=lambda x: str(x.source.as_of))
        if len(yrs) > 1 and a.method not in ("history_level_latest",):
            how = METHOD_WORDS.get(a.method, "")
            return (f"{how}: " if how else "") + f"statements, median of FY{yrs[0]}-FY{yrs[-1]}"
    if a.method == "statutory_plus_profit_share":
        corp = next((x for x in ev if x.source.source_id != "egypt_rules"), e)
        return (f"statutory tax ({corp.source.publisher or corp.source.source_id}, {corp.source.as_of}) plus the "
                "employee profit share (Companies Law 159 of 1981)")
    who = e.source.publisher or e.source.source_id.replace("_", " ")
    how = METHOD_WORDS.get(a.method, "")
    lab = f"{who}, {e.source.as_of}" if e.source.as_of else who
    return f"{how}: {lab}" if how else lab


METHOD_WORDS = {"min_gdp_rf": "capped at nominal GDP and the rate", "statutory_plus_profit_share": "statutory tax plus "
                "employee profit share", "synthetic_rating": "synthetic rating", "convention": "convention",
                "revenue_weighted": "weighted by revenue", "history_toward_industry": "history, moving toward the "
                "industry margin (Damodaran, Emerging Markets)", "industry_ev_ebitda_risk_adjusted": "industry multiple, "
                "risk-adjusted", "history_level_latest": "latest year", "inflation_floor_fade": "history, floored at "
                "implied inflation", "long_run_inflation": "US rate with long-run inflation",
                "local_bond_less_default_spread": "local bond less default spread",
                "policy_rate_less_default_spread": "policy rate less default spread", "inflation_differential":
                "fallback: US rate with long-run inflation"}


def implied_inflation(aset) -> tuple | None:
    """(the inflation a year today's local risk-free rate prices in, how): the Fisher relation against the US 10-year
    yield and US long-run inflation, the same relation the terminal rate is built on, read the other way. None for a
    dollar model or when the terminal rate's US inputs were not read."""
    rf_a, rt_a = aset.get("risk_free"), aset.get("terminal_risk_free")
    if rf_a is None or rt_a is None or not isinstance(rf_a.value, (int, float)) or \
            rt_a.method != "long_run_inflation" or len(rt_a.evidence) < 4:
        return None
    us, inf_u = rt_a.evidence[1].value, rt_a.evidence[3].value
    v = (1 + rf_a.value) / (1 + us) * (1 + inf_u) - 1
    return round(v, 6), (f"(1 + {rf_a.value:.2%} risk-free) / (1 + {us:.2%} US 10-year) x (1 + {inf_u:.2%} US "
                         "inflation) - 1")


def rate_build(aset) -> str:
    """The local-currency discount rate, step by step with its sources, for the Inputs risk-free row: the government
    yield less the sovereign default spread (Damodaran's local-currency risk-free rate), plus the country risk premium
    for equity only; the cost of debt is built on the government yield; and the inflation the rate carries."""
    rf_a = aset.get("risk_free")
    crp_a = aset.get("country_risk_premium")
    if rf_a is None or not isinstance(rf_a.value, (int, float)):
        return ""
    crp = crp_a.value if crp_a is not None and isinstance(crp_a.value, (int, float)) else 0.0
    parts = []
    if rf_a.method == "local_bond_less_default_spread" and len(rf_a.evidence) >= 3:
        y, ds = rf_a.evidence[1], rf_a.evidence[2]
        parts.append(f"BUILD: {y.value:.2%} government bond yield ({y.source.publisher or y.source.source_id}, "
                     f"{y.source.as_of}) less the {ds.value:.2%} sovereign default spread (Damodaran) = "
                     f"{rf_a.value:.2%} risk-free, the default risk taken out once")
    elif (getattr(aset, "_kd_basis", None) or (0, 0))[1]:
        ds = aset._kd_basis[1]
        parts.append(f"BUILD: {rf_a.value + ds:.2%} government bond yield (as given) less the {ds:.2%} sovereign "
                     f"default spread (Damodaran) = {rf_a.value:.2%} risk-free, the default risk taken out once")
    else:
        parts.append(f"BUILD: {rf_a.value:.2%} risk-free ({rf_a.method.replace('_', ' ')})")
    if crp:
        parts.append(f"plus the {crp:.2%} country risk premium (Damodaran) = {rf_a.value + crp:.2%} in this cell. The "
                     "premium enters the cost of equity only (equity risk premium x levered beta is added to this "
                     "cell); the cost of debt is built on the government's own yield, not on this cell")
    pi = implied_inflation(aset)
    if pi:
        parts.append(f"Inflation this rate prices in: {pi[0]:.1%} a year ({pi[1]}); revenue growth in the forecast "
                     "years should carry it, and the terminal rate and terminal growth both use long-run inflation "
                     "(IMF), so cash flows and rates carry the same inflation")
    return ". ".join(parts) + "."


def rf_observed(aset, what: str) -> tuple:
    """(today's risk-free rate, its note) for the market check's WACC band: the same basis as the WACC it tests. Under
    the 0.0.34 local rate policy the WACC stands on the local yield as published with no country premium, so the band
    does too; taking the default spread off there as well (with the premium already zero) set every Egyptian band
    about six points under the model's own rate, and the WACC check said REVIEW on every EGX build."""
    from engines.valuation import engine as _EN
    rf = aset.get("risk_free")
    ly = _EN.local_yield_basis(aset)
    if ly:
        return round(rf.at(0) + ly[0], 6), f"{what}, as published (the country's risk is in it; 0.0.34 rate policy)"
    return rf.at(0), f"{what}, less the sovereign default spread"


def _research_note(a, aset, key: str) -> str:
    if a is None:
        return "researched"
    bits = [a.reason]
    if key == "risk_free" and kd_basis(aset, "") == (0.0, 0.0) and _local_policy():
        from engines.valuation import engine as _EN
        ly = _EN.local_yield_basis(aset)
        if ly:
            y = aset["risk_free"].evidence[1]
            bits = [f"The {aset['risk_free'].value + ly[0]:.2%} local-currency government bond yield as published "
                    f"({y.source.publisher or y.source.source_id}, {y.source.as_of}) is the risk-free rate: the "
                    "country's risk is already in it, so no country risk premium is added on top and the default "
                    "spread is not taken off (0.0.34 rate policy; MH_RF_POLICY=damodaran gives the yield less the "
                    "default spread plus the premium)."]
        else:
            bits.append("Used as given: a local-currency yield carries the country's risk, so no premium is added.")
    elif key == "risk_free" and aset.get("country_risk_premium") and aset["country_risk_premium"].value is not None:
        bits.append(f"Includes the country risk premium of {aset['country_risk_premium'].value:.2%} "
                    "(added to the cost of equity, not scaled by beta).")
        bits.append(rate_build(aset))
    bits += [f"{f.severity.value.upper()}: {f.message}" for f in a.flags if f.severity.value != "info"]
    return " ".join(bits)


def _market_inputs(fin: Financials, A: dict, market: dict) -> tuple:
    """(MarketInputs, US risk-free rate, its source) from the tool's market arguments: given values first, then a file,
    then a public lookup of the ticker's price and the Treasury yield (only when market["lookup"]; each read goes through
    the offline guard, and a read that fails leaves the value out)."""
    from engines.sheets import market_check as MC
    args = {k: v for k, v in market.items() if k not in ("lookup", "market_file", "fetch", "rf_fetch")}
    mi = MC.resolve(args, file=market.get("market_file"), currency=fin.currency, lookup=bool(market.get("lookup")),
                    fetch=market.get("fetch"))
    rf, rf_src = mi.rf_usd, "Given by the user"
    if rf is None and market.get("lookup"):
        try:
            from engines.sheets import market as MK
            ty = MK.treasury_yield(text=market.get("rf_fetch")) if market.get("rf_fetch") else MK.treasury_yield()
            rf, rf_src = ty["value"], ty["source"]
        except Exception as e:  # noqa: BLE001 - the yield is a yardstick only; the model's own rate stands in
            from engines.valuation import budget
            budget.note(f"The US Treasury yield for the market check could not be read ({type(e).__name__}): the "
                        "model's own risk-free rate is the yardstick.")
            rf = None
    if rf is None:
        rf, rf_src = A["risk_free"], "The model's own risk-free input (a placeholder), because no Treasury yield could be read"
    return mi, rf, rf_src


def _market_check(wb, fin: Financials, A: dict, hist: dict, out: dict, forecast_years: int, mkt: tuple,
                  shares_known: bool = True) -> dict:
    """The Market check and Reverse DCF tabs for the DCF just built; returns the Python summary (see market_check)."""
    from engines.sheets import market_check as MC
    mi, rf, rf_src = mkt
    p = MC.params_from_scanned(fin, hist["names"], A, forecast_years)
    if mi.shares_m:
        p.shares = mi.shares_m
    ct, ind = MC.country_ref(mi.country, fin.currency), MC.industry_ref(mi.industry)
    if ct and A.get("_crp") is not None:              # the yardsticks use the model's own researched inputs
        ct = {**ct, "crp": float(A["_crp"]), "crp_note": "revenue-weighted, as in the model"}
    if ct and A.get("_local_rf"):                    # the local yield carries the country's risk: no premium on top
        ct = {**ct, "crp": 0.0, "crp_note": "in the local government yield (0.0.34 rate policy)"}
    if A.get("_ind_mult"):
        ind = {**(ind or {}), "name": (ind or {}).get("name") or mi.industry or "the industry",
               "ev_ebitda": float(A["_ind_mult"]), "basis": A.get("_ind_mult_basis") or "the researched exit multiple"}
    ctx = {"params": p, "market": mi, "currency": fin.currency, "dcf": out, "hist": hist, "last": fin.years[-1],
           "country_ref": ct, "industry_ref": ind, "erp": A.get("_erp"), "rf_local_obs": A.get("_rf_obs"),
           "rf_local_obs_note": A.get("_rf_obs_note"),
           "history": MC.history_series(fin), "rf_usd": rf, "rf_source": rf_src, "shares_known": shares_known,
           "profit_share": A.get("_profit_share") or 0.0}
    ctx["sheets"] = MC.add_market_check(wb, ctx)
    s = MC.summary(ctx)
    s["ctx"] = ctx
    return s
