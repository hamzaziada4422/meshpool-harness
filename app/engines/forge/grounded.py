"""Nothing on a slide that the sources or the request do not state (rule P29).

Daniel, round 2: the deck drew a "Target 47%" dashed line (the report gives 47% as the average, not a target), gave
the next steps owners and dates ("Plants · 29 Jan 2027", "HR · 30 Apr 2027") and dated the cover "Board meeting,
November 2026". None of it was in the report or the brief; a footnote saying "proposed" did not make it his.

    corpus = sources(brief, facts)               # the request, its attached files and the facts
    done = ground(slides, corpus, request)       # before rendering: the plan's own fields lose what is invented
    fails = check(pptx, corpus, request)         # after: a number, date or name on a slide found in neither fails

A next-steps slide without owners or dates in the sources says "Owner to confirm" or has no such column.
"""
from __future__ import annotations

import datetime as _dt
import re

from .common import candidates, failure as F, numbers

_MON = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_MNAME = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|" \
         r"oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
DATE = re.compile(r"(?i)\b(?:(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?)?" + _MNAME + r"\s+((?:19|20)\d\d)\b|"
                  r"\b(q[1-4]|h[12])\s+((?:19|20)\d\d)\b|\b((?:19|20)\d\d)\b")       # "29th of January 2027" too
_DATE_FIRST = re.compile(r"(?i)\b" + _MNAME + r"\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+((?:19|20)\d\d)\b")   # "January 29, 2027"
_ISO = re.compile(r"(?<![\d-])((?:19|20)\d\d)-(\d{1,2})-(\d{1,2})(?!\d)")                 # "2027-01-29"
_NUMERIC = re.compile(r"(?<![\d/.])(\d{1,2})([/.])(\d{1,2})\2((?:19|20)\d\d)(?!\d)")    # "29/01/2027", "29.01.2027"


def _numeric(m) -> list[tuple]:
    """The dates "a/b/yyyy" can mean: day first ("29/01/2027"), month first when day first cannot be ("01/29/2027"),
    and both when both can ("05/03/2027"), day first leading."""
    a, b, y = int(m.group(1)), int(m.group(3)), int(m.group(4))
    keys = [(y, mo, d) for d, mo in ((a, b), (b, a)) if 1 <= mo <= 12 and 1 <= d <= 31]
    return list(dict.fromkeys(keys))
ROLES = re.compile(r"\b(?:CEO|CFO|COO|CTO|CIO|CHRO|CMO|CDO|HR|PMO|Ops|Procurement|Sourcing|Purchasing|Finance team|"
                   r"Legal|Head of [A-Z][a-z]+(?: [A-Z][a-z]+)?|VP [A-Z][a-z]+|Plant managers?|Maintenance lead|"
                   r"Operations director|Steering committee|Programme office|Program office)\b")
EVENTS = re.compile(r"(?i)\b(?:board meeting|board review|board session|steering committee(?: meeting)?|town hall|"
                    r"off-?site|workshop|kick-?off(?: meeting)?|annual general meeting|investor day|"
                    r"(?:management|leadership|executive) (?:meeting|committee|offsite)|ExCo)\b")
GOALS = re.compile(r"(?i)\b(?:targets?|goals?)\b")
ACRONYM = re.compile(r"\b[A-Z]{2,5}s?\b")
_GOAL_FIG = re.compile(r"\d|\b(?:by|in|for)\s+(?:FY)?20\d\d\b")


def _goal_with_figure(t: str):
    """A target or goal the page sets: the word with a figure or a year beside it ("a 15% margin target", "targets
    $2B by 2027"). "The platform the margin programme targets" sets nothing and is not flagged."""
    for m in GOALS.finditer(t or ""):
        near = t[max(0, m.start() - 15):m.end() + 35]      # "a 15% margin target", "targets $2B by 2027"
        if _GOAL_FIG.search(near):
            return m
    return None
