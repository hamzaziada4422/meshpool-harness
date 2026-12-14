"""The supporting schedules of a DCF built from statements: fixed assets, debt, working capital and cost structure.

0.0.34, the owner's Edita review: the model had no fixed-asset schedule, no debt schedule and no cost breakdown, and
D&A was 1,306.9 m against the 478.0 m the statements print (an overdraft balance read as D&A). Each schedule here
reads the Historicals tab's named cells (h_<line>_<year>, statement units, h_to_m to millions) and the DCF tab's own
forecast rows, so every figure traces to a page of the statements or to a forecast input; nothing is typed.

    add_schedules(wb, fin, forecast_years)   # after the DCF tab exists; returns the tabs written
"""
from __future__ import annotations

import re

from engines.sheets import builder as B


def _names(wb) -> set:
    return {k.lower() for k in wb.defined_names.keys()}


def _dcf_rows(ws) -> dict:
    """{key: row} of the DCF tab's forecast rows, found by their labels."""
    want = {"revenue": "revenue (", "margin": "ebitda margin (", "ebitda": "ebitda (", "da": "depreciation and amortisation",
            "capex": "capex (", "nwc": "investment in working capital", "ebit": "ebit (", "tax": "tax on ebit"}
    out = {}
    for r in range(1, min(ws.max_row, 60) + 1):
        a = str(ws.cell(row=r, column=1).value or "").lower()
        for k, w in want.items():
            if k not in out and a.startswith(w):
                out[k] = r
    return out


def _cols(n: int, start: int = 2) -> list:
    from openpyxl.utils import get_column_letter
    return [get_column_letter(start + i) for i in range(n)]


class _Tab:
    """A schedule: history in the first columns, the forecast after, one row per line."""

    def __init__(self, wb, title: str, heading: str, years: list, fyears: list):
        self.wb, self.ws = wb, wb.create_sheet(title)
        self.years, self.fyears = years, fyears
        self.hc = _cols(len(years))
        self.fc = _cols(len(fyears), 2 + len(years))
        self.nm = _names(wb)
        B.title(self.ws, heading, 1)
        B.header(self.ws, 3, ["Line (millions)"] + [f"FY{y}A" for y in years] + [f"FY{y}E" for y in fyears] + ["Source / how"])
        self.r = 4
        self.rows: dict = {}
        self.ws.column_dimensions["A"].width = 52
        for c in self.hc + self.fc:
            self.ws.column_dimensions[c].width = 12
        self.ws.freeze_panes = "B4"
        self.how_col = _cols(1, 2 + len(years) + len(fyears))[0]
        self.ws.column_dimensions[self.how_col].width = 70

    def h(self, key: str, y) -> str | None:
        n = f"h_{key}_{y}"
        return n if n.lower() in self.nm else None

    def section(self, text: str):
        B.section(self.ws, self.r, text, 2 + len(self.years) + len(self.fyears))
        self.r += 1

    def line(self, key: str, label: str, hist, fc=None, fmt: str = "int", how: str = ""):
        """hist(i, y, col) / fc(j, y, col) -> formula or None."""
        r = self.r
        self.rows[key] = r                          # a line may refer to its own earlier columns
        self.ws.cell(row=r, column=1, value=label)
        for i, (y, c) in enumerate(zip(self.years, self.hc)):
            f = hist(i, y, c) if hist else None
            if f:
                B._f(self.ws, f"{c}{r}", f, fmt)
        for j, (y, c) in enumerate(zip(self.fyears, self.fc)):
            f = fc(j, y, c) if fc else None
            if f:
                B._f(self.ws, f"{c}{r}", f, fmt)
        if how:
            self.ws.cell(row=r, column=1 + 1 + len(self.years) + len(self.fyears), value=how)
        self.rows[key] = r
        self.r += 1
        return r

    def ref(self, key: str, col: str) -> str:
        return f"{col}{self.rows[key]}"


def _m(name):
    return f"(ABS(N({name}))*h_to_m)" if name else None


def add_schedules(wb, fin, forecast_years: int = 5) -> list:
    """The Fixed assets, Fixed assets by class (the PPE note), Debt schedule, Working capital, Cost structure and Three
    statements tabs; returns the titles written."""
    if "DCF" not in wb.sheetnames or "h_to_m" not in _names(wb):
        return []
    years = [y for y in fin.years if isinstance(y, int) or str(y).isdigit()]
    if not years:
        return []
    last = int(years[-1])
    fyears = [last + 1 + i for i in range(forecast_years)]
    dr = _dcf_rows(wb["DCF"])
    dcols = _cols(forecast_years)
    D = lambda key, j: f"'DCF'!{dcols[j]}{dr[key]}" if key in dr else None   # noqa: E731
    done = []
    try:
        done.append(_fixed_assets(wb, years, fyears, D))
    except Exception as e:  # noqa: BLE001 - one schedule failing leaves the others and the DCF
        _swallow(e, "fixed_assets")
    try:
        from engines.sheets.ppe_classes import add_ppe_classes
        done.append(add_ppe_classes(wb, fin, [int(y) for y in years], fyears, D))
    except Exception as e:  # noqa: BLE001
        _swallow(e, "ppe_classes")
    for fn, nm in ((_debt, "debt"), (_working_capital, "working_capital"), (_costs, "costs"),
                   (_three_statements, "three_statements"), (_equity, "equity")):
        try:
            done.append(fn(wb, years, fyears, D, fin) if fn in (_working_capital, _debt) else fn(wb, years, fyears, D))
        except Exception as e:  # noqa: BLE001
            _swallow(e, nm)
    return [d for d in done if d]


