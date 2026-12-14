"""How each DCF assumption is set (app/docs/dcf/DESIGN.md section 4), from the evidence the registry admits. Every
rule returns an Assumption with its evidence and a reason a reviewer can check, or None (MISSING) when the evidence is
not there. Nothing is invented: a convention is labelled as one and flagged.

Policy numbers a reviewer may want to change are the constants below, each with why.
"""
from __future__ import annotations

import os

import math
import statistics

from .engine import ROUTER, Context, register
from .fetchers import COUNTRY_NAMES, imf, industry_row
from .fetchers import damodaran as _damodaran


def damodaran_regions() -> dict:
    return (_damodaran().get("regions") or {}).get("rows") or {}
from .inputs import ebit
from .records import Assumption, Confidence, Figure, Severity, SourceRef, Status
from .registry import country_code
from .rules import Yardsticks

RATE_POLICY = "today"         # the owner's choice: today's local government yield (less default risk) in every country,
                              # not a rate converging to the long-run level
RECENT = 3                    # years of history behind a median: enough to damp one odd year, recent enough to matter
MARGIN_CONVERGENCE = 1 / 3    # share of the gap to the industry margin closed by the last forecast year: margins are
                              # persistent (McKinsey, ROIC persistence), so convergence is partial, not full
THIN_INDUSTRY = 20            # an industry average from fewer firms is shrunk toward a beta of 1 (Blume-style)
COVERAGE_DISTRESS = 1.25      # interest coverage below this is a B3/Caa synthetic rating: distress risk
TROUGH = 0.5                  # last margin below half the multi-year median: a cyclical trough, normalised
FINANCIAL_WORDS = ("bank", "insurance", "insurer", "reinsurance", "financial svcs", "financial services", "brokerage",
                   "investments & asset", "asset management", "leasing", "microfinance", "takaful")


# ---------------------------------------------------------------------------------------------- helpers
def _conf(evidence: list) -> Confidence:
    ranks = [e.confidence.rank for e in evidence if isinstance(e, Figure)]
    return [Confidence.NONE, Confidence.LOW, Confidence.MEDIUM, Confidence.HIGH][min(ranks)] if ranks else Confidence.LOW


def _A(key, value, unit, method, reason, evidence, low=None, high=None) -> Assumption:
    return Assumption(key, value, unit=unit, method=method, reason=reason, evidence=list(evidence),
                      confidence=_conf(evidence), low=low, high=high)


def _derived(value, unit, note, inputs, as_of="") -> Figure:
    dates = sorted(i.source.as_of for i in inputs if i.source.as_of)
    return Figure(value=round(value, 6), unit=unit, source=SourceRef("derived", as_of=as_of or (dates[0] if dates else "")),
                  confidence=_conf(list(inputs)), note=note, inputs=tuple(inputs))


def _recent(figs: list, n: int = RECENT) -> list:
    return [f for f in figs if isinstance(f.value, (int, float))][-n:]


def _median(figs: list):
    xs = [f.value for f in figs]
    return statistics.median(xs) if xs else None


def _pc(x: float) -> str:
    return f"{x * 100:.1f}%"


def _done(ctx: Context, key: str):
    a = ctx.done.get(key)
    return None if a is None or a.status == Status.MISSING or a.blocked else a


DEVELOPED = {"US", "CA", "GB", "DE", "FR", "IT", "ES", "NL", "BE", "CH", "SE", "NO", "DK", "FI", "AT", "IE", "PT", "AU",
             "NZ", "JP", "SG", "LU", "IS"}


def developed_market(country: str) -> bool:
    """A developed-market company. The research snapshot carries Emerging Markets industry rows only (Damodaran), so for
    these the beta, debt weight, margin and exit multiple of that table are not applied (audit M46: a US machinery
    company was valued on an Emerging Markets beta of 1.50, a 10.9% debt weight, a margin walked from 23% to 9%, and a
    23x exit multiple against a 5.2x Gordon-implied one)."""
    return country_code(country or "") in DEVELOPED


def money_country(ctx: Context) -> str:
    """The country whose currency the cash flows are in: the company's own when the reporting currency is its
    currency, the US for dollars, Germany for euros. The risk-free rate and long-run growth follow this country."""
    cc = country_code(ctx.company.country)
    cur = (ctx.company.currency or "").upper()
    rows = imf()["rows"]
    home = rows.get(COUNTRY_NAMES.get(cc, "").lower())
    if not cur or (home and home["currency"] == cur):
        return cc
    if cur == "USD":
        return "US"
    if cur == "EUR":
        return "DE"
    hit = next((n for n, r in rows.items() if r["currency"] == cur), None)
    return country_code(hit) if hit else cc


def _v(ctx: Context, key: str, year=None):
    st = ctx.statements
    if st is None:
        return None
    return st.value(key, year if year is not None else st.years[-1])


def _stmt_fig(ctx: Context, value, note, keys: list) -> Figure:
    st = ctx.statements
    y = st.years[-1]
    return Figure(value=round(value, 6), unit="ratio" if "x" in note[:3] else "pct",
                  source=SourceRef("statements", title=st.source, url=st.url, as_of=f"{y}-12-31", tier=1),
                  confidence=Confidence.LOW if any((k, y) in st.unsure for k in keys) else Confidence.HIGH, note=note)


# ---------------------------------------------------------------------------------------------- routing (edge cases)
def route(ctx: Context) -> dict:
    """The valuation path and the model type from the library (data/model_library.yaml) the reviewer holds it to."""
    from . import library as LIB
    r = _route(ctx)
    r["model_type"] = LIB.model_type(ctx.company.industry, r.get("flags") or [])
    spec = LIB.describe(r["model_type"])
    r["model_name"] = spec["name"]
    if r["model_type"] not in ("corporate", "high_growth", "bank", "insurance"):
        r.setdefault("flags", []).append(
            (f"model_{r['model_type']}", f"This is a {spec['name']} business: the benchmark model uses {spec['cash_flow']}, "
                                         f"{spec['rate']}, terminal value: {spec['terminal']}. The FCFF DCF here is a "
                                         f"cross-check; drivers that matter: {spec['drivers']}."))
    return r


def _route(ctx: Context) -> dict:
    """Which valuation path fits (Build Brief, appendix A). fcff unless the company is a financial firm (excess
    return model; the FCFF DCF is refused), and flags for loss-making, distressed and cyclical-trough companies."""
    ind = (ctx.company.industry or "").lower()
    out = {"path": "fcff", "why": "A non-financial company with operating cash flows: unlevered free cash flow DCF.",
           "flags": []}
    if any(w in ind for w in FINANCIAL_WORDS):
        return {"path": "financial", "flags": [],
                "why": (f"{ctx.company.industry} is a financial firm: debt is raw material, not financing, so free cash "
                        "flow to the firm is not meaningful. It is valued on equity: book value plus the present value "
                        "of returns on equity above the cost of equity (Damodaran's excess return model), with the "
                        "dividend discount value as the cross-check.")}
    st = ctx.statements
    if st is None or not st.years:
        return out
    hist = ctx.history
    oi, _, _ = ebit(st, st.years[-1])
    ie = _v(ctx, "interest_expense")
    margins = [f.value for f in hist.get("ebitda_margin") or []]
    if oi is not None and oi < 0 or (margins and margins[-1] < 0):
        out["flags"].append(("loss_making", "Operating profit is negative in the last year: the margin path moves to "
                                            "the industry level instead of extending the loss."))
    if oi is not None and ie and abs(ie) > 0 and oi / abs(ie) < COVERAGE_DISTRESS:
        out["flags"].append(("distress", f"Interest coverage is {oi / abs(ie):.2f}x (EBIT over finance costs), below "
                                         f"{COVERAGE_DISTRESS}x: a going-concern DCF overstates value unless survival "
                                         "is likely; weigh a probability of distress."))
    if len(margins) >= 3 and margins[-1] > 0 and margins[-1] < TROUGH * statistics.median(margins):
        out["flags"].append(("trough", f"The last EBITDA margin ({_pc(margins[-1])}) is below half the "
                                       f"{len(margins)}-year median ({_pc(statistics.median(margins))}): the starting "
                                       "margin is normalised to the median."))
    return out


