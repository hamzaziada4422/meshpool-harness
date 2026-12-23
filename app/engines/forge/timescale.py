"""Dates in a slide's own words, read as time: "Q2-Q3 2027", "3 Aug 2026", "Month 9", "mid-2027", "الأسبوع 2".

    read("Q4 2026")      -> Span(a, b, "quarter", "cal")     a and b in days; b is the day after the last one
    read("Month 9")      -> Span(274, 274, "month", "count")  counted from the start of the plan
    read_all([...], [...]) -> a Clock: the spans of dates in order, when every one can be read and all are on one clock,
                            else None. Its read() then reads the other dates of the same slide (phases, today, rows)

Dates are read together, never one by one: "Mar 27" is a month where the slide writes "Q1 26" and a day where it writes
"Mar 5", and "Jan" after "Oct 2026" is of 2027. Nothing is drawn here. A date that cannot be read for certain is None,
and what is drawn from it says so or stays even: a guess would place a milestone on the wrong month.
"""
from __future__ import annotations

import re
from datetime import date
from typing import NamedTuple

MONTH, YEAR = 30.4375, 365.25
UNIT_DAYS = {"day": 1.0, "week": 7.0, "month": MONTH, "quarter": 3 * MONTH, "half": 6 * MONTH, "year": YEAR}


class Span(NamedTuple):
    a: float
    b: float
    unit: str
    clock: str                       # "cal": on the calendar; "count": counted from the start of the plan

    @property
    def mid(self) -> float:
        return (self.a + self.b) / 2


_MONTHS = {}
for _k, _names in enumerate((
        "january jan janvier janv januar januari enero ene gennaio janeiro يناير كانون\u00a0الثاني",
        "february feb février fevrier févr februar februari febrero febbraio fevereiro فبراير شباط",
        "march mar mars märz marz maart marzo março مارس آذار", "april apr avril avr abril abr aprile أبريل ابريل إبريل نيسان",
        "may mai mei mayo maggio maio مايو أيار", "june jun juin juni junio giugno junho يونيو يونيه حزيران",
        "july jul juillet juil juli julio luglio julho يوليو يوليه تموز", "august aug août aout augustus agosto أغسطس اغسطس آب",
        "september sep sept septembre septiembre settembre setembro سبتمبر أيلول",
        "october oct octobre oktober okt octubre ottobre outubro أكتوبر اكتوبر",
        "november nov novembre noviembre novembro نوفمبر", "december dec décembre dez dezember diciembre dic dicembre dezembro ديسمبر"), 1):
    for _n in _names.replace("\u00a0", "_").split():
        _MONTHS[_n.replace("_", " ")] = _k
_AR_MONTHS = "يناير فبراير مارس أبريل مايو يونيو يوليو أغسطس سبتمبر أكتوبر نوفمبر ديسمبر".split()
_MON = "(?:" + "|".join(sorted(map(re.escape, _MONTHS), key=len, reverse=True)) + r")(?![^\W\d_])\.?"
_Y = r"(?:1[0-9]\d\d|20\d\d|21\d\d)"
_YY = r"(?:" + _Y + r"|['’]?\d\d)"
_COUNT = {"day": r"days?|d|tag|jour|día|dia|giorno|يوم|اليوم", "week": r"weeks?|wks?|w|wk|woche|semaine|semana|settimana|أسبوع|الأسبوع|اسبوع|الاسبوع",
          "month": r"months?|mths?|m|monat|mois|mes|mese|mês|شهر|الشهر", "year": r"years?|yrs?|y|jahr|année|año|anno|ano|سنة|السنة|عام|العام"}
_QUARTER = r"(?:q|quarter|الربع|ربع|t)\s?"
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_EDGE = (("early", 0.0, 1 / 3), ("start of", 0.0, 0.0), ("beginning of", 0.0, 0.0), ("mid", 1 / 3, 2 / 3), ("late", 2 / 3, 1.0),
         ("end of", 1.0, 1.0), ("end", 1.0, 1.0))
