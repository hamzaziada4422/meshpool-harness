"""P14: what a clause says of a chart, and what the chart answers.

read(chart, clause, figure) -> the values the chart gives for what the figure is said to be, or None when the figure is not
said of the chart. A figure is one of:

  level      "South earns $370M", "output reached 341 tonnes"          the bar's value
  share      "Paper is 44% of the waste" (a chart of tonnes)           the bar's part of the total
  total      "the four regions earn $1,330M"                           the sum of the row
  change     "revenue grew 58% between 2021 and 2024"                  from one period (or series, or bar) to the other
  delta      "$160M more than the South", "fell by 140", "19 points"   the difference of the two
  multiple   "3.5x as much as hotels"                                  one over the other

The two ends are those the clause names. Named one end, the other may be any; a change over time needs a chart with periods.

Whose figure is it? The subject of the clause says: "Discounts reach 65% of customers in the North" is about discounts,
"Diesel prices rose 12%" about prices, "North has 1,240 staff" counts staff. Such a line is context, not a quote."""
from __future__ import annotations

import re

from . import chart_words as CW
from . import title_verb as TV

NUMBER = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())} | {"both": 2}
_UP = r"(?:grew|grow(?:s|n|ing)?|rose|risen|ris(?:es?|ing)|increas(?:e[sd]?|ing)|climb(?:s|ed)?|jump(?:s|ed)?|gain(?:s|ed)?|added|adds?|surge[sd]?|soar(?:s|ed)|hired|recruited|expand(?:s|ed)|improve[sd]?|widen(?:s|ed)|(?<!make )(?<!makes )(?<!made )(?<!add )(?<!adds )up)"
_DOWN = (r"(?:fell|fallen|falls?|drop(?:s|ped)?|declin(?:e[sd]?|ing)|decreas(?:e[sd]?|ing)|shr(?:ank|unk|inks)|cuts?|lost|loses?|slip(?:s|ped)|dip(?:s|ped)|s(?:ank|inks)|narrow(?:s|ed)|reduce[sd]|repaid|paid (?:off|down)|"
         r"slid(?:es)?|plunge[sd]|tumble[sd]|slump(?:s|ed)|ease[sd]|down)")
_CHANGED = re.compile(rf"(?i)\b(?:{_UP}|{_DOWN}|changed|moved|swung)\b((?:\s+\w+){{0,3}})\s*$")
_FLOW = {"hired", "recruited", "repaid"}                       # what came in or went out, on a chart of what there is
_BY = re.compile(rf"(?i)\b(?:{_UP}|{_DOWN}|changed|moved|(?:slow|fast|quick|cheap|dear|high|low|long|short|small|large)e?r|bigger|better|worse)\b.*\bby\s+(?:\w+\s+)?$")
_AR_BY = re.compile(r"(?:ارتفع|زاد|نما|نمت|انخفض|تراجع|هبط|قفز|تقلص)\w*\b.*(?:بنسبة|بمقدار|بنحو)\s+$|\b(?:ارتفع|زاد|نما|نمت|انخفض|تراجع|هبط)\w*(?:\s+\w+){0,4}\s+$")
_AR_TO = re.compile(r"(?:إلى|الى|بلغ\w*|وصل\w*)(?:\s+\w+){0,3}\s+$")
_MORE = re.compile(r"(?i)^\s*(?:(?:an?|per|each|every)\s+\w+\s+)?(?:(?!of\b|in\b|a\b|an\b|the\b|to\b|and\b|from\b|per\b|at\b|for\b|on\b|by\b)[a-z-]+\s+){0,2}?"
                   r"(?:more|less|fewer|higher|lower|bigger|smaller|larger|longer|shorter|faster|slower|cheaper|dearer|better|worse|ahead|behind|above|below|"
                   r"sooner|earlier|later|quicker|growth|increase|rise|jump|gain|decline|decrease|drop|fall|cut|improvement|uplift|saving|short)\b|"
                   r"^\s*(?:over|under)\b(?=\s*(?:[,.;)]|$)|\s+(?:(?:the|its|their|our|a)\s+)?(?:[$€£]|\d|(?:" + "|".join(sorted(CW.PLAN)) + r"|what|last year|previous|prior)\b))")
