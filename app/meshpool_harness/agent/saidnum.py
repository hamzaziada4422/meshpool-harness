"""The numbers, units, dates and words of a sentence, read the way a person reads them (agent/rightcheck.py).

"EGP 120.5k", "120,500", "١٢٠٬٥٠٠" and "12.500,00 EUR" are amounts with a value, a precision (how finely it was written,
so 143.8k matches 143,750), a currency, a unit and a period. What is not an amount is left out first: a link, a file
name, a date, a time, a year, a version, a page or step number, a list marker, code.
"""
from __future__ import annotations

import calendar
import datetime as dt
import re
from dataclasses import dataclass
from functools import lru_cache

_ASCII = {**{ord(c): str(i) for i, c in enumerate("٠١٢٣٤٥٦٧٨٩")}, **{ord(c): str(i) for i, c in enumerate("۰۱۲۳۴۵۶۷۸۹")},
          ord("٬"): ",", ord("٫"): ".", ord("٪"): "%", 0x2212: "-", 0x202f: "\u00a0", 0x2009: "\u00a0",
          0x2019: "'", 0x2018: "'", 0x201c: '"', 0x201d: '"'}


def plain(text: str) -> str:
    """The text with ASCII digits, separators and quotes; every character stays at its place."""
    return str(text or "").translate(_ASCII)


# ------------------------------------------------------------------------------------------------ currencies and units
_DOLLARS = frozenset("USD CAD AUD NZD SGD HKD".split())
_CUR = {"$": _DOLLARS, "us$": {"USD"}, "€": {"EUR"}, "£": {"GBP", "EGP"}, "e£": {"EGP"}, "le": {"EGP"}, "l.e.": {"EGP"},
        "¥": {"JPY", "CNY"}, "₹": {"INR"}, "dollar": _DOLLARS, "euro": {"EUR"}, "pound": {"GBP", "EGP"},
        "جنيه": {"EGP", "GBP"}, "جنيها": {"EGP", "GBP"}, "دولار": _DOLLARS, "يورو": {"EUR"},
        "ريال": {"SAR", "QAR", "OMR", "YER"}, "درهم": {"AED", "MAD"}}
_CODES = "USD EUR GBP EGP SAR AED QAR KWD BHD OMR JOD MAD CHF JPY CNY INR CAD AUD NZD SEK NOK DKK SGD HKD ZAR TRY PLN BRL".split()
_CUR.update({c.lower(): {c} for c in _CODES})
_PRE = r"(?:US\$|E£|[$€£¥₹]|L\.E\.|LE|" + "|".join(_CODES) + r")"
_POST = (r"(?:[€£$]|L\.E\.|LE\b|(?:" + "|".join(_CODES) + r")\b|dollars?\b|euros?\b|pounds?\b|جنيها?|دولار|يورو|ريال|درهم)")

UNITS = {}                                                    # word -> (what it measures, name, how many of the base)
for _dim, _rows in {
    "weight": (("kg", 1, "kg kgs kilo kilos kilogram kilograms كجم كيلو"), ("g", .001, "g gram grams جرام"),
               ("mg", 1e-6, "mg"), ("tonnes", 1000, "t tonne tonnes ton tons طن"), ("lb", .45359237, "lb lbs"),
               ("oz", .0283495, "oz ounce ounces")),
    "time": (("seconds", 1, "second seconds sec secs ثانية"), ("minutes", 60, "minute minutes min mins دقيقة"),
             ("hours", 3600, "hour hours hr hrs ساعة"), ("days", 86400, "day days يوم يوما أيام"),
             ("weeks", 604800, "week weeks أسبوع أسابيع"), ("months", 2629800, "month months شهر شهرا أشهر"),
             ("years", 31557600, "year years سنة سنوات عام")),
    "length": (("km", 1000, "km kilometre kilometres kilometer kilometers"), ("m", 1, "m metre metres meter meters"),
               ("cm", .01, "cm"), ("mm", .001, "mm"), ("miles", 1609.344, "mile miles"), ("feet", .3048, "ft feet")),
    "volume": (("litres", 1, "l litre litres liter liters"), ("ml", .001, "ml"), ("gallons", 3.785, "gallon gallons")),
    "energy": (("kWh", 1, "kwh"), ("MWh", 1000, "mwh"), ("GWh", 1e6, "gwh")),
    "power": (("kW", 1, "kw"), ("MW", 1000, "mw"), ("GW", 1e6, "gw")),
    "data": (("KB", 1, "kb"), ("MB", 1e3, "mb"), ("GB", 1e6, "gb"), ("TB", 1e9, "tb")),
}.items():
    for _name, _k, _words in _rows:
        for _w in _words.split():
            UNITS[_w] = (_dim, _name, _k)
