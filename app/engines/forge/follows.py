"""What follows from a table, whatever it is about: sales by month, wards, loans, a league. Each figure of a line is looked for among the
values its own words ask for (this row, that column, the average, the share, the change), and what a line says without a figure
(the largest, two are done, it fell in May, half of all, Ana owns it) is worked out again.

    tab = table(rows, labels)
    wrong(text, tab) -> why the table shows the line to be false, or ""
    borne(text, tab, ...) -> the values the line may state: see truth.line_problem
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from itertools import combinations

from .whole import MONTH, NOT_ADDED, day, number

_UNIT = {"usd", "eur", "aed", "sar", "gbp", "egp", "qar", "kwd", "m", "mn", "k", "bn", "000", "000s", "million", "thousand", "billion", "percent", "pct", "avg", "average",
         "of", "per", "the", "a", "in", "and", "to", "by", "for", "at", "on", "no", "total", "number", "count", "is", "it", "all", "each", "with", "from", "rate", "amount"}
_NUMW = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "both": 2}
_NW = "|".join(_NUMW)
_MON = "january february march april may june july august september october november december".split()
# the word of a line on the left, the column it speaks of on the right
_SYN = [(r"people|staff|employ\w*|headcount|workforce|team members", r"headcount|employee|staff|people"), (r"left|leavers?|quit|attrition|turnover", r"leaver|attrition"),
        (r"sales|turnover|revenue|takings|earns?|earned|brings? in|brought in|generat\w+|income|returns?|returned", r"revenue|sales|income|amount"), (r"costs?|spend\w*|spent|expens\w+|budget\w*", r"cost|spend|expens|cogs|budget|actual"),
        (r"sign-?ups?|joined|new (?:customers|members|subscribers)", r"\bnew\b|sign"), (r"consum\w+|energy|power", r"electric|energy|kwh|mwh|consum"), (r"stay\w*", r"stay"), (r"wait\w*", r"wait"), (r"rated|ratings?|scor\w+|satisf\w+", r"rating|score|quality|satisf"), (r"pric\w+|expensive|cheap\w*|dear\w*", r"price|cost|rent|premium|fee"),
        (r"match\w*|games?|played", r"played|matches|games"), (r"won|wins?|victor\w+", r"\bwon\b|wins"), (r"lost|loss\w*|lose\w*|defeat\w*", r"\blost\b|loss", r"leaver|churn"), (r"drew|draws?", r"drawn?"), (r"scored", r"goals for|score"), (r"conceded?", r"against"),
        (r"cover|coverage", r"dscr|cover"), (r"rents?|rental", r"rent"), (r"visitors?|traffic|visits?", r"visit|session|traffic"), (r"orders?|ordered", r"order|quantity|units"),
        (r"sold|sells?|outsells?|units|volumes?|plates|dishes", r"sales|sold", r"units|quantity|orders"), (r"claims?", r"claim"), (r"paid|payouts?", r"paid"), (r"defect\w*|fault\w*", r"defect"), (r"profit\w*|margins?", r"profit|margin|ebitda"),
        (r"stocks?|inventory", r"stock|inventory"), (r"exposure|book|portfolio|lend\w*|loans?", r"exposure|loan|balance"), (r"pipeline|value|worth", r"value|amount|deal"), (r"late|punctual|on time", r"on.?time|late"),
        (r"energy|electricity|power|consum\w+|use[sd]?|usage", r"kwh|mwh|energy|electric|consum|usage"), (r"area|space|size|metres?", r"sqm|area|size|metre|m2"), (r"retain\w*|retention|kept|keeps?", r"retention"), (r"churn\w*", r"churn")]
_SYN = [(re.compile(rf"(?i)\b(?:{a})\b"), [re.compile(rf"(?i)(?:{x})") for x in b]) for a, *b in _SYN]


def _by_word(cols, a, b, text):
    """The columns another word of the line speaks of: the first of the patterns that finds one."""
    return next((got for x in b if (got := [c for c in cols if x.search(c.name)])), []) if a.search(text) else []
_BASE = re.compile(r"(?i)\b(?:prior|previous|last year|budget(?:ed)?|plan(?:ned)?|target|forecast|before|py|ly)\b")
_LOW_IS_GOOD = re.compile(r"(?i)cost|spend|expens|wait|defect|churn|\blost\b|readmi|against|leaver|error|incident|complaint|no.?show|delay|stay|cac|loss|ltv|debt|days|claim")


@dataclass
class Col:
    name: str
    vals: list
    adds: bool = True
    pct: bool = False
    scale: float = 1.0
    parts: tuple = ()                                       # (kind, a, b) of a column worked out from two others
    words: frozenset = frozenset()

    def of(self, idx, how="sum"):
        """This column over some rows: the sum, or for a rate its average; a ratio is that of the sums."""
        if self.parts and self.parts[0] in ("ratio", "gain"):
            _, a, b = self.parts
            pairs = [(a.vals[i], b.vals[i]) for i in idx if a.vals[i] is not None and b.vals[i] is not None]
            x, y = sum(p[0] for p in pairs), sum(p[1] for p in pairs)
            if not y:
                return None
            return x / y if self.parts[0] == "ratio" else (x - y) / abs(y) * 100
        got = [self.vals[i] for i in idx if self.vals[i] is not None]
        return None if not got else sum(got) if how == "sum" else sum(got) / len(got)


@dataclass
class Tab:
    rows: list
    names: list                                             # of each row: the ways a line may write it
    cols: list = field(default_factory=list)
    more: list = field(default_factory=list)                # columns that follow from two of them
    kinds: dict = field(default_factory=dict)               # a column of words -> its values
    when: list | None = None                                # the rows stand in time: their dates or years
    part: bool = False                                      # only the largest rows of a longer table
    past: bool = False                                      # a column holds the same figure of an earlier year
    of_groups: bool = False                                 # one row for each group of another table

    @property
    def every(self):
        return list(range(len(self.rows)))


def _stem(w: str) -> str:
    w = re.sub(r"mi(?:tted|ts|ssions?)$", "mit", w.lower())
    for a, b in (("ies", "y"), ("sses", "ss"), ("ches", "ch"), ("s", "")):
        if w.endswith(a) and len(w) > len(a) + 2 and not w.endswith("ss"):
            return w[:-len(a)] + b
    return w


def _tokens(s: str) -> list[str]:
    return [_stem(w) for w in re.findall(r"[^\W_]+", s) if w.lower() not in _UNIT]


def _alike(a: str, b: str) -> bool:
    if a == b:
        return True
    k = min(len(a), len(b))
    return k >= 5 and a[:max(5, k - 2)] == b[:max(5, k - 2)] and not (a.isdigit() or b.isdigit())


def _scale(h: str) -> float:
    cur = r"(?:USD|EUR|AED|SAR|GBP|EGP|QAR|KWD|[$€£])\s*"
    if re.search(rf"(?i){cur}(?:m|mn|mln|million)s?\b|\((?:{cur})?(?:m|mn|million)s?\)|\b(?:mn|million|millions)\b", h):
        return 1e6
    if re.search(rf"(?i){cur}(?:bn|billion)\b|\b(?:bn|billion|billions)\b", h):
        return 1e9
    return 1e3 if re.search(r"(?i)\bk\b|\bthousands?\b|['’]?000s?\b", h) else 1.0


def _writes(v: str) -> list[str]:
    """The ways a line writes a row's name: Jan 2026 as January, Standing desk as standing desks, Corvo Air as Corvo."""
    v = v.strip()
    out = [re.escape(v) + (r"(?:s|es)?" if v[-1:].isalpha() else "")]
    d = day(v)
    if d and re.match(r"(?i)[a-z]{3}", v):
        m = _MON[d.month - 1]
        out = [rf"{m}(?: {d.year})?", rf"{m[:3]}(?: {d.year})?\b"] if m != "may" else [rf"(?-i:May)(?: {d.year})?"]
    elif d and re.fullmatch(r"\d{4}-\d\d", v):
        out.append(rf"{_MON[d.month - 1]}(?: {d.year})?")
    elif m := re.fullmatch(rf"(?i){MONTH}", v):
        full = next(x for x in _MON if x.startswith(v.lower()[:3]))
        out = [rf"(?:{full}|{full[:3]})"] if full != "may" else ["(?-i:May)"]
    elif m := re.fullmatch(r"(?i)((?:19|20)\d\d)[ -]?(q[1-4])|(q[1-4])[ -]?((?:19|20)\d\d)", v):
        y, q = m.group(1) or m.group(4), (m.group(2) or m.group(3)).upper()
        out = [rf"{y}[ -]?{q}", rf"{q}(?: of)?[ -]?{y}", rf"{q}\s?['’]?{y[2:]}\b"]
    elif " " in v and v.isascii():
        out.append(re.escape(v).replace(r"\ ", r"[ -]") + "(?:s|es)?")
    return out


