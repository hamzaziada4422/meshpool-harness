"""Judgement against examples: a reviewer holds the assumption set (and a preview of what the model makes of it) to
the user's reference valuations, and the gaps go back for rework. Rules (rules.py) are the guard rails; this is the
core: is each number argued the way the references argue theirs?

    rv = review(aset, preview, client)              # {"status", "overall", "issues": [...], "headline"}
    changed = rework(aset, rv)                      # applies what the evidence supports, flags the rest
    rounds = review_loop(aset, preview_fn, client)  # review -> rework -> rules, up to MAX_ROUNDS

Guard rails on rework: the reviewer may revise a value only by citing evidence already gathered (E ids in the
material) and only to a value inside the range of that evidence; anything else (a new source to find, a judgement it
cannot back with the evidence in hand) becomes a visible flag on the assumption. No number enters the model from the
reviewer's own memory.
"""
from __future__ import annotations

import json
import os

from . import refs as _refs
from . import rules as _rules
from .records import AssumptionSet, Severity, Status
from meshpool_harness.core import reply as RP

MAX_ROUNDS = 2
PASS = 7                           # the reviewer's overall score (1-10) at which the loop stops
SYSTEM = """You are the valuation partner who signs off a DCF before it goes to a client. You hold every assumption to
THE STANDARD: the material below: the user's own reference valuations first, then the model library (the patterns
mined from the best free worked models and the specification of this company's model type), an excerpt of that
type's benchmark workbook, and a synthetic exemplar. Study how they build and argue each number: a sourced basis, a
stated reason, the alternates weighed, the cross-check, the structure the model type calls for. Never copy their
numbers, and do not ask for a template: judge whether each choice fits THIS business and THIS ask.

For the assumption set you are given, find where it falls short of the standard: a value with a thin or single
basis, a reason that does not explain the choice, an alternate that should have been weighed, numbers that do not fit
together (growth against inflation and rates, margin against peers, capex against growth, terminal value share), or
an output that contradicts the market evidence without an argued reason.

You may propose a revised value ONLY by citing evidence ids from the material (E1, E2, ...) and only a value within
the range those figures span. Otherwise say what research or argument is missing. Return ONLY JSON:
{"overall": 1-10, "headline": "one line",
 "issues": [{"key": "assumption key or 'model'", "severity": "block" | "review" | "info", "problem": "plain sentence",
             "fix": "the concrete fix", "value": number or null, "evidence": ["E3", ...]}]}
Score 8 or more only when every material assumption would pass the reference's standard."""


