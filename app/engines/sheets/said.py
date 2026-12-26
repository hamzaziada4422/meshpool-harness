"""The figures a memo, a slide or a reply says, and where they come from. Used by the figure book (engines/sheets/book.py). Code only.

    mentions(text) -> [Said]             "$412.6m", "8,5 %", "1.27x", "1,250": the number, what it counts and how finely it is written
    places(path) -> [Place]              every paragraph, cell and chart value of a document or a deck, with an address that can be written to
    Index(figures).find(said, near)      the figure of the book it is
    check(paths, figures, given, ...)    findings: from nowhere, beside another case or year, an assumption told as a fact"""
from __future__ import annotations

import re
import time
from bisect import bisect_left, bisect_right
from collections import defaultdict
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path

from engines.sheets import units as U
from engines.sheets.vocab import Words, brackets, cut, digits, outside

# ---- numbers as they are written -------------------------------------------------------------------------------------------
_ABROAD = r"mil\s+millones|" + "|".join(sorted((re.escape(w.rstrip(".")) + (rf"(?:\.(?=\s?(?:[A-Z]{{3}}|[\u20ac$\u00a3])))?" if len(w) < 5 else "") for w in {*U._ABROAD, "mio"} if " " not in w and not w.endswith(".")), key=len, reverse=True)) \
    + r"|miles(?=\sde\s)|mil(?=\s)|mila(?=\s)|T(?=\s?(?:\u20ac|EUR))|mds?(?=\s?(?:\u20ac|[$]|\u00a3|[A-Z]{3}))"
_WORDS = _ABROAD + r"|millions?|billions?|trillions?|thousands?|lakhs?|crores?|milliards?|milliers|bn|tn|mn|mm|cr|m|k|\u0645\u0644\u064a\u0648\u0646|\u0645\u0644\u0627\u064a\u064a\u0646|\u0645\u0644\u064a\u0627\u0631|\u0623\u0644\u0641|آلاف|مليارات|تريليون"
_SIGNS = "|".join(sorted((re.escape(c) for k in U._SIGNS for c in {k, k.upper()}), key=len, reverse=True))
_CUR = _SIGNS + r"|USD|EUR|GBP|" + "|".join(U._CODES)
_UNIT = r"%|\u066a|per\ ?cent|pour\ cent|percentage\ points?|pp|bps|basis\ points|x|\u00d7|times"
_SAID = re.compile(rf"""(?x)(?<![\w.,/])(?P<neg>(?:[-\u2212]|(?P<open>\())\s?)?(?P<cur>(?:{_CUR})\s?)?(?P<neg2>[-\u2212(])?
    (?P<n>\d{{1,3}}(?:,\d{{2,3}})*,\d{{3}}(?:\.\d+)?|\d{{1,3}}(?:[\u00a0\u202f\ ]\d{{3}})+(?:,\d+)?(?!\d)|\d{{1,3}}(?:\.\d{{3}})+(?:,\d{{1,2}})?(?![.,]?\d)|\d+(?:[.,]\d+)?)
    (?(open)(?P<shut>\)(?=\s?(?:{_UNIT}|(?i:{_WORDS})|B|{_CUR})(?![^\W\d_])))?)
    (?:(?P<s>\s?(?:(?i:{_WORDS})|B))(?![^\W\d_]))?
    (?:(?P<u>\s?(?:{_UNIT})(?![^\W\d_])))?
    (?:\s?(?:d['\u2019]|de\s|of\s)?(?P<cur2>{_CUR})(?![^\W\d_]))?""")
# a number that names a place or a thing: page 12, note 4, tranche 2, article 5
_PLACE = Words("page(s); p.; pp.; slide(s); section(s); sect.; clause(s); article(s); art.; chapter(s); appendix; annex(e); exhibit(s); figure(s); fig.; table(s); chart(s); note(s); item(s); step(s); phase(s); "
               "stage(s); part(s); tranche(s); series; class; type; tier; level; option; version; rule(s); ifrs; ias; asc; gaap; no; no.; n\u00b0; no; #; unit; building; week; day; month; year; quarter; round; "
               "lot; case; scenario; \u0635\u0641\u062d\u0629; \u0634\u0631\u064a\u062d\u0629; \u0627\u0644\u0628\u0646\u062f; \u0627\u0644\u0645\u0627\u062f\u0629")
_ABOUT = Words("about; around; roughly; approximately; approx; approx.; circa; ca; ca.; c.; some; nearly; almost; close to; over; above; under; below; more than; less than; just; well; at least; at most; up to; "
               "environ; pr\u00e8s de; plus de; moins de; ~; \u2248; >; <; \u2265; \u2264; \u062d\u0648\u0627\u0644\u064a; \u0646\u062d\u0648; \u0623\u0643\u062b\u0631 \u0645\u0646; \u0623\u0642\u0644 \u0645\u0646")
_TO = {"-", "\u2013", "\u2014", "to", "and", "\u00e0", "et", "\u0625\u0644\u0649"}
_SPACES = "\u00a0\u202f "
LIMIT = 5.0            # seconds of work for the files of one check: what is left over is said, not waited for


@dataclass
class Said:
    start: int
    end: int
    text: str
    n: float                        # the number as written, without its sign
    places: int
    kind: str                       # money, %, x, bps, num
    scale: float                    # what one of it is worth: 1e6 for "$1.2m", .01 for a percentage
    cur: str = ""
    neg: bool = False
    about: bool = False
    sep: bool = False               # written with thousands separators
    may: frozenset = frozenset()    # every currency its name may be: "pounds" are \u00a3 or EGP
    other: float = 0.0              # "3.400" may also be 3,400: nothing in the text says which

    @property
    def unit(self) -> str:
        """The unit written beside it: "$m", "%", "x", "bps", "" when there is none."""
        return "" if self.kind == "num" else U.make(self.cur, self.scale) if self.kind == "money" else self.kind

    def other_money(self, cur: str) -> bool:
        """The other figure is of another currency than this one."""
        return bool(self.cur and cur and cur != self.cur and cur not in self.may)

    @property
    def value(self) -> float:
        return self.n * self.scale

    @property
    def half(self) -> float:
        return .505 * 10 ** -self.places * self.scale

    @property
    def round_to(self) -> float:
        """What the last figure that is no zero at the end is worth: 10,000 in "350,000". Without a digit after the point only."""
        n = int(self.n) if not self.places and self.n == int(self.n) else 0
        return 10 ** (len(str(n)) - len(str(n).rstrip("0"))) * self.scale if n else 0.0

    @property
    def fine(self) -> bool:
        """Written with three figures or more that are no zeros at an end: few others are the same by chance."""
        return len(digits(f"{self.n:.{self.places}f}").strip("0")) >= 3

    @property
    def counts(self) -> bool:
        """A bare whole number: how many of something, not a figure of the model."""
        return self.kind == "num" and not self.places


def _number(t: str) -> tuple[float, int, bool]:
    """(what it is worth, its places, whether it is written with thousands separators) of "1,250.5", "1 250,5" or "8,5"."""
    first, *more = t.split(".")[0].split(",")
    spaced = any(c in t for c in _SPACES)
    if more and first != "0" and len(first) <= 3 and len(more[-1]) == 3 and all(len(x) in (2, 3) for x in more) and not spaced:          # 1,250,000 and 12,50,000
        return float(t.replace(",", "")), len(t.partition(".")[2]), True
    whole, comma, rest = t.partition(",")
    if whole.count(".") > 1 or comma and "." in whole and "." not in rest:                                             # 1.250.000 and 1.234,56
        return float(whole.replace(".", "") + ("." + rest if rest else "")), len(rest), True
    a, _, b = "".join(c for c in t if c not in _SPACES).replace(",", ".").partition(".")
    return float(a + ("." + b if b else "")), len(b), spaced


_POINT = re.compile(r"\d{1,3}\.\d{3}")


def _thousand(raw: str, comma: bool, s: str, unit: str, after: bool) -> bool:
    """Is the point of "640.000" between thousands? comma: the text writes 3,5 for three and a half. after: its currency follows it and has no scale."""
    return _POINT.fullmatch(raw) is not None and raw[0] != "0" and unit not in ("x", "\u00d7") and (comma or raw.endswith(".000") or after or s in U._ABROAD or s in ("t", "miles", "mil", "mila"))


_TYPED = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)+(?![\w]|[.,]\d)")
_ENGLISH = {"the", "of", "and", "is", "are"}


def marks(text: str) -> tuple[int, int, int]:
    """How often a text writes 8.5 and 1,234.5, how often 8,5 and 1.234,5, and how often a point between thousands."""
    point = comma = dots = 0
    for m in _TYPED.finditer(text):
        x = m.group(0)
        if x.count(",") == 1 and (len(x.rpartition(",")[2]) in (1, 2) or x[:2] == "0,"):
            comma += 1
            dots += "." in x
        elif x.count(".") == 1 and (len(x.rpartition(".")[2]) in (1, 2) or x[:2] == "0.") or x.count(",") > 1 or "," in x and "." in x:
            point += 1
        elif "." in x:
            dots += 1
    return point, comma, dots


