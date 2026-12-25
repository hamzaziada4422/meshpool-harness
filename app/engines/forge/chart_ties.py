"""P14, the second look: a figure whose sentence the exact reading (chart_claims.py) could not place.

"Enterprise contracts bring $94M" beside a bar of 84: "contracts" is no word of the chart, so nothing says for certain that
the figure is the bar's. But the clause names the bar, the verb says what a bar has or brings, the unit is the chart's, no
other thing is counted, and the figure is of the bar's size. A figure tied to the chart by all of these is read as the bar's
value. One of another size ("Opening in Bergen cost $9M"), another unit, another measure or another verb ("raised", "opened")
is left alone."""
from __future__ import annotations

import re

from . import chart_claims as CC
from . import chart_words as CW

_LEVEL_AT = re.compile(r"(?i)\b(?:at|to|reach(?:es|ed)?|hit|hits|stood at|down to|up to|is|was|were|are)\s+(?:only\s+|just\s+|about\s+)?[$€£]?$")
LOW, HIGH = 0.35, 3.0                                      # a misquote is of the size of the value it misquotes


def like(v: float, u: str, held: list, scale: float | None, scales: dict) -> bool:
    """Is the figure of the size of one of these values? A slip of the decimal point (420 for 42) counts as well."""
    s = scales.get(u, 1)
    ways = [abs(v)] if u in ("%", "pp", "x") else [abs(v) * s / scale] if scale and (s > 1 or abs(v) >= 1000 or scale > 1 and not u) else [abs(v) * s / k for k in (1, 1e3, 1e6, 1e9)] + [abs(v)]
    if scale and scale > 1 and not u and abs(v) < 1000:
        ways.append(abs(v))                                # "sells 340" beside a chart in thousands
    return any(h and (LOW <= w / abs(h) <= HIGH or any(abs(w / abs(h) - t) < 1e-9 for t in (10, 100, 1000, 0.1, 0.01, 0.001))) for w in ways for h in held)


def share_chart(c: dict, about: str) -> bool:
    """One row of percentages that together are the whole."""
    rows = CC.rows(c)
    tot = [sum(x for x in r if x is not None) for r in rows]
    return bool(tot) and all(80 <= t <= 101.5 for t in tot) and len(c.get("categories") or []) > 2 or bool(
        tot and re.search(r"(?i)%\s*of\b|\bshare of\b", f"{about} {c.get('unit') or ''}"))


def values(c: dict, hit: list[int], dated: bool, share: bool, both: bool = False) -> list[float]:
    """The bar's value, its bars together, the whole."""
    rows = CC.rows(c)
    if len(rows) > 1 and len(set(map(len, rows))) == 1:
        rows = rows + [[sum(x or 0 for x in col) for col in zip(*rows)]]
    out = []
    for r in rows:
        if both and len(hit) == 1 and hit[0] < len(r) and r[hit[0]] is not None:
            out += [r[hit[0]] + x for x in r if x is not None]                                 # "decisions and staffing": one of the two is not named as written
        own = [r[i] for i in hit if i < len(r) and r[i] is not None]
        out += own + ([sum(own)] if len(own) > 1 else [])
        if share and own:
            out += [sum(x for x in r if x is not None) - sum(own)]
        if not hit:
            nums = [x for x in r if x is not None]
            out += nums + [sum(nums)]
    return out


def tied(c: dict, C: CC.Clause, cl: str, q: tuple, at: int, hit: list[int], dated: bool, kind: str, chart_kind: str, noun: list[str], known: set,
         topical: bool, about: str) -> list | None:
    """The values this figure can only mean, or None when it may well be a figure of something else."""
    if _elsewhen(c, cl):
        return None
    if kind == chart_kind and {"plan", "done"} <= {CW.side(se.get("name")) for se in c.get("series") or []} and CW.side(cl) == "plan" and (
            CC._APART.search(cl[:at]) or CC._MORE.match(cl[at + len(q[0]):])):
        return [abs(a - b) for a, b in CC._apart(CC.rows(c), hit)] or None               # "March beat the budget by $0.5M"
    got = _placed(c, C, cl, q, at, hit, dated, kind, chart_kind, noun, known, topical, about)
    if got is None and not C.arabic and kind == chart_kind and (topical or hit) and not _strange(C, cl, known) and not (
            kind == "pct" and not dated and CC._CHANGED.search(cl[:at])) and not re.search(r"(?i)\bsav(?:es?|ed|ing)\b", cl) and not re.match(
            r"(?i)\s*\w+\s+(?:an?|per|every)\s+(?:day|week|month|hour)\b(?!.*\bper\b)", "" if re.search(r"(?i)\b(?:day|week|month|hour)", about + str(c.get("unit") or "")) else cl[at + len(q[0]):]) and (kind != "plain" or set(noun) & (known | C.bars) or q[2] or hit and not noun):
        return any_reading(c, hit, kind == "pct", bool(re.search(r"(?i)\band\b|&", cl)))         # every word is the chart's own: it speaks of nothing else
    return got


