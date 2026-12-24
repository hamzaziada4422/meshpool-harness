"""One way to write a unit across a deck, and no nine-digit labels.

big_units(slide): a chart of values in the millions or more whose unit names no scale is drawn in millions or billions
("3.40" under "Net result, $bn", not "3,400,000,000" on every bar); the unit is said once, in the chart's own heading.
name_units(slide): a chart whose unit is written nowhere on the page gets it in its heading.
one_style(prs, prov): "€7.8B" in a title and "€7.8bn" on the bar under it are one unit written two ways: the way the deck
uses most is used everywhere (text, chart labels and the record the checks read).
"""
from __future__ import annotations

import re

SCALES = ((1e9, "bn"), (1e6, "m"))
BIG = 1e6              # the largest value from which a label is scaled
_CUR = r"(?:US\$|[$€£¥]|(?:USD|EUR|GBP|AED|SAR|EGP|CHF)\s?)"
_SCALED = re.compile(r"(?i)\b(?:k|m|mn|mm|bn|b|tn|thousands?|millions?|billions?|trillions?)\b|(?<=[$€£¥])(?:k|m|mn|mm|bn|b|tn)\b|%")
_FREE = re.compile(r"(?i)^(?:|US\$|[$€£¥]|USD|EUR|GBP|AED|SAR|EGP|CHF|units?|customers|users|people|requests|visits|orders|number)$")
_KEEP = ("pie", "doughnut", "stats", "scatter", "bubble", "marimekko")   # drawn as shares, or with an axis of their own


def _values(c: dict) -> list[float]:
    return [float(v) for se in c.get("series") or [] if isinstance(se, dict) for v in se.get("values") or []
            if isinstance(v, (int, float)) and not isinstance(v, bool)]


def _written(unit: str, short: str) -> str:
    if re.fullmatch(r"US\$|[$€£¥]", unit):
        return unit + short
    word = {"bn": "billion", "m": "million"}[short]
    return f"{unit} {short}" if unit.isupper() and unit else word


def _says(text: str, unit: str, new: str) -> str | None:
    """The heading with the scaled unit in the place of the plain one, or None when it does not name the unit."""
    if unit:
        out, k = re.subn(rf"(?<![\w$€£¥]){re.escape(unit)}(?![\w$€£¥])(?!\d)", new, text, count=1)
        return out if k else None
    return None


def _scaled(c: dict) -> tuple[dict, str, str] | None:
    """(the chart in millions or billions, its old unit, its new one), or None when it is drawn as it is."""
    unit, vals = str(c.get("unit") or "").strip(), _values(c)
    if not vals or max(abs(v) for v in vals) < BIG or not _FREE.match(unit) or c.get("kind") in _KEEP:
        return None
    if any(c.get(k) for k in ("bounds", "axis", "marks", "lines", "target", "figure_rows")):
        return None                                        # other numbers on the chart are in the same unit
    top = max(abs(v) for v in vals)
    div, short = next((d, s) for d, s in SCALES if top >= d)
    small = min(abs(v) for v in vals if v)
    if small / div < 0.01:
        return None                                        # 98 million beside 7: no one scale shows both
    dec = 0 if all(float(v / div).is_integer() for v in vals) else 1 if small / div >= 0.1 else 2
    ser = [dict(se, values=[v / div if isinstance(v, (int, float)) and not isinstance(v, bool) else v
                            for v in se.get("values") or []]) if isinstance(se, dict) else se for se in c["series"]]
    new = _written(unit, short)
    return dict(c, series=ser, unit=new, decimals=dec), unit, new


def big_units(s: dict) -> dict:
    """The slide with its charts of very large values scaled, the scaled unit named in each one's heading."""
    if not isinstance(s, dict):
        return s
    got = _scaled(s["chart"]) if isinstance(s.get("chart"), dict) else None
    if got:
        c, old, new = got
        sub = str(s.get("subtitle") or "").strip()
        named = _says(sub, old, new) if sub else None
        first = next((str(se.get("name") or "") for se in c["series"] if isinstance(se, dict)), "")
        s = dict(s, chart=c, subtitle=named or (f"{sub}, {new}" if sub else f"**{first}**, {new}" if first and
                                                len(c["series"]) == 1 else new))
    parts = s.get("parts")
    if isinstance(parts, list) and any(isinstance(p, dict) and isinstance(p.get("chart"), dict) for p in parts):
        out = []
        for p in parts:
            got = _scaled(p["chart"]) if isinstance(p, dict) and isinstance(p.get("chart"), dict) else None
            if got:
                c, old, new = got
                head = str(p.get("heading") or "").strip()
                named = _says(head, old, new) if head else None
                p = dict(p, chart=c, heading=named or (f"{head}, {new}" if head else new))
            out.append(p)
        s = dict(s, parts=out)
    return s