def yardsticks(ctx: Context) -> Yardsticks:
    tg = ctx.done.get("terminal_growth")
    ng = getattr(tg, "_nominal_gdp", None) if tg else None
    rf = _done(ctx, "risk_free")
    tax = ctx.done.get("tax_rate")
    st = getattr(tax, "_statutory", None) if tax else None
    peer = None
    em = _done(ctx, "ebitda_margin")
    ind_m = getattr(em, "_industry", None) if em else None
    if ind_m is not None:
        peer = (ind_m * 0.5, ind_m * 1.5)
    return Yardsticks(nominal_gdp=ng, rf_local=rf.at(0) if rf else None, statutory_tax=st, history=ctx.history,
                      peer_margin=peer)


ROUTER["fn"] = route
ROUTER["yardsticks"] = yardsticks


# ---------------------------------------------------------------------------------------------- discount rate
@register("risk_free")
def risk_free(ctx: Context):
    mc = money_country(ctx)
    if mc == "US":
        us = ctx.fetch("risk_free_usd")
        if not us:
            return None
        return _A("risk_free", us[0].value, "pct", "us_treasury_10y",
                  f"The 10-year US Treasury yield ({_pc(us[0].value)} on {us[0].source.as_of}): the cash flows are in "
                  "dollars.", us[:1])
    # the owner's policy (RATE_POLICY): today's local government yield, less the sovereign default spread, everywhere
    loc = ctx.fetch("risk_free_local")
    rating = ctx.fetch("sovereign_rating", country=mc)
    spread = next((f for f in rating if f.unit == "pct"), None)
    cur = ctx.company.currency or "local currency"
    if loc and spread:
        y = loc[0]
        v = y.value - spread.value
        fig = _derived(v, "pct", f"{_pc(y.value)} {cur} government bond yield less {_pc(spread.value)} sovereign "
                                 "default spread", [y, spread], as_of=y.source.as_of)
        a = _A("risk_free", round(v, 6), "pct", "local_bond_less_default_spread",
               f"Risk-free rate in {cur}, today's rate by policy: the latest yield on the longest fixed-coupon "
               f"government bond ({_pc(y.value)}, {y.note.split(',')[1].strip() if ',' in y.note else y.source.source_id}) "
               f"less the sovereign default spread ({_pc(spread.value)}, Damodaran), so default risk is not counted "
               "twice when the country risk premium is added to the cost of equity.",
               [fig, y, spread] + [o for o in loc[1:3] if o.source.url != y.source.url])   # corroborating readings
        infl = ctx.fetch("inflation", country=mc)
        if infl and v - infl[0].value > 0.06:
            a.flag("rate_inflation_gap", Severity.INFO,
                   f"Today's rate less default risk ({_pc(v)}) is {_pc(v - infl[0].value)} above long-run inflation "
                   f"({_pc(infl[0].value)}, IMF). Today's rate is the policy; the gap is why near-term growth should "
                   "carry today's inflation rather than the long-run rate.")
            a.evidence.append(infl[0])
        if "10-year" not in y.note and "-year" in y.note:
            a.flag("short_tenor", Severity.INFO, f"The longest fixed-coupon bond in the latest auction is "
                                                 f"{y.source.page}; a 10-year yield would match long cash flows "
                                                 "better.")
        return a
    # no local yield, but the currency is fixed to the dollar: today's US rate is today's local rate
    us = ctx.fetch("risk_free_usd")
    peg = ctx.fetch("currency_peg", country=mc)
    if us and peg:
        a = _A("risk_free", us[0].value, "pct", "usd_peg",
               f"Risk-free rate in {cur}, today's rate by policy: the 10-year US Treasury yield ({_pc(us[0].value)} on "
               f"{us[0].source.as_of}). {peg[0].note} ({peg[0].source.publisher}), so today's dollar rate is the local "
               "rate; the risk that the peg or the sovereign fails is in the country risk premium, not here.",
               [us[0], peg[0]])
        a.flag("pegged_currency", Severity.INFO,
               f"No {cur} government bond yield could be read today, so the rate comes from the dollar peg. A local "
               "government yield, when one is published, would replace it.")
        return a
    # today's local yield could not be read: the US rate carried over with long-run inflation, flagged
    inf_l = ctx.fetch("inflation", country=mc)
    inf_u = ctx.fetch("inflation", country="US")
    if not (us and inf_l and inf_u):
        return None
    v = (1 + us[0].value) * (1 + inf_l[0].value) / (1 + inf_u[0].value) - 1
    fig = _derived(v, "pct", f"(1 + {_pc(us[0].value)}) x (1 + {_pc(inf_l[0].value)}) / (1 + {_pc(inf_u[0].value)}) - 1",
                   [us[0], inf_l[0], inf_u[0]], as_of=us[0].source.as_of)
    a = _A("risk_free", round(v, 6), "pct", "inflation_differential",
           f"Risk-free rate in {cur}: the US 10-year yield carried over with the long-run inflation difference (IMF "
           "WEO), Damodaran's method, used because today's local government yield could not be read.",
           [fig, us[0], inf_l[0], inf_u[0]])
    a.flag("rf_fallback", Severity.REVIEW,
           f"Today's {cur} government bond yield could not be read (the policy is today's rate), so the rate comes from "
           "long-run inflation; where today's local yields are higher this lowers the discount rate. Check against "
           "the latest government bond auction.")
    return a


@register("terminal_risk_free")
def terminal_risk_free(ctx: Context):
    """The rate the terminal value is discounted at (Damodaran, consistent inflation): today's local rate carries
    today's inflation, but terminal growth is built on long-run inflation, so in perpetuity the risk-free rate is the
    US 10-year yield carried over with the long-run inflation difference (IMF WEO). It never goes above today's rate;
    for dollar cash flows, or when the inputs cannot be read, it is today's rate."""
    rf = _done(ctx, "risk_free")
    if rf is None or rf.status == Status.MISSING:
        return None
    today = rf.at(0)
    mc = money_country(ctx)
    base_ev = rf.evidence[:1] or [_derived(today, "pct", "today's risk-free rate, as given", [])]   # a given rate has none

    def same(why):
        a = _A("terminal_risk_free", today, "pct", "same_as_today",
               f"The terminal value is discounted at today's risk-free rate ({_pc(today)}): {why}.", base_ev)
        return a
    if mc == "US" or rf.method in ("us_treasury_10y", "inflation_differential", "usd_peg"):
        return same("today's rate already sits on the long-run inflation the terminal growth uses")
    us, inf_l, inf_u = (ctx.fetch("risk_free_usd"), ctx.fetch("inflation", country=mc),
                        ctx.fetch("inflation", country="US"))
    if not (us and inf_l and inf_u):
        a = same("the US yield or the long-run inflation rates could not be read")
        a.flag("terminal_rate_today", Severity.REVIEW, "The terminal value is discounted at today's rate, which carries "
                                                       "today's inflation; terminal growth uses long-run inflation.")
        return a
    v = (1 + us[0].value) * (1 + inf_l[0].value) / (1 + inf_u[0].value) - 1
    if v >= today:
        a = same(f"the long-run rate ({_pc(v)}) is not below it")
        a._long = v
        return a
    fig = _derived(v, "pct", f"(1 + {_pc(us[0].value)}) x (1 + {_pc(inf_l[0].value)}) / (1 + {_pc(inf_u[0].value)}) - 1",
                   [us[0], inf_l[0], inf_u[0]], as_of=us[0].source.as_of)
    cur = ctx.company.currency or "local currency"
    out = _A("terminal_risk_free", round(v, 6), "pct", "long_run_inflation",
              f"In perpetuity the {cur} risk-free rate is the US 10-year yield ({_pc(us[0].value)}) carried over with "
              f"long-run inflation ({_pc(inf_l[0].value)} against {_pc(inf_u[0].value)} in the US, IMF WEO 2031): "
              f"{_pc(v)}, against today's {_pc(today)}. Today's rate discounts the forecast years; this one discounts "
              "the terminal value, so the terminal growth and its discount rate carry the same inflation.",
              [fig, us[0], inf_l[0], inf_u[0]], low=v, high=today)
    out._long = v
    return out


@register("equity_risk_premium")
def equity_risk_premium(ctx: Context):
    figs = ctx.fetch("equity_risk_premium")
    if not figs:
        return None
    f = max(figs, key=lambda x: x.source.as_of or "")
    others = [x.value for x in figs if x is not f]
    return _A("equity_risk_premium", f.value, "pct", "damodaran_implied",
              f"Mature market equity risk premium: Damodaran's implied premium ({f.note}). The implied premium reads "
              "what the market prices now; historical averages are unstable.", figs,
              low=min([f.value] + others), high=max([f.value] + others))


