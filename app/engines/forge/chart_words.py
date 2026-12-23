"""What a slide's sentences say about the bars of its chart, for the marks the engine adds (chart_auto).

Every rule reads one sentence at a time: a comparison in the title and a name in a bullet are two statements, not one
comparison. A sentence that gives a figure the chart does not have (a share of a total that is not on the chart, a
growth rate from elsewhere) is about something the mark cannot show, so it gets none. The same holds for one about
another measure or another year (chart_about), and for one the bars contradict: an arrow that says −53% under "Kenya is
ahead of Nigeria" argues against its own title.
"""
from __future__ import annotations

import re
from typing import NamedTuple

from . import chart_math as CM
from .chart_about import _WORD, ABOVE, DOWN, UP, About, stem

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
    return [(where, t) for where, t, _ in told(slide)]


def told(slide: dict | None) -> list[tuple[str, str, str]]:
    """The same, each with what stands just before it: the bullet above, the lead of its own bullet and the sentences it
    follows, which say what "The target of 75% was beaten" is about."""
    out: list[tuple[str, str, str]] = []

    def walk(v, where, before=""):
        if isinstance(v, str):
            for t in re.split(r"(?<=[.!?;؟؛])(?<!vs\.)\s+|\n", re.sub(r"\*\*|\^\w+", "", v)):
                if t.strip():
                    out.append((where, t.strip(), before))
                    before = f"{before} {t.strip()}".strip()
        elif isinstance(v, list):
            for i, x in enumerate(v):
                above = v[i - 1] if i else ""
                above = above.get("text") if isinstance(above, dict) else above
                walk(x, where, f"{above}{ABOVE}{before}" if above and isinstance(above, str) else before)
        elif isinstance(v, dict):
            for key in ("lead", "label", "text", "bullets", "items", "points", "detail"):
                if key in v:
                    walk(v[key], where, before)
                    if key in ("lead", "label") and isinstance(v[key], str):
                        before = f"{before} {v[key]}".strip()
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


# which way a comparison runs: the first bar named stands above the other, or below it
_OVER = re.compile(r"(?i)\b(?:above|over|more|higher|highest|larg(?:e|er|est)|bigg?(?:er|est)?|greater|greatest|wid(?:e|er|est)|deep(?:er|est)?|"
                   r"strong(?:er|est)|better|best|most|ahead|leads?|leading|led|beats?|exceed\w*|outsell\w*|outperform\w*|outstrip\w*|surpass\w*|"
                   r"tops|overt\w+|premium|twice|double|triple|times|longest|dearest|\d+(?:\.\d+)?x)\b|"
                   r"(?<!\w)[وف]?(?:أعلى|أكثر|أكبر|أفضل|فوق|ضعف|ضعفا|أضعاف|[يت]تجاوز|[يت]فوق|[يت]تفوق|[يت]تقدم|[يت]تصدر)(?!\w)")
_UNDER = re.compile(r"(?i)\b(?:below|under|less|fewer|lower|lowest|small(?:er|est)?|narrow(?:er|est)?|thinner|weaker|weakest|least|behind|lag\w*|"
                    r"trail\w*|undercut\w*|discount|half|short of)\b|(?<!\w)[وف]?(?:أقل|أدنى|أصغر|تحت|دون|خلف|نصف|[يت]تأخر)(?!\w)")
_WORSE = re.compile(r"(?i)\bwors[et]\b|(?<!\w)أسوأ(?!\w)")
_NOT = re.compile(r"(?i)\b(?:not|no longer|never|without|neither|nor|cannot)\b|n't\b|(?<!\w)(?:ليست?|لم|لا|لن)(?!\w)")
_TIMES = {"twice": 2, "double": 2, "doubled": 2, "doubles": 2, "two times": 2, "triple": 3, "tripled": 3, "triples": 3, "three times": 3,
          "four times": 4, "five times": 5, "six times": 6, "seven times": 7, "eight times": 8, "nine times": 9, "ten times": 10,
          "half": 2, "halved": 2, "halves": 2, "ضعف": 2, "ضعفي": 2, "نصف": 2, "ثلاثة أضعاف": 3, "أربعة أضعاف": 4}