# measures, units and deal vocabulary every finance reader knows: a CAGR worked out from the facts' own years is a
# measure, not a name the sources must contain (live bank deck: "the name 'CAGR' is in neither the sources ...")
COMMON_TERMS = {"CAGR", "EBITDA", "EBIT", "EBITA", "EV", "IRR", "MOIC", "LTM", "NTM", "YOY", "YTD", "QOQ", "EPS",
                "ROIC", "ROE", "ROA", "ROCE", "FCF", "NPV", "WACC", "DCF", "LBO", "KPI", "KPIS", "AUM", "TAM", "SAM",
                "SOM", "NAV", "ARR", "MRR", "GMV", "ARPU", "LTV", "CAC", "CAPEX", "OPEX", "USD", "EUR", "GBP", "EGP",
                "SAR", "AED", "GDP", "CPI", "FY", "PP", "BP", "BPS", "TSA", "SPA", "LOI", "NDA", "CIM", "VDR", "IPO",
                "PE", "VC", "HQ", "US", "UK", "EU", "ESG", "PMI", "SG", "NWC", "DSO", "DPO", "DIO", "COGS", "P", "L",
                "BUY", "SELL", "HOLD", "ADD"}   # an equity rating is a verdict, not a name (0.0.37 Edita initiation)
_NEUTRAL = re.compile(r"(?i)^(?:owner to confirm|to confirm|tbc|to be confirmed)$")
_OWN_CUE = r"(?:owner|owns|owned by|responsible|accountable|leads?|led by|sponsor)"
_ROLE_NOTE = re.compile(r"(?i)\b(?:owners?|dates?|timings?|deadlines?)\b[^.]{0,60}\b(?:proposed|confirm\w*|illustrative|"
                        r"indicative|placeholders?)\b")
_FOLLOW = r"(?:gate|review|meeting|deadline|milestone|checkpoint|board|decision)"


def today() -> _dt.date:
    import os
    v = os.environ.get("MH_TODAY")                       # tests pin the date
    return _dt.date.fromisoformat(v) if v else _dt.date.today()


def sources(brief: str, facts: list | None = None) -> str:
    """Everything the deck may state: the request with its attached files, and the facts (research included)."""
    return str(brief or "") + "\n" + "\n".join(str(f.get("text") or "") for f in facts or [] if isinstance(f, dict)
                                          and not f.get("agent_asserted"))


def request_of(brief: str) -> str:
    return str(brief or "").split("\n--- ", 1)[0]


def _norm(t: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9%.$€£ ]+", " ", str(t or "").lower())).strip()


def _month(name: str) -> int:
    return _MON.index(name.lower()[:3]) + 1


def _dates(text: str, every: bool = False) -> list[tuple[str, tuple]]:
    """(as written, key) for each date: key (y, m, d), (y, m, None), (y, 'q3'), or (y, None, None) for a year. A
    numeric date that reads both ways ("05/03/2027") gives its day-first key, or with every=True both (what the sources
    may mean). The user's dates in ISO form, as 29/01/2027 and as "29th of January 2027" are whole dates too."""
    out = []
    t = str(text or "")
    for m in _ISO.finditer(t):
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            out.append((m.group(0), (y, mo, d)))
            t = t.replace(m.group(0), " ", 1)
    for m in _NUMERIC.finditer(t):
        keys = _numeric(m)
        if keys:
            out += [(m.group(0), k) for k in (keys if every else keys[:1])]
            t = t.replace(m.group(0), " ", 1)
    for m in _DATE_FIRST.finditer(t):
        out.append((m.group(0), (int(m.group(3)), _month(m.group(1)), int(m.group(2)))))
    t = _DATE_FIRST.sub(" ", t)
    for m in DATE.finditer(t):
        if m.group(3):
            out.append((m.group(0), (int(m.group(3)), _month(m.group(2)), int(m.group(1)) if m.group(1) else None)))
        elif m.group(5):
            out.append((m.group(0), (int(m.group(5)), m.group(4).lower())))
        elif m.group(6):
            out.append((m.group(0), (int(m.group(6)), None, None)))
    return out