# one series against the other: "than planned", "missed the target by", "the brewery saved"
_APART = re.compile(r"(?i)\b(?:saved|saves?|over(?:spent|spends?|ran|runs?|shot|shoots?)|under(?:spent|shot|ran)|exceed(?:s|ed)?|miss(?:es|ed)?|beats?|beaten|short of|ahead of|behind (?:plan|target|budget|schedule))\b[^$€£\d]*[$€£]?$")
_AGAINST = re.compile(r"(?i)\b(?:than|ahead|behind|versus|vs|against|compared|above|below|over|under|short|within|miss(?:es|ed)?|beats?|to|up|down)\b")
_THAN = re.compile(r"(?i)\b(?:than|ahead|behind|versus|vs|against|compared|above|below|over|under)\b|(?:من|مقارنة)")
_GAP = re.compile(r"(?i)\b(?:gap|difference|margin)\s+between\b.*\b(?:is|was|of)\s+$|" r"\b(?:gap|difference|lead|margin|advantage|rise|increase|gain|drop|fall|decline|cut|growth)\s+(?:of|is|was)\s+(?:\w+\s+)?$")
_POINTS = re.compile(r"(?i)^\s*(?:percentage[ -])?(?:points?|pts?)\b|^\s*(?:نقطة|نقاط)")
_TIMES = re.compile(r"(?i)^\s*(?:times|x)\s+(?:as|the|more|what|that|its|higher|larger|bigger|faster|longer)\b")
_YEARLY = re.compile(r"(?i)\b(?:CAGR|p\.?a\.?|a year|per year|each year|every year|yearly|annually|annual|on average)\b|سنويا")
_SPAN = re.compile(r"(?i)\b(?:in|over|within|for|after|across)\s+(?:the\s+)?(?:last\s+|past\s+)?(\d+|" + "|".join(NUMBER) + r")\s+(?:years|quarters|months|weeks|days)\b")
_LAST = re.compile(r"(?i)\b(?:last|latest|this|past|final)\s+(?:year|quarter|month|week|period)\b")
_SINCE = re.compile(r"(?i)\b(?:since|from|(?:above|below|up on|down on|than|over|under)(?:\s+(?:in|its|the|their|our))*|compared with|compared to|against|versus|vs)\s+(?:\w+\s+)?$")
_ALL = re.compile(r"(?i)\b(?:total\w*|overall|altogether|combined|in all|sum|adds? up|the (?:whole|entire|full)|comes? to|came to)\b|(?:إجمالي|مجموع)")
_MOST = re.compile(r"(?i)\b(?:largest|biggest|highest|greatest|top|main|most|costliest|smallest|lowest|least|cheapest|longest|shortest)\b")
_OF = re.compile(r"(?i)^\s*of\b|^\s*من\b")
_ARTICLE = re.compile(r"(?i)\b(?:a|an|the|its|our|their|this|new)\s*$")
_PREP = set("in of at for from on to between by with without within across into over under during after before since against than as near beside per inside outside في من على عن مع إلى خلال منذ بين".split())
_SMALL = _PREP | set("""the a an our its their his her my your this that these those and or but nor so it they we you i us them he she who which there now
then today still again also even only just already alone always never not no yes too very much many more less most least all both each every some any
about around nearly almost roughly some up out off down back far well once twice half other another first second third fourth fifth last next late early new
old whole total average main own same such if when while where how what year years month months week weeks day days quarter time period average mean
said say says that's here one two three four five six seven eight nine ten eleven twelve front rank place lead top bottom ahead behind largest biggest
together combined jointly alike highest smallest lowest best worst third quarter strongest weakest value figure figures number numbers base count level levels tally amount barely hardly share part end start beginning middle rate""".split())
# the thing a bar stands for, said again: "the Harbour shop", "Oslo visitors", "the night shift"
_SELF = set("""shop shops store stores site sites plant plants region regions area areas team teams branch branches office depot depots market markets
use usage segment segments unit units division divisions shift shifts group groups class classes country countries city cities town towns line lines route routes
customers visitors people homes households families department departments ward wards product products company companies field fields list world league
firm firms category categories source sources type types channel channels business businesses state states district districts farm farms school schools""".split())
_NEUTRAL_OBJECT = _SELF | set("table chart way pack field scale list world worth simply still somewhere place off".split())
_ELSE = set("""lose lost loses save saves saved owe owes owed invest invests invested raise raises raised pay pays paid receive receives received need needs
needed require requires required want wants wanted hire hires hired employ employs employed open opens opened close closes closed build builds built buy buys bought ask
asks asked request requests win wins won sign signs signed donate donates donated burn burns burned plan plans planned house houses weigh weighs weighed""".split())
_OUTLAY = {"cost", "costs", "spend", "spends", "spent"}
PRICES = set("pay price prices wage wages salary salaries cost costs rent rents fee fees fare fares margin margins tax taxes profit profits revenue debt".split())
_OUTLAYS = {"cost", "costs", "spend", "spending", "budget", "capex", "expense", "expenses", "price", "outlay"}
_VERBISH = set("""outsell outsells outsold outnumber outperform outpace outearn grew fell rose won lost made drove led took gave held paid spent sold build built brought came went cut hit beat split set kept left met drew sank
shrank swung stood began became saw found got ran is are was were has have had will would can could may might must should does did do score scores scored
emit emits emitted stand stands missed missing beat beats overspent overran overshot undershot exceeded repaid paid hired""".split())

