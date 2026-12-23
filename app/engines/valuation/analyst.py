"""The analyst: decides the forecast for this company and this ask, by judgement, on top of the evidence the research
gathered. The derivation rules (derive.py) give a baseline and the evidence; the references (the user's, the model
library) give the standard of reasoning, never a template to copy. Two DCFs of different businesses, or of the same
business for different asks (a lender's downside, a buyer's plan, a listed-equity view), should differ where the
business and the ask differ.

    decision = decide(aset, brief, context, client)    # {"status", "choices": {...}, "headline"}
    applied = apply(aset, decision, years)              # the choices that pass the guard rails; the rest recorded

What the analyst decides (the shapes the workbook can carry): first-year revenue growth (fading to terminal growth),
the EBITDA margin in the first and last forecast year, capex as a share of revenue in the first and last year, working
capital as a share of revenue, and the number of explicit forecast years (5 to 10).

Guard rails: the discount rate is not the analyst's to set (it stays evidence-bound and is held by the reviewer);
every choice needs a reason that names its evidence (E ids) or the business fact behind it; the last-year capex may
not fall below D&A; a margin outside the company's history and peers by more than MARGIN_BAND needs evidence cited;
growth above twice nominal GDP in year one needs a cited reason. A choice that fails stays out, and the analyst's view
is kept in the assumption's reason as the alternate that was weighed.
"""
from __future__ import annotations

import json

from .derive import _fade, _ramp
from .records import AssumptionSet, Severity, Status
from meshpool_harness.core import reply as RP

MARGIN_BAND = 0.05                 # a margin this far outside both history and peers needs cited evidence
YEARS = (5, 10)
TEMPERATURE = 0.4                  # judgement, not a fixed template: the same evidence can be read differently

SYSTEM = """You are the senior analyst who decides a DCF's forecast. The research has gathered the evidence and a
baseline set by mechanical rules. Your job is judgement: decide what fits THIS business and THIS ask. The baseline is
a starting point, not an answer; the reference material shows the standard of reasoning, not a template to copy.

Think about what the company does, where it is in its cycle, what the ask is for (a buyer's plan, a lender's downside,
a listed-equity view, a fairness opinion), and what the history and the evidence say. Then decide:
- growth_y1: revenue growth in the first forecast year (it then fades to terminal growth by the last year);
- margin_start, margin_end: EBITDA margin in the first and last forecast year;
- capex_start, capex_end: capex as a share of revenue in the first and last year (the last year at least D&A);
- nwc: trade working capital as a share of revenue (a level);
- years: explicit forecast years, 5 to 10 (longer when the business is far from a steady state).
For each, give a reason that names the evidence (E ids) or the business fact behind it, and say where you depart from
the baseline and why. Do not set the discount rate. Return ONLY JSON:
{"headline": "the view of the business in one sentence",
 "choices": {"growth_y1": {"value": number, "reason": str, "evidence": ["E1"]},
             "margin_start": {...}, "margin_end": {...}, "capex_start": {...}, "capex_end": {...},
             "nwc": {...}, "years": {"value": integer, "reason": str}}}"""


def enabled() -> bool:
    from engines.valuation import knobs     # a safe retry turns it off for its own build only
    return knobs.on("MH_VALUATION_ANALYST")


def decide(aset: AssumptionSet, brief: str, context: str, client, models: list | None = None) -> dict:
    """The analyst's choices; status 'not_run' when there is no client or no usable reply (the baseline stands)."""
    if client is None:
        return {"status": "not_run", "why": "no model client", "choices": {}}
    from . import refs as _refs
    from .review import _models, material
    text, _ = material(aset)
    std = "\n\n".join(f"--- {lab} ---\n{t}" for lab, t in _refs.texts(model_type=aset.route.get("model_type", ""),
                                                                       limit_chars=3500))
    user = (f"THE ASK (the user's words):\n{(brief or '(not given: value the company for a general purpose)').strip()[:2000]}"
            f"\n\nWHAT IS KNOWN ABOUT THE COMPANY:\n{(context or '').strip()[:3000]}"
            f"\n\nTHE EVIDENCE AND THE BASELINE:\n{text}\n\nTHE STANDARD OF REASONING (not a template):\n{std}")
    last = ""
    for m in models or _models():
        try:
            r = client.chat(model=m, messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
                            max_tokens=2500, temperature=TEMPERATURE, task_id="valuation-analyst",
                            extra={"response_format": {"type": "json_object"}})
            d = RP.read(r, {"headline": RP.TEXT,
                            "choices": {"*": RP.item(value=RP.REAL, reason=RP.TEXT, evidence=[RP.TEXT])}})
            if d is None:
                last = "no complete JSON in the reply"
                continue
            ch = d.get("choices") if isinstance(d.get("choices"), dict) else {}
            return {"status": "ok", "headline": d.get("headline", ""), "choices": ch, "model": m}
        except Exception as e:  # noqa: BLE001 - the next model, then the baseline stands
            last = str(e)[:200]
    return {"status": "not_run", "why": last or "no reply", "choices": {}}