def _equity(wb, years, fyears, D):
    """Equity and dividends: the retained earnings roll-forward, reserves, non-controlling interests, dividends, payout
    and dividends per share (0.0.34, the owner's Edita review: an analyst's model carries the retained earnings and
    dividend schedule). History is the balance sheet; the forecast takes net profit, the payout and the dividends from
    the Three statements tab, moves a legal-reserve share of the owners' profit into reserves, gives non-controlling
    interests their share of the profit, and holds share capital and other equity. Total equity ties to the Three
    statements balance sheet by construction (a check row says so)."""
    if "Three statements" not in wb.sheetnames:
        return None
    ts = wb["Three statements"]
    r_ni, r_div, r_pay = _row_of(ts, "Net profit"), _row_of(ts, "Dividends paid"), _row_of(ts, "Dividend payout")
    r_eq = _row_of(ts, "Equity (non-controlling")
    if not all((r_ni, r_div, r_pay, r_eq)):
        return None
    t = _Tab(wb, "Equity and dividends", "Equity and dividends: retained earnings, reserves and the dividend", years,
             fyears)
    last = years[-1]
    if not (t.h("total_equity", last) and t.h("retained_earnings", last)):
        wb.remove(t.ws)
        return None
    has = lambda k, y: t.h(k, y) is not None  # noqa: E731
    prev = lambda j: t.hc[-1] if j == 0 else t.fc[j - 1]  # noqa: E731
    R = lambda k, c: t.ref(k, c)  # noqa: E731
    TS = lambda r, c: f"'Three statements'!{c}{r}"  # noqa: E731
    bal = lambda k: (lambda i, y, c: f"={_s(t.h(k, y))}" if has(k, y) else None)  # noqa: E731
    src = "Balance sheet"
    pending: list = []

    def L(key, label, hist, fc=None, fmt="int", how=""):
        """A line whose forecast formulas are written once every row exists (they read rows further down)."""
        t.line(key, label, hist, None, fmt, how)
        if fc is not None:
            pending.append((key, fc, fmt))

    t.section("Drivers (edit by year)")
    L("nci_sh", "Non-controlling interests' share of net profit (%)", None, lambda j, y, c: None, "pct",
           how="Default: their share of equity at the last year end (the statements' split of profit, where printed, "
               "is better)")
    L("legal", "Transfer to the legal reserve (% of the owners' profit)", None, lambda j, y, c: None, "pct",
           how="Default: the last year's increase in reserves over the owners' profit, 0% to 10% (the statutory "
               "reserve where the law sets one)")
    t.r += 1
    t.section("Equity (millions)")
    L("cap", "Share capital", bal("share_capital"), lambda j, y, c: f"={R('cap', prev(j))}", how=src)
    L("res", "Reserves", bal("reserves"), lambda j, y, c: f"=N({R('res', prev(j))})+{R('to_res', c)}",
           how=src + "; forecast: plus the legal-reserve transfer")
    L("re", "Retained earnings", bal("retained_earnings"), lambda j, y, c: f"={R('re_close', c)}", how=src)
    L("nci", "Non-controlling interests", bal("nci"),
           lambda j, y, c: f"=N({R('nci', prev(j))})+{R('ni_nci', c)}", how=src + "; forecast: plus their profit")
    ok = lambda y: all(has(k, y) for k in ("total_equity", "retained_earnings"))  # noqa: E731
    L("oth", "Other equity (treasury shares, translation and other reserves; held)",
           lambda i, y, c: (f"={_s(t.h('total_equity', y))}-N({R('cap', c)})-N({R('res', c)})-N({R('re', c)})"
                            f"-N({R('nci', c)})" if ok(y) else None),
           lambda j, y, c: f"={R('oth', prev(j))}", how="Total equity less the lines above")
    L("tot", "Total equity", bal("total_equity"),
           lambda j, y, c: "=" + "+".join(f"N({R(k, c)})" for k in ("cap", "res", "re", "nci", "oth")), how=src)
    t.r += 1
    t.section("Retained earnings roll-forward (millions)")
    L("re_open", "Opening retained earnings", None, lambda j, y, c: f"=N({R('re', prev(j))})")
    L("ni", "Net profit (Three statements)", None, lambda j, y, c: f"={TS(r_ni, c)}")
    L("ni_nci", "less: to non-controlling interests", None, lambda j, y, c: f"={R('ni', c)}*{R('nci_sh', c)}")
    L("ni_own", "Profit attributable to the owners", None, lambda j, y, c: f"={R('ni', c)}-{R('ni_nci', c)}")
    L("to_res", "less: transfer to the legal reserve", None,
           lambda j, y, c: f"=MAX(0,{R('ni_own', c)})*{R('legal', c)}")
    L("div", "less: dividends paid (Three statements)", None, lambda j, y, c: f"=-{TS(r_div, c)}")
    L("re_close", "Closing retained earnings", None,
           lambda j, y, c: f"={R('re_open', c)}+{R('ni_own', c)}-{R('to_res', c)}-{R('div', c)}")
    t.r += 1
    t.section("The dividend")
    L("dps_div", "Dividends paid (millions)",
           lambda i, y, c: f"={_m(t.h('dividends', y))}" if has("dividends", y) else None,
           lambda j, y, c: f"={R('div', c)}", how="Cash flow statement; forecast: Three statements")
    L("payout", "Payout (% of net profit)",
           lambda i, y, c: (f"=IFERROR({R('dps_div', c)}/{_s(t.h('net_income', y))},\"\")"
                            if has("dividends", y) and has("net_income", y) else None),
           lambda j, y, c: f"={TS(r_pay, c)}", "pct", how="Forecast: the Three statements input, edit it there")
    if "diluted_shares" in t.nm:
        L("dps", "Dividend per share", None,
               lambda j, y, c: f"=IFERROR({R('dps_div', c)}/diluted_shares,0)", "num",
               how="Dividends over the Inputs share count (millions), held")
    t.r += 1
    L("check", "Check: total equity less the Three statements' equity (0 = ties)", None,
           lambda j, y, c: f"={R('tot', c)}-{TS(r_eq, c)}")
    for key, fc, fmt in pending:
        for jj, (y, c) in enumerate(zip(t.fyears, t.fc)):
            f = fc(jj, y, c)
            if f:
                B._f(t.ws, f"{c}{t.rows[key]}", f, fmt)
    # the drivers' defaults, from the last year end
    nci_l, eq_l = t.h("nci", last), t.h("total_equity", last)
    d_nci = (f"=IFERROR(MAX(0,MIN(1,N({nci_l})/N({eq_l}))),0)" if nci_l else "=0")
    prev_y = years[-2] if len(years) > 1 else None
    r1, r0_, ni_l = t.h("reserves", last), t.h("reserves", prev_y) if prev_y else None, t.h("net_income", last)
    d_leg = (f"=IFERROR(MAX(0,MIN(0.1,(N({r1})-N({r0_}))/(N({ni_l})*(1-{t.fc[0]}{t.rows['nci_sh']})))),0)"
             if r1 and r0_ and ni_l else "=0")
    for j, c in enumerate(t.fc):
        B._f(t.ws, f"{c}{t.rows['nci_sh']}", d_nci if j == 0 else f"={t.fc[j - 1]}{t.rows['nci_sh']}", "pct")
        B._f(t.ws, f"{c}{t.rows['legal']}", d_leg if j == 0 else f"={t.fc[j - 1]}{t.rows['legal']}", "pct")
    cr = t.rows["check"]
    try:
        B.add_check(wb, "Equity and dividends: total equity ties to the Three statements balance sheet",
                    f"=MAX(ABS(MIN('{t.ws.title}'!{t.fc[0]}{cr}:{t.fc[-1]}{cr})),"
                    f"ABS(MAX('{t.ws.title}'!{t.fc[0]}{cr}:{t.fc[-1]}{cr})))", tol=0.01)
    except Exception as e:  # noqa: BLE001
        _swallow(e, "equity_check")
    return t.ws.title