_MULT = re.compile(r"(?i)(?P<how>\b(?:more than|over|at least|less than|under|below|fewer than|nearly|almost|close to|up to)\s+|(?:أكثر|أقل) من\s+)?"
                   r"(?<!\w)(?P<n>" + "|".join(sorted(_TIMES, key=len, reverse=True)) + r")(?!\w)")


def _sign(text: str, ab: About) -> int | None:
    """1: the subject stands above, -1: below, 0: no word says so, None: the words disagree."""
    text = _MULT.sub(lambda m: " half " if _TIMES[m.group("n").lower()] == 2 and m.group("n").lower()[:4] in ("half", "halv", "نصف")
                     else " twice ", text)                 # "more than half of" is below
    ws = {stem(w) for w in _WORD.findall(text)}
    up, down = bool(_OVER.search(text) or ws & ab.higher), bool(_UNDER.search(text) or ws & ab.lower)
    return None if up and down or _WORSE.search(text) else up - down


def _multiple(text: str, a: float, b: float) -> bool | None:
    """Do the bars bear out "twice", "three times" or "half" in a sentence? None when it uses no such word."""
    m = _MULT.search(text)
    if not m:
        return None
    n, how, q = _TIMES[m.group("n").lower()], (m.group("how") or "").lower(), max(a, b) / min(a, b)
    half = m.group("n").lower()[:4] in ("half", "halv", "نصف")
    if re.match(r"(?i)more|over|at least|أكثر", how):
        return 1 < q <= n + 0.05 if half else q >= n - 0.05 and q < n + 1
    if re.match(r"(?i)less|under|below|fewer|أقل", how):
        return q >= n - 0.05 if half else n - 1 < q <= n + 0.05
    return (0.8 if how else 0.9) * n <= q <= 1.15 * n + 0.05


class Stated(NamedTuple):
    fits: bool             # no figure in the sentence that the two bars do not give
    how: str | None        # the way it says their difference: abs, pct, multiple
    forward: bool          # it runs from a to b
    figure: bool           # it gives the difference as a figure in the chart's own unit


def stated_change(text: str, a: float, b: float, unit: str) -> Stated:
    """How a sentence about bars a and b says their difference, and whether its figures are what the bars give."""
    vdec, rate, x_unit = CM.decimals_of([a, b]), CM.is_rate(unit), bool(re.match(r"(?i)\s*x\b", unit))
    how, fwd, figure = None, True, False
    for f in figures(text):
        got = None
        if f.kind in ("money", "plain", "pp") or f.kind == "pct" and rate or f.kind == "x" and x_unit:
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
            figure = figure or f.kind != "plain"
        elif f.kind != "plain":
            return Stated(False, None, True, False)
    said = _multiple(text, a, b)
    if said is False:
        return Stated(False, None, True, False)
    if said and how is None and not rate and not re.search(r"(?i)\bhal[fv]|نصف", text):
        how, fwd = "multiple", b > a
    return Stated(True, how, fwd, figure)


