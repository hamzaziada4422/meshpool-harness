"""Financial statements read from a scanned or picture PDF, as a spread: statements by year, each number with where it
came from and whether it is sure, mapped onto the standard lines a DCF needs (revenue, EBITDA pieces, D&A, capex,
working capital, cash, debt, shares).

    fin = read_financials("annual_report.pdf")           # Financials
    fin.value("revenue", 2024), fin.cell("revenue", 2024).source     # "scanned p.54, model and local OCR agree"
    fin.reply_note()                                       # "Check before sending: revenue 2023 was hard to read (...)"
    res = build_dcf(fin, "out/dcf.xlsx")                   # Historicals (blue inputs, comments with source and flags),
                                                           # Inputs, DCF, Checks; res["unsure"] lists doubtful cells

Nothing is guessed: an unsure cell keeps the most likely reading as a flagged input (yellow, with both readings in its
comment) and is listed for the user. Values stay in the units the statements use (thousands, millions); the DCF converts
to millions of the reporting currency.
"""
from __future__ import annotations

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
]
LINE = {k: (lab, st) for k, lab, st in LINES}
_ROLE_TO_KEY = {"total_current_assets": "total_current_assets", "total_current_liabilities": "total_current_liabilities",
                "cash_end": None, "cash_begin": None, "total_noncurrent_assets": None, "share_capital": None, "gross_profit": "gross_profit"}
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

    @property
    def unsure(self) -> bool:
        return self.status == "unsure"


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
    share_scale: float = 1.0          # the share count's own unit (a label saying thousands: 1000)

    def cell(self, key: str, year: int) -> FCell | None:
        return self.cells.get(key, {}).get(year)

    def value(self, key: str, year: int):
        c = self.cell(key, year)
        return c.value if c else None

    def unsure_cells(self) -> list:
        out = [c for d in self.cells.values() for c in d.values() if c.unsure]
        return sorted(out + self.other_unsure, key=lambda c: (c.page, c.key, c.year))

    def reply_note(self) -> str:
        u = self.unsure_cells()
        if not u:
            return ""
        bits = []
        for c in u[:12]:
            name = FRIENDLY.get(c.key) or c.label or c.key
            alts = [a for a in c.alts if a]
            bits.append(f"{name} {c.year} was hard to read ({' or '.join(alts)})" if len(alts) > 1 else f"{name} {c.year} was hard to read")
        more = f"; and {len(u) - 12} more" if len(u) > 12 else ""
        return "Check before sending: " + "; ".join(bits) + more + "."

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


def financials_from_pages(path: str, pages: list) -> Financials:
    """Map read pages (scanread.PageData) to standard lines by year."""
    from meshpool_harness import scanread as SR
    cells: dict = {}
    years: set = set()
    fin = Financials(path=path, years=[], cells=cells, pages=list(pages))
    units_text = " ".join(p.units for p in pages if p.units)
    fin.scale, fin.unit_words = SC.detect_units(units_text)
    fin.currency = _currency(units_text)
    prefer: dict = {}                                  # key -> statement kind that wins when two pages carry it
    for p in sorted(pages, key=lambda x: x.index):
        if p.kind not in ("pl", "bs", "cf") or not p.rows:
            continue
        ycol = {c: N.year_of(h) for c, h in enumerate(p.columns)}
        if not any(ycol.values()):
            fin.notes.append(f"Page {p.index + 1} ({LINE_KIND.get(p.kind, p.kind)}) has no year in its column headings, so it was not mapped.")
            continue
        for c in range(len(p.columns)):
            style = N.column_style([r.cells[c].pick for r in p.rows if c < len(r.cells) and r.cells[c].pick])
            for r in p.rows:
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
                if key is None:
                    if cell.status == "unsure":
                        fin.other_unsure.append(FCell("", y, num.value, "unsure", "", cell.why, [_show(a) for a in cell.alts()], p.index + 1, r.label))
                    continue
                val = num.value
                if key == "shares":
                    fin.share_scale = SC.detect_units(r.label)[0]
                if key == "eps" and abs(val) > 1000:
                    continue
                fc = FCell(key, y, val, cell.status, f"scanned p.{p.index + 1}, {_how(p, cell)}", cell.why,
                           [_show(a) for a in cell.alts()], p.index + 1, r.label)
                old = cells.get(key, {}).get(y)
                if key == "net_income" and old is not None and p.kind == "cf":
                    continue                        # the income statement's figure stays; the cash flow's is a cross-check
                if old is not None and prefer.get(key) == "cf" and p.kind != "cf":
                    continue
                if old is not None and old.unsure is False and fc.unsure:
                    continue
                cells.setdefault(key, {})[y] = fc
                prefer[key] = p.kind
                years.add(y)
    fin.years = sorted(years)
    # the units of the share count are on its own label ('000); keep statement units otherwise
    for p in pages:
        for f in p.findings:
            if f not in fin.findings:
                fin.findings.append(f)
    return fin


