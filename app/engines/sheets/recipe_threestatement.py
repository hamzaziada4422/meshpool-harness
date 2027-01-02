"""A three-statement model built in code from a company's own filings (audit M48). No model call.

    res = build("Autodesk", "ADSK", "/path/model.xlsx")  ->  {"path", "notes", "checks_ok"} or {"question": "..."}

The workbook has Historicals (the filed statements, every figure sourced), Inputs (base / bull / bear drivers anchored on
the company's own ratios, each with its source and why), Model (income statement, balance sheet and cash flow linked, with
working capital, PP&E, debt and equity schedules) and Checks (balance sheet balances, cash ties, net income ties). The
opening balance sheet is the filed one. Every driver that the filings cannot give is a labelled assumption.
"""
from __future__ import annotations

import re
from pathlib import Path

from engines.sheets import given as G

_TRIGGER = re.compile(r"(?i)\b(three|3)[- ]statement|integrated (financial )?model|income statement,? balance sheet")
_NOT = re.compile(r"(?i)\blbo\b|take[- ]private|merger|accretion|capital allocation")


def applies(task: str) -> bool:
    t = task or ""
    return bool(_TRIGGER.search(t)) and not _NOT.search(t)


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


_DCF = re.compile(r"(?i)\bdcf\b|discounted cash|intrinsic value|value per share|valuation")


def wants_dcf(task: str) -> bool:
    """The request also asks for a valuation: the DCF reads its free cash flow from the statements."""
    return bool(_DCF.search(task or ""))


class Ask(Exception):
    """One short question for the person (a company the filings cannot give, a driver the model left out)."""


DCF_READS = G.names("industry", terminal_growth=G.ITEM, exit_multiple=G.ITEM)


def check_picks(picks: dict, rf: float) -> dict:
    """The two judgement drivers of the DCF (terminal growth, exit multiple), each with a source and why, checked for
    range. Everything else in the valuation is read from a dated market source or the filing."""
    out = {}
    for key, lo, hi in (("terminal_growth", 0.0, 0.045), ("exit_multiple", 3.0, 40.0)):
        it = (picks or {}).get(key)
        it = it if isinstance(it, dict) else {"value": it}
        try:
            v = float(str(it.get("value")).replace("%", "").replace("x", "").strip())
        except (TypeError, ValueError):
            raise Ask(f"What {key.replace('_', ' ')} should the valuation use, and from what source?") from None
        if key == "terminal_growth" and v > 0.5:
            v /= 100.0                                   # 2.5 meant 2.5%
        if not lo <= v <= hi or (key == "terminal_growth" and v >= rf):
            raise Ask(f"The {key.replace('_', ' ')} of {v:g} is outside a sensible range. What value should the valuation use?")
        out[key] = {"value": v, "source": str(it.get("source") or "assumption"), "rationale": str(it.get("rationale") or "")}
    return out