def _placed(c: dict, C: CC.Clause, cl: str, q: tuple, at: int, hit: list[int], dated: bool, kind: str, chart_kind: str, noun: list[str], known: set,
            topical: bool, about: str) -> list | None:
    """The values this figure has where the clause puts it, when that place is plain."""
    raw, v, u = q
    if C.arabic or kind != chart_kind and not (kind == "plain" and (chart_kind == "amount" and u or chart_kind == "pct" and CC._POINTS.match(cl[at + len(raw):]))):
        return None
    before, after = re.sub(r"[$€£]\s*$", "", cl[:at]), cl[at + len(raw):]
    share = chart_kind == "pct" and not dated and share_chart(c, about)
    verb = C.verb
    first = not CC._toks(re.sub(r"(?i)\b(?:only|just|about|some|nearly|almost|around|in \d{4})\b", " ", before)) or set(CC._toks(before)) <= {"at", "with", "only", "just", "about"}      # the figure opens the clause
    if CC._MORE.match(after) and len(hit) > 1 and C.on_bar and not dated and len(c.get("series") or []) == 1:          # "the airport job is $190M bigger than the hospital"
        own = [r[i] for r in CC.rows(c) for i in hit if i < len(r) and r[i]]
        return [abs(a - b) if kind != "pct" or chart_kind == "pct" else abs(a / b - 1) * 100 for i, a in enumerate(own) for j, b in enumerate(own) if i != j]
    if len(hit) > 1 and CC._POINTS.match(after) and chart_kind == "pct":               # "service drops 15 points from Thursday to Friday"
        return [abs(r[a] - r[b]) for r in CC.rows(c) for a in hit for b in hit if a != b and max(a, b) < len(r) and None not in (r[a], r[b])]
    bare = {C.stem(w) for w in C.main if w not in CC._SMALL}
    moved = CC._CHANGED.search(before)
    if CC._MORE.match(after) or re.match(r"(?i)\s*of\s+(?:the|its|their|this)\s+(?:gain|growth|rise|increase|drop|fall|decline|change|gap|shortfall)\b", after) or CC._BY.search(before) or CC._APART.search(before) or moved and not re.search(
            r"(?i)\b(?:to|at)\b", moved.group(1)) and (moved.group(0).split()[0].lower() == verb or verb in ("is", "are", "was", "were", "has", "have")) and (
            dated or not re.match(r"(?i)add|gain|lose|lost", moved.group(0))):
        return None                                        # a change or a gap, not where a bar stands
    if kind == "pct":
        if not share and hit and topical and _LEVEL_AT.search(before) and any(C.stem(w) in known for w in CC._toks(before.partition(verb)[2] if verb else "")):
            return values(c, hit, dated, False)            # "Friday discharges bring occupancy down to 79%"
        if not share and not hit and topical and first and not _strange(C, cl, known):
            flat = values(c, [], dated, False)             # "84% of customers are satisfied"
            return flat + [100 - x for x in flat]
        if hit and (dated and not bare and _LEVEL_AT.search(before) or C.on_bar and bare <= C.bars and C.stem(verb) in known):
            return values(c, hit, dated, False)            # "by 2020 the figure had reached 85%", "Basic loses 7% of its customers"
        of = re.match(r"(?i)\s*of\s+(?:the\s+|all\s+)?(\w+)", after)
        if share and hit and of and of.group(1).lower() in CC._toks(str(c.get("unit") or "")):
            return values(c, hit, dated, True, bool(re.search(r"(?i)\band\b|&", cl)))          # "only 28% of the week selling", unit "% of the week"
        if hit and topical and noun and noun[0] in known:
            return values(c, hit, dated, False)            # "planes fly 91% full in summer"
        if not share or not hit or dated:
            return None
        if verb and not first and verb not in CW.HOLDS and C.stem(verb) not in known and not re.search(r"(?i)\bof\b", after):
            return None
        whole = re.match(r"(?i)\s*of\s+(?:the\s+|its\s+|our\s+|all\s+|their\s+)*([a-z-]+)(?:\s+([a-z-]+))?", after)
        if whole and set(filter(None, whole.groups())) & (CC._OUTLAYS | set("time hours day days year years income profit staff stock pay salary".split())) - \
                {w for w in known}:
            return None                                    # "9% of sales on adverts" is of another whole
        if verb in ("spend", "spends", "spent", "invest", "invests", "invested") and C.stem(verb) not in known:
            return None
        return values(c, hit, dated, True, bool(re.search(r"(?i)\band\b|&", before)))
    if noun and not set(noun) & known and not u:
        return None                                        # another thing is counted
    if C.object_before(at) and not set(noun) & known:
        return None
    holds = verb in CW.HOLDS or verb == "cost" and kind == "plain" or C.stem(verb) in known if verb else False
    if verb in CC._OUTLAY and re.search(r"(?i)\b(?:average|basket|typical|value)\b", about) and not re.search(r"(?i)\bon\b", after):
        holds = True                                       # "families spend $104 a visit" beside the average basket
    if hit and not dated:
        if C.on_bar and len(bare) > 1 and any(w not in CC._SMALL | CC._SELF and C.stem(w) not in known | C.bars | C.series for w in C.main):
            return None                                    # "Salar capex is $97m" beside a chart of royalty
        holds = holds or kind != "plain" and C.on_bar and bare <= C.bars and bool(_LEVEL_AT.search(before))      # "Alpine trades at 12.2x"
        head = [w for w in C.main if w not in CC._SMALL]
        if holds and (C.on_bar or C.stem(verb) in known and set(noun) & known or first or all(C.stem(w) in known for w in head)) or not verb and first:
            return values(c, hit, dated, False)
        return None
    if hit:
        if topical and holds or _LEVEL_AT.search(before) and holds:
            return values(c, hit, dated, False) + _steps_to(c, hit)
        return None
    whole = values(c, [], dated, False)
    if not dated and (holds or verb in ("run", "runs", "ran", "last", "lasts", "lasted")) and noun and set(noun) & {C.stem(w) for w in CC._toks(str(c.get("unit") or ""))} and C.main and set(C.main) <= CC._SMALL and not C.pronoun:
        return [sum(x for x in r if x is not None) for r in CC.rows(c)] + whole[-1:]           # "the project runs for 62 weeks"
    if not dated and verb and C.stem(verb) in known and C.main[:1] == ["the"] and len(C.main) == 2 and (set(noun) & known or u):
        return [sum(x for x in r if x is not None) for r in CC.rows(c)] + whole[-1:]           # "the fleet caught 1.36 million tonnes"
    if CC._ALL.search(cl) and holds or topical and holds and (C.group or C.stem(verb) in known and set(C.main) <= CC._SMALL or C.main and all(
            w in CC._SMALL or C.stem(w) in known for w in C.main) and not dated):
        return whole
    if CW.side(cl) == "plan" and any(CW.side(se.get("name")) == "plan" for se in c.get("series") or []) and verb in CC._OUTLAY | CW.HOLDS:
        return whole                                       # "the project cost $18.4M against a plan of $13.0M"
    if kind == "plain" and noun and set(noun) & known and topical and not C.verb_at and not C.foreign and dated:
        return whole + _steps_to(c, [])                    # "over five years 12,900 homes went up"
    return None


