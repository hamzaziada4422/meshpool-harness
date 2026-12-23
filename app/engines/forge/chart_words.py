"""What a slide's sentences say about the bars of its chart, for the marks the engine adds (chart_auto).

Every rule reads one sentence at a time: a comparison in the title and a name in a bullet are two statements, not one
comparison. A sentence that gives a figure the chart does not have (a share of a total that is not on the chart, a
growth rate from elsewhere) is about something the mark cannot show, so it gets none.
"""
from __future__ import annotations

import re
from typing import NamedTuple

from . import chart_math as CM

_COMPARE = re.compile(
    r"(?i)\b(?:vs\.?|versus|than|gap|above|below|behind|ahead|leads?|leading|led|lag\w*|trail\w*|beats?|outpac\w*|"
    r"outsell\w*|outgrow\w*|twice|half|doubled?|tripled?|exceed\w*|undercut\w*|times|premium|discount)\b|"
    r"(?<!\w)(?:أعلى|أقل|أكثر|أكبر|أصغر|ضعف|مقارنة|مقابل|[يت]تجاوز|[يت]فوق|الفجوة|نصف)(?!\w)")
_POSITION = re.compile(r"(?i)\b(?:leads?|leading|led|lag\w*|trail\w*|behind|ahead)\b")    # "A leads and B trails"
_BETWEEN = re.compile(r"(?i)\b(?:gap|difference|spread|distance)\b[^.;]*\bbetween\b|(?<!\w)(?:الفجوة|الفرق)\s+بين(?!\w)")
_LISTED = re.compile(r"(?i)^[\s,]*(?:and|or|&|plus|as well as|و)?[\s,]*$")
_MOVED = re.compile(r"(?i)\b(?:rose|rises?|grew|grows?|fell|falls?|drop\w*|declin\w*|cut|cuts|shr[aiu]nk|jump\w*|climb\w*|"
                    r"slid|lost|gain\w*|increas\w*|decreas\w*|up|down)\b|"
                    r"(?<!\w)(?:نمت?|ارتفعت?|انخفضت?|تراجعت?|زادت?|هبطت?|تضاعفت?)(?!\w)")
_FLAT = re.compile(r"(?i)\b(?:flat|stable|steady|unchanged|stagna\w*|stall\w*|plateau\w*|level(?:led)? off)\b|"
                   r"(?<!\w)(?:ثابتة?|مستقرة?|استقرت?)(?!\w)")
_ASIDE = re.compile(r"(?i)\b(?:while|whereas|but|as)\b|(?<!\w)(?:بينما|فيما|لكن)(?!\w)")
_ADDED = re.compile(
    r"(?i)\b(?:together|combined|makes? up|account(?:s|ed)? for|(?:top|largest|biggest) (?:two|three|four|five|[2-5])|"
    r"(?:two|three|four|five) (?:largest|biggest)|total of)\b|(?<!\w)(?:معاً|معا|مجتمعة|مجتمعين)(?!\w)")
_TOP = re.compile(r"(?i)\b(?:(?:top|largest|biggest) (two|three|four|five|[2-5])|(two|three|four|five|[2-5]) (?:largest|biggest))\b")
_COUNT = {"two": 2, "three": 3, "four": 4, "five": 5}
# the words for a level others are held against, and the few words before one that say whose level it is
_WHOSE = r"(?:company|group|industry|sector|market|peer|national|regional|global|world|portfolio|network|class|league|country|" \
         r"state|city|fleet|branch|OECD|EU|UK|US)"
_LEVEL = r"(?:average|mean|median|benchmark|norm|target|goal|hurdle rate|hurdle|threshold|cost of capital|WACC)"
_AR_LEVEL = r"(?:متوسط|المتوسط|وسيط|الوسيط|معيار|المعيار|المستهدف|مستهدف|الهدف|هدف)"
_FIG = r"(?P<fig>[~]?(?:USD|EUR|GBP|SAR|AED|EGP)?\s?[$€£]?\s?\d[\d,]*(?:\.\d+)?\s?(?:%|٪|percent\b|pp\b|x\b|(?:bn|mn|million|billion|thousand|[mkbMKB])\b)?)"
_WHOSE = rf"(?:(?:(?:19|20)\d\d|{_WHOSE})[\s-]+){{0,2}}"
_FASTER = r"(?!\s*(?:\w+\s+){0,2}(?:of|out of|\w+er|more|less)\b)(?!\d|[.,]\d)"    # "an average of 12 days faster" is no level
_REF = (re.compile(rf"(?P<name>{_WHOSE}{_LEVEL})\s*(?:\(|:|=|,?\s*\b(?:of|is|was|at|stands at|sits at|remains)\b)\s*{_FIG}{_FASTER}",
                   re.I),
        re.compile(rf"\b(?:the|a|an|its|our|their)\s+{_FIG}\s+(?P<name>{_WHOSE}{_LEVEL})\b", re.I),
        re.compile(rf"(?<!\w)(?P<name>{_AR_LEVEL}(?:\s+(?!البالغ|هو|هي)\w+)?)\s+(?:البالغة?|هو|هي|عند|يبلغ|تبلغ)?\s*{_FIG}"))
