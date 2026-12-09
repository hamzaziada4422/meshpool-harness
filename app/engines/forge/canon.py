"""One value per quantity. Facts from many pages state the same quantity differently (96.5, 96.6 and 97 percent of Earth's water is
ocean; a share count of 1,088 m on one page and 1,003 m on another). The canonical table fixes, once and before the writer starts,
the value of each quantity that appears more than once, from the best primary source; the writer is given only that table, and a check
finds any rejected value left on a page."""
from __future__ import annotations

import json
import re

ASK = ("You are the analyst who decides which number to trust. The research file holds facts, often from different sources, that state "
       "the same quantity (same entity, measure, unit, period) with different values, or the quantity more than once. For each such "
       "quantity weigh the 2-3 candidate sources like a careful analyst: primary over secondary (agency, filing, issuer, the study itself "
       "over a news site, aggregator or wiki), the latest period, the definition that matches how the deck uses it. Pick ONE value, say in "
       "one line why that source is the most reliable, and list the others as rejected. Name the deck's currency (one) from the facts "
       "and request; figures in another currency must be converted, with the rate and date stated. Skip quantities that appear once. "
       'ONLY JSON: {"currency":"EUR","quantities":[{"key":"ocean_share_pct","label":"share of Earth\'s water held by the oceans","unit":"%",'
       '"value":"96.5","from":"F12","why":"USGS states it; the others round or cite blogs","rejected":["96.6","97"]}]}')


def build(chat, facts: list[dict], max_facts: int = 120) -> dict:
    """chat(system, user, max_tokens) -> str. {} when it cannot be built (the deck is then written as before)."""
    try:
        lines = "\n".join(f"{f.get('id')}: {str(f.get('text'))[:230]}" for f in facts[:max_facts] if re.search(r"\d", str(f.get("text"))))
        txt = chat(ASK, lines, 3500)
        m = re.search(r"\{.*\}", str(txt), re.S)
        got = json.loads(m.group(0)) if m else {}
        qs = [q for q in got.get("quantities") or [] if isinstance(q, dict) and q.get("key") and q.get("value")]
        return {"currency": str(got.get("currency") or ""), "quantities": qs[:40]}
    except Exception:  # noqa: BLE001
        return {}


def block(canon: dict) -> str:
    if not canon or not (canon.get("quantities") or canon.get("currency")):
        return ""
    rows = [f"- {q['label'] if q.get('label') else q['key']}: {q['value']} {q.get('unit', '')} (from {q.get('from', '?')}: {q.get('why', 'the most reliable source')})"
            for q in canon.get("quantities") or []]
    cur = f"\nDECK CURRENCY: {canon['currency']}. Show every money figure in it; a conversion states the rate and its date." if canon.get("currency") else ""
    return ("CANONICAL FIGURES (one value per quantity; use exactly these, never a different value for the same quantity):\n"
            + "\n".join(rows) + cur)


def findings(canon: dict, pages: list[str]) -> list[tuple[int, str]]:
    """A rejected value still on a page, or two values of one quantity on one page: [(page, message)]."""
    out = []
    for q in (canon or {}).get("quantities") or []:
        keep = str(q.get("value")).strip()
        for i, t in enumerate(pages, 1):
            if i == 1:
                continue
            for r in q.get("rejected") or []:
                r = str(r).strip()
                if r and r != keep and re.search(r"(?<![\d.,])" + re.escape(r) + r"(?![\d])", t) and re.search(re.escape(keep), t) is None:
                    out.append((i, f"'{r}' is a rejected value for {q.get('label') or q['key']}: the one value is {keep} (source {q.get('from', 'the facts')})"))
                elif r and r != keep and re.search(r"(?<![\d.,])" + re.escape(r) + r"(?![\d])", t) and re.search(re.escape(keep), t):
                    out.append((i, f"page states both {keep} and {r} for {q.get('label') or q['key']}: use {keep} only"))
    return out


def currency_findings(pages: list[str]) -> list[tuple[int, str]]:
    """Dollars and euros (or pounds) in one deck without a stated conversion: [(page, message)]."""
    sym = {"$": r"\$|\bUSD\b", "EUR": r"€|\bEUR\b", "GBP": r"£|\bGBP\b"}
    deck = {k: [i for i, t in enumerate(pages, 1) if re.search(p, t)] for k, p in sym.items()}
    present = [k for k, v in deck.items() if v]
    if len(present) < 2 or any(re.search(r"(?i)exchange rate|EUR/USD|USD/EUR|GBP/USD|at an? (?:rate|fx)|\bFX\b|converted at", t) for t in pages):
        return []
    minor = min(present, key=lambda k: len(deck[k]))
    return [(i, f"the deck mixes {' and '.join(present)} with no stated conversion: use one currency, or state the exchange rate and its date")
            for i in deck[minor][:3]]


REQ = ("List every figure the page titles and the recommendation DEPEND on (a price to pay, a value, a share, a total, a gap). For each: "
       "status 'in_facts' (a fact states it; give its id), 'computable' (calculable from facts: give the formula over fact ids, e.g. "
       '"F12*F15/F9", and what it means), or \'missing\'. ONLY JSON: {"figures":[{"label":"walk-away price per share","status":"computable",'
       '"formula":"F12*1.2","facts":["F12"]}]}')


def required(chat, outline: list[dict], facts: list[dict], max_facts: int = 120) -> dict:
    """The figures the headlines depend on, each in the facts, computable from them, or missing. {} when it cannot be built."""
    try:
        titles = "\n".join(f"{i + 1}. {x.get('title')}" for i, x in enumerate(outline or []))
        lines = "\n".join(f"{f.get('id')}: {str(f.get('text'))[:200]}" for f in facts[:max_facts] if re.search(r"\d", str(f.get("text"))))
        txt = chat(REQ, f"PAGE TITLES:\n{titles}\n\nFACTS:\n{lines}", 2500)
        m = re.search(r"\{.*\}", str(txt), re.S)
        got = json.loads(m.group(0)) if m else {}
        return {"figures": [f for f in got.get("figures") or [] if isinstance(f, dict) and f.get("label")][:20]}
    except Exception:  # noqa: BLE001
        return {}


def required_block(req: dict) -> str:
    comp = [f for f in (req or {}).get("figures") or [] if f.get("status") == "computable" and f.get("formula")]
    miss = [f for f in (req or {}).get("figures") or [] if f.get("status") == "missing"]
    out = []
    if comp:
        out.append("FIGURES THE HEADLINES NEED, COMPUTE THEM IN THE SCRIPT from the facts and show the arithmetic on the page:\n"
                   + "\n".join(f"- {f['label']} = {f['formula']}" for f in comp))
    if miss:
        out.append("FIGURES NO FACT SUPPORTS (never state or imply them in a headline; say the page rests on the available figures): "
                   + "; ".join(str(f["label"]) for f in miss))
    return "\n".join(out)
