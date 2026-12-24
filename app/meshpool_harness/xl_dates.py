"""A date or a time as its cell shows it: "5 Jan 2026" for d mmm yyyy, "05/01/2026" for dd/mm/yyyy, "Jan-26" for mmm-yy."""
from __future__ import annotations

import datetime as _dt
import re

_TOKEN = re.compile(r'"(?P<word>[^"]*)"|\\(?P<esc>.)|\[(?P<sum>h+|m+|s+)\]|\[[^\]]*\]|(?P<ampm>am/pm|a/p)|(?P<frac>\.0+)|'
                    r"(?P<tok>y+|m+|d+|h+|s+|e+)|_.|\*.|(?P<other>.)", re.I | re.S)
_MONTHS = ("January February March April May June July August September October November December").split()
_DAYS = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()


def show_date(v, fmt) -> str | None:
    """The text of a date, time or length of time in this number format; None when the format is not one for dates, or
    is Excel's own short date, which each computer shows in its own way."""
    f = str(fmt or "").split(";")[0].strip()
    if f.lower() in ("", "general", "@", "mm-dd-yy", "m/d/yy"):
        return None
    if isinstance(v, _dt.timedelta):
        secs, when = v.total_seconds(), None
    elif isinstance(v, _dt.datetime):
        secs, when = v.hour * 3600 + v.minute * 60 + v.second, v
    elif isinstance(v, _dt.time):
        secs, when = v.hour * 3600 + v.minute * 60 + v.second, None
    elif isinstance(v, _dt.date):
        secs, when = 0, v
    else:
        return None
    toks = [m for m in _TOKEN.finditer(f)]
    kinds = [(m.group("tok") or m.group("sum") or "")[:1].lower() for m in toks]
    if not any(kinds):
        return None
    marks = [i for i, k in enumerate(kinds) if k]
    half = any(m.group("ampm") for m in toks)
    hour = int(secs // 3600)
    out = []
    for i, m in enumerate(toks):
        if m.group("word") is not None or m.group("esc") or m.group("other"):
            out.append(m.group("word") if m.group("word") is not None else m.group("esc") or m.group("other"))
        elif m.group("ampm"):
            out.append(("AM" if hour % 24 < 12 else "PM")[:1 if len(m.group("ampm")) == 3 else 2])
        elif m.group("frac"):
            out.append("." + "0" * (len(m.group("frac")) - 1))
        elif m.group("sum"):
            whole = int(secs // {"h": 3600, "m": 60, "s": 1}[kinds[i]])
            out.append(str(whole).zfill(len(m.group("sum"))))
        elif m.group("tok"):
            k, n = kinds[i], len(m.group("tok"))
            at = marks.index(i)
            minute = k == "m" and n < 3 and ((at and kinds[marks[at - 1]] == "h") or
                                             (at + 1 < len(marks) and kinds[marks[at + 1]] == "s"))
            if k == "h":
                out.append(str((hour % 12 or 12) if half else hour % 24).zfill(min(n, 2)))
            elif minute:
                out.append(str(int(secs // 60) % 60).zfill(min(n, 2)))
            elif k == "s":
                out.append(str(int(secs) % 60).zfill(min(n, 2)))
            elif when is None:
                return None                                           # a time in a format for days
            elif k in "ye":
                out.append(f"{when.year % 100:02d}" if k == "y" and n <= 2 else str(when.year))
            elif k == "m":
                name = _MONTHS[when.month - 1]
                out.append(str(when.month).zfill(n) if n < 3 else name[:3] if n == 3 else name[0] if n == 5 else name)
            else:
                name = _DAYS[when.weekday()]
                out.append(str(when.day).zfill(n) if n < 3 else name[:3] if n == 3 else name)
    return "".join(out).strip()