UNITS["°c"], UNITS["°f"] = ("temperature", "°C", 1.0), ("temperature", "°F", 1.0)

_SCALE = {"k": 1e3, "thousand": 1e3, "ألف": 1e3, "الف": 1e3, "m": 1e6, "mn": 1e6, "mm": 1e6, "million": 1e6, "millions": 1e6,
          "مليون": 1e6, "bn": 1e9, "b": 1e9, "billion": 1e9, "billions": 1e9, "مليار": 1e9, "tn": 1e12, "trillion": 1e12}
_PERIOD = {"day": "day", "daily": "day", "week": "week", "weekly": "week", "month": "month", "monthly": "month",
           "quarter": "quarter", "quarterly": "quarter", "year": "year", "yearly": "year", "annually": "year", "annum": "year",
           "annual": "year"}
_PER = re.compile(r"(?i)\b(?:(?:per|an?|each|every)\s+(?:calendar\s+)?(day|week|month|quarter|year|annum)|"
                  r"(daily|weekly|monthly|quarterly|yearly|annually|annual))\b|/\s?(day|week|month|quarter|year)\b")


@dataclass
class Num:
    raw: str
    start: int
    end: int
    value: float
    step: float                    # the smallest difference its digits show: 0.1 for 4.2, 100 for 120,500
    cur: frozenset = frozenset()
    scale: float = 1.0             # 1e6 when the text says million
    pct: bool = False
    unit: tuple = ()               # (what it measures, name, how many of the base)
    alts: tuple = ()               # another reading of the same digits ("12.500" is 12.5 or 12,500)
    noun: str = ""                 # the word after it
    after: str = ""                # the text up to the next number: "a month"
    fine: float = 0.0              # rounding its decimals allow, for sums: 0.05 for 33.3, none for a whole number

    @property
    def period(self) -> str:
        m = _PER.search(self.after[:28])
        return _PERIOD[next(x for x in m.groups() if x).lower()] if m else ""

    @property
    def slack(self) -> float:
        """How far the true value may be from what is written."""
        return max(min(self.step / 2, abs(self.value) * 0.015), self.step / 2 if self.step <= 1 else 0) * 1.0001 + 1e-9

    def is_(self, v: float, loose: float = 0.0) -> bool:
        return any(abs(x - v) <= max(self.slack, loose * abs(v)) for x in (self.value, *self.alts))


# ---------------------------------------------------------------------------------------------------------------- dates
_MONTHS = {}
for _i, _names in enumerate(("january jan يناير", "february feb فبراير", "march mar مارس", "april apr أبريل ابريل إبريل", "may مايو",
                             "june jun يونيو يونيه", "july jul يوليو يوليه", "august aug أغسطس اغسطس", "september sep sept سبتمبر",
                             "october oct أكتوبر اكتوبر", "november nov نوفمبر", "december dec ديسمبر"), 1):
    _MONTHS.update({n: _i for n in _names.split()})
_MON = "(" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + r")\b\.?"
DATE = re.compile(rf"(?i)\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{_MON},?\s+(\d{{4}})\b"
                  rf"|\b{_MON}\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})\b"
                  r"|\b(\d{4})-(\d{2})-(\d{2})\b|\b(\d{1,2})[/.](\d{1,2})[/.](\d{4})\b")
MONTH_YEAR = re.compile(rf"(?i)\b{_MON}\s+(\d{{4}})\b")
_DAYS = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6,
         "الاثنين": 0, "الإثنين": 0, "الثلاثاء": 1, "الأربعاء": 2, "الاربعاء": 2, "الخميس": 3, "الجمعة": 4, "السبت": 5,
         "الأحد": 6, "الاحد": 6}
_DAY = "(" + "|".join(_DAYS) + r"|mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)\b\.?"


def _date(y, m, d):
    try:
        return dt.date(int(y), int(m), int(d))
    except ValueError:
        return None


def dates(text: str) -> list[tuple[int, int, tuple]]:
    """(start, end, the dates it can mean) for each full date; 03/04/2026 can mean two."""
    out = []
    for m in DATE.finditer(plain(text)):
        g = m.groups()
        if g[0]:
            ds = [_date(g[2], _MONTHS[g[1].lower()], g[0])]
        elif g[3]:
            ds = [_date(g[5], _MONTHS[g[3].lower()], g[4])]
        elif g[6]:
            ds = [_date(g[6], g[7], g[8])]
        else:
            ds = [_date(g[11], g[10], g[9]), _date(g[11], g[9], g[10])]
        ds = tuple(dict.fromkeys(d for d in ds if d))
        if ds:
            out.append((m.start(), m.end(), ds))
    return out