_COUNTED = re.compile(rf"(?<![^\W\d_])({'|'.join(_COUNT.values())})(\s*)[-\u2212\u2013](\s*)(?=\d)")
_STAND_IN = 2004              # the year of a list that names none: it places the dates, and is never printed
_BARE = re.compile(rf"({_MON})\s*(\d\d)")                 # "Mar 26": March 2026, or the 26th of March
_DAYS = re.compile(rf"({_MON})\s*(?:\d|\d\d?(?:st|nd|rd|th)|\d\d?(?:st|nd|rd|th)?\s*,?\s*{_Y})")
_DASH = r"\s*(?:[-–—→]|\bto\b|\buntil\b|\bbis\b|إلى|الى)\s*"


def _year(t: str) -> int:
    n = int(re.sub(r"\D", "", t))
    return n if n > 99 else 1900 + n if n >= 70 else 2000 + n


def _month_span(y: int, m: int, k: int = 1) -> tuple[float, float]:
    y1, m1 = y + (m - 1 + k) // 12, (m - 1 + k) % 12 + 1
    return date(y, m, 1).toordinal(), date(y1, m1, 1).toordinal()


def _norm(text, flip=False) -> str:
    """The text of a date as the patterns below expect it. The sign of a count is written "~": "Day -7" and "D-7" are a
    week before the day that counts, "Day-7" is day 7 with a dash for a space (flip: the other way round)."""
    t = re.sub(r"\s+", " ", str(text if text is not None else "").translate(_DIGITS)).strip().lower().strip("()[]:., ")

    def sign(m):
        return m.group(1) + (" ~" if bool(m.group(2)) or (len(m.group(1)) == 1) != flip else " ")
    t = _COUNTED.sub(sign, t)
    return re.sub(r"^(?:by|in|from|on|until|since|ab|en|في)\s+(?=\S)", "", t)


def _one(t: str, year: int | None, yy: bool | None = None) -> Span | None:
    """One date without a dash in it. `year`: the year of a date that does not say its own; `yy`: whether "Mar 26" is a
    month of 2026 (True), a day (False) or cannot be told (None)."""
    for word, lo, hi in _EDGE:
        m = re.match(rf"{word}[\s-]+(.+)$", t)
        if m:
            s = _one(m.group(1), year, yy)
            return s and s._replace(a=s.a + (s.b - s.a) * lo, b=s.a + (s.b - s.a) * hi)

    def day(y, mo, d) -> Span | None:
        try:
            a = date(y, mo, d).toordinal()
        except ValueError:
            return None
        return Span(a, a + 1, "day", "cal")
    if m := re.fullmatch(rf"({_Y})", t):
        y = int(t)
        return Span(date(y, 1, 1).toordinal(), date(y + 1, 1, 1).toordinal(), "year", "cal")
    if m := re.fullmatch(r"(?:fy|cy)\s?'?(\d\d(?:\d\d)?)e?", t):
        y = _year(m.group(1))
        return Span(date(y, 1, 1).toordinal(), date(y + 1, 1, 1).toordinal(), "year", "cal")
    if m := re.fullmatch(rf"(?:{_QUARTER}([1-4])|([1-4])q)(?:\s*[/,]?\s*({_YY}))?", t) or \
            re.fullmatch(rf"({_Y})\s*[-/]?\s*q([1-4])", t):
        g = m.groups()
        q, y = (g[1], g[0]) if len(g) == 2 else (g[0] or g[1], g[2])
        y = _year(y) if y else year
        return Span(*_month_span(y, 3 * int(q) - 2, 3), "quarter", "cal") if y else None
    if m := re.fullmatch(rf"h([12])(?:\s*[/,]?\s*({_YY}))?", t):
        y = _year(m.group(2)) if m.group(2) else year
        return Span(*_month_span(y, 6 * int(m.group(1)) - 5, 6), "half", "cal") if y else None
    if m := re.fullmatch(rf"({_MON})\s*[,/]?\s*({_Y}|['’]\d\d)?", t):
        y = _year(m.group(2)) if m.group(2) else year
        return Span(*_month_span(y, _MONTHS[m.group(1).rstrip(".")]), "month", "cal") if y else None
    if m := re.fullmatch(rf"(?:\w{{2,9}},?\s+)?(\d\d?)(?:st|nd|rd|th|\.)?\s*(?:of\s+|de\s+)?({_MON})[\s,]*({_YY})?", t):
        y = _year(m.group(3)) if m.group(3) else year
        return day(y, _MONTHS[m.group(2).rstrip(".")], int(m.group(1))) if y else None
    if m := re.fullmatch(rf"({_MON})\s*(\d\d?)(?:st|nd|rd|th)?(?:\s*,?\s*({_Y}))?", t):
        if not m.group(3) and _BARE.fullmatch(t):
            if yy is None:
                return None
            if yy:
                return Span(*_month_span(_year(m.group(2)), _MONTHS[m.group(1).rstrip(".")]), "month", "cal")
        y = _year(m.group(3)) if m.group(3) else year
        return day(y, _MONTHS[m.group(1).rstrip(".")], int(m.group(2))) if y else None
    if m := re.fullmatch(rf"({_Y})-(\d\d?)(?:-(\d\d?))?", t):
        y, mo = int(m.group(1)), int(m.group(2))
        if not 1 <= mo <= 12:
            return None
        return day(y, mo, int(m.group(3))) if m.group(3) else Span(*_month_span(y, mo), "month", "cal")
    if m := re.fullmatch(rf"(\d\d?)\.(\d\d?)\.({_Y})", t):                  # 03.08.2026; 3/8/2026 is two dates, so neither
        return day(int(m.group(3)), int(m.group(2)), int(m.group(1))) if 1 <= int(m.group(2)) <= 12 else None
    for unit, words in _COUNT.items():
        if m := re.fullmatch(rf"(?:{words})\s?(~?)\+?\s?(\d{{1,4}}(?:\.\d+)?)", t):
            v = float(m.group(2)) * UNIT_DAYS[unit] * (-1 if m.group(1) else 1)
            return Span(max(0.0, v - YEAR) if unit == "year" and v > 0 else v, v, unit, "count")     # year 2 is all of it, month 9 its end
    return None