class Known:
    """What the sources state: their dates, numbers and words, plus today's month (a cover is dated today)."""

    def __init__(self, corpus: str, request: str = "", when: _dt.date | None = None):
        self.text = _norm(corpus)
        self.request = _norm(request)
        self.raw = str(corpus or "")
        d = when or today()
        self.dates = {k for _, k in _dates(corpus, every=True)}
        self.dates |= {(d.year, d.month, None), (d.year, d.month, d.day), (d.year, None, None)}
        self.years = {k[0] for k in self.dates}
        self.months = {(k[0], k[1]) for k in self.dates if len(k) == 3 and k[1]}
        self.quarters = {(k[0], k[1]) for k in self.dates if len(k) == 2}
        self.year_now = d.year                          # "Q3" with no year in a request made in December 2026 is
        self.bare_q = {m.lower() for m in re.findall(   # Q3 2026 (or 2025): a results deck names the quarter in full
            r"(?i)\b([qh][1-4])\b(?!\s*(?:fy\s*)?'?\d{2})", str(corpus or "") + " " + str(request or ""))}
        self.nums = []
        for _, v, u in numbers(corpus):
            self.nums += candidates(abs(v), u)

    def date_ok(self, key: tuple) -> bool:
        if len(key) == 2:                                 # a quarter or a half: stated, or a month inside it
            y, q = key
            if (y, q) in self.quarters:
                return True
            if q.lower() in self.bare_q and y in (self.year_now, self.year_now - 1):
                return True
            n = int(q[1])
            span = range(3 * n - 2, 3 * n + 1) if q[0] == "q" else range(6 * n - 5, 6 * n + 1)
            return any((y, m) in self.months for m in span)
        y, m, d = key
        if m is None:
            return y in self.years
        if d is None:
            return (y, m) in self.months
        return (y, m, d) in self.dates

    def word_ok(self, w: str) -> bool:
        n = _norm(w)
        if not n:
            return True
        stem = re.sub(r"s$", "", n)
        return bool(re.search(r"(?<![a-z0-9])" + re.escape(stem) + r"s?(?![a-z0-9])", self.text))

    def owner_ok(self, owner: str) -> bool:
        """An owner the request names, or one the sources tie to a task ("the CFO owns the case")."""
        o = _norm(owner)
        if not o or _NEUTRAL.match(owner.strip()):
            return True
        if re.search(r"(?<![a-z0-9])" + re.escape(o) + r"(?![a-z0-9])", self.request):
            return True
        pat = (r"(?i)(?:" + _OWN_CUE + r")\W+(?:\w+\W+){0,4}?" + re.escape(owner.strip()) + r"\b|\b" +
               re.escape(owner.strip()) + r"\W+(?:\w+\W+){0,3}?" + _OWN_CUE)
        return bool(re.search(pat, self.raw))

    def number_ok(self, raw: str, v: float, u: str, extra: list[float]) -> bool:
        m = re.search(r"\.(\d+)", raw)
        half = 0.5 * 10 ** -(len(m.group(1)) if m else 0) + 1e-9
        for c in candidates(abs(v), u):
            scale = c / abs(v) if v else 1.0
            for k in self.nums + extra:
                if abs(c - k) <= max(half * scale, 0.006 * abs(k)):
                    return True
        return False


def _strip_dates(text: str, known: Known) -> str:
    """The text without the dates the sources do not give: "Business case written by 29 Jan 2027" reads "Business
    case written"; "review the scale-up at a June 2027 gate" reads "review the scale-up at a gate"."""
    t = str(text or "")
    for raw, key in _dates(t):
        if known.date_ok(key) or re.fullmatch(r"(?:19|20)\d\d", raw.strip()) and key[0] in known.years:
            continue
        esc = re.escape(raw)
        if re.search(esc + r"\s+" + _FOLLOW, t, re.I):
            t = re.sub(r"\s*" + esc, "", t, count=1)
        else:
            t = re.sub(r"(?i),?\s*\b(?:by|on|in|from|before|after|until|due|at|starting|start(?:s|ing)? in)?\s*"
                       r"(?:the\s+|a\s+|end of\s+|early\s+|mid-?\s*|late\s+)?" + esc, "", t, count=1)
    t = re.sub(r"\s{2,}", " ", t)
    t = re.sub(r"\s+([,.;:)])", r"\1", t)
    return re.sub(r"^[\s,;:]+|[\s,;:]+$", "", t)


def _walk_charts(s):
    for c in [s.get("chart")] + list(s.get("charts") or []) + [p.get("chart") for p in s.get("parts") or []
                                                                 if isinstance(p, dict)]:
        if isinstance(c, dict):
            yield c