def _num(c: dict | None):
    v = (c or {}).get("value")
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def apply(aset: AssumptionSet, decision: dict, years: int) -> dict:
    """Apply the choices that pass the guard rails. Returns {"years": n, "applied": [...], "refused": [...]}."""
    out = {"years": years, "applied": [], "refused": []}
    if decision.get("status") != "ok":
        return out
    ch = decision["choices"]
    from .review import material
    _, ev = material(aset)

    def cited(c):
        return [ev[e][1] for e in (c or {}).get("evidence") or [] if e in ev]

    def why(c, default=""):
        r = (c or {}).get("reason") or default
        return r.strip()

    def refuse(key, name, c, because):
        out["refused"].append((name, because))
        a = aset.get(key)
        if a is not None and c:
            a.reason += f" The analyst weighed {name} = {c.get('value')} ({why(c)}) but it was not used: {because}."
            a.flag("analyst_refused", Severity.INFO, f"Analyst's {name} not used: {because}.")
    n = years
    yv = _num(ch.get("years"))
    if yv is not None and YEARS[0] <= int(yv) <= YEARS[1]:
        n = int(yv)
        out["years"] = n
        out["applied"].append(("years", n, why(ch.get("years"))))
    tg = aset.get("terminal_growth")
    gt = tg.at(0) if tg is not None and tg.status != Status.MISSING else None
    ng = getattr(tg, "_nominal_gdp", gt) if tg is not None else None
    # growth: fades to terminal growth over n years
    g = aset.get("revenue_growth")
    c = ch.get("growth_y1")
    g1 = _num(c)
    if g is not None and gt is not None and g.status not in (Status.USER, Status.MISSING):
        if g1 is not None and -0.5 < g1 < 1.5 and (g1 <= 2 * max(ng or 0.01, 0.01) or cited(c)):
            g.value = _fade(g1, gt, n)
            g.method, g.reason = "analyst", f"{why(c)} It fades to terminal growth ({gt:.1%}) by year {n}."
            g.evidence += [e for e in cited(c) if e not in g.evidence]
            out["applied"].append(("growth_y1", g1, why(c)))
        else:
            if g1 is not None:
                refuse("revenue_growth", "first-year growth", c, "above twice nominal GDP growth with no evidence cited")
            g.value = _fade(g.path[0], gt, n)
    # margin path
    m = aset.get("ebitda_margin")
    if m is not None and m.status not in (Status.USER, Status.MISSING):
        hist = [e.value for e in m.evidence if e.source.source_id == "statements" and isinstance(e.value, float)]
        peer = getattr(m, "_industry", None)
        ref = hist + ([peer] if peer is not None else [])
        lo, hi = (min(ref) - MARGIN_BAND, max(ref) + MARGIN_BAND) if ref else (-1, 1)
        ms, me = _num(ch.get("margin_start")), _num(ch.get("margin_end"))
        if ms is not None and me is not None:
            ok = all(lo <= x <= hi or cited(ch.get(k)) for x, k in ((ms, "margin_start"), (me, "margin_end")))
            if ok and -0.5 < ms < 0.9 and -0.5 < me < 0.9:
                m.value = _ramp(ms, me, n)
                m.method = "analyst"
                m.reason = f"{why(ch.get('margin_start'))} By year {n}: {why(ch.get('margin_end'))}"
                for k in ("margin_start", "margin_end"):
                    m.evidence += [e for e in cited(ch.get(k)) if e not in m.evidence]
                out["applied"].append(("margin", (ms, me), m.reason))
            else:
                refuse("ebitda_margin", "margin path", ch.get("margin_start"),
                       "outside the company's history and peers with no evidence cited")
                m.value = _ramp(m.path[0], m.path[-1], n)
        else:
            m.value = _ramp(m.path[0], m.path[-1], n)
    # capex path, never below D&A in the last year
    cx, da = aset.get("capex_pct_revenue"), aset.get("da_pct_revenue")
    if cx is not None and cx.status not in (Status.USER, Status.MISSING):
        cs, ce = _num(ch.get("capex_start")), _num(ch.get("capex_end"))
        d = da.at(0) if da is not None and da.status != Status.MISSING else 0.0
        if cs is not None and ce is not None and 0 <= cs < 0.6 and 0 <= ce < 0.6:
            if ce + 1e-9 < d:
                refuse("capex_pct_revenue", "capex path", ch.get("capex_end"), f"the last year ({ce:.1%}) is below D&A ({d:.1%})")
                cx.value = _ramp(cx.path[0], cx.path[-1], n)
            else:
                cx.value = _ramp(cs, ce, n)
                cx.method = "analyst"
                cx.reason = f"{why(ch.get('capex_start'))} By year {n}: {why(ch.get('capex_end'))}"
                for k in ("capex_start", "capex_end"):
                    cx.evidence += [e for e in cited(ch.get(k)) if e not in cx.evidence]
                out["applied"].append(("capex", (cs, ce), cx.reason))
        else:
            cx.value = _ramp(cx.path[0], cx.path[-1], n)
    # working capital level
    w = aset.get("nwc_pct_revenue")
    wv = _num(ch.get("nwc"))
    if w is not None and w.status not in (Status.USER, Status.MISSING) and wv is not None:
        hist = [e.value for e in w.evidence if isinstance(e.value, float)]
        sh = [e.value for e in w.evidence if isinstance(e.value, float) and e.source.source_id == "statements"]
        floor_ok = not sh or wv >= 0.6 * min(sh) - 1e-9        # the same floor a typed answer meets, cited or not
        if -0.5 < wv < 1.5 and floor_ok and (not hist or min(hist) - 0.1 <= wv <= max(hist) + 0.1 or cited(ch.get("nwc"))):
            w.value, w.method, w.reason = round(wv, 6), "analyst", why(ch.get("nwc"))
            out["applied"].append(("nwc", wv, w.reason))
        else:
            refuse("nwc_pct_revenue", "working capital", ch.get("nwc"), "far from the company's history with no evidence cited")
    aset.checks["analyst"] = {"status": decision.get("status"), "headline": decision.get("headline", ""),
                              "applied": [a[0] for a in out["applied"]], "refused": out["refused"], "years": out["years"]}
    return out
