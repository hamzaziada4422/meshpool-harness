"""The period a heading names, and the next one written the way this heading is written.

    when(("Q", 8106), "Q2 26E")          When("cal", 3, 24318): a quarter, and the month it ends with (year * 12 + month)
    text_on("Q4 26E", a, b, around)      "Q1 27E"
    date_on(date(2026, 12, 31), 1)       date(2027, 1, 31): the end of a month stays the end of a month

Reading is `engines.sheets.words.period`. A period without a calendar (Year 3, Week 12) counts, and its kind is the letter it counts with."""
from __future__ import annotations

import calendar
import datetime as _dt
import re
import unicodedata
from typing import NamedTuple

from engines.sheets import words as W


class When(NamedTuple):
    """kind "cal": span months that end with month `end` (year * 12 + month; no year: 1 to 12). "day": a day. "Y", "Q", "M", "W", "N": the end-th one."""
    kind: str
    span: int
    end: int

    @property
    def year(self) -> int:
        return (self.end - 1) // 12

    @property
    def month(self) -> int:
        return (self.end - 1) % 12 + 1


_HALF = re.compile(r"[hs]([12])(?:\d\d)?|([12])[hs](?:\d\d)?")
_HALF_26 = re.compile(r"\s*[HhSs]Y?([12])[\s'\u2019-]{1,2}(\d\d)[AEFBPaefbp]?\s*")
_DAY = re.compile(r"(\d{1,4})([/.\-])(\d{1,2})\2(\d{1,4})")


def _months_in(text: str) -> list:
    """[(where it stands, the month)] of the month names in a text."""
    return [(m, W._MONTHS[w]) for m in re.finditer(r"[^\W\d_]+\.?", str(text)) for w in [W.norm(m[0]).strip(" .")] if w in W._MONTHS]