def read(text, year: int | None = None, yy: bool | None = None, flip: bool = False) -> Span | None:
    """The span of time a date names, or None when it cannot be read for certain."""
    t = _norm(text, flip)
    if not t or len(t) > 60:
        return None
    s = _one(t, year, yy)
    if s:
        return s
    if m := re.fullmatch(rf"({_Y})\s*/\s*(\d\d)", t):                       # a financial year, 2026/27
        a, b = _one(m.group(1), None), _one(str(int(m.group(1)) + 1), None)
        return Span(a.mid, b.mid, "year", "cal") if a and b and int(m.group(2)) == (int(m.group(1)) + 1) % 100 else None
    if m := re.fullmatch(rf"({_Y})\s*[-–]\s*(\d\d)", t):                    # 2026-28; 2027-03 was read as a month above
        t = f"{m.group(1)}-{m.group(1)[:2]}{m.group(2)}"
    parts = re.split(_DASH, t)
    if len(parts) != 2 or not all(parts):
        return None
    lo, hi = parts
    b = _one(hi, year, yy)
    if b is None:                                          # "Months 1-3", "Weeks 1-2", "Mar 26-28": the number alone after the dash
        m = re.match(r"(\D+)\d", lo)
        yy = False if _BARE.fullmatch(lo) else yy
        b = _one(m.group(1).replace("~", "") + hi, year, yy) if m and re.fullmatch(r"\d{1,4}", hi) else None
    if b is None:
        return None
    y = date.fromordinal(int(b.a)).year if b.clock == "cal" else year
    a = _one(lo, y, yy)
    if a is None and b.unit == "day" and re.fullmatch(r"\d\d?", lo):        # 3-5 Aug 2026
        d = date.fromordinal(int(b.a))
        a = _one(f"{int(lo)} {['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'][d.month - 1]} {d.year}", y)
    if a is None and b.clock == "count" and re.fullmatch(r"\d{1,4}", lo):
        m = re.match(r"(\D+)\d", hi)
        a = _one(m.group(1).replace("~", "") + lo, year) if m else None
    if a and a.a > b.a and not re.search(_Y, lo) and b.clock == "cal":      # Nov-Feb 2027 begins the year before
        a = _one(lo, y - 1, yy)
    if a is None or a.clock != b.clock or a.a > b.a:
        return None
    if a.clock == "count":                                 # weeks 1 to 2 are two whole weeks
        return Span(a.a - UNIT_DAYS[a.unit] if a.a > 0 and a.unit == b.unit else a.a, b.b, b.unit, "count")
    return Span(a.a, b.b, b.unit, "cal")


