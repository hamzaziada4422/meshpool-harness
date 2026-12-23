"""P14: does the text of a chart page misquote its chart?

The rule used to stop every figure the chart does not hold. On finished pages that is mostly wrong: a cost, a head count, a
target or a forecast from another fact stands beside the chart on purpose (24 of 30 findings on the twelve test decks), and
the engine moved such sentences to the footnotes or asked a model to write the page again. It also passed real misquotes:
"the depot causes 73%" beside a bar of 58%, because 73 is 58 plus 15.

misquotes() stops a figure only when the text says it of the chart. Either
  - the clause names one bar (or period) of the chart, in the chart's own unit, and the figure is not that bar's
    value, its share, or what is left of the total;
  - or the clause gives a total of what the chart measures, or sets its bars against each other, and the figure
    cannot be read off the chart.
Either way the text and the chart must be about the same thing: they cite the same fact, or share the measure's name. A
limit, an aim, a forecast and another source's estimate are never quotes of a chart."""
from __future__ import annotations

import re

from .common import SCALE, numbers

_NOT_A_QUOTE = re.compile(
    r"(?i)\b(?:more than|less than|fewer than|over|under|above|below|at least|at most|up to|passed|passes|exceed\w*|top(?:s|ped)?|"
    r"cap(?:ped)?|limit|ceiling|floor|threshold|minimum|maximum|would|could|should|may|might|aim\w*|target\w*|goal|plan(?:s|ned)?|budget\w*|"
    r"forecast\w*|project(?:s|ed|ion|ions)|expect\w*|estimate\w*|alternative|assum\w*|if|unless|until|benchmark\w*|median|average|typical|"
    r"peers?|rivals?|competitors?|industry|survey\w*)\b|(?:أكثر من|أقل من|حوالي|هدف|نتوقع)")
_ABOUT = re.compile(r"(?i)(?:\b(?:about|around|roughly|nearly|almost|some|close to|circa|approximately)|~)\s*\S{0,4}$")
# words that set one bar against another, or against a total: the figure is then a difference, a change or a sum
_AGAINST = re.compile(
    r"(?i)\b(?:than|ahead|behind|gap|difference|between|from|versus|vs|against|compared|rose|rise\w*|grew|grow\w*|fell|fall\w*|up|down|by|"
    r"add(?:s|ed)?|lost|loses?|gain\w*|cut\w*|sav\w+|drop\w*|increase\w*|decrease\w*|declin\w*|climb\w*|jump\w*|change\w*|total\w*|sum|"
    r"combined|together|premium|discount|step\w*|uplift|improve\w*|growth|swing|spread|both|all|each|every|times|double\w*|half|halv\w*|cumulative|more|less|fewer|higher|lower|extra|new|of the|per|since|tripl\w*|quadrupl\w*)\b")
_JOIN = {"in", "of", "a", "an", "at", "on", "by", "to", "is", "or", "as", "per", "last", "this"}
_TOTAL = re.compile(r"(?i)\b(?:total\w*|overall|altogether|combined|in all|sum|adds? up|group)\b|(?:إجمالي|مجموع)")
_GENERIC = {"other", "others", "total", "plan", "today", "now", "before", "after", "base", "target", "current", "average", "all", "start",
            "end", "rest", "high", "low", "new", "old", "yes", "no", "actual", "budget", "forecast", "value", "share", "series"}
_DATED = re.compile(r"(?i)^(?:fy\s?|cy\s?)?(?:19|20)?\d\d\s?[aefpb]?$|^(?:q[1-4]|h[12])\b|^(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*\b")
_STOP = {"the", "and", "for", "per", "from", "with", "into", "that", "this", "its", "our", "are", "was", "has", "have", "each", "year", "years",
         "month", "months", "week", "day", "percent", "million", "thousand", "billion", "chart", "value", "series", "usd", "eur"}


def _words(t) -> list:
    return re.findall(r"[^\W\d_][^\W_]*|\d[\d.]*", str(t or "").lower())