@register("country_risk_premium")
def country_risk_premium(ctx: Context):
    figs = ctx.fetch("country_risk_premium")
    if not figs:
        return None
    mix = ctx.company.revenue_mix or {}
    if mix:
        return _weighted_crp(ctx, figs[0], mix)
    a = _A("country_risk_premium", figs[0].value, "pct", "damodaran_rating_based",
           f"{figs[0].note}: Damodaran's rating-based default spread scaled by equity to bond volatility, added to the "
           "cost of equity.", figs[:1])
    if figs[0].value > 0.01:
        a.flag("crp_exposure", Severity.INFO,
               "The whole country premium is applied because the revenue split by country is not known. If a large "
               "share of revenue is earned abroad (exports), a premium weighted by where revenue is earned is lower. "
               "The method is widely used but contested.")
    return a


FADE_MIN_EDITIONS = 8     # a country needs this many of Damodaran's January editions before its premium is faded


@register("terminal_country_risk_premium")
def terminal_country_risk_premium(ctx: Context):
    """The country risk premium in perpetuity. Today's premium prices the sovereign at today's rating; held for ever,
    it says the country never moves off it. Each country's share of today's premium moves to that country's own
    average across Damodaran's January editions since 2012 (its rating cycle, not a guess at an upgrade), and never
    above today's. The discount rate moves to it by the last forecast year (the WACC path), so the fade is gradual.
    A country with fewer than FADE_MIN_EDITIONS editions, or a region or export share, keeps today's premium."""
    import os
    from .fetchers import crp_history
    crp = _done(ctx, "country_risk_premium")
    if os.environ.get("MH_CRP_FADE", "1") == "0" and crp is not None and isinstance(crp.at(0), (int, float)):
        return _A("terminal_country_risk_premium", round(crp.at(0), 6), "pct", "same_as_today",
                  "Today's country risk premium is held in perpetuity (the fade is off, MH_CRP_FADE=0).", crp.evidence[:1])
    if crp is None or not isinstance(crp.at(0), (int, float)) or crp.at(0) <= 0:
        return _A("terminal_country_risk_premium", 0.0, "pct", "convention",
                  "No country risk premium is in today's rate, so none fades.", [])
    today = crp.at(0)
    parts = getattr(crp, "_parts", None) or [(ctx.company.country or "home", 1.0, today)]
    d = _damodaran()
    rows = (d.get("countries") or {}).get("rows") or {}
    moved, kept, ev, ratio = [], [], [], None
    for name, share, now in parts:
        nm = ctx.company.country if str(name).strip().lower() in HOME_WORDS + ("home",) else name
        h = crp_history(nm)
        eds = h["editions"]
        row = rows.get(COUNTRY_NAMES.get(country_code(nm), nm)) or {}
        if ratio is None and row.get("crp") and row.get("default_spread") is not None:
            ratio = float(row["default_spread"]) / float(row["crp"])      # debt carries the default spread only
        if len(eds) < FADE_MIN_EDITIONS:
            kept.append((nm, share, now, "no rating history" if not eds else f"only {len(eds)} editions"))
            continue
        avg = statistics.fmean(v for _, v, _ in eds)
        lo, hi = min(eds, key=lambda e: e[1]), max(eds, key=lambda e: e[1])
        span = f"{eds[0][0]} to {eds[-1][0]}"
        note = (f"{nm}: {len(eds)} January editions {span}, average {_pc(avg)} (low {_pc(lo[1])} {lo[2]} in "
                f"{lo[0]}, high {_pc(hi[1])} {hi[2]} in {hi[0]})")
        ev.append(Figure(value=round(avg, 6), unit="pct",
                         source=SourceRef("damodaran_ctryprem", url=h["url"], as_of=eds[-1][0] + "-01-01",
                                          publisher="A. Damodaran, NYU Stern", page=f"ctryprem archive, {nm}"),
                         confidence=Confidence.HIGH, note=note))
        if avg < now:
            moved.append((nm, share, now, avg))
        else:
            kept.append((nm, share, now, f"today's {_pc(now)} is at or below its average {_pc(avg)}"))
    v = sum(s * a for _, s, _, a in moved) + sum(s * n for _, s, n, _ in kept)
    if not moved:
        why = "; ".join(f"{n}: {w}" for n, _, _, w in kept)
        a = _A("terminal_country_risk_premium", round(today, 6), "pct", "same_as_today",
               f"Today's country risk premium ({_pc(today)}) is kept in perpetuity: {why}.", ev or crp.evidence[:1])
        a._debt_share = ratio or 0.0
        return a
    how = " + ".join([f"{s:.0%} x {_pc(a)} ({n}, its average)" for n, s, _, a in moved]
                     + [f"{s:.0%} x {_pc(n_)} ({n}, today's)" for n, s, n_, _ in kept])
    fig = _derived(v, "pct", how, ev)
    a = _A("terminal_country_risk_premium", round(v, 6), "pct", "through_cycle_average",
           f"In perpetuity the country risk premium is {_pc(v)} against today's {_pc(today)}: each country's share moves "
           f"to that country's own average premium across Damodaran's January editions since 2012 ({how}). Held for "
           "ever, today's premium would price the sovereign at today's rating in every year; its own record through "
           "upgrades and downgrades is the evidence for where it sits on average. The discount rate moves from "
           "today's to the terminal one by the last forecast year, and the cost of debt falls only by the sovereign "
           "default spread's share of the fade."
           + (" Kept at today's: " + "; ".join(f"{n} ({w})" for n, _, _, w in kept) + "." if kept else ""),
           [fig] + ev, low=min([v] + [a_ for *_, a_ in moved]), high=today)
    a._debt_share = ratio or 0.0
    if today - v > 0.03:
        a.flag("crp_fade_large", Severity.INFO,
               f"The premium falls {_pc(today - v)} into perpetuity: the country sits well above its own average today. "
               "Give terminal_country_risk_premium with a source to hold more of today's premium.")
    return a


HOME_WORDS = ("local", "domestic", "home", "محلي")


def _home_share(ctx: Context) -> float:
    """The share of revenue earned in the home country, from the revenue split; 1 when no split is known."""
    mix = ctx.company.revenue_mix or {}
    tot = sum(v for v in mix.values() if v > 0)
    if not tot:
        return 1.0
    cc = country_code(ctx.company.country)
    names = {n.lower() for n in (ctx.company.country or "", COUNTRY_NAMES.get(cc, ""), cc) if n}
    h = sum(v for k, v in mix.items() if k.strip().lower() in HOME_WORDS or k.strip().lower() in names)
    return max(0.0, min(1.0, h / tot))


def _weighted_crp(ctx: Context, home: Figure, mix: dict):
    """Damodaran's operation-weighted country risk premium: each country's premium weighted by the share of revenue
    earned there. A market the data cannot place keeps the home premium, flagged."""
    tot = sum(mix.values())
    parts, unknown, ev = [], [], [home]
    for name, w in mix.items():
        share = w / tot
        if name.strip().lower() in HOME_WORDS:
            parts.append((ctx.company.country or "home", share, home))
            continue
        f = ctx.fetch("country_risk_premium", country=name)
        if f:
            parts.append((name, share, f[0]))
            if f[0] not in ev:
                ev.append(f[0])
        else:
            parts.append((name, share, home))
            unknown.append(name)
    v = sum(s * f.value for _, s, f in parts)
    how = " + ".join(f"{s:.0%} x {_pc(f.value)} ({n})" for n, s, f in parts)
    fig = _derived(v, "pct", how, ev)
    a = _A("country_risk_premium", round(v, 6), "pct", "revenue_weighted",
           f"Weighted by where revenue is earned (Damodaran's operation-weighted premium): {how}. A company that earns "
           "abroad is exposed to those markets' risk, not only its home country's.", [fig] + ev,
           low=min(f.value for _, _, f in parts), high=max(f.value for _, _, f in parts))
    a._parts = [(n, s, f.value) for n, s, f in parts]     # the terminal premium fades each country's share on its own
    if unknown:
        a.flag("crp_unplaced", Severity.REVIEW, f"No country premium for {', '.join(unknown)}; the home premium was used "
                                                "for that share. Name the countries to weight them properly.")
    glob = [n for n, _, f in parts if "destination is not stated" in (f.note or "")]
    if glob:
        a.flag("crp_export_unspecified", Severity.INFO,
               f"{', '.join(glob)} does not say where it is sold, so the GDP-weighted global average premium is used for "
               "that share; the export markets in the notes or the presentation would narrow it.")
    return a