_ON_LABEL = {"", "%", "x", "pp", "number"}              # printed on every label (chartforms._dec_usfx), or says nothing


# one unit written two ways: "USD million" and "$M", "EGP bn" and "billions of Egyptian pounds"
_MONEY = {"usd": r"us\$|\$|usd|(?:us )?dollars?|دولار", "eur": r"€|eur|euros?|يورو", "gbp": r"£|gbp|(?:british )?pounds?(?: sterling)?",
          "jpy": r"¥|jpy|yen", "egp": r"e£|egp|egyptian pounds?|جنيه", "sar": r"sar|(?:saudi )?riyals?|ريال", "aed": r"aed|dhs?|dirhams?|درهم",
          "chf": r"chf|swiss francs?"}
_MANY = {"k": r"k|000s?|thousands?|ألف", "m": r"m|mn|mm|mio|millions?|مليون", "bn": r"b|bn|billions?|مليار", "tn": r"t|tn|trillions?"}
_ANY = "|".join(sorted((x for r in _MANY.values() for x in r.split("|")), key=len, reverse=True))
_WORDS = {"k": r"thousands?|ألف", "m": r"millions?|مليون", "bn": r"billions?|مليار", "tn": r"trillions?"}


def _money(text: str) -> set[tuple[str, str]]:
    """Every (currency, scale) a text writes: {("usd", "m")} for "USD million", "$M", "millions of dollars"."""
    out, t = set(), str(text).lower()
    for cur, r in _MONEY.items():
        for m in re.finditer(rf"(?<![\w$])(?:({_ANY})\s?(?:of |in )?(?:{r})|(?:{r})(?:\s?({_ANY}))?)(?!\w)", t):
            had = m.group(1) or m.group(2) or ""
            out.add((cur, next((k for k, w in _MANY.items() if had and re.fullmatch(w, had)), "")))
    return out


_PER = r"\bper\b|/|\ba\b|لكل|للمتر"
_EACH = (r"sq\.?\s?m\w*|m2|m²|م²|م2|square met\w+|(?:ال|لل)?متر(?:\s(?:ال)?مربع)?", r"months?|شهر\w*", r"years?|yr|سنة|سنوي\w*", r"days?|يوم\w*", r"units?|وحدة")


def _says_it(said: str, unit: str) -> bool:
    """The words over a chart name its unit in another spelling ("Run-rate savings, USD million, $M" said it twice)."""
    whole = re.fullmatch(rf"({'|'.join(_WORDS.values())})", unit.lower())
    if whole:                                              # "millions" over "customers, million"
        return any(re.fullmatch(w, unit.lower()) and re.search(rf"(?<!\w)(?:{w})(?!\w)", said.lower()) for w in _WORDS.values())
    rate = re.fullmatch(r"\s*([^/]+?)\s*/\s*([^/]+?)\s*", unit)
    if rate and re.search(_PER, said, re.I):                # "ريال لكل متر مربع سنوياً" over "ريال/م²" (24 Dec 2026)
        top, each = rate.groups()
        named = any(c == cur for cur, _ in _money(top) for c, _ in _money(said)) or top.lower() in said.lower()
        return named and any(re.fullmatch(r, each, re.I) and re.search(r, said, re.I) for r in _EACH + (re.escape(each),))
    mine = _money(unit)
    if len(mine) != 1 or re.search(r"[/%]| per ", unit):    # "$ per tonne" is more than its currency
        return False
    (cur, scale), told = next(iter(mine)), _money(said)
    return (cur, scale) in told or not scale and any(c == cur for c, _ in told)


def _unnamed(c, *texts) -> str:
    """The unit of a chart when neither its labels nor a heading over it says it, else ""."""
    unit = str(c.get("unit") or "").strip() if isinstance(c, dict) else ""
    if unit.lower() in _ON_LABEL or c.get("kind") in _KEEP + ("range",) or not _values(c):
        return ""
    said = " ".join(str(x or "") for x in texts + (c.get("title"), c.get("subtitle"))).lower()
    names = " ".join(str(se.get("name") or "") for se in c["series"] if isinstance(se, dict)).lower()
    return "" if unit.lower() in said or unit.lower() in names or _says_it(said + " " + names, unit) else unit