def _steps_to(c: dict, hit: list[int]) -> list[float]:
    """By how much each period named moved on the one before; without one, every step."""
    return [abs(r[i] - r[i - 1]) for r in CC.rows(c) for i in hit or range(len(r)) if 0 < i < len(r) and r[i] is not None and r[i - 1] is not None]


def _elsewhen(c: dict, cl: str) -> bool:
    """The clause is about a year the chart does not show."""
    return bool(set(re.findall(r"\b(?:19|20)\d\d\b", cl)) - set(re.findall(r"\b(?:19|20)\d\d\b", " ".join(map(str, [*(c.get("categories") or []), *(se.get("name") for se in c.get("series") or [])])))))


def _strange(C: CC.Clause, cl: str, known: set) -> bool:
    """Does the clause bring in a thing the chart does not know?"""
    ws = CC._toks(cl)
    said = known | C.bars | C.series
    return any(not (w in CC._SMALL or w in CW.HOLDS or w in ("cost", "costs") or w in CW.PLAN or w in CW.DONE or w[0].isdigit() or w.endswith("ly") or C.stem(w) in said
                    or CC._CHANGED.search(w) or CC._APART.search(w) or CC._MORE.match(w) or "-" in w and all(C.stem(p) in said for p in w.split("-"))) for w in ws)


def any_reading(c: dict, hit: list[int], share: bool, both: bool) -> list[float]:
    """Everything the chart says of the bars named, or of all of them: values, sums, and the step from one to another."""
    rows = CC.rows(c)
    out = values(c, hit, False, share, both) + (values(c, [], False, False)[-1:] if hit else [])
    for r in rows + ([[sum(x or 0 for x in col) for col in zip(*rows)]] if len(rows) > 1 else []):
        for i in hit or range(len(r)):
            out += [abs(r[i] - x) for x in r if i < len(r) and r[i] is not None and x is not None and x != r[i]]
    return out + [abs(a - b) for a, b in CC._apart(rows, hit)] * (len(rows) > 1)