def decimal(text: str) -> bool | None:
    """Does a text write three and a half as 3,5? None when nothing in it says so: there "1,240" can be two numbers."""
    t = U.western(text)
    point, comma, _ = marks(t)
    if point != comma:
        return comma > point
    return False if _ENGLISH & set(re.findall(r"[a-z]+", t.lower())) else None


def other(s: "Said") -> "Said":
    """The second number that a form like "1.240" or "1,240" can be."""
    fine = s.other < s.n
    return replace(s, n=s.other, places=3 if fine else 0, sep=not fine, other=0.0)


def _told(t: str, a: int) -> tuple[str, float, bool] | None:
    """(currency, scale, is the scale a word of a language that writes 8,5) told in words right before a figure: "Umsatz in Tausend Euro 8.110", "(en milliers d'euros) : 8 110"."""
    before = t[max(0, a - 60):a].replace("\n", "\x00").rpartition("\x00")[2].rstrip(" :=)(\u00a0\u202f")
    if not before or before[-1:] in ".;,!?" or digits(before[-1:]):
        return None
    if not any(w in U._SCALE or w in U._ABROAD or U._arabic(w) in U._SCALE or w == "miles" for w, _, _ in cut(before)[-6:]):
        return None
    cur, scale = U.parts(U.told_last(before))
    return (cur, scale, any(w in U._ABROAD or w in ("miles", "milliers") for w, _, _ in cut(before)[-6:])) if scale > 1 else None


def value(text: str) -> float | None:
    """What a cell of text is worth when it is one number and nothing else: "EGP 1,250.50", "(300)", "2026"."""
    t = U.western(str(text)).strip()
    at = [i for i, c in enumerate(t) if digits(c)]
    if not at or not all(digits(c) or c in ".," + _SPACES for c in t[at[0]:at[-1] + 1]):
        return None
    got = mentions(t)                                      # "23,6 Mio. \u20ac"
    if len(got) == 1 and got[0].scale > 1 and not any(c.isalnum() for c in t[:got[0].start] + t[got[0].end:]):
        return -got[0].value if got[0].neg else got[0].value
    point = t[at[0] - 1:at[0]] == "." and "." not in t[at[0]:at[-1]]       # ".5"
    head, tail = t[:at[0] - point].strip(), t[at[-1] + 1:].strip()
    neg = head[:1] in ("-", "\u2212") or head[-1:] in ("-", "\u2212") or "(" in head and tail[-1:] == ")"
    if any(x and (len(x.split()) > 2 or not U.currency(x)[0]) for x in (head.strip("-+\u2212( "), tail.strip("(). "))):
        return None
    try:
        n = _number("0" * point + t[at[0] - point:at[-1] + 1])[0]
    except ValueError:
        return None
    return -n if neg else n


def _names_a_thing(t: str, m, n: float, places: int, sep: bool, b: int) -> bool:
    """A number without a unit that is no figure: "3rd", "COVID-19", "page 4", "2026", "2.1 Returns", "3-year"."""
    before, after = t[max(0, m.start() - 60):m.start()], t[b:b + 24]       # what stands far away says nothing, and a long text is not cut again for each figure
    x = after[1:] if after[:1] in ("-", "\u2010", "\u2011") else after
    if x[:1].isascii() and x[:1].isalpha() or after[:1] in ("-", "\u2010", "\u2011", "/") and digits(after[1:2]):
        range_ = _SAID.match(t, b + 1 + (after[1:2] in (" ", *"$\u20ac\u00a3"))) if after[:1] == "-" else None
        return not (range_ and (range_.group("u") or range_.group("s")))
    if places == 0 and not sep and 1900 <= n <= 2100 or _PLACE.ends(before):
        return True
    if before[-1:] in ("-", "\u2010", "\u2011", "&") and before[-2:-1].isascii() and before[-2:-1].isalpha():
        return True
    if before.strip() or m.start() > 60 and t[:m.start()].strip():
        return False
    rest = after.lstrip("0123456789.)")                     # the number of a list or of a heading
    return after[:1] in (".", ")") and after[1:2].isspace() and n < 100 and not places or bool(places) and n < 30 and rest[:1].isspace() and "A" <= rest.lstrip()[:1] <= "Z"


def mentions(text: str, comma: bool | None = None) -> list[Said]:
    """The figures in a text. Dates, years, page numbers, list numbers and the like are none. comma: whether its file writes 3,5 for three and a half."""
    t = U.western(text)
    if not digits(t):
        return []
    taken = [(a, b) for a, b, kind, _ in U.dates(t) if kind in ("name", "day", "clock", "span")]
    out: list[Said] = []
    comma = decimal(t) if comma is None else comma
    for m in _SAID.finditer(t):
        a, b = m.start("n"), m.end()
        raw, unit, cur = m.group("n"), (m.group("u") or "").strip().lower(), (m.group("cur") or m.group("cur2") or "").strip()
        named = 0                                           # where the currency begins that follows by its name: "12 million Egyptian pounds"
        if not m.group("cur2") and (got := U.name_after(t, b)) and not (cur and U.currency(cur)[0]):
            named, cur, b = b, t[got[0]:got[1]], got[1]
        if any(x < m.end("n") and a < y for x, y in taken):
            continue
        s = " ".join((m.group("s") or "").lower().split()).rstrip(".")
        if s in ("mil", "mila") and not cur:                # "120 mil euros"
            s, b = "", m.start("s")
        code, may, alone = U.currency(cur) if cur else ("", frozenset(), True)
        if cur and not s and not alone and not (len(raw) > 4 and not raw.isdigit() and digits(raw[-3:]) == raw[-3:]):     # "3 won" is a verb, COP 28 a conference
            b = named or (m.end("cur2") - len(m.group("cur2")) if m.group("cur2") else b)
            cur, code, may = "", "", frozenset()
        if s == "cr" and not cur:                           # 1,200 cr: a credit
            s, b = "", m.start("s")
        if s and len(s) <= 2 and not cur and s != "t" and m.group("s").strip() != s and not {".", ","} & set(raw):
            continue                                        # "12M" is twelve months, "2B" a tranche; "$12M" and "12.5M" are figures
        told = None if s or unit or cur else _told(t, m.start())
        spaced = " " in raw and "," not in raw and not (s or unit or cur or told)
        n, places, sep = _number(raw.split(" ")[0] if spaced else raw)
        big, two = _thousand(raw, comma or told is not None and told[2], s, unit, bool(cur and not m.group("cur") and not s)), 0.0
        if big:
            n, places, sep = float(raw.replace(".", "")), 0, True
        elif _POINT.fullmatch(raw) and raw[0] != "0" and not unit:
            two = float(raw.replace(".", ""))
        elif comma is not False and re.fullmatch(r"[1-9]\d{0,2},\d{3}", raw):          # "1,240" in a file that writes 8,5 is one and a quarter
            two = float(raw.replace(",", "."))
            if comma:
                n, two, places, sep = two, n, 3, False
        if spaced:
            b = a + len(raw.split(" ")[0])
        if not (s or unit or cur) and _names_a_thing(t, m, n, places, sep, b):
            continue
        scale = 1e3 if s in ("t", "miles", "mil", "mila") else U._SCALE.get(s, 1.0)
        if told:
            code, scale, s = told[0], told[1], "k"
        kind = "%" if unit.startswith(("%", "\u066a", "per", "pour", "pp")) else "bps" if unit.startswith(("bps", "basis")) else "x" if unit else "money" if cur or s else "num"
        scale = .01 if kind == "%" else 1e-4 if kind == "bps" else scale
        neg = bool(m.group("shut")) or bool(m.group("neg") or m.group("neg2")) and ("(" not in (m.group("neg") or "") + (m.group("neg2") or "") or t[b:b + 1] == ")" and not t[max(0, m.start() - 2):m.start()].strip()[-1:].isalpha())
        start = m.start("cur") if m.group("cur") and cur else a
        out.append(Said(start, b, text[start:b], n, places, kind, scale, code, neg, _ABOUT.ends(t[max(0, start - 16):start]) is not None, sep, may, two))
    for x, y in zip(out, out[1:]):                          # "3 to 5%", "$10-12m": the first has the unit of the second
        if t[x.end:y.start].strip() in _TO and y.kind != "num" and (x.kind == "num" or x.kind == y.kind == "money" and x.scale == 1 < y.scale):
            x.kind, x.scale, x.cur, x.may = y.kind, y.scale, x.cur or y.cur, x.may or y.may
    return out