_SOME = re.compile(r"(?i)\b(?:(?:top|largest|biggest|first|last|smallest|other|remaining|next)\s+(\w+)|(\w+)\s+(?:largest|biggest|smallest)|(\w+)\s+of\s+(?:the|its|our)\s+\w+)\b")


def _toks(t: str) -> list[str]:
    return re.findall(r"[^\W\d_][\w-]*|\d[\w.,]*", t.lower())


def _verb(ws: list[str], i: int) -> bool:
    """Is word i the clause's verb? A word that is also a noun ("costs", "orders") is one only when no verb follows it."""
    from .validate_pptx import _VERBS, _VERBS_FINITE
    w = ws[i]

    def known(q: str) -> bool:
        forms = TV._forms(q) | ({q[:-2], q[:-1], q[:-3]} if q.endswith("ed") and len(q) > 4 else set())
        return q in _VERBISH or q in CW.HOLDS or q in TV.IRREGULAR or bool(forms & (_VERBS | _VERBS_FINITE | TV.MORE | TV.NOUNISH)) or q.endswith("ed") and len(q) > 4
    if w in _SMALL or not known(w):
        return False
    if w in _VERBISH:
        return True
    nxt = next((q for q in ws[i + 1:] if q not in ("now", "still", "also", "already", "then", "alone", "only", "just", "often")), "")
    return not (nxt and nxt not in _SMALL and known(nxt) and not nxt[0].isdigit())


