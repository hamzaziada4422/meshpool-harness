"""The arithmetic behind every figure the engine writes on a chart: what date a label stands for, how fast something
grew between two of them, and how a difference is said. One reader for the whole engine (render, chartforms,
chart_auto, build, vizgraph and the checker), so an arrow and the check on it can never count the years differently.

    read("FY24A")        -> 2024, a year           read("Q1 2025") -> 2025.0, a quarter
    read("2030 target")  -> 2030, a year, a goal   read("Q1")      -> no date, a quarter
    growth(cats, a, b, j0, j1) -> the yearly rate over the time between the two labels; under two years the rate per
                            quarter or month, which says so; None when the labels carry no dates
    auto_growth(...)     -> the same, only when a growth arrow says something true about the run: nothing to a target,
                            nothing across a peak or a trough or over growth that has stopped, no growth rate of
                            a percentage
"""
from __future__ import annotations

import contextvars
import math
import re
from typing import NamedTuple

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫", "01234567890123456789.")
_MONTHS = ("jan(?:uary)?", "feb(?:ruary)?", "mar(?:ch)?", "apr(?:il)?", "may", "june?", "july?", "aug(?:ust)?",
           "sept?(?:ember)?", "oct(?:ober)?", "nov(?:ember)?", "dec(?:ember)?")
_AR_MONTHS = ("يناير", "فبراير", "مارس", "أبريل|ابريل", "مايو", "يونيو", "يوليو", "أغسطس|اغسطس", "سبتمبر", "أكتوبر|اكتوبر",
              "نوفمبر", "ديسمبر")
_ORDER = {"first": 1, "second": 2, "third": 3, "fourth": 4, "1st": 1, "2nd": 2, "3rd": 3, "4th": 4,
          "الأول": 1, "الاول": 1, "الثاني": 2, "الثالث": 3, "الرابع": 4}
_ORD = "|".join(_ORDER)
# a goal has not happened: a rate to it is what is needed, not what was achieved
GOAL = re.compile(r"(?i)\b(?:targets?|goals?|plan(?:ned)?|ambition|objective|required|needed|"
                  r"(?:ال)?مستهدف(?:ة)?|(?:ال)?هدف|(?:ال)?خطة)\b")
_STATUS = re.compile(r"(?i)\b(?:actuals?|act|estimated?|est|forecast|fcst|budget(?:ed)?|outlook|projected|projection|proj|"
                     r"expected|restated|reported|adjusted|pro ?forma|pf|guidance|fiscal|financial|calendar|full|year|"
                     r"fy|cy|ye|(?:ال)?فعلي|(?:ال)?متوقعة?|(?:ال)?توقعات|(?:ال)?تقديري?|(?:ال)?ميزانية|(?:ال)?موازنة|"
                     r"عام|سنة|(?:ال)?مالية)\b")
_PART = re.compile(r"(?i)\b(?:ytd|mtd|qtd|ltm|ttm|ntm|to date|(?:\d{1,2})m(?=\s*(?:fy|cy)?\s?'?\d\d))\b")
_YEAR4 = r"(?:19|20)\d\d"
SPAN = {"year": 1.0, "half": 0.5, "quarter": 0.25, "month": 1 / 12, "week": 7 / 365.25, "day": 1 / 365.25}
# a growth rate of a rate is no figure ("% of sales", "pp", "x EBITDA"), nor is one of a score or a rank
_PERCENT = re.compile(r"(?i)[%٪]|\bper ?cent(?:age)?\b|(?<!\w)(?:نسبة|ب?المئة|ب?المائة|بالمئة|بالمائة)(?!\w)")
_RATE = re.compile(r"(?i)\b(?:ppts?|pp|pts?|points?(?!\s+of\s+sale)|bps?)\b|^\s*x\b|^\s*times\b|\bmultiples?\b|\bratio\b|(?<!\w)(?:نقطة|نقاط|مرة|مضاعف)(?!\w)")
_SCORE = re.compile(r"(?i)\b(?:scores?|ratings?|rank(?:ing)?s?|nps|out of|stars?|grades?|celsius|fahrenheit)\b|°\s*[CF]\b|^\s*/\s*\d|(?<!\w)(?:تقييم|درجة|ترتيب|من 5|من 10)(?!\w)")
_RATE_NAME = re.compile(r"(?i)[%٪]|\b(?:margin|rate|share|ratio|yield|percentage|per ?cent|utili[sz]ation|occupancy|penetration|inflation(?!-)|unemployment|temperatures?)\b|"
                        r"(?<!\w)(?:ال)?(?:نسبة|هامش|معدل|حصة|تضخم|بطالة|حرارة)(?!\w)")


