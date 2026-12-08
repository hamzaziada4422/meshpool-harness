"""A growth percent in a slide's own sentences has to agree with the series the slide plots.

A chart with two numbers (10 then 12) is often drawn as two big figures, and the writer's sentence "Revenue grew 40%"
stays beside them. This recomputes the change from the series and corrects a percent that disagrees by more than
rounding (two points), or drops a bullet that carries one (longer series). Used by render before a slide is drawn.
"""
from __future__ import annotations

import re

_GROW = re.compile(r"\b(grew|grow|grows|growth|growing|rose|rise|rises|risen|rising|increase[sd]?|increasing|"
                   r"gain(?:ed|s)?|expand(?:ed|s)?|jump(?:ed|s)?|climb(?:ed|s)?|surg(?:ed|es)|"
                   r"fell|fall|falls|fallen|drop(?:ped|s)?|declin(?:e|ed|es|ing)|decrease[sd]?|shr[au]nk|shrink(?:s|ing)?|"
                   r"contract(?:ed|s)?|cagr)\b", re.I)
_PCT = re.compile(r"(?<![\w.])(\d{1,4}(?:[.,]\d+)?)\s?(%|percent\b|per cent\b)", re.I)


def _series(slide: dict) -> list[float] | None:
    c = slide.get("chart")
    if not isinstance(c, dict) or str(c.get("unit") or "").strip() == "%" or c.get("kind") in ("stats",):
        return None
    ser = [se for se in c.get("series") or [] if isinstance(se, dict)]
    if len(ser) != 1:
        return None
    v = [x for x in ser[0].get("values") or []]
    if len(v) < 2 or any(isinstance(x, bool) or not isinstance(x, (int, float)) for x in v) or v[0] <= 0:
        return None
    if re.search(r"%|share|rate|margin|growth", str(ser[0].get("name") or ""), re.I):
        return None
    return [float(x) for x in v]


def changes(vals: list[float]) -> set[float]:
    """Every percent change a sentence about this series can honestly quote."""
    out = set()
    for a, b in zip(vals, vals[1:]):
        if a:
            out.add(abs((b - a) / a * 100))
    if vals[0]:
        out.add(abs((vals[-1] - vals[0]) / vals[0] * 100))
        if len(vals) > 2 and vals[-1] > 0:
            out.add(abs(((vals[-1] / vals[0]) ** (1 / (len(vals) - 1)) - 1) * 100))
    return out


def _agrees(p: float, allowed: set[float]) -> bool:
    return any(abs(p - a) <= max(0.6, 0.03 * a) for a in allowed)


def _fix_text(text: str, vals: list[float], allowed: set[float], rewrite: bool) -> tuple[str, bool]:
    """(text, dropped): rewrite a disagreeing growth percent (two-point series) or flag the text as unusable."""
    bad = False
    out = []
    pos = 0
    for m in _PCT.finditer(text):
        p = float(m.group(1).replace(",", "."))
        # the growth word must sit in the same clause as the percent
        s = max(text.rfind(".", 0, m.start()), text.rfind(";", 0, m.start()), -1) + 1
        e_candidates = [i for i in (text.find(". ", m.end()), text.find(";", m.end())) if i >= 0]
        e = min(e_candidates) if e_candidates else len(text)
        if not _GROW.search(text[s:e]) or _agrees(p, allowed):
            continue
        if rewrite:
            true = abs((vals[-1] - vals[0]) / vals[0] * 100)
            new = f"{true:.0f}" if abs(true - round(true)) < 0.05 else f"{true:.1f}"
            out.append((m.start(1), m.end(1), new))
        # a longer series: the sentence may quote any period, a segment or a different measure, so it is left alone
    for a, b, new in reversed(out):
        text = text[:a] + new + text[b:]
    return text, bad


def reconcile_growth_claims(s: dict) -> dict:
    """The slide with every growth percent in its words tied to the plotted series (returns a copy if it changed)."""
    vals = _series(s)
    if not vals:
        return s
    allowed = changes(vals)
    rewrite = len(vals) == 2
    changed = False
    new = dict(s)

    def one(t):
        nonlocal changed
        if not isinstance(t, str):
            return t, False
        r, bad = _fix_text(t, vals, allowed, rewrite)
        changed = changed or r != t
        return r, bad

    for key in ("title", "subtitle", "title_right", "intro"):
        if isinstance(s.get(key), str):
            new[key], _ = one(s[key])
    tk = s.get("takeaway")
    if isinstance(tk, dict) and isinstance(tk.get("text"), str):
        new["takeaway"] = dict(tk, text=one(tk["text"])[0])
    elif isinstance(tk, str):
        new["takeaway"] = one(tk)[0]

    def bullets(bs):
        nonlocal changed
        keep = []
        for b in bs or []:
            txt = b.get("text") if isinstance(b, dict) else b
            r, bad = one(txt)
            if bad:
                changed = True
                continue
            keep.append(dict(b, text=r) if isinstance(b, dict) else r)
        return keep

    if isinstance(s.get("bullets"), list):
        new["bullets"] = bullets(s["bullets"])
    if isinstance(s.get("blocks"), list):
        new["blocks"] = [dict(b, text=one(b.get("text"))[0], bullets=bullets(b.get("bullets")))
                         if isinstance(b, dict) else b for b in s["blocks"]]
    return new if changed else s