LINE_KIND = {"pl": "income statement", "bs": "balance sheet", "cf": "cash flow statement"}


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


def read_financials(path: str | Path, pages: str | None = None) -> Financials:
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
        if i.kind == "text" and not i.needs_reading and SR.kind_of_title(i.text[:600]) in ("pl", "bs", "cf") \
                and len(re.findall(r"\d[\d,.]{3,}", i.text)) >= 6:
            i.kind, i.reason = "scan", "a text page whose numbers are checked by reading it as a picture"
    for i in infos:
        i.images = [] if i.kind == "scan" else i.images
    doc = SR.read_pdf(path, infos=infos, want_pictures=True, explicit_pages=bool(pages))
    all_pages = dict(doc.pages)
    fin = financials_from_pages(str(path), list(all_pages.values()))
    fin.notes += doc.notes
    return fin


# ---------- the workbook --------------------------------------------------------------------------------------------------
INPUT_ASSUMPTIONS = {"risk_free": 0.045, "equity_risk_premium": 0.05, "beta_unlevered": 0.9, "cost_of_debt": 0.06,
                     "debt_weight": 0.3, "terminal_growth": 0.025, "exit_multiple": 8.0, "wacc_step": 0.005, "g_step": 0.005}


def write_historicals(ws, fin: Financials, row: int = 3) -> dict:
    """Historicals tab: one row per standard line, years across, every number a blue input with a comment (source and
    flags); unsure cells are yellow and say so; derived lines are formulas."""
    from openpyxl.comments import Comment
    from openpyxl.styles import PatternFill
    from openpyxl.utils import get_column_letter
    from engines.sheets import builder as B
    wb = ws.parent
    cols = [get_column_letter(2 + i) for i in range(len(fin.years))]
    src = get_column_letter(2 + len(fin.years))
    unit = f"{fin.currency + ' ' if fin.currency else ''}{fin.unit_words or 'units'}"
    B.title(ws, f"Historical financial statements read from {Path(fin.path).name} (amounts in {unit})", 1)
    B.header(ws, row, ["Line item"] + [f"FY{y}A" for y in fin.years] + ["Source"])
    B.freeze(ws, f"B{row + 1}")
    yellow = PatternFill("solid", fgColor="FFF2A8")
    r = row + 1
    where: dict = {}
    names: dict = {}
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
                fmt = "usd2" if key == "eps" else "usd"
                B.input_cell(ws, f"{c}{r}", fc.value, fmt)
                note = f"{fc.source}" + (f"\nOther readings: {', '.join(fc.alts)}" if len(fc.alts) > 1 else "")
                if fc.unsure:
                    ws[f"{c}{r}"].fill = yellow
                    note = "UNSURE. " + note
                ws[f"{c}{r}"].comment = Comment(note, "meshpool")
                nm = f"h_{key}_{y}"
                B.define_name(wb, nm, f"{B._q(ws.title)}!${c}${r}")
                names[(key, y)] = nm
            flags = [f"FY{c.year}: {c.source}" for c in fin.cells[key].values() if c.unsure]
            ws[f"{src}{r}"] = f"scanned page{'s' if len(pages) != 1 else ''} {', '.join(map(str, pages))}" + (
                "; UNSURE " + "; ".join(flags) if flags else "")
            r += 1
        r += 1
    # derived lines
    B.section(ws, r, "Derived", len(cols) + 2)
    r += 1
    for key, lab, expr in (("ebitda", "EBITDA (operating profit + depreciation and amortisation)", "={operating_income}+ABS({da})"),
                           ("total_debt", "Total borrowings (short-term + long-term)", "={short_debt}+{long_debt}")):
        need = re.findall(r"\{(\w+)\}", expr)
        if not all(k in where for k in need):
            continue
        ws.cell(row=r, column=1, value=lab)
        where[key] = r
        for c, y in zip(cols, fin.years):
            if any(fin.value(k, y) is None for k in need):
                continue
            e = re.sub(r"\{(\w+)\}", lambda m: f"N({c}{where[m.group(1)]})", expr)
            B._f(ws, f"{c}{r}", e, "usd")
            B.define_name(wb, f"h_{key}_{y}", f"{B._q(ws.title)}!${c}${r}")
            names[(key, y)] = f"h_{key}_{y}"
        ws[f"{src}{r}"] = "Derived from the lines above"
        r += 1
    u = fin.unsure_cells()
    if u:
        r += 1
        B.section(ws, r, "Check before sending: numbers that were hard to read", len(cols) + 2)
        r += 1
        for c in u:
            ws.cell(row=r, column=1, value=f"{FRIENDLY.get(c.key) or c.label} FY{c.year} (page {c.page})")
            ws.cell(row=r, column=2, value=" or ".join(c.alts) if c.alts else "")
            r += 1
    ws.column_dimensions["A"].width = 52
    for c in cols:
        ws.column_dimensions[c].width = 14
    ws.column_dimensions[src].width = 60
    return {"rows": where, "cols": dict(zip(fin.years, cols)), "names": names, "next_row": r + 2}