# ---- words -----------------------------------------------------------------------------------------------------------------
_SMALL = set("the a an of in on at to for and or by with from is are was be as per its our we this that les des du de la le et en au aux un une sur pour total value year years".split())


def _stem(w: str) -> str:
    for end in ("ing", "ed", "es", "s"):
        if w.endswith(end) and len(w) - len(end) >= 3 and not w.endswith("ss"):
            return w[:-len(end)] if end != "es" else w[:-1]
    return w


_WORD = re.compile(r"\d+(?:,\d{3}(?!\d))*(?:\.\d+)?|[^\W\d_]+")


def _spots(t: str) -> list[tuple[int, int, str]]:
    return [(m.start(), m.end(), _stem(m.group(0).replace(",", ""))) for m in _WORD.finditer(U.western(t).lower())]


def toks(t: str) -> list[str]:
    return [w for _, _, w in _spots(t)]


def _set(t: str) -> set[str]:
    return set(toks(t)) - _SMALL


def _cover(want: set, have: set) -> float:
    return len(want & have) / len(want) if want else 0.0


# ---- the figures of the book, ready to be looked up --------------------------------------------------------------------------
def base(fig: dict) -> tuple[str, float, str]:
    """(kind, what the figure is worth, its currency): ("money", 412.6e6, "$")."""
    u, v = fig.get("unit") or "", float(fig["value"])
    if u == "%":
        return "%", v, ""
    if u == "x":
        return "x", v, ""
    if u == "bps":
        return "%", v / 1e4, ""
    if u and U.money(u):
        cur, scale = U.parts(u)
        return "money", v * scale, cur
    return "num", v * U.size(u), ""                          # 320 "thousand cases" are 320,000


def cell(fig: dict) -> tuple[float, str]:
    """(the number that a reader sees in the cell, the unit that its number format shows): (8.5, "%"), (412.6, "") under a heading that says $m."""
    unit = fig.get("unit") or ""
    own = fig.get("own", unit)
    return float(fig["value"]) * (100 if unit == "%" and (own == "%" or fig.get("points")) else 1), own


def _step(fig: dict) -> float:
    """What the last place that the sheet shows of a figure is worth: 1,000 for a whole number in \u00a3k."""
    v, unit = cell(fig)[0], fig.get("unit") or ""
    return 10.0 ** -len(str(fig.get("format") or "0").partition(".")[2]) * {"%": .01 if v != fig["value"] else 1.0, "bps": 1e-4}.get(unit, U.size(unit))


class Index:
    def __init__(self, figures):
        self.figs = [f for f in figures if isinstance(f.get("value"), (int, float))]
        self.kind, self.cur, vals = [], [], []
        for i, f in enumerate(self.figs):
            k, v, c = base(f)
            self.kind.append(k), self.cur.append(c)
            vals.append((abs(v), i))
        vals.sort()
        self.things = {w[-1] for f, k in zip(self.figs, self.kind) if k == "num" and f.get("unit") and (w := toks(f["unit"]))}      # what the book counts: "cases"
        priced = {w[0] for f in self.figs for x in (f["name"], f.get("unit") or "") for a, y, _ in U.per(x) if (w := toks(x[y:])[:1]) and not U.TIME.starts(x[y:])}
        self.loose = [bool(f.get("loose")) for f in self.figs]                          # a heading may give its unit, and may not mean this line
        self.count = [k != "%" and k != "x" and (not c or l) and not U.AMOUNT.find(f["name"]) and bool(f.get("counted") or k == "num" and f.get("unit") or (w := _core(f)) and {w[0], w[-1]} & (self.things | priced))
                      for f, k, c, l in zip(self.figs, self.kind, self.cur, self.loose)]              # "Total cases": how many, whatever scale stands beside it
        self.vals, self.at = [v for v, _ in vals], [i for _, i in vals]
        self.own = [abs(float(f["value"])) for f in self.figs]
        order = sorted(range(len(self.figs)), key=lambda i: self.own[i])
        self.own_vals, self.own_at = [self.own[i] for i in order], order
        self.names: dict = defaultdict(list)               # the words of a name, in order -> its figures
        self.words = []
        for i, f in enumerate(self.figs):
            core = _core(f)
            self.words.append(set(core) or _set(f["name"]))
            if core and not f.get("axis"):
                self.names[core].append(i)
        self.first: dict = defaultdict(list)
        for core in self.names:
            self.first[core[0]].append(core)
        for v in self.first.values():
            v.sort(key=len, reverse=True)

    def _between(self, vals, at, lo, hi):
        return [at[j] for j in range(bisect_left(vals, lo), bisect_right(vals, hi))]

    def fits(self, s: Said) -> list[int]:
        """The figures this may be: the same at the places it is written with, whatever scale it is written in."""
        tol = max(s.half, .05 * s.value if s.about else 0.0) + 1e-12 * max(1.0, s.value)
        zeros = .5 * s.round_to if s.kind in ("num", "money") else 0.0
        out = []
        for i in self._between(self.vals, self.at, s.value - max(tol, zeros), s.value + max(tol, zeros)):
            k = self.kind[i]
            # zeros at the end may be rounding, but no coarser than the sheet itself: \u00a3350,000 is the 350.077 that a sheet in \u00a3k shows as 350
            if (gap := abs(base(self.figs[i])[1]) - s.value) and abs(gap) > max(tol, min(zeros, .5 * _step(self.figs[i])) + 1e-9 * s.value):
                continue
            if k == s.kind or s.kind == "bps" and k == "%" or {k, s.kind} == {"%", "x"} and self.own[i] < 1.5 or k == "num" and s.kind != "x" and s.kind != "%" or s.kind == "num" and s.scale == 1:
                if not s.other_money(self.cur[i]) and not (s.kind == "money" and k == "num" and self.figs[i].get("unit")) and not (s.cur and self.count[i]):      # cases are not pounds
                    out.append(i)
        tol = max(.505 * 10 ** -s.places, .05 * s.n if s.about else 0.0) + 1e-9 * max(1.0, s.n)
        for i in self._between(self.own_vals, self.own_at, s.n - tol, s.n + tol):      # the number of the cell itself: a table that gives the unit once, a sheet that gives none
            if i not in out and (s.kind == "num" or s.kind == "money" and self.kind[i] == "num" and s.scale > 1 or self.loose[i] and (s.scale <= 1 or self.kind[i] == "num") and (s.scale >= 1 or s.n > 1.5) and not (s.cur and self.count[i])):
                out.append(i)
        if s.kind in ("%", "bps"):                           # a share that its cell shows as 0.08
            out += [i for i in self._between(self.own_vals, self.own_at, s.value - s.half, s.value + s.half) if self.loose[i] and i not in out]
        if s.kind in ("num", "money"):
            if s.kind == "num" and s.n <= 1000:
                out += [i for i in self._between(self.vals, self.at, (s.n - tol) / 100, (s.n + tol) / 100) if self.kind[i] == "%" and i not in out]
        return out or (self.fits(other(s)) if s.other else out)

    def like(self, i: int, s: Said) -> bool:
        """A line under "$m" may be a ratio all the same, and "21%" beside revenue of 1,200 is no wrong revenue: only one of about its size is meant for it."""
        return s.kind not in ("%", "x", "bps") or any(.75 * x <= self.own[i] <= 1.25 * x for x in (s.n, s.value))

    def slip(self, s: Said, have: set, wide: set, when: list[str], fit: list[int]) -> dict | None:
        """The figure that this one was meant to be: its name stands here, and it is one or two steps of the last digit away. have: the words of the
        sentence, wide: of the paragraph. fit: figures that it equals; where nothing here speaks of them that is chance."""
        best = None
        if any(_cover(self.words[i], have) >= .34 or self.figs[i].get("grid") or self.figs[i].get("axis") for i in fit):
            return None
        for i in self._between(self.vals, self.at, .85 * s.value, 1.15 * s.value) if not s.about else ():
            f = self.figs[i]
            step = max(2 * s.half / 1.01, min(s.round_to, _step(f))) if s.kind in ("num", "money") else 2 * s.half / 1.01
            gap = abs(abs(base(f)[1]) - s.value)
            if self.kind[i] != s.kind or s.other_money(self.cur[i]) or f.get("axis") or not .5 * step < gap <= 1.6 * step:
                continue
            on = [U.same_period(f["date"], w) for w in when] if f["date"] else []
            mine, rest = self.case_words(i) if f["case"] else (set(), [])
            here = bool(mine) and _cover(mine, wide) >= .6
            if on and not any(on) or not here and any(_cover(o, wide) >= .6 for o in rest):
                continue
            score = _cover(self.words[i], have) + .3 * (any(on) + here)
            if _cover(self.words[i], have) >= .5 and score >= .66 and (best is None or score > best[0]):
                best = (score, f)
        return best[1] if best else None

    def bound(self, text: str) -> list[tuple[int, int, tuple]]:
        """[(start, end, name)] of the names of the book in a text, the longest at each place."""
        ws = _spots(text)
        out, i = [], 0
        while i < len(ws):
            hit = 0
            for core in self.first.get(ws[i][2], ()):
                j, k = i, 0
                while j < len(ws) and k < len(core) and j - i < len(core) + 3:
                    if ws[j][2] == core[k]:
                        k += 1
                    elif ws[j][2] not in _SMALL:
                        break
                    j += 1
                if k == len(core):
                    out.append((ws[i][0], ws[j - 1][1], core))
                    hit = j - i
                    break
            i += hit or 1
        return out

    def score(self, i: int, near: set, text: str = "") -> tuple:
        f = self.figs[i]
        name = _cover(self.words[i], near)
        case = 0.0
        if f["case"]:
            mine, others = self.case_words(i)
            case = 1.0 if mine and _cover(mine, near) >= .6 else -1.0 if any(_cover(o, near) >= .6 for o in others) else 0.0
        when = 0.0
        if f["date"] and (ps := periods(text)):
            when = 1.0 if any(U.same_period(f["date"], p) for p in ps) else -1.0
        return (round(name, 2), case + when, not f.get("hidden"), not f.get("axis"), not f.get("link"))

    def case_words(self, i: int) -> tuple[set, list[set]]:
        """What tells this case from the other cases of the same figure: (its words, the words of the others)."""
        if not hasattr(self, "_cases"):
            self._cases: dict = {}
        core = _core(self.figs[i])
        if core not in self._cases:
            sets = {}
            for j in self.names.get(core, ()):
                if c := self.figs[j]["case"]:
                    sets.setdefault(c, set(toks(c)) - _SMALL or set(toks(c)))
            common = set.intersection(*sets.values()) if len(sets) > 1 else set()
            self._cases[core] = {c: (s - common or s) for c, s in sets.items()}
        d = self._cases[core]
        c = self.figs[i]["case"]
        return d.get(c, set(toks(c))), [s for k, s in d.items() if k != c]

    def find(self, s: Said, near: str, only=None):
        got = [i for i in self.fits(s) if only is None or self.figs[i]["id"] in only]
        if not got:
            return None
        have = _set(near)
        ranked = sorted(((self.score(i, have, near), -n, i) for n, i in enumerate(got)), reverse=True)
        best = ranked[0]
        if best[0][0] >= .5 and best[0][1] >= 0 or best[0][0] >= .5 and only is not None:
            return self.figs[best[2]]
        names = {(_core(self.figs[i]), self.figs[i]["case"], self.figs[i]["date"]) for i in got}
        exact = s.fine and s.kind != "num"
        if len(names) == 1 and (exact or only is not None) and best[0][1] >= 0 and (only is not None or best[0][0] > 0):
            return self.figs[got[0]]
        return None


