"""The release gate: economic checks a DCF must pass before it can be called finished. Computed in Python from the
model's own inputs (market_check.Params, the same formulas as the sheet), never from what a model says about itself,
so it cannot be talked past. A BLOCK stops "All checks OK" on the Checks tab and the reply says the model is not ready;
a REVIEW is shown with its reason. The thresholds live here, in one place, and the tests hold them.

    g = evaluate(params, aset, fin, extras)     # {"passed", "score", "block": [...], "review": [...], "metrics": {...}}

What it checks, and why a valuation partner would:
  inputs        every assumption the path needs has a value (no placeholder ships)
  bridge        debt and the share count were read (or given); "not read" is not zero
  ev_vs_cash    the operating business is worth more than nothing (EV above zero, and not below cash with debt)
  terminal_fcf  the terminal year makes money
  exit_multiple the Gordon terminal value implies an EV/EBITDA a buyer would recognise
  methods       the Gordon and exit-multiple values agree within a band
  ronic         growth is paid for: terminal reinvestment implies a return on new capital between the cost of capital
                and three times it (Damodaran: in stable growth, excess returns fade toward zero)
  tv_share      the terminal value share of EV is in a sensible band
  rate          the risk-free rate is today's local rate, not the long-run fallback
  review        the reference reviewer, when it ran, scored the model at least PASS
"""
from __future__ import annotations

import copy

import math

EXIT_MULTIPLE = (2.0, 25.0)      # EV / EBITDA the Gordon terminal value may imply (outside: block)
EXIT_REVIEW = (3.0, 20.0)        # ... and the narrower band a reviewer expects (outside: review)
METHODS_REVIEW, METHODS_BLOCK = 0.20, 0.40    # Gordon vs exit-multiple value per share, relative gap
METHODS_HARD = 0.30              # ... and from here a block when the multiple is outside the sector band too, unless argued


def sector_band(sector) -> tuple:
    """(low, high, what) the terminal value's EV / EBITDA is held to: half to one and a half times the sector's (the
    market check's band), never under the usual floor; the usual band when there is no sector multiple."""
    if sector:
        return max(EXIT_REVIEW[0], 0.5 * sector), 1.5 * sector, f"half to one and a half times the sector's {sector:.1f}x"
    return EXIT_REVIEW[0], EXIT_REVIEW[1], "the usual band"
RONIC = (1.0, 3.0)               # terminal return on new capital, as a multiple of WACC
TV_SHARE = (0.35, 0.85)
REVIEW_PASS = 7


def _year_n(p) -> dict:
    from engines.sheets import market_check as MC
    n = p.n
    r, r0 = MC._rev(p, p.g, n), MC._rev(p, p.g, n - 1)
    m, cx = p.m + p.dm, p.capex + p.dcx
    ebitda = r * m
    nopat = (ebitda - r * p.da) * (1 - p.tax)
    reinv = r * cx - r * p.da + MC._lvl(p, n) * r * p.gt / (1 + p.gt)   # working capital tied up at terminal growth
    return {"revenue": r, "ebitda": ebitda, "nopat": nopat, "reinvestment": reinv, "fcf": MC.terminal_fcf(p)}