def _row_of(ws, prefix: str):
    """The row of a schedule line found by the start of its label (None when the tab or the line is missing)."""
    if ws is None:
        return None
    for r in range(1, ws.max_row + 1):
        if str(ws.cell(row=r, column=1).value or "").startswith(prefix):
            return r
    return None


def _s(name):
    """A signed statement line in millions (losses stay negative)."""
    return f"(N({name})*h_to_m)" if name else None


def _three_statements(wb, years, fyears, D):
    """Income statement, cash flow and balance sheet, history and forecast, tied to the DCF (0.0.34, the owner's Edita
    review: no three-statement forecast). The forecast takes revenue, EBITDA, D&A, capex and working capital from the
    DCF tab; finance costs are the cost of debt on opening borrowings and leases, finance income the risk-free rate on
    opening cash; tax is the model's rate on profit before tax; dividends a payout of net income. Borrowings and leases
    are held, cash is the cash flow's result and equity rolls on net income less dividends, so the balance sheet ties
    by construction: the check row says so, and other net assets (everything not modelled) are held at the last
    balance. Interest is on opening balances, so nothing is circular."""
    if not all(D(k, 0) for k in ("revenue", "ebitda", "da", "capex", "nwc")):
        return None
    t = _Tab(wb, "Three statements", "Three statements: income statement, cash flow and balance sheet", years, fyears)
    last = years[-1]
    if not all(t.h(k, last) for k in ("cash", "total_equity", "ppe", "receivables")):
        wb.remove(t.ws)            # a last year without them leaves other net assets blank and the balance sheet untied
        return None
    nm = t.nm
    has = lambda k, y: t.h(k, y) is not None  # noqa: E731
    prev = lambda j: t.hc[-1] if j == 0 else t.fc[j - 1]  # noqa: E731
    R = lambda k, c: t.ref(k, c)  # noqa: E731
    kd = "cost_of_debt" if "cost_of_debt" in nm else "0"
    rf = "risk_free" if "risk_free" in nm else "0"
    tax = "tax_rate" if "tax_rate" in nm else "0"
    inv = "MAX(0,N(non_op_investments))" if "non_op_investments" in nm else "0"   # treasury bills, funds (Inputs)

    r0 = t.r                                       # the layout below is fixed: rows the forecast refers to ahead
    plan = {"cash": r0 + 23, "nwc": r0 + 24, "ppe": r0 + 25, "other": r0 + 26, "assets": r0 + 27, "debt": r0 + 28,
            "rcf": r0 + 29, "lease": r0 + 30, "equity": r0 + 31}
    ds = wb["Debt schedule"] if "Debt schedule" in wb.sheetnames else None
    ds_flow, ds_min = _row_of(ds, "Net term borrowing flow"), _row_of(ds, "Minimum cash the forecast keeps")
    t.rows.update(plan)
    t.section("Income statement (millions)")
    t.line("rev", "Revenue", lambda i, y, c: f"={_m(t.h('revenue', y))}" if has("revenue", y) else None,
           lambda j, y, c: f"={D('revenue', j)}", how="Forecast: the DCF tab")
    t.line("ebitda", "EBITDA", lambda i, y, c: f"={_s(t.h('ebitda', y))}" if has("ebitda", y) else None,
           lambda j, y, c: f"={D('ebitda', j)}", how="Forecast: the DCF tab")
    t.line("da", "Depreciation and amortisation", lambda i, y, c: f"=-{_m(t.h('da', y))}" if has("da", y) else None,
           lambda j, y, c: f"=-ABS({D('da', j)})", how="Forecast: the DCF tab")
    t.line("ebit", "Operating profit (EBIT)", lambda i, y, c: f"={R('ebitda', c)}+{R('da', c)}" if has("ebitda", y) and has("da", y) else None,
           lambda j, y, c: f"={R('ebitda', c)}+{R('da', c)}")
    t.line("fc", "Finance costs", lambda i, y, c: f"=-{_m(t.h('interest_expense', y))}" if has("interest_expense", y) else None,
           lambda j, y, c: f"=-{kd}*({R('debt', prev(j))}+{R('lease', prev(j))})",
           how="Forecast: the pre-tax cost of debt on opening borrowings and leases")
    t.line("fi", "Finance income", lambda i, y, c: f"={_m(t.h('finance_income', y))}" if has("finance_income", y) else None,
           lambda j, y, c: f"={rf}*(MAX(0,{R('cash', prev(j))})+{inv})",
           how="Forecast: the risk-free rate on opening cash and on the financial investments the bridge adds (held)")
    t.line("pbt", "Profit before tax", lambda i, y, c: f"={_s(t.h('pretax_income', y))}" if has("pretax_income", y) else None,
           lambda j, y, c: f"={R('ebit', c)}+{R('fc', c)}+{R('fi', c)}",
           how="History: as printed (other income, exchange and associates included)")
    t.line("tax", "Income tax", lambda i, y, c: f"=-{_m(t.h('income_tax', y))}" if has("income_tax", y) else None,
           lambda j, y, c: f"=-{tax}*MAX(0,{R('pbt', c)})", how="Forecast: the model's tax rate, none on losses")
    t.line("ni", "Net profit", lambda i, y, c: f"={_s(t.h('net_income', y))}" if has("net_income", y) else None,
           lambda j, y, c: f"={R('pbt', c)}+{R('tax', c)}")
    t.r += 1

    t.section("Cash flow (millions)")
    fb = f"{t.hc[-1]}{t.r}"                         # the fallback: an input in the payout row's last history column
    hist_pay = (f"MIN(1,MAX(0,{_m(t.h('dividends', last))}/{_s(t.h('net_income', last))}))"
                if has("dividends", last) and has("net_income", last) else None)
    t.line("payout", "Dividend payout (% of net profit; edit by year)", None,
           lambda j, y, c: (f"=IFERROR({hist_pay},{fb})" if hist_pay else f"={fb}") if j == 0
           else f"={t.fc[j - 1]}{t.rows['payout']}", "pct",
           how=f"FY{last}: dividends paid over net profit; where either is missing, the input under FY{last}A "
               "(50%, edit it)")
    B.input_cell(t.ws, fb, 0.5, "pct")
    from openpyxl.comments import Comment
    t.ws[fb].comment = Comment("Assumption: the payout used when the last year prints no dividend or no net profit. "
                               "Set it to the company's stated dividend policy.", "meshpool")
    t.line("cf_ni", "Net profit", None, lambda j, y, c: f"={R('ni', c)}")
    t.line("cf_da", "Add back depreciation and amortisation", None, lambda j, y, c: f"=-{R('da', c)}")
    t.line("cf_capex", "Capital expenditure", None, lambda j, y, c: f"=-ABS({D('capex', j)})", how="The DCF tab")
    t.line("cf_nwc", "Investment in working capital", None, lambda j, y, c: f"={D('nwc', j)}", how="The DCF tab")
    t.line("cf_div", "Dividends paid", None, lambda j, y, c: f"=-{R('payout', c)}*MAX(0,{R('ni', c)})")
    t.line("cf_debt", "Term borrowings drawn less repaid", None,
           lambda j, y, c: f"='Debt schedule'!{c}{ds_flow}" if ds_flow else "=0",
           how="The Debt schedule's repayment schedule" if ds_flow else "No debt schedule: borrowings held")
    pre = lambda c, j: (f"{R('cash', prev(j))}+" +  # noqa: E731
                        "+".join(R(k, c) for k in ("cf_ni", "cf_da", "cf_capex", "cf_nwc", "cf_div", "cf_debt")))
    floor = (lambda c: f"'Debt schedule'!{c}{ds_min}") if ds_min else (lambda c: "0")
    t.line("cf_rev", "Revolving line drawn (+) or repaid (-)", None,
           lambda j, y, c: f"=MAX({floor(c)}-({pre(c, j)}),-N({R('rcf', prev(j))}))",
           how="Drawn only when cash would fall below the Debt schedule's minimum; repaid when cash allows")
    t.line("cf_net", "Net change in cash", None,
           lambda j, y, c: "=" + "+".join(R(k, c) for k in ("cf_ni", "cf_da", "cf_capex", "cf_nwc", "cf_div", "cf_debt",
                                                            "cf_rev")))
    t.r += 1

    t.section("Balance sheet (millions)")
    t.line("cash", "Cash", lambda i, y, c: f"={_m(t.h('cash', y))}" if has("cash", y) else None,
           lambda j, y, c: f"={R('cash', prev(j))}+{R('cf_net', c)}", how="Forecast: last balance plus the cash flow")
    # inventory is optional: a software or service company holds none (0.0.34 Autodesk run: no inventory left the
    # history's working capital and other net assets blank, and the forecast balance sheet was 3,158 m out)
    nwc_ok = lambda y: has("receivables", y)  # noqa: E731
    t.line("nwc", "Trade working capital", lambda i, y, c: (f"={_m(t.h('receivables', y))}"
                                                           + (f"+{_m(t.h('inventory', y))}" if has("inventory", y) else "")
                                                           + (f"-{_m(t.h('payables', y))}" if has("payables", y) else "")
                                                           ) if nwc_ok(y) else None,
           lambda j, y, c: f"={R('nwc', prev(j))}-{D('nwc', j)}", how="Forecast: plus the DCF's investment in working capital")
    fa = wb["Fixed assets"] if "Fixed assets" in wb.sheetnames else None
    fa_other = _row_of(fa, "Other: amortisation not on PPE")
    fa_ok = fa_other and all(fa.cell(row=3, column=col).value == t.ws.cell(row=3, column=col).value
                             for col in range(2, 2 + len(years) + len(fyears)))
    amort = (lambda c: f"'Fixed assets'!{c}{fa_other}") if fa_ok else (lambda c: "0")  # noqa: E731
    t.line("ppe", "Property, plant and equipment", lambda i, y, c: f"={_m(t.h('ppe', y))}" if has("ppe", y) else None,
           lambda j, y, c: f"={R('ppe', prev(j))}+ABS({D('capex', j)})-ABS({D('da', j)})+{amort(c)}",
           how="Forecast: plus capex less D&A, plus the amortisation that is not on PPE (the Fixed assets tab)")
    full = lambda y: all(has(k, y) for k in ("cash", "ppe", "total_equity")) and nwc_ok(y)  # noqa: E731
    t.line("other", "Other net assets (everything not modelled; held)",
           lambda i, y, c: (f"={R('equity', c)}+{R('debt', c)}+{R('lease', c)}-{R('cash', c)}-{R('nwc', c)}-{R('ppe', c)}"
                            if full(y) else None),
           lambda j, y, c: f"={R('other', prev(j))}-{amort(c)}",
           how="History: equity and borrowings less the modelled assets (intangibles, investments, provisions, tax). "
               "Forecast: held, less the amortisation of intangibles and right-of-use assets")
    t.line("assets", "Net assets", lambda i, y, c: (f"={R('cash', c)}+{R('nwc', c)}+{R('ppe', c)}+{R('other', c)}"
                                                    if full(y) else None),
           lambda j, y, c: f"={R('cash', c)}+{R('nwc', c)}+{R('ppe', c)}+{R('other', c)}")
    t.line("debt", "Borrowings", lambda i, y, c: (f"={_m(t.h('short_debt', y))}+{_m(t.h('long_debt', y))}"
                                                  if has("short_debt", y) or has("long_debt", y) else None),
           lambda j, y, c: f"={R('debt', prev(j))}+{R('cf_debt', c)}+{R('cf_rev', c)}",
           how="Forecast: term borrowings after repayments, overdrafts rolled over, plus the revolving line")
    t.line("rcf", "of which the revolving line", None, lambda j, y, c: f"=N({R('rcf', prev(j))})+{R('cf_rev', c)}")
    t.line("lease", "Lease liabilities", lambda i, y, c: f"={_m(t.h('lease_liab', y))}" if has("lease_liab", y) else None,
           lambda j, y, c: f"={R('lease', prev(j))}")
    t.line("equity", "Equity (non-controlling interests included)",
           lambda i, y, c: f"={_s(t.h('total_equity', y))}" if has("total_equity", y) else None,
           lambda j, y, c: f"={R('equity', prev(j))}+{R('ni', c)}+{R('cf_div', c)}",
           how="Forecast: plus net profit less dividends")
    t.line("check", "Check: net assets less borrowings, leases and equity (0 = ties)",
           lambda i, y, c: f"={R('assets', c)}-{R('debt', c)}-{R('lease', c)}-{R('equity', c)}" if full(y) else None,
           lambda j, y, c: f"={R('assets', c)}-{R('debt', c)}-{R('lease', c)}-{R('equity', c)}")
    if any(t.rows[k] != v for k, v in plan.items()):
        wb.remove(t.ws)
        raise RuntimeError(f"three statements: rows moved ({ {k: t.rows[k] for k in plan} } against {plan})")
    cr = t.rows["check"]
    try:
        B.add_check(wb, "Three statements: the forecast balance sheet ties (net assets = borrowings + leases + equity)",
                    f"=MAX(ABS(MIN('Three statements'!{t.fc[0]}{cr}:{t.fc[-1]}{cr})),"
                    f"ABS(MAX('Three statements'!{t.fc[0]}{cr}:{t.fc[-1]}{cr})))", tol=0.01)
    except Exception as e:  # noqa: BLE001 - the tab stands without its line on the Checks tab
        _swallow(e, "three_statements_check")
    return t.ws.title