def _dm(ctx: Context, key: str):
    """A developed-market company's beta or debt weight from Damodaran's US or Global industry table, when the agent
    gave none (a live run, 10 Dec 2026: Apple shipped "no researched value for beta_unlevered, debt_weight")."""
    from .fetchers import _fig, dm_row
    us = country_code(ctx.company.country or "") == "US"
    name, row, t = dm_row(ctx.company.industry, us)
    field = {"beta_unlevered": "bu_cash", "debt_weight": "dv"}[key]
    v = None if not row else row.get(field) if row.get(field) is not None else \
        (row.get("bu") if key == "beta_unlevered" else None)
    if v is None:
        return None
    which = "US" if us else "Global"
    sid = "damodaran_betas" if key == "beta_unlevered" else "damodaran_wacc"
    fig = _fig(v, "ratio" if key == "beta_unlevered" else "pct", sid, t["url"], t["as_of"],
               f"{field} for {name} ({int(row.get('firms') or 0)} firms, {which})", page=f"{which}, {name}")
    if key == "beta_unlevered":
        a = _A(key, round(v, 4), "ratio", "industry_unlevered",
               f"Damodaran's {which} unlevered beta for {name}, corrected for cash ({v:.2f}, "
               f"{int(row.get('firms') or 0)} firms): an industry average of developed-market peers. Relevered at the "
               "target debt weight in the model; named peer betas can replace it.", [fig])
    else:
        a = _A(key, round(v, 6), "pct", "industry_market_weights",
               f"Target debt to capital at market values: Damodaran's {which} average for {name} ({v:.1%}), because "
               "the company states no target structure.", [fig])
    if not (ctx.company.industry or "").strip() or not name.lower().startswith((ctx.company.industry or "").lower()[:4]):
        a.flag("industry_match", Severity.REVIEW if not ctx.company.industry else Severity.INFO,
               f"The industry was matched to Damodaran's '{name}'"
               + (" because none was given; give the industry." if not ctx.company.industry else "; check the match."))
    return a


@register("beta_unlevered")
def beta_unlevered(ctx: Context):
    if developed_market(ctx.company.country):
        return _dm(ctx, "beta_unlevered")   # never the Emerging Markets table (M46): the US or Global one
    figs = ctx.fetch("beta_unlevered", industry=ctx.company.industry)
    if not figs:
        return None
    name, row = industry_row(ctx.company.industry)
    b = figs[0].value
    reason = (f"Damodaran's Emerging Markets unlevered beta for {name}, corrected for cash ({b:.2f}, "
              f"{int(row.get('firms') or 0)} firms): an industry average, not the company's own regression, which is "
              "noisy for a thinly traded stock. Relevered at the target debt weight in the model.")
    ev = list(figs[:1])
    if (row.get("firms") or 0) < THIN_INDUSTRY:
        b2 = 0.67 * b + 0.33
        ev.append(_derived(b2, "ratio", f"0.67 x {b:.2f} + 0.33 (shrunk toward 1: few firms)", figs[:1]))
        reason += f" The industry has few firms, so the beta is shrunk toward 1 ({b2:.2f})."
        b = b2
    a = _A("beta_unlevered", round(b, 4), "ratio", "industry_unlevered", reason, ev)
    if not (ctx.company.industry or "").strip() or not name.lower().startswith((ctx.company.industry or "").lower()[:4]):
        a.flag("industry_match", Severity.REVIEW if not ctx.company.industry else Severity.INFO,
               f"The industry was matched to Damodaran's '{name}'"
               + (" because none was given; give the industry." if not ctx.company.industry else "; check the match."))
    return a


@register("cost_of_debt")
def cost_of_debt(ctx: Context):
    rf = _done(ctx, "risk_free")
    if rf is None:
        return None
    if ctx.statements is None:
        return None
    y = ctx.statements.years[-1]
    oi, keys, how = ebit(ctx.statements, y)
    ie = _v(ctx, "interest_expense")
    if oi is None:
        return None
    debt = sum(abs(_v(ctx, k) or 0) for k in ("short_debt", "long_debt"))
    if ie is None and debt > 0:
        # borrowings were read but finance costs were not: coverage cannot be measured, so no rating is implied
        rating = ctx.fetch("sovereign_rating")
        cds = next((f for f in rating if f.unit == "pct"), None)
        add = cds.value if cds and money_country(ctx) != "US" else 0.0
        v = rf.at(0) + add + 0.015
        a = _A("cost_of_debt", round(v, 6), "pct", "convention",
               f"Finance costs were not read, so interest coverage cannot be measured: risk-free {_pc(rf.at(0))} plus "
               f"the country default spread {_pc(add)} plus a 1.5% company spread (the market check's default).",
               [e for e in rf.evidence[:1]] + ([cds] if cds else []))
        a.flag("coverage_unknown", Severity.REVIEW, "Finance costs were not read from the statements although the "
                                                    "company has borrowings; check the cost of debt against its "
                                                    "loan notes.")
        return a
    cov = 100.0 if not ie else oi / abs(ie)
    cov_fig = _stmt_fig(ctx, cov, f"x interest coverage FY{y}: EBIT / finance costs{how}",
                        [k for k, _ in keys] + ["interest_expense"])
    spread = ctx.fetch("cost_of_debt", coverage=cov)
    spread = [f for f in spread if f.source.source_id == "damodaran_ratings"]
    rating = ctx.fetch("sovereign_rating")
    cds = next((f for f in rating if f.unit == "pct"), None)
    if not spread:
        return None
    ly = _local_yield(rf)
    if ly is not None:
        # 0.0.34 local policy: the published local yield already carries the country's default risk; add the
        # company's own spread only, and say so (it read "risk-free 18.4% + country default spread" before)
        return _A("cost_of_debt", round(ly + spread[0].value, 6), "pct", "synthetic_rating",
                  f"Pre-tax cost of debt = local government yield {_pc(ly)} (the country's default risk is in it) + "
                  f"company default spread {_pc(spread[0].value)} ({spread[0].note}) (Damodaran's synthetic rating "
                  "approach on the local rate).", [cov_fig, spread[0]] + list(rf.evidence[1:2]))
    parts = [rf.at(0), spread[0].value] + ([cds.value] if cds and money_country(ctx) != "US" else [])
    v = sum(parts)
    ev = [cov_fig, spread[0]] + ([cds] if cds and money_country(ctx) != "US" else [])
    return _A("cost_of_debt", round(v, 6), "pct", "synthetic_rating",
              f"Pre-tax cost of debt = risk-free {_pc(rf.at(0))} + company default spread {_pc(spread[0].value)} "
              f"({spread[0].note}) + country default spread"
              + (f" {_pc(cds.value)}" if cds and money_country(ctx) != "US" else " (none for dollars)")
              + " (Damodaran's synthetic rating approach).", ev)


def _local_yield(rf):
    """The published local yield behind a local_bond_less_default_spread risk-free under the local rate policy, else
    None (engine.rate_policy: MH_RF_POLICY=damodaran keeps the old build)."""
    from .engine import rate_policy
    if rate_policy() != "local" or getattr(rf, "method", "") != "local_bond_less_default_spread":
        return None
    ev = list(getattr(rf, "evidence", None) or [])
    v = getattr(ev[1], "value", None) if len(ev) > 1 else None
    return float(v) if isinstance(v, (int, float)) and 0 < v < 1 else None


@register("debt_weight")
def debt_weight(ctx: Context):
    if developed_market(ctx.company.country):
        return _dm(ctx, "debt_weight")      # never the Emerging Markets average (M46): the US or Global one
    figs = ctx.fetch("debt_weight", industry=ctx.company.industry)
    if not figs:
        return None
    return _A("debt_weight", figs[0].value, "pct", "industry_market_weights",
              f"Target debt to capital at market values: the Emerging Markets industry average ({figs[0].note}), "
              "because the company states no target structure.", figs[:1])


MATERIAL_DISTRESS = 0.16      # BB (16.6% ten-year default) or worse: distress changes the value enough to show it