def _y(day: float) -> int:
    return date.fromordinal(max(1, int(day))).year


def _is_day(mon: str, n: int) -> bool:
    try:
        return bool(date(_STAND_IN, _MONTHS[mon.rstrip(".")], n))
    except ValueError:
        return False


def _months_of(texts, others=()) -> bool | None:
    """Whether "Mar 26" on this slide is a month of 2026 (True) or a day (False), from everything the slide dates; None
    when both can be meant ("Mar 26, Jun 27, Dec 28"). texts: the dates that stand in order; others: the rest."""
    seq: list[tuple[int, int]] = []                        # (the two figures, the month) of each such date in order
    rest: list[tuple[int, int]] = []
    years: list[int] = []                                  # years named with a month, a quarter or alone
    dated: list[int] = []                                  # years named with a day
    days = months = plain = False
    for k, text in enumerate([*texts, *others]):
        t = _norm(text)
        parts = [re.sub(r"^(?:" + "|".join(w for w, *_ in _EDGE) + r")[\s-]+", "", q) for q in re.split(_DASH, t) if q]
        bare = [m for m in map(_BARE.fullmatch, parts) if m]
        for m in bare:
            n = int(m.group(2))
            (seq if k < len(texts) else rest).append((n, _MONTHS[m.group(1).rstrip(".")]))
            months = months or not _is_day(m.group(1), n)
        if bare and len(parts) == 2 and len(bare) == 1:    # "Jan-Mar 26" are months, "Mar 26-28" days
            other = next(q for q in parts if not _BARE.fullmatch(q))
            months, days = months or bool(re.fullmatch(_MON, other)), days or bool(re.fullmatch(r"\d\d?", other))
        days = days or any(map(_DAYS.fullmatch, parts))
        s = None if bare else read(t)
        if s and s.clock == "cal":
            (dated if s.unit == "day" else years).extend((_y(s.a), _y(s.b - 1)))
        elif not bare and k < len(texts):
            s = read(t, _STAND_IN)
            plain = plain or bool(s and s.unit == "day" and s.clock == "cal")       # "5 May"
    if not seq and not rest:
        return None
    if months or days:
        return months
    ns = [2000 + n for n, _ in seq + rest]
    if years:
        near = [min(years) - 1 <= n <= max(years) + 1 for n in ns]
        return True if all(near) else None if any(near) else False
    if plain:
        return False
    if not seq:                                            # the order says nothing: only a year far from the plan's own does
        return False if dated and not any(min(dated) - 1 <= n <= max(dated) + 1 for n in ns) else None
    if seq != sorted(seq):                                 # "Nov 26, Dec 14"
        return False
    n = [v for v, _ in seq]
    at = [m for _, m in seq]
    if len(seq) > 1 and min(n) >= 20:
        ends = all(not _is_day(next(k for k, v in _MONTHS.items() if v == m), v + 1) for v, m in seq)        # 30 June, 30 September
        turn = n[0] < n[-1] and all(q - p == (v < u) for p, q, u, v in zip(n, n[1:], at, at[1:]))        # one more exactly after December
        if turn or len(set(n)) < len(n) and n[-1] - n[0] <= 12 and not ends:
            return True
    return False if len(set(at)) == 1 and len(seq) > 1 and min(n) < 20 else None       # "Sep 10, Sep 15, Sep 22"