def _core(fig: dict) -> tuple:
    """The words of a name in order, without its year and unit."""
    n = outside(U.undated(U.label_unit(fig["name"])[0]))
    return tuple(w for w in toks(n) if w not in _SMALL) or tuple(toks(n))


periods = U.periods


# ---- the places of a file ----------------------------------------------------------------------------------------------------
@dataclass
class Place:
    where: str                      # an address: "p12", "s2/h5/p0", "s2/h7/r1c2p0", "s2/h8/v0.1"
    text: str
    here: str                       # the place in plain words: slide 2, "Returns"
    nodes: list = field(default_factory=list)
    title: bool = False
    head: str = ""                  # the heading or slide title it stands under
    row: str = ""                   # of a cell or a chart value: the name of its row, of its column, and the unit the table gives
    col: str = ""
    unit: str = ""
    table: object = None
    rc: tuple = ()
    value: float | None = None      # of a chart value
    key: str = ""                   # an address that outlives a slide put in front, and the name of our bookmark in a paragraph
    mark: str = ""
    comma: bool | None = None       # the file writes 8,5
    still: bool = False             # seen, and not written into: the names under a chart come from its own workbook


W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
_SKIP = ("}Fallback", "}del", "}moveFrom")


def _own(el, tag_p: str, tag_t: str) -> list:
    """The text nodes of a paragraph, not those of a box inside it."""
    out = []
    for t in el.iter(tag_t):
        up = t.getparent()
        while up is not None and up.tag != tag_p and not up.tag.endswith(_SKIP):
            up = up.getparent()
        if up is el:
            out.append(t)
    return out


def _joined(nodes) -> str:
    return "".join(n.text or "" for n in nodes)


def _grid(cells: dict, corner: str = "") -> dict:
    """{(r, c): (row name, column name, unit)} of a table given as {(r, c): text}."""
    out = {}
    cols = {c for _, c in cells}
    for (r, c), t in cells.items():
        head = next((cells[q, c] for q in range(r - 1, -1, -1) if (cells.get((q, c)) or "").strip() and not _bare(cells[q, c])), "")
        over = " ".join(dict.fromkeys(x for q in range(0, r) if (x := (cells.get((q, c)) or "").strip()) and not _bare(x)))
        name = next((cells[r, x] for x in range(0, c) if (cells.get((r, x)) or "").strip() and not _bare(cells[r, x])), "")
        unit = next((u for x in sorted(cols) if x != c and (u := U.parse_unit(cells.get((r, x), "")))), "") or U.label_unit(name)[1] or U.parse_unit(head) or U.label_unit(head)[1] or U.parse_unit(cells.get((0, 0), ""))
        out[r, c] = (name.strip(), (over or head).strip(), unit)
    return out


@lru_cache(maxsize=20000)
def _bare(t: str) -> bool:
    """A cell that holds one figure and nothing else: "412.6", "(1.2)", "8.5%", "23,6 Mio. \u20ac". It names no row and no column."""
    t = " ".join(t.split())
    if not digits(U.western(t)) or U.period(t):
        return False
    got = mentions(t)
    return value(t) is not None or len(got) == 1 and not any(c.isalnum() for c in t[:got[0].start] + t[got[0].end:])


def open_file(path):
    ext = Path(path).suffix.lower()
    if ext == ".docx":
        from docx import Document
        return Document(str(path))
    from pptx import Presentation
    return Presentation(str(path))


class Places(list):
    """The places of a file. unread: [the page where the reading stopped or 0, pages without a word on them]; [] when it was read whole."""
    unread: list = []


def places(path, doc=None, whole: bool = False) -> Places:
    """Where text stands in a file. whole: also in headers, footers, notes, diagrams and the names under a chart."""
    pls = _places(path, doc, whole)
    comma = decimal("\n".join(p.text for p in pls if p.value is None))
    for p in pls:
        p.comma = comma
    return pls


TEXTS = (".md", ".txt", ".html", ".htm")


def _places(path, doc, whole: bool) -> Places:
    ext = Path(path).suffix.lower()
    if ext in (".docx", ".pptx"):
        doc = doc or open_file(path)
        out = _word(doc) if ext == ".docx" else _deck(doc, whole)
        return Places(out + _aside(doc) if whole else out)
    if ext == ".pdf":
        return _pages(path)
    if ext in TEXTS:                                       # read, and not written into
        from meshpool_harness import docread
        t = docread.decode_text(Path(path).read_bytes())
        t = docread._strip_html(t) if ext.startswith(".htm") else t
        return Places(Place(f"l{i}", x.strip(), f"line {i + 1}", still=True) for i, x in enumerate(t.splitlines()) if x.strip())
    return Places()


def _pages(path) -> Places:
    """The lines of a PDF, every page of it."""
    from meshpool_harness import pdfium_lock as PL
    out, n, end, blind = Places(), 0, time.monotonic() + 4 * LIMIT, []
    with PL.reader(path) as r:
        for i, page in enumerate(r.pages, 1):
            if time.monotonic() > end:
                out.unread = [i, []]
                break
            lines = [x.strip() for x in (page.extract_text() or "").splitlines() if x.strip()]
            blind += [] if lines else [i]
            for x in lines:
                out.append(Place(f"l{n}", x, f"page {i}"))
                n += 1
    if blind:                                              # the picture of a page
        out.unread = [(out.unread or [0])[0], blind]
    return out


def unread(part: list, lang: str = "en") -> str:
    """That part in words: "from page 41 on, page 3"."""
    if not part:
        return ""
    on, page, more = _UNREAD.get(lang[:2], _UNREAD["en"])
    return ", ".join([on.format(n=part[0])] * bool(part[0]) + [page.format(n=n) for n in part[1][:4]] + [more.format(n=len(part[1]) - 4)] * (len(part[1]) > 4))