def _swallow(e, where):
    from meshpool_harness.core.swallowed import swallowed
    swallowed(e, f"engines.sheets.schedules.{where}")


def _fixed_assets(wb, years, fyears, D):
    t = _Tab(wb, "Fixed assets", "Fixed assets: property, plant and equipment rolled forward", years, fyears)
    if not t.h("ppe", years[-1]):
        wb.remove(t.ws)
        return None
    t.section("Roll-forward: opening + capital expenditure - depreciation +/- other = closing")
    t.rows["close"] = t.r + 4                     # the closing row, referenced before it is written
    prev = lambda i, c: (t.ref("close", t.hc[i - 1]) if i > 0 else None)  # noqa: E731
    t.line("open", "Opening PPE", lambda i, y, c: f"={prev(i, c)}" if i > 0 and t.h("ppe", years[i - 1]) else None,
           lambda j, y, c: f"={t.ref('close', t.hc[-1])}" if j == 0 else f"={t.ref('close', t.fc[j - 1])}",
           how="Last year's closing balance")
    t.line("capex", "Capital expenditure", lambda i, y, c: f"={_m(t.h('capex', y))}" if t.h("capex", y) else None,
           lambda j, y, c: f"=-{D('capex', j)}" if D("capex", j) else None,
           how="History: cash flow statement. Forecast: the DCF tab (capex / revenue)")
    t.line("da", "Depreciation and amortisation (negative)",
           lambda i, y, c: f"=-{_m(t.h('da', y))}" if t.h("da", y) else None,
           lambda j, y, c: f"={D('da', j)}" if D("da", j) else None,
           how="History: the cash flow statement's add-back. Forecast: the DCF tab (D&A / revenue)")
    # D&A is the cash flow's add-back: amortisation of intangibles and right-of-use assets is in it but not on PPE.
    # The history's balancing line is that share; the forecast keeps it (0.0.34 Autodesk run: D&A of 195 m on PPE of
    # 121 m, with capex of 43 m, took PPE below zero in the first forecast year)
    t.rows["other"] = t.r                         # the line written next, referenced in its own forecast
    hist_other = [c for i, c in enumerate(t.hc) if i > 0 and t.h("ppe", years[i]) and t.h("ppe", years[i - 1])]
    fix = lambda k, c: f"${c}${t.rows[k]}"  # noqa: E731 - the same history cells from every forecast column
    share = (f"MAX(0,MIN(1,IFERROR(({'+'.join(fix('other', c) for c in hist_other)})"
             f"/-({'+'.join(fix('da', c) for c in hist_other)}),0)))") if hist_other else "0"
    t.line("other", "Other: amortisation not on PPE, disposals, exchange differences (balancing)",
           lambda i, y, c: (f"={t.ref('close', c)}-{t.ref('open', c)}-{t.ref('capex', c)}-{t.ref('da', c)}"
                            if i > 0 and t.h("ppe", y) and t.h("ppe", years[i - 1]) else None),
           lambda j, y, c: f"=-{t.ref('da', c)}*{share}" if D("da", j) else "=0",
           how="History: what the statements' PPE moved by beyond capex and D&A. Forecast: the history's share of D&A "
               "that is not taken off PPE (amortisation of intangibles and right-of-use assets)")
    t.line("close", "Closing PPE", lambda i, y, c: f"={_m(t.h('ppe', y))}" if t.h("ppe", y) else None,
           lambda j, y, c: f"={t.ref('open', c)}+{t.ref('capex', c)}+{t.ref('da', c)}+{t.ref('other', c)}",
           how="History: balance sheet. Forecast: the roll-forward")
    t.r += 1
    t.section("Ratios: the forecast should look like the history")
    t.line("da_rate", "D&A / opening PPE (%)",
           lambda i, y, c: f"=IFERROR(-{t.ref('da', c)}/{t.ref('open', c)},\"\")" if i > 0 else None,
           lambda j, y, c: f"=IFERROR(-{t.ref('da', c)}/{t.ref('open', c)},\"\")", "pct",
           "A forecast rate far from the history means D&A or capex is off (the overdraft read as D&A gave 1,307 m "
           "against 478 m printed)")
    t.line("cx_da", "Capex / D&A (x)", lambda i, y, c: f"=IFERROR({t.ref('capex', c)}/-{t.ref('da', c)},\"\")",
           lambda j, y, c: f"=IFERROR({t.ref('capex', c)}/-{t.ref('da', c)},\"\")", "x",
           "Over 1x: the asset base grows; the terminal year should sit near 1x plus growth")
    if "revenue_base" in t.nm:
        t.line("cx_rev", "Capex / revenue (%)",
               lambda i, y, c: f"=IFERROR({t.ref('capex', c)}/{_m(t.h('revenue', y))},\"\")" if t.h("revenue", y) else None,
               lambda j, y, c: f"=IFERROR({t.ref('capex', c)}/{D('revenue', j)},\"\")" if D("revenue", j) else None, "pct")
    t.line("check", "Check: closing PPE not negative (1 = ok)", None,
           lambda j, y, c: f"=IF({t.ref('close', c)}>=0,1,0)", "int")
    return t.ws.title