def compared(text: str, cats: list[str], row: list[float], unit: str, title: bool, ab: About | None = None,
             before: str = "") -> dict | None:
    """The difference arrow a sentence calls for: it measures one bar against one other, in the chart's own measure, and
    the bars stand the way it says. In a takeaway the difference itself has to be stated; in the title the comparison is
    enough."""
    ab = ab or About({"unit": unit}, None, cats)
    at = names_in(text, cats)
    js = list(dict.fromkeys(j for _, _, j in at))
    runs = CM.all_periods(cats)
    way: int | None = 0                                    # 1: the subject stands above the base
    if len(js) == 2:
        end, start = next(e for _, e, j in at if j == js[0]), next(s for s, _, j in at if j == js[1])
        joined, before_1, after_2 = text[end:start], text[:next(s for s, _, j in at if j == js[0])], text[next(
            e for _, e, j in at if j == js[1]):]
        way = _sign(joined, ab)
        if way == 0:                                       # "more people choose A than B"; "A is strong, B trails"
            trails = re.match(r"\W*(?:\w+\s+)?(?:lag\w*|trail\w*|leads?|led|is (?:behind|ahead))\b", after_2)
            way = -(_sign(trails.group(0), ab) or 0) if trails else _sign(before_1 + " \n " + after_2, ab)
    if len(cats) == 2:
        base, subj = 0, 1
        if len(js) == 1:
            way = _sign(text, ab)
            way = -way if js[0] == 0 and way else way
        elif len(js) == 2 and js[0] == 0 and way:
            way = -way
        if runs:                                           # over time the verb says it: "complaints fell to half"
            up, down = bool(UP.search(text)), bool(DOWN.search(text))
            way = up - down if up != down else None if up else way
        must = not title or not _COMPARE.search(text) and not (_MOVED.search(text) and runs)
    else:
        if len(js) != 2 or runs:
            return None
        if _LISTED.match(joined):                          # "Kenya and Ghana": a list, unless it is the gap between them
            if not _BETWEEN.search(text):
                return None
            (base, subj), way = sorted(js), 0
        elif _COMPARE.search(joined) or _POSITION.search(text):
            subj, base = js
        else:
            return None
        must = not title
    a, b = row[base], row[subj]
    if a <= 0 or b <= 0 or a == b or _NOT.search(re.split(r"(?i),\s*(?=not\b)", text)[0]):
        return None
    st = stated_change(text, a, b, unit)
    if not st.fits or must and st.how is None:
        return None
    # a figure the bars give is the sentence's proof, unless it speaks of a pace or of another measure by name
    if st.figure and not ab.foreign(text, measures_only=True) or st.figure and not ab.known:
        pass
    else:
        part = ab.scope(text, lambda c: bool(_COMPARE.search(c) or _MOVED.search(c)), before)
        if part is None:
            return None
        if way is None:
            way = _sign(part, ab)
    if way is None and not st.figure or way and (b - a) * way < 0:
        return None                                        # the title puts the subject ahead and the bars put it behind
    if not st.forward:
        base, subj = subj, base
    out = {"from": cats[base], "to": cats[subj]}
    if st.how and not (st.how == "abs" and CM.is_rate(unit)):    # a rate's difference is in points as it is
        out["format"] = st.how
    return out


def added_up(text: str, cats: list[str], row: list[float], unit: str, title: bool, ab: About | None = None,
             before: str = "") -> tuple[int, int] | None:
    """The run of neighbouring bars a sentence adds up: the ones it names, or "the top two" of a ranked chart. The sum
    has to be stated, or be the title's own point; a share of a total ("make up 41%") is not what a bracket shows."""
    ab = ab or About({"unit": unit}, None, cats)
    k = len(cats)
    if not _ADDED.search(text) or not 3 <= k <= 10 or CM.is_rate(unit) or any(v <= 0 for v in row) or _NOT.search(text):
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
        return (js[0], js[-1]) if not ab.known or not ab.foreign(text, measures_only=True) else None
    if not title or any(f.kind == "money" for f in figs) or _SHARE.search(text) or ab.scope(text, _ADDED.search, before) is None:
        return None
    if re.search(r"(?i)\bmore\b.*\bthan\b.*\b(?:others?|rest|remaining)\b", text) and total <= sum(row) - total:
        return None
    return js[0], js[-1]