def _comma(text: str) -> str:
    return "،" if re.search(r"[\u0600-\u06ff]", text) else ","


def name_units(s: dict) -> dict:
    """The slide with the unit of each chart in its heading: bars of 12, 14 and 19 with no "$M" anywhere say nothing."""
    if not isinstance(s, dict):
        return s
    unit = _unnamed(s.get("chart"), s.get("subtitle"), s.get("exhibit"))
    if unit:
        sub = str(s.get("subtitle") or "").strip()
        names = [str(se.get("name") or "").strip() for se in s["chart"]["series"] if isinstance(se, dict)]
        lead = sub or (f"**{names[0]}**" if len(names) == 1 and names[0] else "")
        s = dict(s, subtitle=f"{lead}{_comma(lead)} {unit}" if lead else unit)
    if isinstance(s.get("parts"), list):
        out = []
        for p in s["parts"]:
            unit = _unnamed(p.get("chart"), p.get("heading"), p.get("unit")) if isinstance(p, dict) else ""
            if unit:
                head = str(p.get("heading") or "").strip()
                p = dict(p, heading=f"{head}{_comma(head)} {unit}") if head else dict(p, unit=unit)
            out.append(p)
        s = dict(s, parts=out)
    return s


# ------------------------------------------------------------------ one way to write it
_FAMILY = (("bn", "B"), ("m", "M"))
_NUMBER = r"\d[\d,]*(?:\.\d+)?"


def _uses(way: str):
    """Where a deck writes this unit: after an amount of money ("€7.8bn"), or after the currency alone ("in €bn")."""
    return re.compile(rf"(?:(?<![\w]){_CUR}\s?{_NUMBER}\s?|(?<![\w]){_CUR})({way})(?![\w])")


def _strings(prs):
    """Every run of text on the deck's slides and in its charts: (get, set) pairs."""
    A = "{http://schemas.openxmlformats.org/drawingml/2006/main}t"
    C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
    for sl in prs.slides:
        for t in sl._element.iter(A):
            yield t, None
        for sh in sl.shapes:
            if not getattr(sh, "has_chart", False) or not sh.has_chart:
                continue
            root = sh.chart._chartSpace
            for t in root.iter(A):
                yield t, None
            for nf in root.iter(C + "numFmt"):
                yield nf, "formatCode"
            for fc in root.iter(C + "formatCode"):
                yield fc, None


_FORMAT = re.compile(rf'"{_CUR}"[^"]*"\s?(bn|B|m|M)"')


def one_style(prs, prov: dict | None = None) -> int:
    """Write each unit the way the deck writes it most; returns how many texts changed. `prov` (slide -> figures as
    printed) is kept in step, so a figure still finds its source."""
    texts = [(e, a, (e.get(a) if a else e.text) or "") for e, a in _strings(prs)]
    changed = 0
    n = {w: sum(len(_uses(w).findall(t)) + sum(m == w for m in _FORMAT.findall(t)) for _e, _a, t in texts)
         for pair in _FAMILY for w in pair}
    small = n["bn"] + n["m"] >= n["B"] + n["M"]            # "$47B" beside "$846m": the two scales follow one style
    for pair in _FAMILY:
        if not all(n[w] for w in pair):
            continue
        keep, lose = pair if small else pair[::-1]
        rx = _uses(lose)

        def swap(m, keep=keep):
            return m.group(0)[:m.start(1) - m.start(0)] + keep
        fix = lambda t: _FORMAT.sub(lambda m: swap(m) + '"' if m.group(1) == lose else m.group(0), rx.sub(swap, t))   # noqa: E731, B023
        for k, (e, a, t) in enumerate(texts):
            new = fix(t)
            if new != t:
                e.set(a, new) if a else setattr(e, "text", new)
                texts[k] = (e, a, new)
                changed += 1
        for figs in (prov or {}).values():
            for f in figs:
                if isinstance(f, dict) and f.get("text"):
                    f["text"] = re.sub(rf"(?<=\d)(\s?){lose}$", rf"\1{keep}", str(f["text"]))
    return changed