@register("distress_probability")
def distress_probability(ctx: Context):
    """Damodaran's distress adjustment: a going-concern DCF assumes the firm survives to collect its terminal value.
    With a synthetic rating of BB or worse, the value is weighted by the chance of failing first (Altman's ten-year
    default rates by rating) against what the assets would fetch in a distress sale."""
    kd = _done(ctx, "cost_of_debt")
    if kd is None:
        return None
    band = next((e for e in kd.evidence if e.source.source_id == "damodaran_ratings"), None)
    if band is None:                                 # no coverage was measured (no finance costs read)
        return _A("distress_probability", 0.0, "pct", "convention",
                  "Interest coverage could not be measured, so no synthetic rating and no distress probability; the "
                  "going-concern value stands.", kd.evidence[:1])
    rating = band.note.split("synthetic rating ")[-1].strip()
    figs = ctx.fetch("default_probability", rating=rating)
    if not figs:
        return None
    p = figs[0].value
    cov = next((e for e in kd.evidence if e.source.source_id == "statements"), None)
    ev = ([cov] if cov else []) + [band, figs[0]]
    if p < MATERIAL_DISTRESS:
        return _A("distress_probability", 0.0, "pct", "not_material",
                  f"Synthetic rating {rating} from interest coverage: a {_pc(p)} ten-year default probability (Altman). "
                  "Better than BB, the going-concern value stands; the default risk is already in the cost of debt.", ev)
    a = _A("distress_probability", round(p, 6), "pct", "altman_rating",
           f"Synthetic rating {rating} from interest coverage: Altman's ten-year default rate for that class is "
           f"{_pc(p)}. The value is the going-concern DCF weighted by survival ({_pc(1 - p)}) plus the distress sale "
           "value weighted by failure (Damodaran), because a going-concern DCF assumes the firm lives to collect its "
           "terminal value.", ev)
    a.flag("distress_weighted", Severity.REVIEW,
           f"The rating implied by interest coverage is {rating}: a {_pc(p)} chance of failing within ten years, so the "
           "value per share is shown weighted for distress. Check the lenders' terms and any refinancing.")
    return a


@register("tax_rate")
def tax_rate(ctx: Context):
    figs = ctx.fetch("tax_rate_statutory")
    if not figs:
        return None
    eff = _recent(ctx.history.get("effective_tax") or [])
    reason = (f"The statutory corporate rate ({_pc(figs[0].value)}, {figs[0].note}): it is the marginal rate that "
              "applies in the long run and to the interest tax shield. Profit is taxed where it is booked: export sales "
              "made from the home country pay its tax, so the rate is not blended by where revenue is earned.")
    if eff:
        reason += f" The effective rate over the last {len(eff)} year(s) was a median of {_pc(_median(eff))}."
    st = figs[0]
    if country_code(ctx.company.country) == "EG" and "oil" in (ctx.company.industry or "").lower():
        og = ctx.fetch("tax_rate_statutory", oil_gas=True)
        og = [f for f in og if f.source.source_id == "egypt_rules"]
        if og:
            st = og[0]
            reason = f"Oil and gas exploration and production pays {_pc(st.value)} corporate tax in Egypt ({st.source.publisher})."
    value, ev, ps = st.value, [st] + eff, 0.0
    if country_code(ctx.company.country) == "EG" and ctx.route.get("path") != "financial" \
            and os.environ.get("MH_EG_PROFIT_SHARE_TAX", "0") != "1":
        # 0.0.34 (the owner's Edita review): 30.25% stood against 22.5% statutory and a 24-27% effective rate. Listed
        # Egyptian groups report under IFRS, where the employees' profit share is an expense above operating profit,
        # so folding it into the tax rate took it twice. The statutory rate is used; MH_EG_PROFIT_SHARE_TAX=1 folds it
        # in again for statements under Egyptian standards, which book it through equity.
        share = ctx.fetch("employee_profit_share")
        if share:
            reason += (f" The employees' profit share ({_pc(share[0].value)} of distributable profit, {share[0].note}) "
                       "is not added: under IFRS it is already an expense in the statements.")
    elif country_code(ctx.company.country) == "EG" and ctx.route.get("path") != "financial":
        share = ctx.fetch("employee_profit_share")
        if share:
            ps0 = share[0].value
            home = 1.0      # the law binds the Egyptian companies' profit, export profit made in Egypt included; the
            ps = ps0        # profit of subsidiaries abroad is outside it, but the statements do not split it by entity
            value = st.value + ps * (1 - st.value)
            ev = [st, share[0]] + eff
            reason += (f" Egyptian companies also pay at least {_pc(ps0)} of distributable profit to employees ({share[0].note}); "
                       f"Egyptian standards book it through equity, so it is taken here as a combined rate on operating "
                       f"profit"
                       + (f", on the {home:.0%} of revenue earned in Egypt (the law binds the Egyptian entities; the "
                          f"split stands in for where profit is made)" if home < 1 else "")
                       + f": {_pc(st.value)} + {_pc(ps)} x (1 - {_pc(st.value)}) = {_pc(value)}. It is capped at payroll, "
                         "which the statements read do not give, so the cap is not applied.")
    a = _A("tax_rate", round(value, 6), "pct", "statutory" if not ps else "statutory_plus_profit_share", reason, ev)
    a._profit_share = ps
    a._statutory = value
    a._corporate = st.value                         # what interest saves: the profit share is not deductible
    if country_code(ctx.company.country) == "SA":
        a.flag("zakat", Severity.REVIEW, "Saudi companies pay zakat (2.5% of the zakat base) on the Saudi and GCC "
                                         "share and 20% income tax on the foreign share; check the ownership split.")
    return a


@register("terminal_growth")
def terminal_growth(ctx: Context):
    mc = money_country(ctx)
    real, infl = ctx.fetch("real_gdp_growth", country=mc), ctx.fetch("inflation", country=mc)
    if not (real and infl):
        return None
    ng = (1 + real[0].value) * (1 + infl[0].value) - 1
    ngf = _derived(ng, "pct", f"(1 + {_pc(real[0].value)} real) x (1 + {_pc(infl[0].value)} inflation) - 1",
                   [real[0], infl[0]])
    rf = _done(ctx, "terminal_risk_free") or _done(ctx, "risk_free")   # growth in perpetuity: at most the long-run rate
    ng = round(ng, 6)
    v, why = ng, "long-run nominal GDP growth"
    ev = [ngf, real[0], infl[0]]
    if rf is not None and rf.at(0) < ng:
        v, why = rf.at(0), ("the long-run risk-free rate" if rf.key == "terminal_risk_free" else "the risk-free rate") + \
            ", which is below nominal GDP growth"
        ev.append(rf.evidence[0])
    a = _A("terminal_growth", round(v, 6), "pct", "min_gdp_rf",
           f"Terminal growth is capped by {why} ({_pc(v)}). Long-run nominal GDP growth for "
           f"{COUNTRY_NAMES.get(mc, mc)} is {_pc(ng)} (IMF WEO October 2026, 2031): no company outgrows its economy "
           "forever.", ev, low=min(v, max(0.0, v - 0.01)), high=v)
    a._nominal_gdp = round(ng, 6)
    return a


# ---------------------------------------------------------------------------------------------- the forecast
def _fade(g0: float, gt: float, n: int) -> list:
    """Growth by year, fading log-linearly from g0 in year 1 to gt in year n (the workbook uses the same formula)."""
    l0, lt = math.log(1 + g0), math.log(1 + gt)
    return [round(math.exp(l0 + (lt - l0) * (t - 1) / max(1, n - 1)) - 1, 6) for t in range(1, n + 1)]


def _ramp(a: float, b: float, n: int) -> list:
    return [round(a + (b - a) * (t - 1) / max(1, n - 1), 6) for t in range(1, n + 1)]


