"""Full dates with their weekday, and the words and the language of a sentence, for agent/rightcheck.py. The numbers of a reply and of a file are
read by the figure book (engines/sheets/said.py), and only there.
"""
from __future__ import annotations

import calendar
import datetime as dt
import re

_ASCII = {**{ord(c): str(i) for i, c in enumerate("٠١٢٣٤٥٦٧٨٩")}, **{ord(c): str(i) for i, c in enumerate("۰۱۲۳۴۵۶۷۸۹")},
          ord("٬"): ",", ord("٫"): ".", ord("٪"): "%", 0x2212: "-", 0x202f: "\u00a0", 0x2009: "\u00a0",
          0x2019: "'", 0x2018: "'", 0x201c: '"', 0x201d: '"'}


def plain(text: str) -> str:
    """The text with ASCII digits, separators and quotes; every character stays at its place."""
    return str(text or "").translate(_ASCII)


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


def says_date(d: dt.date) -> str:
    return f"{d.day} {calendar.month_name[d.month]} {d.year}"


# ---------------------------------------------------------------------------------------------------------------- words
_STOP = set("""a am an the of in on at to for and or but with by from as is are was were be been being has have had do does did it
its this that these those they them their there here he she we you i our your my us not no yes so than then which who whom what when
where how much many all any some each will can also just only very now per about around roughly approximately nearly almost
exactly please file files data according shows show showed says say said states state stated given gives give reported report
your was made make makes total amount amounts figure figures number numbers value values came come stood stands reached reach
company one two both left right first second""".split())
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