def ground(slides: list, corpus: str, request: str = "", when: _dt.date | None = None) -> list[str]:
    """The plan's own fields lose what the sources and the request do not give: a chart target, the owner and the
    date of a next step, a dated milestone, the occasion on the cover. Returns what was changed, in plain words."""
    known = Known(corpus, request, when)
    goals = bool(GOALS.search(corpus or ""))
    done: list[str] = []
    d = when or today()
    for n, s in enumerate(slides, 1):
        if not isinstance(s, dict):
            continue
        for c in _walk_charts(s):
            if c.get("target") is None:
                continue
            lab = str(c.get("target_label") or "")
            if lab and not GOALS.search(lab):             # the plan's own words for the line ("All-plant average 47%")
                continue
            v = c["target"]
            num = f"{v:g}" if isinstance(v, (int, float)) else str(v)
            if goals and re.search(r"(?i)\b(?:targets?|goals?)\b\W+(?:[\w.,]+\W+){0,6}?" + re.escape(num) + r"\b|\b" +
                                   re.escape(num) + r"\b\W*(?:%|percent)?\W+(?:[\w.,]+\W+){0,4}?(?:targets?|goals?)\b",
                                   corpus or ""):
                continue                                  # a target the sources set, at that value
            c.pop("target", None)
            c.pop("target_label", None)
            done.append(f"slide {n}: dropped a target line the sources do not give")
        arch = s.get("archetype")
        if arch == "cover" and s.get("date"):
            dt = str(s["date"])
            ev = EVENTS.search(dt)
            if ev and not known.word_ok(ev.group(0)):
                dt = re.sub(r"^[\s,;:]+", "", dt.replace(ev.group(0), "", 1))
            dt = _strip_dates(dt, known) or f"{d:%B %Y}"
            if not re.search(r"\d", dt):
                dt = f"{d:%B %Y}"
            if dt != s["date"]:
                done.append(f"slide {n}: cover date '{s['date']}' is now '{dt}'")
                s["date"] = dt
        if arch not in ("closing", "next_steps"):
            continue
        removed = False
        for k in ("title", "decision", "subtitle"):
            if isinstance(s.get(k), str):
                new = _strip_dates(s[k], known)
                if new != s[k]:
                    s[k], removed = new, True
        for st in [x for x in s.get("steps") or [] if isinstance(x, dict)]:
            if st.get("owner") and not known.owner_ok(str(st["owner"])):
                st.pop("owner")
                removed = True
            tm = str(st.get("timing") or "")
            if tm and (any(not known.date_ok(k) for _, k in _dates(tm)) or EVENTS.search(tm)):
                st.pop("timing")
                removed = True
            for k in ("action", "detail"):
                if isinstance(st.get(k), str):
                    new = _strip_dates(st[k], known)
                    if new != st[k]:
                        st[k], removed = new, True
            if isinstance(st.get("milestones"), list):
                ms = [_strip_dates(m, known) if isinstance(m, str) else m for m in st["milestones"]]
                if ms != st["milestones"]:
                    removed = True
                st["milestones"] = [m for m in ms if not isinstance(m, str) or len(m.split()) >= 2]
        g = s.get("gate")
        if isinstance(g, dict):
            if g.get("date") and any(not known.date_ok(k) for _, k in _dates(str(g["date"]))):
                g.pop("date")
                removed = True
            if isinstance(g.get("text"), str):
                g["text"] = _strip_dates(g["text"], known)
        if removed:
            done.append(f"slide {n}: owners and dates the sources do not give were taken out of the next steps")
            if isinstance(s.get("footnotes"), list):
                s["footnotes"] = [t for t in s["footnotes"] if not _ROLE_NOTE.search(str(t))]
    return done


# ------------------------------------------------------------------ a deck with no source file
# First-hour run, 0.0.18: "make a 5-slide deck about X" with no file. The writer filled the slides with market figures
# and cited a "Market Research Report 2034" nobody gave; P29 flagged them, the rewrites kept them, the deck shipped
# with them unmarked (a year in a source line is not checked), and the reply said "I made none up". With no file to
# take figures from, a figure the request, a cited web source (research facts carry their link) and the verified calcs
# do not give is labelled illustrative on its slide, and a source line that names a document nobody gave reads
# "Illustrative figures" instead. The engine's answer names those slides, so the reply can say so.
ILLUSTRATIVE = "Illustrative figures, not from a file you gave or a cited source"
_ILLUSTRATIVE_RE = re.compile(r"(?i)\billustrative figures\b|\bnot from a file you gave or a cited source\b")
_UNSEEN = {"notes", "prov", "title_prov", "id", "node", "archetype", "layout", "look", "icon", "tags", "calcs",
           "options", "section", "section_no", "tracker", "highlight_categories", "decimals", "kind", "type", "unit",
           "fixed", "rank", "source", "footnotes", "_design", "evidence", "storyline"}