def weekdays_off(text: str) -> list[tuple[str, dt.date]]:
    """(the words, the date) for each weekday written beside a full date it does not fall on."""
    t, out = plain(text), []
    for s, e, ds in dates(t):
        if len(ds) != 1:
            continue
        a = re.search(rf"(?i)\b{_DAY},?\s+(?:the\s+)?$", t[max(0, s - 20):s])
        b = re.match(rf"(?i)\s*[,(]\s*(?:a\s+)?{_DAY}", t[e:e + 16])
        m = a or b
        if not m:
            continue
        w = m.group(1).lower()
        if re.search(r"(?i)\bnot\s+(?:on\s+)?(?:a\s+)?$", t[:s - len(a.group(0)) if a else s]) or a and "." in a.group(0) and w in _DAYS:
            continue                                          # "Not Monday 14 May"; "It opens on Monday. 1 March ..."
        day = _DAYS.get(w, next((v for k, v in _DAYS.items() if k.isascii() and k.startswith(w)), None))
        if day is not None and ds[0].weekday() != day:
            out.append((t[s - (len(a.group(0)) if a else 0):e + (b.end() if b and not a else 0)].strip(" ,("), ds[0]))
    return out


def add_months(d: dt.date, n: int) -> dt.date:
    y, m = divmod(d.year * 12 + d.month - 1 + n, 12)
    return dt.date(y, m + 1, min(d.day, calendar.monthrange(y, m + 1)[1]))


def shifted(d: dt.date, n: int, unit: str) -> dt.date | None:
    try:
        return {"days": lambda: d + dt.timedelta(days=n), "weeks": lambda: d + dt.timedelta(weeks=n),
                "months": lambda: add_months(d, n), "years": lambda: add_months(d, 12 * n)}[unit]()
    except (KeyError, ValueError, OverflowError):
        return None


def says_date(d: dt.date) -> str:
    return f"{d.day} {calendar.month_name[d.month]} {d.year}"


# -------------------------------------------------------------------------------------------------------------- numbers
_EXT = r"(?:pdf|xlsx?|xlsm|docx?|csv|tsv|pptx?|txt|md|json|html?|png|jpe?g|gif|svg|zip|py|js|ts|log|xml|ya?ml)"
_MASK = [re.compile(x) for x in (
    r"```.*?(?:```|\Z)", r"`[^`\n]*`", r"\]\([^)\s]*\)", r"https?://\S+", r"\b[\w.+-]+@[\w-]+\.\w+",
    r"(?i)[\w()./\\-]*[\w)]\." + _EXT + r"\b", DATE.pattern, MONTH_YEAR.pattern,
    r"(?i)\b\d{1,2}(?:st|nd|rd|th)?\s+" + _MON + r"(?!\s*\d{4})", r"(?i)\b" + _MON + r"\s+\d{1,2}(?:st|nd|rd|th)?\b(?![,.]?\d)",
    r"\b(?!(?:" + "|".join(_CODES) + r")-)[A-Za-z]{1,6}-\d+\b", r"\b\d{1,2}:\d{2}(?::\d{2})?\b", r"(?i)\b\d{1,2}\s?(?:am|pm)\b", r"(?m)^\s*(?:[-*>#]+\s+)*\d{1,3}[.)]\s",
    r"(?i)\b(?:page|pages|p\.|pp\.|slide|section|sections|sec\.|clause|article|chapter|step|figure|fig\.|table|row|rows|"
    r"column|line|lines|note|item|week|phase|part|level|version|v|no\.|nr|option|question|q|fy|h|day|year|month|python|"
    r"windows|office|iphone|section §|§|#)\s?\d+(?:\.\d+)*\b(?!\s?%)", r"(?i)\b(?:q[1-4]|h[12])\s*[-/']?\s*\d{2,4}\b",
    r"(?<![\w.,$€£])\+?\d{1,4}(?:[ -]\d{2,4}){3,}\b", r"\b\d+(?:\.\d+){2,}\b(?!,)", r"\b\d+(?:st|nd|rd|th)\b", r"\b\d{2,4}[/-]\d{2,4}\b")]