class When(NamedTuple):
    at: float | None       # years; None when the label does not say (Q1 with no year)
    unit: str              # year, half, quarter, month, week, day
    goal: bool = False     # a target or a plan: it has not happened
    part: bool = False     # a year so far, or the last twelve months: not comparable with a whole year
    clean: bool = True     # nothing else in the label
    nth: int | None = None    # which quarter, half or month of its year


def read(label) -> When | None:
    """What time a category label stands for; None when it is no time at all ("North", "Phase 2")."""
    t = " " + str(label or "").translate(_DIGITS).replace("’", "'").replace("‘", "'").strip().lower() + " "
    goal, part = bool(GOAL.search(t)), bool(_PART.search(t))
    t = _PART.sub(" ", GOAL.sub(" ", t))
    year = unit = nth = None

    def take(rx):
        nonlocal t
        m = re.search(rx, t)
        if m:
            t = t[:m.start()] + " " + t[m.end():]
        return m
    # 2023/24 is one year, 2015-2020 is several and stands for no single date
    m = take(rf"\b(?:fy|cy)?\s*'?({_YEAR4}|(?<=fy)\d\d|(?<=fy )\d\d)\s*[/\u2013-]\s*'?(\d{{4}}|\d\d)\b")
    if m:
        a, b = int(m.group(1)) % 100, int(m.group(2)) % 100
        if (a + 1) % 100 != b:
            return When(None, "year", goal, True, not re.search(r"\w", _STATUS.sub(" ", t)))
        year = int(m.group(1))
    m = take(r"\b([1-4])q(?=\s*(?:fy|cy)?\s?'?\d\d|\s)") or take(r"\bq([1-4])(?!\d)") or take(
        rf"\b({_ORD})\s+quarter\b") or take(rf"(?:ال)?ربع\s+({_ORD})")
    if m:
        unit, nth = "quarter", _ORDER.get(m.group(1)) or int(m.group(1))
    else:
        m = take(r"\b([12])h(?=\s*(?:fy|cy)?\s?'?\d\d|\s)") or take(r"\bh([12])(?!\d)") or take(
            rf"\b({_ORD})\s+half\b") or take(rf"(?:ال)?نصف\s+({_ORD})")
        if m:
            unit, nth = "half", _ORDER.get(m.group(1)) or int(m.group(1))
        else:
            for i, (en, ar) in enumerate(zip(_MONTHS, _AR_MONTHS)):
                if take(rf"\b(?:{en})(?![a-z])\.?") or take(rf"(?<!\w)(?:{ar})(?!\w)"):
                    unit, nth = "month", i + 1
                    break
    if year is None:
        m = take(rf"(?<!\d)(?:\b(?:fy|cy)\s*)?'?({_YEAR4})\s?[aefpb]?(?![a-z0-9])") or take(
            r"\b(?:fy|cy)\s*'?(\d\d)\s?[aefpb]?(?![a-z0-9])") or take(r"(?<!\w)'(\d\d)\s?[aefpb]?(?![a-z0-9])") or (
            take(r"(?<![\d.])(\d\d)(?![\d.])") if unit else None)
        if m:
            year = int(m.group(1))
    if year is not None and year < 100:
        year += 2000 if year < 70 else 1900
    if unit == "month" and year is not None:
        take(r"(?<![\d.])\d{1,2}(?:st|nd|rd|th)?(?![\d.])")   # 12 January 2025: the day is noise here
    at = None
    if year is not None:
        unit = unit or "year"
        at = year + ((nth - 1) * SPAN[unit] if nth else 0.0)
    elif unit is None:                                     # Year 1, Month 6, Week 13: time since the start
        m = take(r"(?<!\w)(year|yr|y|month|m|week|wk|w|day)\s?(\d{1,3})(?!\w)") or take(r"(?<!\w)(سنة|شهر|أسبوع|اسبوع)\s?(\d{1,3})(?!\w)")
        if not m:
            return None
        unit = {"y": "year", "m": "month", "w": "week", "d": "day", "س": "year", "ش": "month"}.get(m.group(1)[0], "week")
        at = int(m.group(2)) * SPAN[unit]
    rest = _STATUS.sub(" ", t)
    return When(at, unit, goal, part, not re.search(r"\w", rest), nth)