def _stem(w: str) -> str:
    if re.match(r"[\u0600-\u06ff]", w):                     # an Arabic word by its firm letters: "الزوار" and "زائر"
        return re.sub(r"[اأإآويىئؤءةًٌٍَُِّْ]", "", re.sub(r"(?:ين|ون|ات|ان)$", "", re.sub(r"^(?:وال|بال|لل|ال)", "", w))) or w
    for suf in ("ings", "ing", "ies", "es", "ed", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 4:
            return w[: -len(suf)]
    return w.rstrip("s") if len(w) > 3 else w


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
    if re.search(r"[$€£]", unit) or re.search(r"\b(?:EGP|USD|EUR|GBP|SAR|AED)\b", unit):
        out.add("amount")
    return out or {"plain"}


def clauses(text: str) -> list[str]:
    """The text in the pieces that say one thing: cut at a stop, at a comma, and at an "and" or a contrast with a figure
    of its own on either side ("ice holds 68% and groundwater 30%"). A short opening stays with what it opens ("In 2025,
    output reached ...")."""
    out = []
    for s in re.split(r"(?<!\d)[.;:\n؛]|[.;:؛](?!\d)|\s[-–—]\s|[()]", re.sub(r"\*\*", "", text or "")):
        cur = ""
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


def _named(cats: list, clause: str) -> list[int]:
    """The categories the clause names. A longer name wins over one inside it ("North coast" over "North")."""
    low = " " + " ".join(_words(clause)) + " "
    hits = []
    for i, c in enumerate(cats):
        w = _words(c)
        if not w or len("".join(w)) < 3 or " ".join(w) in _GENERIC or re.fullmatch(r"[\d.]+", "".join(w)) and not _DATED.match(str(c).strip()):
            continue
        name = " ".join(w)
        if f" {name} " in low or f" {name}s " in low:
            hits.append((i, name))
    return [i for i, a in hits if not any(a != b and f" {a} " in f" {b} " for _j, b in hits)]


def _agree(raw: str, v: float, u: str, held, rel: float) -> bool:
    m = re.search(r"\d[\d,]*(?:\.(\d+))?", raw)
    half = 0.5 * 10 ** -(len(m.group(1)) if m and m.group(1) else 0) + 1e-9
    s = SCALE.get(u, 1)
    ways = [(1.0, half)] + [(s / k, half * s / k) for k in (1, 1e3, 1e6, 1e9)] if u not in ("%", "pp") else [(1.0, half), (0.01, half / 100)]
    v = abs(v)
    return any(abs(v * k - d) <= max(h, rel * max(v * k, d)) for d in map(abs, held) for k, h in dict.fromkeys(ways))


def _of_bar(c: dict, i: int) -> list[float]:
    """What a reader may say of one bar: its values, their sum, each one's share, what is left of the whole."""
    rows = [se.get("values") or [] for se in c.get("series") or []]
    out = []
    for r in rows:
        if i < len(r) and isinstance(r[i], (int, float)):
            nums = [abs(x) for x in r if isinstance(x, (int, float))]
            t = sum(nums)
            out += [r[i]] + ([r[i] / t * 100, t, t - r[i], 100 - r[i] / t * 100] if t and len(nums) > 2 else [])
    col = [r[i] for r in rows if i < len(r) and isinstance(r[i], (int, float))]
    if len(col) > 1 and sum(col):
        out += [sum(col)] + [v / sum(col) * 100 for v in col]
    return out


def misquotes(charts: list, texts: list, ignore=None, agreement: dict | None = None, about: str = "") -> list[tuple]:
    """[(figure as written, value, unit)]. charts: as measure() reads them, and "ids", the facts each
    cites. texts: each a string, or (string, the facts it cites or None when that is not known). about: the chart's own
    heading and subtitle."""
    from .validate_pptx import _benchmark, _chart_holds, _measures, _ranges
    charts = [c for c in charts if any(se.get("values") for se in c.get("series") or [])]
    if not charts:
        return []
    A = agreement or {}
    rel = A.get("rel_tolerance", 0.006)
    derived = [x for x in _chart_holds(charts, True, ignore)[0]]
    spans = _ranges(charts)
    names = [str(se.get("name") or "") for c in charts for se in c.get("series") or []]
    topic = _topic(about, *names)
    chart_ids = {i for c in charts for i in c.get("ids") or []}
    kinds = set().union(*(_kinds(c, about) for c in charts))
    labels = {_stem(w) for c in charts for f in [about, *(c.get("formats") or [])] for w in _words(f)}   # "GW" too
    measures = _measures(" ".join([about, *names]))
    out, bench = [], set()
    pairs = [(t if isinstance(t, tuple) else (t, None)) for t in texts]
    for t, _ids in pairs:
        bench |= {q[0] for q in numbers(str(t or ""), ignore) if _benchmark(str(t), q[0])}
    for text, ids in pairs:
        same = set(ids or ()) & chart_ids
        cited = None if not ids or not chart_ids else False if not same else True if same == set(ids) else None
        before = False
        for cl in clauses(str(text or "")):
            figs = numbers(cl, ignore)
            if not figs or cited is False:
                continue
            words = _topic(cl)
            shared = bool(words & topic) or before and len(_words(cl)) <= 3   # "the UAE has 150 companies and Egypt 130"
            before = shared
            said = _measures(cl)
            if said and measures and not said & measures:
                continue                                   # it names another measure: context, not a quote
            hits = [(c, i) for c in charts for i in _named(c.get("categories") or [], cl)]
            dated = bool(hits) and all(_DATED.match(str(c["categories"][i]).strip()) for c, i in hits)
            series = [n for n in names if len(_words(n)) and " ".join(_words(n)) not in _GENERIC and
                      f" {' '.join(_words(n))} " in f" {' '.join(_words(cl))} "]
            one = len({str(c["categories"][i]) for c, i in hits}) == 1 and not (len(names) > 1 and len(set(series)) > 1)
            plotted = [x for c in charts for se in c.get("series") or [] for x in se.get("values") or [] if isinstance(x, (int, float))]
            bar = [x for c, i in hits for x in _of_bar(c, i)]
            if hits and one and len(figs) > 1 and any(_agree(*q, bar, rel) for q in figs):
                continue                                   # "EBITDA growth of $41M adds $328M": the bar's own value is there
            both = []
            if hits and re.search(r"(?i)\band\b|\bplus\b|&|\sو", cl):       # "rate and new hotels add $80M": two bars together
                own = [x for c, i in hits for se in c["series"] for x in (se.get("values") or [])[i:i + 1] if isinstance(x, (int, float))]
                both = [a + b for a in own for b in plotted]
            for raw, v, u in figs:
                at = cl.find(raw)
                k = _kind(raw, u, cl[:max(at, 0)])
                if raw in bench or k not in kinds and not (k == "plain" and u and "amount" in kinds) or _NOT_A_QUOTE.search(cl):
                    continue
                if any(lo - 1e-9 <= abs(v) <= hi + 1e-9 for lo, hi in spans):
                    continue
                loose = 0.1 if _ABOUT.search(cl[:max(at, 0)]) else rel
                noun = {_stem(w) for w in _words(cl[at + len(raw):])[:1] if w not in _STOP and w not in _JOIN} if k == "plain" else set()
                if k == "pct" and (topic - {"share"}) and _other_whole(cl[at + len(raw):], topic | labels):
                    continue                               # "15% of ARR" beside a chart of retention
                if noun and not noun & (topic | labels) and not u and not shared:
                    continue                               # "14 staff" beside a chart of visits
                if hits and one and not (_AGAINST.search(_without(cl, hits))):
                    if (cited or shared) and (shared or not dated or cited) and not _agree(raw, v, u, bar + both, loose):
                        out.append((raw, v, u))
                elif hits and (cited or shared) or not hits and shared and (_TOTAL.search(cl) or _trend(cl, derived, rel)) and _whole(cl, topic, charts):
                    if not _agree(raw, v, u, derived + both, loose):
                        out.append((raw, v, u))
    return list(dict.fromkeys(out))


def _other_whole(after: str, topic: set) -> bool:
    """The percentage is a part of something the chart does not name."""
    m = re.match(r"\s*of\s+(?:the\s+|its\s+|our\s+|all\s+|their\s+)*([^\W\d_]\S*(?:\s+[^\W\d_]\S*)?)", after)
    got = [_stem(w) for w in _words(m.group(1))] if m else []
    return bool(got) and not set(got) & (topic | {"total", "whole", "all", "it", "them"})


def _trend(cl: str, held: list, rel: float) -> bool:
    """\"Visitors rose from 410 to 590\" beside a chart that holds 410: a statement about its two ends."""
    m = re.search(r"(?i)\bfrom\b(.*?\d.*?)\bto\b(.*?\d.*)", cl)
    ends = [numbers(g)[:1] for g in m.groups()] if m else []
    return any(_agree(*e[0], held, rel) for e in ends if e)


def _without(cl: str, hits: list) -> str:
    """The clause without the names of its bars: "18 to 29" and "Under 30" hold words that set things against each other."""
    for c, i in hits:
        cl = re.sub(re.escape(str(c["categories"][i])), " ", cl, flags=re.I)
    return cl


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
