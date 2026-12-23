"""Dates in a slide's own words, read as time: "Q2-Q3 2027", "3 Aug 2026", "Month 9", "mid-2027", "الأسبوع 2".

    read("Q4 2026")      -> Span(a, b, "quarter", "cal")     a and b in days; b is the day after the last one
    read("Month 9")      -> Span(274, 274, "month", "count")  counted from the start of the plan
    read_all([...])      -> the spans when every date can be read and all are on one clock, else None

Nothing is drawn here. A date that cannot be read is None, and what is drawn from it says so or stays even: a guess
would place a milestone on the wrong month.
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
_MON = "(?:" + "|".join(sorted(map(re.escape, _MONTHS), key=len, reverse=True)) + r")(?![^\W\d_])\.?"
_Y = r"(?:1[0-9]\d\d|20\d\d|21\d\d)"
_YY = r"(?:" + _Y + r"|['’]?\d\d)"
_COUNT = {"day": r"days?|d|tag|jour|día|dia|giorno|يوم|اليوم", "week": r"weeks?|wks?|w|wk|woche|semaine|semana|settimana|أسبوع|الأسبوع|اسبوع|الاسبوع",
          "month": r"months?|mths?|m|monat|mois|mes|mese|mês|شهر|الشهر", "year": r"years?|yrs?|y|jahr|année|año|anno|ano|سنة|السنة|عام|العام"}
_QUARTER = r"(?:q|quarter|الربع|ربع|t)\s?"
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_EDGE = (("early", 0.0, 1 / 3), ("start of", 0.0, 0.0), ("beginning of", 0.0, 0.0), ("mid", 1 / 3, 2 / 3), ("late", 2 / 3, 1.0),
         ("end of", 1.0, 1.0), ("end", 1.0, 1.0))
_DASH = r"\s*(?:[-–—→]|\bto\b|\buntil\b|\bbis\b|إلى|الى)\s*"


def _year(t: str) -> int:
    n = int(re.sub(r"\D", "", t))
    return n if n > 99 else 2000 + n


def _month_span(y: int, m: int, k: int = 1) -> tuple[float, float]:
    y1, m1 = y + (m - 1 + k) // 12, (m - 1 + k) % 12 + 1
    return date(y, m, 1).toordinal(), date(y1, m1, 1).toordinal()


def _one(t: str, year: int | None) -> Span | None:
    """One date without a dash in it. `year`: the year of a date that does not say its own."""
    for word, lo, hi in _EDGE:
        m = re.match(rf"{word}[\s-]+(.+)$", t)
        if m:
            s = _one(m.group(1), year)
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
        if m := re.fullmatch(rf"(?:{words})\s?[-+]?\s?(\d{{1,4}}(?:\.\d+)?)", t):
            v = float(m.group(1)) * UNIT_DAYS[unit]
            return Span(max(0.0, v - YEAR) if unit == "year" else v, v, unit, "count")     # year 2 is all of it, month 9 its end
    return None


def read(text, year: int | None = None) -> Span | None:
    """The span of time a date names, or None when it cannot be read for certain."""
    t = re.sub(r"\s+", " ", str(text if text is not None else "").translate(_DIGITS)).strip().lower().strip("()[]:., ")
    t = re.sub(r"^(?:by|in|from|on|until|since|ab|en|في)\s+(?=\S)", "", t)
    if not t or len(t) > 60:
        return None
    s = _one(t, year)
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
    b = _one(hi, year)
    if b is None:                                          # "Months 1-3", "Weeks 1-2": the number alone after the dash
        m = re.match(r"(\D+)\d", lo)
        b = _one(m.group(1) + hi, year) if m and re.fullmatch(r"\d{1,4}", hi) else None
    if b is None:
        return None
    y = date.fromordinal(int(b.a)).year if b.clock == "cal" else year
    a = _one(lo, y)
    if a is None and b.unit == "day" and re.fullmatch(r"\d\d?", lo):        # 3-5 Aug 2026
        d = date.fromordinal(int(b.a))
        a = _one(f"{int(lo)} {['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'][d.month - 1]} {d.year}", y)
    if a is None and b.clock == "count" and re.fullmatch(r"\d{1,4}", lo):
        m = re.match(r"(\D+)\d", hi)
        a = _one(m.group(1) + lo, year) if m else None
    if a and a.a > b.a and not re.search(_Y, lo) and b.clock == "cal":      # Nov-Feb 2027 begins the year before
        a = _one(lo, y - 1)
    if a is None or a.clock != b.clock or a.a > b.a:
        return None
    if a.clock == "count":                                 # weeks 1 to 2 are two whole weeks
        return Span(a.a - UNIT_DAYS[a.unit] if a.a > 0 and a.unit == b.unit else a.a, b.b, b.unit, "count")
    return Span(a.a, b.b, b.unit, "cal")


def read_all(dates) -> list[Span] | None:
    """Every date read, on one clock and in order of time, or None: then the page keeps equal steps. Dates without a year
    ("Jan", "Q3", "5 May") take it from the ones before them and go on into the next year after December."""
    dates = [str(d or "") for d in dates]
    end = [re.fullmatch(rf"({_MON})\s*(\d\d)", d.strip().lower()) for d in dates]
    if len(dates) > 1 and all(end):                        # "Nov 26, Dec 26, Jan 27" are months of 2026 and 2027
        ys = [int(m.group(2)) for m in end]
        at = [s.a for s in (read(f"1 {m.group(1)} 2001") for m in end) if s]
        turn = len(at) == len(ys) and min(ys) >= 20 and ys[0] < ys[-1] and all(       # one more exactly after December
            q - p == (v < u) for p, q, u, v in zip(ys, ys[1:], at, at[1:]))
        if turn or ys == sorted(ys) and (len(set(ys)) < len(ys) or ys[-1] > 31) and ys[-1] - ys[0] <= 12:
            dates = [f"{m.group(1)} 20{m.group(2)}" for m in end]
    out: list[Span] = []
    y = None
    for t in dates:                                        # the year of the first date that names one
        s = read(t)
        if s and s.clock == "cal":
            y = date.fromordinal(int(s.a)).year
            break
    named = y is not None
    year = y if named else 2001
    if named and dates and read(dates[0]) is None:         # "Oct, Nov, Jan 2027": those before it are earlier
        first = read(dates[0], year)
        known = next(s for s in map(read, dates) if s)
        if first and first.a > known.a:
            year -= 1
    for t in dates:
        s = read(t)
        if s is None:
            s = read(t, year)
            if s is None:
                return None
            if out and s.b <= out[-1].a:
                s = read(t, year + 1) or s
        if s.clock == "cal":
            year = date.fromordinal(int(s.a)).year
        out.append(s)
    if not out or len({s.clock for s in out}) > 1 or any(q.mid < p.mid for p, q in zip(out, out[1:])):
        return None
    return out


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


def ticks(a: float, b: float, clock: str, like: str = "", lang: str = "en", unit: str = "") -> list[tuple[float, str]]:
    """(time, words) of the marks of a ruler from a to b: the unit that gives three to nine of them. `like`: a date of
    the slide, whose word is used for a count ("Month 9" -> "Month 12")."""
    if b <= a:
        return []
    if clock == "count":
        unit = unit if unit in UNIT_DAYS else "month"
        u = UNIT_DAYS[unit]
        word = re.sub(r"\d.*$", "", like).strip()
        n0, n1 = a / u, b / u
        steps = {"month": (1, 2, 3, 6, 12, 24, 60), "week": (1, 2, 4, 8, 13, 26, 52), "year": (1, 2, 5, 10, 20, 50),
                 "day": (1, 2, 5, 10, 20, 30, 50, 100, 200)}.get(unit, (1, 2, 5, 10, 50))
        st = next((s for s in steps if (n1 - n0) / s <= 8), steps[-1])
        k = int(-(-n0 // st)) * st
        out = []
        while k <= n1 + 1e-6:
            out.append((k * u, f"{word} {k}".strip()))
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
                    elif months == 3:
                        lab = f"Q{(m + 2) // 3} {y}" if lang == "en" else f"{m}/{y}"
                    else:
                        lab = date(y, m, 1).strftime("%b") if lang == "en" else f"{m}/{y}"
                    out.append((t, lab))
                m += st
                if m > 12:
                    y, m = y + 1, 1
            return out
    st = next(s for s in (1, 2, 5, 10, 20, 25, 50, 100, 200, 500, 1000) if (y1 - y0) / s <= 8)
    return [(date(y, 1, 1).toordinal(), str(y)) for y in range(-(-y0 // st) * st, y1 + 1, st)
            if a <= date(y, 1, 1).toordinal() <= b]