_MASK[0] = re.compile(_MASK[0].pattern, re.S)
_THOUSANDS_DOT = re.compile(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?$")
_NUM = re.compile(
    rf"(?<![\w.,])(?P<neg>-|\()?(?P<cur>{_PRE})?\s?(?P<neg2>-)?"
    r"(?P<n>\d{1,3}(?:[,\u00a0']\d{3})+(?:\.\d+)?|\d{1,2}(?:,\d{2})+,\d{3}|\d{1,3}(?:\.\d{3}){2,}(?:,\d+)?|\d{1,3}\.\d{3},\d+|"
    r"\d+,\d{1,2}(?![\d,])|\d+(?:\.\d+)?)"
    r"(?:(?P<k>[kKmM]|bn|mn|tn|[bB])(?![\w])|\s?(?P<sc>thousand|millions?|billions?|trillion|bn|mn|ألف|الف|مليون|مليار)(?!\w))?"
    rf"(?:\s?(?P<pct>%)|\s?(?P<post>{_POST})|\s?(?P<deg>°\s?[CF])(?!\w))?(?!\d)")
_BEFORE_MINUS = re.compile(rf"(?:[\d%)]|\d\s?(?:{_POST}|[A-Za-z]{{1,3}}\b))\s*$")
_WORD = re.compile(r"\s?-?\s?([^\W\d_]+)")


def mask(text: str) -> str:
    """plain(text) with everything that is not an amount blanked out, at the same places."""
    t = plain(text)
    for rx in _MASK:
        t = rx.sub(lambda m: " " * len(m.group(0)), t)
    return re.sub(r"\*\*|__", "  ", t)


def _values(raw: str) -> tuple[float, float, tuple]:
    """(value, the step its digits show, other readings)."""
    t = re.sub(r"[\u00a0']", "", raw)
    alts = ()
    if _THOUSANDS_DOT.match(t) and (t.count(".") > 1 or "," in t):          # 1.234.567,89
        t = t.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d+,\d{1,2}", t):                                   # 4,2
        t = t.replace(",", ".")
    elif _THOUSANDS_DOT.match(t) and not t.startswith("0"):                 # 12.500: 12.5 or 12,500
        alts = (float(t.replace(".", "")),)
    t = t.replace(",", "")
    if t.count(".") > 1:                                                    # 3.12.1
        return -1.0, 1.0, ()
    v = float(t)
    if "." in t:
        return v, 10.0 ** -len(t.split(".")[1]), alts
    zeros = len(t) - len(t.rstrip("0")) if v else 0
    return v, 10.0 ** zeros if v >= 1000 else 1.0, alts


@lru_cache(maxsize=4096)
def numbers(text: str) -> tuple:
    """The amounts in a text, in order."""
    t, out = mask(text), []
    for m in _NUM.finditer(t):
        raw = m.group("n")
        value, step, alts = _values(raw)
        cur = _CUR.get((m.group("cur") or "").lower()) or ()
        post = (m.group("post") or "").lower()
        if post:
            cur = cur or _CUR.get(post) or _CUR.get(post.rstrip("s")) or ()
        k, sc = m.group("k") or "", (m.group("sc") or "").lower()
        scale, unit = 1.0, ()
        end = m.end()
        if sc:
            scale = _SCALE[sc]
        elif k:
            scale = _SCALE[k.lower()]
            if k == "m" and not cur and not post:                           # "5m" beside no money: metres or millions
                unit = UNITS["m"]
                scale, alts = 1.0, (*alts, value * 1e6)
        if not cur and not unit and not k and not m.group("pct"):
            if re.fullmatch(r"(?:19|20)\d\d", raw) and not sc:              # a year
                continue
        if scale != 1.0 and step == 1.0 and value >= 10:                    # "450 thousand"
            digits = raw.rstrip("0")
            step = 10.0 ** (len(raw) - len(digits))
        w = _WORD.match(t, end)
        noun = w.group(1) if w else ""
        if m.group("deg"):
            unit = UNITS[re.sub(r"\s", "", m.group("deg")).lower()]
        elif not unit and not m.group("pct") and noun.lower() in UNITS and (len(noun) > 1 or noun in "tgml"):
            unit = UNITS[noun.lower()]
        # "fell to -5" and "EGP -200" are below zero; "(100 + 50) - 30", "5 kg - 2 kg" and "- 30 people" are not
        sign = m.start("neg2") if m.group("neg2") else m.start() if m.group("neg") == "-" else -1
        neg = sign >= 0 and not t[sign + 1].isspace() and (bool(m.group("cur") and m.group("neg2")) or not _BEFORE_MINUS.search(t[max(0, sign - 24):sign]))
        s = -1.0 if neg else 1.0
        dec = len(raw.replace(",", ".").rsplit(".", 1)[1]) if step < 1 else 0
        out.append(Num(fine=(0.5 * 10.0 ** -dec if dec or scale != 1.0 else 0.0) * scale, raw=text[m.start():end].strip(" (") if len(text) == len(t) else m.group(0).strip(" ("),
                       start=m.start("n"), end=end, value=s * value * scale, step=step * scale,
                       cur=frozenset(cur), scale=scale, pct=bool(m.group("pct")), unit=unit,
                       alts=tuple(s * a * scale if a < 1e5 or scale == 1.0 else s * a for a in alts), noun=noun))
    for i, n in enumerate(out):
        n.after = t[n.end: out[i + 1].start if i + 1 < len(out) else len(t)].split("\n")[0]
    return tuple(out)


def ranges(text: str) -> list[tuple[int, int]]:
    """Where "30-60" and "30 to 60" stand: a range says less than either of its ends."""
    return [m.span() for m in re.finditer(r"\d[\d.,]*\s?(?:[%kKmM]|°\s?[CF]|million|billion)?\s?(?:[-\u2013\u2014]|to|and)\s?(?:US\$|[$€£]|[A-Z]{3} ?)?\d[\d.,]*",
                                          mask(text)) if not re.search(r"\band\b", m.group(0))
            or re.search(r"(?i)\bbetween\s+(?:[A-Z]{3}\s?|[$€£])?$", mask(text)[:m.start()])]


# ---------------------------------------------------------------------------------------------------------------- words
_STOP = set("""a am an the of in on at to for and or but with by from as is are was were be been being has have had do does did it
its this that these those they them their there here he she we you i our your my us not no yes so than then which who whom what when
where how much many all any some each will can also just only very now per about around roughly approximately nearly almost
exactly please file files data according shows show showed says say said states state stated given gives give reported report
your was made make makes total amount amounts figure figures number numbers value values came come stood stands reached reach
ended end company one two both left right first second""".split())
_AR_STOP = set("في من على إلى الى عن مع هذا هذه ذلك التي الذي كان كانت هو هي ما كم تم قد و أو او ثم".split())
_NORM = {"yearly": "year", "annual": "year", "annually": "year", "annum": "year", "monthly": "month", "weekly": "week",
         "daily": "day", "quarterly": "quarter", "revenues": "revenue", "people": "person", "staff": "person"}


def stem(w: str) -> str:
    w = w.lower().replace("ـ", "")
    if re.search(r"[\u0600-\u06ff]", w):
        w = re.sub(r"[\u064b-\u0652]", "", w).translate({ord("أ"): "ا", ord("إ"): "ا", ord("آ"): "ا", ord("ى"): "ي"})
        w = re.sub(r"^(?:وال|بال|لل|ال)(?=..)", "", w)
        return re.sub(r"(?<=...)(?:ة|ت|ه)$", "", w)
    if w in _NORM:
        return _NORM[w]
    for end in ("ies", "ing", "ed", "es", "s"):
        if w.endswith(end) and len(w) - len(end) >= 3 and not w.endswith("ss"):
            w = w[:-len(end)] + ("y" if end == "ies" else "")
            break
    return w[:-1] if w.endswith("e") and len(w) > 4 else w


def stems(text: str) -> set[str]:
    """The content words, cut to their stems."""
    out = set()
    for w in re.findall(r"[^\W\d_]+", plain(text)):
        if w.lower() not in _STOP and w not in _AR_STOP and (len(w) > 1 or w.isupper()):
            out.add(stem(w))
    return out


_LANG = {"en": "the of and to in is was are for that it on with by from at you not have has",
         "fr": "le la les des du et est une dans pour sur que qui avec au aux par pas en un",
         "de": "der die das und ist ein eine nicht mit von zu auf den dem im für war sind",
         "es": "el los las y es una en para con por que del no al se su como un",
         "it": "il lo gli e è una per con che di non del della nel sono un la",
         "pt": "o os as e é uma em para com por que do da não no na um dos",
         "nl": "de het een en van is dat niet met op voor zijn te in"}
_LANG = {k: set(v.split()) for k, v in _LANG.items()}


def language(text: str) -> str:
    """en, ar, fr, de ... by its small words; "" when it cannot be told."""
    if len(re.findall(r"[\u0600-\u06ff]", text or "")) > 0.3 * len(re.findall(r"[^\W\d_]", text or "")) > 0:
        return "ar"
    ws = [w.lower() for w in re.findall(r"[^\W\d_]+", text or "")]
    hits = sorted(((sum(w in v for w in ws), k) for k, v in _LANG.items()), reverse=True)
    return hits[0][1] if hits[0][0] >= 2 and hits[0][0] > hits[1][0] else ""


def fmt(v: float) -> str:
    return f"{v:,.2f}".rstrip("0").rstrip(".")