def by_group(rows: list[dict], label: list[str]) -> list[Tab]:
    """The same table added up by each of its groups and by month, where it lists orders, claims or deals: "the North sells most"."""
    t = table(rows, label)
    if t.when or t.part or len(rows) < 6:
        return []
    what = _tokens(next(iter(rows[0])))
    out, by = [], dict(t.kinds)
    for c in rows[0]:
        d = [day(r.get(c)) for r in rows]
        if all(d) and 1 < len({(x.year, x.month) for x in d}) <= min(24, len(rows) // 2) and c != next(iter(rows[0])) and not re.search(r"(?i)open|matur|expir|renew|due|end|start", c):
            by["Month"] = [f"{_MON[x.month - 1][:3].title()} {x.year}" for x in d]
            break
    for c, vals in by.items():
        keys = [v for v in dict.fromkeys(vals) if v]
        if not 2 <= len(keys) <= len(rows) * 0.75 or {k.lower() for k in keys} <= {"yes", "no"}:
            continue
        if c == "Month":
            keys.sort(key=lambda k: day(k))
        some = []
        for k in keys:
            idx = [i for i, v in enumerate(vals) if v == k]
            row = {c: k, "Number": str(len(idx))}
            for col in t.cols:
                v = col.of(idx, "sum" if col.adds else "mean")
                row[col.name if col.adds else f"Average {col.name}"] = "" if v is None else repr(round(v, 6))
            some.append(row)
        g = table(some, [c])
        g.of_groups = True
        for x in g.cols:
            if x.name == "Number":
                x.words = frozenset([*what, "number", "row"])
            x.adds = x.adds and not x.name.startswith("Average ")
        out.append(g)
    return out


def table(rows: list[dict], label: list[str]) -> Tab:
    heads = list(rows[0])
    n = len(rows)
    if len({str(r.get(label[0]) or "").strip().lower() for r in rows}) < n:      # "Motor" of three regions: a group, no row's name
        label = [c for c in label[1:] if len({r.get(c) for r in rows}) == n]
    names = [[p for c in label for p in _writes(str(r.get(c) or "")) if len(str(r.get(c) or "").strip()) > 1] for r in rows]
    firsts = [re.split(r"[\s(]", str(r.get(label[0]) or "").strip())[0] for r in rows] if label else []
    for i, w in enumerate(firsts):                          # "Corvo" for Corvo Air, where no other row begins so
        if len(w) >= 4 and w.isalpha() and w[0].isupper() and w != str(rows[i].get(label[0])).strip() and sum(w.lower() in str(r.get(label[0])).lower().split() for r in rows) == 1 and \
                not any(_alike(_stem(w), t) for h in heads for t in _tokens(h)):
            names[i].append(f"(?-i:{re.escape(w)})")
    t = Tab(rows, names, part=heads[0].startswith("Largest rows by "))
    dates = [day(r.get(heads[0])) or ((int(m.group()),) if (m := re.fullmatch(r"(?:FY)?((?:19|20)\d\d)", str(r.get(heads[0]) or "").strip())) and (m := re.search(r"\d{4}", m.group())) else None) for r in rows]
    if not all(dates):
        q = [re.fullmatch(r"(?i)(?:((?:19|20)\d\d)[ -]?q([1-4])|q([1-4])[ -]?((?:19|20)\d\d))", str(r.get(heads[0]) or "").strip()) for r in rows]
        dates = [(int(m.group(1) or m.group(4)), int(m.group(2) or m.group(3))) for m in q] if all(q) else dates
    if not all(dates):
        ms = [next((k for k, x in enumerate(_MON) if x.startswith(str(r.get(heads[0]) or "").strip().lower()[:3]) and re.fullmatch(rf"(?i){MONTH}", str(r.get(heads[0]) or "").strip())), None) for r in rows]
        dates = [(m,) for m in ms] if all(m is not None for m in ms) and len(set(ms)) == n else dates
    if all(dates) and len({type(d) for d in dates}) == 1 and list(dates) == sorted(dates) and len(set(dates)) == n:
        t.when = dates
    for c in heads:
        got = [str(r.get(c) or "").strip() for r in rows]
        if c in label or c == "also written" or c.startswith("that total"):
            continue
        filled = [g for g in got if g]
        nums = [number(g) if g else None for g in got]
        if filled and all(re.fullmatch(r"(?:19|20)\d\d", g) for g in filled) or sum(day(g) is not None for g in filled) >= 0.7 * n:
            continue
        if len(filled) >= 0.7 * n and sum(v is not None for v in nums) >= 0.9 * len(filled):
            pct = "%" in c or bool(re.search(r"(?i)\bpercent|\bpct\b", c)) or sum(g.endswith("%") for g in filled) > n / 2
            t.cols.append(Col(c, nums, not pct and not NOT_ADDED.search(re.sub(r"\([^)]*\)", "", c)) and not c.startswith("Average "), pct, _scale(c), (), frozenset(_tokens(c))))
        elif len(set(filled)) <= max(12, n // 2) and max(map(len, filled), default=99) <= 40:
            t.kinds[c] = got
    big = [c for c in t.cols if c.adds and all(v is not None for v in c.vals)][:9]
    base = [c for c in t.cols if _BASE.search(c.name)]
    for a, b in combinations(t.cols, 2):
        ya, yb = re.search(r"\b(?:19|20)\d\d\b", a.name), re.search(r"\b(?:19|20)\d\d\b", b.name)
        if ya and yb and a.name.replace(ya.group(), "") == b.name.replace(yb.group(), "") and ya.group() != yb.group():
            old, new = (a, b) if ya.group() < yb.group() else (b, a)
            t.past = True
            t.more.append(Col(f"{new.name} less {old.name}", [None if x is None or y is None else x - y for x, y in zip(new.vals, old.vals)], new.adds, new.pct, new.scale, ("over", new, old), new.words | old.words))
            t.more.append(Col(f"{new.name} against {old.name}", [None if x is None or not y else (x - y) / abs(y) * 100 for x, y in zip(new.vals, old.vals)], False, True, 1, ("gain", new, old), new.words | old.words))
    t.past = t.past or any(re.search(r"(?i)prior|previous|last year|\b[pl]y\b", b.name) for b in base)
    for b in base:                                          # this year against the last, the actual against the budget
        cur = [c for c in t.cols if c is not b and not _BASE.search(c.name) and c.pct == b.pct and (c.words & b.words or re.search(r"(?i)actual|spent|outcome|this year|current", c.name))]
        for c in cur[:1]:
            t.more.append(Col(f"{c.name} less {b.name}", [None if x is None or y is None else x - y for x, y in zip(c.vals, b.vals)], c.adds, c.pct, c.scale, ("over", c, b), c.words | b.words))
            t.more.append(Col(f"{c.name} against {b.name}", [None if x is None or not y else (x - y) / abs(y) * 100 for x, y in zip(c.vals, b.vals)], False, True, 1, ("gain", c, b), c.words | b.words))
    for a, b in combinations(big, 2):
        for x, y in ((a, b), (b, a)):
            if any(y.vals):
                t.more.append(Col(f"{x.name} / {y.name}", [p / q if q else None for p, q in zip(x.vals, y.vals)], False, False, x.scale / y.scale, ("ratio", x, y), x.words | y.words))
        if a.scale == b.scale and re.search(r"(?i)revenue|sales|income|amount|price|value|goals for", a.name) and re.search(r"(?i)cost|cogs|spend|expens|against", b.name):
            t.more.append(Col(f"{a.name} less {b.name}", [p - q for p, q in zip(a.vals, b.vals)], True, False, a.scale, ("less", a, b), a.words | b.words | {"profit", "margin"}))
    for p in t.cols:                                        # a deal's value by its probability
        if p.pct and re.search(r"(?i)probab|likel|chance", p.name) and None not in p.vals:
            for q in big[:3]:
                t.more.append(Col(f"{q.name} x {p.name}", [x * y / 100 for x, y in zip(q.vals, p.vals)], True, False, q.scale, ("weighted", q, p), frozenset({"weighted"})))
    for p in t.cols:                                        # a price for each and how many: what they come to
        if not p.adds and not p.pct and re.search(r"(?i)price|cost|rent|fee|value", p.name):
            for q in [c for c in big if not re.search(r"(?i)USD|EUR|AED|SAR|GBP|revenue|cost|spend|[$€£]", c.name)][:4]:
                if all(v is not None for v in p.vals):
                    t.more.append(Col(f"{q.name} x {p.name}", [x * y for x, y in zip(q.vals, p.vals)], True, False, p.scale * q.scale, ("times", q, p), q.words | p.words | {"worth", "value", "revenue"}))
    prices = [c for c in t.cols if not c.pct and re.search(r"(?i)price|cost", c.name) and not c.adds]
    if len(prices) >= 2 and (hi := next((c for c in prices if re.search(r"(?i)price", c.name)), None)) and (lo := next((c for c in prices if re.search(r"(?i)cost", c.name)), None)):
        each = [None if x is None or y is None else x - y for x, y in zip(hi.vals, lo.vals)]
        for q in [c for c in big if re.search(r"(?i)unit|order|sold|sales|quantity|qty", c.name)][:1]:
            if None not in each:
                t.more.append(Col(f"{q.name} x margin", [x * y for x, y in zip(q.vals, each)], True, False, hi.scale * q.scale, ("less", hi, lo), frozenset({"margin", "profit", "contribution"})))
        t.more.append(Col("margin for each", [None if x is None or y is None else x - y for x, y in zip(hi.vals, lo.vals)], False, False, 1, ("less", hi, lo), frozenset({"margin", "profit", "contribution"})))
        t.more.append(Col("cost of the price", [None if not x or y is None else y / x for x, y in zip(hi.vals, lo.vals)], False, False, 1, ("ratio", lo, hi), hi.words | lo.words | {"margin"}))
    return t


# ---- what a line speaks of
_MODAL = re.compile(r"(?i)\b(?:should|must|could|would|will|may|might|let us|let's|we (?:propose|recommend|suggest)|recommend\w*|propos\w+|target\w*|aim\w*|goal|plan to|if|unless|expected?|forecast)\b")
VERBS = (r"set|cap|keep|aim|target|limit|cut|raise|reduce|hold|order|bring|review|move|hire|grow|lift|increase|renegotiate|negotiate|push|launch|shift|focus|build|offer|allocate|give|plan|expand|fix|train|add|visit|"
         r"ask|meet|check|audit|start|stop|pause|close|open|sign|agree|test|pilot|run|use|make|protect|prioriti[sz]e|invest|double|halve|replace|drop|retire|promote|reprice|price|put|send|share|track|monitor|"
         r"copy|roll out|rebalance|retain|recruit|schedule|introduce|assign|approve|spend|save|win|defend|escalate|require|tighten|consolidate|extend|renew|end|sell|buy|market|merge|scale|speed|trim|freeze|"
         r"redirect|repeat|secure|settle|simplify|standardi[sz]e|strengthen|support|switch|take|tie|turn|update|upgrade|warn|write|bundle|feature|remove|redesign|relist|reserve|convert|chase|call|book|bid|lower|maintain|"
         r"ensure|commit|develop|demand|discuss|explore|investigate|improve|insist|look|refresh|refer|reward|clear|collect|confirm|contact|continue|create|decide|deliver|design|finish|follow|install|manage|measure|negotiate")
IMPERATIVE = re.compile(rf"(?i)^\W*(?:(?:next|first|then|now|also|step \d+|q[1-4]|action)\W+)?(?:{VERBS})\b(?!\s*(?:is|are|was|were|has|have|had|rose|fell|grew|leads?|takes|makes|brings|holds|\w+ed)\b)")
_NOT = re.compile(r"(?i)\b(?:not|never|nor|neither|no longer|isn't|aren't|doesn't|didn't|wasn't|without|except|excluding|apart from|other than|instead|unlike|only|besides|nearly|almost|or)\b")
_SPLIT = re.compile(rf"(?i)[;:|]\s+|\.\s+|,\s+(?!\d{{3}})|\s+(?:while|whereas|but|although|though|yet)\s+|\s+and\s+(?=(?:the )?(?:{_NW}|\d+)\s+(?!%)[a-z])|\s+and\s+(?=(?:only |just )?(?:are|is|has|have|fell|rose|grew|recovered)\b)")


def clauses(text: str) -> list[tuple[int, int]]:
    cut = [0]
    for m in _SPLIT.finditer(text):
        cut += [m.start(), m.end()]
    cut.append(len(text))
    return [(a, b) for a, b in zip(cut[::2], cut[1::2]) if text[a:b].strip()]


def asks(text: str, t: Tab | None = None) -> bool:
    """Is the line a request ("Cut the spend"), not a department called Support that scores lowest?"""
    m = IMPERATIVE.match(text)
    return bool(m) and not (t and any(re.match(rf"(?i)\W*(?:{p})(?![\w-])", text) for ps in t.names for p in ps))


def named(text: str, t: Tab) -> list[int]:
    out = []
    words = {_stem(w) for w in re.findall(r"[^\W_]+", text)}
    for i, r in enumerate(t.rows):                          # a question of a survey is spoken of in other words
        own = set(_tokens(str(next(iter(r.values()), "")))) - {"i", "my", "would", "do", "you", "are", "was"}
        if len(own) >= 2 and len(str(next(iter(r.values()), "")).split()) >= 4 and len(own & words) >= max(2, 0.7 * len(own)):
            out.append(i)
    if len(out) == 1:
        return out
    out = []
    for i, ps in enumerate(t.names):
        for p in ps:
            m = re.search(rf"(?i)(?<![\w-])(?<!\w['’]){p}(?!\w|-\w*\d)", text)
            if not m:
                continue
            w = m.group(0)
            if t.of_groups:
                out.append(i)
                break
            if " " not in w and w.isalpha() and w.islower() and not re.search(r"(?i)\bthe\s+$", text[:m.start()]) and w not in _MON and not (w.endswith("s") and len(w) > 6):
                continue                                    # "29 people left" speaks of no department called People
            out.append(i)
            break
    if not out and len(g := {c: set(idx) for c, _, idx in reversed(groups(text, t))}) > 1 and not t.of_groups:
        met = set.intersection(*g.values())                 # the motor claims of Dubai
        if len(met) == 1 and len({c for c, _, _ in groups(text, t)}) == len(groups(text, t)) and not re.search(r"(?i)\b(?:all|every|most|none|no|both|only)\b", text):
            out.append(min(met))
    if t.when and not out:
        key = "|".join(re.escape(k) for k in {*_tokens(next(iter(t.rows[0]))), "month", "quarter", "year", "period"})
        if re.search(rf"(?i)\b(?:newest|latest|most recent|last)\s+(?:{key})\b", text):
            out.append(len(t.rows) - 1)
        if re.search(rf"(?i)\b(?:oldest|earliest|first)\s+(?:{key})\b", text):
            out.append(0)
    if len(out) > 1:                                        # "Office chair" is no "Chair" as well
        spans = {i: max((m.span() for p in t.names[i] for m in re.finditer(rf"(?i)(?<![\w-]){p}(?![\w-])", text)), key=lambda s: s[1] - s[0], default=(-1 - i, -1 - i)) for i in out}
        out = [i for i in out if not any(j != i and spans[j][0] <= spans[i][0] and spans[i][1] <= spans[j][1] and spans[j] != spans[i] for j in out)]
    return out


def spoken(text: str, t: Tab) -> list[Col]:
    """The columns a line speaks of, the best match for each of its words."""
    toks = [(_stem(w)) for w in re.findall(r"[^\W_]+", text)]
    toks = [w for w in toks if w not in _UNIT]
    hit: dict = {}
    for c in t.cols:
        got = {k for k in c.words if any(_alike(k, w) for w in toks)}
        bare = got - {"month", "year", "day", "week", "quarter", "hour", "patient", "customer", "client", "user", "guest"}
        if got and (bare or got == c.words) and not all(k.isdigit() for k in got):
            hit[c.name] = (c, got)
    if not hit:
        found = [c for a, b in _SYN for c in _by_word(t.cols, a, b, text)]
        ys = set(re.findall(r"\b(?:19|20)\d\d\b", text))
        kept = [c for c in found if not ys or not (y := re.search(r"\b(?:19|20)\d\d\b", c.name)) or y.group() in ys]
        return [c for c in t.cols if any(c is x for x in kept or found)]
    out = []
    for c, got in hit.values():
        cover = len(got) / max(1, len(c.words))
        if not any(o is not c and got <= g and len(g) / max(1, len(o.words)) > cover for o, g in hit.values()):
            out.append(c)
    if ys := set(re.findall(r"\b(?:19|20)\d\d\b", text)):
        out = [c for c in out if not (y := re.search(r"\b(?:19|20)\d\d\b", c.name)) or y.group() in ys] or out
    known = {k for _, g in hit.values() for k in g}
    for a, b in _SYN:                                       # a second column by another word of the line
        m = a.search(text)
        if m and not any(_alike(k, _stem(m.group(0))) for k in known):
            out += [c for c in _by_word(t.cols, a, b, text) if c not in out]
    return out


def groups(text: str, t: Tab) -> list[tuple[str, str, list[int]]]:
    """(column, value, rows) of each group a line names: "the North", "rated B", "vegetarian dishes" of a Yes and No column."""
    out = []
    for c, vals in t.kinds.items():
        head = [k for k in _tokens(c) if len(k) > 3]
        near = any(_alike(k, _stem(w)) for k in head for w in re.findall(r"[^\W_]+", text))
        for v in sorted(set(vals) - {""}, key=len, reverse=True):
            idx = [i for i, x in enumerate(vals) if x == v]
            if v.lower() in ("yes", "y", "true"):
                hit = near and not re.search(r"(?i)\b(?:not|non|no)\b", text)
            elif v.lower() in ("no", "n", "false"):
                hit = near and bool(re.search(r"(?i)\b(?:not|non)\b", text))
            elif len(v) <= 3 and v.isupper():
                hit = bool(re.search(rf"(?<![\w+-]){re.escape(v)}(?![\w+-])", text)) and (len(v) > 1 or near or bool(re.search(rf"\brated {re.escape(v)}\b", text)))
            else:
                w = re.escape(v).replace(r"\ ", r"[ -]")
                hit = len(v) > 1 and bool(re.search(rf"(?i)(?<![\w-]){w}(?:s|es|ern)?(?!\w|-\w*\d)", text)) and not any(o[1] != v and v.lower() in o[1].lower() for o in out if o[0] == c)
            if hit:
                out.append((c, v, idx))
    return out


def _short_areas(text: str, t: Tab) -> list[tuple[str, str, list[int]]]:
    """ "in the north" for the rows of "North Riyadh": the one word that sets a group apart from the others of its column."""
    out = []
    said = {w.lower() for w in re.findall(r"(?i)\b(?:in|of|across|within) the ([a-z]{4,})\b", text)}
    for c, vals in t.kinds.items() if said else ():
        kinds = {v: set(re.findall(r"[a-z]{4,}", v.lower())) for v in set(vals) - {""}}
        for v, own in kinds.items():
            if len(own) > 1 and said & (own - set().union(*(w for k, w in kinds.items() if k != v))):
                out.append((c, v, [i for i, x in enumerate(vals) if x == v]))
    return out


def spans_of_time(text: str, t: Tab) -> list[tuple[str, list[int]]]:
    """The quarters, halves and years a line speaks of, for rows that are months, quarters or years."""
    if not t.when:
        return []
    out, w = [], t.when
    month = lambda d: d.month - 1 if hasattr(d, "month") else d[0] if len(d) == 1 and d[0] < 12 else None  # noqa: E731
    year = lambda d: d.year if hasattr(d, "year") else d[0] if d[0] > 1900 else None                        # noqa: E731
    word = {"first": 1, "second": 2, "third": 3, "fourth": 4, "final": 4, "last": 4}
    if month(w[0]) is not None:
        for m in re.finditer(r"(?i)\bq([1-4])\b|\b(first|second|third|fourth|final)[ -]quarter\b", text):
            q = int(m.group(1) or word[m.group(2).lower()])
            out.append((m.group(0), [i for i, d in enumerate(w) if month(d) // 3 == q - 1]))
        if re.search(r"(?i)quarter", text) and len(w) >= 6 and re.search(r"(?i)\bfirst\b.{0,60}\b(?:second|last)\b|\bsecond\b.{0,60}\bfirst\b", text):
            out += [("first", list(range(3))), ("second", list(range(3, 6)))]
    else:
        for m in re.finditer(r"(?i)\b(first|second|third|fourth|final)[ -]quarter\b", text):
            out.append((m.group(0), [i for i, d in enumerate(w) if len(d) == 2 and d[1] == word[m.group(1).lower()]]))
    for m in re.finditer(r"(?i)\bh([12])\b|\b(first|second) half\b", text):
        h = int(m.group(1) or word[m.group(2).lower()])
        out.append((m.group(0), [i for i, d in enumerate(w) if (month(d) // 6 == h - 1 if month(d) is not None else len(d) == 2 and (d[1] - 1) // 2 == h - 1)]))
    years = sorted({year(d) for d in w} - {None})
    if len(years) > 1 and re.search(r"(?i)\bannual(?:ly)?\b|\bfull[- ]year\b|\byear(?:ly)?\b|\ba year\b", text) and len(w) > len(years):
        out += [(str(y), [i for i, d in enumerate(w) if year(d) == y]) for y in years]
    for y in years:
        if str(y) in [n for n, _ in out]:
            continue
        if re.search(rf"\b{y}\b", text) and sum(year(d) == y for d in w) > 1 and not re.search(rf"(?i)(?:q[1-4]|{'|'.join(m[:3] + '[a-z]*' for m in _MON)})\s+{y}|{y}\s*q[1-4]", text):
            out.append((str(y), [i for i, d in enumerate(w) if year(d) == y]))
    return [(n, idx) for n, idx in out if idx]


# ---- the values a line may state
_MEAN = re.compile(r"(?i)\b(?:averag\w+|mean|typical(?:ly)?|on average)\b")
_SUM = re.compile(r"(?i)\b(?:total\w*|altogether|combined|together|in all|sum(?:s|med)?|overall)\b")
_UP = r"grew|grows?|grown|growth|rose|rises?|risen|up|increas\w+|gain(?:s|ed)?|jump\w*|climb\w*|improv\w+|higher|expand\w*|added|widen\w*|recover\w*|accelerat\w+|surg\w+|doubl\w+|overspent|overspend|over budget"
_DOWN = r"fell|falls?|fallen|down|drop\w*|declin\w+|decreas\w+|lower|shrank|shrinks?|shrunk|slip\w*|dipp\w*|dips?|slid|narrow\w*|contract\w*|underspent|underspend|under budget|reduced|halved"
_MOVE = re.compile(rf"(?i)(?<!make )(?<!makes )(?<!made )(?<!take )(?<!takes )(?<!tie )(?<!ties )(?<!set )(?<!eats )\b(?:(?P<up>{_UP})|(?P<down>{_DOWN}))\b")


_PER = re.compile(r"(?i)\b(?:per|each|every|apiece|rate|ratio|convers\w+|convert\w*|roi|roas|return\w*|yield\w*|cover\w*|worth|value|average|averag\w+|costs?|attrition|turnover|churn)\b|\d\s+an?\s+[a-z]|\b(?:its|their) (?:budget|target|plan)\b|/|\bx\b|\d ?x\b|times")


# a rate with a name of its own: what stands over what
_NAMED = [(re.compile(rf"(?i){w}"), re.compile(rf"(?i){a}"), re.compile(rf"(?i){b}")) for w, a, b in (
    (r"\bleverage\b", r"debt", r"ebitda"), (r"\bloss ratio", r"paid|incurred|loss|claim", r"premium"), (r"\bnet (?:profit )?margin", r"net", r"revenue|sales|income"),
    (r"\bebitda margin", r"ebitda", r"revenue|sales"), (r"\bmargins?\b", r"cost|cogs|profit|ebit|margin|spend|expens", r"revenue|sales|income|price|amount"),
    (r"\bclick[- ]through|\bctr\b", r"click", r"impress|view"), (r"\breadmission rate", r"readmi", r"admission|discharge|patient"), (r"\b(?:attrition|staff turnover)\b", r"leaver|left|exit", r"head|staff|employee"),
    (r"\baverage (?:order|basket|ticket|deal|claim)\b", r"revenue|sales|amount|value|paid", r"order|basket|ticket|deal|claim|transaction"), (r"\bwin rate\b", r"\bwon\b|wins", r"played|bids|deals|total"))]


def _rate_named(text: str):
    return next(((w, a, b) for w, a, b in _NAMED if w.search(text)), None)


def _meant(c: Col, text: str, speaks: list[Col]) -> bool:
    """Can the line mean this column of one by the other? Both are spoken of, or a word for it is ("margin", "leverage", "per", "of its")."""
    _, a, b = c.parts
    if (n := _rate_named(text)) and c.parts[0] == "ratio":
        return bool(n[1].search(a.name) and n[2].search(b.name) and a is not b)
    names = {x.name for x in speaks}
    both = {a.name, b.name} <= names
    if c.parts[0] == "times":
        return both or bool(re.search(r"(?i)worth|value|revenue|sales|bring|tie|earn|make|takings|total", text))
    return both or bool({a.name, b.name} & names or not names) and bool(_PER.search(text) or re.search(r"(?i)\bof (?:its|their|the|all|every)\b", text))


def bounded(text: str, at: int, t: Tab) -> bool | None:
    """A figure that is a limit ("waits above 10 days", "passed 300m in 2025"): true when the rows named are on that side, or when it
    parts the rows; None when the figure is no limit of a column the line speaks of."""
    span = next(((a, b) for a, b in clauses(text) if a <= at < b), (0, len(text)))
    cl = text[span[0]:span[1]]
    speaks = spoken(cl, t) or spoken(text, t)
    more = [c for c in t.more if c.parts[0] == "ratio" and (_rate_named(cl) and _meant(c, cl, speaks) or {x.name for x in c.parts[1:]} <= {x.name for x in speaks})]
    more = [Col(c.name, [None if v is None else v * 100 for v in c.vals], False, True) if c.parts[1].scale == c.parts[2].scale else c for c in more]
    money = [c for c in t.cols if c.adds and re.search(r"(?i)USD|EUR|AED|SAR|GBP|[$€£]|amount|value", c.name)][:1]
    speaks = speaks + [c for c in money if c not in speaks and (not speaks or re.search(r"(?i)USD|EUR|AED|SAR|GBP|[$€£]", cl))]
    said, got = named(cl, t), None
    for c, idx, m in limits(cl, t, [*speaks, *more]) if speaks or more else ():
        if not m.start("n") <= at - span[0] < m.end("n"):
            continue
        only = re.search(r"(?i)\bonly\b", cl)
        over_ = [i for _, _, x in groups(cl, t) for i in x] or said or t.every
        if _MEAN.search(cl) or re.search(r"(?i)\btotal|together|combined", cl):
            v, x = c.of(over_, "mean" if _MEAN.search(cl) or not c.adds else "sum"), float(m.group("n").replace(",", ""))
            up = not re.match(r"(?i)below|under|less|fewer|lower|at most|no more|up to|within|short|cheaper", m.group("w"))
            got = got or v is not None and any((v * sc > x) == up and 0.6 < v * sc / x < 1.6 for sc in {1.0, c.scale})
            continue
        ok = (set(said) == set(idx) if only and len(said) > 1 else set(said) <= set(idx)) if said else 0 < len(idx) < len(t.rows) or bool(re.search(r"(?i)\b(?:all|every|each|none|no)\b", cl)) or \
            bool(t.when) and len(idx) > 0
        got = got or ok
    return got


def values(text: str, t: Tab, near: list[int], wide: str = "") -> list[tuple[float, str, str, frozenset]]:
    """(value, "%" or "", kind, columns) that the words of a line can speak of."""
    said, grp, sp = named(text, t), groups(text, t), spans_of_time(text, t)
    out: list = []
    every = t.every
    rest = wide or text
    if t.when and re.search(r"(?i)\b(?:since|from|on|versus|vs|against|compared (?:to|with))\s+(?:the )?\W*(?:" + "|".join(t.names[named(text, t)[0]] if len(named(text, t)) == 1 else ["$^"]) + ")", rest) and len(said) == 1 and said[0] != every[-1]:
        said = [said[0], every[-1]]
    sets = [idx for _, _, idx in grp] + [idx for _, idx in sp]
    if len(grp) > 1:
        both = set(grp[0][2]).intersection(*(g[2] for g in grp[1:]))
        either = sorted({i for g in grp for i in g[2]})
        sets += [sorted(both)] * bool(both) + [either]
    if len(said) > 1:
        sets.append(said)
    if said and re.search(r"(?i)\b(?:others?|rest|remaining|except|excluding|apart from|without|elsewhere)\b", rest):
        sets.append([i for i in every if i not in said])
    if len(said) == 1 and not re.search(r"(?i)\b(?:highest|lowest|longest|shortest|largest|smallest|best|worst|weakest|strongest|most|least|top)\b", rest):
        for vals in t.kinds.values():                       # the one it belongs to: "half of what the North sells"
            sets.append([i for i, v in enumerate(vals) if v and v == vals[said[0]]])
    if sp and len(sp) > 1:
        sets.append(sorted({i for _, idx in sp for i in idx}))
    named_ = bool(said or grp or sp)
    if not named_:
        sets += [near] * (len(near) > 1)
        for vals in t.kinds.values():
            sets += [[i for i, v in enumerate(vals) if v == x] for x in dict.fromkeys(vals) if x]
    k = next((_NUMW.get(m.group(1).lower()) or int(m.group(1)) for m in re.finditer(rf"(?i)\b({_NW}|\d{{1,2}})\b", text) if not m.group(1).isdigit() or int(m.group(1)) < len(every)), 0)
    if (m := re.search(rf"(?i)\b(?P<w>top|best|leading|first|bottom|worst|last|lowest|weakest)\s+(?P<n>{_NW}|\d{{1,2}})\b|\b(?P<n2>{_NW})\s+(?P<w2>best|top|leading|worst|largest|biggest|smallest|weakest)\b", text)) and not said:
        kk = _NUMW.get((m.group("n") or m.group("n2")).lower()) or int(m.group("n") or 0)
        rank = next((c for c in t.cols if re.search(r"(?i)\bscore\b|rating|points", c.name) and None not in c.vals), None)
        if rank and 0 < kk < len(every):
            order = sorted(every, key=lambda i: -rank.vals[i])
            sets.append(order[:kk] if re.match(r"(?i)top|best|lead|first|larg|big", m.group("w") or m.group("w2")) else order[-kk:])
    speaks = spoken(rest, t) or spoken(text, t)
    ends = bool(re.search(rf"(?i)\b(?:{_HI}|{_LO}|from|between|range\w*|as (?:low|high)|up to|max\w*|min\w*|peak\w*|spread|gap|runs?|single)\b", rest))
    cols = t.cols + t.more
    single = said or ([] if named_ else near)
    # rows above or below a value the line gives: "clinics with waits above 10 days"
    for c, idx, _ in limits(text, t, speaks):
        if 0 < len(idx) < len(every):
            sets.append(idx)
    whole = {c.name: c.of(every) for c in cols}
    for c in cols:
        put = lambda v, u, kind, c=c: out.append((v, u, kind, frozenset(x.name for x in (c.parts[1:] or (c,))) if c.parts else frozenset({c.name}))) if v is not None else None  # noqa: E731
        worked = bool(c.parts)
        if worked and c.parts[0] == "weighted" and not re.search(r"(?i)weight|expected|probab|likel|risk-adjusted", rest):
            continue
        if worked and c.parts[0] in ("ratio", "times") and not _meant(c, rest, speaks):
            continue
        if worked and speaks and c.parts[0] == "ratio" and not (set(x.name for x in c.parts[1:]) & {x.name for x in speaks}):
            continue
        us = ("%", "") if c.pct else ("",) + (("%",) if worked and c.parts[0] == "ratio" else ())

        def level(v, kind):
            if v is None:
                return
            if worked and c.parts[0] in ("over", "gain"):
                kind = "change"
            for u in us:
                put(v * 100 if u == "%" and not c.pct else v, u, kind)
                if c.scale != 1 and u == "":
                    put(v * c.scale, u, kind)
            if c.pct and re.search(r"(?i)\b(?:lost|los\w+|left|churn\w*|gone|not|without|remaining|rest)\b", rest):
                put(100 - v, "%", kind)
            if worked and c.parts[0] == "ratio" and c.parts[1].scale == c.parts[2].scale:
                put((1 - v) * 100, "%", kind)               # what is left: the margin, when the cost is part of the price
        known = [v for v in c.vals if v is not None]
        if not known:
            continue
        ks = sets + ([] if t.part or named_ and not re.search(r"(?i)\b(?:overall|whole|all|total|against|than|versus|vs|compared|average|company|group|combined)\b", rest) else [every])
        if k and (order := sorted((i for i in every if c.vals[i] is not None), key=lambda i: -c.vals[i])) and not said:
            ks += [order[:k], order[-k:]]
        for i in single or (every if not worked and not named_ and not speaks else []):
            if c.vals[i] is not None:
                level(c.vals[i], "cell")
        if not single and ends:
            level(max(known), "cell")
            level(min(known), "cell")
        if not single and t.when:
            level(c.vals[0], "cell")
            level(c.vals[-1], "cell")
        for idx in ks:
            if c.adds and not (worked and c.parts[0] in ("ratio", "gain")):
                level(c.of(idx), "sum")
            v = c.of(idx, "mean")
            level(v, "mean")
            mine = [c.vals[i] for i in idx if c.vals[i] is not None]
            if mine and idx is not every and ends:
                level(max(mine), "cell")
                level(min(mine), "cell")
        if c.adds and whole[c.name] and not t.part:                            # shares
            bases = [(whole[c.name], every)] + [(c.of(idx), idx) for idx in sets if len(idx) > 1]
            for tot, base in bases:
                for idx in [[i] for i in (single or ([] if named_ else every))] + ks:
                    v = c.of(idx)
                    if v is not None and tot and set(idx) < set(base):
                        put(v / tot * 100, "%", "share")
        # what changed or lies between two of them
        pairs = [(said[a], said[b]) for a, b in combinations(range(len(said)), 2)]
        if t.when:
            if len(said) == 1 and said[0]:
                pairs.append((said[0] - 1, said[0]))
                pairs += [(j, said[0]) for j in every if t.when[j][:0] == () and len(t.when[j]) == 2 and t.when[j] == (t.when[said[0]][0] - 1, t.when[said[0]][1])] if isinstance(t.when[0], tuple) else []
            if not said:
                pairs.append((0, len(every) - 1))
                pairs += [(i, i + 1) for i in range(len(every) - 1)] if not sp and re.search(r"(?i)\b(?:in a|on month|on quarter|on year|single|one|biggest|largest|jump\w*|each|every|consecutive|then|recover\w*)\b", rest) else []
        elif not said and not grp and _MEAN.search(rest) is None:
            hi, lo = c.vals.index(max(known)), c.vals.index(min(known))
            pairs.append((lo, hi))
        elif not said and not grp:
            pairs = []
        if t.when and not said and not sp and not grp and isinstance(t.when[0], tuple) and len(t.when[0]) == 2:      # quarters: a year of them as well
            for y in dict.fromkeys(d[0] for d in t.when):
                ks = ks + [[i for i, d in enumerate(t.when) if d[0] == y]]
                level(c.of(ks[-1], "sum" if c.adds else "mean"), "sum" if c.adds else "mean")
        if not said and len(near) == 2:
            pairs.append((near[0], near[1]))
        lv = [(c.vals[a], c.vals[b], abs(b - a) if t.when else 0) for a, b in pairs if c.vals[a] is not None and c.vals[b] is not None]
        ag = [idx for idx in sets[:12] if idx] if (grp or sp or len(said) > 1) else []
        how = "sum" if c.adds else "mean"
        lv += [(c.of(a, how), c.of(b, how), 0) for a, b in combinations(ag, 2)]
        if c.adds and (grp or sp):
            lv += [(c.of(a, "mean"), c.of(b, "mean"), 0) for a, b in combinations(ag, 2)]
        if re.search(r"(?i)averag|mean|overall|typical|rest|others?\b", rest):
            lv += [(c.of(every, "mean"), c.vals[i], 0) for i in single if c.vals[i] is not None]
            lv += [(c.of(every, "mean"), c.of(g, "mean"), 0) for g in sets]
        for a, b, gap in lv:
            if a is None or b is None:
                continue
            level(b - a, "change" if t.when else "gap")
            if a and b and not c.pct:
                put((b - a) / abs(a) * 100, "%", "change" if t.when else "gap")
                put((a - b) / abs(b) * 100, "%", "change-")
                if gap > 1 and a > 0 and b > 0:
                    put(((b / a) ** (1 / gap) - 1) * 100, "%", "change")
            elif a and b:
                put((b - a) / abs(a) * 100, "%", "points")
            if a and b:
                out.append((b / a, "x", "times", frozenset({c.name})))
                out.append((a / b, "x", "times", frozenset({c.name})))
        if worked and c.parts[0] == "over":
            for idx in [[i] for i in (single or every)] + ks:
                level(c.of(idx), "change")
        if worked and c.parts[0] == "gain":
            for idx in [[i] for i in (single or every)] + ks:
                put(c.of(idx), "%", "change")
        if worked and c.parts[0] == "ratio":
            for i in (single or []):
                if c.vals[i]:
                    out.append((c.vals[i], "x", "times", frozenset(x.name for x in c.parts[1:])))
            if not single:
                out.append((c.of(every), "x", "times", frozenset(x.name for x in c.parts[1:])))
    n = len(every)
    for idx in sets + [every]:
        out.append((float(len(idx)), "", "count", frozenset()))
        if n:
            out.append((len(idx) / n * 100, "%", "count", frozenset()))
    out.append((float(len(said)), "", "count", frozenset()))
    return out


def limits(text: str, t: Tab, speaks: list[Col]) -> list[tuple[Col, list[int], re.Match]]:
    """(column, the rows on that side, the words) for "above 10 days", "below 1.2 times", "at least 80%"."""
    out = []
    for m in _BOUND.finditer(text):
        x = float(m.group("n").replace(",", "")) * {"m": 1e6, "mn": 1e6, "million": 1e6, "k": 1e3, "thousand": 1e3, "bn": 1e9, "billion": 1e9}.get((m.group("s") or "").strip().lower(), 1)
        pct = bool(m.group("p"))
        w = m.group("w").lower()
        less = bool(re.match(r"below|under|less|fewer|lower|at most|no more|up to|within|short|cheaper", w))
        eq = bool(re.match(r"at least|at most|no more|up to|or (?:more|less)|no less|no fewer|within", w))
        for c in (speaks or t.cols) + [c for c in t.more if c.parts[0] == "gain" and {x.name for x in c.parts[1:]} & {x.name for x in speaks}]:
            if pct and not c.pct or (m.group("s") and c.pct):
                continue
            known = [v for v in c.vals if v is not None]
            for sc in {1.0, c.scale}:
                y = x / sc
                if not known or not min(known) * 0.2 <= y <= max(known) * 3:
                    continue
                out.append((c, [i for i, v in enumerate(c.vals) if v is not None and ((v <= y if eq else v < y) if less else (v >= y if eq else v > y))], m))
                break
    return out


_BOUND = re.compile(r"(?i)\b(?P<w>above|over|more than|greater than|higher than|exceed(?:s|ed|ing)?|passed|passes|topped|tops|beyond|at least|no less than|no fewer than|below|under|less than|fewer than|lower than|"
                    r"at most|no more than|up to|within|short of|cheaper than)\s+(?:the |a |about )?(?:USD|EUR|AED|SAR|GBP|[$€£])?\s*(?P<n>\d[\d,]*(?:\.\d+)?)\s*(?P<s>(?:million|thousand|billion|mn|bn|m|k)\b)?(?P<p>\s*(?:%|percent))?")


# ---- what a line says that the table shows to be false
_HI = r"highest|largest|biggest|greatest|longest|strongest|busiest|heaviest|richest|most|fastest|top|best|deepest|widest|dearest|costliest"
_LO = r"lowest|smallest|shortest|weakest|thinnest|fewest|least|cheapest|slowest|quietest|lightest|worst|poorest|bottom"
_SUP = re.compile(rf"(?i)\b(?:(?P<nth>second|third|fourth|fifth|2nd|3rd)[- ])?(?:(?P<hi>{_HI})|(?P<lo>{_LO}))\b(?![- ](?:line|management|team))")
_LEADS = re.compile(r"(?i)\b(?:(?P<hi>leads(?=\s+(?:the|in|on|by|with|all|every|[A-Za-z]+\b(?!\s+(?:cost|per|from|come|came))))|lead(?=\s+(?:the|in|on|by)\b)|led|tops?|topped|ranks? first|comes? first|came first|finish(?:es|ed)? (?:first|top)|heads?)|(?P<lo>trails?|ranks? last|comes? last|came last|lags?|finish(?:es|ed)? (?:last|bottom)))\b")
_NTH = {"second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "fifth": 5}
_JUDGED = re.compile(r"(?i)^(?:best|worst|strongest|weakest|poorest|top|bottom|leads?|led|tops?|topped|trails?|lags?|.*(?:first|last))$")
_OUT = re.compile(r"(?i)\bthan\b|\bone of\b|\bamong\b|\bat (?:most|least|best|worst)\b|\bbest[- ](?:practice|case)|\btop[- ](?:three|two|four|five|\d)|\bmost (?:of|likely|recent|important|urgent|useful|visible)\b|\bleast one\b")


def _column_of(text: str, m: re.Match, t: Tab, clause: str) -> tuple[list[Col], bool]:
    """The columns a superlative can be about, and whether the line says so in words."""
    word, after = m.group(0).lower(), re.split(r"(?i)[,;:.]| and | but | while | with | of (?:the|all|any)\b|\bin the\b", text[m.end():m.end() + 46])[0]
    if re.search(r"cheap|dear|costl", word) or re.match(r"(?i)\s+expensive", after):
        what = [c for c in spoken(after, t) if not re.search(r"(?i)price|cost|spend", c.name)]
        if what:
            return [c for c in t.more if c.parts[0] == "ratio" and c.parts[2] in what and re.search(r"(?i)cost|spend|expens|price", c.parts[1].name)], False
        got = next((g for x in (r"price|rent|fee|premium|unit cost", r"cost", r"spend|amount|value") if (g := [c for c in t.cols if re.search(rf"(?i){x}", c.name)])), [])
        return got[:1], bool(got)
    over = [c for c in t.more if c.parts[0] == "over"]
    if over and re.search(r"(?i)overspen|overrun|over budget|underspen|under budget|variance|shortfall", after):
        flip = bool(re.search(r"(?i)underspen|under budget|shortfall", after))
        return ([Col(c.name, [None if v is None else -v for v in c.vals], True) for c in over] if flip else over), True
    if re.search(r"(?i)\b(?:increase|rise|growth|gain|jump|improvement|reduction|drop|decline|decrease|fall|cut|saving)\b", after):
        gains = [c for c in t.more if c.parts[0] in ("gain", "over") and t.past]
        flip = re.search(r"(?i)\b(?:reduction|drop|decline|decrease|fall|cut|saving)\b", after)
        return [Col(c.name, [None if v is None else -v for v in c.vals], False) for c in gains] if flip else gains, False
    here = spoken(after, t)
    if (n := _rate_named(after)) and n[0].pattern != _NAMED[4][0].pattern and (got := [c for c in t.more if c.parts[0] == "ratio" and _meant(c, after, [])]):
        return got, False
    if re.search(r"(?i)\bprofit|\bmargins?\b|contribution", after) and not any(re.search(r"(?i)profit|ebit", c.name) for c in here):
        per = re.search(r"(?i)\bper\b|\ba (?:unit|plate|dish)|each|%", after)
        got = [c for c in t.more if c.parts[0] == "less" and not (per and c.adds and c.name.endswith("x margin")) and not (not per and c.name == "margin for each")]
        rates = [c for c in here if c.pct] + [c for c in t.more if c.parts[0] == "ratio" and _meant(c, "margin", [])] if "rofit" not in after else []
        flip = [Col(c.name, [None if v is None else -v for v in c.vals], False) if re.search(r"(?i)cost|cogs|spend", c.parts[1].name) and c.parts else c for c in rates if c.parts]
        return got + [c for c in rates if not c.parts] + flip or here, False
    if p := re.search(r"(?i)\b(?:per|for (?:each|every))\b\s*(.*)", clause[m.end():]):
        by = spoken(p.group(1)[:30], t)
        got = [c for c in t.more if c.parts[0] == "ratio" and any(c.parts[2] is b for b in by)]
        top = [c for c in spoken(clause[:m.end() + p.start()], t) if not any(c is b for b in by)]
        got = [c for c in got if any(c.parts[1] is x for x in top)] or got
        own = [c for c in t.cols if re.search(r"(?i)\bper\b", c.name) and c in spoken(clause, t)]
        return own or got, False
    if re.search(r"(?i)\b(?:per|a|each|for every|to|rate|ratio|through)\b|/", after):
        if not [c for c in here if re.search(r"(?i)\bper\b|rate|%", c.name)] and (r := [c for c in t.more if c.parts[0] == "ratio" and c.parts[1] in here and c.parts[2] in here
                 and re.search(r"(?i)\b(?:per|a|each|every)\b\s*(.*)", after) and c.parts[2] in spoken(re.search(r"(?i)\b(?:per|a|each|every)\b\s*(.*)", after).group(1), t)]):
            return r, True
        r = [c for c in t.more if c.parts[0] == "ratio" and (c.parts[1] in here or c.parts[2] in here or not here)]
        return ([c for c in here if re.search(r"(?i)\bper\b|rate|%", c.name)] or r) if here or r else [], False
    if here:
        return here, len(here) == 1
    extra = [c for c in t.more if c.words & set(_tokens(after)) and c.parts[0] in ("less", "times", "ratio", "gain")]
    if extra or re.search(r"(?i)growth|margin|conversion|return|efficien|cost per|value for|ratio|rate\b", after):
        return extra, False
    # "the largest catchment and its rent is below ...": what follows is said of something else than the largest
    then = re.search(r"(?i)\b(?:and|with|but|while|where|whose)\b", clause[m.end():])
    noun = _tokens(clause[m.end():m.end() + (then.start() if then else 0)])
    if then and noun and not any(w in t.kinds or w in _tokens(next(iter(t.rows[0]))) for w in noun) and not spoken(clause[:m.end() + then.start()], t):
        return None, False
    rest = spoken(clause.replace(m.group(0), " "), t)
    return rest, len(rest) == 1


def _top_wrong(clause: str, t: Tab, said: list[int], grp: list, line: str) -> str:
    if t.part or _OUT.search(clause):
        return ""
    for pat in (_SUP, _LEADS):
        for m in pat.finditer(clause):
            if _NOT.search(clause[max(0, m.start() - 26):m.start()]) or not said or len(said) > 3:
                continue
            hi = bool(m.group("hi"))
            nth = _NTH.get((m.groupdict().get("nth") or "").lower(), 1)
            if t.of_groups and any(w in t.cols[0].words for w in _tokens(clause[m.end():m.end() + 24])):
                continue                                    # the largest single order is a row of the list, not a group of it
            if t.of_groups and any(re.match(rf"(?i)[^,;.]*?\b(?:in|of|among|within|across)\s+(?:the\s+)?{re.escape(str(next(iter(t.rows[i].values()))))}(?!\w)", clause[m.end():])
                                   for i in said):
                continue                                    # "the lowest rent in North Riyadh" is about a row of the North, not about the North
            cols, sure = _column_of(clause, m, t, clause)
            if cols is None:
                continue                                    # of a thing no column is about
            if not cols:
                if re.search(r"(?i)growth|margin|conversion|return|efficien|\bper\b|value|ratio", clause[m.end():m.end() + 30]):
                    continue
                key = _tokens(next(iter(t.rows[0])))
                nxt = _tokens(clause[m.end():m.end() + 24])[:2]
                if re.match(r"(?i)best|worst|strong|weak|poor", m.group(0)):
                    known = [c for c in t.cols if c.vals[said[0]] is not None]
                    if len(said) == 1 and known and not any(c.vals[said[0]] in (max(v for v in c.vals if v is not None), min(v for v in c.vals if v is not None)) for c in [*known, *(x for x in t.more if x.vals[said[0]] is not None and x.parts[0] != "ratio")]):
                        return f"{next(iter(t.rows[said[0]].values()))} is neither first nor last of the table in anything"
                    continue
                if re.match(r"(?i)most|least|fast|slow|long|short|top|bottom", m.group(0)) and not (t.when and nxt and nxt[0] in ("month", "year", "quarter", *key)):
                    continue
                main = next((c for c in t.cols if re.search(r"(?i)\bpoints\b|^total", c.name)), None) if pat is _LEADS else t.cols[0] if t.cols and re.search(r"(?i)\bscor|\brat(?:es|ed)", clause) else None
                cols = [main or next((c for c in t.cols if c.adds), None)]
                if cols[0] is None or pat is _LEADS and not main and not t.when:
                    continue
            field_ = t.every
            for _, _, idx in [*grp, *_short_areas(clause, t)]:                    # the largest of the North, where the row is in the North
                if set(said) <= set(idx):
                    field_ = [i for i in field_ if i in idx]
            others = [i for i in named(line, t) if i not in said]
            few = re.search(r"(?i)\bof the (two|three|four|five|pair|group)\b", clause)
            if few and _NUMW.get(few.group(1).lower()) != len(t.rows):              # "of the four", where the table has just four: all of it
                continue
            good = False
            for c in cols:
                vals = {i: c.vals[i] for i in field_ if c.vals[i] is not None}
                if not all(i in vals for i in said) or len(vals) < 2:
                    good = True
                    break
                k = len(said)
                for up in ({hi, not hi} if _JUDGED.match(m.group(0)) and (_LOW_IS_GOOD.search(c.name) or not sure) else {hi}):
                    order = sorted(vals.values(), reverse=up)
                    if k == 1:
                        good = good or vals[said[0]] == order[min(nth, len(order)) - 1]
                    else:
                        good = good or sorted((vals[i] for i in said), reverse=up) == order[:k] or any(vals[i] == order[0] for i in said)
                    if nth > 1 and others and not good:
                        good = True
            if not good:
                c = cols[0]
                best = (max if hi else min)((c.vals[i], i) for i in field_ if c.vals[i] is not None)
                who = next(iter(t.rows[said[0]].values()))
                return f"{who} is not the {m.group(0).strip().lower()} by {c.name}: the table has {best[0]:,.10g} for {next(iter(t.rows[best[1]].values()))}"
    return ""


def _moved_wrong(clause: str, t: Tab, line: str) -> str:
    ms = list(_MOVE.finditer(clause))
    if not ms or len({bool(m.group("up")) for m in ms}) > 1 or _NOT.search(clause) or _MODAL.search(line) or re.search(r"(?i)\bthan\b|\bper\b|/", clause):
        return ""
    m, up = ms[0], bool(ms[0].group("up"))
    cols = spoken(clause, t) or spoken(line, t)
    over = next((c for c in t.more if c.parts[0] == "over"), None)
    said, sp = named(clause, t), spans_of_time(clause, t)
    if over and not t.when:
        if (cols or over.parts[1].words) and t.past:
            overs = [o for o in t.more if o.parts[0] == "over" and (not cols or {x.name for x in o.parts[1:]} & {c.name for c in cols})]
            if len(overs) == 1:
                over = overs[0]
            elif not overs:
                return ""
        if t.past and not said and not groups(clause, t) and cols and re.search(r"(?i)\b(?:total|overall|group|company|portfolio|we|our|all|in 20\d\d|year on year|year-on-year)\b", clause) and (v := over.of(t.every)):
            return "" if (v > 0) == up else f"in all, {over.parts[1].name} is {over.parts[1].of(t.every):,.10g} against {over.parts[2].of(t.every):,.10g}"
        if re.search(r"(?i)overspen|over budget|underspen|under budget", m.group(0)) or t.past and said and (not cols or {c.name for c in cols} & {x.name for x in over.parts[1:]}):
            for i in said:
                v = over.vals[i]
                if v is not None and v and (v > 0) != up:
                    return f"{next(iter(t.rows[i].values()))}: {over.parts[1].name} {over.parts[1].vals[i]:,.10g} against {over.parts[2].name} {over.parts[2].vals[i]:,.10g}"
            if not said and not re.search(rf"(?i)\b(?:{_NW}|\d+|lines?|items?)\b", clause[:m.start()]) and (not groups(clause, t) or re.search(r"(?i)\b(?:total|overall|in all|altogether)\b", clause)):
                v = over.of(t.every)
                if v and (v > 0) != up:
                    return f"in all, {over.parts[1].name} is {'above' if v > 0 else 'below'} {over.parts[2].name}"
        return ""
    if t.when and not cols and re.search(r"(?i)\bsizes?\b|\bnumbers?\b", clause):
        cols = [c for c in t.cols if c.adds][:1]
    if not t.when or len(cols) != 1:
        return ""
    if len(sp) == 1 and not said and len(sp[0][1]) > 1 and re.search(r"(?i)\b(?:through|across|over|during|throughout|steadily|within)\b", clause):
        v = [cols[0].vals[i] for i in sp[0][1]]
        if None in v or (v[-1] > v[0]) == up and v[-1] != v[0]:
            return ""
        return f"{cols[0].name} went from {v[0]:,.10g} to {v[-1]:,.10g}"
    if len(sp) == 1 and not said and re.fullmatch(r"\d{4}", sp[0][0]):              # a year of quarters against the year before
        year = lambda d: d.year if hasattr(d, "year") else d[0]                    # noqa: E731
        was = [i for i, d in enumerate(t.when) if year(d) == int(sp[0][0]) - 1]
        a, b = cols[0].of(was, "mean"), cols[0].of(sp[0][1], "mean")
        return f"{cols[0].name} went the other way that year" if was and a is not None and b is not None and a != b and (b > a) != up else ""
    if sp and len(sp) < 2:
        return ""
    c, last = cols[0], len(t.rows) - 1
    if re.search(r"(?i)\b(?:every|each) (?:single |consecutive |successive )?(?:year|month|quarter|period|week)\b|\bsteadily\b|\bconsistently\b|\bwithout a break\b|\bmonth after month\b|\byear after year\b", clause):
        bad = next((i for i in range(1, last + 1) if c.vals[i] is not None and c.vals[i - 1] is not None and ((c.vals[i] <= c.vals[i - 1]) if up else (c.vals[i] >= c.vals[i - 1]))), None)
        if len(said) == 2:
            bad = next((i for i in range(min(said) + 1, max(said) + 1) if None not in (c.vals[i], c.vals[i - 1]) and (c.vals[i] > c.vals[i - 1]) != up), None)
        return f"{c.name} did not in {next(iter(t.rows[bad].values()))}: {c.vals[bad - 1]:,.10g}, then {c.vals[bad]:,.10g}" if bad and len(said) in (0, 2) else ""
    how = "sum" if c.adds else "mean"
    if len(sp) >= 2:
        order = sorted({tuple(idx) for _, idx in sp})
        a, b = c.of(order[0], how), c.of(order[-1], how)
        if len(order[0]) != len(order[-1]):
            a, b = c.of(order[0], "mean"), c.of(order[-1], "mean")
        names = ("the first of them", "the last")
    elif len(said) == 2:
        a, b = c.vals[said[0]], c.vals[said[1]]
        names = tuple(next(iter(t.rows[i].values())) for i in said)
    elif len(said) == 1:
        since = re.search(r"(?i)\b(?:since|from)\b", clause)
        i, j = (said[0], last) if since and said[0] != last else (said[0] - 1, said[0])
        if i < 0:
            return ""
        a, b, names = c.vals[i], c.vals[j], (next(iter(t.rows[i].values())), next(iter(t.rows[j].values())))
    elif not said and not re.search(r"(?i)\bonly\b|\bin (?:one|two|three)\b|\b(?:one|two|three|four|five) (?:months?|quarters?|years?|times)\b", clause):
        a, b, names = c.vals[0], c.vals[last], (next(iter(t.rows[0].values())), next(iter(t.rows[last].values())))
    else:
        return ""
    if a is None or b is None or a == b or (b > a) == up:
        return ""
    return f"{c.name} went the other way: {a:,.10g} in {names[0]}, {b:,.10g} in {names[1]}"


_HOWMANY = re.compile(rf"(?i)(?<![\w,.%$€£])(?:(?P<all>all|every|each|none|no|neither)(?: of)?(?: the)?(?: (?:{_NW}|\d+))?|(?P<n>{_NW}|\d{{1,2}})(?: (?:of|out of)(?: the)?(?: our)? (?:{_NW}|\d+))?)\s+(?!%|percent|of\b|times|points?\b|days?\b|weeks?\b|months? of|hours?\b|in \w+\b|or\b|to\b|years?\b|and\b|x\b|per\b|more\b|m\b|k\b|quarters?\b)[a-z]")


def _count_wrong(clause: str, t: Tab, line: str) -> str:
    if t.part or named(clause, t) or _MODAL.search(clause) or asks(clause, t) or re.search(r"(?i)\bone of\b|\bone in\b", clause):
        return ""
    m = _HOWMANY.search(clause)
    if not m or re.search(r"(?i)\btop\s+$|\bbottom\s+$|\bfirst\s+$|\blast\s+$|\bthe (?:other|next|remaining)\s+$|\bother\s+$", clause[:m.start()]):
        return ""
    if re.search(r"(?i)\b(?:largest|biggest|highest|lowest|smallest|best|worst|top|bottom|others?|more(?! than)|remaining)\b", clause):
        return ""
    want = _NUMW.get((m.group("n") or "").lower()) or (int(m.group("n")) if m.group("n") else None)
    if want is None:
        want = 0 if re.match(r"(?i)no|neither", m.group("all")) else -1
    rest = clause[m.start():]
    noun = _tokens(rest[len(m.group(0)) - 1:])[:3]
    key = _tokens(next(iter(t.rows[0])))
    sets = [idx for _, _, idx in groups(rest, t)]
    speaks = spoken(rest, t)
    lims = limits(rest, t, speaks) or limits(rest, t, [c for c in t.cols if c.adds and re.search(r"(?i)USD|EUR|AED|SAR|GBP|[$€£]|amount|value", c.name)][:1])
    plain = [idx for _, idx, _ in lims]
    if lims and not speaks and len({tuple(i) for i in plain}) > 1:
        return ""
    over = next((c for c in t.more if c.parts[0] == "over"), None)
    if over and (o := re.search(r"(?i)\b(over|under)(?:spent|ran| budget)", rest)):
        plain.append([i for i, v in enumerate(over.vals) if v is not None and (v > 0 if o.group(1).lower() == "over" else v < 0)])
    gain = next((c for c in t.more if c.parts[0] == "less" and c.adds), None)
    if gain and (o := re.search(r"(?i)\blos(?:es?|t|ing) money|unprofitable|loss[- ]making|\bprofitable|make (?:a profit|money)", rest)):
        plain.append([i for i, v in enumerate(gain.vals) if (v > 0 if re.match(r"(?i)profitable|make", o.group(0)) else v < 0)])
    if not sets and not plain:
        return ""
    if noun and any(_alike(x, y) for c in t.cols for x in c.words for y in noun[:1]) and not any(_alike(x, noun[0]) for x in key):
        return ""                                           # "ten orders": a number of the column, not of the rows
    n = len(t.rows)
    ok = {len(x) for x in [*sets, *plain]} if len(sets) + len(plain) == 1 or not sets else set()
    if m.group("all") and len({c for c, _, _ in groups(rest, t)}) > 1:
        g = groups(rest, t)
        first = min(g, key=lambda x: (rest.lower().find(x[1].lower()) + 999) % 999)
        base = set(first[2])
        told = set.intersection(*(set(i for c, _, idx in g if c == k for i in idx) for k in {c for c, _, _ in g if c != first[0]}))
        ok_ = base <= told if want == -1 else not base & told
        return "" if ok_ else f"of the {len(base)} with {first[0]} {first[1]}, {len(base & told)} are"
    if sets:
        by: dict = {}
        for c, _, idx in groups(rest, t):
            by.setdefault(c, set()).update(idx)
        both = set.intersection(*by.values())
        ok.add(len(both))
        for p in plain:
            ok.add(len(both & set(p)))
    want = n if want == -1 else want
    if want in ok or want > n:
        return ""
    return f"the table has {', '.join(map(str, sorted(ok)))}, not {want}"


def _apart_wrong(clause: str, t: Tab) -> str:
    """ "Faisal has lost one of his deals" where no deal of Faisal's is lost."""
    g = groups(clause, t)
    if len(g) != 2 or g[0][0] == g[1][0] or named(clause, t) or asks(clause, t) or _MODAL.search(clause) or _NOT.search(clause) or \
            re.search(r"(?i)\b(?:than|and|versus|against|no|none|zero|while)\b", clause) or set(g[0][2]) & set(g[1][2]):
        return ""
    return f"no row has both {g[0][0]} {g[0][1]} and {g[1][0]} {g[1][1]}"


def _kind_wrong(clause: str, t: Tab) -> str:
    """ "Omar owns Operations" where Lina does; "the warehouse is on track" where it is delayed."""
    said = named(clause, t)
    if len(said) != 1 or asks(clause, t) or _MODAL.search(clause) or _NOT.search(clause) or re.search(r"(?i)\bhalf\b|\d\s*%", clause) or re.search(r"(?i)\b(?:than|against|versus|like|both|average)\b", clause):
        return ""
    i = said[0]
    for c, vals in t.kinds.items():
        got = [(v, idx) for col, v, idx in groups(clause, t) if col == c]
        if got and vals[i] and vals[i] not in [v for v, _ in got]:
            v = got[0][0]
            if v.lower() in ("yes", "no") and re.search(r"(?i)\bno\b", clause):
                continue
            return f"{next(iter(t.rows[i].values()))} has {c} \"{vals[i]}\", not \"{v}\""
        if (m := re.search(r"\brated ([A-D][A-Da-d]{0,2}[+-]?)(?![\w+-])", clause)) and re.search(r"(?i)rating|grade", c) and vals[i] and m.group(1) != vals[i]:
            return f"{next(iter(t.rows[i].values()))} has {c} \"{vals[i]}\", not \"{m.group(1)}\""
    return ""


_WHEN = re.compile(r"(?i)\b(?P<v>matures?|expires?|ends?|starts?|opens?|launch(?:es)?|finish(?:es)?|closes?|renews?|due|comes? due|began|started|joined|begins?)\s+(?:up\s+)?(?P<w>first|last|earliest|latest|soonest)\b")


def _date_wrong(clause: str, t: Tab) -> str:
    said, m = named(clause, t), _WHEN.search(clause)
    if not m or len(said) != 1 or _OUT.search(clause):
        return ""
    cols = {}
    for c in list(t.rows[0])[1:]:
        got = [day(r.get(c)) or (int(r[c]) if re.fullmatch(r"(?:19|20)\d\d", str(r.get(c) or "").strip()) else None) for r in t.rows]
        if all(got) and len({type(g) for g in got}) == 1:
            cols[c] = got
    v = _stem(re.sub(r"(?i)^comes? ", "", m.group("v")))
    mine = {c: g for c, g in cols.items() if any(w[:4].lower() == v[:4] for w in re.findall(r"[A-Za-z]+", c))} or cols
    late = m.group("w").lower() in ("last", "latest")
    if mine and all(g[said[0]] != (max if late else min)(g) for g in mine.values()):
        c, g = next(iter(mine.items()))
        i = g.index((max if late else min)(g))
        return f"{next(iter(t.rows[i].values()))} is the {m.group('w').lower()} by {c}"
    return ""


def _month_wrong(clause: str, t: Tab) -> str:
    """ "Eastern Steel closed in January" where the table has March."""
    said = named(clause, t)
    if t.when or len(said) != 1 or _NOT.search(clause) or _MODAL.search(clause) or re.search(r"(?i)\b(?:before|after|until|since|by|between|from)\b", clause):
        return ""
    row, verb = t.rows[said[0]], {w[:4] for w in re.findall(r"[a-z]{4,}", clause.lower())}
    dates = {c: d for c, v in list(row.items())[1:] if (d := day(v))}
    if len(dates) > 1:
        dates = {c: d for c, d in dates.items() if any(w[:4].lower() in verb for w in re.findall(r"[A-Za-z]{3,}", c))}
    for m in re.finditer(rf"(?i)\b(?:in|on|due|(\d{{1,2}}))\s+({MONTH})\b(?:\s+((?:19|20)\d\d))?", clause):
        mon = _MON.index(next(x for x in _MON if x.startswith(m.group(2).lower()[:3]))) + 1
        if len(dates) == 1 and not any(d.month == mon and (not m.group(3) or d.year == int(m.group(3))) for d in dates.values()):
            c, d = next(iter(dates.items()))
            return f"{next(iter(row.values()))} has {c} {row[c]}"
    return ""


def _small_wrong(clause: str, t: Tab) -> str:
    """ "People lost two employees" where none left: a small number said of one row and one of its columns."""
    said = named(clause, t)
    if len(said) != 1 or groups(clause, t) or _NOT.search(clause) or _MODAL.search(clause) or re.search(r"(?i)\b(?:than|first|top|between|average|one of|every|each|per)\b", clause):
        return ""
    label = " ".join(str(t.rows[said[0]].get(c) or "") for c in list(t.rows[0])[:2])
    for m in re.finditer(rf"(?i)(?<![\w.,-])({_NW}|\d)\s+(?<!in ten )(?<!both )(?!%|of\b|times\b|in\b|weeks?\b|years?\b|points?\b|out\b|or\b|to\b|m\b|k\b)((?:[a-z][\w-]*\s*){{1,3}})", clause):
        x = float(_NUMW.get(m.group(1).lower()) or m.group(1))
        cols = spoken(m.group(2), t)
        if not cols or m.group(1).lower() == "both" or re.search(r"(?i)\bin\s+$", clause[:m.start()]) or m.group(1) in label or m.group(1).lower() == "one":
            continue
        cols = {c.name: c for c in [*cols, *spoken(clause, t)]}.values()
        i = said[0]
        vals = [c.vals[i] for c in cols if c.vals[i] is not None]
        if t.when and i:
            vals += [abs(c.vals[i] - c.vals[i - 1]) for c in cols if c.vals[i] is not None and c.vals[i - 1] is not None]
        vals += [c.vals[i] for c in t.more if c.vals[i] is not None and c.parts and {p.name for p in c.parts[1:]} & {c.name for c in cols}]
        if vals and not any(abs(v - x) <= 0.5 for v in vals):
            return f"{next(iter(t.rows[i].values()))} has {', '.join(f'{c.name} {c.vals[i]:,.10g}' for c in cols if c.vals[i] is not None)}"
    return ""


def _column_wrong(clause: str, t: Tab) -> str:
    """ "Science is the strongest subject", of columns that are of one kind."""
    m = _SUP.search(clause)
    if not m or named(clause, t) or groups(clause, t) or _OUT.search(clause) or m.group("nth"):
        return ""
    like = [c for c in t.cols if c.scale == 1 and c.of(t.every, "mean") and not re.search(r"(?i)USD|EUR|AED|SAR|GBP|[$€£]", c.name)]
    subj = [c for c in spoken(clause[:m.start()], t) if c in like]
    if len(subj) != 1 or spoken(clause[m.end():], t) or not re.search(r"(?i)\b(?:is|was|are|remains?)\s+(?:the|our|by far the)\s*$", clause[:m.start()]):
        return ""
    means = {c.name: c.of(t.every, "mean") for c in like if c.pct == subj[0].pct and 1 / 3 < c.of(t.every, "mean") / subj[0].of(t.every, "mean") < 3}
    if len(means) < 3:
        return ""
    best = (max if m.group("hi") else min)(means, key=means.get)
    return "" if best == subj[0].name else f"{best} is, at {means[best]:,.3g} on average against {means[subj[0].name]:,.3g}"


_FRAC = [(r"(?:a |one )?half|50/50", 50, 5), (r"two[- ]thirds", 66.7, 5), (r"(?:a|one)[- ]third", 33.3, 4.5), (r"three[- ]quarters", 75, 5), (r"(?:a|one)[- ]quarter", 25, 4), (r"(?:a|one)[- ]fifth", 20, 3.5),
         (r"(?:a|one)[- ]tenth", 10, 2.5), (r"two[- ]fifths", 40, 4), (r"three[- ]fifths", 60, 4), (r"four[- ]fifths", 80, 4)]
_FRACS = re.compile(rf"(?i)\b(?P<how>nearly |almost |just under |just over |over |more than |about |around |roughly |less than |fewer than |under |some )?(?:(?P<f>{'|'.join(p for p, _, _ in _FRAC)})\b(?! (?:year|of 20|a year))|(?P<a>{_NW}) (?:in|out of(?: every)?) (?P<b>{_NW}|\d+)\b)")
_BULK = re.compile(r"(?i)\b(?:most of|the majority of|the bulk of|the lion's share of)\b(?! the (?:time|way|work))")
_TIMES = re.compile(rf"(?i)\b(?P<how>nearly |almost |more than |over |about |around |roughly |less than |just under )?(?P<n>twice|doubled?|tripled?|trebled|halved|three times|four times|five times|six times|seven times|eight times|ten times|\d+(?:\.\d+)? times)\b")


def _loose(clause: str, t: Tab, near: list[int], line: str) -> str:
    """ "Half of all patients", "seven in ten", "twice as many as Malqa": worked out like any figure, with the room such words have."""
    if asks(clause, t) or _MODAL.search(clause):
        return ""
    for m in _FRACS.finditer(clause):
        if m.group("f"):
            x, room = next((v, r) for p, v, r in _FRAC if re.fullmatch(f"(?i){p}", m.group("f")))
        else:
            b = _NUMW.get(m.group("b").lower()) or int(m.group("b"))
            x, room = _NUMW[m.group("a").lower()] / b * 100, 4.5
        if re.match(r"(?i)\W*(?:first|second)?\s*(?:of the year|year)", clause[m.end():]) or re.search(r"(?i)\b(?:first|second|last|the|this|each|other|better|per)\s+$", clause[:m.start()]) and not re.match(r"\s*of\b", clause[m.end():]):
            continue
        how = (m.group("how") or "").strip().lower()
        lo, hi = (x - 25, x + 0.4) if how in ("less than", "fewer than", "under") else (x - room - 2, x + 0.4) if how in ("nearly", "almost", "just under") else \
            (x - 0.4, x + 25) if how in ("over", "more than") else (x - 0.4, x + room + 2) if how == "just over" else (x - room, x + room)
        whole_ = len(spoken(clause, t)) < 2 and re.match(r"(?i)\s*of (?:the |our |all |total|its |every|each)", clause[m.end():]) and not re.match(r"(?i)\s*of (?:its|their) (?:budget|target|plan|customers|price)", clause[m.end():])
        speaks_ = spoken(clause, t)
        got = [(v, k, c) for v, u, k, c in values(clause, t, near, line) if u == "%" and k in (("share", "count") if whole_ and speaks_ and not speaks_[0].pct else ("share", "count", "cell", "mean", "sum", "change", "change-", "gap"))]
        got = [(abs(v), k, c) for v, k, c in got]
        cols = {c.name for c in spoken(clause, t)}
        fit = [1 for v, k, c in got if lo <= v <= hi and not (len(c) == 2 and whole_) and (not cols or c & cols or not c and not (named(clause, t) and speaks_))]
        if got and not fit:
            return f"{m.group(0).strip()}: nothing in the table comes to that"
    if (m := _BULK.search(clause)) and (said_ := named(clause, t) or [i for _, _, idx in groups(clause, t) for i in idx]):
        for c in spoken(clause[m.end():], t):
            tot = c.of(t.every) if c.adds else None
            if tot and c.of(said_) is not None and c.of(said_) / tot < 0.5:
                return f"{m.group(0)}: it is {c.of(said_) / tot:.0%}"
    for m in _TIMES.finditer(clause):
        w = m.group("n").lower()
        if re.search(r"(?i)\b(?:above|below|least|most|at|to|from|of|limit)\s+$", clause[:m.start("n")]) or re.match(r"\s+(?:cover|ebitda|earnings|revenue)", clause[m.end():], re.I):
            continue
        x = 2 if w in ("twice", "double", "doubled") else 3 if w in ("triple", "tripled", "trebled") else 0.5 if w == "halved" else _NUMW.get(w.split()[0]) or float(w.split()[0])
        how = (m.group("how") or "").strip().lower()
        lo, hi = (x * 0.85, x * 1.005) if how in ("nearly", "almost", "less than", "just under") else (x * 0.995, x * 1.35) if how in ("more than", "over") else (x * 0.9, x * 1.12)
        got = [(v, c) for v, u, k, c in values(clause, t, near, line) if u == "x"]
        cols = {c.name for c in spoken(clause, t)}
        if got and (named(clause, t) or cols) and not any(lo <= v <= hi and (not cols or not c or c & cols) for v, c in got):
            return f"{m.group(0).strip()}: nothing in the table comes to that"
    return ""


def _bound_wrong(clause: str, t: Tab) -> str:
    """ "Finance and People score above 75", "revenue passed 350 in 2025": every row named is on that side."""
    said = named(clause, t)
    speaks = spoken(clause, t)
    if (m := re.search(r"(?i)\bnever (?:\w+ )?(below|under|above|over)\s", clause)) and not said and len(speaks) == 1:
        low = m.group(1).lower() in ("below", "under")
        for c, idx, _ in limits(clause, t, speaks):
            if c is speaks[0] and idx:
                i = idx[0]
                return f"{next(iter(t.rows[i].values()))} has {c.name} {c.vals[i]:,.10g}" if low or idx else ""
        return ""
    if not said or asks(clause, t) or _MODAL.search(clause) or _NOT.search(clause):
        return ""
    if len(speaks) != 1 or re.search(r"(?i)\bper\b|combined|together|total|average", clause):
        return ""
    for c, idx, m in limits(clause, t, speaks):
        if c is speaks[0] and not set(said) & set(idx) and all(c.vals[i] is not None for i in said):
            tail = clause[m.end():m.end() + 12]
            if re.match(r"(?i)\s*(?:points?|%? (?:more|less|higher|lower|above|below))", tail):
                continue
            return f"{next(iter(t.rows[said[0]].values()))} has {c.name} {c.vals[said[0]]:,.10g}"
    return ""


_MORE = re.compile(r"(?i)\b(?:(?P<up>more|higher|larger|bigger|greater|longer|better|stronger|above|ahead of|beats?|exceeds?|outsells?|outperforms?|outscored?|overt\w+)|(?P<down>less|lower|fewer|smaller|shorter|worse|weaker|below|behind|cheaper|trails?|lags?|undersells?))\b")
_ANY = re.compile(r"(?i)\bthan (?:any|all|every)(?:one)?\b(?: (?:of the )?other\w*)?")


def _compared_wrong(clause: str, t: Tab) -> str:
    """ "South sells more units than West": both are rows, and one column is meant."""
    ms = list(_MORE.finditer(clause))
    if len(ms) != 1 or _NOT.search(clause.replace("more than", "")) or _MODAL.search(clause) or re.search(r"(?i)\bper\b|combined|together|\bbut\b|average", clause):
        return ""
    m = ms[0]
    than = re.search(r"(?i)\bthan\b", clause[m.end():])
    a = named(clause[:m.start()], t)
    if len(a) != 1:
        return ""
    if not than and m.group(0).lower() in ("more", "higher", "larger", "bigger", "greater", "longer", "better", "less", "lower", "fewer", "smaller", "shorter", "worse", "stronger", "weaker", "cheaper"):
        return ""
    if re.match(rf"(?i)\s*than (?:{_NW}|twice|half|\d)", clause[m.end():]):
        return ""
    cols = spoken(clause, t)
    if len(cols) > 1:
        cols = [c for c in cols if not re.search(r"(?i)^(?:played|matches|games|number of rows|number)$", c.name)] or cols
    if m.group(0).lower() == "cheaper":
        cols = [c for c in t.cols if re.search(r"(?i)price|rent|fee|premium|cost", c.name)][:1]
    if not cols and than and not _ANY.search(clause) and len(b := [j for j in named(clause[m.end():], t) if j != a[0]]) == 1 and t.cols and \
            not any(c.vals[a[0]] is not None and c.vals[b[0]] is not None and (c.vals[a[0]] > c.vals[b[0]]) == bool(m.group("up")) for c in [*t.cols, *(x for x in t.more if x.parts[0] != "ratio")]):
        return "no column of the table shows that"
    if len(cols) != 1 and not (cols := [c for c in cols if c in spoken(clause[m.end():], t)])[:1] or len(cols) != 1:
        return ""
    c, up, i = cols[0], bool(m.group("up")), a[0]
    if m.group(0).lower() in ("better", "worse", "stronger", "weaker", "ahead of", "behind") and _LOW_IS_GOOD.search(c.name) or c.vals[i] is None:
        return ""
    if _ANY.search(clause):
        bad = next((j for j, v in enumerate(c.vals) if j != i and v is not None and (v >= c.vals[i] if up else v <= c.vals[i])), None)
        return f"{next(iter(t.rows[bad].values()))} has {c.name} {c.vals[bad]:,.10g}" if bad is not None else ""
    b = [j for j in named(clause[m.end():], t) if j != i]
    if len(b) != 1 or c.vals[b[0]] is None or (c.vals[i] > c.vals[b[0]]) == up and c.vals[i] != c.vals[b[0]]:
        return ""
    if re.search(rf"\d|(?i:{_NW}|half|twice)", clause[max(0, m.start() - 12):m.start()]) and c.vals[i] != c.vals[b[0]] and False:
        return ""
    return f"{c.name}: {next(iter(t.rows[i].values()))} {c.vals[i]:,.10g}, {next(iter(t.rows[b[0]].values()))} {c.vals[b[0]]:,.10g}"


_AGAINST = re.compile(r"(?i)\b(?:(?P<up>exceed(?:s|ed)?|outweigh\w*|outpaced?|outnumber\w*|surpass\w*|(?:more|higher|greater|larger|bigger|above)\b(?=.{0,40}\bthan\b))|(?P<down>(?:less|lower|fewer|smaller)\b(?=.{0,40}\bthan\b)))\b")


def _two_columns_wrong(clause: str, t: Tab) -> str:
    """ "Claims paid exceeded premiums", "Stonegate scored more goals than they conceded": one column against another."""
    m = _AGAINST.search(clause)
    if not m or _NOT.search(clause.replace("more than", "")) or _MODAL.search(clause):
        return ""
    cut = m.end() if not (x := re.search(r"(?i)\bthan\b", clause[m.end():])) else m.end() + x.start()
    a, b = [c for c in spoken(clause[:cut], t)], [c for c in spoken(clause[cut:], t)]
    a = [c for c in a if not any(c is x for x in b)]
    pairs = [(x, y) for x in a for y in b if x.scale == y.scale and x.pct == y.pct and x.adds == y.adds and re.findall(r"USD|EUR|AED|SAR|GBP|[$€£]", x.name) == re.findall(r"USD|EUR|AED|SAR|GBP|[$€£]", y.name)]
    if len(pairs) != 1 or re.search(r"\d", clause[m.start():cut + 12]):
        return ""
    (x, y), up = pairs[0], bool(m.group("up"))
    side = [i for i in t.every if None not in (x.vals[i], y.vals[i]) and x.vals[i] != y.vals[i] and (x.vals[i] > y.vals[i]) == up]
    said = named(clause, t)
    if said:
        bad = next((i for i in said if i not in side), None)
        return f"{next(iter(t.rows[bad].values()))} has {x.name} {x.vals[bad]:,.10g} and {y.name} {y.vals[bad]:,.10g}" if bad is not None else ""
    n = _HOWMANY.search(clause)
    if n and n.group("n") and not groups(clause, t):
        want = _NUMW.get(n.group("n").lower()) or int(n.group("n"))
        return "" if want == len(side) or t.of_groups else f"the table has {len(side)}, not {want}"
    if groups(clause, t) or n or not x.adds:
        return ""
    p, q = x.of(t.every), y.of(t.every)
    return "" if p is None or q is None or (p > q) == up else f"in all, {x.name} is {p:,.10g} and {y.name} {q:,.10g}"


_PLACE = re.compile(r"(?i)\b(?:is|are|was|were|ranks?|ranked|comes?|came|finish(?:es|ed)?|sits?|stands?)\s+(?P<n>first|second|third|fourth|fifth|sixth|seventh|eighth|last|bottom)\b(?=\s*(?:$|in the (?:table|list|league|ranking)|overall|on (?!list)|by |for |of (?:the )?(?:all|"  + _NW + r")\b))")


def _place_wrong(clause: str, t: Tab) -> str:
    m, said = _PLACE.search(clause), named(clause, t)
    if not m or len(said) != 1 or _NOT.search(clause):
        return ""
    cols = spoken(clause[m.end():], t) or [c for c in t.cols if re.search(r"(?i)\bpoints\b|\bscore\b|rating|^rank", c.name)][:1]
    if len(cols) != 1 or cols[0].vals[said[0]] is None:
        return ""
    c, n = cols[0], ["first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth"].index(w) + 1 if (w := m.group("n").lower()) not in ("last", "bottom") else -1
    v, known = c.vals[said[0]], [x for x in c.vals if x is not None]
    for up in (True, False) if _LOW_IS_GOOD.search(c.name) or c.name.lower().startswith("rank") else (True,):
        above, same = sum(x > v if up else x < v for x in known), known.count(v)
        if n == -1 and above + same == len(known) or above < n <= above + same:
            return ""
    return f"{next(iter(t.rows[said[0]].values()))} is number {sum(x > v for x in known) + 1} of {len(known)} by {c.name}"


def speaks_of(text: str, t: Tab) -> int:
    """2 when a line names rows of this table, 1 when only a group or a column of it, 0 when nothing."""
    return 2 if named(text, t) else 1 if groups(text, t) or spans_of_time(text, t) or spoken(text, t) else 0


# ---- what no table can say by itself: a decision, an event, a cause
_EVENT = re.compile(r"(?i)\b(?:has|have|had|was|were|been|is|are)\s+(?:already |now |just |recently |formally |also |\w+ly )?(?:been )?(?P<v>notif|declar|inform|approv|decid|confirm|voted|announc|frozen|dismiss|promot|relegat|appoint|"
                    r"award|audit|hired|fired|acquir|terminat|discontinu|mandat|endors|authori[sz]|reject|request|ratif|pledg|blam|warn|complain|instruct|guarante|certif|resign|suspend|recall|sued|licen[sc])\w*")
_DECIDED = re.compile(r"(?i)\b(?:board|management|leadership|committee|regulator|procurement|shareholders|investors|council|ministry|government|chef|coach|cfo|ceo|auditors?)\s+(?:has |have )?(?:already )?"
                      r"(?P<v>approv|decid|agreed|confirm|voted|reject|announc|sign|want|insist|request|froz)\w*")
_HAS_DONE = re.compile(r"(?i)\b(?:has|have)\s+(?:already |now |just |recently |formally |also |not |\w+ly )?(?:been )?(?P<v>\w{2,}(?:ed|wn|en)|given|told|sold|set|begun|made|put|left|sent|bought|built|cut|hit|met|led|won|lost)\b")
_DATA_VERB = re.compile(r"(?i)^(?:grown|risen|fallen|been|increas|decreas|dropp|improv|gain|lost|won|earn|sold|made|held|stay|remain|exceed|pass|reach|doubl|halv|tripl|climb|declin|slipp|widen|narrow|outperform|"
                        r"overspen|deliver|generat|contribut|add|cost|show|prov|led|topp|recover|accelerat|slow|averag|account|beaten|miss|met|hit|taken|shrunk|turn|record|book|post|return|absorb|clos|expand|"
                        r"serv|treat|handl|process|complet|finish|start|open|spent|us|us|produc|sign|collect|open|achiev|mov|chang|need|want|limit|unus|scor|rank|rated|rat|serv|trail|surg|jump|ahead|behind|even)")
_CAUSE = re.compile(r"(?i)\b(?:because of|because|due to|driven by|thanks to|caused by|c[oa]mes? from|stems? from|as a result of|on the back of|owing to|explained by|attributable to|triggered by|"
                    r"following (?:the|a|an)|after (?:the|a|an)(?= (?:new|recent|launch|campaign|price|move|change|introduction|opening|closure|strike)))\s+(?P<c>[^.;:,]{4,70})")


def unheard(text: str, known: str, tabs: list = ()) -> str:
    """An event or a cause that neither the table nor the request speaks of. `known`: their words, in lower case."""
    if asks(text) and all(asks(text, t) for t in tabs):
        return ""
    heard = lambda w: bool(re.search(rf"\b{re.escape(w)}", known))                           # noqa: E731
    for pat in (_EVENT, _DECIDED, _HAS_DONE):
        for m in pat.finditer(text):
            if pat is _HAS_DONE and _DATA_VERB.match(m.group("v")):
                continue
            if pat is _DECIDED and m.group(0).lower().endswith("s") and heard(m.group(0).split()[0].lower()[:6]):
                continue                                    # "the committee decides", in a deck the user makes for it
            if not heard(m.group("v").lower()[:5]):
                return f"\"{m.group(0)}\": neither the table nor the request speaks of it"
    m = _CAUSE.search(text)
    if m and not re.search(r"\d", m.group("c")):
        words = [w for w in _tokens(m.group("c")) if len(w) >= 4 and w not in ("than", "that", "this", "them", "they", "their", "more", "less", "most", "both", "have", "been", "were", "each", "other", "high", "higher", "lower", "fewer", "large",
                                                                              "larger", "strong", "stronger", "single", "only", "just", "also", "same", "after", "before", "when", "which", "where")]
        if words and not any(heard(w[:max(5, len(w) - 3)]) for w in words):
            return f"\"{m.group(0).strip()}\": a cause that neither the table nor the request gives"
    return ""


def wrong(text: str, t: Tab, near: list[int] = ()) -> str:
    if asks(text, t):
        return ""
    for a, b in clauses(text):
        cl = text[a:b]
        said, grp = named(cl, t), groups(cl, t)
        why = _two_columns_wrong(cl, t) or _compared_wrong(cl, t) or _place_wrong(cl, t) or _top_wrong(cl, t, said or (named(text, t) if len(named(text, t)) == 1 and not grp else []), grp, text) or _moved_wrong(cl, t, text) or _count_wrong(cl, t, text) or \
            _kind_wrong(cl, t) or _apart_wrong(cl, t) or _date_wrong(cl, t) or _month_wrong(cl, t) or _small_wrong(cl, t) or _column_wrong(cl, t) or _loose(cl, t, list(near), text) or _bound_wrong(cl, t)
        if why:
            return why
    return ""


def bears(text: str, at: int, close, unit: str, t: Tab, near: list[int]) -> bool:
    """Does the figure at `at` follow from the table, read with the words around it? close(x) says whether x is the figure as written."""
    span = next(((a, b) for a, b in clauses(text) if a <= at < b), (0, len(text)))
    own = text[span[0]:span[1]]
    has = lambda x: bool(named(x, t) or groups(x, t) or spans_of_time(x, t))                 # noqa: E731
    for part in dict.fromkeys((own, text) if has(own) or not has(text) else (text,)):
        local = part is not text
        cols = {c.name for c in spoken(part, t)} or {c.name for c in spoken(text, t)}
        if cols and re.search(r"(?i)\bprofit\b|\bmargins?\b|contribution", part):
            cols |= {x.name for c in t.more if c.parts[0] == "less" for x in c.parts[1:]}
        if cols and (b := [c for c in t.more if c.parts[0] == "over" and {c.parts[1].name, c.parts[2].name} & cols]) and re.search(r"(?i)\b(?:from|last year|prior|previous|on year|against|versus|vs|budget|plan|target|over|under)\b", part):
            cols |= {x.name for c in b for x in c.parts[1:]}
        off = at - (span[0] if local else 0)
        before, after = part[max(0, off - 50):off], part[off:off + 30]
        rate = (n := _rate_named(before)) and (unit == "%" or n is _NAMED[0]) and not re.search(r"\d", before[n[0].search(before).end():])
        mean = bool(_MEAN.search(re.split(r"\d", before)[-1])) or bool(re.search(r"(?i)^\S+\s*(?:\w+\s+){0,2}(?:on average|average)", after))
        total = bool(re.search(r"(?i)\btotal\w*\s+(?:\w+\s+){0,3}$", before))
        move = None if re.search(r"(?i)\b(?:to|from|at|of)\s+(?:about |USD |EUR |AED |SAR |GBP |[$€£]\s?)?\W*$", before) else _MOVE.search(before[-22:])
        for v, u, kind, c in values(part, t, near, text):
            if u == "x" and not re.match(r"\S*\s*(?:x\b|times\b)|\S*x\b", after) or u == "x" and unit or unit == "%" and u != "%" or unit != "%" and u == "%" and kind not in ("cell", "mean", "change", "gap"):
                continue
            if not close(v) or cols and c and not c & cols and not (rate and len(c) == 2):
                continue
            if kind == "count" and unit == "%" and cols and (named(part, t) or not groups(part, t)):
                continue
            if rate and kind != "times" and not (len(c) == 2 or any(re.search(r"(?i)margin|leverage|rate|ratio", x) for x in c)):
                continue
            if mean and kind not in ("mean", "count") and not any("verage" in x for x in c):
                continue
            if total and kind not in ("sum", "count"):
                continue
            if move and (unit == "%" and (kind == "share" or kind == "change-" and t.when) or kind in ("change", "points") and (v > 0) != bool(move.group("up"))) and not re.search(r"(?i)\bthan\b", part):
                continue
            return True
    return False