@register("revenue_growth")
def revenue_growth(ctx: Context):
    tg = _done(ctx, "terminal_growth")
    if tg is None:
        return None
    gt = tg.at(0)
    hist = _recent(ctx.history.get("revenue_growth") or [])
    n = ctx.years
    if not hist:
        a = _A("revenue_growth", _fade(gt, gt, n), "pct", "convention",
               "Fewer than two years of revenue were read, so growth starts at the terminal rate.", tg.evidence[:1])
        a.method = "convention"
        a.flag("no_growth_history", Severity.REVIEW, "No revenue growth history: give guidance or more years.")
        return a
    g0 = _median(hist)
    infl = _implied_inflation(ctx)
    implied = infl[0] if infl else None
    note, extra = "", []
    if infl and g0 < infl[0]:                       # the years are discounted at today's rate: growth carries today's prices
        note = (f" The forecast years are discounted at today's local rate, which carries {_pc(infl[0])} inflation a "
                f"year ({infl[1]}), so year 1 growth is lifted from {_pc(g0)} to that rate: revenue at least keeps pace "
                "with prices (for an exporter, the currency's expected fall), and the premium fades with growth.")
        extra = infl[2]
        g0 = infl[0]
    path = _fade(g0, gt, n)
    a = _A("revenue_growth", path, "pct", "history_fade_to_terminal" if not note else "inflation_floor_fade",
           f"Year 1 growth is the median of the last {len(hist)} reported year(s); it then fades to terminal "
           f"growth ({_pc(gt)}) by year {n}, because growth reverts to the economy's rate (McKinsey) and the last year "
           "must be a steady state." + note, hist + tg.evidence[:1] + extra, low=min(path), high=max(path))
    a._implied = implied                              # the inflation today's rate prices in, for the gate's check
    ng = getattr(tg, "_nominal_gdp", gt)
    if g0 > 2 * max(ng, 0.01) and g0 - ng > 0.05:
        a.flag("growth_above_economy", Severity.REVIEW,
               f"Recent growth ({_pc(g0)}) is more than twice long-run nominal GDP growth ({_pc(ng)}); in a high "
               "inflation or devaluation year much of it is price, not volume. Check management guidance.")
    return a


def _implied_inflation(ctx: Context):
    """(inflation a year the local bond prices in, how, evidence) when the forecast is discounted at today's local rate
    and the perpetuity at the long-run one: (1 + local rate less default spread) / (1 + US rate) x (1 + US inflation) - 1,
    the Fisher relation the terminal rate uses, read the other way. None otherwise."""
    rf, rt = _done(ctx, "risk_free"), _done(ctx, "terminal_risk_free")
    if rf is None or rt is None or rf.method == "inflation_differential" or rt.at(0) >= rf.at(0) - 1e-9:
        return None
    us, inf_u = ctx.fetch("risk_free_usd"), ctx.fetch("inflation", country="US")
    if not (us and inf_u):
        return None
    v = (1 + rf.at(0)) / (1 + us[0].value) * (1 + inf_u[0].value) - 1
    return (round(v, 6), f"(1 + {_pc(rf.at(0))}) / (1 + {_pc(us[0].value)} US) x (1 + {_pc(inf_u[0].value)} US inflation) - 1",
            [us[0], inf_u[0]])


@register("ebitda_margin")
def ebitda_margin(ctx: Context):
    hist = _recent(ctx.history.get("ebitda_margin") or [], 5)
    if not hist:
        return None
    n = ctx.years
    flags = dict(ctx.route.get("flags") or [])
    start = _median(hist[-RECENT:])
    last = hist[-1].value
    ind = [] if developed_market(ctx.company.country) else ctx.fetch("industry_margin", industry=ctx.company.industry)
    im = ind[0].value if ind else None
    if "trough" in flags:
        start = _median(hist)
    if "loss_making" in flags and im is not None:
        end, how = im, f"to the industry margin ({_pc(im)}) by year {n}, because the company is loss-making now"
    elif im is not None:
        end = start + MARGIN_CONVERGENCE * (im - start)
        how = (f"a third of the way to the Emerging Markets industry margin ({_pc(im)}) by year {n}: margins are "
               "persistent, so convergence is partial")
    else:
        end, how = start, ("flat: the Emerging Markets industry margin does not apply to a developed-market company"
                           if developed_market(ctx.company.country) else "flat (no industry margin was found)")
    path = _ramp(start, end, n)
    approx = next((h.note[h.note.index("(no operating"):] for h in hist if "(no operating" in h.note), "")
    a = _A("ebitda_margin", path, "pct", "history_toward_industry",
           f"Starts at the median EBITDA margin of the last {min(RECENT, len(hist))} year(s) ({_pc(start)}; last year "
           f"{_pc(last)}) and moves {how}." + (f" EBIT is approximate {approx}." if approx else ""),
           hist + ind[:1], low=min(path + [h.value for h in hist]), high=max(path + [h.value for h in hist]))
    if approx:
        a.flag("ebit_approximate", Severity.INFO, f"The statements have no operating profit line; EBIT is {approx[1:-1]}.")
    a._industry = im
    return a


@register("da_pct_revenue")
def da_pct_revenue(ctx: Context):
    hist = _recent(ctx.history.get("da_pct_revenue") or [])
    if not hist:
        return None
    v = _median(hist)
    last = max(hist, key=lambda h: str(h.source.as_of)).value
    step = (f" Last year was {_pc(last)}: D&A steps down because the amortisation of acquired intangibles rolls off while "
            "capex stays at its own level." if v and abs(last - v) / abs(v) > 0.35 else "")
    return _A("da_pct_revenue", round(v, 6), "pct", "history_median",
              f"D&A as a share of revenue: the median of the last {len(hist)} year(s) ({_pc(v)})." + step, hist)


@register("capex_pct_revenue")
def capex_pct_revenue(ctx: Context):
    hist = _recent(ctx.history.get("capex_pct_revenue") or [])
    da = _done(ctx, "da_pct_revenue")
    tg = _done(ctx, "terminal_growth")
    if not hist or da is None or tg is None:
        return None
    n, g = ctx.years, tg.at(0)
    start = _median(hist)
    ppe, rev = _v(ctx, "ppe"), _v(ctx, "revenue")
    ev = list(hist) + da.evidence[:1]
    if ppe and rev:
        intensity = ppe / rev
        end = da.at(0) + g / (1 + g) * intensity
        ev.append(_stmt_fig(ctx, intensity, f"PP&E / revenue FY{ctx.statements.years[-1]}", ["ppe", "revenue"]))
        how = (f"D&A ({_pc(da.at(0))}) plus the investment that keeps PP&E at {intensity:.2f}x revenue while revenue "
               f"grows at the terminal rate ({_pc(g)})")
    else:
        ind = ctx.fetch("industry_reinvestment", industry=ctx.company.industry, field="capex_da")
        ratio = min(2.0, max(1.0, ind[0].value)) if ind else 1.0
        end = da.at(0) * ratio
        ev += ind[:1]
        how = f"D&A times the industry capex to D&A ratio ({ratio:.2f}x, bounded to 1 to 2)"
    end = min(max(end, da.at(0)), 1.3 * da.at(0))     # a steady state reinvests D&A plus growth; beyond 1.3x it is a plug
    path = _ramp(start, end, n)
    return _A("capex_pct_revenue", path, "pct", "maintenance_plus_growth",
              f"Starts at the median capex share of the last {len(hist)} year(s) ({_pc(start)}) and moves to a steady "
              f"state of {_pc(end)} by year {n}: {how}. Capex never ends below D&A or above 1.3 times it.", ev,
              low=min(path), high=max(path))


@register("nwc_pct_revenue")
def nwc_pct_revenue(ctx: Context):
    hist = _recent(ctx.history.get("nwc_pct_revenue") or [])
    if hist:
        last = max(hist, key=lambda h: str(h.source.as_of))
        v, med = last.value, _median(hist)
        a = _A("nwc_pct_revenue", round(v, 6), "pct", "history_level_latest",
               f"Trade working capital (receivables plus inventory less payables) as a share of revenue: the latest "
               f"level ({_pc(v)}, {last.note}), the business as it stands"
               + (f"; the median of the last {len(hist)} years is {_pc(med)}" if len(hist) > 1 else "")
               + ". The cash flow is this share of each year's change in revenue, so in perpetuity growth ties it up.",
               hist, low=min(h.value for h in hist), high=max(h.value for h in hist))
        if len(hist) > 1 and abs(v - med) > 0.10:
            a.flag("nwc_moved", Severity.REVIEW, f"Working capital moved from a median {_pc(med)} to {_pc(v)} of revenue; "
                                                 "check which level is sustainable.")
        return a
    ind = ctx.fetch("industry_reinvestment", industry=ctx.company.industry, field="nwc_sales")
    if not ind:
        return None
    a = _A("nwc_pct_revenue", ind[0].value, "pct", "industry_level",
           f"Working capital lines were not read, so the Emerging Markets industry level is used ({ind[0].note}).",
           ind[:1])
    a.flag("nwc_industry", Severity.INFO, "Working capital is the industry average, not the company's own.")
    return a


