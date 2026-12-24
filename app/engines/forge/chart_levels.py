"""The line at an average, a benchmark or a target the slide states (chart_auto draws it across every bar).

A line says one thing: every bar can be held against this level. So the sentence has to say so. Three things can be
wrong with a level that fits the chart's unit and range, and each is asked for here instead of looking for bad words:

    whose is it?      "Our competitors sit at an average of 72%": the rivals' average, not that of the bars. Whoever a
                      sentence speaks of has to be the bars or all of them; words in front of the level that say whose
                      it is go in the label ("Rival average 72%").
    for one or all?   "The group beat its target of $150M": amounts add up, so a target for the sum is no level for one
                      region. For amounts a target needs a sentence that holds single bars against it.
    is it true?       "Only Kenya meets the target", "Two of six units earn below 9%": the bars have to stand that way.
"""
from __future__ import annotations

import re

from . import chart_math as CM
from .chart_about import _WORD, ABOVE, LESS_IS_BETTER, About, _set, stem
from .chart_words import _NOT, _SHARE, _is, _unit_scale, figures, names_in, sign

_AVERAGE = r"(?:average|mean|median)"
_LEVEL = rf"(?:{_AVERAGE}|benchmark|norm|target|goal|hurdle rate|hurdle|threshold|cost of capital|WACC)"
_AR_LEVEL = r"(?:متوسط|المتوسط|وسيط|الوسيط|معيار|المعيار|المستهدف|مستهدف|الهدف|هدف)"
_FIG = r"(?P<fig>[~]?(?:USD|EUR|GBP|SAR|AED|EGP)?\s?[$€£]?\s?\d[\d,]*(?:\.\d+)?\s?(?:%|٪|percent\b|pp\b|x\b|(?:bn|mn|million|billion|thousand|[mkbMKB])\b)?)"
_FASTER = r"(?!\s*(?:\w+\s+){0,2}(?:of|out of|\w+er|more|less)\b)(?!\d|[.,]\d)"    # "an average of 12 days faster" is no level
_BEFORE = r"(?P<whose>(?:[\w'\u2019-]+\s+){0,3}?)"
_REF = (re.compile(rf"\b(?P<name>{_LEVEL})\s*(?:\(|:|=|,?\s*\b(?:of|is|was|at|stands at|sits at|remains)\b)\s*{_FIG}{_FASTER}", re.I),
        re.compile(rf"\b(?:the|a|an|its|our|their)\s+{_FIG}\s+{_BEFORE}(?P<name>{_LEVEL})\b", re.I),
        re.compile(rf"(?<!\w)(?P<name>{_AR_LEVEL}(?:\s+(?!البالغ|هو|هي)\w+)?)\s+(?:البالغة?|هو|هي|عند|يبلغ|تبلغ)?\s*{_FIG}"))
_HELD = re.compile(r"(?i)\b(?:above|below|under|over|than|against|versus|vs\.?|beats?|miss\w*|exceed\w*|meets?|reach\w*|short of|"
                   r"at least|to|from|average (?:is|was|of)|median (?:is|was|of)|benchmark (?:is|was|of)|target (?:is|was|of))\b|"
                   r"(?<!\w)(?:أعلى|أقل|من|فوق|تحت|دون|عن|يبلغ|البالغ|هو)(?!\w)")
_GOAL = re.compile(r"(?i)target|goal|هدف")

# who a sentence can speak of besides the bars
_STRANGERS = _set("other others rest remaining elsewhere competitor competitors rival rivals peer peers "
                  "أخرى الأخرى آخرين باقي بقية منافس منافسة منافسين منافسون نظراء غيرها")
_NOUN = (r"(?:markets?|countr(?:y|ies)|regions?|units?|functions?|segments?|divisions?|cit(?:y|ies)|areas?|groups?|business(?:es)?|"
         r"channels?|categor(?:y|ies)|teams?|compan(?:y|ies)|industr(?:y|ies)|sectors?|places?|departments?|types?|lines?|items?)")
_AR_NOUN = (r"(?:ال)?(?:أسواق|سوق|دولة|دول|بلد|بلدان|منطقة|مناطق|وحدة|وحدات|قطاع|قطاعات|قسم|أقسام|مدينة|مدن|فرع|فروع|قناة|قنوات|"
            r"فئة|فئات|شركة|شركات)")