_HELD = re.compile(r"(?i)\b(?:above|below|under|over|than|against|versus|vs\.?|beats?|miss\w*|exceed\w*|meets?|reach\w*|short of|"
                   r"at least|to|from|average (?:is|was|of)|median (?:is|was|of)|benchmark (?:is|was|of)|target (?:is|was|of))\b|"
                   r"(?<!\w)(?:أعلى|أقل|من|فوق|تحت|دون|عن|يبلغ|البالغ|هو)(?!\w)")
# words that head a bar but name nothing when a sentence uses them
_COMMON = {"other", "others", "all", "total", "rest", "none", "average", "mean", "median", "target", "plan", "actual", "budget",
           "yes", "no", "now", "today", "before", "after", "new", "old", "current", "benchmark", "peers"}


def sentences(slide: dict | None) -> list[tuple[str, str]]:
    """[("title" | "takeaway" | "other", sentence)], the title first, then the takeaway, then the rest of the slide."""
    out: list[tuple[str, str]] = []

    def walk(v, where):
        if isinstance(v, str):
            for t in re.split(r"(?<=[.!?;؟؛])(?<!vs\.)\s+|\n", re.sub(r"\*\*|\^\w+", "", v)):
                if t.strip():
                    out.append((where, t.strip()))
        elif isinstance(v, list):
            for x in v:
                walk(x, where)
        elif isinstance(v, dict):
            for key in ("lead", "label", "text", "bullets", "items", "points", "detail"):
                if key in v:
                    walk(v[key], where)
    s = slide or {}
    walk(s.get("title"), "title")
    walk(s.get("takeaway"), "takeaway")
    for key in ("subtitle", "bullets", "blocks", "points", "callout", "text"):
        walk(s.get(key), "other")
    return out


def names_in(text: str, names: list[str]) -> list[tuple[int, int, int]]:
    """[(start, end, index)] of the bars a sentence names, in reading order. Short capitals are names only as capitals
    ("it takes longer" is not the IT bar), and "North" is not named by "North America" when that is a bar too."""
    left, out = text, []
    for j in sorted(range(len(names)), key=lambda q: -len(str(names[q]))):
        name = str(names[j]).strip()
        for form in dict.fromkeys((name, re.sub(r"\s*\([^)]*\)$", "", name))):
            if len(form) < 2 or form.lower() in _COMMON:
                continue
            flags = 0 if form.isupper() and len(form) <= 4 else re.I
            # an Arabic name carries its "and", "in" or "for" as a letter in front
            pre = r"(?<!\w)[وفبلك]?" if re.match(r"[\u0600-\u06ff]", form) else r"(?<!\w)"
            hits = list(re.finditer(pre + re.escape(form) + r"(?!\w)", left, flags))
            for m in hits:
                out.append((m.start(), m.end(), j))
                left = left[:m.start()] + "\x00" * (m.end() - m.start()) + left[m.end():]
            if hits:
                break
    return sorted(out)


def grows(texts: list[str], names: list[str]) -> int | None:
    """The one series the title (else the takeaway) is about, whose growth the arrow shows: the first one named, unless
    the sentence sets two side by side ("Online and shops both grew", "Shops are flat while online grows")."""
    for t in texts:
        at = names_in(t, names)
        if not at:
            continue
        nxt = next((a for a in at if a[2] != at[0][2]), None)
        between = t[at[0][1]:nxt[0]] if nxt else ""
        if _FLAT.search(t) or nxt and (_LISTED.match(between) or _ASIDE.search(between)):
            return None
        return at[0][2]
    return None


class Figure(NamedTuple):
    value: float
    dec: int
    kind: str              # pct, x, pp, money (a currency or a scale word), plain
    scale: float


