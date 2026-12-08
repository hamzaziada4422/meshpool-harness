"""The comparison data a deck argues from: peers and their multiples, computed in code.

Root cause found 8 Dec 2026 (docs: /mnt/project-files/deck-diagnosis/diagnosis.md): research gathered the subject's own
filing and price only, so the synthesis had nothing to compare it with and every verdict was "own it, the cash is
fine". The hand-written synthesis-v4 deck that beat it argued "24x FCF against 36-37x for peers": a peer comparison.

peer_facts() proposes 4-5 listed peers (one model call; every ticker is then checked against the SEC ticker file, so an
invented one is dropped), pulls each peer's filed figures and market price with the same functions as the subject,
and computes per company price / free cash flow, free-cash-flow yield, operating margin and revenue growth, then the
peer median and the subject's discount or premium to it. Every number is arithmetic on cited facts and says how; a
model never writes one.
"""
from __future__ import annotations

import datetime as _dt
import re
import statistics
from typing import Callable

PROMPT = """Name the 4 or 5 closest listed competitors or comparables of {subject} for a valuation comparison: same
business model and end market, US-listed (a ticker the SEC knows), similar size where possible. Return JSON only:
{{"peers": [{{"name": str, "ticker": str, "why": str}}]}}"""


def propose(subject: str, ask: Callable[[str, str], dict], market: str = "") -> list[dict]:
    try:
        got = ask("You are an equity research associate choosing a comparable-company set.",
                  PROMPT.format(subject=subject) + (f"\nMarket: {market}" if market else ""))
    except Exception:  # noqa: BLE001 - no peers is a smaller deck, never a failed one
        return []
    out = []
    for p in (got.get("peers") if isinstance(got, dict) else None) or []:
        if isinstance(p, dict) and str(p.get("ticker") or "").strip():
            out.append({"name": str(p.get("name") or "").strip(), "ticker": str(p["ticker"]).strip().upper(),
                        "why": str(p.get("why") or "")[:160]})
    return out[:5]


def _by_company(facts: list[dict]) -> dict:
    by: dict[str, dict] = {}
    for f in facts:
        if f.get("company") and f.get("label") and isinstance(f.get("value"), (int, float)):
            slot = by.setdefault(f["company"], {})
            if f["label"] not in slot or (f.get("annual") and not slot[f["label"]].get("annual")):
                slot[f["label"]] = f
    return by


_PER = re.compile(r"for the period (\d{4}-\d\d-\d\d) to (\d{4}-\d\d-\d\d)")


def _flow(f: dict | None) -> tuple[float, bool] | None:
    """A flow's yearly value: as filed when it covers a year, else the filed period scaled to 365 days (True = scaled).
    Nine months of a seasonal business is an estimate, so a scaled figure is said to be scaled."""
    if not f or not isinstance(f.get("value"), (int, float)):
        return None
    if f.get("annual", True):
        return float(f["value"]), False
    m = _PER.search(f.get("text", ""))
    if not m:
        return None
    try:
        days = (_dt.date.fromisoformat(m.group(2)) - _dt.date.fromisoformat(m.group(1))).days
    except ValueError:
        return None
    return (float(f["value"]) * 365 / days, True) if days >= 60 else None


def metrics(facts: list[dict]) -> dict[str, dict]:
    """Per company: price / FCF, FCF yield, operating margin, revenue growth, each with the facts it came from."""
    out: dict[str, dict] = {}
    for co, c in _by_company(facts).items():
        fl = {k: _flow(c.get(k)) for k in ("operating cash flow", "capital expenditure", "revenue", "operating income")}
        g = lambda k: fl[k][0] if fl[k] else None   # noqa: E731
        sc = lambda *ks: " (nine-month figures scaled to a year)" if any(fl[k] and fl[k][1] for k in ks) else ""   # noqa: E731
        price, shares = c.get("share price", {}).get("value"), c.get("shares outstanding", {}).get("value")
        ocf, capex, rev, oi = g("operating cash flow"), g("capital expenditure"), g("revenue"), g("operating income")
        m: dict = {}
        if price and shares and ocf is not None and capex is not None and ocf - capex > 0:
            fcf, cap = ocf - capex, price * shares
            m["price / FCF"] = (cap / fcf, "x", f"market cap {cap / 1e9:,.1f}B / free cash flow {fcf / 1e9:,.2f}B"
                                + sc("operating cash flow", "capital expenditure"),
                                [c["share price"], c["shares outstanding"], c["operating cash flow"], c["capital expenditure"]])
            m["FCF yield"] = (fcf / cap * 100, "%", f"free cash flow {fcf / 1e9:,.2f}B / market cap {cap / 1e9:,.1f}B"
                              + sc("operating cash flow", "capital expenditure"), m["price / FCF"][3])
        if rev and oi is not None and rev > 0:
            m["operating margin"] = (oi / rev * 100, "%", f"operating income {oi / 1e9:,.2f}B / revenue {rev / 1e9:,.2f}B" + sc("operating income", "revenue"),
                                     [c["operating income"], c["revenue"]])
        gk = c.get("revenue 3-year growth")
        if gk:
            m["revenue growth"] = (gk["value"] * 100, "%", "3-year revenue CAGR, SEC XBRL", [gk])
        if m:
            out[co] = m
    return out