def build_dcf(fin: Financials, out_path: str | Path, assumptions: dict | None = None, forecast_years: int = 5,
              company: str = "") -> dict:
    """A DCF workbook from scanned historicals: Cover, Inputs, Historicals, DCF, Checks. Forecast drivers are taken from
    the history (last growth, margin, D&A, capex, tax) as live links, so they are visible and changeable; the cost of
    capital inputs are placeholders (source: assumption) to be replaced. No model call."""
    from engines.sheets import builder as B
    A = {**INPUT_ASSUMPTIONS, **(assumptions or {})}
    if not fin.years:
        raise ValueError("no statement years were read, so there is nothing to build a DCF from")
    last = fin.years[-1]
    prev = fin.years[-2] if len(fin.years) > 1 else None
    cur = fin.currency or "the reporting currency"
    wb = B.banker_workbook(f"{company or Path(fin.path).stem}: discounted cash flow valuation",
                           f"Historicals read from scanned statements ({Path(fin.path).name}); forecast and valuation by formula.",
                           middle=("Inputs", "Historicals", "DCF"))
    hs, ins, dcf = wb["Historicals"], wb["Inputs"], wb["DCF"]
    hist = write_historicals(hs, fin, 3)
    names = hist["names"]

    def h(key, year=last):
        return names.get((key, year)) or ("h_" + key + f"_{year}" if (key, year) in names else None)
    B.title(ins, "Inputs: assumptions (blue) and links to the history", 1)
    book = B.assumption_book(ins, 3)
    book.section("Units")
    scale_m = fin.scale / 1e6
    book.add(f"Statement amounts to millions of {cur}", scale_m, "0.000000", "h_to_m", "Statement header",
             f"The statements are in {fin.unit_words or 'units'}; the DCF is in millions.")

    def link(label, expr, fmt, name, src, why=""):
        book.link(label, expr, fmt, name, src, why)
    book.section("From the historical statements (links)")
    rev, ebitda_ok = h("revenue"), h("ebitda") is not None
    if not rev:
        raise ValueError("revenue was not found on the income statement pages, so there is no base for a forecast")
    link(f"Revenue, FY{last} (millions)", f"={rev}*h_to_m", "usd", "revenue_base", f"Historicals, scanned page {fin.cell('revenue', last).page}")
    g = f"=({h('revenue')}/{h('revenue', prev)}-1)" if prev and h("revenue", prev) else "=0.05"
    link("Revenue growth, last historical year", g, "pct", "growth_hist", "Historicals")
    book.add("Revenue growth, each forecast year", 0.05, "pct", "rev_growth", "assumption",
             "Placeholder: replace with a driver-based view. The last historical growth is shown above.", 0.02, 0.09)
    link("Revenue, first forecast year (millions)", "=revenue_base*(1+rev_growth)", "usd", "rev_start", "Computed")
    if ebitda_ok:
        link("EBITDA margin, last historical year", f"={h('ebitda')}/{rev}", "pct", "ebitda_margin", "Historicals")
    else:
        book.add("EBITDA margin", 0.2, "pct", "ebitda_margin", "assumption", "EBITDA could not be built from the scans.")
    da = h("da") or h("da_pl")
    link("Depreciation and amortisation / revenue", f"=ABS({da})/{rev}" if da else "=0.04", "pct", "da_pct", "Historicals" if da else "assumption")
    cap = h("capex")
    link("Capital expenditure / revenue", f"=ABS({cap})/{rev}" if cap else "=0.05", "pct", "capex_pct", "Historicals" if cap else "assumption")
    nwc = [h(k) for k in ("receivables", "inventory", "payables")]
    if all(nwc) and prev and all(h(k, prev) for k in ("receivables", "inventory", "payables")):
        n1 = f"({h('receivables')}+{h('inventory')}-{h('payables')})"
        n0 = f"({h('receivables', prev)}+{h('inventory', prev)}-{h('payables', prev)})"
        link("Working capital / change in revenue", f"=({n1}-{n0})/({rev}-{h('revenue', prev)})", "pct", "nwc_pct", "Historicals")
    else:
        book.add("Working capital / change in revenue", 0.15, "pct", "nwc_pct", "assumption", "Not enough balance sheet lines were read.")
    pt, tx = h("pretax_income"), h("income_tax")
    link("Tax rate", f"=MAX(0,MIN(0.4,ABS({tx})/{pt}))" if pt and tx else "=0.2", "pct", "tax_rate", "Historicals" if pt and tx else "assumption")
    book.section("Balance sheet claims")
    td = h("total_debt")
    link("Debt (millions)", f"={td}*h_to_m" if td else "=0", "usd", "total_debt", "Historicals" if td else "not read")
    link("Cash (millions)", f"={h('cash')}*h_to_m" if h("cash") else "=0", "usd", "cash", "Historicals" if h("cash") else "not read")
    sh = h("shares")
    link("Diluted shares (millions)", f"={sh}*{fin.share_scale}/1000000" if sh else "=1",
         "num", "diluted_shares", "Historicals (weighted average shares)" if sh else "not read")
    book.section("Cost of capital and terminal value (placeholders: replace with sourced inputs)")
    for name, lab, fmt in (("risk_free", "Risk-free rate", "pct"), ("equity_risk_premium", "Equity risk premium", "pct"),
                           ("beta_unlevered", "Unlevered beta", "num"), ("cost_of_debt", "Pre-tax cost of debt", "pct"),
                           ("debt_weight", "Debt weight in the capital structure", "pct"), ("terminal_growth", "Terminal growth", "pct"),
                           ("exit_multiple", "Exit multiple, EV / EBITDA (x)", "x"), ("wacc_step", "WACC step in the grid", "pct"),
                           ("g_step", "Growth step in the grid", "pct")):
        book.add(lab, A[name], fmt, name, "assumption", "Placeholder, not from the scans: replace and cite a source.")
    book.add("Mid-year discounting (1 = on)", 1, "int", "mid_year", "convention")
    years = [last + i for i in range(1, forecast_years + 1)]
    out = B.dcf_block(dcf, 3, years, [{"key": "rev", "label": "Revenue (driver)", "start": "rev_start", "growth": "rev_growth", "fmt": "usd"}],
                      revenue="{rev}", margin="ebitda_margin", title_text="DCF")
    for rr in dcf.iter_rows(min_col=1, max_col=1):
        c = rr[0]
        if isinstance(c.value, str) and "($m" in c.value:
            c.value = c.value.replace("($m", f"({fin.currency or 'currency'} m")
        elif isinstance(c.value, str) and "($)" in c.value:
            c.value = c.value.replace("($)", f"({fin.currency or 'currency'})")
    rows, cols = hist["rows"], hist["cols"]
    for y in fin.years:
        c = cols[y]
        if "total_assets" in rows and "total_liab_equity" in rows and fin.value("total_assets", y) is not None \
                and fin.value("total_liab_equity", y) is not None:
            B.add_check(wb, f"Historicals FY{y}: total assets equal total liabilities and equity",
                        f"=Historicals!{c}{rows['total_assets']}-Historicals!{c}{rows['total_liab_equity']}")
        if "net_income" in rows and "pl_net" not in rows:
            pass
    notes = []
    u = fin.unsure_cells()
    if u:
        cc = wb["Cover"]
        cc["B" + str(cc.max_row + 2)] = fin.reply_note()
    wb.save(str(out_path))
    return {"path": str(out_path), "unsure": [c.__dict__ for c in u], "note": fin.reply_note(), "names": out,
            "historicals": hist, "notes": notes}