@register("exit_multiple")
def exit_multiple(ctx: Context):
    if developed_market(ctx.company.country):
        return None            # needs a named peer set (answers exit_multiple and exit_multiple_source)
    figs = ctx.fetch("exit_multiple", industry=ctx.company.industry)
    if not figs:
        return None
    v = figs[0].value
    adj = _risk_adjusted_multiple(ctx, v)
    if adj:
        va, why, ev = adj
        return _A("exit_multiple", round(va, 4), "x", "industry_ev_ebitda_risk_adjusted",
                  f"EV / EBITDA of Emerging Markets firms in the industry ({figs[0].note}, {v:.1f}x), scaled to this "
                  f"company's cost of capital: {why} A cross-check on the terminal value, not the valuation itself.",
                  figs[:1] + ev, low=round(va * 0.75, 2), high=round(va * 1.25, 2))
    return _A("exit_multiple", round(v, 4), "x", "industry_ev_ebitda",
              f"EV / EBITDA of Emerging Markets firms in the industry ({figs[0].note}): a cross-check on the Gordon "
              "terminal value, not the valuation itself.", figs[:1], low=round(v * 0.75, 2), high=round(v * 1.25, 2))


EM_REGIONS = ("Africa", "Asia", "Caribbean", "Central and South America", "Eastern Europe", "Middle East")
ADJ_BAND = (0.4, 1.6)        # the scaling never moves the reference multiple by more than this


def _risk_adjusted_multiple(ctx: Context, ref: float):
    """The industry multiple is an average Emerging Markets firm's price: a dollar multiple at that firm's cost of
    capital. A multiple capitalises cash flow at (cost of capital - growth), so it is scaled by the ratio of the
    average firm's dollar spread to this company's, both in dollars (the company's terminal WACC and growth carried
    into dollars with long-run inflation, IMF). The average firm's WACC is built from the same Damodaran industry row
    (levered beta, debt weight, cost of debt) and the GDP-weighted emerging-region country risk premium."""
    need = {k: _done(ctx, k) for k in ("risk_free", "equity_risk_premium", "beta_unlevered", "cost_of_debt",
                                         "debt_weight", "tax_rate", "terminal_growth")}
    if any(v is None for v in need.values()):
        return None
    mc = money_country(ctx)
    us, inf_l, inf_u = (ctx.fetch("risk_free_usd"), ctx.fetch("inflation", country=mc),
                        ctx.fetch("inflation", country="US"))
    if not (us and inf_u and (inf_l or mc == "US")):
        return None
    _, row = industry_row(ctx.company.industry)
    regs = damodaran_regions()
    rows = [regs[r] for r in EM_REGIONS if r in regs]
    if not row or not rows or not all(k in row for k in ("beta", "dv", "kd")):
        return None
    em_crp = sum(r["crp"] * r["gdp_m"] for r in rows) / sum(r["gdp_m"] for r in rows)
    t, erp = need["tax_rate"].at(0), need["equity_risk_premium"].at(0)
    w_ref = (1 - row["dv"]) * (us[0].value + row["beta"] * erp + em_crp) + row["dv"] * row["kd"] * (1 - t)
    rf, rt = need["risk_free"].at(0), (_done(ctx, "terminal_risk_free") or need["risk_free"]).at(0)
    crp = _done(ctx, "country_risk_premium")
    dw, bu, kd = need["debt_weight"].at(0), need["beta_unlevered"].at(0), need["cost_of_debt"].at(0)
    bl = bu * (1 + (1 - t) * dw / (1 - dw))
    w = (1 - dw) * (rf + bl * erp + (crp.at(0) if crp else 0.0)) + dw * kd * (1 - t)
    wt = w - ((1 - dw) + dw * (1 - t)) * (rf - min(rt, rf))
    k = (1 + inf_u[0].value) / (1 + (inf_l[0].value if inf_l else inf_u[0].value))
    w_usd, g_usd = (1 + wt) * k - 1, (1 + need["terminal_growth"].at(0)) * k - 1
    if w_usd <= g_usd or w_ref <= g_usd:
        return None
    f = (w_ref - g_usd) / (w_usd - g_usd)
    conv = ""
    mg, da_ = _done(ctx, "ebitda_margin"), _done(ctx, "da_pct_revenue")
    if mg is not None and da_ is not None and row.get("op_margin") and row.get("ebitda_margin"):
        m_end = mg.path[-1] if isinstance(mg.value, list) else mg.at(0)
        own = (m_end - da_.at(0)) * (1 - t) / m_end if m_end > 0 else None             # NOPAT / EBITDA, this company
        ind = row["op_margin"] * (1 - t) / row["ebitda_margin"]                         # ... and the industry's
        if own and own > 0 and ind > 0:
            f *= own / ind
            conv = (f" and by how much of EBITDA becomes after-tax operating profit ({own:.0%} here against {ind:.0%} "
                    "for the industry, after D&A and tax)")
    f = min(ADJ_BAND[1], max(ADJ_BAND[0], f))
    if abs(f - 1) < 0.02:
        return None
    why = (f"the average firm's dollar WACC is {_pc(w_ref)} (beta {row['beta']:.2f}, {_pc(row['dv'])} debt at "
           f"{_pc(row['kd'])}, emerging-region country risk {_pc(em_crp)}) against this company's {_pc(w_usd)} in "
           f"dollars, with growth of {_pc(g_usd)} in dollars, so the multiple is scaled by "
           f"({_pc(w_ref)} - {_pc(g_usd)}) / ({_pc(w_usd)} - {_pc(g_usd)}){conv}, together {f:.2f}"
           + (" (held within the band)." if f in ADJ_BAND else "."))
    return ref * f, why, [us[0], inf_u[0]] + (inf_l[:1] if inf_l else [])


# ---------------------------------------------------------------------------------------------- banks and insurers
ROE_PERSISTENCE = 0.5     # share of today's gap between ROE and the cost of equity still there in the stable state:
                          # competition and regulation erode excess returns, a franchise keeps some (Damodaran)
ROE_BAND = 0.03           # the stable ROE stays within this of the cost of equity


@register("beta_levered")
def beta_levered(ctx: Context):
    figs = ctx.fetch("beta_unlevered", industry=ctx.company.industry, field="beta")
    if not figs:
        return None
    name, row = industry_row(ctx.company.industry)
    b = figs[0].value
    reason = (f"Damodaran's Emerging Markets levered beta for {name} ({b:.2f}, {int(row.get('firms') or 0)} firms), "
              "used as is: a bank's or insurer's leverage is set by regulators and is part of its operations, so the "
              "industry's levered beta already carries it.")
    ev = list(figs[:1])
    if (row.get("firms") or 0) < THIN_INDUSTRY:
        b2 = 0.67 * b + 0.33
        ev.append(_derived(b2, "ratio", f"0.67 x {b:.2f} + 0.33 (shrunk toward 1: few firms)", figs[:1]))
        reason += f" The industry has few firms, so the beta is shrunk toward 1 ({b2:.2f})."
        b = b2
    a = _A("beta_levered", round(b, 4), "ratio", "industry_levered", reason, ev)
    if not name.lower().startswith((ctx.company.industry or "").lower()[:4]):
        a.flag("industry_match", Severity.INFO, f"The industry was matched to Damodaran's '{name}'; check the match.")
    return a


def cost_of_equity(ctx: Context):
    """(cost of equity, the figure that shows how) from the rate assumptions already set, or (None, None)."""
    rf, erp, crp, b = (_done(ctx, k) for k in ("risk_free", "equity_risk_premium", "country_risk_premium",
                                                "beta_levered"))
    if rf is None or erp is None or b is None:
        return None, None
    c = crp.at(0) if crp is not None else 0.0
    ke = rf.at(0) + b.at(0) * erp.at(0) + c
    ev = [x.evidence[0] for x in (rf, erp, b) + ((crp,) if crp is not None else ()) if x.evidence]
    return ke, _derived(ke, "pct", f"{_pc(rf.at(0))} + {b.at(0):.2f} x {_pc(erp.at(0))} + {_pc(c)} country premium",
                        ev)


def _book_equity(ctx: Context, y):
    e = _v(ctx, "total_equity", y)
    return None if e is None else e - (_v(ctx, "nci", y) or 0.0)


