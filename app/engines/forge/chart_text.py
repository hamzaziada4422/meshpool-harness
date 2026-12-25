"""P14: does the text of a chart page misquote its chart?

The rule used to stop every figure the chart does not hold. On finished pages that is mostly wrong: a cost, a head count, a
target or a forecast from another fact stands beside the chart on purpose (24 of 30 findings on the twelve test decks), and
the engine moved such sentences to the footnotes or asked a model to write the page again. It also passed real misquotes:
"the depot causes 73%" beside a bar of 58%, because 73 is 58 plus 15.

misquotes() reads each clause of the text (chart_claims.py): what it speaks of, whether it says where a bar stands or how it
moved, and what the figure is (a value, a change, a gap, a share, a multiple, a total). It works out that very figure from the
bars the clause names and stops one that differs. Text about another subject, in another unit, of another year or another
source is not a quote, and neither is a limit, an aim or a forecast. Text and chart must be about the same thing: they cite
the same fact, or share the measure's name."""
from __future__ import annotations

import re

from . import chart_claims as CC
from . import chart_ties as CT
from . import chart_words as CW
from .common import SCALE, numbers

_NOT_A_QUOTE = re.compile(
    r"(?i)\b(?:must|limit|ceiling|floor|threshold|minimum|maximum|would|could|should|(?-i:may)|might|aim\w*|target\w*|goal|plan(?:s|ned)?|budget\w*|"
    r"forecast\w*|project(?:s|ed|ion|ions)|expect\w*|estimate\w*|alternative|assum\w*|if|unless|until|benchmark\w*|median|(?<!on )average|typical|"
    r"peers?|rivals?|competitors?|industry|survey\w*)\b|(?:هدف|نتوقع)")
# a figure said as a bound: "over $500M", "more than 40%"
_BOUND = re.compile(r"(?i)(?:\b(?:more than|less than|fewer than|over|under|above|below|within|at least|at most|(?<!add )(?<!adds )(?<!added )up to|pass(?:ed|es)|exceed\w*|top(?:s|ped)|cap(?:ped)? (?:at|of))"
                    r"|أكثر من|أقل من|حوالي)\s+(?:the\s+|a\s+)?[$€£]?$")
_ABOUT = re.compile(r"(?i)(?:\b(?:about|around|roughly|nearly|almost|some|close to|circa|approximately)|~)\s*\S{0,4}$")
_GENERIC = {"other", "others", "total", "plan", "today", "now", "before", "after", "base", "target", "current", "average", "all", "start",
            "end", "rest", "high", "low", "new", "old", "yes", "no", "actual", "budget", "forecast", "value", "share", "series"}
_DATED = re.compile(r"(?i)^(?:fy\s?|cy\s?)?(?:19|20)?\d\d\s?(?:[aefpb]|target|plan|actual|forecast|estimate|budget)?$|^(?:year|week|month|quarter|day)\s\d+$|^(?:q[1-4]|h[12])\b|^(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*\b|"
                    r"^(?:first|second|third|fourth) (?:quarter|half)\b|^(?:الربع|النصف|يناير|فبراير|مارس|أبريل|مايو|يونيو|يوليو|أغسطس|سبتمبر|أكتوبر|نوفمبر|ديسمبر)(?:\s|$)")
_STOP = {"the", "and", "for", "per", "from", "with", "into", "that", "this", "its", "our", "are", "was", "has", "have", "each", "year", "years",
         "month", "months", "week", "day", "percent", "million", "thousand", "billion", "chart", "value", "series", "usd", "eur"}


def _words(t) -> list:
    return re.findall(r"[^\W\d_][^\W_]*|\d[\d.]*", str(t or "").lower())