def _debt(wb, years, fyears, D, fin=None):
    t = _Tab(wb, "Debt schedule", "Debt schedule: borrowings, leases, cash and the cost of debt", years, fyears)
    if not any(t.h(k, years[-1]) for k in ("short_debt", "long_debt", "total_debt")):
        wb.remove(t.ws)
        return None
    t.section("Balances at the year end (the bridge uses the last one)")
    t.line("short", "Short-term borrowings and overdrafts", lambda i, y, c: f"={_m(t.h('short_debt', y))}" if t.h("short_debt", y) else None,
           how="Balance sheet")
    t.line("long", "Long-term borrowings", lambda i, y, c: f"={_m(t.h('long_debt', y))}" if t.h("long_debt", y) else None,
           how="Balance sheet")
    t.line("debt", "Total borrowings", lambda i, y, c: f"={t.ref('short', c)}+{t.ref('long', c)}",
           lambda j, y, c: f"={t.ref('debt', t.hc[-1] if j == 0 else t.fc[j - 1])}",   # one pattern: the column before
           how="Forecast: held at the last balance (the DCF is unlevered; the debt is a claim at the valuation date)")
    t.line("lease", "Lease liabilities (IFRS 16)", lambda i, y, c: f"={_m(t.h('lease_liab', y))}" if t.h("lease_liab", y) else None,
           how="Balance sheet: a debt-like claim in the bridge")
    t.line("cash", "Cash and cash equivalents", lambda i, y, c: f"={_m(t.h('cash', y))}" if t.h("cash", y) else None,
           how="Balance sheet")
    t.line("net", "Net debt (borrowings + leases - cash)",
           lambda i, y, c: f"={t.ref('debt', c)}+N({t.ref('lease', c)})-N({t.ref('cash', c)})", how="Computed")
    t.r += 1
    t.section("Cost of debt from the statements")
    t.line("int", "Finance costs", lambda i, y, c: f"={_m(t.h('interest_expense', y))}" if t.h("interest_expense", y) else None,
           how="Income statement (leases' interest included where the statements combine them)")
    t.line("rate", "Finance costs / average borrowings and leases (%)",
           lambda i, y, c: (f"=IFERROR({t.ref('int', c)}/AVERAGE({t.hc[i - 1]}{t.rows['debt']}+N({t.hc[i - 1]}{t.rows['lease']}),"
                            f"{t.ref('debt', c)}+N({t.ref('lease', c)})),\"\")" if i > 0 and t.h("interest_expense", y) else None),
           fmt="pct", how="The rate the company actually paid; the Inputs cost of debt should not sit far below it")
    if "cost_of_debt" in t.nm:
        t.line("kd", "Pre-tax cost of debt used in the WACC (%)", None, lambda j, y, c: "=cost_of_debt", "pct",
               "Inputs tab")
    t.line("nd_ebitda", "Net debt / EBITDA (x)",
           lambda i, y, c: f"=IFERROR({t.ref('net', c)}/{_m(t.h('ebitda', y))},\"\")" if t.h("ebitda", y) else None,
           fmt="x", how="Leverage")
    t.r += 1
    _repayments(t, fin)
    return t.ws.title


