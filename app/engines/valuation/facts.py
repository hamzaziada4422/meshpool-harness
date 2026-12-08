"""One numeric source of truth for a DCF: the workbook's named cells.

A deck, a memo or a reply that quotes a DCF figure reads it from here, so the slide can never
say 58.8% for the WACC when the workbook says 9.4%.  `dcf_facts(xlsx)` returns each figure with
its cell and a display string; `fact_line(facts, key)` is the sentence form.
"""
from __future__ import annotations

from .dcf_md import _Book, _num

# key -> (named cells tried in order, kind)
FACTS = {
    "per_share": (("dcf_per_share", "dcf_per_share_exit"), "price"),
    "per_share_exit": (("dcf_per_share_exit",), "price"),
    "price": (("mc_price",), "price"),
    "wacc": (("dcf_wacc", "dcf_wacc_t"), "pct"),
    "terminal_growth": (("dcf_g", "terminal_growth"), "pct"),
    "exit_multiple": (("exit_multiple",), "x"),
    "ev": (("dcf_ev",), "money"),
    "equity": (("dcf_equity",), "money"),
    "revenue_base": (("revenue_base",), "money"),
    "tv_share": (("dcf_tv_share",), "pct"),
}


def _show(v: float, kind: str) -> str:
    if kind == "pct":
        return f"{v * 100:.1f}%" if abs(v) <= 1.5 else f"{v:.1f}%"
    if kind == "x":
        return f"{v:.1f}x"
    if kind == "price":
        return f"{v:,.2f}"
    return f"{v:,.0f}"


def dcf_facts(path: str) -> dict:
    """{key: {"value": float, "text": str, "cell": defined name}} for every figure the workbook holds."""
    bk = _Book(path)
    out = {}
    for key, (names, kind) in FACTS.items():
        for n in names:
            v = _num(bk.name(n))
            if v is not None:
                out[key] = {"value": v, "text": _show(v, kind), "cell": n}
                break
    return out


def fact_line(facts: dict, key: str, label: str = "") -> str:
    f = facts.get(key)
    return f"{label or key.replace('_', ' ')} {f['text']}" if f else ""