_PAGE_IGNORE = re.compile(r"^(19|20)\d{2}$|^[0-9]{1,2}$")       # years and small ordinals, as P29 reads the page


def _visible(x, key: str = ""):
    """(text, None) for every string a slide shows, and (value, unit) for every plotted chart value."""
    if isinstance(x, dict):
        if isinstance(x.get("series"), list) and ("categories" in x or "kind" in x):      # a chart
            unit = str(x.get("unit") or "")
            u = "%" if "%" in unit else ""
            for se in x["series"]:
                for v in (se.get("values") or []) if isinstance(se, dict) else []:
                    if isinstance(v, (int, float)) and not isinstance(v, bool) and v:
                        yield v, u
            for k, v in x.items():
                if k not in ("series",) and k not in _UNSEEN:
                    yield from _visible(v, k)
            return
        for k, v in x.items():
            if k not in _UNSEEN:
                yield from _visible(v, k)
    elif isinstance(x, list):
        for v in x:
            yield from _visible(v, key)
    elif isinstance(x, str) and x.strip():
        yield x, None


def has_sources(brief: str) -> bool:
    """The request comes with something to take figures from: an attached file (engine._brief adds each under a
    "--- name ---" line) or a Facts section the user wrote. Without either, label_unsourced applies."""
    b = str(brief or "")
    return "\n--- " in b or bool(re.search(r"(?im)^\W*facts\W*$", b))


def _calc_values(s: dict) -> list[float]:
    out = []
    for c in s.get("calcs") or []:
        if isinstance(c, dict):
            for _, v, u in numbers(str(c.get("value") or "")):
                out += candidates(abs(v), u)
    return out


def source_named(text: str, known: Known) -> bool:
    """A source line the sources back: its words are in the request or the facts (a cited web page's title or link),
    and any year in it is one they give. "Market Research Report 2034" with nothing behind it is not."""
    t = str(text or "").strip()
    if not t or _ILLUSTRATIVE_RE.search(t):
        return True
    for _, key in _dates(t):
        if not known.date_ok(key):
            return False
    words = [w for w in re.findall(r"[a-z]{4,}", t.lower()) if w not in ("from", "with", "based", "data", "source",
                                                                          "sources", "analysis", "estimates")]
    if not words:
        return True
    return sum(1 for w in words if known.word_ok(w)) >= 0.6 * len(words)


def _derived(seen: list, known: Known, extra: list, rounds: int = 3) -> set[int]:
    """The figures (indexes into seen) that are arithmetic on the slide's given figures: a sum or a difference of two
    of them, then of those, and a percentage (a share or a growth rate) of two of those (p3 battery: the user's own
    bridge 120, +18, +22, -6, -4 had its "$40m" from price and volume and its "+25%" flagged, and the slide said
    "Illustrative figures, not from a file you gave" about the user's numbers). Only figures on the same slide
    combine, and only a figure written as a percentage can be a ratio, so a figure nothing gives stays unsourced."""
    def pct(raw, u):
        return "%" in str(raw) or str(u) in ("%", "pp")
    good = {i for i, (raw, v, u) in enumerate(seen) if known.number_ok(raw, v, u, extra)}

    def hit(i, pool):
        raw, v, u = seen[i]
        m = re.search(r"\.(\d+)", str(raw))
        half = 0.5 * 10 ** -(len(m.group(1)) if m else 0) + 1e-9      # "36%" is 40 of 110 rounded
        return any(abs(c - k) <= max(half * (c / abs(v) if v else 1.0), 0.006 * k)
                   for c in candidates(abs(v), u) for k in pool)
    for _ in range(rounds):
        vals = sorted({abs(seen[i][1]) for i in good if seen[i][1] and not pct(seen[i][0], seen[i][2])})[:40]
        sums = {x for i, a in enumerate(vals) for b in vals[i + 1:] for x in (a + b, b - a) if x > 0}
        ratios = {x for i, a in enumerate(vals) for b in vals[i + 1:]
                  for x in (a / b * 100, (b / a - 1) * 100, (1 - a / b) * 100) if x > 0}
        shares = sorted({abs(seen[i][1]) for i in good if seen[i][1] and pct(seen[i][0], seen[i][2])})[:40]
        # the rest of a whole and shares added up: "42%" beside a sourced 58% held by the top three, and 58% from
        # their 24%, 21% and 13% (0.0.44 audit: "42 and 42% are not from a file you gave")
        ratios |= {100 - a for a in shares if 0 < a < 100}
        ratios |= {a + b for i, a in enumerate(shares) for b in shares[i + 1:] if a + b <= 100}
        grown = {i for i, (raw, v, u) in enumerate(seen) if i not in good and v
                 and hit(i, ratios if pct(raw, u) else sums)}
        if not grown:
            break
        good |= grown
    return good


