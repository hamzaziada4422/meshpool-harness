"""Read a DCF like a reviewer before a deck is written from it (0.0.39): audit it, stress it, find what the answer
rests on. The method is the one a strategy firm's valuation team uses: most of a deck's quality comes before any
slide, from finding the one assumption the value depends on and the level at which the answer flips.

    res = analyse(path)       # None when the workbook is not a DCF this can flex
    res["pages"]              # slide specs: the break-even page, the stress cases, the model findings (appendix)
    res["facts"]              # [{"id", "text", "source"}] for the storyline and the writers
    res["thesis"]             # one sentence: the value, the comparison and the condition it rests on

Everything is computed here from the workbook, with meshpool's own formula calculator (meshpool_harness/xl_eval.py):
an input is held at a value, every formula that depends on it is worked out again, and the value per share is read.
No model call writes a number. Works on meshpool's DCF kit (its defined names: dcf_per_share, ebitda_margin,
ebitda_margin_end, ebitda_margin_hist, dcf_wacc, terminal_growth, mc_price, scenario) and on any model that defines
the same names; anything else gets no pages and the deck is built as before.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

NEEDS = ("dcf_per_share", "ebitda_margin", "ebitda_margin_end")
FLAT_STEPS = 7                       # margins on the break-even chart


def _f(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _pct(x: float, d: int = 1) -> str:
    return f"{x * 100:.{d}f}%"


def _pp(x: float) -> str:
    v = abs(x) * 100
    return f"{v:.1f} percentage point{'s' if round(v, 1) != 1.0 else ''}"


class Model:
    """The workbook on the calculator, with what-if runs on its named inputs."""

    def __init__(self, path: str):
        import openpyxl

        from meshpool_harness import xl_eval as X
        self.path = path
        self.cut = False                 # a what-if run needed more depth than there is
        self.unread = set()              # names of the model whose value could not be worked out
        self.X = X
        self.wf = openpyxl.load_workbook(path)
        self.wv = openpyxl.load_workbook(path, data_only=True)
        self.c = X.Calc(self.wf, self.wv, fresh=True)

    def has(self, *names: str) -> bool:
        return all(n.upper() in self.c.names for n in names)

    def get(self, name: str):
        try:
            return self.c.name(name)
        except KeyError:
            return None
        except (self.X.Unsupported, self.X.XlError):
            self.unread.add(name)
            return None

    def num(self, name: str):
        return _f(self.get(name))

    def value(self, **held) -> float | None:
        """Value per share with the named inputs held at the given values (the rest as the model has them)."""
        self.c.reset()
        for n, v in held.items():
            if n.upper() not in self.c.names:
                return None
            sh, a = self.c.where(n)
            self.c.set(sh, a, v)
        try:
            return _f(self.c.name("dcf_per_share"))
        except (self.X.Unsupported, self.X.XlError):
            return None
        except RecursionError:
            self.cut = True
            return None
        finally:
            self.c.reset()


def _breakeven(m: Model, target: float, lo: float = 0.0, hi: float = 0.6) -> float | None:
    """The flat EBITDA margin (first and last forecast year alike) at which the value per share equals target."""
    f = lambda x: (m.value(ebitda_margin=x, ebitda_margin_end=x) or float("nan")) - target   # noqa: E731
    a, b = f(lo), f(hi)
    if any(math.isnan(x) for x in (a, b)) or a * b > 0:
        return None
    for _ in range(40):
        mid = (lo + hi) / 2
        fm = f(mid)
        if math.isnan(fm):
            return None
        if (fm < 0) == (a < 0):
            lo, a = mid, fm
        else:
            hi = mid
        if hi - lo < 1e-5:
            break
    return (lo + hi) / 2


def _case_notes(cases: list, cur: str, prov: str, whole: bool = True) -> list[dict]:
    """What the stress bars mean, as differences from the base case (never a bar's value read back). whole: every case
    was worked out, so the largest one is known."""
    base = cases[0][1]
    swing = {}
    for lab, v in cases[1:]:
        key = lab.split(" ")[0] if not lab.startswith(("Bull", "Bear")) else "Scenario"
        swing.setdefault(key, []).append(v - base)
    out = []
    order = sorted(swing.items(), key=lambda kv: -max(abs(x) for x in kv[1]))
    for key, ds in order[:3]:
        lead = {"Margin": "Margin moves it most" if whole and key == order[0][0] else "Margin",
                "WACC": "WACC", "Terminal": "Terminal growth", "Scenario": "The scenarios"}.get(key, key)
        if whole and key == order[0][0] and key != "Margin":
            lead += " moves it most"
        span = " and ".join(f"{'+' if d >= 0 else '-'}{_money(abs(d), cur)}" for d in sorted(ds, reverse=True))
        out.append({"text": f"**{lead}:** {span} a share against the base case", "prov": [prov]})
    return out


def _money(v: float, cur: str) -> str:
    sym = {"USD": "$", "$": "$", "EUR": "€", "GBP": "£"}.get(cur, "")
    return f"{sym}{v:,.2f}" if sym else f"{cur} {v:,.2f}"


def _cur(m: Model) -> str:
    c = str(m.get("dcf_currency") or "").strip().upper()
    return c if len(c) == 3 and c.isalpha() else "$"


def analyse(path: str) -> dict | None:
    """The audit, the stress cases and the break-even of a DCF workbook, or None when it cannot be flexed here."""
    from meshpool_harness import checks
    from meshpool_harness import xl_eval as X
    name = Path(path).name
    try:
        m = Model(path)
        if not m.has(*NEEDS):
            return None
    except Exception:  # noqa: BLE001 - not a workbook that opens: the deck is built as before
        return None
    try:
        res = X.deep(lambda: _analyse(m))
    except Exception:  # noqa: BLE001 - no stress pages, and the reply says so
        res = None
    if res is None or m.cut or res["lost"]:
        checks.not_checked("model_review", "how the value moves with the model's inputs, so pages on it are missing or incomplete",
                           "not all of the model could be worked out here", name)
    elif any(json.loads(r["subject"]).get("kind") == "model_review" for r in checks._latest_details(checks.current(), "not_checked")):
        checks.passed("model_review", "how the value moves with the model's inputs", None, name)     # an earlier try had failed
    return res


def _analyse(m: Model) -> dict | None:
    base = m.value()
    m0, m1, hist = m.num("ebitda_margin"), m.num("ebitda_margin_end"), m.num("ebitda_margin_hist")
    if base is None or m0 is None or m1 is None:
        return None
    cur = _cur(m)
    price = m.num("mc_px") if m.num("mc_px") is not None else m.num("mc_price")
    name = Path(m.path).name
    src = f"{name}, worked out from the model's own formulas"
    facts: list[dict] = []

    def fact(text: str) -> str:
        fid = f"MS{len(facts) + 1}"
        facts.append({"id": fid, "text": text, "source": src})
        return fid

    f_base = fact(f"DCF value per share, base case: {_money(base, cur)}")
    f_price = fact(f"Market price: {_money(price, cur)} per share") if price else None
    gap = (base / price - 1) if price else None
    if gap is not None:
        fact(f"The DCF value is {abs(gap) * 100:.0f}% {'above' if gap > 0 else 'below'} the market price")

    # ---- step 2: audit (where the forecast starts against the latest actual; what is set to zero; dates)
    findings: list[dict] = []
    if hist is not None:
        d0 = m0 - hist
        fact(f"EBITDA margin: last reported year {_pct(hist)}, first forecast year {_pct(m0)}, last forecast year "
             f"{_pct(m1)}")
        if abs(d0) >= 0.003:
            findings.append({"effect": "High" if abs(d0) >= 0.01 else "Medium", "where": "Inputs",
                             "finding": f"The forecast starts at a {_pct(m0)} EBITDA margin, {_pp(d0)} "
                                        f"{'above' if d0 > 0 else 'below'} the last reported {_pct(hist)}"})
        if m1 < min(m0, hist) - 0.003:
            findings.append({"effect": "High", "where": "Inputs",
                             "finding": f"The margin falls to {_pct(m1)} by the last forecast year, below anything "
                                        f"in the model's history ({_pct(hist)} last year)"})
    ex = m.num("dcf_per_share_exit")
    if ex and base and abs(ex / base - 1) > 0.25:
        findings.append({"effect": "High", "where": "DCF",
                         "finding": f"The two terminal methods disagree: {_money(base, cur)} (perpetuity growth) "
                                    f"against {_money(ex, cur)} (exit multiple)"})
    zero = [lab for n, lab in (("lease_liabilities", "lease liabilities"), ("minority_interest", "minority interests"),
                                ("nci", "minority interests"), ("associates", "associates"),
                                ("investments", "financial investments")) if m.has(n) and m.num(n) == 0]
    if zero:
        findings.append({"effect": "Medium", "where": "Inputs",
                         "finding": "Set to zero in the equity bridge: " + ", ".join(dict.fromkeys(zero))})
    vd, fy = m.get("valuation_date"), m.get("fy_end")
    if hasattr(vd, "year") and hasattr(fy, "year"):
        months = (vd.year - fy.year) * 12 + vd.month - fy.month
        if months >= 6:
            findings.append({"effect": "Low", "where": "Inputs",
                             "finding": f"The balance sheet is from {fy:%B %Y}, {months} months before the "
                                        f"valuation date of {vd:%B %Y}"})
    mc = m.get("mastercheck")
    if isinstance(mc, str) and mc.upper() not in ("OK", "PASS", "TRUE"):
        findings.append({"effect": "High", "where": "Checks", "finding": f"The model's master check reads {mc}"})
    for fd in findings:
        fact("Model finding: " + fd["finding"])

    # ---- step 3: stress the answer, then the break-even of the driver it rests on
    cases, lost = [("Base case", base)], 0       # lost: cases that could not be worked out

    def case(lab: str, **held) -> None:
        nonlocal lost
        v = m.value(**held)
        if v is None:
            lost += 1
        elif "scenario" not in held or abs(v - base) > 1e-6:
            cases.append((lab, v))

    if hist is not None:
        case(f"Margin held at {_pct(hist)}", ebitda_margin=hist, ebitda_margin_end=hist)
    w = m.num("dcf_wacc")
    if w is not None and m.has("dcf_wacc"):
        wt = m.num("dcf_wacc_t")
        for dw in (0.01, -0.01):
            held = {"dcf_wacc": w + dw}
            if wt is not None:
                held["dcf_wacc_t"] = wt + dw
            case(f"WACC {'+' if dw > 0 else '-'}1 percentage point", **held)
    g = m.num("terminal_growth")
    if g is not None:
        for dg in (0.005, -0.005):
            case(f"Terminal growth {'+' if dg > 0 else '-'}0.5 percentage point", terminal_growth=g + dg)
    if m.has("scenario"):
        for k, lab in ((2, "Bull scenario"), (3, "Bear scenario")):
            case(lab, scenario=k)
    lost += sum(n for given, n in (("ebitda_margin_hist", 1), ("dcf_wacc", 2), ("terminal_growth", 2)) if given in m.unread)
    for lab, v in cases[1:]:
        fact(f"Stress case, {lab.lower()}: {_money(v, cur)} per share")

    # the value per share at flat margins, and the slope
    centre = hist if hist is not None else m0
    be = _breakeven(m, price) if price else None
    lo_m = min(m1, centre) - 0.01
    hi_m = max(m0, centre, be if be is not None and be < centre + 0.08 else centre) + 0.01
    step = 0.005 if hi_m - lo_m <= 0.04 else 0.01 if hi_m - lo_m <= 0.09 else 0.02
    k0, k1 = math.floor((lo_m - centre) / step), math.ceil((hi_m - centre) / step)
    grid = [round(centre + k * step, 4) for k in range(k0, k1 + 1) if centre + k * step > 0.002][:10]
    flat = [(x, m.value(ebitda_margin=x, ebitda_margin_end=x)) for x in grid]
    flat = [(x, v) for x, v in flat if v is not None]
    slope = None
    if len(flat) >= 2:
        (x0, v0), (x1, v1) = flat[0], flat[-1]
        slope = (v1 - v0) / ((x1 - x0) * 1000) if x1 > x0 else None      # per 0.1 percentage point
    f_slope = f_be = None
    if slope:
        f_slope = fact(f"Each 0.1 percentage point of flat EBITDA margin moves the value by about {_money(abs(slope), cur)} a share")
    if be is not None:
        f_be = fact(f"At a flat EBITDA margin of {_pct(be)}, the DCF value equals the market price of {_money(price, cur)}")

    # ---- the governing thought this analysis supports
    if price and be is not None:
        thesis = (f"At {_money(base, cur)}, the DCF value sits {abs(gap) * 100:.0f}% {'above' if gap > 0 else 'below'} "
                  f"the market price of {_money(price, cur)}, and the answer rests on EBITDA margin: "
                  + (f"the value stays above the price only while margin holds above {_pct(be)}" if gap > 0 else
                     f"the price needs a margin of {_pct(be)} held for the whole forecast")
                  + (f", against {_pct(hist)} last year" if hist is not None else ""))
    elif price:
        thesis = (f"At {_money(base, cur)}, the DCF value sits {abs(gap) * 100:.0f}% "
                  f"{'above' if gap > 0 else 'below'} the market price of {_money(price, cur)}")
    else:
        thesis = f"The DCF values the shares at {_money(base, cur)}"
    fact("Governing thought (computed): " + thesis)

    pages = []
    if len(flat) >= 4 and slope:
        cats = [_pct(x) for x, _ in flat]
        vals = [round(v, 2) for _, v in flat]
        hi_cats = [_pct(x) for x, _ in flat if hist is not None and abs(x - hist) < 1e-6]
        title = (f"The equity is a bet on margin: each 0.1 percentage point of EBITDA margin is worth about "
                 f"{_money(abs(slope), cur)} a share")
        bullets = []
        if be is not None:
            bullets.append({"text": f"**Break-even:** the market price of {_money(price, cur)} needs a flat margin of "
                                    f"{_pct(be)}" + (f", {_pp(be - hist)} {'above' if be > hist else 'below'} last "
                                                     f"year's {_pct(hist)}" if hist is not None else ""),
                            "prov": [f_be]})
        if hist is not None:
            v_h = next((v for x, v in flat if abs(x - hist) < 1e-6), None)
            if v_h is not None:
                bullets.append({"text": f"**Last year's margin held:** {_money(v_h, cur)} a share, against "
                                        f"{_money(base, cur)} in the base case, which takes margin from {_pct(m0)} to "
                                        f"{_pct(m1)}", "prov": [f_base]})
        pages.append({"archetype": "column_trend", "fixed": True, "rank": 0.5, "section": "Risks", "layout": "side",
                      "title": title, "title_prov": [f_slope],
                      "subtitle": f"Value per share, {cur if cur != '$' else 'USD'}, at a flat EBITDA margin; all "
                                  "other inputs as in the model",
                      "chart": {"kind": "column", "categories": cats, "unit": cur, "decimals": 2,
                                "series": [{"name": "Value per share", "values": vals}],
                                "highlight_categories": hi_cats,
                                **({"value_line": {"value": round(price, 2),
                                                   "label": f"Market price {_money(price, cur)}"}} if price else {})},
                      "takeaway": {"text": "Small moves in margin swing the equity value"},
                      "bullets": bullets[:3],
                      "source": {"text": f"{name}; each case worked out from the model's own formulas",
                                 "prov": [f_base] + ([f_price] if f_price else [])}})
    if len(cases) >= 4:
        ordered = [cases[0]] + sorted(cases[1:], key=lambda c: -c[1])
        below = [lab for lab, v in ordered if price and v < price]
        every, here, them = ("Every stress case leaves", "", "stress cases") if not lost else (       # it speaks for no other
            f"All {len(ordered)} cases shown leave", " shown", f"{len(ordered)} cases shown")
        title = ((f"{every} the value below the market price of {_money(price, cur)}"
                  if len(below) == len(ordered) else
                  f"No stress case lifts the value to the market price of {_money(price, cur)}" if not any(
                      v >= price for _, v in ordered) else
                  f"{len(below)} of {len(ordered)} cases{here} leave the value below the market price of {_money(price, cur)}")
                 if price else f"The value per share runs from {_money(min(v for _, v in ordered), cur)} to "
                               f"{_money(max(v for _, v in ordered), cur)} across the {them}")
        pages.append({"archetype": "bar_takeaway", "fixed": True, "rank": 2.5, "section": "Risks", "layout": "side", "title": title,
                      "title_prov": [f_base],
                      "subtitle": f"Value per share by case, {cur if cur != '$' else 'USD'}; one input changed at a time"
                                  + (f"; {lost} more could not be worked out" if lost else ""),
                      "chart": {"kind": "bar", "categories": [c[0] for c in ordered], "unit": cur, "decimals": 2,
                                "series": [{"name": "Value per share", "values": [round(c[1], 2) for c in ordered]}],
                                "highlight_categories": ["Base case"],
                                **({"value_line": {"value": round(price, 2),
                                                   "label": f"Market price {_money(price, cur)}"}} if price else {})},
                      "takeaway": {"text": "Which inputs move the answer, and how far"},
                      "bullets": _case_notes(cases, cur, f_base, not lost),
                      "source": {"text": f"{name}; each case worked out from the model's own formulas",
                                 "prov": [f_base]}})
    if findings:
        rank = {"High": 0, "Medium": 1, "Low": 2}
        rows = [[fd["effect"], fd["where"], fd["finding"]] for fd in sorted(findings, key=lambda x: rank[x["effect"]])]
        pages.append({"archetype": "table_focus", "fixed": True, "rank": 5.5, "section": "Model review",
                      "title": f"The model review found {len(findings)} point{'s' if len(findings) != 1 else ''} to "
                               "settle before the value is relied on",
                      "subtitle": "Model review, ranked by effect on the value",
                      "table": {"columns": ["Effect", "Where", "Finding"], "rows": rows, "keep_table": True,
                                "highlight_rows": [0], "size": 12},
                      "takeaway": {"text": _review_takeaway(findings, base, cur)},
                      "source": {"text": f"{name}; review of the model's inputs and outputs", "prov": [f_base]}})
    return {"pages": pages, "facts": facts, "thesis": thesis, "cases": cases, "lost": lost, "breakeven": be, "slope": slope,
            "findings": findings, "base": base, "price": price}


def _review_takeaway(findings: list, base, cur: str) -> str:
    """The so-what of the model review: which points to settle first, and what they bear on (0.0.40: it said only
    "Each finding names where it sits in the model", which the table already shows)."""
    high = sum(1 for fd in findings if fd.get("effect") == "High")
    if not high:
        return "No finding bears heavily on the value; the points below are housekeeping"
    what = f"the {_money(base, cur)} value" if base else "the value"
    return (f"Settle the {high} high-effect point{'s' if high != 1 else ''} first: "
            f"{'they bear' if high != 1 else 'it bears'} most on {what}")


def brief_note(res: dict) -> str:
    """What the storyline is told about the model before it plans: the answer, what it rests on, what to fix."""
    lines = ["MODEL REVIEW (computed from the workbook before planning; build the storyline on it):",
             f"- Governing thought: {res['thesis']}. Lead the executive summary with it: the number, the comparison "
             "and the condition the answer rests on.",
             "- Never lead with the most flattering number: a cross-check or method the review flags as weak stays "
             "beside the DCF, not above it."]
    if res.get("slope"):
        lines.append("- The risks section states the sensitivity in one unit a decision maker remembers (the value "
                     "per 0.1 percentage point of margin) and turns the break-even into a gate: the metric, the "
                     "threshold, when to check it.")
    if res.get("findings"):
        lines.append(f"- {len(res['findings'])} model findings go in the appendix table (already drawn); the "
                     "high-effect ones also become next steps.")
    return "\n".join(lines)