_NOUNS = _set("""market markets country countries region regions unit units function functions segment segments division divisions city
cities area areas group groups business businesses channel channels category categories team teams company companies industry
sector place places department departments type types line lines item items
سوق أسواق دولة دول بلد بلدان منطقة مناطق وحدة وحدات قطاع قطاعات قسم أقسام مدينة مدن فرع فروع قناة قنوات فئة فئات شركة شركات""")
_SOME = _set("""large larger largest big bigger biggest small smaller smallest strong stronger strongest weak weaker weakest good better best bad
worse worst top bottom great greatest leader most many few several some half third quarter first second high highest low lowest
كبير كبيرة كبرى صغير صغيرة صغرى معظم بعض نصف ثلث ربع""")
_SUM = _set("total overall together combined sum whole altogether jointly إجمالي مجموع معا مجتمعة مجتمعين")
_SPELL = _set("month monthly week weekly day daily quarter quarterly hour hourly شهر شهري شهرية أسبوع أسبوعي يوم يومي يومية ربعي ربعية")
_WHERE = _set("national regional global world portfolio network class league state fleet branch oecd eu uk us local european")
_YEARLY = _set("year yearly annual")
_N = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())}
_NUM = rf"(?:{'|'.join(_N)}|\d{{1,2}})"
_WHOLE = re.compile(rf"(?i)\b(?:every|each|both|all)(?:\s+(?:of\s+)?(?:(?:the|our|its|their|these)\s+)?(?:{_NUM}\b\s*)?)?(?:\s*\b{_NOUN}\b)?|"
                    rf"(?<!\w)(?:كل|جميع)\s+{_AR_NOUN}(?!\w)")
_NOBODY = re.compile(rf"(?i)\b(?:no|none|neither)\b(?:\s+of\s+the)?(?:\s+{_NUM}\b)?(?:\s+{_NOUN}\b)?")
_COUNTED = re.compile(rf"(?i)\b(?P<n>{_NUM})(?:\s+{_NOUN})?\s+(?:(?:out\s+)?of|in)\s+(?:(?:the|our|its|these)\s+)?(?P<of>{_NUM})\b(?:\s+{_NOUN}\b)?|"
                      rf"\b(?P<n2>{_NUM})\s+{_NOUN}\b")
# "Two of the six plants", "All six plants": the noun counted to the number of bars is what the bars are
_THE_BARS = re.compile(rf"(?i)(\b(?:(?:{_NUM}|none|each|most|half|all)(?:\s+\w+)?\s+(?:out\s+)?of|all)\s+(?:(?:the|our|its|these)\s+)?({_NUM})\s+)[a-z]+s\b")
_IS_A = re.compile(rf"(?i)\b(?:is|are|remains?|as)\s+(?:the|a|an|one of the|among the)\s+(?:\w+\s+)?(?:{_NUM}\s+)?{_NOUN}\b")
_ONLY = re.compile(r"(?i)\b(?:only|alone|just)\b|(?<!\w)فقط(?!\w)")
_TO_COME = re.compile(r"(?i)\b(?:must|should|needs?|has to|have to|aims?|will|would|can|could|may|might|wants?|plans? to|on track|yet to)\b|(?<!\w)(?:يجب|سوف|ينبغي)(?!\w)")
_NEAR = re.compile(r"(?i)\b(?:close to|closest|near|nearly|almost|just short|within reach)\b")
_MEETS = re.compile(r"(?i)\b(?:meets?|met|reach\w*|hits?|clear(?:s|ed)?|pass(?:es|ed)?|achiev\w*)\b|(?<!\w)[وف]?[يت]حقق(?!\w)")
_MISSES = re.compile(r"(?i)\b(?:miss(?:es|ed|ing)?|fails?|failed|falls? short|fell short|short of)\b")
_JUDGED = re.compile(r"(?i)\b(?:beat\w*|ahead|behind|better|best|worse|lead\w*|led|lag\w*|trail\w*|outperform\w*)\b")
_HAS = re.compile(r"(?i)\b(?:has|have|had|gets?|got|given|faces?|carr(?:y|ies)|with|at|scores?|scored|posts?|posted|records?|reports?|shows?|runs?|reach\w*|"
                  r"delivers?|achiev\w*|averages?)\s+(?:only\s+)?an?\s+(?:\w+\s+){0,2}$|(?<!\w)(?:لديها|لديه|بلغ|بلغت|تسجل|يسجل|سجلت)\s+$")