def _raw_list(raws: list[str], most: int = 4) -> str:
    xs = list(dict.fromkeys(r.strip() for r in raws if str(r).strip()))
    if len(xs) <= most:
        return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]
    return ", ".join(xs[:most]) + f" and {len(xs) - most} more"


def mixed_note(bad: list[tuple[str, bool]], named: bool) -> str:
    """The footnote of a slide where some figures trace to the request or a cited source and some do not: which are
    illustrative, said once, and where the rest come from (p3 battery, the Mekko: "Illustrative figures, not from a
    file you gave or a cited source" under a source line that cited Euromonitor, Ken Research and Mordor)."""
    rest = "The other figures are from the sources named." if named else "The other figures are from the request."
    if bad and all(chart for _, chart in bad):
        return f"The chart's values are not from a file you gave or a cited source. {rest}"
    raws = [raw for raw, _ in bad]
    one = len(dict.fromkeys(raws)) == 1
    return (f"{_raw_list(raws)} {'is' if one else 'are'} not from a file you gave or a cited source. {rest}")


def label_unsourced(slides: list, corpus: str, request: str = "", when: _dt.date | None = None,
                    mixed: list | None = None) -> list[int]:
    """For a deck with no source file: the slides (1-based) whose figures nothing gives are labelled. When no figure
    of a slide traces to the request or a cited source, it gets the ILLUSTRATIVE footnote and an invented source line
    becomes "Illustrative figures"; when some do, the footnote says which figures are not sourced and the source line
    stays (mixed_note), and the slide is added to `mixed`. Returns every labelled slide."""
    known = Known(corpus, request, when)
    out = []
    for n, s in enumerate(slides, 1):
        if not isinstance(s, dict) or s.get("fixed"):
            continue
        extra = _calc_values(s)
        seen = []                                     # (raw, value, unit) of every figure the slide shows
        chart = []                                    # ... and whether it is a plotted chart value
        for item, unit in _visible(s):
            if unit is None:
                got = [(raw, v, u) for raw, v, u in numbers(item, _PAGE_IGNORE)]
                seen += got
                chart += [False] * len(got)
            else:
                seen.append((f"{item:g}", float(item), unit))
                chart.append(True)
        good = _derived(seen, known, extra)
        bad = [(raw, chart[i]) for i, (raw, v, u) in enumerate(seen) if i not in good]
        if not bad:                                   # every figure is given: the slide stays as written
            continue
        src = s.get("source")
        src_text = src.get("text") if isinstance(src, dict) else src if isinstance(src, str) else ""
        named = bool(src_text) and source_named(src_text, known)
        notes = s.get("footnotes") if isinstance(s.get("footnotes"), list) else []
        notes = [t for t in notes if not _ILLUSTRATIVE_RE.search(str(t))]   # one label, written again below
        if good:                                      # some figures trace to a source: say which do not
            s["footnotes"] = notes + [mixed_note(bad, named)]
            if mixed is not None:
                mixed.append(n)
        else:
            if src_text and not named:                # it cites what nobody gave for figures nobody gave
                s["source"] = {"text": "Illustrative figures", "prov": []} if isinstance(src, dict) \
                    else "Illustrative figures"
            s["footnotes"] = notes + [ILLUSTRATIVE]
        out.append(n)
    return out