def _repayments(t, fin):
    """The term borrowings' repayment schedule (0.0.34, the owner's Edita review: borrowings were held flat). Today's
    term borrowings are repaid by the maturity table's time bands (engines.sheets.debt_maturity), straight-line over
    the forecast when the statements print none; overdrafts are rolled over; new term borrowing is an input by year.
    The Three statements tab takes the net flow, and draws a revolving line only when cash would fall below the
    minimum set here. Rows are laid out first and their formulas written after, so none refers ahead blindly."""
    from openpyxl.comments import Comment
    from engines.sheets import debt_maturity as DM
    n = len(t.fyears)
    prof = DM.profile(fin, int(t.years[-1]), n) if fin is not None else None
    od = prof.get("overdraft_m") if prof else None
    src = __import__("pathlib").Path(str(getattr(fin, "path", "") or "")).name
    t.section("Repayment schedule of the term borrowings (the forecast's financing)")
    bands = "; ".join(str(b).split("/")[-1].strip() for b in prof["bands"]) if prof else ""
    spec = (("od_in", "Overdrafts and revolving lines in today's borrowings (input, millions)", "int",
             f"The maturity table's overdraft row (page {prof['page']})" if od is not None else
             "None printed apart: enter the part of the borrowings that is an overdraft"),
            ("od", "Overdrafts and revolving lines (rolled over)", "int", "At most today's borrowings"),
            ("term0", "Term borrowings at the start of the year", "int", "Today's borrowings less the overdrafts"),
            ("share", "Share of today's term borrowings falling due (%)", "pct",
             (f"The maturity table's time bands for borrowings (page {prof['page']}: {bands}), spread over the "
              f"years; {prof['beyond']:.0%} falls due after the forecast") if prof else
             "No maturity table read: straight-line over the forecast years (edit by year)"),
            ("repay", "Scheduled repayments", "int", "Today's term borrowings times the year's share, never more "
                                                     "than is left"),
            ("new", "New term borrowing (edit by year)", "int", "None assumed: the debt runs down as it falls due; "
                                                               "enter a refinancing here"),
            ("term1", "Term borrowings at the end of the year", "int", ""),
            ("flow", "Net term borrowing flow (to the cash flow)", "int", "Repayments plus new borrowing"),
            ("int_term", "Interest on opening term borrowings and overdrafts", "int",
             "The pre-tax cost of debt on opening balances"),
            ("mincash", "Minimum cash the forecast keeps (millions; edit)", "int",
             "The revolving line on Three statements draws when cash would fall below this, and is repaid after"))
    for key, lab, fmt, how in spec:
        t.line(key, lab, None, None, fmt, how)
    R = lambda k, c: f"{c}{t.rows[k]}"  # noqa: E731
    hl, f0 = t.hc[-1], t.fc[0]
    kd = "cost_of_debt" if "cost_of_debt" in t.nm else "0"
    shares = prof["shares"] if prof else [1.0 / n] * n
    B.input_cell(t.ws, R("od_in", f0), round(od, 3) if od is not None else 0, "int")
    for j, c in enumerate(t.fc):
        prev = t.fc[j - 1] if j else None
        B._f(t.ws, R("od", c), f"=MIN({R('debt', hl)},{R('od_in', f0)})" if j == 0 else f"={R('od', prev)}", "int")
        B._f(t.ws, R("term0", c), f"={R('debt', hl)}-{R('od', f0)}" if j == 0 else f"={R('term1', prev)}", "int")
        B.input_cell(t.ws, R("share", c), round(shares[j], 4), "pct")
        t.ws[R("share", c)].comment = Comment(
            (f"{src}, page {prof['page']}: the liquidity risk table's contractual cash flows for borrowings, by time "
             "band") if prof else "Assumption: no maturity table was read, so straight-line over the forecast years. "
                                  "Set it from the borrowings note.", "meshpool")
        B._f(t.ws, R("repay", c), f"=-MIN({R('term0', c)},${f0}${t.rows['term0']}*{R('share', c)})", "int")
        B.input_cell(t.ws, R("new", c), 0, "int")
        t.ws[R("new", c)].comment = Comment("Assumption: no new term borrowing. Enter a refinancing or a new loan.",
                                            "meshpool")
        B._f(t.ws, R("term1", c), f"={R('term0', c)}+{R('repay', c)}+{R('new', c)}", "int")
        B._f(t.ws, R("flow", c), f"={R('repay', c)}+{R('new', c)}", "int")
        B._f(t.ws, R("int_term", c), f"=-{kd}*({R('term0', c)}+{R('od', c)})", "int")
        B.input_cell(t.ws, R("mincash", c), 0, "int")
        t.ws[R("mincash", c)].comment = Comment("Assumption: no cash floor beyond staying positive. Set the operating "
                                                "cash the company needs.", "meshpool")
    if od is None:
        t.ws[R("od_in", f0)].comment = Comment("Assumption: no overdraft apart from the term borrowings.", "meshpool")
    else:
        t.ws[R("od_in", f0)].comment = Comment(f"{src}, page {prof['page']}: the maturity table's overdraft row",
                                               "meshpool")
    # the forecast's total borrowings: term plus overdrafts (the revolving line is on Three statements)
    for c in t.fc:
        B._f(t.ws, R("debt", c), f"={R('term1', c)}+{R('od', c)}", "int")
    t.ws.cell(row=t.rows["debt"], column=1 + 1 + len(t.years) + n,
              value="Forecast: term borrowings after the repayment schedule below, plus overdrafts rolled over")