def build(company: str, ticker: str, out_path: str, years: int = 5, cache_dir=None,
          dcf: dict | None = None, financials=None, left: list | None = None) -> dict:
    """dcf: None for the statements alone; {"industry": <Damodaran industry name>, "terminal_growth": {...},
    "exit_multiple": {...}} adds a DCF tab that reads its free cash flow from the statements (builder.dcf_from_statements).
    The risk-free rate, equity risk premium, beta and debt weight come from dated market sources, never from the model.
    financials: statements read from a file the user attached (engines/sheets/scanned.py Financials): built from them,
    not from the SEC, so a 20-F, IFRS or non-US company is not a dead end. cache_dir: where the SEC filings are kept
    (a folder or several), so a revision or a resumed build does not download them again. left: open points the caller
    found already; they stand on the Cover with the lines of dcf that nothing reads (given.py)."""
    from . import builder as B
    from . import qa
    from . import sec_financials as SF
    from . import spreading as S
    if financials is not None:
        try:
            sp = S.spread_from_financials(financials, company or ticker)
        except ValueError as e:
            return {"question": f"I could not read statements with years from {Path(str(financials.path)).name} ({e}). "
                                "Attach the annual report's financial statements as a PDF or Excel file."}
    else:
        sp, question = SF.sec_spread(company, ticker, cache_dir)
        if sp is None:                                  # not an SEC filer: another builder reads it
            return {"question": question, "not_sec": True}
    last = sp.years[-1]
    try:
        S.opening_balances(sp, last)
    except ValueError as e:
        return {"question": f"The {company} filing leaves a balance sheet line empty ({str(e).split(';')[-1].strip()}). "
                            "What are its figures for that line, in USD millions?"}
    hm = S.history_metrics(sp)
    h = hm[last]
    v = lambda k, y=last: sp.value(k, y)  # noqa: E731
    rev, cogs, opinc, da = v("revenue"), v("cogs"), v("operating_income"), v("da")
    if None in (rev, cogs, opinc) or not rev:
        return {"question": f"The {company} filing does not give revenue, cost of revenue and operating income in a form I "
                            "can read. What were they for the last fiscal year, in USD millions?"}
    fy = int(re.sub(r"\D", "", sp.ends[last])[:4])
    labels = [fy + i for i in range(1, years + 1)]
    gp = rev + cogs                                     # costs are negative in the spread
    opex_ex_da = max(0.0, gp - opinc - abs(da or 0.0))
    growth_hist = [hm[y]["revenue_growth"] for y in sp.years if hm[y]["revenue_growth"] is not None]
    g0 = _clamp(growth_hist[-1] if growth_hist else 0.04, -0.05, 0.15)
    debt = v("total_debt") or 0.0
    intexp = abs(v("interest_expense") or 0.0)
    term_rate = _clamp(intexp / debt, 0.02, 0.12) if debt and intexp else 0.05
    cash0 = v("cash") or 0.0
    ppe0 = v("ppe") or 0.0
    capex_pct = h["capex_pct"] if h["capex_pct"] is not None else 0.04
    tax = _clamp(h["tax_rate"], 0.0, 0.35) if h["tax_rate"] is not None else 0.21
    da_pct = (abs(da) / ppe0) if da and ppe0 else 0.1
    life_existing = _clamp(1 / da_pct, 2, 15) if da_pct else 6.0
    payout = _clamp(h["payout"] or 0.0, 0.0, 0.9)
    middle = ("Historicals", "Inputs", "Model") + (("DCF", "Outputs") if dcf else ())  # Alerts added by builder.alerts
    wb = B.banker_workbook(sp.entity or company, "Three-statement model: income statement, balance sheet and cash flow, linked"
                           + (" and valued by DCF" if dcf else ""), "meshpool", "", middle=middle)
    S.write_spread(wb["Historicals"], 4, sp)
    I = wb["Inputs"]
    B.title(I, "Inputs")
    sb = B.scenario_book(I, 3)
    sb.section("Opening balance sheet (the filed balance sheet, linked to Historicals)")
    S.link_opening_balances(sb, sp)
    sb.section("Operating drivers")
    src_h = f"Historicals, {last}"
    sb.add("Revenue, last actual ($m)", rev, fmt="usd", name="rev_start", source=src_h, rationale="Last reported fiscal year")
    sb.add("Revenue growth (%)", round(g0, 4), round(g0 + 0.03, 4), round(g0 - 0.04, 4), "pct", "rev_growth",
           f"Last year's reported growth {g0:.1%} ({src_h})", "Base holds last year's growth; bull adds 3 points, bear takes off 4 (assumption)")
    sb.add("Gross margin (%)", round(gp / rev, 4), round(gp / rev + 0.01, 4), round(gp / rev - 0.02, 4), "pct", "gm",
           src_h, "Base is last year's margin; bull +1 point, bear -2 points (assumption)")
    sb.add("Operating expenses excluding D&A (% of revenue)", round(opex_ex_da / rev, 4), None, None, "pct", "opex_pct",
           f"{src_h}: gross profit less operating income less D&A, over revenue",
           "Held at last year's ratio so EBIT starts where the filing's operating income is")
    sb.add("Tax rate (%)", round(tax, 4), None, None, "pct", "tax_rate", f"{src_h}: income tax over pre-tax income",
           "Effective rate held; capped at 35%")
    sb.section("Balance sheet drivers")
    for k, lab, val, why in (("dso", "Receivable days", h["dso_days"], "year-end receivables over revenue x 365"),
                             ("dio", "Inventory days", h["dio_days"], "year-end inventory over cost of revenue x 365"),
                             ("dpo", "Payable days", h["dpo_days"], "year-end payables over cost of revenue x 365")):
        sb.add(lab, round(val or 0.0, 2), None, None, "num", k, f"{src_h}: {why}", "Held at last year's level")
    sb.add("Capex (% of revenue)", round(capex_pct, 4), None, None, "pct", "capex_pct", f"{src_h}: purchases of PP&E over revenue",
           "Held at last year's level")
    sb.add("Useful life of new assets (years)", round(life_existing, 1), None, None, "num", "useful_life_new",
           f"{src_h}: PP&E over D&A", "Assumption: new assets last as long as the filed base implies")
    sb.add("Remaining life of opening PP&E (years)", round(life_existing, 1), None, None, "num", "remaining_life_existing",
           f"{src_h}: PP&E over D&A", "Assumption: same ratio")
    sb.section("Financing")
    sb.add("Interest rate on term debt (%)", round(term_rate, 4), None, None, "pct", "term_rate",
           f"{src_h}: interest expense over debt" if intexp and debt else "Assumption: no interest line in the filing",
           "Held")
    sb.add("Interest rate on revolver (%)", round(term_rate + 0.01, 4), None, None, "pct", "revolver_rate",
           "Assumption: one point above term debt", "Revolver is only drawn to keep the cash floor")
    sb.add("Interest rate on cash (%)", 0.03, None, None, "pct", "cash_rate",
           "Assumption: short-term deposit rate; replace with the current rate", "Not in the filing")
    sb.add("Minimum cash ($m)", round(cash0 * 0.5, 1), None, None, "usd", "min_cash",
           f"Assumption: half of {last} cash ({src_h})", "A floor the company keeps; replace with a stated policy")
    sb.add("Revolver capacity ($m)", round(rev * 0.1, 1), None, None, "usd", "revolver_capacity",
           "Assumption: 10% of last revenue", "Not in the filing; replace with the credit facility size")
    sb.add("Term debt drawn per year ($m)", 0.0, None, None, "usd", "term_draw", "Assumption: no new borrowing", "")
    sb.add("Term debt repaid per year ($m)", round(debt * 0.1, 1), None, None, "usd", "term_amort",
           "Assumption: 10% of opening debt a year", "Replace with the maturity schedule")
    sb.add("Dividend payout (% of net income)", round(payout, 4), None, None, "pct", "payout_ratio",
           f"{src_h}: dividends over net income" if h["payout"] is not None else "Assumption: none paid in the filing", "Held")
    sb.add("Share buybacks per year ($m)", 0.0, None, None, "usd", "buyback", "Assumption: none", "Add the programme if any")
    if dcf:
        from . import market as MK
        if not str(dcf.get("industry") or "").strip():       # no industry, no beta: the valuation cannot be written
            return {"question": f"Which industry in Damodaran's US table is {company or 'the company'} in? The valuation "
                                "takes its beta from it."}
        try:
            mk = MK.add_wacc_inputs(sb, industry=str(dcf.get("industry") or ""))
        except (KeyError, ValueError, OSError) as e:
            return {"question": f"I could not read the market inputs for the valuation ({type(e).__name__}: {e}). "
                                "Which Damodaran industry is this company in, and is the internet on?"}
        rf = mk["risk_free"]["value"]
        try:
            picks = check_picks(dcf, rf)
        except Ask as a:
            return {"question": str(a)}
        bm = mk["beta_unlevered"]
        de = bm["de"]
        sb.section("Valuation")
        sb.add("Pre-tax cost of debt (%)", round(max(term_rate, rf + 0.01), 4), None, None, "pct", "cost_of_debt",
               f"{src_h}: interest expense over debt, never below the risk-free rate plus one point"
               if intexp and debt else "Assumption: risk-free rate plus one point (no interest line in the filing)",
               "Held")
        sb.add("Debt weight in the capital structure (%)", round(de / (1 + de), 4), None, None, "pct", "debt_weight",
               bm["source"], f"Industry debt to equity {de:.0%} turned into a weight; replace with the company's own target")
        sb.add("Terminal growth (%)", round(picks["terminal_growth"]["value"], 4), None, None, "pct", "terminal_growth",
               picks["terminal_growth"]["source"], picks["terminal_growth"]["rationale"])
        sb.add("Exit multiple, EV / EBITDA (x)", round(picks["exit_multiple"]["value"], 2), None, None, "num", "exit_multiple",
               picks["exit_multiple"]["source"], picks["exit_multiple"]["rationale"])
        sb.add("Mid-year discounting (1 = on)", 1, None, None, "int", "mid_year", "Convention: cash arrives through the year",
               "Standard for a going concern")
        sh = v("diluted_shares")
        if not sh:
            return {"question": f"The {company} filing does not give diluted shares. How many diluted shares does it have, in millions?"}
        sb.add("Diluted shares (m)", round(sh, 3), None, None, "num", "diluted_shares", f"{src_h}: diluted weighted average shares",
               "Latest filed count")
        sb.add("WACC grid step", 0.005, None, None, "pct", "wacc_step", "Convention: half a point either side", "")
        sb.add("Growth grid step", 0.005, None, None, "pct", "g_step", "Convention: half a point either side", "")
    segs = [{"name": "Total", "drivers": [{"key": "rev", "label": "Revenue ($m)", "start": "rev_start",
                                           "growth": "rev_growth", "fmt": "usd"}], "revenue": "{rev}", "gross_margin": "gm"}]
    opex = [{"key": "opex", "label": "Operating expenses excluding D&A ($m, negative)", "pct": "opex_pct"}]
    margs = dict(years=labels, segments=segs, opex=opex, last_actual=f"{fy}A")
    m = B.three_statement(wb["Model"], 3, title_text=f"{sp.entity or company}: three-statement model", **margs)
    if dcf:
        B.title(wb["DCF"], f"{sp.entity or company}: DCF from the statements")
        d = B.dcf_from_statements(wb["DCF"], 3, m)
        B.alerts(wb, m, d)                              # banker sanity tests: growth fade, capex vs depreciation, TV share
        B.title(wb["Outputs"], "Outputs: value in each case")
        B.scenario_summary(wb["Outputs"], 3, margs)     # pinned base, bull and bear copies of the model and DCF
    points = list(dict.fromkeys(list(left or []) + G.not_used(dcf or {}, DCF_READS, {}, {})))
    G.tell(wb, points)
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(p))
    notes = [f"Opening balance sheet is the filed {last} one; revenue growth, margins, working-capital days, capex and tax "
             "start from the company's own ratios. Financing terms (cash rate, minimum cash, revolver, repayment) are "
             "labelled assumptions on the Inputs tab to replace.", *G.told(points)]
    if sp.origin:
        notes.insert(0, f"Built from the statements in {sp.origin} (the attached file), not from SEC filings; each "
                        "historical figure names its page.")
        if (sp.currency or "USD").upper() != "USD":
            notes.append(f"Amounts are in {sp.currency} millions as in the statements; the labels' \"$m\" means "
                         f"{sp.currency} m." + (" The cost of capital uses US market inputs (Treasury yield, Damodaran "
                                               "US industry beta): replace them with the home market's." if dcf else ""))
    checks_ok = None
    try:
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            from openpyxl import load_workbook
            rc = load_workbook(qa.recalc(str(p), d), data_only=True)
            checks_ok = rc["Checks"]["F3"].value == "OK"
    except Exception:  # noqa: BLE001 - no LibreOffice: the checks are live formulas and run when the file opens
        checks_ok = None
    return {"path": str(p), "notes": notes, "checks_ok": checks_ok, "open_points": points}