_UNREAD = {"en": ("from page {n} on", "page {n}", "{n} more pages"), "fr": ("\u00e0 partir de la page {n}", "page {n}", "{n} autres pages"),
           "ar": ("\u0645\u0646 \u0627\u0644\u0635\u0641\u062d\u0629 {n} \u0625\u0644\u0649 \u0627\u0644\u0646\u0647\u0627\u064a\u0629", "\u0627\u0644\u0635\u0641\u062d\u0629 {n}", "{n} \u0635\u0641\u062d\u0627\u062a \u0623\u062e\u0631\u0649")}


class _Alt:
    """The words behind a picture, for who cannot see it: an attribute that is read and written like a text."""

    def __init__(self, el):
        self.el = el

    text = property(lambda self: self.el.get("descr") or "", lambda self, t: self.el.set("descr", t))


_PARTS = {"header": "the page header", "footer": "the page footer", "footnotes": "a footnote", "endnotes": "an endnote", "comments": "a comment", "comment": "a comment", "data": "a diagram",
          "slideLayout": "the slide layout", "slideMaster": "the slide master", "document": "", "slide": ""}


def _aside(doc) -> list[Place]:
    """What a reader of the body does not see: headers, footers, footnotes, comments, diagrams, layouts, and the words behind the pictures of every part."""
    from docx.opc.part import XmlPart as WordPart
    from lxml import etree
    from pptx.opc.package import XmlPart as SlidePart
    out = []
    for part in doc.part.package.iter_parts():
        name = str(part.partname).strip("/")
        kind = name.rpartition("/")[2].removesuffix(".xml")
        plain = _PARTS.get(kind.rstrip("0123456789"))
        if plain is None or not name.startswith(("word/", "ppt/")) or not name.endswith(".xml"):
            continue
        if isinstance(part, (WordPart, SlidePart)):
            root = part._element
        else:                                              # kept as bytes by the reader: written back when the file is saved
            root = etree.fromstring(part.blob, etree.XMLParser(resolve_entities=False, huge_tree=True))
            part.__class__ = type("Read", (type(part),), {"blob": property(lambda self: etree.tostring(self._read, xml_declaration=True, encoding="UTF-8", standalone=True))})
            part._read = root
        for tag_p, tag_t in ((W + "p", W + "t"), (A + "p", A + "t")) if plain else ():
            for j, p in enumerate(root.iter(tag_p)):
                if not any(a.tag.endswith(_SKIP) for a in p.iterancestors()):
                    nodes = _own(p, tag_p, tag_t)
                    out.append(Place(f"{kind}/p{j}", _joined(nodes), plain, nodes, still=plain == "a diagram"))
        alts = [_Alt(e) for e in root.iter("{*}docPr", "{*}cNvPr") if e.get("descr")]
        out += [Place(f"{kind}/a{j}", x.text, "the words behind a picture", [x]) for j, x in enumerate(alts)]
    return [p for p in out if "{{" in p.text or digits(U.western(p.text))]


def twins(doc) -> None:
    """A text box in Word is written twice, the second time for old programs: that one says what the first one says."""
    for part in doc.part.package.iter_parts():
        for x in part._element.iter("{*}AlternateContent") if hasattr(part, "_element") else ():
            both = [[t for t in x.iter(W + "t") if any(a.tag.endswith(end) for a in t.iterancestors())] for end in ("}Choice", "}Fallback")]
            if len(both[0]) == len(both[1]):
                for a, b in zip(*both):
                    b.text = a.text


def _word(doc) -> list[Place]:
    out, head = [], ""
    heads = {s.style_id for s in doc.styles if (s.name or "").lower().startswith(("heading", "title"))}
    tables: dict = {}
    for i, p in enumerate(doc.element.body.iter(W + "p")):
        nodes = _own(p, W + "p", W + "t")
        text = _joined(nodes)
        up = p.getparent()
        while up is not None and up.tag not in (W + "tc", W + "body"):
            if up.tag.endswith(_SKIP):
                break
            up = up.getparent()
        if up is not None and up.tag.endswith(_SKIP):
            continue
        pl = Place(f"p{i}", text, f"\u201c{head[:60]}\u201d" if head else f"paragraph {i + 1}", nodes, head=head)
        pl.mark = next((n for b in p.iter(W + "bookmarkStart") if (n := b.get(W + "name") or "").startswith("_mp")), "")
        if up is not None and up.tag == W + "tc":
            tr = up.getparent()
            tb = tr.getparent()
            while tb is not None and tb.tag != W + "tbl":
                tb = tb.getparent()
            if tr.tag == W + "tr" and tb is not None:
                col = 0
                for tc in tr.iterchildren(W + "tc"):
                    if tc is up:
                        break
                    span = tc.find(f"{W}tcPr/{W}gridSpan")
                    col += int(span.get(W + "val") or 1) if span is not None else 1
                tables.setdefault(tb, []).append(pl)
                pl.table, pl.rc = id(tb), (list(tb.iterchildren(W + "tr")).index(tr), col)
        elif text.strip():
            st = p.find(f"{W}pPr/{W}pStyle")
            if st is not None and st.get(W + "val") in heads:
                pl.title, head = True, text.strip()
                pl.head, pl.here = head, f"\u201c{head[:60]}\u201d"
        out.append(pl)
    for pls in tables.values():
        _name_cells(pls)
    return out


def _name_cells(pls: list[Place]) -> None:
    cells: dict = {}
    for p in pls:
        cells[p.rc] = (cells.get(p.rc, "") + " " + p.text).strip()
    grid = _grid(cells)
    for p in pls:
        p.row, p.col, p.unit = grid[p.rc]
        if name := " / ".join(x for x in (p.row, p.col) if x):
            p.here = f"table: {name[:70]}" if not p.here or p.here.startswith("paragraph") else f"{p.here}, table: {name[:70]}"


def _shapes(tree):
    for sh in tree:
        if getattr(sh, "shape_type", None) == 6:
            yield from _shapes(sh.shapes)
        else:
            yield sh


def _deck(prs, whole: bool = False) -> list[Place]:
    out: list[Place] = []
    ids = {}
    for n, s in enumerate(prs.slides, 1):
        ids[f"s{n}"] = f"i{s.slide_id}"
        shapes = list(_shapes(s.shapes))
        boxes = [x for x in shapes if x.has_text_frame and x.text_frame.text.strip()]
        own = s.shapes.title
        tall = [x for x in boxes if x.top is not None and len(x.text_frame.text.split()) >= 4]
        top = own if own is not None and own.text_frame.text.strip() else min(tall, key=lambda x: x.top, default=None)
        head = " ".join(top.text_frame.text.split()) if top is not None else ""
        for x in shapes:
            at = f"s{n}/h{x.shape_id}"
            if x.has_text_frame:
                for j, p in enumerate(x.text_frame._txBody.iter(A + "p")):
                    nodes = _own(p, A + "p", A + "t")
                    out.append(Place(f"{at}/p{j}", _joined(nodes), f"slide {n}", nodes, title=top is not None and x.shape_id == top.shape_id, head=head))
            elif getattr(x, "has_table", False) and x.has_table:
                pls = []
                for r, row in enumerate(x.table._tbl.tr_lst):
                    for c, tc in enumerate(row.tc_lst):
                        for j, p in enumerate(tc.iter(A + "p")):
                            nodes = _own(p, A + "p", A + "t")
                            pls.append(Place(f"{at}/r{r}c{c}p{j}", _joined(nodes), f"slide {n}", nodes, head=head, table=(n, x.shape_id), rc=(r, c)))
                if pls:
                    _name_cells(pls)
                    out += pls
            elif getattr(x, "has_chart", False) and x.has_chart:
                out += _chart(x, n, at, head, whole)
        if s.has_notes_slide and s.notes_slide.notes_text_frame is not None:
            for j, p in enumerate(s.notes_slide.notes_text_frame._txBody.iter(A + "p")):
                nodes = _own(p, A + "p", A + "t")
                out.append(Place(f"s{n}/n/p{j}", _joined(nodes), f"slide {n}, notes", nodes, head=head))
    for p in out:
        slide, _, rest = p.where.partition("/")
        p.key = f"{ids[slide]}/{rest}"
    return out