def is_period(label) -> bool:
    w = read(label)
    return w is not None and w.clean


def all_periods(cats, least: int = 1) -> bool:
    """Every label is a time and nothing else: the chart runs over time."""
    cats = list(cats or [])
    return len(cats) >= least and all(is_period(c) for c in cats)


def years_between(cats, j0: int, j1: int) -> float | None:
    """The time from one label to another in years; None when a label carries no date, when the two are not the same
    kind of period (a quarter against a whole year, a year so far) or when the order runs backwards."""
    if not (0 <= j0 < len(cats) and 0 <= j1 < len(cats)):
        return None
    a, b = read(cats[j0]), read(cats[j1])
    if a is None or b is None or a.at is None or b.at is None or a.unit != b.unit or a.part or b.part:
        return None
    if (a.at < 1000) != (b.at < 1000) or b.at - a.at <= 1e-9:   # "Year 1" against "2028"
        return None
    return b.at - a.at


def _steps(cats, j0: int, j1: int) -> int | None:
    """Periods between two labels that name no year (Q1, Q2, ...), when they run on without a gap."""
    ws = [read(c) for c in cats[j0:j1 + 1]]
    if any(w is None or w.at is not None or w.nth is None or w.unit != ws[0].unit for w in ws) or len(ws) < 2:
        return None
    n = round(1 / SPAN[ws[0].unit])
    return j1 - j0 if all((q.nth - p.nth) % n == 1 % n for p, q in zip(ws, ws[1:])) else None


class Growth(NamedTuple):
    pct: float             # the rate, in percent
    per: str               # year, half, quarter, month, week, day; "" for the plain change over one year or less
    needed: bool           # it ends on a target


def growth(cats, a, b, j0: int, j1: int) -> Growth | None:
    """The growth from value `a` at label j0 to `b` at label j1, over the time the labels say."""
    if not a or not b or a <= 0 or b <= 0:
        return None
    end = read(cats[j1]) if 0 <= j1 < len(cats) else None
    goal = bool(end and end.goal)
    yrs = years_between(cats, j0, j1)
    if yrs is not None and yrs >= 2 - 1e-6:
        return Growth(((b / a) ** (1 / yrs) - 1) * 100, "year", goal)
    if yrs is not None and end.unit == "year":
        return Growth((b / a - 1) * 100, "", goal)
    n = _steps(cats, j0, j1) if yrs is None else round(yrs / SPAN[end.unit])
    if not n or n < 1:
        return None
    return Growth(((b / a) ** (1 / n) - 1) * 100, end.unit, goal)


def turns(vals) -> bool:
    """A peak or a trough between the ends: one rate from end to end would hide what happened."""
    ends, mid = (vals[0], vals[-1]), [v for v in vals[1:-1] if v is not None]
    return bool(mid) and (max(mid) > 1.05 * max(ends) or min(mid) < 0.95 * min(ends))