class Clause:
    """One clause, read once: its subject, its verb, the words between the verb and each figure."""

    def __init__(self, text: str, stem, topic: set, bars: set, series: set, cats: int):
        self.text, self.arabic = text, bool(re.search(r"[\u0600-\u06ff]", text))
        self.stem, self.topic, self.bars, self.series = stem, topic, bars, series
        first = re.search(r"(?<![\w])[$€£]?\d", re.sub(r"\b(?:19|20)\d\d\b", lambda m: "y" * len(m.group(0)), text))
        ws = [w for w in _toks(text[:first.start()] if first else text)]
        while ws and (ws[0] in _PREP or ws[0].startswith("yyyy")):   # "In 2024 output reached": the opening is not the subject
            own = len(ws) > 3 and ws[1] in ("its", "the", "our", "their") and ws[0] in _PREP and stem(ws[2]) not in bars | series | topic      # "at its peak the backlog"
            ws = ws[3:] if own else ws[2:] if ws[0] in _PREP else ws[1:]
        self.verb_at = next((i for i in range(len(ws)) if (i and _verb(ws, i) or not i and ws[0] in _VERBISH) and not (ws[i] == "may" and "may" in bars)), None)
        self.words = ws
        self.verb = ws[self.verb_at] if self.verb_at is not None else ""
        subj = ws[:self.verb_at] if self.verb_at is not None else []
        cut = next((i for i, w in enumerate(subj) if w in _PREP and i), len(subj))
        self.main, self.tail = [w for w in subj[:cut] if w != "s"], subj[cut:]
        said = topic | bars | series
        known = lambda w: w in _SMALL or w[0].isdigit() or stem(w) in said or w.startswith("yyyy") or w.endswith("ly") or "-" in w and all(stem(p) in said for p in w.split("-"))   # noqa: E731
        self.group = any(NUMBER.get(w) == cats for w in subj) and cats > 1 or "all" in subj or "together" in self.words
        self.on_bar = any(stem(p) in bars | series for w in self.main for p in {w, *w.split("-")})
        self.group = self.group or any(NUMBER.get(g or "", 0) > 1 for m in _SOME.finditer(" ".join(subj)) for g in m.groups())      # "the three largest firms"
        self.on_topic = any(stem(w) in topic for w in self.main)
        self.pronoun = bool(subj) and all(w in _SMALL for w in subj)
        # one word the chart does not know makes it another thing: "Diesel prices", "online revenue", "revenue per shop"
        self.foreign = any(not known(w) and not ((self.on_bar or self.group) and w in _SELF) for w in self.main + self.tail if w != "s") and \
            not (self.group and all(known(w) or i and (subj[i - 1] in NUMBER or subj[i - 1] == "all") for i, w in enumerate(subj)))
        if self.verb_at is None and not self.arabic:         # no verb found: the clause is about what it opens with
            lead = next((w for w in ws if w not in _SMALL), "")
            self.foreign = bool(lead) and not known(lead)
            self.on_bar = bool(lead) and stem(lead) in bars | series
        if self.foreign and stem(self.verb) in topic and self.verb not in _OUTLAY:        # "Patients wait 84 minutes", beside a chart of waits
            self.foreign = False
        if self.foreign and _MOST.search(text) and any(stem(w) in topic for w in ws[self.verb_at or 0:]):
            self.foreign = False                             # "Fuel is the largest cost at $710K"
        self.has_subject = bool(self.main)

    def object_before(self, at: int) -> bool:
        """Another thing stands between the verb and the figure: "Cloud signed deals worth $310M"."""
        if self.verb_at is None:
            return False
        ws = [w for w in _toks(self.text[:at])]
        if self.verb not in ws:
            return False
        rest = ws[ws.index(self.verb) + 1:]
        return any(w not in _SMALL and w not in _NEUTRAL_OBJECT and not w.endswith("ly") and not w[0].isdigit()
                   and self.stem(w) not in self.topic | self.bars | self.series and not _verb(rest, i) for i, w in enumerate(rest))




def some(cl: str, row: list) -> list[float]:
    """The sums "the top two categories", "two of the four shops" or "the other three" may stand for."""
    v = [x for x in row if x is not None]
    out = []
    for m in _SOME.finditer(cl):
        k = NUMBER.get(next((g for g in m.groups() if g), "").lower(), 0)
        if 1 < k < len(v):
            down = sorted(v, reverse=True)
            out += [sum(down[:k]), sum(down[-k:]), sum(v[:k]), sum(v[-k:]), sum(down[1:k + 1])]
    return out


def rows(c: dict) -> list[list]:
    """The values of each series, one per category (None for a blank)."""
    n = len(c.get("categories") or [])
    out = []
    for se in c.get("series") or []:
        p = se.get("points")
        v = [p.get(i) for i in range(n)] if isinstance(p, dict) and n else list(se.get("values") or [])
        out.append([x if isinstance(x, (int, float)) and not isinstance(x, bool) else None for x in v])
    return out