def labelled(slide_texts: list[str]) -> bool:
    """The slide says its figures are illustrative (label_unsourced's footnote or source line)."""
    return any(_ILLUSTRATIVE_RE.search(t or "") for t in slide_texts)


# ------------------------------------------------------------------ P29 on the built file
_SKIP = ("Firm", "ov_SectionNo")


def _slide_numbers(prov: dict, n: int) -> list[float]:
    """Numbers the render traced to a calc (verified arithmetic on the facts) on this slide."""
    out = []
    for e in (prov or {}).get(str(n), []) or []:
        if re.match(r"^(?:S\d+)?C\d+$|^calc$", str(e.get("prov") or "")):
            for _, v, u in numbers(str(e.get("text") or "")):
                out += candidates(abs(v), u)
    return out


def check(path: str, corpus: str, request: str = "", provenance: dict | None = None,
          when: _dt.date | None = None) -> list[dict]:
    """P29: every number, date and name on a slide is in the sources or the request."""
    from pptx import Presentation
    known = Known(corpus, request, when)
    goals = bool(GOALS.search(corpus or ""))
    out = []
    ignore = re.compile(r"^(19|20)\d{2}$|^[0-9]{1,2}$")
    prov = (provenance or {}).get("slides", provenance or {}) if isinstance(provenance, dict) else {}
    for n, sl in enumerate(Presentation(path).slides, 1):
        bad: list[str] = []
        texts = [(sh.name or "", sh.text_frame.text) for sh in sl.shapes if sh.has_text_frame
                 and sh.text_frame.text.strip() and (sh.name or "") not in _SKIP
                 and not re.fullmatch(r"(?:ov_)?role_numeral_\d+|ov_CoverSecNo\d+", sh.name or "")]
        for sh in sl.shapes:
            if getattr(sh, "has_table", False) and sh.has_table:
                texts += [("table", c.text) for r in sh.table.rows for c in r.cells if c.text.strip()]
        found = []
        for _, t in texts:
            found += numbers(t, ignore)
        extra = _slide_numbers(prov, n)
        vals = [abs(v) for _, v, _ in found]
        derived = [abs(a - b) for a in vals for b in vals] + [a / b for a in vals for b in vals if b] + \
            [a + b for a in vals for b in vals]
        lab = labelled([t for _, t in texts])          # the slide says its figures are illustrative (no source file)
        for raw, v, u in found:
            if not lab and not known.number_ok(raw, v, u, extra + derived):
                bad.append(f"the number '{raw.strip()}'")
        for name, t in texts:
            for raw, key in _dates(t):
                if not known.date_ok(key) and not (len(key) == 3 and key[1] is None and name == "Source"):
                    bad.append(f"the date '{raw}'")
            if re.fullmatch(r"When\d+", name):            # a next step's owner cell: someone the sources name
                for part in [p.strip() for p in t.split("·")]:
                    if part and not _dates(part) and not known.owner_ok(part):
                        bad.append(f"the owner '{part}'")
            for m in ROLES.finditer(t):
                if not known.word_ok(m.group(0)):
                    bad.append(f"the name '{m.group(0)}'")
            for m in EVENTS.finditer(t):
                if not known.word_ok(m.group(0)):
                    bad.append(f"the occasion '{m.group(0)}'")
            if not goals:
                m = _goal_with_figure(t)
                if m:
                    bad.append(f"a '{m.group(0)}' the sources do not set")
            for m in ACRONYM.finditer(t if name != "Source" else ""):   # the source line names where facts came
                if m.group(0).rstrip("s").upper() in COMMON_TERMS or m.group(0).upper() in COMMON_TERMS:
                    continue
                if not known.word_ok(m.group(0)) and not ROLES.fullmatch(m.group(0)):
                    bad.append(f"the name '{m.group(0)}'")
        bad = list(dict.fromkeys(bad))
        if bad:
            out.append(F("P29", "invented", f"Slide {n}: {', '.join(bad[:10])} {'is' if len(bad) == 1 else 'are'} in "
                         "neither the sources nor the request. Take it out, or use neutral wording (\"Owner to "
                         "confirm\") when the sources do not say.", slide=n, measured=len(bad), limit=0,
                         fix_scope="content"))
    return out