def material(aset: AssumptionSet, preview: dict | None = None) -> tuple:
    """(text for the reviewer, {E id: (key, Figure)}). Each assumption with its value, method, reason, flags and the
    evidence behind it, numbered so the reviewer can cite it."""
    ev, lines = {}, []
    n = 0
    c = aset.company
    lines.append(f"Company: {c.name} | country {c.country or '?'} | currency {c.currency or '?'} | industry "
                 f"{c.industry or '?'} | valuation path: {aset.route.get('path', 'fcff')}")
    if getattr(aset, "_brief", ""):
        lines.append(f"The ask (the user's words): {aset._brief[:1500]}")
    if aset.checks.get("analyst", {}).get("headline"):
        lines.append(f"The analyst's view of the business: {aset.checks['analyst']['headline']}")
    lines.append("House policy (decided by the owner, not an error to raise): the risk-free rate is today's local "
                 "government bond yield less the sovereign default spread, in every country. Judge whether the rest of "
                 "the model is consistent with it (near-term growth carrying today's inflation).")
    rf_a, crp_a = aset.assumptions.get("risk_free"), aset.assumptions.get("country_risk_premium")
    if rf_a is not None and isinstance(rf_a.value, (int, float)) and crp_a is not None \
            and isinstance(crp_a.value, (int, float)) and crp_a.value:
        # one risk-free rate: the reviewer quoted the 16.1% component while the Cover showed 25.8% (CI Capital, 11 Dec 2026)
        wb = rf_a.value + crp_a.value
        # The cost of debt is judged against the government's own borrowing rate, not this cell: the country risk
        # premium is the equity's. Telling the reviewer otherwise made it call a correctly built cost of debt
        # "impossible", the first Cover point of both real-model runs (Edita, Juhayna, 11 Dec 2026).
        gov = next((e.value for e in rf_a.evidence[1:2] if isinstance(e.value, (int, float))
                    and rf_a.method == "local_bond_less_default_spread"), None)
        floor = (f"the government's own borrowing rate ({gov:.2%}, the local bond yield)" if gov else
                 "the government's own borrowing rate ([risk_free] plus the sovereign default spread)")
        lines.append(f"The risk-free rate cell on the workbook's Inputs and Cover is {wb:.2%}: [risk_free] "
                     f"{rf_a.value:.2%} plus [country_risk_premium] {crp_a.value:.2%}. The country risk premium is "
                     "added to the cost of equity only. Quote that rate when you judge the cost of equity. Judge the "
                     f"cost of debt against {floor} plus a company default spread: a cost of debt under {wb:.2%} but "
                     "at or above that floor is correct, not an error.")
    rt_a, ct_a = aset.assumptions.get("terminal_risk_free"), aset.assumptions.get("terminal_country_risk_premium")
    why_t = []
    if rt_a is not None and rt_a.method == "long_run_inflation":
        why_t.append("[terminal_risk_free]: the risk-free rate on long-run inflation (today's rate carries today's)")
    if ct_a is not None and ct_a.method == "through_cycle_average" and crp_a is not None:
        why_t.append("[terminal_country_risk_premium]: the country risk premium at the country's own average since 2012 "
                     "rather than today's rating for ever")
    if why_t:
        # Edita's reviewer called the step from today's WACC to the terminal one "not justified" and made it the
        # second Cover point (11 Dec 2026): the step is the method, each part sourced on its own line below
        lines.append("The terminal WACC is below today's by design, and the discount rate moves to it by the last "
                     "forecast year: " + "; ".join(why_t) + ". Do not raise the step itself as an error; judge whether "
                     "each part's evidence supports it.")
    for k, a in aset.assumptions.items():
        if a.status == Status.MISSING:
            lines.append(f"\n[{k}] MISSING: {a.reason}")
            continue
        v = a.value if not isinstance(a.value, list) else [round(x, 4) for x in a.value]
        lines.append(f"\n[{k}] = {v} ({a.unit}); method {a.method}; confidence {a.confidence.value}; status "
                     f"{a.status.value}\n  reason: {a.reason}")
        for f in a.flags:
            lines.append(f"  flag {f.severity.value}: {f.message}")
        for e in a.evidence:
            n += 1
            eid = f"E{n}"
            ev[eid] = (k, e)
            val = round(e.value, 6) if isinstance(e.value, float) else e.value
            lines.append(f"  {eid}: {val} ({e.unit}) {e.note} | {e.source.publisher or e.source.source_id}, "
                         f"{e.source.as_of or 'undated'}")
    for f in aset.flags:
        lines.append(f"\nmodel flag {f.severity.value}: {f.message}")
    if preview:
        lines.append("\nWhat the model makes of these inputs: " + json.dumps(preview, default=str)[:1500])
    return "\n".join(lines), ev


def _models() -> list:
    try:
        from meshpool_harness import config as C
        m = os.environ.get("MH_VALUATION_MODEL") or os.environ.get("MH_MODEL") or C.read().get("MH_MODEL")
    except Exception:  # noqa: BLE001
        m = None
    return [m or "deepseek-v4.1-flash"]


def review(aset: AssumptionSet, preview: dict | None, client, models: list | None = None) -> dict:
    """The reviewer's verdict. Never raises: no client, or a reply that is not JSON, gives status 'not_run'."""
    if client is None:
        return {"status": "not_run", "why": "no model client", "issues": []}
    text, _ = material(aset, preview)
    std = "\n\n".join(f"--- {lab} ---\n{t}" for lab, t in _refs.texts(model_type=aset.route.get("model_type", ""),
                                                                       fetch=benchmarks_on()))
    user = f"THE STANDARD (reference valuations):\n{std}\n\nTHE ASSUMPTION SET TO REVIEW:\n{text}"
    last = ""
    for m in models or _models():
        try:
            r = client.chat(model=m, messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
                            max_tokens=2500, temperature=0.1, task_id="valuation-review",
                            extra={"response_format": {"type": "json_object"}})
            d = RP.read(r, {"headline": RP.TEXT, "issues": [{"key": RP.TEXT, "problem": RP.TEXT, "fix": RP.TEXT,
                                                              "evidence": [RP.TEXT], "severity": RP.TEXT}]})
            if d is None:
                last = "no complete JSON in the reply"
                continue
            issues = [i for i in d.get("issues") or [] if isinstance(i, dict) and i.get("problem")]
            return {"status": "ok", "overall": d.get("overall"), "headline": d.get("headline", ""), "issues": issues,
                    "model": m}
        except Exception as e:  # noqa: BLE001 - the next model, then not run
            last = str(e)[:200]
    return {"status": "not_run", "why": last or "no reply", "issues": []}