def _pairs(n: int, hits: list[int], dated: bool, cl: str, year) -> list[tuple[int, int]]:
    """The (from, to) places a change or a difference may run between."""
    if len(hits) >= 2:
        return [(a, b) for a in hits for b in hits if a != b and (a < b or not dated)]
    if dated:
        every = [(a, b) for a in range(n) for b in range(a + 1, n)]
        if hits:
            h = hits[0]
            if not _SPAN.search(cl) and re.search(r"(?i)(?:(?<!than )\b(?:in|during)|في)\s+(?:the\s+)?(?:\w+\s+of\s+)?(?:(?:[QH][1-4]\s*)?(?:(?:19|20)\d\d)?|[^\W\d_]+)\W*$", cl) and h:
                return [(h - 1, h)]                        # "grew 24% in 2024": on the year before
            since = _SINCE.search(cl[:next((m.start() for m in re.finditer(r"\b(?:19|20)\d\d\b|\b[QH][1-4]\b", cl)), 0)])
            return [(h, n - 1)] if since and h < n - 1 else [(a, b) for a, b in every if b == h] if h else every
        m = _SPAN.search(cl)
        k = (int(m.group(1)) if m.group(1).isdigit() else NUMBER.get(m.group(1).lower())) if m else None
        if k:
            far = [(a, b) for a, b in every if (year[b] - year[a] if year[a] and year[b] else b - a) == k]
            return far + ([(0, n - 1)] if k == n else []) or every
        ago = _LAST.search(cl)
        if ago and "year" in ago.group(0).lower() and (None in year or len(set(year)) < n):         # "on the same quarter last year"
            return every
        return [(n - 2, n - 1)] if ago and n > 1 else every
    if hits:
        return [q for i in range(n) if i != hits[0] for q in ((hits[0], i), (i, hits[0]))]
    return []


def _two(c: dict, table: list, hits: list[int], dated: bool, cl: str, year, compare: bool) -> list[tuple[float, float, float]]:
    """(from, to, periods between) for every two values the clause may set against each other."""
    n = len(c.get("categories") or [])
    out = []
    for r in table if dated or compare or len(table) == 1 else []:   # else 2023 against 2025: only the bars of one place
        for a, b in _pairs(n, hits, dated, cl, year):
            if a < len(r) and b < len(r) and r[a] is not None and r[b] is not None:
                out.append((r[a], r[b], (year[b] - year[a]) if year[a] and year[b] else b - a))
    if len(table) > 1:                                     # 2024 against 2025, spent against budget: the bars of one place
        for i in hits or range(n):                         # (the sum row is no series of its own here)
            col = [r[i] for r in table if i < len(r) and r[i] is not None]
            out += [(p, q, 1) for p in col for q in col if p is not q]
    if compare and len(hits) == 1 and not dated:           # "more than the other three", "than the average"
        for r in table:
            v = [x for x in r if x is not None]
            if hits[0] < len(r) and r[hits[0]] is not None and len(v) > 2:
                rest = sum(v) - r[hits[0]]
                out += [(rest, r[hits[0]], 1), (rest / (len(v) - 1), r[hits[0]], 1), (sum(v) / len(v), r[hits[0]], 1)]
    return out


def _apart(table: list, hits: list[int]) -> list[tuple[float, float]]:
    """Every two values that stand side by side: the series at each place named, else at every place and in all."""
    col = [[r[i] for r in table if i < len(r) and r[i] is not None] for i in hits or range(max(map(len, table)))]
    if len(hits) != 1:
        col.append([sum(r[i] for i in hits or range(len(r)) if i < len(r) and r[i] is not None) for r in table])
    return [(p, q) for x in col for i, p in enumerate(x) for j, q in enumerate(x) if i != j]