class Clock(list):
    """The spans of dates that stand in order, and how the other dates of the same slide are read with them."""

    def __init__(self, spans, texts, yy, flip=False, named=True):
        super().__init__(spans)
        self.clock = spans[0].clock
        self.texts, self.yy, self.flip = texts, yy, flip
        self.named = named                                 # False: the slide names no year, so none may be printed
        self.points = self.clock == "count" and any(s.unit == "year" and s.a == s.b for s in spans)

    def read(self, text, after: float | None = None, before: float | None = None) -> Span | None:
        """A date as this slide means it, or None. One without a year is of the year that puts it on this time; when two
        years do, the first after `after`, the last before `before`, or none."""
        yy = self.yy if self.yy is not None else _months_of(self.texts, [text])
        s = read(text, None, yy, self.flip)
        if s:
            return None if s.clock != self.clock or s.clock == "cal" and not self.named else _point(s) if self.points else s
        if self.clock != "cal":
            return None
        lo, hi = min(s.a for s in self), max(s.b for s in self)
        can = [s for s in (read(text, y, yy) for y in range(max(2, _y(lo) - 1), _y(hi) + 2)) if s]
        if after is not None:
            can = [s for s in can if s.b > after]
        if before is not None:
            can = [s for s in can if s.a < before]
        slack = 0.35 * (hi - lo)
        for near in ([s for s in can if s.b > lo and s.a < hi], [s for s in can if s.b > lo - slack and s.a < hi + slack]):
            if len(near) == 1 or near and (after is not None or before is not None):
                return near[0] if after is not None or len(near) == 1 else near[-1]
            if near:
                return None
        return None

    def pair(self, start, end) -> tuple[Span, Span] | None:
        """The two dates of a phase; one that says its year (or can be of one year only) settles the other."""
        a, b = self.read(start), self.read(end)
        if a is None and b:
            a = self.read(start, before=b.b)
        elif b is None and a:
            b = self.read(end, after=a.a)
        return (a, b) if a and b and b.b > a.a else None


def _point(s: Span) -> Span:
    """Year 1 beside a year 0 is a point in time, as month 1 is."""
    return s._replace(a=s.b) if s.unit == "year" and s.b - s.a <= YEAR else s


def _run(dates, year, yy, flip) -> list[Span] | None:
    """The dates one after the other, those without a year from `year` on, or None when they are not in order."""
    out: list[Span] = []
    turns: list[float] = []
    for t in dates:
        s = read(t, None, yy, flip)
        if s is None:
            s = read(t, year, yy, flip)
            if s is None:
                return None
            if out and s.b <= out[-1].a:                   # after December comes the next year
                s = read(t, year + 1, yy, flip) or s
                turns.append(s.a - out[-1].b)
                if len(turns) > 1 and max(turns) > 0.45 * YEAR:       # "Dec, Jul, Jun, Jan" are not four years, only out of order
                    return None
        else:
            turns = []
        if s.clock == "cal":
            year = _y(s.a)
        out.append(s)
    if out and out[0].clock == "count" and any(s.unit == "year" and s.a == s.b for s in out):
        out = [_point(s) for s in out]
    return None if not out or len({s.clock for s in out}) > 1 or any(q.mid < p.mid for p, q in zip(out, out[1:])) else out


def _base_year(dates, others, yy, flip) -> int | None:
    """The year of a list that names none, from the slide's other dates: the one that puts most of them on the list."""
    known = [s for s in (read(t, None, yy, flip) for t in others) if s and s.clock == "cal"]
    score = {}
    for y in {_y(s.a) - d for s in known for d in (0, 1)}:
        got = _run(dates, y, yy, flip)
        if got:
            lo, hi = got[0].a, got[-1].b
            slack = 0.35 * (hi - lo)
            score[y] = (sum(lo <= s.a and s.b <= hi for s in known), sum(lo - slack <= s.a and s.b <= hi + slack for s in known))
    best = max(score.values(), default=(0, 0))
    return next(y for y, v in score.items() if v == best) if best[1] and list(score.values()).count(best) == 1 else None


def read_all(dates, others=()) -> Clock | None:
    """Every date read, on one clock and in order of time, or None: then the page keeps equal steps. Dates without a year
    ("Jan", "Q3", "5 May") take it from the ones before them and go on into the next year after December; when none of
    them names one, `others` (the rest of the slide's dates) do, and if they do not either the year stays unsaid."""
    dates = [str(d or "") for d in dates]
    others = [v for v in others if isinstance(v, str) and v.strip()]
    if not dates:
        return None
    yy = _months_of(dates, others)
    for flip in (False, True) if any(_COUNTED.search(d.lower()) for d in dates) else (False,):        # "Day-30, Day-7" run backwards: they are minus
        own = next((s for s in (read(t, None, yy, flip) for t in dates) if s), None)
        if own is None:
            year = _base_year(dates, others, yy, flip)
            out = _run(dates, year or _STAND_IN, yy, flip)
            named = year is not None
        else:
            named, year = True, _y(own.a) if own.clock == "cal" else _STAND_IN
            if own.clock == "cal" and read(dates[0], None, yy, flip) is None:       # "Oct, Nov, Jan 2027": those before it are earlier
                first = read(dates[0], year, yy, flip)
                if first and first.a > own.a:
                    year -= 1
            out = _run(dates, year, yy, flip)
        if out:
            return Clock(out, dates, yy, flip, named)
    return None


