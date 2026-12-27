"""Banks and insurers: an excess return valuation (Damodaran) with the dividend discount value as its cross-check.

For a financial firm debt is raw material, so free cash flow to the firm means nothing. The equity is worth its book
value plus the present value of what it earns above the cost of equity on that book:

    value = BV0 + sum_t (ROE_t - ke) x BV_{t-1} / (1 + ke)^t + [(ROE_s - ke) x BV_n / (ke - g)] / (1 + ke)^n

with book value growing by retained earnings (BV_t = BV_{t-1} + NI_t - Div_t, clean surplus). By that same identity the
present value of dividends (with a stable payout of 1 - g / ROE_s) gives the same number, so the two are reconciled on
the Checks tab: a gap means a broken link, not a different opinion.

    res = build(fin, "bank.xlsx", aset, company="X", market=mi)
    res["value"]["equity_value_m"], res["value"]["per_share"]

Every input is on the Inputs tab with its source; the research behind each is on the Assumption research tab.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass
class Params:
    bv0: float                # book equity excluding minorities, millions
    ke: float                 # cost of equity
    roe: list                 # ROE by forecast year
    payout: list              # payout by forecast year
    g: float                  # terminal growth

    @property
    def n(self) -> int:
        return len(self.roe)


def value(p: Params) -> dict:
    """The excess return value and the dividend discount value, the same formulas as the sheet."""
    bv, pv_er, pv_div, rows = p.bv0, 0.0, 0.0, []
    for t, (r, po) in enumerate(zip(p.roe, p.payout), 1):
        ni = bv * r
        div = ni * po
        df = 1 / (1 + p.ke) ** t
        er = ni - p.ke * bv
        pv_er += er * df
        pv_div += div * df
        rows.append({"t": t, "bv_begin": bv, "roe": r, "net_income": ni, "dividends": div, "excess_return": er})
        bv = bv + ni - div
    df_n = 1 / (1 + p.ke) ** p.n
    rs = p.roe[-1]
    tv_er = (rs - p.ke) * bv / (p.ke - p.g)
    tv_div = bv * (rs - p.g) / (p.ke - p.g)
    eq = p.bv0 + pv_er + tv_er * df_n
    ddm = pv_div + tv_div * df_n
    return {"equity_value_m": eq, "ddm_value_m": ddm, "pv_excess_m": pv_er, "pv_terminal_m": tv_er * df_n,
            "bv_end_m": bv, "price_to_book": eq / p.bv0 if p.bv0 else None,
            "justified_pb": (rs - p.g) / (p.ke - p.g), "tv_share": (tv_er * df_n) / eq if eq else None, "rows": rows}


def params_from(aset, bv0_m: float, given: dict | None = None) -> Params | None:
    """The inputs exactly as the sheet holds them (rounded to six places; the user's values win), so the Python value
    and the recalculated workbook agree."""
    v = {**aset.values(), **(given or {})}
    r6 = lambda x: round(float(x), 6)  # noqa: E731
    rf, erp, crp, b = (v.get(k) for k in ("risk_free", "equity_risk_premium", "country_risk_premium", "beta_levered"))
    roe, po, g = v.get("return_on_equity"), v.get("payout_ratio"), v.get("terminal_growth")
    if None in (rf, erp, b, g) or not roe or not po:
        return None
    ke = r6(rf) + r6(b) * r6(erp) + r6(crp or 0.0)
    roe = roe if isinstance(roe, list) else [roe]
    po = po if isinstance(po, list) else [po] * len(roe)
    n = len(roe)
    ramp = lambda a0, a1: [a0 + (a1 - a0) * t / max(1, n - 1) for t in range(n)]  # noqa: E731
    return Params(bv0=bv0_m, ke=ke, roe=ramp(r6(roe[0]), r6(roe[-1])), payout=ramp(r6(po[0]), r6(po[-1])), g=r6(g))


def build(fin, out_path, aset, company: str = "", market=None, assumptions: dict | None = None) -> dict:
    """The workbook: Cover, Inputs, Assumption research, Spread, Historicals, Excess return, Checks."""
    from engines.sheets import builder as B
    from engines.sheets import scanned as SN
    from engines.valuation.workbook import write_research_tab
    given = dict(assumptions or {})
    last = fin.years[-1]
    cur = fin.currency or "currency"
    wb = B.banker_workbook(f"{company or Path(fin.path).stem}: excess return valuation (bank or insurer)",
                           f"Historicals read from the statements ({Path(fin.path).name}); equity valued as book value "
                           "plus the present value of returns above the cost of equity.",
                           middle=("Inputs", "Assumption research", "Spread", "Historicals", "Excess return"))
    ins, er = wb["Inputs"], wb["Excess return"]
    spread = SN.write_spread(wb["Spread"], fin, 3)
    hist = SN.write_historicals(wb["Historicals"], fin, 3, spread)
    names = hist["names"]

    def h(key, year=last):
        return names.get((key, year))
    eq_c = h("total_equity")
    if not eq_c:
        raise ValueError("total equity was not found on the balance sheet pages, so there is no book value to start from")
    R = aset.values()
    B.title(ins, "Inputs: assumptions (blue) and links to the history", 1)
    book = B.assumption_book(ins, 3)
    book.section("Units")
    book.add(f"Statement amounts to millions of {cur}", fin.scale / 1e6, "0.000000", "h_to_m", "Statement header",
             f"The statements are in {fin.unit_words or 'units'}; the valuation is in millions.")
    book.section("From the historical statements (links)")
    nci = h("nci")
    book.link(f"Book equity excluding minorities, FY{last} (millions)",
              f"=({eq_c}{'-' + nci if nci else ''})*h_to_m", "usd", "book_equity_0",
              f"Historicals, scanned page {fin.cell('total_equity', last).page}",
              "Shareholders' equity less non-controlling interests: the base the bank earns its return on.")
    ni_c = h("net_income")
    if ni_c:
        book.link(f"Net income, FY{last} (millions)", f"={ni_c}*h_to_m", "usd", "net_income_last", "Historicals")
        book.link("Return on book equity, last year", f"=net_income_last/book_equity_0", "pct", "roe_hist", "Historicals")
    sh = h("shares")
    mi = market
    if not sh and mi is not None and getattr(mi, "shares_m", None):
        book.add("Shares (millions)", mi.shares_m, "num", "diluted_shares", "Given by the user (shares_outstanding_m)")
    else:
        book.link("Shares (millions)", f"={sh}*{fin.share_scale}/1000000" if sh else "=1", "num", "diluted_shares",
                  "Historicals (weighted average shares)" if sh else "not read")

    def researched(key, label, name, fmt="pct", v=None):
        a = aset.get(key)
        if key in given:
            book.add(label, given[key], fmt, name, "Given by the user")
            return
        val = R.get(key) if v is None else v
        if val is None:
            book.add(label, 0.0, fmt, name, "missing", f"Not researched: {a.reason if a else 'no source'}. Give a value.")
            return
        book.add(label, round(val, 6), fmt, name, SN._research_source(a), SN._research_note(a, aset, key),
                 a.low if a else None, a.high if a else None)
    book.section("Cost of equity (researched: source and reasoning in each comment and on the Assumption research tab)")
    researched("risk_free", "Risk-free rate", "risk_free")
    researched("equity_risk_premium", "Mature market equity risk premium", "equity_risk_premium")
    researched("country_risk_premium", "Country risk premium", "country_risk_premium")
    researched("beta_levered", "Levered beta (industry)", "beta_levered", fmt="num")
    book.link("Cost of equity", "=risk_free+beta_levered*equity_risk_premium+country_risk_premium", "pct", "ke",
              "Computed", "CAPM with the country premium added (Damodaran): not scaled by beta.")
    book.section("Returns and payout")
    roe, po = R.get("return_on_equity") or [0.0], R.get("payout_ratio") or [0.0]
    researched("return_on_equity", "Return on equity, first forecast year", "roe_start", v=roe[0])
    researched("return_on_equity", "Return on equity, last forecast year (stable)", "roe_end", v=roe[-1])
    researched("payout_ratio", "Payout, first forecast year", "payout_start", v=po[0])
    researched("payout_ratio", "Payout, last forecast year (stable: 1 - g / stable ROE)", "payout_end", v=po[-1])
    researched("terminal_growth", "Terminal growth", "terminal_growth")
    n = len(roe)
    book.add("Forecast years", n, "int", "forecast_years", "convention")

    # ---- the valuation
    B.title(er, f"Excess return valuation ({cur} millions)", 1)
    cols = [chr(ord("B") + i) for i in range(n)]
    B.header(er, 3, ["Forecast year"] + [f"FY{last + i + 1}" for i in range(n)])
    rows = ["t", "bv_begin", "roe", "ni", "payout", "div", "bv_end", "charge", "excess", "df", "pv_excess", "pv_div"]
    labels = {"t": "Year", "bv_begin": "Book equity, beginning", "roe": "Return on equity", "ni": "Net income",
              "payout": "Payout", "div": "Dividends", "bv_end": "Book equity, end", "charge": "Equity charge (ke x book)",
              "excess": "Excess return (net income - equity charge)", "df": "Discount factor",
              "pv_excess": "Present value of the excess return", "pv_div": "Present value of dividends"}
    fmts = {"t": "int", "roe": "pct", "payout": "pct", "df": "0.0000"}
    R0 = 4
    at = {k: R0 + i for i, k in enumerate(rows)}
    for k in rows:
        er.cell(row=at[k], column=1, value=labels[k])
    for i, c in enumerate(cols):
        t = i + 1
        prev = cols[i - 1] if i else None
        f = {
            "t": f"={t}",
            "bv_begin": "=book_equity_0" if not prev else f"={prev}{at['bv_end']}",
            "roe": f"=roe_start+(roe_end-roe_start)*({c}{at['t']}-1)/MAX(1,forecast_years-1)",
            "ni": f"={c}{at['bv_begin']}*{c}{at['roe']}",
            "payout": f"=payout_start+(payout_end-payout_start)*({c}{at['t']}-1)/MAX(1,forecast_years-1)",
            "div": f"={c}{at['ni']}*{c}{at['payout']}",
            "bv_end": f"={c}{at['bv_begin']}+{c}{at['ni']}-{c}{at['div']}",
            "charge": f"={c}{at['bv_begin']}*ke",
            "excess": f"={c}{at['ni']}-{c}{at['charge']}",
            "df": f"=1/(1+ke)^{c}{at['t']}",
            "pv_excess": f"={c}{at['excess']}*{c}{at['df']}",
            "pv_div": f"={c}{at['div']}*{c}{at['df']}",
        }
        for k in rows:
            B.formula(er, f"{c}{at[k]}", f[k], fmts.get(k, "usd"))
    L = cols[-1]
    r = at["pv_div"] + 2
    B.section(er, r, "Value", n + 1)
    r += 1
    summary = [
        ("Book equity today", "=book_equity_0", "usd", "er_bv0"),
        ("Present value of excess returns, forecast years", f"=SUM(B{at['pv_excess']}:{L}{at['pv_excess']})", "usd",
         "er_pv_forecast"),
        ("Excess return in the first year after the forecast", f"=(roe_end-ke)*{L}{at['bv_end']}", "usd", "er_terminal_er"),
        ("Terminal value of excess returns (growing at terminal growth)", "=er_terminal_er/(ke-terminal_growth)", "usd",
         "er_tv"),
        ("Present value of the terminal value", f"=er_tv*{L}{at['df']}", "usd", "er_pv_tv"),
        ("Equity value", "=er_bv0+er_pv_forecast+er_pv_tv", "usd", "equity_value"),
        ("Value per share", "=equity_value/diluted_shares", "usd2", "value_per_share"),
        ("Equity value / book (x)", "=equity_value/book_equity_0", "x", "er_pb"),
        ("Justified price / book in the stable state, (ROE - g) / (ke - g) (x)",
         "=(roe_end-terminal_growth)/(ke-terminal_growth)", "x", "er_justified_pb"),
        ("Share of value from the terminal value", "=er_pv_tv/equity_value", "pct", "er_tv_share"),
    ]
    for lab, expr, fmt, name in summary:
        er.cell(row=r, column=1, value=lab)
        B.formula(er, f"B{r}", expr, fmt)
        B.define_name(wb, name, f"'Excess return'!$B${r}")
        r += 1
    r += 1
    B.section(er, r, "Cross-check: dividend discount value (must equal the excess return value)", n + 1)
    r += 1
    ddm = [
        ("Present value of dividends, forecast years", f"=SUM(B{at['pv_div']}:{L}{at['pv_div']})", "usd", "ddm_pv"),
        ("Terminal value of dividends, book x (ROE - g) / (ke - g)",
         f"={L}{at['bv_end']}*(roe_end-terminal_growth)/(ke-terminal_growth)", "usd", "ddm_tv"),
        ("Dividend discount value", f"=ddm_pv+ddm_tv*{L}{at['df']}", "usd", "ddm_value"),
    ]
    for lab, expr, fmt, name in ddm:
        er.cell(row=r, column=1, value=lab)
        B.formula(er, f"B{r}", expr, fmt)
        B.define_name(wb, name, f"'Excess return'!$B${r}")
        r += 1
    price = getattr(mi, "price", None) if mi is not None else None
    if price:
        r += 1
        er.cell(row=r, column=1, value=f"Market price ({mi.price_source or 'given'})")
        B.input_cell(er, f"B{r}", price, "usd2", name="market_price")
        r += 1
        er.cell(row=r, column=1, value="Upside to the value per share")
        B.formula(er, f"B{r}", "=value_per_share/market_price-1", "pct")
    B.widths(er, None, 14, 58)
    B.add_check(wb, "Excess return value equals the dividend discount value", "=equity_value-ddm_value",
                tol=0.5, sheet="Excess return")
    B.add_check(wb, "Cost of equity above terminal growth", "=IF(ke>terminal_growth,0,1)", sheet="Inputs")
    SN._balance_checks(wb, fin, hist)

    # ---- the same numbers in Python, for the reply and the audit trail
    bv0 = ((fin.value("total_equity", last) or 0) - (fin.value("nci", last) or 0)) * fin.scale / 1e6
    p = params_from(aset, bv0, given)
    val = value(p) if p is not None and p.ke > p.g else None
    if val:
        aset.checks["excess_return_vs_ddm"] = {"excess_return": val["equity_value_m"], "ddm": val["ddm_value_m"],
                                               "gap": abs(val["equity_value_m"] - val["ddm_value_m"])}
        aset.checks["tv_share"] = val["tv_share"]
    write_research_tab(wb, aset)
    SN.how_to_read(wb, fin)
    for ws in wb.worksheets:
        SN._in_currency(ws, fin.currency, labels=False)
    wb.save(str(out_path))
    shares = (fin.value("shares", last) or 0) * fin.share_scale / 1e6 if sh else (getattr(mi, "shares_m", None) or 0)
    text = _market_text(val, shares, price, cur)
    return {"path": str(out_path), "unsure": [c.__dict__ for c in fin.unsure_cells()], "note": fin.reply_note(),
            "names": {}, "historicals": hist, "notes": [], "market": {"text": text, "value": val},
            "value": dict(val or {}, per_share=(val["equity_value_m"] / shares) if val and shares else None),
            "assumptions": aset.to_dict(), "model": "excess_return"}


def _market_text(val, shares, price, cur) -> str:
    if not val:
        return "The value could not be computed: the cost of equity must be above terminal growth."
    s = (f"Equity value {val['equity_value_m']:,.0f} m {cur} ({val['price_to_book']:.2f}x book), from book value plus "
         f"returns above the cost of equity; the dividend discount value agrees.")
    if shares and price:
        ps = val["equity_value_m"] / shares
        s += f" Value per share {ps:,.2f} against a price of {price:,.2f} ({ps / price - 1:+.0%})."
    elif not price:
        s += " Give the share price to compare."
    return s