def _stem(w: str) -> str:
    if re.match(r"[\u0600-\u06ff]", w):                     # an Arabic word by its firm letters: "الزوار" and "زائر"
        return re.sub(r"[اأإآويىئؤءةًٌٍَُِّْ]", "", re.sub(r"(?:ين|ون|ات|ان)$", "", re.sub(r"^(?:وال|بال|لل|ال)", "", w))) or w
    if w.endswith("y") and len(w) > 4 or w.endswith("ies") and len(w) > 5:                       # battery, batteries
        return w[:-1] if w[-1] == "y" else w[:-3]
    for suf in ("ings", "ing", "ship", "ments", "ment", "es", "ed", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 3 and not w.endswith("ss"):
            w = w[: -len(suf)]
            if suf in ("ing", "ings", "ed") and len(w) > 3 and w[-1] == w[-2] and w[-1] not in "aeiouls":      # "shipped", "planning"
                w = w[:-1]
            break
    return w[:-1] if len(w) > 3 and w[-1] == "e" else w


def _topic(*texts) -> set:
    return {_stem(w) for t in texts for w in _words(t) if len(w) > 2 and w not in _STOP and not w[0].isdigit()}


def _kind(raw: str, u: str, before: str = "") -> str:
    if re.search(r"[$€£]\s?\d[\d.,]*\s?(?:[-–—]|to|and)\s?$", before) and u not in ("%", "pp", "x"):
        return "amount"                                    # the second end of "$10-25M"
    if re.search(r"(?:\b(?:EGP|USD|EUR|GBP|SAR|AED|CHF|INR|CNY|JPY)|[$€£])\s?$", before) and u not in ("%", "pp", "x"):
        return "amount"
    return "pct" if u in ("%", "pp") else "multiple" if u == "x" else "amount" if re.search(r"[$€£]", raw) else "plain"


def _kinds(c: dict, labels: str) -> set:
    fm = " ".join(str(f) for f in c.get("formats") or [])
    unit = f"{fm} {labels}"
    out = set()
    if "%" in fm or re.search(r"(?i)%|\bper ?cent|\bshare of\b", labels):
        out.add("pct")
    if re.search(r'"x"|x$', fm):
        out.add("multiple")
    if re.search(r"[$€£]", unit) or re.search(r"\b(?:EGP|USD|EUR|GBP|SAR|AED)\b|\b(?:دولار|ريال|درهم|جنيه|يورو|دينار)", unit):
        out.add("amount")
    return out or {"plain"}


def clauses(text: str) -> list[str]:
    """The text in the pieces that say one thing: cut at a stop, at a comma, and at an "and" or a contrast with a figure
    of its own on either side ("ice holds 68% and groundwater 30%"). A short opening stays with what it opens ("In 2025,
    output reached ...")."""
    out = []
    text = re.sub(r"(?i)\b(between\s+\d[\d.,]*)\s+and\s+(?=\d)", r"\1 & ", text or "")
    for s in re.split(r"(?<!\d)[.;:\n؛]|[.;:؛](?!\d)|\s[-–—]\s|[()]", re.sub(r"\*\*", "", text or "")):
        cur = ""
        s = re.sub(r"(?i)^(\s*(?:at|with|from)\s\S+(?:\s\w+)?),\s", r"\1 ", s)              # "At $498, Site C is the dearest"
        for part in re.split(r"[,،]\s+", s):
            cur = f"{cur}, {part}" if cur and not _figs(cur) and len(cur.split()) <= 4 else part if not cur else (out.append(cur) or part)
        out.append(cur)
    cut = []
    for c in out:
        cur = ""
        for part in re.split(r"(\s(?:and|while|whereas|but|plus|و)\s)", c):
            if cur and _figs(cur) and _figs(part):
                cut.append(cur)
                cur = part
            else:
                cur += part
        cut.append(cur)
    return [c.strip() for c in cut if c.strip()]


def _figs(t: str) -> list:
    return [x for x in numbers(t) if not re.fullmatch(r"(?:19|20)\d\d", x[0].strip())]


_DAYS = {q[:3]: q for q in "monday tuesday wednesday thursday friday saturday sunday january february march april june july august september october "
         "november december".split()}


def _opens(name: str, clause: str) -> bool:
    """A common word that is also a bar's name ("Target", "Base", "Other") means the bar where it is the subject."""
    ws = CC._toks(clause)
    ws = ws[1:] if ws[:1] == ["the"] else ws
    return ws[:1] == [name] and len(ws) > 1 and (ws[1] == "case" or CC._verb(ws, 1))


def _named(cats: list, clause: str, topic=frozenset()) -> list[int]:
    """The categories the clause names. A longer name wins over one inside it ("North coast" over "North"). A period is
    also named by its year ("in 2030" for "2030 target"), its quarter when only one column has it, or its day in full."""
    full = lambda t: [_DAYS[w[:3]] if w in (w[:3], _DAYS.get(w[:3])) and w[:3] in _DAYS else _stem(w) if "\u0600" <= w[0] <= "\u06ff" else w    # noqa: E731
                      for w in _words(t)]
    low, hits = f" {' '.join(full(clause))} ", []
    stems = {_stem(q) for q in _words(clause) if q.endswith(("ing", "s"))}
    heads = [(_words(c) or [""])[0] for c in cats]
    years = [_year(c) if _DATED.match(str(c).strip()) else None for c in cats]
    for i, c in enumerate(cats):
        raw, w = str(c).strip(), full(c)
        dated, name = bool(_DATED.match(raw)), " ".join(w)
        if raw in ("Us", "We", "us", "we") and re.search(r"(?i)\b(?:we|our)\b", clause):
            hits.append((i, name))
        if name in _GENERIC and _opens(name, clause):      # "The target trades at 7.4x", "The base case returns 17.8%"
            hits.append((i, name))
        if not w or name in _GENERIC or re.fullmatch(r"[\d.]+", "".join(w)) and not dated:
            continue
        if len("".join(_words(c))) < 3:                            # "UK" and "US" as written: "us" is a word
            if raw.isupper() and re.search(rf"(?<!\w){re.escape(raw)}(?!\w)", clause):
                hits.append((i, name))
            continue
        if len(w) == 1 and len(name) > 3 and name.isalpha() and _stem(name) in stems and not dated:      # "cycling", beside a bar "Cycle"
            hits.append((i, name))
        elif f" {name} " in low or f" {name}s " in low or years[i] and years.count(years[i]) == 1 and f" {years[i]} " in low or \
                dated and re.fullmatch(r"[qh][1-4]?", heads[i]) and re.search(rf"\b{re.escape(raw.split()[0].lower())}\b", clause.lower()) and \
                sum(str(x).lower().startswith(raw.split()[0].lower()) for x in cats) == 1:
            hits.append((i, name))
    if len(hits) < 2:                                      # by the word that sets a bar apart: "they forgot", "feel better"
        own = [{_stem(q) for q in _words(c) if q not in CC._SMALL and len(q) > 3 and q not in _GENERIC} for c in cats]
        said = {_stem(q) for q in _words(clause)}
        hits += [(i, str(i)) for i, k in enumerate(own) if k and k <= said and not _DATED.match(str(cats[i]).strip()) and not re.search(r"\d|\b[A-Z]\b", str(cats[i]))
                and sum(bool(k & o) for o in own) == 1 and i not in [j for j, _a in hits]
                and not (k <= topic and set(_words(cats[i])) & CC._SMALL)]                              # "customers" is not "Largest customer"
        last = [next((_stem(q) for q in reversed(_words(c)) if len(q) > 3 and q not in CC._SMALL), "") for c in cats]            # "size" for "Wrong size"
        count = {str(CC.NUMBER.get(w, w)) for w in _words(clause)}
        hits = hits or [(i, str(i)) for i, c in enumerate(cats) if (m := re.fullmatch(r"(?i)top (\d+)", str(c).strip())) and m.group(1) in count]      # "three customers" for "Top 3"
        hits = hits or [(i, str(i)) for i, w in enumerate(last) if w in said and sum(w in {_stem(q) for q in _words(c)} for c in cats) == 1
                        and w not in topic and not _DATED.match(str(cats[i]).strip())]
    return [i for i, a in hits if not any(a != b and f" {a} " in f" {b} " for _j, b in hits)]


def _agree(raw: str, v: float, u: str, held, rel: float, scale: float | None = None) -> bool:
    """Does the figure, rounded as it is written, equal one of these? scale: what the chart's own unit multiplies by ("$K"),
    so "$590M" beside a chart in $K is not its 590."""
    m = re.search(r"\d[\d,]*(?:\.(\d+))?", raw)
    half = 0.5 * 10 ** -(len(m.group(1)) if m and m.group(1) else 0) + 1e-9
    s = SCALE.get(u, 1)
    ways = [(s / scale, half * s / scale)] if scale and s > 1 else [(1.0, half)] + [(s / k, half * s / k) for k in (1, 1e3, 1e6, 1e9)] if u not in ("%", "pp") else [(1.0, half), (0.01, half / 100)]
    v = abs(v)
    return any(abs(v * k - d) <= max(h, rel * max(v * k, d)) for d in map(abs, held) for k, h in dict.fromkeys(ways))


def _of_bar(rows: list, i: int, whole: bool, pct: bool) -> list[float]:
    """What a reader may say of one bar: its values and their sum; of the whole it is part of, the total, what is left of
    it and, for a percentage, each share."""
    out = []
    for r in rows + ([[sum(v for v in x if v is not None) for x in zip(*rows)]] if len(rows) > 1 and len(set(map(len, rows))) == 1 else []):
        if i < len(r) and r[i] is not None:
            nums = [abs(x) for x in r if x is not None]
            t = sum(nums)
            out += [r[i]] + ([] if not whole or not t or len(nums) < 3 else [r[i] / t * 100, 100 - r[i] / t * 100] if pct else [t, t - r[i]])
    col = [r[i] for r in rows if i < len(r) and r[i] is not None]
    return out + ([v / sum(col) * 100 for v in col] if pct and len(col) > 1 and sum(col) else [])


def misquotes(charts: list, texts: list, ignore=None, agreement: dict | None = None, about: str = "") -> list[tuple]:
    """[(figure as written, value, unit)]. charts: as measure() reads them, and "ids", the facts each
    cites, "unit" when the plan gives it. texts: each a string, or (string, the facts it cites or None when that is not
    known). about: the chart's own heading and subtitle."""
    from .validate_pptx import _benchmark, _chart_holds, _measures, _ranges
    charts = [c for c in charts if any(isinstance(v, (int, float)) for se in c.get("series") or [] for v in se.get("values") or [])]
    if not charts:
        return []
    rel = (agreement or {}).get("rel_tolerance", 0.006)
    P = _Page(charts, about, _chart_holds(charts, True, ignore)[0], _ranges(charts), rel, _measures)
    chart_ids = {i for c in charts for i in c.get("ids") or []}
    pairs = [(t if isinstance(t, tuple) else (t, None)) for t in texts]
    P.bench = {q[0] for t, _ids in pairs for q in numbers(str(t or ""), ignore) if q[2] != "x" and _benchmark(str(t), q[0])}      # a price is money, "trades at 7.4x" is not one
    known = (agreement or {}).get("known") or ()           # the figures of the person's own file (validate_pptx.know)
    bars = [abs(d) for c in charts for se in c.get("series") or [] for d in se.get("values") or [] if isinstance(d, (int, float)) and d]

    def stated(raw, v) -> bool:
        """In the person's file and near no bar: "14,200 homes" beside the scores. Near a bar's value it may be that bar misread,
        and an amount beside a chart of amounts is still read as one of them."""
        if not known or "amount" in P.kinds and re.search(r"[$€£]", raw):
            return False
        x = abs(v)
        return any(abs(k - x) <= 1e-9 * max(1.0, x) for k in known) and not any(abs(d - x) <= 0.15 * max(d, x) for d in bars)
    out = []
    for text, ids in pairs:
        same = set(ids or ()) & chart_ids
        cited = None if not ids or not chart_ids else False if not same else True if same == set(ids) else None
        if cited is False:
            continue
        P.last = None
        for cl in clauses(re.sub(r"(?i)\bbasis points?\b", "bps", str(text or ""))):
            out += [q for q in P.wrong(cl, bool(cited)) if not stated(q[0], q[1])]
    return list(dict.fromkeys(out))


class _Page:
    """The charts of one page, asked clause by clause."""

    def __init__(self, charts, about, derived, spans, rel, measures):
        self.charts, self.derived, self.spans, self.rel, self.measures_of = charts, list(derived), spans, rel, measures
        self.names = [str(se.get("name") or "") for c in charts for se in c.get("series") or []]
        self.about, self.topic = about, _topic(about, *self.names)
        units = " ".join(str(c.get("unit") or "") for c in charts)
        self.kinds = set().union(*(_kinds(c, f"{about} {c.get('unit') or ''}") for c in charts))
        self.labels = {_stem(w) for f in [about, units, *(f for c in charts for f in c.get("formats") or [])] for w in _words(f)}   # "GW" too
        self.clocks = {_stem(w) for w in _words(units)[:1] if re.fullmatch(r"seconds?|minutes?|hours?|days?|weeks?|months?|years?", w)}
        self.per = {_stem(w) for w in re.findall(r"(?i)\bper\s+(\w+)", f"{about} {units}")} - {_stem(w) for w in _words(re.sub(r"(?i)\bper\b.*", "", units))}
        named = " ".join([about, *self.names])
        if {"plan", "done"} <= {CW.side(x) for x in self.names}:                 # "Budget" beside "Actual" is a part, not a measure
            named = " ".join(w for w in _words(named) if not CW.side(w))
        self.measures = CW.one_measure(measures(named))
        self.topic |= _topic(*CW.said_as(self.measures))
        self.series = _topic(*(n for n in self.names if len(self.names) > 1))
        self.bars = {_stem(w) for c in charts for x in c.get("categories") or [] for w in _words(x) if not w[0].isdigit()}
        self.bench, self.last, self.aim = set(), None, False

    def wrong(self, cl: str, cited: bool) -> list[tuple]:
        """The figures of this clause that say of a chart what it does not show."""
        plain = cl                                         # a figure inside a bar's own name ("Field 1", "18 to 29") says which bar
        for c in self.charts:
            for x in sorted(map(str, c.get("categories") or []), key=len, reverse=True):
                if re.search(r"\d", x) and re.search(r"[^\W\d_]", x):
                    plain = re.sub(rf"(?i)(?<!\w){re.escape(x)}(?!\w)", lambda m: "_" * len(m.group(0)), plain)
        ends = {tuple(re.findall(r"\d+", str(x))) for c in self.charts for x in c.get("categories") or []}
        plain = re.sub(r"\b(\d+)( (?:and|to|&) )(\d+)\b", lambda m: "_" * len(m.group(0)) if (m.group(1), m.group(3)) in ends else m.group(0), plain)      # "between 3 and 6 years old"
        figs = [q for q in _said(plain) if q[0] not in self.bench]
        n = max(len(c.get("categories") or []) for c in self.charts)
        C = CC.Clause(cl, _stem, self.topic, self.bars, self.series, n)
        shared = bool(_topic(cl) & self.topic)
        hits = here = [_named(c.get("categories") or [], cl, self.topic) for c in self.charts]
        said = CW.one_measure({m for m in self.measures_of(cl) if not {_stem(m), _stem(m + "s")} & self.bars})           # "price", a bar of its own
        if any(self.kind(q, plain, max(plain.find(q[0]), 0)) != "plain" for q in figs):
            said -= {"customers", "users", "headcount"} | ({"wage"} if C.verb in ("pay", "pays", "paid") else set())      # "retail customers bring $94M" gives no head count
        opened = (C.verb_at is None or not C.main and not any(hits)) and self.last is not None          # "..., 46% of the total": it goes on about the same
        if opened:
            shared = shared or self.last[0]
            hits = [sorted({*h, *was}) for h, was in zip(hits, self.last[1])] if re.search(r"(?i)\bthan\b", cl) else hits if any(hits) else self.last[1]
        if self.measures & {"price", "rent", "fee"} and C.verb in ("cost", "costs"):
            said = said - {"cost"} | self.measures             # "steel now costs $810 a tonne"
        outlay = C.on_bar and not C.foreign and C.verb in CC._OUTLAY and self.measures & CC._OUTLAYS       # "Flights cost us ..."
        other = bool(said and self.measures and not said & self.measures) and not outlay
        foreign = C.foreign or opened and self.last[2]
        self.last = (shared or C.on_bar and cited, hits, foreign or other)
        if not figs or other:
            return []
        self.here = any(here)
        self.aim = opened and self.aim or bool(_NOT_A_QUOTE.search(cl)) and self.unsaid(cl, figs[0], 0)      # "estimates sit at $765M and $750-800M"
        out, at = [], 0
        units = {w for c in self.charts for w in _words(c.get("unit"))}
        for q in figs:
            at = max(plain.find(q[0], at), 0)
            if q[2] == "%" and q[1] in (0, 100) or not q[2] and re.search(r"(?i)\b(?:scope|phase|tier|stage|step|level|class|wave|zone|type|grade)s?\s+(?:\d+\s*(?:,|and|&|to|-)\s*)*$", cl[:at]):
                continue                                   # "100% traceable", "Scope 1 and 2"
            if re.search(r"%\s+of\s+(?:the\s+)?(?:[A-Z]{3}\s*|[$€£])$", cl[:at] + ("" if q[0][:1] not in "$€£" else q[0][:1])):
                continue                                   # "cost by category, % of EUR 3.4m": the whole the shares are of
            if re.match(r"(?i)\s*of\s+(?:the|its|their|this)\s+(?:gain|growth|rise|increase|drop|fall|decline|change|gap|shortfall)\b", cl[at + len(q[0]):]) and q[2] == "%":
                continue                                   # "1.4 points, 39% of the gain"
            noun = [_stem(w) for w in _until_stop(cl[at + len(q[0]):])]
            if self.clocks and noun and not set(noun) & (self.labels - self.topic | self.clocks) and self.kind(q, cl, at) == "plain":
                continue                                   # "3,300 complaints" beside the days a complaint takes
            if self.kinds == {"pct"} and q[2] == "%" and C.verb in ("earn", "earns", "earned", "pay", "pays", "paid", "cost", "costs") and _stem(C.verb) not in self.topic and \
                    CC._MORE.match(cl[at + len(q[0]):]):
                continue                                   # "women earn 7% less than men" beside their share of the seats
            if foreign and not (set(noun) & self.topic and not re.match(r"\s*of\b", cl[at + len(q[0]):]) and shared):
                held = self.tied(C, cl, q, at, hits, noun, shared)
                if held and not self.agree(q, cl, at, held) and not self.between(cl, q, at, hits):
                    out.append(q)
                continue
            if set(noun) & self.per and self.kind(q, cl, at) == "plain" and not q[2]:
                continue                                   # "covers 340 hectares" beside tonnes per hectare
            unit = q[2] not in ("", "%", "pp", "x", "k", "m", "mn", "mm", "b", "bn") and _stem(q[2]) in self.labels or \
                q[2] == "mm" and "mm" in units              # "790 mm of rain": the chart's own unit ties it to the chart
            held = None if opened and self.aim else self.allowed(C, cl, q, at, hits, noun, shared or unit, cited, figs)
            if held is None:
                held = self.tied(C, cl, q, at, hits, noun, shared)
            if held and not self.agree(q, cl, at, held) and not self.between(cl, q, at, hits):
                out.append(q)
        return out

    def between(self, cl, q, at, hits) -> bool:
        """The figure is exactly what lies between two series at the place named ("30 empty beds" beside beds and patients), or
        what two of them come to."""
        held = [abs(a - b) for c, hit in zip(self.charts, hits) if len(c.get("series") or []) > 1 and len(hit) < 2 for a, b in CC._apart(CC.rows(c), hit)]
        return bool(held) and self.agree(q, cl, at, held) or self.aside(cl, q, at, hits) or self.together(cl, q, at, hits)

    def aside(self, cl, q, at, hits) -> bool:
        """The figure is right as something else the chart shows: the mean of its bars, a part of the growth, or what drives a
        bar whose own value the clause gives ("EBITDA growth of $41M adds $328M of equity value")."""
        after, held = cl[at + len(q[0]):], []
        for c, hit in zip(self.charts, hits):
            for r in ([x for x in r if x is not None] for r in CC.rows(c)):
                if r and re.search(r"(?i)\b(?:average|mean)\s+of\s+[$€£]?$", cl[:at]):
                    held.append(sum(r) / len(r))
                if _OF_GROWTH.match(after):
                    held += [abs(a - b) for i, a in enumerate(r) for b in r[i + 1:]]
            name = str((c.get("categories") or [""])[hit[0]]) if len(hit) == 1 else ""
            if name and re.search(rf"(?i)(?<!\w){re.escape(name)}\s+of\s+[$€£]?$", cl[:at]):
                own = [r[hit[0]] for r in CC.rows(c) if hit[0] < len(r) and r[hit[0]] is not None]
                if any(self.agree(f, cl, max(cl.find(f[0]), 0), own) for f in _said(cl) if f[0] != q[0]):
                    return True
        return bool(held) and self.agree(q, cl, at, held)

    def together(self, cl, q, at, hits) -> bool:
        """The figure is what several steps of a bridge add up to, or several series: "8 milestones amber or red", "boleto and
        cash lost 21 points between them"."""
        if not re.search(r"(?i)\b(?:and|or|plus)\b|&", cl):
            return False
        held, said = [], {_stem(w) for w in _words(cl)}
        for c, hit in zip(self.charts, hits):
            rows = CC.rows(c)
            if _steps(c):
                bar = [sum(x or 0 for x in col) for col in zip(*(r for r, se in zip(rows, c["series"]) if str(se.get("name")) != "base"))]
                held += [a + b for i, a in enumerate(bar) for b in bar[i + 1:]]
            heads = [next((_stem(w) for w in _words(se.get("name")) if w not in CC._SMALL), "") for se in c.get("series") or []]
            lot = [r for r, h in zip(rows, heads) if h in said and heads.count(h) == 1]
            if len(lot) > 1 and len(set(map(len, lot))) == 1:
                both = [sum(x or 0 for x in col) for col in zip(*lot)]
                held += [both[i] for i in hit if i < len(both)] or both + [abs(a - b) for i, a in enumerate(both) for b in both[i + 1:]]
        return bool(held) and self.agree(q, cl, at, held)

    def unsaid(self, cl, q, at) -> bool:
        """The clause gives the figure as a bound, an aim or a forecast."""
        said_of = _topic(cl) & self.topic | self.bars | {_stem(w) for n in self.names for w in _words(n)}
        plan = CW.PLAN if any(CW.side(x) == "plan" for x in self.names) else ()          # beside a chart of plan and result
        b = _BOUND.search(cl[:at])                         # "passed 94% of tests" beside a pass rate is no bound
        return bool(b and _stem(_words(b.group(0))[0]) not in self.topic) or any(_stem(m.group(0).lower()) not in said_of and m.group(0).lower() not in plan and not (
            self.here and m.group(0).lower() == "average" and m.start() < at and not re.match(r"\s+of\b", cl[m.end():])) for m in _NOT_A_QUOTE.finditer(cl))

    def scale(self) -> float | None:
        scale = {_unit_scale(c.get("unit")) for c in self.charts}
        return scale.pop() if len(scale) == 1 else None

    def tied(self, C, cl, q, at, hits, noun, shared) -> list | None:
        """The second look (chart_ties.py): what the bars show, for a figure that everything but the wording ties to them."""
        if self.aim:
            return None
        ends = self.ends(cl, q, at)
        if ends:
            return ends
        if self.spans:                                     # a football field: "the DCF puts it at $55 a share", outside every bar
            edges = [x for span in self.spans for x in span]
            inside = any(lo - 1e-9 <= abs(q[1]) <= hi + 1e-9 for lo, hi in self.spans)
            return edges if not inside and C.on_bar and not self.unsaid(cl, q, at) and self.kind(q, cl, at) in ("plain", "amount") and \
                CT.like(q[1], q[2], edges, self.scale(), SCALE) else None
        after = cl[at + len(q[0]):]
        paced = _rate(after, self.topic | self.labels) and not (re.search(r"(?i)\b(?:average|mean|typical|price|fare|fee|basket|churn|per)\b", self.about) and not re.match(r"\s*(?:each|apiece)", after))
        if self.unsaid(cl, q, at) or paced or CC._ARTICLE.search(cl[:at]):
            return None
        k, held = self.kind(q, cl, at), []
        for c, hit in zip(self.charts, hits):
            own = k if k in self.kinds else sorted(self.kinds)[0]
            cats = [str(x).strip() for x in c.get("categories") or []]
            held += CT.tied(c, C, cl, q, at, hit, bool(cats) and all(_DATED.match(x) for x in cats), k, own, noun, self.topic | self.labels | self.bars | {"unit", "item"},
                            shared, self.about) or []
        if held and (_agree(*q, self.derived, self.rel, self.scale()) if any(map(_steps, self.charts)) or re.search(r"(?i)\b(?:above|over|below|under|or|and)\b", after) else False):
            return None                                    # steps of a bridge, or bars taken together
        return held if held and CT.like(q[1], q[2], held, self.scale(), SCALE) else None

    def ends(self, cl, q, at) -> list | None:
        """"Leverage fell from 4.8x to 2.4x": one end is a value of the chart, so the other end is one too, whatever the page
        calls the measure."""
        for m in re.finditer(r"(?i)\bfrom\s+(\S+)(?:\s+in\s+\S+)?\s+to\s+(\S+)", cl):
            a, b = ([x for x in _figs(g)] for g in m.groups())
            if len(a) != 1 or len(b) != 1 or q[0] not in (a[0][0], b[0][0]):
                continue
            other = b[0] if q[0] == a[0][0] else a[0]
            if self.kind(q, cl, at) not in self.kinds - {"plain"} or len(re.findall(r"\d", other[0])) < 2:
                continue
            for c in self.charts:
                flat = [x for r in CC.rows(c) for x in r if x is not None]
                if self.agree(other, cl, 0, flat) and CT.like(q[1], q[2], flat, self.scale(), SCALE):
                    return flat
        return None

    def kind(self, q, cl, at) -> str:
        k = _kind(q[0], q[2], cl[:at])
        return "amount" if k == "plain" and re.match(r"\s*(?:\w+\s+)?(?:dollars?|euros?|pounds?|دولار|ريال|درهم|جنيه|يورو|دينار)", cl[at + len(q[0]):]) else k

    def agree(self, q, cl, at, held) -> bool:
        raw, v, u = q
        ar = re.match(r"\s*(مليون|مليار|ألف|آلاف)", cl[at + len(raw):])
        u = {"مليون": "m", "مليار": "bn", "ألف": "k", "آلاف": "k"}[ar.group(1)] if ar else u
        loose = 0.1 if _ABOUT.search(cl[:at]) else self.rel
        return _agree(raw, v, u, held, loose, self.scale())

    def allowed(self, C, cl, q, at, hits, noun, shared, cited, figs) -> list | None:
        """What the charts show for what this figure is said to be; None: it is not said of them."""
        raw, v, u = q
        k = self.kind(q, cl, at)
        if self.unsaid(cl, q, at):
            return None
        if any(lo - 1e-9 <= abs(v) <= hi + 1e-9 for lo, hi in self.spans):
            return None
        if CC._ARTICLE.search(cl[:at]) and k in ("amount", "plain") and noun and not set(noun) & (self.topic | self.labels):
            return None                                    # "opened a $12M plant"
        if k == "plain" and not u and noun and (len(self.names) > len(self.charts) or CC._CHANGED.search(cl[:at])) and not set(noun) & (self.topic | self.labels) and not CC._MORE.match(cl[at + len(raw):]) and \
                not CC._POINTS.match(cl[at + len(raw):]):
            return None                                    # "the afternoon shift lost 6 hours" beside a chart of pallets
        if re.search(r"(?i)\bsav(?:es?|ed|ing)\s+(?:\w+\s+)?[$€£]?$", cl[:at]) and len(self.names) == 1 and all(len(h) < 2 for h in hits) and _stem("saves") not in self.topic:
            return None                                    # what a move saves lies between two bars, and it names one
        held, level = [], False
        for c, hit in zip(self.charts, hits):
            cats = [str(x).strip() for x in c.get("categories") or []]
            dated = bool(cats) and all(_DATED.match(x) for x in cats)
            low = f" {' '.join(_words(cl))} "
            named = [i for i, se in enumerate(c.get("series") or []) if len(c["series"]) > 1 and len(_words(se.get("name"))) and
                     " ".join(_words(se.get("name"))) not in _GENERIC and f" {' '.join(_words(se['name']))} " in low]
            named = [] if len(figs) > 1 or CC._AGAINST.search(cl) else named            # "$11.2M against $8.5M planned": both series
            own = k if k in self.kinds else sorted(self.kinds)[0]
            if not (shared or cited and (hit and not dated or named or C.group or CC._ALL.search(cl))):
                continue
            got = CC.read(c, C, q, at, hit, named, dated, [_year(x) for x in cats], k, own)
            if got == "level":
                level = True
                got = self.level(C, cl, q, at, c, hit, named, dated, k, noun, shared, figs)
                if got and hit and not CT.like(v, u, got, self.scale(), SCALE) and not (C.on_bar and C.verb in CW.HOLDS and set(map(_stem, C.main)) <= self.bars | CC._SMALL
                                                                                              and set(CC._toks(cl[:at].partition(C.verb)[2])) <= CC._SMALL):
                    got = None                             # "a locker bank costs $9,000" beside $1.60: another cost
            elif got is not None and _steps(c):
                got = self.derived
            held += got or []
        return held or None

    def level(self, C, cl, q, at, c, hit, named, dated, k, noun, shared, figs) -> list | None:
        """The values of the bar, the period, the series or the whole that the clause speaks of."""
        raw, _v, u = q
        after = cl[at + len(raw):]
        if k not in self.kinds and not (k == "plain" and u and "amount" in self.kinds and not noun):
            return None
        if k == "pct" and (self.topic - {_stem("share")}) and _other_whole(after, self.topic | self.labels | self.bars):
            return None                                    # "15% of ARR" beside a chart of retention
        if _rate(after, self.topic | self.labels):
            return None                                    # "$14 each", "45 orders an hour": a price or a pace, not the bar's sum
        if k == "plain" and noun and not set(noun) & (self.topic | self.labels | {"unit", "item", "piece"}) and not u:
            return None                                    # "14 staff" beside a chart of visits
        if k == "plain" and not u and not noun and abs(_v) < 100 and "." not in raw and not (hit or named):
            return None                                    # a small bare number: an order, a count of something said before
        if C.object_before(at) and not set(noun) & self.topic:
            return None                                    # "Cloud raised $12M", "Cloud signed deals worth $310M"
        rows = CC.rows(c)
        rows = [rows[i] for i in named] or rows
        flat = [x for r in rows for x in r if x is not None]
        col = [[r[i] for r in rows if i < len(r) and r[i] is not None] for i in range(max(map(len, rows)))]
        sums = [sum(x) for x in col if len(x) > 1]
        if _steps(c):
            if C.on_topic and not hit and re.search(r"(?i)\b(?:at|to|is|was|reach\w*)\s+(?:\w+\s+)?[$€£]?$", cl[:at]):
                run = [sum(flat[:i + 1]) for i in range(len(flat))]
                return flat + run                          # "profit came in at $41M": a total, or where a step leaves it
            return self.derived if hit or CC._ALL.search(cl) or C.group else None
        if hit:
            if dated and not (shared or named):
                return None
            rest = re.search(r"(?i)\b(?:others?|rest|remain\w*|total|of|all|left|outside|elsewhere)\b|\bمن\b", cl)
            held = [x for i in hit for x in _of_bar(rows, i, bool(rest), k == "pct")]
            own = [[r[i] for i in hit if i < len(r) and r[i] is not None] for r in rows]
            if any(_agree(*f, held, self.rel) for f in figs if f is not q) and not (
                    C.verb_at is not None and len(C.words) - C.verb_at <= 2 if q is figs[0] else re.search(r"(?i)\b(?:to|and|from|against|than|versus|vs)\s+(?:\w+\s+)?[$€£]?$", cl[:at])):
                return None                                # "EBITDA growth of $41M adds $328M": the bar's own value is there
            held += [sum(x) for x in own if len(x) > 1] + ([sum(map(sum, own))] if len(own) > 1 else [])
            if dated and len(hit) == 2 and re.search(r"(?i)\bto\b|[-\u2013]|\bthrough\b|\bbetween\b", cl):       # "Q1 to Q3 deliver 78k"
                held += [sum(x for x in r[hit[0]:hit[1] + 1] if x is not None) for r in rows]
            if re.search(r"(?i)\band\b|\bplus\b|&|\sو", cl) and len(hit) == 1:          # "rate and new hotels add $80M": two bars together
                held += [a + b for x in own for a in x for b in flat]
            return held
        part = [x for r in rows for x in CC.some(cl, r)]
        if part:
            return part + [sum(x for x in r if x is not None) for r in rows]
        there = C.main == ["there"] and not dated and set(noun) & (self.topic | self.labels)       # "there are 1,720 patients on the list"
        if there or CC._ALL.search(cl) or C.group or C.main and C.main[-1] in ("year", "quarter", "month", "week") and (dated or C.main[0] == "the" and len(C.main) == 2):
            return [sum(x for x in r if x is not None) for r in rows] + sums + [sum(flat)] if _whole(cl, self.topic, self.charts) else None
        if CC._MOST.search(cl) and shared:
            return flat + sums
        if named and shared or dated and C.on_topic and re.search(r"(?i)\b(?:to|reach\w*|hit)\s+(?:\w+\s+)?[$€£]?$|\bfrom\s+[$€£]?$|(?:إلى|بلغ\w*)\s+(?:\w+\s+)?$", cl[:at]):
            return flat + sums + [sum(flat)] if _whole(cl, self.topic, self.charts) else None
        return None


_OF_GROWTH = re.compile(r"(?i)\s*of\s+the\s+[$€£]?\d[\d.,]*\s?\w{0,3}\s+(?:[a-z-]+\s+){0,2}(?:growth|gain|rise|increase|drop|fall|decline|shortfall)\b")


def _rate(after: str, known: set) -> bool:
    """A price or a pace by something the chart does not count by: "$14 each", "45 orders an hour"."""
    m = re.match(r"(?i)\s*(?:each|apiece|(?:an?|per|every)\s+(\w+))\b", after)
    return bool(m) and (m.group(1) or "").lower() != "year" and _stem((m.group(1) or "each").lower()) not in known


def _steps(c: dict) -> bool:
    """A bridge: its bars are steps from one total to the next, and a reader adds up any of them."""
    return str(c.get("kind") or "") == "waterfall" or any(str(se.get("name")) == "base" for se in c.get("series") or [])


def _said(cl: str) -> list[tuple]:
    """The figures of a clause, a year left out; "Q4" and "3rd" are no figures."""
    return [q for q in numbers(cl) if not re.fullmatch(r"(?:19|20)\d\d", q[0].strip())]


_ENDS = CC._PREP | set("the a an and or but last this each every per now then today more less again our its their his her while when which who that so".split())


def _until_stop(after: str) -> list[str]:
    """The words that say what a figure counts: up to the first preposition, three at most."""
    out = []
    for w in re.findall(r"^\s*|[^\W\d_][\w-]*|[^\w\s]", after)[1:4] if after.strip() else []:
        if w.lower() in _ENDS or not w[0].isalpha():
            break
        out.append(w.lower())
    return out


def _unit_scale(unit) -> float | None:
    u = str(unit or "").strip()
    ar = re.search(r"(ألف|آلاف)|(مليون|ملايين)|(مليار)", u)
    if ar:
        return 1e3 if ar.group(1) else 1e6 if ar.group(2) else 1e9
    m = re.search(r"(?i)\b(thousand|million|billion)s?\b|(?:^|[$€£\s])(k|m|mm|mn|bn|b)$", u)
    return {"thousand": 1e3, "k": 1e3, "million": 1e6, "m": 1e6, "mm": 1e6, "mn": 1e6}.get((m.group(1) or m.group(2)).lower(), 1e9) if m else None


def _other_whole(after: str, topic: set) -> bool:
    """The percentage is a part of something the chart does not name."""
    m = re.match(r"\s*of\s+(?:the\s+|its\s+|our\s+|all\s+|their\s+)*([^\W\d_]\S*(?:\s+[^\W\d_]\S*)?)", after)
    got = [_stem(w) for w in _words(m.group(1))] if m else []
    return bool(got) and not set(got) & (topic | {"total", "whole", "all", "it", "them"})


def _whole(cl: str, topic: set, charts: list) -> bool:
    """A clause that names no bar speaks of the chart only when it names nobody else: "visitors in Bodo spend $90" beside
    a chart of other towns is about Bodo."""
    known = topic | _topic(*(str(x) for c in charts for x in c.get("categories") or []))
    caps = [w for w in re.findall(r"(?<=[\w,;] )[A-Z][^\W\d_]+", cl)]
    return not any(_stem(w.lower()) not in known for w in caps)


# ------------------------------------------------------------------------------------------------ a growth rate on the chart
_RATE = re.compile(r"(?i)\bCAGR\b|\bp\.?\s?a\b|\ba year\b|\bper year\b|سنويا")
_YEAR = re.compile(r"(?i)(?<!\d)((?:19|20)\d\d)(?!\d)|\b(?:fy|cy)\s?'?(\d\d)\b")


def _year(label) -> int | None:
    got = {int(m.group(1) or 2000 + int(m.group(2))) for m in _YEAR.finditer(str(label or ""))}
    return got.pop() if len(got) == 1 and not re.search(r"(?i)\b[qh][1-4]\b", str(label)) else None


def wrong_rates(charts: list, labels: list) -> list[tuple]:
    """[(label, the right one)]: a yearly growth rate written on a chart whose columns are years, when no two of its
    columns give it. "CAGR -16.6%" from 842 in 2023 to 488 in "2030 target" counts three columns as three years; over the
    seven years it is -7.5%. A chart without years is not judged."""
    out = []
    for text in labels:
        t = str(text or "").replace("\u2212", "-")
        got = [(raw, v, u) for raw, v, u in numbers(t) if u == "%"]
        if not got or not _RATE.search(t):
            continue
        rates, whole = [], None
        for c in charts:
            years = [_year(x) for x in c.get("categories") or []]
            rows = [se.get("values") or [] for se in c.get("series") or []]
            rows = [[x if isinstance(x, (int, float)) else 0 for x in r] for r in rows if len(r) == len(years)]   # a gap is no end
            if len(years) < 2 or None in years or not rows:
                continue
            for r in rows + ([[sum(x) for x in zip(*rows)]] if len(rows) > 1 else []):
                for i in range(len(r)):
                    for j in range(i + 1, len(r)):
                        if r[i] > 0 and r[j] > 0 and years[j] > years[i]:
                            rates.append(((r[j] / r[i]) ** (1 / (years[j] - years[i])) - 1) * 100)
                            whole = rates[-1] if whole is None and (i, j) == (0, len(r) - 1) else whole
        raw, v, _u = got[0]
        dec = len(raw.split(".")[1].rstrip("% ")) if "." in raw else 0
        v = -abs(v) if "-" in t.split(raw)[0][-2:] or raw.startswith("-") else abs(v)
        if rates and not any(abs(v - g) <= 0.5 * 10 ** -dec + 0.051 for g in rates):
            out.append((str(text).strip(), whole))
    return out