@register("return_on_equity")
def return_on_equity(ctx: Context):
    st = ctx.statements
    if st is None or len(st.years) < 1:
        return None
    hist = []
    for i, y in enumerate(st.years):
        ni, e1 = _v(ctx, "net_income", y), _book_equity(ctx, y)
        e0 = _book_equity(ctx, st.years[i - 1]) if i else None
        base = (e0 + e1) / 2 if e0 and e1 else e1
        if ni is None or not base or base <= 0:
            continue
        hist.append(Figure(value=round(ni / base, 6), unit="pct",
                           source=SourceRef("statements", title=st.source, url=st.url, as_of=f"{y}-12-31", tier=1),
                           confidence=Confidence.LOW if (("net_income", y) in st.unsure or ("total_equity", y) in st.unsure)
                           else Confidence.HIGH,
                           note=f"FY{y} net income / {'average ' if e0 else ''}book equity excluding minorities"))
    ke, kef = cost_of_equity(ctx)
    if not hist or ke is None:
        return None
    rec = _recent(hist)
    r0 = rec[-1].value if len(rec) == 1 else statistics.median([f.value for f in rec])
    rs = min(max(ke + ROE_PERSISTENCE * (r0 - ke), ke - ROE_BAND), ke + ROE_BAND)
    n = ctx.years
    stable = _derived(rs, "pct", f"{_pc(ke)} cost of equity + {ROE_PERSISTENCE:g} x ({_pc(r0)} - {_pc(ke)}), "
                                 f"within {_pc(ROE_BAND)} of the cost of equity", [kef] + rec)
    a = _A("return_on_equity", _ramp(r0, rs, n), "pct", "fade_to_cost_of_equity",
           f"Return on equity starts at the recent level ({_pc(r0)}, the median of the last {len(rec)} years) and "
           f"moves to {_pc(rs)} by year {n}: half of today's gap to the cost of equity ({_pc(ke)}) persists, because "
           "competition and capital rules erode excess returns while a deposit franchise or underwriting edge keeps "
           "some. A stable ROE far from the cost of equity would need an argued moat.", rec + [kef, stable],
           low=min(r0, ke), high=max(r0, ke))
    a._cost_of_equity = ke
    a._stable = rs
    if r0 < ke:
        a.flag("roe_below_ke", Severity.INFO, f"The bank earns {_pc(r0)} against a {_pc(ke)} cost of equity today, so it "
                                              "is worth less than book until returns improve.")
    return a


@register("payout_ratio")
def payout_ratio(ctx: Context):
    roe, g = _done(ctx, "return_on_equity"), _done(ctx, "terminal_growth")
    if roe is None or g is None:
        return None
    rs, gt = roe.path[-1], g.at(0)
    if rs <= gt:
        return None
    stable = 1 - gt / rs
    st = ctx.statements
    hist = []
    for y in st.years:
        ni, dv = _v(ctx, "net_income", y), _v(ctx, "dividends", y)
        if ni and ni > 0 and dv is not None:
            hist.append(Figure(value=round(min(1.0, abs(dv) / ni), 6), unit="pct",
                               source=SourceRef("statements", title=st.source, url=st.url, as_of=f"{y}-12-31", tier=1),
                               confidence=Confidence.HIGH, note=f"FY{y} dividends paid / net income"))
    sf = _derived(stable, "pct", f"1 - {_pc(gt)} terminal growth / {_pc(rs)} stable ROE", [g.evidence[0], roe.evidence[-1]]
                  if g.evidence and roe.evidence else [])
    n = ctx.years
    if hist:
        p0 = statistics.median([f.value for f in _recent(hist)])
        a = _A("payout_ratio", _ramp(p0, stable, n), "pct", "history_to_sustainable",
               f"The payout starts at the recent level ({_pc(p0)}) and moves to {_pc(stable)} by year {n}: in the "
               f"stable state a bank must retain enough to grow its book at terminal growth ({_pc(gt)}) on its stable "
               f"ROE ({_pc(rs)}), and pays out the rest.", _recent(hist) + [sf])
    else:
        a = _A("payout_ratio", [round(stable, 6)] * n, "pct", "sustainable",
               f"No dividends were read, so the payout is the sustainable level throughout ({_pc(stable)}: what is "
               f"left after retaining enough to grow at {_pc(gt)} on a {_pc(rs)} ROE).", [sf])
        a.flag("payout_not_read", Severity.REVIEW, "Dividends paid were not read from the cash flow statement; check the "
                                                   "payout against the bank's policy and capital plan.")
    return a


# ---------------------------------------------------------------------------------------------- the terminal year
def steady_state(aset, years: int | None = None, fixed: float | None = None, ronic: float | None = None) -> dict | None:
    """Make the last forecast year a steady state (Damodaran, stable growth): it reinvests what its growth needs and no
    more, g / RONIC of NOPAT, with the return on new capital at the cost of capital (excess returns fade to zero in
    perpetuity). Capex in the last year is set from that, net of the working capital the growth ties up, and never
    below D&A. Runs after the analyst and the reviewer, so their forecast keeps its path and only the end is made
    consistent; a value the user gave is left alone. Returns what it did, for the audit trail."""
    from . import rules as _RU
    keys = ("terminal_growth", "ebitda_margin", "da_pct_revenue", "capex_pct_revenue", "nwc_pct_revenue", "tax_rate")
    if any(aset.get(k) is None or aset[k].status == Status.MISSING for k in keys):
        return None
    cx = aset["capex_pct_revenue"]
    if cx.status == Status.USER:
        return None
    w = _RU._wacc_terminal(aset)                   # the terminal year earns the cost of capital it is valued at
    if w is None:
        return None
    g, m, da = aset["terminal_growth"].at(0), aset["ebitda_margin"].path[-1], aset["da_pct_revenue"].at(0)
    t, nwc = aset["tax_rate"].at(0), aset["nwc_pct_revenue"].at(0)
    nwc_e = getattr(aset["nwc_pct_revenue"], "_end", None)
    nwc = nwc_e if nwc_e is not None else nwc                     # the long-run level the user gave, if any (0 too)
    nopat = (m - da) * (1 - t)
    if nopat <= 0 or w <= g:
        return None
    r = max(float(ronic), w) if ronic else w       # the return on new capital: the cost of capital unless sourced higher
    need = g / r * nopat                           # reinvestment / revenue at RONIC
    wc = nwc * g / (1 + g)                         # the working capital that growth ties up, per unit of revenue
    # the floor: worn assets replaced at today's prices (D&A grown by terminal growth), and, when the fixed assets per
    # unit of revenue are known (fixed = net PP&E and right-of-use assets / revenue), the fixed capital growth needs
    # to keep that intensity: net capex of fixed * g / (1 + g) of revenue. Growth does not come with free assets.
    fx = fixed * g / (1 + g) if fixed and fixed > 0 else 0.0
    floor = max(da * (1 + g), da + fx)
    end = max(floor, da + need - wc)
    end = math.ceil(end * 1e6) / 1e6                # six places, as the sheet holds it, and never under the floor
    path = cx.path
    n = years or len(path)
    old = path[-1]
    at_floor = da + need - wc < floor
    if abs(end - old) < 1e-6:
        return {"capex_end": end, "changed": False, "floor": floor, "at_floor": at_floor}
    cx.value = _ramp(path[0], end, n)
    cx.low, cx.high = min(cx.value), max(cx.value)
    if not at_floor:
        note = (f" The last year is set to a steady state: it reinvests g / RONIC of NOPAT ({_pc(g)} / {_pc(r)} = "
                f"{need / nopat:.0%}), the return on new capital held at {_pc(r)}" + (" (sourced, above the cost of capital)" if r > w + 1e-9 else ", the cost of capital") + f", so capex is D&A "
                f"({_pc(da)}) plus {_pc(need)} of revenue less the {_pc(wc)} working capital takes ({_pc(end)}, was "
                f"{_pc(old)}).")
    elif fx and da + fx >= da * (1 + g):
        note = (f" The last year's capex is set at its floor ({_pc(end)}, was {_pc(old)}): D&A ({_pc(da)}) plus the "
                f"fixed capital growth needs to keep fixed assets at {_pc(fixed)} of revenue ({_pc(fixed)} x {_pc(g)} / "
                f"(1 + {_pc(g)}) = {_pc(fx)}). That reinvests more than a return equal to the cost of capital "
                "would need, so growth here earns below its cost of capital.")
    else:
        note = (f" The last year's capex is set at its floor ({_pc(end)}, was {_pc(old)}): D&A grown by terminal "
                "growth, the cost of replacing worn assets at today's prices.")
    cx.reason += note
    cx.flag("steady_state", Severity.INFO, f"Last-year capex {_pc(old)} -> {_pc(end)}: " + (
        "its floor, the fixed capital growth needs." if at_floor else
        "the terminal year reinvests what its growth needs at the return on new capital."))
    return {"capex_end": end, "was": old, "changed": True, "reinvestment_rate": need / nopat, "floor": floor,
            "at_floor": at_floor}