def _chart(x, n: int, at: str, head: str, whole: bool = False) -> list[Place]:
    out = []
    root = x.chart._chartSpace
    title = " ".join(_joined([t]) for tt in root.iter(C + "title") for t in tt.iter(A + "t"))
    fmt = ""
    for k, ser in enumerate(root.iter(C + "ser")):
        name = " ".join(v.text or "" for v in ser.findall(f"{C}tx//{C}v"))
        cats = {pt.get("idx"): (pt.findtext(C + "v") or "") for c in (ser.find(C + "cat"), ser.find(C + "xVal")) if c is not None for pt in c.iter(C + "pt")}
        for vals in (ser.find(C + "val"), ser.find(C + "yVal")):
            if vals is None:
                continue
            fmt = next((e.text or "" for e in vals.iter(C + "formatCode")), "")
            for pt in vals.iter(C + "pt"):
                v = pt.find(C + "v")
                try:
                    num = float(v.text)
                except (AttributeError, TypeError, ValueError):
                    continue
                unit = U.format_unit(fmt)[0] or U.parse_unit(title, loose=True) or U.label_unit(name)[1]
                out.append(Place(f"{at}/v{k}.{pt.get('idx')}", v.text, f"slide {n}, chart: {(name + ' / ' + cats.get(pt.get('idx'), ''))[:70]}", [v], head=head, row=name or title, col=cats.get(pt.get("idx"), ""),
                                 unit=unit, table=(n, x.shape_id, k), rc=(k + 1, int(pt.get("idx") or 0)), value=num))
    for j, p in enumerate(root.iter(A + "p")):
        nodes = _own(p, A + "p", A + "t")
        if nodes:
            out.append(Place(f"{at}/t{j}", _joined(nodes), f"slide {n}, chart", nodes, head=head))
    names = [v for tag in ("tx", "cat") for e in root.iter(C + tag) for r in e.iter(C + "strCache") for v in r.iter(C + "v")] if whole else []
    return out + [Place(f"{at}/n{j}", v.text or "", f"slide {n}, chart", [v], head=head, still=True) for j, v in enumerate(names)]


def near(p: Place) -> str:
    return " | ".join(x for x in (p.text, p.row, p.col, p.head if not p.table else "") if x)


def said_in(p: Place) -> list[Said]:
    """The figures of a place. The bare number of a cell has the unit its table gives."""
    if p.value is not None:
        t = f"{p.value:.10g}"
        s = Said(0, len(p.text), p.text, abs(p.value), len(t.partition(".")[2]) if "e" not in t else 6, "num", 1.0, neg=p.value < 0)
        got = [s]
    else:
        got = mentions(p.text, p.comma)
    if p.table is not None and p.unit and len(got) == 1 and got[0].kind == "num":
        s = got[0]
        if p.unit == "%":
            if p.value is None or s.n > 1.5:
                s.kind, s.scale = "%", .01
        elif p.unit in ("x", "bps"):
            s.kind, s.scale = p.unit, 1.0 if p.unit == "x" else 1e-4
        elif U.money(p.unit):
            s.cur, s.scale = U.parts(p.unit)
            s.kind = "money"
    return got


# ---- check -------------------------------------------------------------------------------------------------------------------
_OWNS = Words("assum*; if; scenario; case; estimat*; expect*; would; could; might; our view; our model; forecast*; project; projected; projection(s); projects; model(s); modelled; modeled; sensitivit*; stress*; "
              "judgement; judgment; target*; plan(ned); hypoth\u00e8se(s); hypothese(s); suppos*; sc\u00e9nario; estim*; pr\u00e9v*; si; *\u0627\u0641\u062a\u0631\u0627\u0636*; *\u0646\u0641\u062a\u0631\u0636*; "
              "*\u0633\u064a\u0646\u0627\u0631\u064a\u0648*; *\u062a\u0642\u062f\u064a\u0631*; *\u0645\u062a\u0648\u0642\u0639*; *\u0625\u0630\u0627*")
_CITED = Words("according to; selon; d'apr\u00e8s; d\u2019apr\u00e8s; www.; \u0648\u0641\u0642\u0627; \u0648\u0641\u0642\u0627\u064b")
_SOURCE = Words("source(s) :; \u0627\u0644\u0645\u0635\u062f\u0631 :")
_OURS = Words("the; our; own; meshpool; and; model; workbook; analysis; calculation(s); sheet(s); tab(s); cell(s)")
_SENT = re.compile(r"(?<=[.!?;\u061f\u061b])\s+|\n+")
_SHORT = set("approx ca c no vs e.g i.e fig inc ltd co mr ms dr st".split())         # their point ends no sentence
_IN = Words("in; by; for; at the end of; en; fin; \u0641\u064a")                    # "$1,320m in 2028": the level of that year
# "a 100 bps rise", "each 5% fall": a step somebody tries, not a figure of the model
_ONE = Words("a; an; each; every; per; un; une; chaque; \u0643\u0644")
_MOVE = Words("rise; increase; fall; drop; change; shock; move; cut; decline; shift; fluctuation; hausse; baisse; variation; \u0627\u0631\u062a\u0641\u0627\u0639; \u0627\u0646\u062e\u0641\u0627\u0636")


def _source(t: str) -> str:
    """What a line names as its source: "Annual report 2025" of "Source: Annual report 2025"."""
    h = _SOURCE.find(t)
    x = t[h.end:].lstrip().split("\n")[0] if h else ""
    return x if len(x) >= 3 else ""


def _named(sent: str) -> bool:
    """A sentence that says where it has a figure from: a link, "according to ...", "[3]", "(Northlake Research, 2026)"."""
    if _CITED.find(sent) or any(kind == "name" and ("//" in t or t[0] == "[") for _, _, kind, t in U.dates(sent)):
        return True
    for _, _, x in brackets(sent):
        who, _, year = x.rstrip().rpartition(" ")
        who = who.strip(" ,:") if not who.lower().startswith(("source", "see")) else who[6 if who[:1] in "sS" and who[1:2] in "oO" else 3:].strip(" ,:")
        if len(year) == 4 and year.isdigit() and year[:2] in ("19", "20") and 3 <= len(who) <= 61 and "A" <= who[0] <= "Z":
            return True
    return False


def _in_year(after: str) -> list[str]:
    """["2028"] of " in 2028, when ...": the year right after a figure."""
    h = _IN.starts(after)
    if not h or after[:h.start].strip():
        return []
    d = next(iter(U.dates(after)), None)
    return U.periods(d[3]) if d and d[2] == "year" and not after[h.end:d[0]].strip() else []


def _sentences(t: str) -> list[tuple[int, int]]:
    out, at = [], 0
    for m in _SENT.finditer(t):
        last = t[at:m.start()].rsplit(None, 1)[-1:]
        if m.end() == len(t) and "\n" not in m.group(0) or last and last[0].endswith(".") and last[0].strip(".([\"'").lower() in _SHORT:
            continue
        out.append((at, m.start()))
        at = m.end()
    return [*out, (at, len(t))]


def show_place(p: Place) -> str:
    return p.here


def _q(t: str, n: int = 130) -> str:
    t = " ".join(str(t).split())
    return "\u201c" + (t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + " \u2026") + "\u201d"


class Given:
    """The numbers of the request, its attachments and the labels of the workbook: nobody has to find these in the model."""

    def __init__(self, texts, labels: bool = False):
        self.texts = [t for t in texts if t]
        self.labels = labels
        self.nums = [s for t in self.texts for s in mentions(t)]
        self.after = [set(toks(t[s.end:s.end + 24])[:2]) for t in self.texts for s in mentions(t)]
        self.things: set = set()                           # what the book counts: 1,400 thousand cases in the request are no money

    def has(self, s: Said) -> bool:
        for g, after in zip(self.nums, self.after):
            if s.cur and not g.cur and after & self.things or self.labels and g.kind != s.kind:
                continue
            if (g.kind == s.kind or "num" in (g.kind, s.kind)) and not (g.other_money(s.cur) and s.other_money(g.cur)):
                a, b = (g.value, s.value) if g.kind == s.kind else (g.n, s.n)
                tol = s.half if g.kind == s.kind else .505 * 10 ** -s.places      # 0.87 is not the 1 of the request
                if abs(a - b) <= max(tol, .05 * b if s.about else 0) + 1e-12:
                    return True
        return False