_SCALE = {"k": 1e3, "thousand": 1e3, "ألف": 1e3, "m": 1e6, "mn": 1e6, "million": 1e6, "مليون": 1e6,
          "b": 1e9, "bn": 1e9, "billion": 1e9, "مليار": 1e9}
_FIGURE = re.compile(r"(?i)(?<![\w.])(?P<cur>[$€£]|(?:USD|EUR|GBP|SAR|AED|EGP)\s)?\s?(?P<n>\d[\d,]*(?:\.\d+)?)\s?"
                     r"(?P<sfx>%|٪|(?:percentage points?|points?|pts?|pp|x|times|percent|bn|billion|mn|million|m|k|thousand|b|"
                     r"نقاط|نقطة|ألف|مليون|مليار)(?!\w))?")


def figures(text: str) -> list[Figure]:
    out = []
    for m in _FIGURE.finditer(text.translate(CM._DIGITS)):
        n, sfx = m.group("n").rstrip(","), (m.group("sfx") or "").lower()
        v, dec = float(n.replace(",", "")), len(n.split(".")[1]) if "." in n else 0
        if not sfx and not m.group("cur") and dec == 0 and 1900 <= v <= 2100 and len(n) == 4:
            continue                                       # a year
        kind = "pct" if sfx in ("%", "٪", "percent") else "x" if sfx in ("x", "times") else \
            "money" if sfx in _SCALE or m.group("cur") else "pp" if sfx else "plain"
        out.append(Figure(v, dec, kind, _SCALE.get(sfx, 0.0)))
    return out


def _unit_scale(unit: str) -> float:
    m = re.search(r"(?i)(?:^|[^a-z])(bn|billion|b|mn|million|mm|m|k|thousand)\b", unit) or re.search(r"(ألف|مليون|مليار)", unit)
    return {"mm": 1e6}.get(m.group(1).lower()) or _SCALE[m.group(1).lower()] if m else 1.0


def _is(fig: Figure, true: float, unit: str, vdec: int = 0) -> bool:
    """Is an amount in the text this value of the chart, in the chart's unit?"""
    k = fig.scale / _unit_scale(unit) if fig.scale else 1.0
    return abs(fig.value * k - true) <= 0.5 * 10 ** -fig.dec * k + 0.5 * 10 ** -vdec * (vdec > 0) + 1e-9


def stated_change(text: str, a: float, b: float, unit: str) -> tuple[bool, str | None, bool]:
    """(fits, format, forward) of a sentence about bars a and b: which way of saying their difference it uses (abs,
    pct, multiple) and whether it runs from a to b. fits is False when it gives a figure the two bars do not."""
    vdec, rate = CM.decimals_of([a, b]), CM.is_rate(unit)
    how, fwd = None, True
    for f in figures(text):
        got = None
        if f.kind in ("money", "plain", "pp") or f.kind == "pct" and rate or f.kind == "x" and unit.strip().lower() == "x":
            if _is(f, abs(b - a), unit, vdec):
                got = ("abs", True)
            elif _is(f, a, unit) or _is(f, b, unit):
                continue
        if got is None and f.kind == "pct" and not rate:
            got = next((("pct", w) for w, p, q in ((True, a, b), (False, b, a)) if p and CM.fits(
                f.value, f.dec, lambda x, y: abs(y / x - 1) * 100, p, q, vdec)), None)
        if got is None and f.kind in ("x", "plain") and not rate:
            got = next((("multiple", w) for w, p, q in ((True, a, b), (False, b, a)) if p and q / p > 1 and CM.fits(
                f.value, f.dec, lambda x, y: y / x, p, q, vdec)), None)
        if got:
            how, fwd = (how, fwd) if how else got
        elif f.kind != "plain":
            return False, None, True
    if how is None and not rate and a and b and max(a, b) / min(a, b) > 1:
        q, said = max(a, b) / min(a, b), re.search(r"(?i)\b(twice|doubled?|tripled?)\b", text)
        if said and round(q, 1) >= (3 if said.group(1).lower().startswith("trip") else 2):
            how, fwd = "multiple", b > a
    return True, how, fwd