def steady(cats, vals) -> bool:
    """Does one rate from end to end describe the run? Not when it is about nil, when it has stopped or turned by the
    end (30%, 27%, 1% and 1% are no "14% a year"), or when one step made nearly all of it."""
    at = [read(c).at for c in cats]
    if min(vals) <= 0 or abs(vals[-1] / vals[0] - 1) < 0.05 or None in at or any(t1 <= t0 for t0, t1 in zip(at, at[1:])):
        return False
    whole = math.log(vals[-1] / vals[0])
    steps = [(math.log(q / p), t1 - t0) for p, q, t0, t1 in zip(vals, vals[1:], at, at[1:])]
    last = steps[-1][0] / steps[-1][1] / (whole / (at[-1] - at[0]))
    return last >= 0.25 and max(s / whole for s, _ in steps) <= 0.85


def is_percent(unit) -> bool:
    """A percentage of anything: "%", "% of sales", "percent of revenue", "٪ من الإيرادات"."""
    return bool(_PERCENT.search(str(unit or ""))) and not re.match(r"\s*(?:[$€£]|(?:USD|EUR|GBP|SAR|AED|EGP)\b)", str(unit))


def is_rate(unit) -> bool:
    """A percentage, points or a multiple: two of them differ in points and their growth is no figure."""
    return is_percent(unit) or bool(_RATE.search(str(unit or "")))


def unit_of(chart) -> str:
    """The unit of a chart; one that gives it only in the name of its measure ("Gross margin, %") has it there."""
    unit = str(chart.get("unit") or "")
    names = [str(se.get("name") or "") for se in chart.get("series") or [] if isinstance(se, dict)]
    return "%" if not unit.strip() and names and all(is_percent(n) for n in names) else unit


def auto_growth(cats, vals, unit="", names=()) -> Growth | None:
    """The growth arrow a run of periods gets without being asked, or None when it would be wrong or say nothing.
    `names`: the series, which say what is measured when the unit does not ("Gross margin", with no unit)."""
    if len(vals) < 3 or len(vals) != len(cats) or any(not isinstance(v, (int, float)) for v in vals) or is_rate(unit) \
            or _SCORE.search(str(unit or "")) or not all_periods(cats) or not str(unit or "").strip() and any(
                _RATE_NAME.search(str(n)) or _SCORE.search(str(n)) for n in names):
        return None
    g = growth(cats, vals[0], vals[-1], 0, len(vals) - 1)
    if g is None or g.per != "year" or g.needed or turns(vals) or not 0.5 <= abs(g.pct) <= 50 or read(cats[0]).at < 1000 \
            or not steady(cats, vals):
        return None                                        # over 50% a year, or from "Year 1": a ramp-up, not growth
    return g


# ------------------------------------------------------------------ how it is said
ARABIC = contextvars.ContextVar("chart_labels_arabic", default=False)    # set per slide by the renderer
_SAY = {"cagr": ("CAGR {}", "نمو سنوي مركب {}"), "year": ("{} p.a.", "{} سنوياً"),
        "needed": ("{} a year needed", "مطلوب {} سنوياً"), "needed_once": ("{} needed", "مطلوب {}"),
        "half": ("{} a half-year", "{} كل نصف سنة"), "quarter": ("{} a quarter", "{} كل ربع"),
        "month": ("{} a month", "{} شهرياً"), "week": ("{} a week", "{} أسبوعياً"), "day": ("{} a day", "{} يومياً"),
        "": ("{}", "{}"), "head": ("CAGR", "نمو سنوي مركب"), "head_needed": ("CAGR needed", "النمو السنوي المطلوب"), "target": ("Target {}", "المستهدف {}"), "pp": ("{} pp", "{} نقطة")}


def say(key: str, figure: str) -> str:
    """A label in the slide's language; on an Arabic slide the figure keeps its sign in front."""
    en, ar = _SAY[key]
    return ar.format(f"\u200e{figure}\u200e") if ARABIC.get() else en.format(figure)


def signed(pct: float, dec: int) -> str:
    return f"{'+' if pct >= 0 else chr(0x2212)}{abs(pct):,.{dec}f}%"