def in_line(spans) -> bool:
    """Spans that follow each other without a gap (2026, 2027, 2028; Q1, Q2-Q3, Q4): phases, not points in time."""
    return all(s.b - s.a >= 27 for s in spans) and all(abs(q.a - p.b) <= 3 for p, q in zip(spans, spans[1:]))


def uneven(dates) -> bool:
    """Dates whose true distances an evenly spaced drawing would get wrong."""
    s = read_all(dates)
    if not s or len(s) < 3 or s[-1].mid <= s[0].mid:
        return False
    all_ = s[-1].mid - s[0].mid
    return any(abs((v.mid - s[0].mid) / all_ - k / (len(s) - 1)) > 0.04 for k, v in enumerate(s))


def ticks(a: float, b: float, clock: str, like: str = "", lang: str = "en", unit: str = "", named: bool = True) -> list[tuple[float, str]]:
    """(time, words) of the marks of a ruler from a to b: the unit that gives three to nine of them. `like`: a date of
    the slide, whose word is used for a count ("Month 9" -> "Month 12"). named=False: the slide says no year, nor does this."""
    if b <= a:
        return []
    if clock == "count":
        unit = unit if unit in UNIT_DAYS else "month"
        u = UNIT_DAYS[unit]
        m = re.match(r"([^\d+\-\u2212\u2013]*?)(\s*)[-+\u2212\u2013]?\s*\d", like)
        word = m.group(1) + (" " if m.group(2) or len(m.group(1)) > 1 else "") if m else ""
        n0, n1 = a / u, b / u
        steps = {"month": (1, 2, 3, 6, 12, 24, 60), "week": (1, 2, 4, 8, 13, 26, 52), "year": (1, 2, 5, 10, 20, 50),
                 "day": (1, 2, 5, 10, 20, 30, 50, 100, 200)}.get(unit, (1, 2, 5, 10, 50))
        st = next((s for s in steps if (n1 - n0) / s <= 8), steps[-1])
        k = int(-(-n0 // st)) * st
        out = []
        while k <= n1 + 1e-6:
            out.append((k * u, f"{word}{k}".strip()))
            k += st
        return out
    y0, y1 = date.fromordinal(int(a)).year, date.fromordinal(int(b)).year
    days = b - a
    for months, st in ((1, 1), (3, 3), (12, 12)):
        if days / (months * MONTH) <= 9:
            out, y, m = [], y0, 1
            while y <= y1:
                t = date(y, m, 1).toordinal()
                if t <= b and sum(_month_span(y, m, st)[1:]) > a:         # the one a falls in too: its words, no stroke
                    if months == 12:
                        lab = str(y)
                    elif not named:
                        lab = _AR_MONTHS[m - 1] if lang != "en" else f"Q{(m + 2) // 3}" if months == 3 else date(y, m, 1).strftime("%b")
                    elif months == 3:
                        lab = f"Q{(m + 2) // 3} {y}" if lang == "en" else f"{m}/{y}"
                    else:
                        lab = date(y, m, 1).strftime("%b") if lang == "en" else f"{m}/{y}"
                    out.append((t, lab))
                m += st
                if m > 12:
                    y, m = y + 1, 1
            return out if named or months < 12 else []
    if not named:
        return []
    st = next(s for s in (1, 2, 5, 10, 20, 25, 50, 100, 200, 500, 1000) if (y1 - y0) / s <= 8)
    return [(date(y, 1, 1).toordinal(), str(y)) for y in range(-(-y0 // st) * st, y1 + 1, st)
            if a <= date(y, 1, 1).toordinal() <= b]