def compared(text: str, cats: list[str], row: list[float], unit: str, title: bool) -> dict | None:
    """The difference arrow a sentence calls for: it measures one bar against one other. In a takeaway the difference
    itself has to be stated; in the title the comparison is enough."""
    at = names_in(text, cats)
    js = list(dict.fromkeys(j for _, _, j in at))
    if len(cats) == 2:
        if not _COMPARE.search(text) and not (_MOVED.search(text) and CM.all_periods(cats)):
            return _told(text, cats, row, unit, 0, 1, True)
        base, subj = 0, 1
    else:
        if len(js) != 2 or CM.all_periods(cats):
            return None
        end = next(e for _, e, j in at if j == js[0])
        start = next(s for s, _, j in at if j == js[1])
        joined = text[end:start]
        if _LISTED.match(joined):                          # "Kenya and Ghana": a list, unless it is the gap between them
            if not _BETWEEN.search(text):
                return None
            base, subj = sorted(js)
        elif _COMPARE.search(joined) or _POSITION.search(text):
            subj, base = js
        else:
            return None
    return _told(text, cats, row, unit, base, subj, not title)


def _told(text, cats, row, unit, base, subj, must_state) -> dict | None:
    a, b = row[base], row[subj]
    if a <= 0 or b <= 0 or a == b:
        return None
    ok, how, fwd = stated_change(text, a, b, unit)
    if not ok or must_state and how is None:
        return None
    if not fwd:
        base, subj = subj, base
    out = {"from": cats[base], "to": cats[subj]}
    if how and not (how == "abs" and CM.is_rate(unit)):    # a rate's difference is in points as it is
        out["format"] = how
    return out


def added_up(text: str, cats: list[str], row: list[float], unit: str, title: bool) -> tuple[int, int] | None:
    """The run of neighbouring bars a sentence adds up: the ones it names, or "the top two" of a ranked chart. The sum
    has to be stated, or be the title's own point; a share of a total ("make up 41%") is not what a bracket shows."""
    k = len(cats)
    if not _ADDED.search(text) or not 3 <= k <= 10 or CM.is_rate(unit) or any(v <= 0 for v in row):
        return None
    js = sorted({j for _, _, j in names_in(text, cats)})
    top = _TOP.search(text)
    if len(js) < 2 and top and all(p >= q for p, q in zip(row, row[1:])):
        word = (top.group(1) or top.group(2)).lower()
        js, title = list(range(_COUNT.get(word) or int(word))), False
    if not 2 <= len(js) < k or js != list(range(js[0], js[0] + len(js))):
        return None
    total = sum(row[j] for j in js)
    figs = figures(text)
    if any(f.kind in ("pct", "pp", "x") for f in figs):
        return None
    if any(_is(f, total, unit) for f in figs):
        return js[0], js[-1]
    return (js[0], js[-1]) if title and not any(f.kind == "money" for f in figs) else None


def reference(text: str, cats: list[str], row: list[float], unit: str) -> dict | None:
    """The line at the average, benchmark or target a sentence states, with the slide's own figure and words."""
    if not _HELD.search(text):
        return None
    for rx in _REF:
        for m in rx.finditer(text.translate(CM._DIGITS)):
            figs = figures(m.group("fig"))
            if len(figs) != 1:
                continue
            f, u = figs[0], unit.strip().lower()
            if f.kind == "pct" and not u.startswith("%") or f.kind == "x" and u != "x" or f.kind == "pp" or (
                    f.kind == "plain" and u.startswith("%")) or f.kind == "money" and u[:1] in ("%", "x"):
                continue                                   # a figure in another unit is about something else
            spell = re.match(r"\s*(year|month|week|day|hour|minute)s?\b", text[m.end("fig"):], re.I)
            if spell and spell.group(1).lower() not in u:
                continue                                   # "an average of 4 years" beside headcounts
            v = f.value * (f.scale / _unit_scale(unit) if f.scale else 1.0)
            name = re.sub(r"\s+", " ", m.group("name")).strip()
            word = name.lower().split()[-1]
            if not 0.5 * min(row) <= v <= 1.3 * max(row) or any(word in str(c).lower() for c in cats):
                continue                                   # off the chart's range, or a bar shows it already
            shown = f"{f.value:,.{f.dec}f}"
            cur = re.match(r"\s*([$€£])", m.group("fig"))
            tail = {"%": "%", "x": "x"}.get(u) or (re.search(r"(?i)(bn|mn|m|k|b)\s*$", m.group("fig")) or [""])[0]
            return {"value": v, "label": f"{name[:1].upper()}{name[1:]} {cur.group(1) if cur else ''}{shown}{tail}"}
    return None