def growth_label(g: Growth, style: str = "elbow", dec: int | None = None, who: str = "", stated: str = "") -> str:
    """"CAGR +8.4%", "+8% p.a.", "+15% a quarter", "−7.5% a year needed". `who` names the series when the chart has
    several; `stated` is the figure as the slide's own text writes it."""
    if dec is None:
        dec = 0 if style == "arrow" and not g.needed and abs(g.pct) >= 0.95 else 1
    fig = f"{'+' if g.pct >= 0 else chr(0x2212)}{stated}%" if stated else signed(g.pct, dec)
    key = ("needed" if g.per == "year" else "needed_once") if g.needed and g.per in ("year", "") else \
        "cagr" if g.per == "year" and style != "arrow" else g.per
    sep = ": " if key in ("cagr", "needed", "needed_once") and ARABIC.get() else " "
    return (who + sep if who else "") + say(key, fig)


def tidy_unit(text: str) -> str:
    """"−21 k" reads "−21k": a scale letter belongs to its number."""
    return re.sub(r"(\d) (k|K|m|M|bn|mn|B)\b(?! ?[A-Za-z])", r"\1\2", text)


# ------------------------------------------------------------------ is a figure what the values give?
def decimals_of(vals) -> int:
    """The decimals the values are written with: how exactly they are known."""
    return max([len(str(v).split(".")[1]) if "." in str(v) and "e" not in str(v) and not float(v).is_integer() else 0
                for v in vals if isinstance(v, (int, float))] + [0])


def fits(shown: float, dec: int, f, a: float, b: float, vdec: int) -> bool:
    """Does f(a, b) round to `shown`, given that a and b were themselves rounded to vdec decimals?"""
    h, got = 0.5 * 10 ** -vdec, []
    for p in (a - h, a, a + h):
        for q in (b - h, b, b + h):
            try:
                got.append(f(p, q))
            except (ZeroDivisionError, ValueError, OverflowError):
                continue
    got = [v for v in got if isinstance(v, float)]
    return bool(got) and min(got) - 0.5 * 10 ** -dec - 1e-6 <= shown <= max(got) + 0.5 * 10 ** -dec + 1e-6


def rate_holds(label: str, cats, a, b, j0, j1, vdec: int) -> bool:
    """Is the percentage in a label the writer gave the growth between the two values (yearly, or the whole change)?"""
    m = re.search(r"(\d[\d,]*(?:\.(\d+))?)\s*[%٪]", str(label).translate(_DIGITS))
    if not m:
        return True                                        # words, no rate: nothing to be wrong
    v, dec = float(m.group(1).replace(",", "")), len(m.group(2) or "")
    g = growth(cats, a, b, j0, j1)
    if g and g.per:
        n = years_between(cats, j0, j1)
        n = n / (1.0 if g.per == "year" else SPAN[g.per]) if n else float(j1 - j0)
        if fits(v, dec, lambda p, q: abs((q / p) ** (1 / n) - 1) * 100, a, b, vdec):
            return True
    return fits(v, dec, lambda p, q: abs(q / p - 1) * 100, a, b, vdec)


_BARE = re.compile(r"\s*[+\-\u2212~]?\s*[$€£]?\s*(\d[\d,]*(?:\.(\d+))?)\s*(%|x|pp|pts?|points?|[a-zA-Z]{1,3})?\s*")


def change_holds(label: str, a, b, vdec: int) -> bool:
    """A label the writer gave a difference arrow. Words are the writer's ("12 months faster"); a bare figure
    ("−56%", "2.4x", "+$18M") has to be the difference of the two bars."""
    m = _BARE.fullmatch(str(label).translate(_DIGITS))
    if not m or not a:
        return True
    v, dec, sfx = float(m.group(1).replace(",", "")), len(m.group(2) or ""), (m.group(3) or "").lower()
    fs = {"%": [lambda p, q: abs(q / p - 1) * 100, lambda p, q: abs(q - p)],
          "x": [lambda p, q: q / p, lambda p, q: p / q, lambda p, q: abs(q - p)]}.get(sfx, [lambda p, q: abs(q - p)])
    return any(fits(v, dec, f, float(a), float(b), vdec) for f in fs)