def when(period, text: str = "", dated: bool = False) -> When | None:
    """What `words.period` read, as the months it covers. text: the heading, which tells a half year from a June."""
    if not period:
        return None
    unit, n = period
    words = [] if dated else W.norm(text).split()
    half = next((int(m[1] or m[2]) for w in words for m in [_HALF.fullmatch(w)] if m), 0)
    if unit == "D":
        return When("day", 1, n)
    if unit == "Y":
        two, years = [] if dated else _months_in(text), re.findall(r"\d+", text)
        if len(two) == 2 and len(years) == 2 and n >= 1900:       # Apr 26 - Mar 27, read as the year it begins in
            first, last = (min((k for k in range(n - 1, n + 3) if k % 100 == int(y) % 100), default=None) for y in years)
            if first and last and 0 <= last - first <= 1:
                a, z = first * 12 + two[0][1], last * 12 + two[1][1]
                if 0 < z - a < 12:
                    return When("cal", z - a + 1, z)
        return When("Y", 1, n) if n < 1900 else When("cal", 6, n * 12 + 6 * half) if half else When("cal", 12, n * 12 + 12)
    if unit == "Q":
        return When("Q", 1, n) if 4 < n < 7000 else When("cal", 3, (n - 1) // 4 * 12 + 3 * ((n - 1) % 4 + 1))
    if unit == "M":
        two = [] if dated else _months_in(text)
        if len(two) == 2 and two[1][1] == (n - 1) % 12 + 1:       # Apr-Jun 2026, Jul-Dec, Apr 26 - Mar 27
            years = [int(y) % 100 for y in re.findall(r"\d+", text)]
            if len(years) == 2 and years[1] - years[0] == 1 and years[0] == (n - 1) // 12 % 100:
                n += 12
            return When("cal", (two[1][1] - two[0][1]) % 12 + 1, n)
        named = dated or "/" in text or _DAY.search(text) or any(w.strip(".") in W._MONTHS or W._cut(w)[0] in W._MONTHS for w in words)
        return When("cal", 1, n) if named else When("cal", 6, n) if half else When("M", 1, n) if n <= 600 else When("cal", 1, n)
    return When(unit, 1, n)


def read(v) -> When | None:
    """The period of a cell's value or of what somebody typed: 2029, "Q3 2028", "2027-12-31", a date."""
    if isinstance(v, str):
        m = re.fullmatch(r"\s*(\d{4})-(\d{1,2})(?:-(\d{1,2}))?(?:[ T].*)?", v)
        if m and 1 <= int(m[2]) <= 12:
            return When("cal", 1, int(m[1]) * 12 + int(m[2]))
        if v.strip().isdigit():
            v = int(v)
    if isinstance(v, (_dt.date, _dt.datetime)):
        return When("cal", 1, v.year * 12 + v.month)
    m = _HALF_26.fullmatch(v) if isinstance(v, str) else None
    return when(W.period(v), str(v)) if m is None else When("cal", 6, (2000 + int(m[2])) * 12 + 6 * int(m[1]))


def named_in(text: str) -> list[When]:
    """Every period that words name: "Net 2025-2027", "Cash at the end of Q4 2026"."""
    text = re.sub(r"\b([^\W\d_]{2}\d{2})[AEFBPaefbp]\b", r"\1", str(text).replace("_", " "))         # FY27E as FY27
    ws, out = W.norm(text).split(), []
    for n in (3, 2, 1):
        for k in range(len(ws) - n + 1):
            got = when(W.period(" ".join(ws[k:k + n])), " ".join(ws[k:k + n])) if any(c.isdigit() for w in ws[k:k + n] for c in w) or n == 1 else None
            if got and got not in out:
                out.append(got)
    years = W.years(text)
    finer = {w.year for w in out if w.kind == "cal" and w.span < 12}
    out = [w for w in out if not (w.kind == "cal" and w.span == 12) or w.year in years and w.year not in finer]
    if any(w.year for w in out if w.kind == "cal"):                # "Q4" of "Q4 2026", and "may" in a sentence
        out = [w for w in out if w.kind != "cal" or w.year]
    else:
        out = [w for w in out if w.span > 1 or any(W._MONTHS.get(x) == w.month and len(x) > 3 for x in ws)]
    return out + [w for y in years if y not in finer for w in [When("cal", 12, y * 12 + 12)] if w not in out]


# ------------------------------------------------------------------------------------------------ writing
# How months are written, to go on from the one that stands there. Reading them is words._MONTHS.
_CALENDARS = [x.split() for x in (
    "January February March April May June July August September October November December", "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec",
    "janvier février mars avril mai juin juillet août septembre octobre novembre décembre", "janv. févr. mars avr. mai juin juil. août sept. oct. nov. déc.",
    "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre", "ene feb mar abr may jun jul ago sep oct nov dic",
    "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre", "gen feb mar apr mag giu lug ago set ott nov dic",
    "Januar Februar März April Mai Juni Juli August September Oktober November Dezember", "Jan Feb Mär Apr Mai Jun Jul Aug Sep Okt Nov Dez",
    "يناير فبراير مارس أبريل مايو يونيو يوليو أغسطس سبتمبر أكتوبر نوفمبر ديسمبر")]


def _plain(w: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", w.casefold()) if not unicodedata.combining(c)).strip(".")


def _month(word: str, was: int, to: int, around) -> str:
    """The name of month `to` as `word`, the name of month `was`, is written. around: the other headings."""
    others = [w for t in around for w in re.findall(r"[^\W\d_]+\.?", str(t)) if W.norm(w).strip(" .") in W._MONTHS]
    own = next((w for w in others if W._MONTHS[W.norm(w).strip(" .")] == to and (len(w) <= 4) == (len(word) <= 4)), None)
    if own:
        return own
    best, score = None, 0
    for names in _CALENDARS:
        if _plain(names[was - 1]) != _plain(word):
            continue
        beside = [(names[W._MONTHS[W.norm(w).strip(" .")] - 1], w) for w in others]                 # Mär beside Jan and Feb is German, Mar is not
        n = 1 + sum((_plain(x) == _plain(w)) + (x.strip(".").casefold() == w.strip(".").casefold()) / 2 for x, w in beside) + (names[was - 1].casefold() == word.casefold()) / 2
        if n > score:
            best, score = names, n
    if best is None:
        return ""
    new = best[to - 1]
    if new.endswith(".") and not word.endswith(".") and not any(w.endswith(".") for w in others) and best[was - 1].endswith("."):
        new = new[:-1]
    return new.upper() if word.isupper() and len(word) > 1 else new[0].upper() + new[1:] if word[0].isupper() else new[0].lower() + new[1:]


def _digits(n: int, like: str) -> str:
    """A number in the digits and the width of the one that stands there."""
    zero = ord(like[0]) - unicodedata.digit(like[0])
    return "".join(chr(zero + int(c)) for c in f"{n:0{len(like)}d}")


def _last(year: int, month: int) -> int:
    return calendar.monthrange(year, month)[1]


def _both(text: str, two: list, a: When, b: When, around) -> str | None:
    """A heading from one month to another, so far on; each year goes with the month it follows, a single one with the last."""
    step, out, at = b.end - a.end, [], 0
    ends = [a.end - a.span + 1, a.end]
    years = list(re.finditer(r"\d{4}|\d{2}", text))
    for (m, month), end in zip(two, ends):
        new = _month(m[0], month, (end + step - 1) % 12 + 1, around)
        if not new or (end - 1) % 12 + 1 != month:
            return None
        out.append((m, new))
    for y, end in zip(years, ends if len(years) == 2 else ends[1:]):
        year = (end - 1) // 12
        if int(y[0]) not in (year, year % 100):
            return None
        out.append((y, _digits((end + step - 1) // 12 % (100 if len(y[0]) == 2 else 10000), y[0])))
    if len(years) > 2:
        return None
    done = []
    for m, new in sorted(out, key=lambda x: x[0].start()):
        done += [text[at:m.start()], new]
        at = m.end()
    return "".join(done) + text[at:]


def text_on(text: str, a: When, b: When, around=()) -> str | None:
    """The heading `text` of period a, for period b. None when it isn't clear how it goes on."""
    if a.kind != b.kind or a.span != b.span:
        return None
    if a.kind != "cal":
        runs = [m for m in re.finditer(r"\d+", text) if int(m[0]) == a.end]
        return text[:runs[-1].start()] + _digits(b.end, runs[-1][0]) + text[runs[-1].end():] if runs else None
    y0, y1, out, at = a.year, b.year, [], 0
    m = _DAY.search(text)
    if m:                                                          # 30/06/2027, 6/30/27, 2027-06-30
        p = [int(x) for x in m.group(1, 3, 4)]
        k = (2, 1, 0) if len(m[1]) == 4 else (0, 1, 2) if p[1] == a.month or a.span == 12 and p[1] <= 12 else (1, 0, 2)
        day, mon, year = (p[i] for i in k)
        full = year if year > 99 else 2000 + year
        if not 1 <= mon <= 12:
            return None
        to = full * 12 + mon + b.end - a.end
        new = [0, 0, 0]
        new[k[2]], new[k[1]] = (to - 1) // 12 % (100 if year < 100 else 10000), (to - 1) % 12 + 1
        new[k[0]] = _last((to - 1) // 12, (to - 1) % 12 + 1) if day == _last(full, mon) else min(day, _last((to - 1) // 12, (to - 1) % 12 + 1))
        return text[:m.start()] + m[2].join(_digits(n, w) for n, w in zip(new, m.group(1, 3, 4))) + text[m.end():]
    two = _months_in(text)
    if len(two) == 2 and a.span > 1:                               # Apr-Jun 2026, Apr 26 - Mar 27
        return _both(text, two, a, b, around)
    long = any(len(r) == 4 and int(r) == y0 for r in re.findall(r"\d+", text))
    done_year = done_part = False
    part0, part1 = (a.month - 1) // a.span + 1, (b.month - 1) // b.span + 1
    marks = {3: "qt", 6: "hs"}.get(a.span, "")
    for m in re.finditer(r"\d+|[^\W\d_]+\.?", text):
        w, new = m[0], None
        if w[0].isdigit():
            v, before, after = int(w), text[m.start() - 1:m.start()].casefold(), text[m.end():m.end() + 1].casefold()
            if marks and not done_part and len(w) == 1 and v == part0 and (before and before in marks or after and after in marks):
                new, done_part = _digits(part1, w), True
            elif len(w) == 4 and v in (y0, y0 + 1) and (v == y0 or done_year):
                new, done_year = _digits(v + y1 - y0, w), True
            elif len(w) == 2 and done_year and v == (y0 + 1) % 100 and (before == "/" or before and unicodedata.category(before) == "Pd"):        # 2025/26, and any dash
                new = _digits((y1 + 1) % 100, w)
            elif len(w) == 2 and not long and not done_year and v == y0 % 100:
                new, done_year = _digits(y1 % 100, w), True
            elif len(w) <= 2 and 1 <= v <= 31 and long and a.span == 1:                # 31 March 2027
                end = _last(y1, b.month)
                new = _digits(end if v == _last(y0, a.month) else min(v, end), w)
        elif a.span == 1 and W._MONTHS.get(W.norm(w).strip(" .")) == a.month:
            new = _month(w, a.month, b.month, around)
            if not new:
                return None
        if new is not None:
            out += [text[at:m.start()], new]
            at = m.end()
    if y1 != y0 and not done_year and y0 > 0 and any(len(r) in (2, 4) for r in re.findall(r"\d+", text)):
        return None
    new = "".join(out) + text[at:]
    got = when(W.period(new), new)
    return new if new != text and (got is None or (got.end - b.end) % 12 == 0) or a.month == b.month and new == text else None


def date_on(v, months: int = 0, days: int = 0):
    """A date so many months or days on; the last day of a month stays the last day."""
    if days:
        return v + _dt.timedelta(days=days)
    k = v.year * 12 + v.month - 1 + months
    y, m = k // 12, k % 12 + 1
    return v.replace(year=y, month=m, day=_last(y, m) if v.day == _last(v.year, v.month) else min(v.day, _last(y, m)))


def _alike(a: str, z: str) -> bool:
    """Two names that differ only in their numbers."""
    return bool(a and z) and re.sub(r"\d+", "0", a) == re.sub(r"\d+", "0", z)


def next_name(a, z) -> str | None:
    """What comes after two names in a list: Growth 2026, Growth 2027, then Growth 2028. None where they aren't one after the other."""
    if not isinstance(a, str) or not isinstance(z, str) or a == z:
        return None
    x, y = named_in(a), named_in(z)
    if len(x) == len(y) == 1 and x[0].kind == y[0].kind == "cal" and x[0].span == y[0].span == y[0].end - x[0].end:
        new = text_on(z, y[0], y[0]._replace(end=2 * y[0].end - x[0].end), [a])
        if new and text_on(a, x[0], y[0], [z]) == z:
            return new
    if not _alike(a, z):
        return None
    m, n = list(re.finditer(r"\d+", a)), list(re.finditer(r"\d+", z))
    out, at = [], 0
    for i, k in zip(m, n):
        if int(k[0]) - int(i[0]) not in (0, 1):
            return None
        out += [z[at:k.start()], _digits(2 * int(k[0]) - int(i[0]), k[0])]
        at = k.end()
    return "".join(out) + z[at:]