_WITH_OTHER = re.compile(r"(?i)\b(and|&)\s+other\b|other debit|prepayment|debtors and")


def printed_label(fin, key: str, years) -> str:
    """The balance sheet's own wording for a line in its last year that has one ('' when unknown)."""
    for y in reversed(list(years or [])):
        c = fin.cell(key, y) if fin is not None and hasattr(fin, "cell") else None
        if c is not None and getattr(c, "label", ""):
            return str(c.label)
    return ""


def _working_capital(wb, years, fyears, D, fin=None):
    t = _Tab(wb, "Working capital", "Working capital: receivables, inventories, payables and their days", years, fyears)
    if not all(t.h(k, years[-1]) for k in ("receivables", "inventory")):
        wb.remove(t.ws)
        return None
    rv = lambda y: _m(t.h("revenue", y))  # noqa: E731
    cg = lambda y: _m(t.h("cogs", y)) if t.h("cogs", y) else rv(y)  # noqa: E731
    t.section("Balances (statements) and the forecast implied by the DCF")
    # 0.0.34 (Edita): the balance sheet prints 'Trade and other receivables' as one line, so the days include other
    # debtors and prepayments; the line says so and the How column points to the note, rather than calling it trade
    rl, pl = printed_label(fin, "receivables", years), printed_label(fin, "payables", years)
    r_mix, p_mix = bool(_WITH_OTHER.search(rl)), bool(_WITH_OTHER.search(pl))
    t.line("rec", "Trade and other receivables (as printed)" if r_mix else "Trade receivables",
           lambda i, y, c: f"={_m(t.h('receivables', y))}",
           how=(f"Balance sheet: '{rl}' is one line, so it holds other debtors and prepayments too and the receivable "
                "days below run high against trade terms; the trade part is in the receivables note") if r_mix
           else "Balance sheet")
    t.line("inv", "Inventories", lambda i, y, c: f"={_m(t.h('inventory', y))}", how="Balance sheet")
    t.line("pay", "Trade and other payables (as printed)" if p_mix else "Trade payables",
           lambda i, y, c: f"={_m(t.h('payables', y))}" if t.h("payables", y) else None,
           how=(f"Balance sheet: '{pl}' is one line, so it holds accruals and other creditors too" if p_mix else
                "Balance sheet (the audited figure, not an estimate)"))
    t.line("nwc", "Trade working capital (receivables + inventories - payables)",
           lambda i, y, c: f"={t.ref('rec', c)}+{t.ref('inv', c)}-N({t.ref('pay', c)})",
           lambda j, y, c: (f"={t.ref('nwc', t.hc[-1] if j == 0 else t.fc[j - 1])}-{D('nwc', j)}" if D("nwc", j) else None),
           how="Forecast: last balance plus the DCF's investment in working capital")
    t.line("nwc_rev", "Working capital / revenue (%)",
           lambda i, y, c: f"=IFERROR({t.ref('nwc', c)}/{rv(y)},\"\")" if t.h("revenue", y) else None,
           lambda j, y, c: f"=IFERROR({t.ref('nwc', c)}/{D('revenue', j)},\"\")" if D("revenue", j) else None, "pct")
    t.r += 1
    t.section("Days (365-day year)")
    t.line("dso", "Receivable days (revenue)", lambda i, y, c: f"=IFERROR({t.ref('rec', c)}/{rv(y)}*365,\"\")"
           if t.h("revenue", y) else None, fmt="int")
    t.line("dio", "Inventory days (cost of sales)", lambda i, y, c: f"=IFERROR({t.ref('inv', c)}/{cg(y)}*365,\"\")"
           if t.h("revenue", y) else None, fmt="int")
    t.line("dpo", "Payable days (cost of sales)", lambda i, y, c: f"=IFERROR({t.ref('pay', c)}/{cg(y)}*365,\"\")"
           if t.h("revenue", y) and t.h("payables", y) else None, fmt="int")
    t.line("ccc", "Cash conversion cycle (days)",
           lambda i, y, c: f"=IFERROR({t.ref('dso', c)}+{t.ref('dio', c)}-N({t.ref('dpo', c)}),\"\")", fmt="int")
    return t.ws.title