def _worked_out(s: Said, idx: Index, names: list, beside: list[Said], sums: list[float], used=(), mine=(), have=frozenset()) -> bool:
    """A figure the writer made from booked or written ones: a sum, a difference, a share, a multiple, a growth rate, an average.
    mine: the booked figures of the name it stands at. A level given for a name is not a chance ratio of two other figures."""
    v = s.value
    tol = .05 * v if s.about else s.half * (2.2 if s.kind in ("money", "num") else 1.1) + 1e-12
    near_ = lambda x: abs(abs(x) - v) <= tol  # noqa: E731
    written = list(dict.fromkeys(x.value for x in beside if x is not s))[:24]
    if s.kind == "money" and any(near_(x) for x in sums):
        return True

    def pair(a: float, b: float, level: bool = bool(mine)) -> bool:
        if s.kind in ("money", "num"):
            return near_(a + b) or near_(a - b) or not level and (abs(a) < 20 or abs(b) < 20) and near_(a * b)
        if level or not a or not b:
            return max(abs(a), abs(b)) < 20 and (near_(a - b) or s.kind == "%" and near_(a + b))
        if s.kind == "x":
            return near_(a / b) or near_(b / a) or near_(a - b) or near_(a + b)
        return near_(a / b) or near_(b / a) or near_(a / b - 1) or near_(b / a - 1) or max(abs(a), abs(b)) < 1.6 and (near_(a - b) or near_(a + b) or near_(1 - a) or near_(a * b))
    if s.kind == "%" and any(near_(1 - x) for x in written if x < 1) or any(pair(a, b) for i, a in enumerate(written) for b in written[i + 1:]):
        return True
    if s.kind == "money" and len(written) > 2 and near_(sum(x.value for x in beside if x is not s and x.kind == "money")):
        return True
    if s.kind == "money" and s.fine and any(near_(a - b) or near_(a + b) for vals in used for i, a in enumerate(vals) for b in vals[i + 1:]):
        return True
    if not mine and have:                                   # "KSA Core missed by $21,000": the target less the sales of the row it names
        rows: dict = defaultdict(list)
        for i, f in enumerate(idx.figs):
            if f["case"] and s.kind in (idx.kind[i], "%", "x") and _set(f["case"]) <= have:
                rows[f["sheet"], f["case"], f["date"], idx.kind[i]].append(base(f)[1])
        if any(pair(a, b) for r in list(rows.values())[:20] if len(r) < (8 if s.fine else 4) for i, a in enumerate(r) for b in r[i + 1:]):
            return True
    groups = []
    for core in names:
        figs = [(f, *base(f)) for i in idx.names.get(core, ()) for f in [idx.figs[i]]]
        lines: dict = defaultdict(list)
        for f, _, x, _ in figs:
            lines[f["case"], f["sheet"], f.get("section", "")].append((U.key(f["date"]) if f["date"] else (0, ""), x))
        vals = list(dict.fromkeys(x for _, _, x, _ in figs))[:40 if s.fine else 12]      # among forty figures some two make up any "1.2 million"
        groups.append(figs[:60])
        two = [(a, b) for i, a in enumerate(vals) for b in vals[i + 1:]]
        if s.kind == "%" and not s.fine:                      # any two of a dozen make up some "11%": the next year, the first and the last, or two cases of one year
            runs = [[x for _, x in sorted(run, key=lambda z: (z[0][0], z[0][1]))] for run in lines.values()]
            years: dict = defaultdict(list)
            for f, _, x, _ in figs:
                years[f["date"]].append(x)
            two = [p for xs in runs for p in [*zip(xs, xs[1:]), (xs[0], xs[-1])]] + [(a, b) for xs in years.values() if len(xs) < 5 for i, a in enumerate(xs) for b in xs[i + 1:]]
        if any(pair(a, b) for a, b in two) or any(pair(a, b) for a in vals for b in written) or s.kind == "%" and any(near_(1 - x) for x in vals if 0 < x < 1):
            return True
        for run in lines.values():
            xs = [x for _, x in sorted(run, key=lambda z: (z[0][0], z[0][1]))][:40 if s.fine else 12]
            for i in range(len(xs)):
                total = xs[i]
                for j in range(i + 1, len(xs)):
                    total += xs[j]
                    if near_(total) or near_(total / (j - i + 1)) or xs[i] and xs[j] / xs[i] > 0 and near_((xs[j] / xs[i]) ** (1 / (j - i)) - 1):
                        return True
    for i, a in enumerate(groups):                          # two booked figures of one case and year: "net debt is 1.4x EBITDA"
        for b in groups[i + 1:]:
            if any(pair(x[2], y[2]) for x in a for y in b if (x[0]["case"] == y[0]["case"] or not x[0]["case"] or not y[0]["case"]) and (x[0]["date"] == y[0]["date"] or not x[0]["date"] or not y[0]["date"])):
                return True
    return False


def check(paths, figures, given: Given, show) -> list[dict]:
    idx = Index(figures)
    if not idx.figs:
        return []
    out = []
    books = {f["file"] for f in idx.figs}
    labels = Given(sorted({x for f in idx.figs for x in (f["name"], f["case"], f.get("section", ""), f.get("source", ""), f.get("mark", "")) if digits(x or "")}), labels=True)
    given.things = idx.things
    end = time.thread_time() + LIMIT
    for path in paths:
        p = Path(path)
        try:
            pls = places(p)
        except Exception:  # noqa: BLE001 - a file that does not open is told by its own check
            continue
        out += _file(p, pls, idx, given, labels, show, books, end)
    return out


def _file(path: Path, pls: list[Place], idx: Index, given: Given, labels: Given, show, books: set, end: float) -> list[dict]:
    found: list[dict] = []
    model = " and ".join(sorted(books)[:2])
    by_table: dict = defaultdict(dict)
    owned: set = set()                                     # assumptions the file calls so somewhere
    per_slide: dict = defaultdict(str)
    for p in pls:
        if p.table is not None:
            by_table[p.table].setdefault(p.rc, []).extend(said_in(p))
        if x := _source(p.text):
            per_slide[p.where.split("/")[0] if "/" in p.where else p.where] = x

    # "Source: Line.xlsx, sheet Answer" names nothing that could not be looked up here
    own = Words([x for b in books for x in (b, Path(b).stem)] + [f["sheet"] for f in idx.figs])

    def elsewhere(x: str) -> bool:
        left = _OURS.without(own.without(x)).split()
        return any(any(c.isalnum() for c in w) and not (digits(w) and w.strip("0123456789.,;:()").isalpha() and w.strip("0123456789.,;:()").isupper() and len(w.strip("0123456789.,;:()")) <= 3) for w in left)

    def cited(p: Place, sent: str, i: int) -> bool:
        if _named(sent):
            return True
        src = [_source(p.text)]
        if "/" in p.where:
            src.append(per_slide.get(p.where.split("/")[0], ""))
        else:
            src += [x for q in pls[i + 1:i + (60 if p.table is not None else 2)] if (p.table is None or q.table != p.table) and (x := _source(q.text))][:1]
        return any(x and elsewhere(x) for x in src)

    def add(rule, p, s, should, why, message):
        if any(f["rule"] == rule and f["said"] == s.text and f["where"] == p.here for f in found):
            return
        found.append({"rule": rule, "file": path.name, "where": p.here, "said": s.text if p.value is None else f"{p.value:g}", "should": should, "why": why,
                      "message": message, "scope": "content"})

    # two figures this file writes that stand on one sheet, for one case and year: their difference or share needs no cell of its own
    pools: dict = defaultdict(set)
    on_sheet: dict = defaultdict(set)
    for p in pls:
        for s in said_in(p):
            if s.kind == "money" and len(digits(s.text).strip("0")) > 1:
                fit = idx.fits(s)
                for j in fit:
                    on_sheet[idx.figs[j]["sheet"]].add(abs(base(idx.figs[j])[1]))
                for j in fit[:6]:
                    pools[idx.figs[j]["sheet"], idx.figs[j]["case"], idx.figs[j]["date"]].add(base(idx.figs[j])[1])
    used = [sorted(v)[:12] for v in pools.values() if len(v) > 1]
    facts: list = []
    for i, p in enumerate(pls):
        if time.thread_time() > end:
            from meshpool_harness import checks as CK
            CK.not_checked("figures_told", f"the figures from {p.here or 'the middle'} on against the model" if i else "the figures against the model", "the files are too long to compare in full", path.name)
            break
        if not digits(U.western(p.text)) or (h := _SOURCE.starts(p.text)) and not p.text[:h.start].strip():
            continue
        cell = p.table is not None
        said = said_in(p)
        for s in said:                                     # "1.4 million cases" is no money
            if s.kind == "money" and not s.cur and idx.things & set(toks(p.text[s.end:s.end + 24])[:2]):
                s.kind = "num"
        for a, b in [(0, len(p.text))] if cell or p.value is not None else _sentences(p.text):
            here = [s for s in said if a <= s.start < b]
            sent = p.text[a:b]
            ctx = near(p) if cell else sent
            names = idx.bound(f"{p.row} | {p.col}" if cell else sent)
            spots = idx.bound(sent) if not cell else []
            for s in here:
                if s.counts and not cell or s.kind in ("%", "x") and s.value in (0.0, 1.0) or s.value == 0:
                    continue
                core = _name_of(s, spots, here, a) if not cell else (names[0][2] if names else None)
                mine = [j for j in idx.names.get(core, ()) if (_alike(idx.kind[j], s.kind) or idx.loose[j] and idx.like(j, s)) and not (s.cur and idx.count[j])] if core else []
                fit = idx.fits(s)
                good = [j for j in mine if j in fit]
                slip = idx.slip(s, _set(ctx + " " + p.head), _set(p.text + " " + near(p)), periods(ctx), fit) if not good and not given.has(s) and not labels.has(s) else None
                if slip:
                    add("figure", p, s, show(slip), "not the figure of the model", f"{p.here}: {_q(sent) + ' says ' if not cell else ''}{s.text}. {slip['file']} has {_label(slip)} at "
                        f"{show(slip)} ({slip['id']}).")
                    continue
                if s.counts and not mine or _MOVE.starts(p.text[s.end:s.end + 30]) and _ONE.ends(p.text[max(0, s.start - 8):s.start]):
                    continue
                if not good:
                    if labels.has(s) and not mine or given.has(s):
                        continue
                    have = _set(ctx + " " + p.head)
                    named = [j for j in fit if _cover(idx.words[j], have) >= .5 and (not mine or idx.words[j] > set(core) or idx.figs[j]["case"] and _cover(idx.case_words(j)[0], have) >= .6)
                             or idx.figs[j]["case"] and _cover(_set(idx.figs[j]["case"]), have) >= .99 or idx.figs[j].get("grid")
                             or idx.figs[j].get("axis") and idx.words[j] & have]
                    if named or fit and not mine:
                        good = [j for j in named if _cover(idx.words[j], have) >= .5]
                        if not good:
                            continue
                    else:
                        cores = [n for _, _, n in names]
                        beside, sums = here, []
                        if cell:
                            tb = by_table[p.table]
                            row = [x for (r, c), v in tb.items() if r == p.rc[0] and c != p.rc[1] for x in v]
                            col = [x for (r, c), v in sorted(tb.items()) if c == p.rc[1] and r != p.rc[0] for x in v]
                            up = [x.value * (-1 if x.neg else 1) for (r, c), v in sorted(tb.items()) if c == p.rc[1] and r < p.rc[0] for x in v if x.kind == s.kind]
                            sums = [sum(up[k:]) for k in range(len(up))]
                            beside = [s, *row, *col]
                        else:
                            beside = here if s.kind != "money" else list(said)
                        then = [] if cell else _in_year(U.western(p.text[s.end:s.end + 40]))
                        level = mine and (_level(idx, mine, p) if cell else any(U.same_period(idx.figs[j]["date"], w) for w in then for j in mine if idx.figs[j]["date"]))
                        if (any(abs(x - s.value) <= 2.2 * s.half for x in sums) if level else _worked_out(s, idx, cores, beside, sums, used, mine, _set(ctx)) or any(abs(abs(x.value - y.value) - s.value) <= 1.1 * s.half for n, x in enumerate(said) for y in said[n + 1:] if x.kind == y.kind == s.kind and x is not s and y is not s)) or not cell and s.kind == "%" and _as_share(idx, s, p, said, a, on_sheet) or cited(p, sent, i):
                            continue
                        if cell and not mine and s.kind == "num":
                            continue
                        f = _meant(idx, mine, ctx) if mine else None
                        if f:
                            add("figure", p, s, show(f), "not the figure of the model",
                                f"{p.here}: {_q(sent) if not cell else ''}{' says ' if not cell else ''}{s.text}. {f['file']} has {_label(f)} at {show(f)} ({f['id']}). {s.text} is not in the model, the request or a source."
                                .replace(": . ", ": ").strip())
                        else:
                            add("figure", p, s, "", "from nowhere", f"{p.here}: {_q(sent) + ' says ' if not cell else ''}{s.text}. This figure is not in {model}, the request or a source. Take it from the model, name its source, or leave it out.")
                        continue
                # ---- the right figure, but of another case or year
                wrong = _beside(idx, good, ctx if cell else sent, [x for x in here if x is not s], cell, p)
                if wrong:
                    f, g, what = wrong
                    add("case", p, s, show(g), f"the figure of {what}", f"{p.here}: {_q(sent) + ' says ' if not cell else ''}{s.text}, which is {_label(f)} in {f['file']}. {_label(g)} is {show(g)} ({g['id']}).")
                    continue
                f = max((idx.figs[j] for j in good), key=lambda f: (f.get("from") != "assumed", bool(f.get("mark"))))
                if f.get("from") == "assumed" and f.get("mark") and not given.has(s) and _cover(set(_core(f)), _set(ctx)) >= .99:
                    if _OWNS.find(ctx) or _OWNS.find(p.head) and not p.title:
                        owned.add(f["id"])
                    elif not cell:
                        facts.append((p, s, sent, f))
    for p, s, sent, f in facts:                            # a title is read alone; a sentence is not, when the file says it elsewhere
        if p.title or f["id"] not in owned:
            owned.add(f["id"])
            add("assumed", p, s, "", "an assumption told as a fact", f"{p.here}: {_q(sent)} tells {s.text} as a fact. {f['file']} lists {_label(f)} as an assumption ({f['id']}). Call it an assumption, or use a figure that is known.")
    return found