_OWN = re.compile(r"(?i)\b(?:its|their|own)\s+(?:own\s+)?(?:\S+\s+)?$")


def _adds_up(ab: About, unit: str) -> bool:
    """Do the bars add up to a total? Amounts do; percentages, multiples, averages, prices and waiting times do not."""
    per = re.search(r"(?i)\bper\b|/|\b(?:a|each)\s+(?:month|year|day|head)\b", unit)
    return not (CM.is_rate(unit) or CM._SCORE.search(unit) or per or ab.time or ab.words & _set("average mean median per score index rate") or
                ab.heads & _set("price fee tariff rent rate salary wage age span score index temperature multiple"))


def _whose(text: str, end: int, ab: About) -> tuple[int, list[str]] | None:
    """The words right in front of a level that say whose it is: where they start, and the words for the label. The
    chart's own measure is left out ("the revenue target"). None: they do not fit in a label."""
    start, out = end, []
    for m in reversed(list(re.finditer(r"[\w'\u2019-]+", text[:end]))):
        if text[m.end():start].strip():
            break
        w = m.group(0)
        q = stem(w)
        if q in ab.words | ab.heads and q not in _NOUNS:
            pass
        elif re.fullmatch(r"(?:19|20)\d\d", w) or q in _STRANGERS | _NOUNS | _SOME | _SUM | _SPELL | _WHERE | _YEARLY:
            out.insert(0, w)
        elif "-" in w or q in _N:
            return None                                    # "the five-year average"
        else:
            break
        start = m.start()
    return (start, out) if len(out) <= 3 else None


def _strangers(text: str) -> bool:
    return any(stem(w) in _STRANGERS or stem(w[1:]) in _STRANGERS for w in _WORD.findall(text))


def _count(word: str) -> int:
    return _N[word.lower()] if word.lower() in _N else int(word)


def _way(part: str, ab: About) -> int | None:
    """Where a sentence puts its subject: 1 at or above the level, -1 below, 0 it does not say, None unclear. A target
    for defects is met from below."""
    good = 1 if _MEETS.search(part) else 0
    if _MISSES.search(part):
        good = None if good else -1
    way = sign(part, ab)
    if good is None or way is None or good and way:
        return None if good is None or way is None or way != good else way
    less = bool(ab.words & LESS_IS_BETTER or ab.time)
    return good * (-1 if less else 1) if good else (-way if less and _JUDGED.search(part) else way)


def reference(text: str, cats: list[str], row: list[float], unit: str, ab: About | None = None, before: str = "") -> dict | None:
    """The line at the average, benchmark or target a sentence states, with the slide's own figure and words."""
    if not _HELD.search(text):
        return None
    ab = ab or About({"unit": unit}, None, cats)
    text = re.sub(r"(?i)\b(?:falls?|fell) short of\b", "misses", text.translate(CM._DIGITS))
    text = re.sub(r"(?i)\b(?:falls?|fell) (?=(?:well |just |far )?(?:below|under|behind)\b)", "is ", text)
    text = _THE_BARS.sub(lambda m: m.group(1) + "units" if _count(m.group(2)) == len(cats) else m.group(0), text)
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
            arabic = rx is _REF[-1]                        # there it stands behind the level, in its name
            got = (m.start("name"), []) if arabic else _whose(text, m.start("name"), ab)
            if got is None:
                continue
            start, whose = got
            if m.start("fig") < m.start("name"):           # "the 9% group cost of capital"
                if text[m.end("fig"):start].strip():
                    continue
                start = m.start()
            if not _is_ours(text, m, start, whose, cats, row, unit, v, ab, before):
                continue
            label = " ".join([*whose, name])
            shown = f"{f.value:,.{f.dec}f}"
            cur = re.match(r"\s*([$€£])", m.group("fig"))
            tail = "%" if pct else "x" if xs else (re.search(r"(?i)(bn|mn|m|k|b)\s*$", m.group("fig")) or [""])[0]
            return {"value": v, "label": f"{label[:1].upper()}{label[1:]} {cur.group(1) if cur else ''}{shown}{tail}"}
    return None