def evaluate(p, aset=None, fin=None, extras: dict | None = None) -> dict:
    """extras: {"bridge_unread": [labels], "shares_given": bool, "exit_multiple": x, "per_share_exit": v,
    "per_share": v, "review_score": s, "missing": [keys]}."""
    from engines.sheets import market_check as MC
    ex = dict(extras or {})
    block, review, m = [], [], {}

    def B(code, msg):
        block.append({"code": code, "message": msg})

    def R(code, msg):
        review.append({"code": code, "message": msg})

    if ex.get("missing"):
        B("inputs", "No researched value for " + ", ".join(ex["missing"]) + "; a placeholder would ship.")
    for q in ex.get("questions") or []:
        R("question", f"Estimated until answered: {q['ask']} (used {q['used']}).")
    conf = set(ex.get("confirmed") or [])
    for k, b in (ex.get("by_model") or {}).items():   # what the model found or judged: on the record, to confirm
        if k in conf:
            R("confirmed", f"{k.replace('_', ' ')}: the model's answer, confirmed by the user.")
        elif b.get("how") == "judgement":
            R("model_judgement", f"The model judged {k.replace('_', ' ')}: {b.get('why', '')} Confirm it.")
        else:
            R("model_found", f"The model found {k.replace('_', ' ')} at {b.get('source', '')}: \"{b.get('quote', '')}\".")
    if ex.get("nwc_far"):
        R("nwc_answer_far", "The long-run working capital given is outside 0.6 to 1.0 times the company's history: "
                            "say what will free that much capital.")
    mg = ex.get("market_gap")
    ps0 = ex.get("per_share")
    if (ps0 is not None and ps0 <= 0) or (mg is not None and abs(mg) > MARKET_EXTREME):
        B("market_extreme", "The value per share is " + (f"{ps0:,.2f}" if ps0 is not None else "n/a") +
                            (f", {mg:+.0%} from the market price" if mg is not None else "") +
                            ": an input is almost certainly wrong (units, sign, a claim counted twice). No reason "
                            "clears this; correct the input.")
    if mg is not None and abs(mg) > MARKET_GAP:
        if ex.get("reasons_market"):
            R("market_gap_reasoned", f"The value is {mg:+.0%} from the market price; the reason given: {ex['reasons_market']}")
        elif "market_gap" not in conf:
            R("market_gap", f"The value is {mg:+.0%} from the market price: say what the market sees that the model "
                            "does not, or why it is wrong.")
    for lab in ex.get("estimated_zero") or []:
        R("estimated_zero", f"{lab} was not in the statements read and went in as zero until answered.")
    for lab in ex.get("bridge_unread") or []:
        B("bridge", f"{lab} was not read from the statements, so it went in as zero. Read it or give it before the "
                    "value per share can be trusted.")
    w = p.wacc_t                                   # the terminal year is judged at the rate it is capitalised at
    if not (w > p.gt):
        B("wacc_vs_g", f"The terminal WACC {w:.1%} is not above terminal growth {p.gt:.1%}.")
        return _out(block, review, m)
    y = _year_n(p)
    ev = MC.ev_of(p)
    m.update(wacc=p.wacc, wacc_terminal=w, ev=ev, terminal_fcf=y["fcf"], terminal_ebitda=y["ebitda"])
    if not math.isfinite(ev) or ev <= 0:
        B("ev_vs_cash", f"Enterprise value is {ev:,.0f}: the operating business is worth nothing on these inputs.")
    elif p.debt > 0 and ev < p.cash:
        R("ev_vs_cash", f"Enterprise value ({ev:,.0f}) is below cash ({p.cash:,.0f}): the operations are valued at "
                        "less than the cash they hold. Check the terminal year and the cash that is truly excess.")
    tfcf = y["nopat"] * (1 - p.gt / (w + p.rs)) if p.rs is not None and w + p.rs > 0 else y["fcf"]
    m["terminal_fcf"] = tfcf
    if tfcf <= 0:
        B("terminal_fcf", f"The terminal year's free cash flow is {tfcf:,.0f}: a going concern that never makes "
                          "cash. Normalise capex, working capital and the margin in the last year.")
    mult = MC.implied_exit_multiple(p)
    m["implied_exit_multiple"] = mult
    band = sector_band(ex.get("sector_multiple"))
    if mult is not None and not (EXIT_MULTIPLE[0] <= mult <= EXIT_MULTIPLE[1]):
        B("exit_multiple", f"The terminal value implies {mult:.1f}x EBITDA, outside {EXIT_MULTIPLE[0]:g}x to "
                           f"{EXIT_MULTIPLE[1]:g}x; no buyer would pay that for a steady-state business.")
    elif mult is not None and not (band[0] <= mult <= band[1]):
        if "exit_multiple" not in (ex.get("confirmed") or []):
            R("exit_multiple_open", "Not yet confirmed: the terminal value's multiple is outside the sector band.")
        R("exit_multiple", f"The terminal value implies {mult:.1f}x EBITDA, outside {band[0]:.1f}x to {band[1]:.1f}x "
                           f"({band[2]}): say why (a high discount rate, a mature or a scarce business).")
    ps, px = ex.get("per_share"), ex.get("per_share_exit")
    if ps and px and ps > 0 and px > 0:
        gap = abs(ps / px - 1)
        m["methods_gap"] = gap
        msg = (f"The Gordon value ({ps:,.2f} a share) and the exit-multiple value ({px:,.2f}) differ by {gap:.0%}.")
        outside = mult is not None and not (band[0] <= mult <= band[1])
        reason = (ex.get("reasons") or {}).get("methods")
        if gap > METHODS_BLOCK:
            B("methods", msg + " One of the terminal assumptions is wrong.")
        elif gap > METHODS_HARD and outside and not reason:
            B("methods", msg + f" The terminal value's {mult:.1f}x EBITDA is also outside the sector's band: answer "
                               "why the value should stand, or change the terminal assumptions.")
        elif gap > METHODS_HARD and outside:     # a reason is recorded; it cannot by itself make the model ready
            R("methods_reasoned", msg + f" The reason given: {reason} Close the gap before calling the model ready.")
        elif gap > METHODS_REVIEW:
            R("methods", msg + " Argue which one is right.")
    if p.rs is not None:                           # value-driver terminal value: the return on new capital is an input
        ron = w + p.rs
        m.update(ronic=ron, reinvestment_rate=p.gt / ron if ron > 0 else None)
        if y["nopat"] > 0 and ron > 0:             # the perpetuity must reinvest what the last forecast year does
            gap = y["reinvestment"] / y["nopat"] - p.gt / ron
            m["reinvestment_gap"] = gap
            if abs(gap) > 0.10:
                B("reinvestment", f"The last forecast year reinvests {y['reinvestment'] / y['nopat']:.0%} of NOPAT "
                                  f"but the terminal value assumes {p.gt / ron:.0%} (g / RONIC): the forecast and the "
                                  "perpetuity describe different businesses. Fade working capital or capex so they "
                                  "agree, or derive the return on new capital from the last year.")
        if p.rs < -1e-9:
            B("ronic", f"The return on new capital in perpetuity ({ron:.1%}) is below the {w:.1%} terminal WACC: "
                       "growth destroys value forever. Set it at least at the cost of capital.")
        elif ron > RONIC[1] * w:
            R("ronic", f"The return on new capital in perpetuity ({ron:.1%}) is over {RONIC[1]:g}x the terminal WACC: "
                       "an advantage that lasts forever needs a reason.")
    elif p.gt > 0 and y["nopat"] > 0 and (fn := MC._fcf(p, p.g, p.m, p.n)) is not None and \
            abs((fn - y["fcf"]) / y["nopat"]) > 0.10:   # the last year is not the business the perpetuity continues
        m["reinvestment_gap"] = (fn - y["fcf"]) / y["nopat"]
        B("reinvestment", f"The last forecast year's free cash flow ({fn:,.0f}) and the perpetuity's ({y['fcf']:,.0f}) "
                          f"differ by {abs(fn - y['fcf']) / y['nopat']:.0%} of NOPAT: the last year is not a steady state "
                          "(growth or working capital still moving). Let growth and working capital settle by then.")
    if p.rs is None and p.gt > 0 and y["nopat"] > 0:
        rate = y["reinvestment"] / y["nopat"]
        m["reinvestment_rate"] = rate
        if rate <= 0:
            B("ronic", f"Terminal growth of {p.gt:.1%} with no net reinvestment: growth for free.")
        else:
            ronic = p.gt / rate
            m["ronic"] = ronic
            lvl = p.nwc_end if p.nwc_end is not None else p.nwc
            wc_take = lvl * p.gt / (1 + p.gt) * y["revenue"] / y["nopat"]    # working capital's share of NOPAT
            acc = "ronic" in (ex.get("accepted") or [])
            if ronic < RONIC[0] * w * 0.999:
                msg = (f"In perpetuity new capital earns {ronic:.1%} against the {w:.1%} terminal WACC: reinvestment takes "
                       f"{rate:.0%} of terminal NOPAT, working capital ({lvl:.0%} of revenue) {wc_take:.0%} of it and "
                       f"net capex {rate - wc_take:.0%}, so on these inputs growth destroys value. The levers: the "
                       "margin, the capital each unit of revenue needs, terminal growth.")
                if acc:
                    R("ronic", msg + " Accepted by the user.")
                elif ex.get("nwc_answered"):
                    R("ronic_open", "The long-run working capital was given and growth still earns below its cost of "
                                    "capital: accept it (accept=[\"ronic\"]) or change the inputs.")
                    R("ronic", msg)
                else:
                    B("ronic", msg + " Answer the question on the long-run working capital level, or accept it.")
                q_ = copy.copy(p)
                q_.rs = 0.0                    # growth adds nothing: the terminal value is NOPAT / WACC
                try:
                    alt = MC.price_of(q_) if p.shares else None
                except Exception:  # noqa: BLE001
                    alt = None
                ss_ = (aset.checks.get("steady_state") if aset is not None and isinstance(getattr(aset, "checks", None), dict)
                       else None) or {}
                if alt is not None and (ss_.get("at_floor") or rate > p.gt / w + 0.10):
                    m["per_share_ronic_wacc_inconsistent"] = alt
                    R("ronic_alternative", f"A terminal value with growth adding no value (NOPAT / WACC, {alt:,.2f} a "
                                           f"share) is not an answer here: it reinvests {p.gt / w:.0%} of NOPAT where "
                                           f"the fixed capital and working capital growth needs take {rate:.0%}. Lower "
                                           "the capital each unit of revenue needs, or terminal growth, to use it.")
                elif alt is not None:
                    m["per_share_ronic_wacc"] = alt
                    R("ronic_alternative", f"With growth adding no value (return on new capital equal to the WACC, "
                                           f"terminal value NOPAT / WACC) the value is {alt:,.2f} a share: the standard "
                                           "answer when the perpetuity destroys value.")
            elif ronic > RONIC[1] * w:
                R("ronic", f"The terminal year implies a {ronic:.1%} return on new capital, over {RONIC[1]:g}x the WACC: "
                           "too little is reinvested for the growth assumed.")
    tv = MC.tv_share_of(p)
    m["tv_share"] = tv
    if not (TV_SHARE[0] <= tv <= TV_SHARE[1]):
        R("tv_share", f"The terminal value is {tv:.0%} of EV, outside {TV_SHARE[0]:.0%} to {TV_SHARE[1]:.0%}.")
    if aset is not None and aset.get("risk_free") is not None:
        rf = aset["risk_free"]
        if rf.method == "inflation_differential":
            R("rate", "Today's local government yield could not be read; the risk-free rate is the long-run fallback.")
        elif rf.method == "policy_rate_less_default_spread":
            R("rate", "Today's local government yield could not be read; the central bank's policy rate stands in.")
    if aset is not None:
        crp = aset.get("country_risk_premium")
        if crp is not None and any(f.code == "crp_exposure" for f in crp.flags):
            R("crp_exposure", "The whole home-country premium is applied because no revenue split was found; an "
                              "exporter's premium weighted by where it sells is lower.")
        rf = aset.get("risk_free")
        if rf is not None and any(f.code == "short_tenor" for f in rf.flags):
            R("short_tenor", "The local rate is from a bond shorter than ten years; long cash flows want a 10-year or "
                             "longer yield (give it to replace the rate).")
        if rf is not None and p.dwt <= 1e-9 and any(f.code == "rate_inflation_gap" for f in rf.flags):
            R("inflation_basis", "The discount rate carries today's inflation while terminal growth uses long-run "
                                 "inflation, so the terminal value is discounted at today's rate in perpetuity.")
    ss = (aset.checks.get("steady_state") if aset is not None and isinstance(getattr(aset, "checks", None), dict) else None) or {}
    if ss.get("changed") and ss.get("was") is not None and y["nopat"] > 0 and p.gt > 0:
        before = y["reinvestment"] + y["revenue"] * (ss["was"] - ss["capex_end"])   # what the forecast had reinvested
        if before > 0:
            rb = p.gt / (before / y["nopat"])
            m["ronic_before_solve"] = rb
            if rb < w * 0.98 or rb > RONIC[1] * w:
                if "capex_solve" not in conf and abs(ss.get("capex_end", 0) - ss.get("was", 0)) > 0.015:
                    R("ronic_before_solve_open", "Not yet confirmed: the researched forecast and the perpetuity disagreed.")
                R("ronic_before_solve", f"Before the steady-state solve the last year reinvested {before / y['nopat']:.0%} "
                                        f"of NOPAT, a {rb:.1%} return on new capital against the {w:.1%} terminal WACC: "
                                        "the researched forecast and the perpetuity disagreed, and capex was moved to "
                                        "close it.")
    if ss.get("changed") and abs(ss.get("capex_end", 0) - ss.get("was", 0)) > 0.015 and "capex_solve" not in conf:
        R("capex_solve_open", "Not yet confirmed by the user.")
    if ss.get("changed") and abs(ss.get("capex_end", 0) - ss.get("was", 0)) > 0.015:
        R("capex_solve", f"Last-year capex was set to {ss['capex_end']:.1%} of revenue (from {ss['was']:.1%}): " + (
            "its floor, D&A plus the fixed capital growth needs, so returns on new capital stay below the cost of "
            "capital" if ss.get("at_floor") else
            "the terminal year reinvests what its growth needs at the cost of capital") + ": say whether the business "
                         "can run on that.")
    if p.tax0 is not None and "tax_ramp" not in conf:
        R("tax_ramp_open", f"The tax rate rises from {p.tax0:.1%} (effective) to {p.tax:.1%} (marginal) over the forecast: "
                           "the incentive behind the low rate is assumed to end. Confirm it, or say until when it lasts.")
    pi1 = ex.get("implied_inflation")
    if pi1 is not None and p.dwt > 1e-9 and p.g < pi1 - 0.005:
        R("inflation_basis_open", f"Year 1 revenue growth ({p.g:.1%}) is below the inflation today's rate prices in "
                                  f"({pi1:.1%}): the cash flows and the rate carry different inflation.")
    base, eff = ex.get("per_share_base"), ex.get("plug_effects") or {}
    for k, v in eff.items():
        if base and v is not None and base > v and (v <= 0 or base / v - 1 > PLUG_LIMIT) and k not in (ex.get("supplied") or []):
            R("plug_open", f"{k.replace('_', ' ')} lifts the value from {v:,.2f} to {base:,.2f} a share and was "
                           "solved, not given: give the input itself (for the capex solve, capex_end as a share of "
                           "revenue) to make it final.")
        if base and v is not None:
            R("plug_effect", f"{k.replace('_', ' ')} moves the value from {v:,.2f} to {base:,.2f} a share ("
                             + (f"{base / v - 1:+.0%}" if v > 0 else f"{base - v:+,.2f} a share") + ").")
    step = p.wacc - p.wacc_t
    m["rate_step"] = step
    if step > RATE_STEP_BLOCK:
        B("rate_step_far", f"The discount rate falls {step:.1%} (from {p.wacc:.1%} to {p.wacc_t:.1%}) within the forecast "
                           "years: no yield curve supports a fall that large, so the local yield or long-run inflation "
                           "is wrong. Check the yield given, or lengthen the forecast so the rate falls over more years.")
    if step > RATE_STEP_REVIEW:
        if step > RATE_STEP_DRAFT and "rate_step" not in conf:
            R("rate_step_open", f"Not yet confirmed: the discount rate falls {step:.1%} from today's to the terminal one.")
        R("rate_step", f"The discount rate falls from {p.wacc:.1%} today to {p.wacc_t:.1%} in perpetuity ({step:.1%}) "
                       "within the forecast years, on long-run inflation (IMF): check that the local yield curve "
                       "supports that fall.")
    cm = ex.get("country_mismatch")
    if cm:
        B("country_currency", f"The country given ({cm[0]}) does not use the reporting currency ({cm[1]}, {cm[2]}'s): "
                              "the default spread, the country premium and the tax would come from one country and the "
                              "cash flows from another. Give the country whose currency the statements are in.")
    for it in ex.get("unverified") or []:
        k_, v_ = it[0], it[1]
        dr, lim = (it[2] if len(it) > 2 else ("up", 0.5))
        what = (f"lifts the value from {v_:,.2f} a share (the researched value, held under any missing-line "
                f"estimates) by more than {lim:.0%}" if dr == "up" else
                f"cuts the value from {v_:,.2f} a share (the researched value, or its floor under any missing-line "
                f"estimates) by more than {lim:.0%}" if dr == "down" else
                "lifts the value above zero from a researched value at or below it")
        R("lever_unverified", f"{k_.replace('_', ' ')} {what} (on its own or with the other answers) on a ground the "
                              "statements cannot show: a draft until a ground the model can check holds (a margin held "
                              "for two years, fixed assets or working capital falling for three, years of real "
                              "decline) or the figure is checked.")
    lc = ex.get("levers_close_gap")
    if lc and ex.get("levers_close_gap_open"):
        R("levers_close_gap_open", "Answers the statements cannot show closed most of the gap to the market price: "
                                   "a draft until they are backed.")
    if lc:
        R("levers_close_gap", f"The long-run answers move the value from {lc[0]:,.2f} to {lc[1]:,.2f} a share, closing "
                              f"more than half the gap to the market price ({lc[2]:,.2f}): check the model is not being "
                              "walked to the price.")
    if ex.get("given_keys"):
        R("inputs_given", "Inputs typed in place of the research (" + ", ".join(ex["given_keys"]) + ") are not measured "
                          "against it: a draft for a person to check.")
    if ex.get("shares_unanchored"):
        R("shares_unanchored", "The share count was given and nothing in the statements (issued capital, profit / "
                               "EPS, the share line) can check it: a draft until it is checked or found with a source.")
    if ex.get("fixed_unread"):
        fu = ex["fixed_unread"]
        least = f" above {fu:.0%} of revenue (under that it changes nothing)" if isinstance(fu, float) else ""
        R("fixed_unread", "Property, plant and equipment was not read, so the capex floor covers worn assets only, not "
                          f"the fixed capital growth needs: give fixed_long_run (fixed assets / revenue){least} to "
                          "clear it.")
    if ex.get("listed_no_price"):
        R("market_price_open", "A listed company with no market price: the value has no market cross-check. Give the "
                               "share price (market_price) to make it final.")
    if ex.get("stale_months") and ex["stale_months"] > 30:
        B("valuation_date_far", f"The valuation date is {ex['stale_months']} months after the last statements: value "
                                "from newer statements or an earlier date.")
    if ex.get("stale_months") and ex["stale_months"] > 21:
        R("valuation_date_old", "The statements are too old to value from.")
        R("valuation_date", f"The latest statements are {ex['stale_months']} months old; the value is rolled forward "
                            "at most a year, and the debt and cash are a year end that old. Use newer statements.")
    elif ex.get("stale_months") and ex["stale_months"] > 6:
        if "valuation_date" not in conf:
            R("valuation_date_open", "Debt and cash are at the old year end; not yet confirmed or updated.")
        R("valuation_date", f"The balance sheet is {ex['stale_months']} months old: debt and cash are at the year end. "
                            "Give the latest interim (quarterly) statements to bring them up to date.")
    s = ex.get("review_score")
    if isinstance(s, (int, float)) and s < REVIEW_PASS:
        B("review", f"The reference reviewer scored the model {s:g}/10 (pass is {REVIEW_PASS}).")
    if any(b["code"] in ("ronic", "terminal_fcf") for b in block) or m.get("per_share_ronic_wacc") is not None:
        for b in block:
            if b["code"] == "market_extreme":
                b["message"] = (b["message"].split(":")[0] + ": on these inputs growth destroys value (see the return "
                                "on new capital), so the gap is the economics, not a slip. Change the margin, the "
                                "capital intensity or terminal growth, or value it with growth adding nothing.")
    return _out(block, review, m)