def read(c: dict, C: Clause, fig: tuple, at: int, hits: list[int], named: list[int], dated: bool, year: list, kind: str, chart_kind: str) -> list | None:
    """The values the chart gives for this figure (absolute), or None: the figure is not said of the chart."""
    raw, v, u = fig
    before, after = re.sub(r"[$€£]\s*$", "", C.text[:at]), C.text[at + len(raw):]
    v0 = re.search(rf"(?i)(?<!^)(?<!\w){re.escape(C.verb)}(?!\w)", before) if C.verb else None
    before = before[v0.start():] if v0 else before          # what the verb says of the figure; "Drops" and "Falls" are causes
    table = rows(c)
    if not table:
        return None
    if named:
        table_ = [table[k] for k in named if k < len(table)]
    else:
        col = [[r[i] for r in table if i < len(r) and r[i] is not None] for i in range(max(map(len, table)))]
        table_ = table + ([[sum(x) if x else None for x in col]] if len(table) > 1 else [])
    points = u == "pp" or bool(_POINTS.match(after))
    lead = bool(re.search(r"(?i)\b(?:leads?|led|trails?|beats?|tops?|out(?:sells?|sold|numbers?|numbered|performs?|performed|pac(?:es?|ed)|earns?|earned))\b.*\bby\s+(?:\w+\s+)?$", before))   # "we lead them by 4 points"
    times = u == "x" and chart_kind != "multiple" or not u and bool(_TIMES.match(after))
    more = bool(_MORE.match(after))
    changed = _CHANGED.search(before)
    moved = bool(_BY.search(before) or changed and not re.search(r"(?i)\b(?:to|at|from|reached|of)\b", changed.group(1))
                 or lead or C.arabic and _AR_BY.search(before) and not _AR_TO.search(before))
    if C.verb in _FLOW and not dated or kind == chart_kind == "pct" and _OF.match(after) or changed and C.verb and changed.group(0).lower().startswith(C.verb) and C.stem(C.verb) in C.topic and C.verb not in _FLOW and not _BY.search(before):
        # "lost 34% of its staff" is a part; "the press lost 64 hours", on a chart of hours lost, is its bar
        moved = False
    gap = bool(_GAP.search(before)) or len(hits) > 1 and bool(re.search(r"(?i)\bsav(?:es?|ed|ing)\s+[$€£]?$", before))      # "moving vans to lockers saves $3.80"
    dearer = _MORE.match(after)
    if dearer and (_toks(after[dearer.end():]) or [""])[0] in _OUTLAYS | {"pay", "wages", "margin", "margins", "rent"} and \
            C.stem(_toks(after[dearer.end():])[0]) not in C.topic:
        return None                                        # "sells at a 22% higher price" beside a chart of litres
    compare = more or gap or times or lead or bool(_THAN.search(after))
    if more and len(hits) < 2 and not dated and len(table) == 1:
        than = _THAN.search(after)
        rest = _toks(after[(than or _MORE.match(after)).end():])
        if any(w not in _SMALL and not w[0].isdigit() and not w.endswith("ly") and C.stem(w) not in C.topic | C.bars | C.series and C.stem(w) not in ("cheap",) for w in rest[:3]):
            return None                                    # "9 seats short of a majority": of nothing on the chart
    two = lambda: _two(c, table_, hits, dated, C.text, year, compare)                     # noqa: E731
    days = c.get("kind") == "line" or {str(x).strip().lower()[:3] for x in c.get("categories") or []} <= {"mon", "tue", "wed", "thu", "fri", "sat", "sun"}
    over_time = dated or len(table) > 1 or days
    sides = {CW.side(se.get("name")) for se in c.get("series") or []}
    planned = "plan" in sides and bool(CW.side(C.text) == "plan" or re.search(r"(?i)\b(?:short|behind|ahead)\b", after) or _MORE.match(after) and re.match(r"(?i)\s*(?:over|under)\b", after))
    if len(table) > 1 and not times and (planned or not dated) and (points or more or moved or gap or _APART.search(before)):
        # plan and result, last year and this year: set the two series side by side
        if points and chart_kind == "amount" or kind != "pct" and not points and kind != chart_kind:
            return None
        q = _apart(table, hits) if len(hits) < 2 or planned else [(r[a], r[b]) for r in table for a in hits for b in hits if a != b and max(a, b) < len(r) and None not in (r[a], r[b])]
        out = [abs(b - a) for a, b in q] if kind != "pct" or chart_kind == "pct" else []
        if kind == "pct" and not points:
            out += [abs(b / a - 1) * 100 for a, b in q if a]
        return out + ([] if planned or len(hits) > 1 or hits and not dated and not _THAN.search(after) else [x for a, b, _k in two() if a > 0 for x in ([abs(b / a - 1) * 100] if kind == "pct" else [abs(b - a)])]) or None
    if planned and kind == "pct" and chart_kind != "pct" and _OF.match(after):
        return [a / b * 100 for a, b in _apart(table, hits) if b] or None                      # "92% of its target"
    if times:
        q = [(a, b) for a, b, _k in two() if a and b]
        return [max(a, b) / min(a, b) for a, b in q if a > 0 and b > 0] or None if hits or dated else None
    if points or (more or moved or gap) and kind != "pct":
        if points and chart_kind == "amount" or not points and kind != chart_kind:
            return None
        if not (hits and compare or over_time and (moved or more or gap or points)):
            return None
        won = [abs(r[i]) for r in table_ for i in hits if i < len(r) and r[i] is not None] if re.search(
            r"(?i)\b(?:adds?|added|gain(?:s|ed)?|lost|loses?|cut)\s+(?:\w+\s+)?[$€£]?$", before) else []       # "Q4 adds 42K units": its bar
        steps = two()
        paced = [abs(b - a) / k for a, b, k in steps if k > 1] if _YEARLY.search(after) else []         # "up about 7 points a year"
        lots = [table[k] for k in named] if len(named) > 1 else []                                      # "boleto and cash lost 21 points between them"
        both = [sum(abs(r[b] - r[a]) for r in lots) for a, b in _pairs(len(lots[0]), hits, dated, C.text, year) if all(None not in (r[a], r[b]) for r in lots)] if lots else []
        return [abs(b - a) for a, b, _k in steps] + paced + both + won or None
    if kind == "pct" and (more or moved or gap):
        if not (hits and compare and not dated or over_time):
            return None
        q = [(a, b, k) for a, b, k in two() if a > 0 and b > 0]
        if _YEARLY.search(after) or _YEARLY.search(before):
            return [abs((b / a) ** (1 / max(k, 1)) - 1) * 100 for a, b, k in q] + [abs(b / a - 1) * 100 for a, b, k in q if k == 1] or None
        return [abs(b / a - 1) * 100 for a, b, _k in q] + ([abs(b - a) for a, b, _k in q] if chart_kind == "pct" else []) or None
    if kind == "pct" and chart_kind != "pct":              # a part of the whole
        if not _OF.match(after) or not (hits or named) or C.pronoun and not C.on_bar:           # "we hold 3% of the coffee market"
            return None
        whole = {C.stem(w) for w in _toks(after)[1:4]}
        if {C.stem(w) for w in ("average", "price", "rate", "score", "fare")} & C.topic and not {i for i, x in enumerate(c["categories"]) if whole & {C.stem(w) for w in _toks(str(x))}} - set(hits):
            return None                                    # averages do not add up to a whole
        base = [i for i, x in enumerate(c["categories"]) if whole & {C.stem(w) for w in _toks(str(x))} and i not in hits]
        if len(table) == 1 and C.on_bar and re.match(r"(?i)\s*of\s+(?:its|their)\b", after):
            return None                                    # "Porto scraps 4% of its units": a part of the bar
        out = [abs(r[p]) / abs(r[q]) * 100 for r in table for q in base for p in hits if max(p, q) < len(r) and r[p] is not None and r[q]]
        if out:                                            # "9% of visits end in an order"
            return out
        if not C.text[:at].strip() and hits and {C.stem(w) for i in hits for w in _toks(str(c["categories"][i]))} & {C.stem(w) for w in _toks(after)[1:4]}:
            return None
        if not C.text[:at].strip() and whole and not whole & (C.topic | C.bars | C.series | {"all", "total", "it"}):
            return None                                    # "2.3% of card loans go bad": the bar is the whole here
        for r in table_:
            t = sum(abs(x) for x in r if x is not None)
            part = [abs(r[i]) for i in hits if i < len(r) and r[i] is not None]
            if t and part:
                out += [p / t * 100 for p in part + ([sum(part)] if len(part) > 1 else [])] + [100 - sum(part) / t * 100]
                out += [min(p, q) / max(p, q) * 100 for p in part for q in part if p != q]          # "9% of visits become orders"
        for i in hits or range(len(c["categories"])):      # a series' part of its column
            col = [abs(r[i]) for r in table if i < len(r) and r[i] is not None]
            if len(col) > 1 and sum(col):
                out += [p / q * 100 for p in col for q in col if q and p != q]                  # "filled 75% of its posts": hired out of planned
                out += [table[k][i] / sum(col) * 100 for k in (named or range(len(table))) if i < len(table[k]) and table[k][i] is not None]
        return out or None
    return "level"                                         # the bar's own value: chart_text knows the ways to say it