RATE_KEYS = ("risk_free", "terminal_risk_free", "equity_risk_premium", "beta_unlevered", "beta_levered",
             "country_risk_premium", "terminal_country_risk_premium", "debt_weight", "cost_of_debt", "exit_multiple")


def rework(aset: AssumptionSet, rv: dict) -> list:
    """Apply the reviewer's issues within the guard rails. Returns the keys whose value changed."""
    if rv.get("status") != "ok":
        return []
    _, ev = material(aset)
    changed = []
    for i in rv.get("issues") or []:
        key = i.get("key")
        a = aset.get(key) if isinstance(key, str) else None
        sev = {"block": Severity.REVIEW, "review": Severity.REVIEW}.get(str(i.get("severity")), Severity.INFO)
        msg = f"Reviewer: {i.get('problem')}" + (f" Fix: {i['fix']}" if i.get("fix") else "")
        # evidence counts only from the assumption's own figures, in its own unit; the discount rate's inputs are
        # never moved in review, and terminal growth only downward (it is capped where it was derived)
        cited = [ev[e][1] for e in i.get("evidence") or [] if e in ev and ev[e][0] == key
                 and isinstance(ev[e][1].value, (int, float)) and getattr(ev[e][1], "unit", None) == getattr(a, "unit", None)]
        val = i.get("value")
        if key in RATE_KEYS or (key in ("terminal_growth",) and isinstance(val, (int, float)) and a is not None
                                and not isinstance(a.value, list) and val > a.value) or \
                (key == "tax_rate" and isinstance(val, (int, float)) and a is not None
                 and not isinstance(a.value, list) and val < a.value):
            cited = []                      # tax is a combined rate (statutory and profit share): never cut in review
        if a is not None and a.status != Status.USER and isinstance(val, (int, float)) and cited and \
                not isinstance(a.value, list):
            lo, hi = min(c.value for c in cited), max(c.value for c in cited)
            if lo - 1e-9 <= val <= hi + 1e-9 and abs(val - a.value) > 1e-9:
                old = a.value
                a.value = round(float(val), 6)
                a.reason = f"{a.reason} Revised in review from {old:.4g} to {a.value:.4g}: {i.get('fix') or i['problem']}"
                for c in cited:
                    if c not in a.evidence:
                        a.evidence.append(c)
                a.flag("revised_in_review", Severity.INFO, msg)
                changed.append(key)
                continue
        if a is not None:
            a.flag("reviewer", sev, msg)
        else:
            aset.flags.append(_rules.Flag("reviewer", sev, msg))
    return changed


def review_loop(aset: AssumptionSet, preview_fn, client, yardsticks=None, models: list | None = None) -> list:
    """Review, rework, re-check the rules; again while the score is under PASS and the last round changed something.
    preview_fn(aset) -> dict of model outputs (or None). Returns the rounds for the audit trail."""
    from . import budget
    rounds = []
    j = budget.current()
    # a rebuild inside one job (a partner round) moved only the inputs it answered: one review round is enough there
    limit = 1 if j is not None and j.builds > 1 else MAX_ROUNDS
    for _ in range(limit):
        why = budget.spent()
        if why:                                  # the job's budget is used: the model stands as reviewed so far
            rounds.append({"status": "not_run", "overall": None, "headline": "", "issues": 0, "changed": [],
                           "why": why})
            budget.note(f"The reference review was cut short: {why}.")
            break
        rv = review(aset, preview_fn(aset) if preview_fn else None, client, models)
        changed = rework(aset, rv)
        rounds.append({"status": rv.get("status"), "overall": rv.get("overall"), "headline": rv.get("headline", ""),
                       "issues": len(rv.get("issues") or []), "changed": changed, "why": rv.get("why", "")})
        if changed and yardsticks is not None:
            _rules.recheck(aset, yardsticks)
        score = rv.get("overall")
        if rv.get("status") != "ok" or not changed or (isinstance(score, (int, float)) and score >= PASS):
            break
    aset.checks["review"] = rounds
    return rounds


def benchmarks_on() -> bool:
    """Download the model type's benchmark workbook for the reviewer (once, kept on this computer): on unless
    MH_VALUATION_BENCHMARKS=0 (tests) or the internet is off (the offline guard refuses the download)."""
    return os.environ.get("MH_VALUATION_BENCHMARKS", "1") != "0"


def enabled() -> bool:
    from engines.valuation import knobs     # a safe retry turns it off for its own build only
    # 0.0.33: off unless MH_VALUATION_REVIEW=1 (the builder does the work; the reviewer rounds are not the default)
    return os.environ.get("MH_VALUATION_REVIEW", "0") == "1" and knobs.on("MH_VALUATION_REVIEW")