def _costs(wb, years, fyears, D):
    t = _Tab(wb, "Cost structure", "Cost structure: cost of sales, operating expenses and margins", years, fyears)
    if not t.h("revenue", years[-1]):
        wb.remove(t.ws)
        return None
    rv = lambda y: _m(t.h("revenue", y))  # noqa: E731
    t.section("Income statement lines (statements) and the forecast margin")
    t.line("rev", "Revenue", lambda i, y, c: f"={rv(y)}", lambda j, y, c: f"={D('revenue', j)}" if D("revenue", j) else None,
           how="History: income statement. Forecast: the DCF tab (revenue build)")
    t.line("growth", "Revenue growth (%)", lambda i, y, c: f"=IFERROR({t.ref('rev', c)}/{t.hc[i - 1]}{t.rows['rev']}-1,\"\")" if i > 0 else None,
           lambda j, y, c: f"=IFERROR({t.ref('rev', c)}/{(t.hc[-1] if j == 0 else t.fc[j - 1])}{t.rows['rev']}-1,\"\")", "pct")
    t.line("cogs", "Cost of sales (negative)", lambda i, y, c: f"=-{_m(t.h('cogs', y))}" if t.h("cogs", y) else None,
           how="Income statement")
    t.line("gp", "Gross profit", lambda i, y, c: f"={t.ref('rev', c)}+N({t.ref('cogs', c)})" if t.h("cogs", y) else None)
    t.line("gm", "Gross margin (%)", lambda i, y, c: f"=IFERROR({t.ref('gp', c)}/{t.ref('rev', c)},\"\")" if t.h("cogs", y) else None,
           fmt="pct")
    t.line("sga", "Selling, general and administrative (negative)",
           lambda i, y, c: f"=-{_m(t.h('sga', y))}" if t.h("sga", y) else None, how="Income statement")
    t.line("sga_pct", "SG&A / revenue (%)", lambda i, y, c: f"=IFERROR(-{t.ref('sga', c)}/{t.ref('rev', c)},\"\")"
           if t.h("sga", y) else None, fmt="pct")
    t.line("op", "Operating profit", lambda i, y, c: f"={_m(t.h('operating_income', y))}" if t.h("operating_income", y) else None,
           how="Income statement")
    t.line("da", "Depreciation and amortisation", lambda i, y, c: f"={_m(t.h('da', y))}" if t.h("da", y) else None,
           lambda j, y, c: f"=-{D('da', j)}" if D("da", j) else None, how="Cash flow statement / the DCF tab")
    t.line("ebitda", "EBITDA", lambda i, y, c: f"={_m(t.h('ebitda', y))}" if t.h("ebitda", y) else None,
           lambda j, y, c: f"={D('ebitda', j)}" if D("ebitda", j) else None, how="Historicals / the DCF tab")
    t.line("em", "EBITDA margin (%)", lambda i, y, c: f"=IFERROR({t.ref('ebitda', c)}/{t.ref('rev', c)},\"\")",
           lambda j, y, c: f"=IFERROR({t.ref('ebitda', c)}/{t.ref('rev', c)},\"\")", "pct",
           "The forecast margin against the years behind it")
    return t.ws.title


# ---- the notes, spread as printed ------------------------------------------------------------------------------------
_KEY_NOTES = (("Cost of sales and expenses by nature", r"cost of (sales|revenue)|by nature|cost of goods"),
              ("Property, plant and equipment", r"property,? plant|fixed assets"),
              ("Borrowings", r"borrowing|loans|overdraft|credit facilit"),
              ("Revenue and segments", r"revenue|segment|sales by"),
              ("Leases", r"lease|right.of.use"),
              ("Inventories", r"inventor"),
              ("Trade receivables and payables", r"receivable|payable"),
              ("Income tax", r"income tax|deferred tax"),
              ("Employee benefits", r"employee|end of service|staff"))


def add_notes(wb, fin) -> str | None:
    """The Notes tab: every note table read from the statements, as printed (labels, columns, numbers as blue inputs
    with their page), the key notes indexed first. 0.0.34 (the owner's Edita review): the COGS, fixed-asset and debt
    breakdowns live in the notes, and the model had none of them."""
    import re
    from meshpool_harness import numnorm as N
    from meshpool_harness.scanread import is_note_page
    pages = [p for p in (getattr(fin, "pages", None) or []) if is_note_page(p) and getattr(p, "rows", None)]
    if not pages:
        return None
    ws = wb.create_sheet("Notes")
    B.title(ws, "Notes to the statements, spread as printed (each number a blue input with its page)", 1)
    ws.column_dimensions["A"].width = 60
    for c in "BCDEFGHIJ":
        ws.column_dimensions[c].width = 15
    src = __import__("pathlib").Path(str(fin.path)).name
    r = 3
    B.section(ws, r, "Index: the notes the model's breakdowns come from", 6)
    r += 1
    idx_row = r
    r += len(_KEY_NOTES) + 2
    where: dict = {}
    for p in sorted(pages, key=lambda x: x.index):
        title = (p.title or "").strip() or f"Note on page {p.index + 1}"
        B.section(ws, r, f"{title} (page {p.index + 1}{', ' + p.units if p.units else ''})", 2 + len(p.columns))
        for lab, rx in _KEY_NOTES:
            if lab not in where and re.search(rx, title, re.I):
                where[lab] = (r, p.index + 1, title)
        r += 1
        if p.columns:
            B.header(ws, r, ["Line"] + [str(c) for c in p.columns])
            r += 1
        for row in p.rows:
            ws.cell(row=r, column=1, value=str(getattr(row, "label", "") or ""))
            style = None
            for c, cell in enumerate(getattr(row, "cells", []) or []):
                pick = getattr(cell, "pick", None)
                if not pick:
                    continue
                num = N.parse(pick, style)
                ref = ws.cell(row=r, column=2 + c).coordinate
                if num is None:
                    ws[ref] = str(pick)
                    continue
                B.input_cell(ws, ref, num.value, "int")
                if getattr(cell, "status", "") == "unsure":
                    from openpyxl.styles import PatternFill
                    ws[ref].fill = PatternFill("solid", fgColor="FFF2CC")
                from openpyxl.comments import Comment
                ws[ref].comment = Comment(f"{src}, page {p.index + 1}" + (" (unsure: check)" if
                                          getattr(cell, "status", "") == "unsure" else ""), "meshpool")
            r += 1
        r += 1
    rr = idx_row
    for lab, _rx in _KEY_NOTES:
        ws.cell(row=rr, column=1, value=lab)
        if lab in where:
            row_, pg, t = where[lab]
            ws.cell(row=rr, column=2, value=f'=HYPERLINK("#\'Notes\'!A{row_}","page {pg}: {t[:60].replace(chr(34), "")}")')
        else:
            ws.cell(row=rr, column=2, value="not among the note pages read")
        rr += 1
    return ws.title