def comparison_facts(subject: str, facts: list[dict], no: int) -> list[dict]:
    """Derived facts: each peer's metrics, the peer median, and the subject's gap to it. Needs the subject and >= 2 peers."""
    mt = metrics(facts)
    subj = next((c for c in mt if subject and c.lower().startswith(subject.lower().split()[0])), None)
    if subj is None:
        return []
    peers = [c for c in mt if c != subj]
    out: list[dict] = []

    def add(co, label, text, srcs, value):
        out.append({"id": f"F{no + len(out)}", "research": True, "derived": True, "company": co, "label": label,
                    "value": value, "annual": True,
                    "text": f"{text} (computed: " + "; ".join(sorted({s['id'] for s in srcs if s.get('id')})) + ")"})
    for name in ("price / FCF", "FCF yield", "operating margin", "revenue growth"):
        vals = {c: mt[c][name] for c in [subj] + peers if name in mt[c]}
        for c, (v, unit, how, srcs) in vals.items():
            fmt = f"{v:.1f}x" if unit == "x" else f"{v:.1f}%"
            add(c, name, f"{c} {name} {fmt} = {how}", srcs, v)
        pv = [vals[c][0] for c in peers if c in vals]
        if subj in vals and len(pv) >= 2:
            med = statistics.median(pv)
            sv = vals[subj][0]
            rel = (sv / med - 1) * 100 if unit == "x" and med else sv - med
            word = "premium" if rel > 0 else "discount"
            amt = f"{abs(rel):.0f}%" if unit == "x" else f"{abs(rel):.1f} points"
            pf = f"{med:.1f}x" if unit == "x" else f"{med:.1f}%"
            add(subj, f"{name} vs peer median",
                f"{subj} {name} {sv:.1f}{'x' if unit == 'x' else '%'} against a peer median of {pf} "
                f"({len(pv)} peers: {', '.join(p for p in peers if p in vals)}): a {amt} {word}",
                [s for c in [subj] + peers if c in vals for s in vals[c][3]], rel)
            if len(pv) >= 4:                               # the median with the highest and lowest peer left out: a
                core = sorted(pv)[1:-1]                    # conclusion that only holds with an outlier is not one
                cm = statistics.median(core)
                crel = (sv / cm - 1) * 100 if unit == "x" and cm else sv - cm
                cpf = f"{cm:.1f}x" if unit == "x" else f"{cm:.1f}%"
                camt = f"{abs(crel):.0f}%" if unit == "x" else f"{abs(crel):.1f} points"
                add(subj, f"{name} vs peer median without outliers",
                    f"{subj} {name} {sv:.1f}{'x' if unit == 'x' else '%'} against a peer median of {cpf} with the highest "
                    f"({max(pv):.1f}) and lowest ({min(pv):.1f}) peer left out: a {camt} "
                    f"{'premium' if crel > 0 else 'discount'}; the call holds only if it has the same sign as the full median",
                    [s for c in [subj] + peers if c in vals for s in vals[c][3]], crel)
    return out


def peer_facts(subject: str, facts: list[dict], ask: Callable[[str, str], dict], no: int, *, market: str = "",
               xbrl=None, mkt=None, ticker_map: dict | None = None) -> tuple[list[dict], list[dict]]:
    """(new facts, the peers used). xbrl/mkt default to the research module's functions (tests inject stubs)."""
    from engines.forge import research as RS
    xbrl = xbrl or RS.xbrl_facts
    mkt = mkt or RS.market_facts
    new: list[dict] = []
    used: list[dict] = []
    for p in propose(subject, ask, market):
        if subject.lower() in (p["name"].lower(), p["ticker"].lower()):
            continue
        kw = {"ticker_map": ticker_map} if ticker_map else {}
        got = xbrl([p["ticker"]], no + len(new), **kw)
        if not got:                                      # not an SEC filer, or an invented ticker: not a peer
            continue
        new += got
        co = got[0].get("company") or p["name"]
        new += mkt([(co, p["ticker"])], no + len(new), rates=False)
        used.append(dict(p, company=co))
    for i, f in enumerate(new):
        f["id"] = f"F{no + i}"
    allf = facts + new
    new += comparison_facts(subject, allf, no + len(new))
    return new, used


LABELS = {"per_share": "DCF value per share", "wacc": "DCF WACC", "terminal_growth": "DCF terminal growth",
          "exit_multiple": "DCF exit multiple", "ev": "DCF enterprise value", "equity": "DCF equity value",
          "tv_share": "DCF terminal value share of EV", "price": "DCF reference share price"}


def workbook_facts(path: str, no: int, dcf_facts=None) -> list[dict]:
    """Every headline DCF figure as a fact read from the workbook's named cells (engines/valuation/facts.py), so a
    slide quotes the model, never a number the writer typed (a deck showed WACC 58.8% against the model's 9.57%).
    The writer and the consistency checks see them as ordinary derived facts with ids."""
    if dcf_facts is None:
        try:
            from engines.valuation.facts import dcf_facts
        except ImportError:                                  # the DCF facts module is not in this build
            return []
    try:
        got = dcf_facts(path)
    except Exception:  # noqa: BLE001
        return []
    out = []
    for key, label in LABELS.items():
        f = got.get(key)
        if f:
            out.append({"id": f"F{no + len(out)}", "research": True, "derived": True, "company": "DCF model",
                        "label": label, "value": f["value"],
                        "text": f"{label} {f['text']} (read from the workbook's named cell {f['cell']}; quote it as written)"})
    return out