DRAFT_CODES = ("question", "rate", "short_tenor", "estimated_zero", "methods_reasoned", "model_judgement", "model_found",
               "market_gap", "capex_solve_open", "valuation_date_open", "exit_multiple_open", "ronic_before_solve_open",
               "rate_step_open", "valuation_date_old", "nwc_answer_far", "tax_ramp_open", "inflation_basis_open", "plug_open",
               "market_price_open", "ronic_open", "lever_unverified",
               "financial_ungated", "shares_unanchored", "inputs_given",
               "levers_close_gap_open", "fixed_unread")
RATE_STEP_REVIEW, RATE_STEP_DRAFT, RATE_STEP_BLOCK = 0.03, 0.06, 0.10   # today's WACC less the terminal WACC
PLUG_LIMIT = 0.25                # a solved input adding more than this to the value keeps the file a draft until given
MARKET_GAP = 0.25                # the value this far from the market price needs a reason (a draft until given)
MARKET_EXTREME = 0.75            # this far, or a value at or below zero: an input is wrong, and nothing clears it   # estimates stand: a draft until answered


def _out(block, review, m) -> dict:
    score = max(0, 100 - 25 * len(block) - 8 * len(review))
    status = "blocked" if block else "draft" if any(x["code"] in DRAFT_CODES for x in review) else "ready"
    return {"passed": not block, "status": status, "score": score, "block": block, "review": review, "metrics": m}


def headline(g: dict) -> str:
    """The one verdict the Cover, the Checks tab and the reply all show, from the gate's single status."""
    st = g.get("status") or ("blocked" if not g["passed"] else "ready")
    if st == "blocked":
        return "Not ready to send"
    if st == "draft":
        return "Draft: built with estimates, answer the questions before sending"
    return "Ready, with points to check" if g["review"] else "Ready"


def summary(g: dict) -> str:
    if g["passed"] and not g["review"]:
        return "Release gate: passed."
    parts = [x["message"] for x in g["block"]] + [x["message"] for x in g["review"]]
    return f"{headline(g)} (gate score {g['score']}/100): " + " ".join(parts[:4])