def _is_ours(text: str, m: re.Match, start: int, whose: list[str], cats, row, unit: str, v: float, ab: About, before: str) -> bool:
    """Is the level one of the chart's own measure, one that each bar can be held against, and do the bars stand where
    the sentence says? The level's own words come out first: "the 9% cost of capital" is not about cost."""
    name, a, b = m.group("name"), min(start, m.start()), m.end()
    bare = text[:a] + " \x02 " + text[b:]                  # the level, whose name may give a year that the label shows
    at = names_in(text, cats)
    if at and _OWN.search(text[:start]) or any(
            re.fullmatch(r"\W*(?:'s|\u2019s)?\s*", text[e:a]) and re.match(r"['\u2019]s", text[e:]) for _, e, _ in at) or any(
            re.fullmatch(r"\s+(?:for|in|at|of|في|ل)\s+", text[b:s]) for s, _, _ in at if s >= b) or at and _HAS.search(text[:start]):
        return False                                       # the target of one bar is no line across the others
    if _strangers(before.replace(ABOVE, " ")):
        return False                                       # "Competitors: the average is 72%"
    part = ab.scope(bare, lambda c: "\x02" in c, before)
    if part is None or _NOT.search(part) or _TO_COME.search(part):
        return False
    adds, owned = _adds_up(ab, unit), {stem(w) for w in [*whose, *name.split()[1:]]}
    if (owned | {stem(w) for w in _WORD.findall(bare)}) & _SPELL - ab.words or adds and owned & _SUM:
        return False                                       # a target for a month, or for the sum
    if re.fullmatch(rf"(?i){_AVERAGE}|(?:ال)?(?:متوسط|وسيط)", name) and owned <= _SUM and not min(row) <= v <= max(row):
        return False                                       # no average of these bars lies outside them

    # who the sentence speaks of: the bars it names, all of them, or so many of them
    k, vdec = len(cats), CM.decimals_of(row)
    left = ab._blank(bare)
    count = None                                           # how many bars stand that way, when it says
    if _WHOLE.search(left):
        left, count = _WHOLE.sub(" ", left), k if not at else None
    if _NOBODY.search(left):
        left, count = _NOBODY.sub(" ", left), 0
    c = _COUNTED.search(left)
    if c:
        if c.group("of") and _count(c.group("of")) != k:
            return False
        count = _count(c.group("n") or c.group("n2"))
        left = left[:c.start()] + " " + left[c.end():]
    if at:
        left = _IS_A.sub(" ", left)
    rest = {q for w in _WORD.findall(left) for q in ({stem(w)} | ({stem(w[1:])} if w[0] in "وفبلك" and len(w) > 3 else set()))} - ab.words
    if rest & (_STRANGERS | _NOUNS) or not at and rest & _SOME or _SHARE.search(left):
        return False                                       # "the largest cities score an average of 82%"
    if adds and (rest & _SUM or _GOAL.search(name) and not at and count is None):
        return False                                       # "Sales beat the target of $25M": the sum of them did
    for f in figures(re.sub(_COUNTED, " ", part)):         # the other figures of the sentence are the bars', or a count
        if not (f.kind == "plain" and f.dec == 0 and f.value <= k or any(
                _is(f, r, unit, vdec) or _is(f, abs(r - v), unit, vdec) for r in row)):
            return False

    named = [row[j] for j in dict.fromkeys(j for _, _, j in at)]
    if _NEAR.search(part):
        return all(abs(r - v) <= 0.1 * v for r in named or row)
    way = _way(part, ab)
    if way is None:
        return False
    if not way:
        return True
    there = [r for r in row if (r - v) * way > 0 or r == v and (way > 0 or _MEETS.search(part))]
    if count is not None:
        return len(there) == count
    if named:
        return all(r in there or r == v for r in named) and (not _ONLY.search(part) or len(there) == len(named))
    return (sum(row) / k - v) * way >= 0                   # "Satisfaction beat the target of 75%": on the whole it did