def _as_share(idx: Index, s: Said, p: Place, said: list[Said], at: int, on_sheet: dict) -> bool:
    """ "It can cost $243,000 more, or 5%": an amount told again as a share of an amount of its sheet that this file gives too. "Both ways cost the same
    at $2.52. The offer is $2.65, so a cut of 5% is enough": the change between two amounts of this sentence and the one before it."""
    fits = lambda x: abs(abs(x) - s.value) <= 1.1 * s.half  # noqa: E731
    money = [x for x in said if x.kind == "money" and x.value]
    before = max((a for a, b in _sentences(p.text) if b <= at), default=at)
    close = [abs(x.value) for x in money if before <= x.start < s.start]
    if any(fits(b / a - 1) for a in close for b in close if a != b):
        return True
    twins = [x for x in money if 0 <= s.start - x.end <= 14 or 0 <= x.start - s.end <= 14]
    return any(fits(base(idx.figs[j])[1] / b) for x in twins for j in idx.fits(x) for b in on_sheet.get(idx.figs[j]["sheet"], ()) if b)


def _level(idx: Index, mine: list[int], p: Place) -> bool:
    """The cell stands where the model has a figure of its own: at the same name, and at its case, its year or its only value."""
    have = _set(f"{p.row} {p.col}")
    when = periods(f"{p.col} | {p.row}")
    figs = [idx.figs[j] for j in mine]
    return len({f["value"] for f in figs}) == 1 or any(f["date"] and any(U.same_period(f["date"], w) for w in when) or f["case"] and _cover(idx.case_words(j)[0], have) >= .6 for j, f in zip(mine, figs))


def _alike(kind: str, said: str) -> bool:
    return kind == said or "num" in (kind, said) or {kind, said} <= {"%", "bps"}


def _label(f: dict) -> str:
    return ", ".join(x for x in (f["name"], f["case"], f["date"] if f["date"] not in f["name"] else "") if x)


def _name_of(s: Said, spots: list, here: list[Said], at: int):
    """The name of the book a figure in a sentence belongs to: the nearest one, with no other figure in between."""
    a, b = s.start - at, s.end - at
    best = None
    for x, y, core in spots:
        gap, lo, hi = (a - y, y, a) if y <= a else (x - b, b, x) if x >= b else (0, a, a)
        if x < b and a < y:                                 # the number is part of the name
            return None
        between = [q for q in here if q is not s and lo <= q.start - at < hi]
        if between or gap > (60 if y <= a else 24):
            continue
        if best is None or gap < best[0]:
            best = (gap, core)
    return best[1] if best else None


def _meant(idx: Index, mine: list[int], ctx: str):
    have = _set(ctx)
    ranked = sorted(((idx.score(j, have, ctx), -n, j) for n, j in enumerate(mine)), reverse=True)
    return idx.figs[ranked[0][2]] if ranked else None


def _beside(idx: Index, good: list[int], text: str, others: list[Said], cell: bool, p: Place):
    """(the figure said, the one that belongs there, what differs) when the words around it name another case or another year than the figure has."""
    have = _set(f"{p.row} {p.col}" if cell else text)
    when = periods(f"{p.col} | {p.row}" if cell else text)
    for j in good:                                          # any reading that fits the words is fine
        f = idx.figs[j]
        mine, rest = idx.case_words(j) if f["case"] else (set(), [])
        ok_case = not f["case"] or _cover(mine, have) >= .6 or not any(_cover(o, have) >= .6 for o in rest)
        ok_when = not f["date"] or not when or any(U.same_period(f["date"], w) for w in when)
        if ok_case and ok_when:
            return None
    f = idx.figs[good[0]]
    other = set()
    for s in others:
        other |= set(idx.fits(s))
    twins = idx.names.get(_core(f), ())
    best = None
    for j in twins:
        g = idx.figs[j]
        if j in good or g["sheet"] != f["sheet"] or idx.kind[j] != idx.kind[good[0]]:
            continue
        gc = idx.case_words(j)[0] if g["case"] else set()
        c_ok = g["case"] == f["case"] or gc and _cover(gc, have) >= .6
        w_ok = (g["date"] == f["date"] or bool(when)) and (not when or not g["date"] or any(U.same_period(g["date"], w) for w in when))
        if c_ok and w_ok:
            if j in other:                                  # the figure that belongs to those words is in the sentence too
                return None
            best = best or g
    return (f, best, best["case"] and f["case"] != best["case"] and (f["case"] or "another case") or f["date"]) if best else None