def reference(text: str, cats: list[str], row: list[float], unit: str, ab: About | None = None, before: str = "") -> dict | None:
    """The line at the average, benchmark or target a sentence states, with the slide's own figure and words. The
    sentence has to be about the chart's measure, about its year, and about every bar the line crosses."""
    if not _HELD.search(text):
        return None
    ab = ab or About({"unit": unit}, None, cats)
    text = text.translate(CM._DIGITS)
    for rx in _REF:
        for m in rx.finditer(text):
            figs = figures(m.group("fig"))
            if len(figs) != 1:
                continue
            f, u, pct, xs = figs[0], unit.strip().lower(), CM.is_percent(unit), bool(re.match(r"(?i)\s*x\b", unit))
            if f.kind == "pct" and not pct or f.kind == "x" and not xs or f.kind == "pp" or (
                    f.kind == "plain" and pct) or f.kind == "money" and (pct or xs):
                continue                                   # a figure in another unit is about something else
            spell = re.match(r"\s*(year|month|week|day|hour|minute)s?\b", text[m.end("fig"):], re.I)
            if spell and spell.group(1).lower() not in u:
                continue                                   # "an average of 4 years" beside headcounts
            v = f.value * (f.scale / _unit_scale(unit) if f.scale else 1.0)
            name = re.sub(r"\s+", " ", m.group("name")).strip()
            word = name.lower().split()[-1]
            if not 0.5 * min(row) <= v <= 1.3 * max(row) or any(word in str(c).lower() for c in cats):
                continue                                   # off the chart's range, or a bar shows it already
            if not _is_ours(text, m, cats, row, unit, v, ab, before):
                continue
            shown = f"{f.value:,.{f.dec}f}"
            cur = re.match(r"\s*([$€£])", m.group("fig"))
            tail = "%" if pct else "x" if xs else (re.search(r"(?i)(bn|mn|m|k|b)\s*$", m.group("fig")) or [""])[0]
            return {"value": v, "label": f"{name[:1].upper()}{name[1:]} {cur.group(1) if cur else ''}{shown}{tail}"}
    return None


_SHARE = re.compile(r"(?i)\b(?:half|third|quarter|most of|majority|bulk|share of)\b|(?<!\w)(?:نصف|ثلث|ربع|معظم)(?!\w)")
_OWN = re.compile(r"(?i)\b(?:its|their|own)\s+(?:own\s+)?(?:\S+\s+)?$")


def _is_ours(text: str, m: re.Match, cats, row, unit: str, v: float, ab: About, before: str) -> bool:
    """Is the level a sentence states one of the chart's own measure, for all its bars, and do the bars it names stand
    where it says? The level's own words come out first: "the 9% cost of capital" is not about cost."""
    a, b = m.start(), m.end()
    bare = text[:a] + " \x02 " + text[b:]                  # the level, whose name may give a year that the label shows
    at = names_in(text, cats)
    if at and _OWN.search(text[:m.start("name")] if m.start("name") < m.start("fig") else text[:m.start("fig")]) or any(
            re.fullmatch(r"\W*(?:'s|\u2019s)?\s*", text[e:a]) and re.match(r"['\u2019]s", text[e:]) for _, e, _ in at) or any(
            re.fullmatch(r"\s+(?:for|in|at|of|في|ل)\s+", text[b:s]) for s, _, _ in at if s >= b):
        return False                                       # the target of one bar is no line across the others
    part = ab.scope(bare, lambda c: "\x02" in c, before)
    if part is None:
        return False
    k = len(cats)
    for f in figures(part):                                # the other figures of the sentence are the bars', or a count
        if not (f.kind == "plain" and not CM.is_percent(unit) and f.dec == 0 and f.value <= k or f.kind == "plain" and f.value <= k
                or any(_is(f, r, unit, CM.decimals_of(row)) or _is(f, abs(r - v), unit, CM.decimals_of(row)) for r in row)):
            return False
    if _NOT.search(part):
        return False
    way = _sign(part[:part.index("\x02")], ab)
    who = [row[j] for _, _, j in at]
    if re.search(r"(?i)\b(?:every|all|each|both)\b|(?<!\w)(?:كل|جميع)(?!\w)", part) and not at:
        who = row
    return not way or not who or all((r - v) * way >= 0 for r in who) or at and len(set(at)) > 1 and way is None
