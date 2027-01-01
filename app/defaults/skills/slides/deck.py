"""Page parts for a new PowerPoint deck: the agent writes one short script with them, looks at the drawn pages and fixes
what it sees. Everything is native and editable: a theme, three layouts with real placeholders, charts, tables.

Every part is given a Box, a rectangle in inches. A page has one, `page.body`; cut it up with .cols() and .rows(), and
edges line up by themselves. Text goes down in size only as far as MIN; what still does not fit, overlaps or leaves the
page is printed by save(), so a script never fails without saying so and never hides a fault either.
"""
import ast
import bisect
import calendar
import collections
import colorsys
import contextlib
import copy
import datetime as dt
import decimal
import difflib
import functools
import hashlib
import io
import itertools
import json
import math
import os
import re
import tempfile
import threading
import unicodedata
import zipfile
from dataclasses import dataclass, field, replace
from fractions import Fraction
from types import SimpleNamespace

from lxml import etree
from pptx import Presentation
from pptx.chart.data import BubbleChartData, CategoryChartData, XyChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_AXIS_CROSSES, XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_MARKER_STYLE, XL_TICK_LABEL_POSITION, XL_TICK_MARK
from pptx.enum.dml import MSO_LINE
from pptx.enum.dml import MSO_THEME_COLOR as TC
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml import parse_xml
from pptx.oxml.xmlchemy import OxmlElement
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

W, H, EDGE, GAP = 13.333, 7.5, 0.6, 0.35
TITLE, HEAD, HEAD_LOW, BODY, MID, MIN, TABLE, TABLE_MID, TABLE_MIN, LABEL, SOURCE, FIGURE, COVER = 24, 18, 16, 18, 16, 14, 16, 14, 12, 12, 10, 28, 40
AIR, TALL = 24, 2.1           # points between paragraphs at most, and how far the rows of a table may spread, when the page has room
ASKED = 1                     # the step of the type sizes a script's boxes are read at: 16 points for words
SPLIT, UNIT = 0.35, 1.0       # between what stands side by side; and how much larger than on a screen the small things are that hold type, such as a circle with a number
# A screen, and a sheet that is printed and read in the hand: a teaser, a fact sheet, a tear sheet.
_SCREEN = dict(W=W, H=H, EDGE=EDGE, GAP=GAP, TITLE=TITLE, HEAD=HEAD, HEAD_LOW=HEAD_LOW, BODY=BODY, MID=MID, MIN=MIN, TABLE=TABLE, TABLE_MID=TABLE_MID, TABLE_MIN=TABLE_MIN, AIR=AIR, TALL=TALL, ASKED=ASKED, LABEL=LABEL, SOURCE=SOURCE, FIGURE=FIGURE, COVER=COVER, SPLIT=SPLIT, UNIT=UNIT)
_SHEET = dict(W=8.27, H=11.69, EDGE=0.7, GAP=0.28, TITLE=18, HEAD=12, HEAD_LOW=12, BODY=11, MID=10, MIN=10, TABLE=10, TABLE_MID=10, TABLE_MIN=9, AIR=14, TALL=1.35, ASKED=0, LABEL=9, SOURCE=8, FIGURE=24, COVER=30, SPLIT=0.35, UNIT=1.0)
# A wall or a large room: nothing but the source under 24 points, so a page holds about half as much.
_WALL = dict(W=W, H=H, EDGE=0.6, GAP=0.4, TITLE=34, HEAD=28, HEAD_LOW=26, BODY=28, MID=26, MIN=24, TABLE=28, TABLE_MID=26, TABLE_MIN=24, AIR=30, TALL=2.1, ASKED=1, LABEL=24, SOURCE=14, FIGURE=48, COVER=54, SPLIT=0.5, UNIT=1.7)


def _sizes(w, h, wall=False):
    """The sizes of type and the margins for a page of any size. Type grows with the page and shrinks to 0.8 at most, on a wall not at all:
    a page half as wide again but no higher holds more, not larger words."""
    usual = _WALL if wall else _SCREEN if w >= h else _SHEET
    down, across = h / usual["H"], w / usual["W"]
    by = max(1.0 if wall else 0.8, min(down, across) if w < h else min(down, (down + across) / 2))
    by = 1.0 if abs(by - 1) < 0.02 else by
    keep = dict(W=w, H=h, TALL=usual["TALL"], ASKED=usual["ASKED"])
    return {**{k: v * by if k in ("EDGE", "GAP", "SPLIT", "UNIT") else round(v * by) for k, v in usual.items()}, **keep}


INK, PAPER, DARK, TINT, MAIN, MARK, MUTED, GOOD, BAD = (TC.TEXT_1, TC.BACKGROUND_1, TC.TEXT_2, TC.BACKGROUND_2, TC.ACCENT_1,
                                                       TC.ACCENT_2, TC.ACCENT_3, TC.ACCENT_4, TC.ACCENT_5)
COLORS = {"ink": "22282B", "dark": "183A37", "tint": "EEF2F1", "main": "1F6F68", "mark": "C8553D", "muted": "A3ADB0",
          "good": "4C8C5A", "bad": "B5473C", "soft": "566166"}
_THEMED = {"ink": INK, "dark": DARK, "tint": TINT, "main": MAIN, "mark": MARK, "muted": MUTED, "good": GOOD, "bad": BAD, "soft": TC.ACCENT_6}
_PALE, _LIGHT = (MUTED, 0.65), (MAIN, 0.5)                  # paler ones: a colour and how much of it is left on the page
_LOUD = (MAIN, DARK, _LIGHT, (DARK, 0.55), (MAIN, 0.25))      # what is brought out, one for each series of it
_SLOT = {"ink": "dk1", "dark": "dk2", "tint": "lt2", "main": "accent1", "mark": "accent2", "muted": "accent3",
         "good": "accent4", "bad": "accent5", "soft": "accent6"}
_SCHEME = {INK: "tx1", PAPER: "bg1", DARK: "tx2", TC.ACCENT_6: "accent6"}
# Widths of Calibri's letters in thousandths of the type size: text is measured here, on any computer, fonts or not.
_WIDTH = {c: w for w, cs in {
    220: " 'il\u00a0\u202f", 240: ",j’‘", 260: ".:;I", 300: "()-[]`f", 320: "!J{}", 340: "rt", 380: "/\\", 400: "\"sz", 420: "Lc“”", 440: "x",
    460: "?FSZkvy|", 480: "ETYag", 500: "#$*+0123456789<=>^_e~–•−€£", 520: "KPXbdhnopqu", 540: "BCR", 560: "V", 580: "A", 620: "DH",
    640: "GNU", 660: "O", 680: "&Q", 720: "%w", 800: "m", 860: "M", 880: "W", 900: "@—"}.items() for c in cs}
# Other fonts against Calibri, and how much wider their bold is.
_WIDER = {"arial": (1.12, 1.09), "helvetica": (1.12, 1.09), "segoe ui": (1.1, 1.09), "tahoma": (1.1, 1.15), "aptos": (1.08, 1.06), "georgia": (1.12, 1.13),
          "trebuchet ms": (1.08, 1.07), "verdana": (1.29, 1.14), "century gothic": (1.2, 1.05), "cambria": (1.02, 1.07), "times new roman": (1.02, 1.06)}
# Fonts whose own lines are higher than those of others (1.2): in a company's file such lines are set closer, so that a page holds what was measured.
_HIGHER = {"segoe ui": 1.33, "open sans": 1.36, "noto sans": 1.36, "poppins": 1.5, "nunito": 1.36, "avenir next": 1.37, "ibm plex sans": 1.3, "dm sans": 1.3, "source sans": 1.26}
_font = {"wider": (1.0, 1.03), "high": (1.2, 1.2), "own": 1.2, "rtl": False, "tongue": ""}      # of the deck that is being made. high: a line of words and a line of a title, in sizes of type; own: that of the font
_ARABIC = re.compile(r"[\u0590-\u08ff\ufb1d-\ufefc]")
# marks over and under a letter, and the signs that only say which way a line runs: a title with all its vowel marks was counted twice as long
_NO_WIDTH = re.compile(r"[\u0300-\u036f\u0591-\u05bd\u05bf\u05c1\u05c2\u05c4\u05c5\u05c7\u0610-\u061a\u061c\u064b-\u065f\u0670\u06d6-\u06dc\u06df-\u06e4\u06e7\u06e8\u06ea-\u06ed\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufe00-\ufe0f]")


def _wide(text, size, bold=False):
    """The width of one line in inches."""
    n = sum(_WIDTH.get(c) or (0 if _NO_WIDTH.match(c) else 1000 if ord(c) > 0x2e7f and not _ARABIC.match(c) else 600 if c.isupper() else 510) for c in text)
    wider, thick = _font["wider"]
    if _font["rtl"]:                                         # figures in a line that runs right to left have the typeface of the Arabic, Arial's width: "14,057" broke
        n += max(0.0, 556 / wider - 500) * sum(map(text.count, "0123456789"))
    return n * size * wider * (thick if bold else 1) * 1.03 / 72000


def _high(size, title=False):
    """The height of one line of words in inches. Arabic takes more: its vowel marks touched the line above."""
    return size * _font["high"][bool(title)] / 72


def _lum(color):
    parts = [int(color[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return sum(k * (v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4) for k, v in zip((0.2126, 0.7152, 0.0722), parts))


def _contrast(a, b):
    """How well one colour (RRGGBB) reads on the other: 1 is not at all, 21 is black on white. Words need 4.5."""
    low, high = sorted((_lum(a), _lum(b)))
    return (high + 0.05) / (low + 0.05)


def _lines(text, size, width, bold=False):
    """How many lines the text takes in that width."""
    count, at, space = 1, 0.0, _wide(" ", size, bold)
    for word in re.split(r"[ \t\n]+", _plain(text).strip()):
        w = _wide(word, size, bold)
        if at and at + space + w > width:
            count, at = count + 1, w
        else:
            at += (space if at else 0) + w
        while at > width > 0.2:
            count, at = count + 1, at - width
    return count


# What follows a figure in Arabic, French, German and Spanish, and the currency after it: "5 مليون ريال", "3,2 millions d'euros", "4 Mio. Euro".
_CURRENCY = (r"(?:ريال(?:ات)?|درهم|دراهم|دينار|دنانير|جني[هة]|دولار|يورو|ليرة|EUR|USD|GBP|CHF|SAR|AED|EGP|QAR|KWD|[Ee]uros?|dollars?|d['’]euros|de dollars|de euros|de dólares|Dollar|Franken|francs?|€|\\$|£)"
             r"(?!\w)")
_UNIT_AFTER = re.compile(r"(?<=[\d٠-٩])[ \u00a0](?:((?:مليون[اً]*|ملايين|مليار(?:ات)?|[أا]لف[اً]*|آلاف|بالم[ائ]+ة|millions?|milliards?|mille|millones|mil|Millionen|Milliarden?|Tausend|Mio\.?|Mrd\.?|Tsd\.?|"
                         r"mn|M€|Md€|k€)(?!\w))( " + _CURRENCY + r")?|" + _CURRENCY + r")")


def _held(text, days=True):
    """A minus stays with its figure, a figure with its unit or currency and a day with its month, wherever the line breaks:
    "-4.3%", "EUR 16.2 m", "28 November", "November 28". Not the day in a cell of a table (days=False), whose column may be narrower than that."""
    text = re.sub(r"(?<![\w.,)\-\u2212])-(?=(?:[A-Z]{0,3}[$€£])?\d)", "\u2212", str(text))
    text = re.sub(r"\b([A-Z]{3}) (?=[\u2212(]?\d)", "\\1\u00a0", text)
    text = _DAY_FIRST.sub("\\1\u00a0", _DAY_LAST.sub("\\1\u00a0", text)) if days and " " in text else text
    text = re.sub(r"(?<=\d) (?=(?:m|bn|k|x|bps|million|billion)\b|%)|(?<=\d)(?<!\d{4}) (?=\d{3}(?!\d))", "\u00a0", text)
    return _UNIT_AFTER.sub(lambda m: m[0].replace(" ", "\u00a0") if days or not m[2] else f"\u00a0{m[1]}{m[2]}", text) if " " in text else text


def _plain(text):
    return re.sub(r"\*\*(.+?)\*\*", r"\1", _held(text))


WORDS = {"PASS": "passes", "FAIL": "fails", "TRUE": "yes", "FALSE": "no", "True": "yes", "False": "no"}      # a table speaks plainly

TIME = re.compile(r"\d|^(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)|^(?:ال)?(?:يناير|فبراير|مارس|[أا]بريل|مايو|يونيو|يوليو|[أا]غسطس|سبتمبر|"
                  r"[أا]كتوبر|نوفمبر|ديسمبر|ربع)", re.I)

# A day and its month in English, French, German and Arabic. Two of the Arabic names used from Iraq to Lebanon have two words.
_MONTH = (r"(?i:jan(?:uary|uar|vier)?|f[eé]b(?:ruary|ruar)?|f[eé]v(?:rier)?|mar(?:ch|s)?|m[aä]rz|apr(?:il)?|avr(?:il)?|may|mai|june?|juni|juin|jul(?:y|i)?|juil(?:let)?|"
          r"aug(?:ust)?|ao[uû]t|sep(?:t(?:ember|embre)?)?|o[ck]t(?:ober|obre)?|nov(?:ember|embre)?|d[eé][cz](?:ember|embre)?)|يناير|فبراير|مارس|[أا]بريل|مايو|يونيو|يوليو|"
          r"[أا]غسطس|سبتمبر|[أا]كتوبر|نوفمبر|ديسمبر|كانون(?=\s(?:الأول|الثاني))|شباط|[آأا]ذار|نيسان|[أا]يار|حزيران|تموز|[آأا]ب|[أا]يلول|تشرين(?=\s(?:الأول|الثاني))")
_DAY = r"(?:0?[1-9]|[12]\d|3[01]|[1-9١-٩]|[١٢][٠-٩]|٣[٠١])"
_DAY_FIRST = re.compile(r"(?<![\w.,/])(" + _DAY + r"(?:st|nd|rd|th|er|\.)?) (?=(?:" + _MONTH + r")(?!\w))")
_DAY_LAST = re.compile(r"(?<!\w)((?:" + _MONTH + r")\.?) (?=" + _DAY + r"(?:st|nd|rd|th)?(?![\w%]|[.,/:]\d| (?:million|billion|bn|m|k)\b))")


def _shares(whole, parts, gap):
    """How long each part is. All splits of a length stand on one grid, a gap included in each step, so the second column of 2 to 1
    begins where the third of 1 to 1 to 1 does. Where that leaves a part too narrow to use, the gaps come off first and the rest is shared."""
    out = [p / sum(parts) * (whole + gap) - gap for p in parts]
    return out if min(out) >= 0.5 else [p / sum(parts) * (whole - gap * (len(parts) - 1)) for p in parts]


@dataclass(frozen=True)
class Box:
    x: float
    y: float
    w: float
    h: float
    rtl: bool = False

    def cols(self, *parts, gap=None):
        """Side by side: cols(3, 2) is two boxes, 3 to 2. In a right-to-left deck the first is on the right."""
        x, out, gap = self.x, [], SPLIT if gap is None else gap
        for w in _shares(self.w, parts[::-1] if self.rtl else parts, gap):
            out.append(Box(x, self.y, w, self.h, self.rtl))
            x += w + gap
        return out[::-1] if self.rtl else out

    def rows(self, *parts, gap=None):
        """One under the other: rows(1, 3)."""
        y, out, gap = self.y, [], SPLIT if gap is None else gap
        for h in _shares(self.h, parts, gap):
            out.append(Box(self.x, y, self.w, h, self.rtl))
            y += h + gap
        return out

    def inset(self, by=0.2):
        return Box(self.x + by, self.y + by, self.w - 2 * by, self.h - 2 * by, self.rtl)


class _Figures(dict):
    def __missing__(self, key):
        have = ", ".join(self) if self else "none"
        raise KeyError(f"{key!r} is not in d.figures(); figures defined: {have}")


class _Figure(str):
    """The text of a figure, which also carries number: 8.94 behind "EUR 8.9m", whole when it comes from a cell; unit: "EUR m",
    "%"; name: in d.figures(); origin: its cell or sum. scale: what one of the unit is worth; kind: "%", "bps" or "". cell: it comes
    from one, and heading: what the headings there say the sheet is in, such as 1e3 for "EUR k"."""
    number, unit, name, origin, scale, kind, money, cell, heading = None, "", "", None, 1.0, "", False, False, None


def _figure(text, name="", origin=None, number=None, heading=None):
    out = _Figure(text)
    out.name, out.origin, out.cell, out.heading = name, origin, number is not None, heading
    ways = _amounts_read(text, number is not None)
    if number is not None or len(ways) == 1:
        read, out.scale, out.kind, out.unit, out.money = ways[0] if ways else (None, 1.0, "", "", False)
        out.number = read if number is None else number
    return out


def _amounts_read(text, loose=False):
    """What a text with one amount says, as [(number, scale, kind, unit, whether it is money)]: "EUR (1.6)m" is (-1.6, 1e6, "", "EUR m", True).
    Empty when it holds no amount or several, two entries when it can be read two ways (1.250). loose: only the unit is asked for."""
    out = []
    money = rf"(?:{_CUR_CODES}|(?:US|AU|CA|NZ|HK|SG|A|C)?[$€£¥])"
    for t in _readings(text):
        s = _clean_scan(t).strip()
        less = re.fullmatch(rf"(?:{money}\s*)?\(\s*(?:{money}\s*)?[\d.,\s'’]*\d\s*(?:%|x|{_SCALE_PAT})?\s*{money}?\s*\)\s*(?:%|x|{_SCALE_PAT})?\s*{money}?", s)
        if less:
            s = re.sub(r"\s+", " ", re.sub(r"[()]", " ", s)).strip()
        found = list(_AMT_RE.finditer(s))
        if not found or not loose and (len(found) > 1 or re.search(r"\d", s[:found[0].start()] + s[found[0].end():])):
            continue
        m = found[0]
        before, after = s[:m.start("num")], s[m.end():].strip().lower()
        less = less or re.fullmatch(rf"(?:{money}|\s)*-(?:{money}|\s)*", before) or before.endswith("-") or after == "-"
        number, scale = float(m["num"].replace(",", "")), (m["scale"] or "").lower()
        kind = "%" if m["pct"] or re.match(r"(?:pp|pts?|points?|percentage points?)\b", after) else "bps" if re.match(r"(?:bps|basis points?)\b", after) else ""
        cur = _cur_code(_cur_of(m))
        way = (-number if less else number, _SCALE_MULT.get(scale, 1.0), kind, " ".join(x for x in (cur, scale) if x) or kind or ("x" if m["multx"] else ""), bool(cur))
        if way not in out:
            out.append(way)
        if m["pct"] or m["multx"]:                           # 12.345% is no 12345%
            break
    return out


def _scale_said(text, bare=True):
    """What a title or a heading says its figures are in: 1e6 for "Revenue, EUR m" or "in millions", None when it does not say.
    "Rent per m", "M&A fees" and "raised EUR 2.1 million" say nothing. bare: a lone k or m after a comma or in brackets counts, which may be metres."""
    s = re.sub(r"(?i)(?:\b(?:per|pro|par)|/)\s*(?:thousand|million|billion|mille|mm|mn|bn|k|m)\b", " ", str(text).translate(_DIGITS).replace("\u00a0", " "))
    money = rf"(?:{_CUR_CODES}|[$€£¥])"
    found = []
    for scale, words in ((1e3, r"thousands?|tausend|tsd|mille|ألف|الف|آلاف"), (1e6, r"millions?|millionen|mio|mln|mn|مليون|ملايين"),
                         (1e9, r"billions?|milliarden|milliards?|mrd|bn|مليار|مليارات"), (1e5, r"lakhs?|lacs?"), (1e7, r"crores?")):
        found += [(m.start(), scale) for m in re.finditer(rf"(?i)(?<![\w-])(?<!\d\s)(?:{words})(?!\w)", s)]
    for scale, letters in ((1e3, "k|K"), (1e6, "m|M|mm|MM")):
        found += [(m.start(), scale) for m in re.finditer(rf"{money}\s?(?:{letters})\b(?!\s?&)|\b(?:{letters})(?={money}(?!\w))" + (rf"|(?:^|[(,]\s*|\bin )(?:{letters})(?=\s*(?:$|[),;]))" if bare else ""), s)]
    found += [(m.start(), 1e3) for m in re.finditer(rf"(?<![\d.,])['’]?000s?\b|\bT(?={money}(?!\w))", s)]
    return min(found)[1] if found else None


def _written(v, fmt):
    """(the text of a number in an Excel number format, the number that text says, not rounded): 0.1834 in 0.0% is ("18.3%", 18.34).
    Letters without quotes stand for themselves, so "EUR 0.0m" is a format too."""
    held = []

    def hold(m):
        held.append(next((x for x in m.groups() if x), ""))
        return chr(0xE000 + len(held) - 1)
    fmt = str(fmt or "General")
    spaced = re.sub(r'#(?:\\|")?[ \u00a0\u202f]"?##0', "#,##0", fmt)          # 12 480
    s = re.sub(r'"([^"]*)"|\\(.)|\[\$([^\]-]*)(?:-[^\]]*)?\]|_.|\*.', hold, spaced)
    parts = [re.sub(r"\[[A-Za-z]+\s*\d*\]", "", p) for p in s.split(";")]
    limits = [re.match(r"\s*\[(<=|>=|<>|=|<|>)(-?[\d.]+)\]", p) for p in parts]
    less = v < 0
    if any(limits):
        holds = {"<": lambda a, b: a < b, ">": lambda a, b: a > b, "<=": lambda a, b: a <= b, ">=": lambda a, b: a >= b, "=": lambda a, b: a == b, "<>": lambda a, b: a != b}
        k = next((i for i, m in enumerate(limits) if not m or holds[m[1]](v, float(m[2]))), len(parts) - 1)
        part = parts[k][limits[k].end():] if limits[k] else parts[k]
    else:
        k = 1 if less and len(parts) > 1 else 2 if not v and len(parts) > 2 else 0
        part, less = parts[k], less and not k
    with decimal.localcontext(decimal.Context(prec=400)):      # 15 digits, as Excel keeps them, and a half goes up
        said = decimal.Decimal(f"{v:.15g}") * 100 ** part.count("%")
        m = re.search(r"(?:(?P<whole>[0#?][0#?,]*)(?:\.(?P<part>[0#?]*))?|\.(?P<only>[0#?]+))(?P<e>[Ee][+-]?0+)?", part)
        if "General" in part or "@" in part or re.search(r"[0#?]\s*/\s*[0-9#?]", part):       # a fraction: as a plain number
            digits, part = f"{abs(said):.10g}", part if "General" in part else "General"
            digits = f"{decimal.Decimal(digits):f}"
            at = part.index("General"), part.index("General") + 7
        elif not m:
            digits, at = "", (0, 0)                          # a format of words only, such as "-" for nothing
        else:
            whole, places = m["whole"] or "", m["part"] or m["only"] or ""
            cut = len(whole) - len(whole.rstrip(","))
            end = m.end()
            while places and part[end:end + 1] == ",":       # 0.0,, is in millions
                cut, end = cut + 1, end + 1
            said, whole = said / 1000 ** cut, whole.rstrip(",")
            if m["e"]:
                digits = f"{float(abs(said)):.{len(places)}E}"
            else:
                digits = f"{abs(said).quantize(decimal.Decimal(1).scaleb(-len(places)), decimal.ROUND_HALF_UP):{',' if ',' in whole else ''}f}"
                least = len(places.rstrip("#?"))
                while "." in digits and len(digits.partition(".")[2]) > least and digits.endswith("0"):
                    digits = digits[:-1]
                before, dot, after = digits.rstrip(".").partition(".")
                digits = (before.replace(",", " ") if spaced != fmt else before).zfill(whole.count("0")) + dot + after
            at = m.start(), end
    text = part[:at[0]] + digits + part[at[1]:]
    text = re.sub("[\ue000-\uf8ff]", lambda x: held[ord(x.group()) - 0xE000], text)
    text = re.sub(r"\s+", " ", text).strip()
    return ("-" if less and re.search(r"[1-9]", digits) else "") + text, float(said)


_BOOK = re.compile(r"\.(?:xls[xmb]?|xlt[xm]|ods|numbers|csv|tsv)$", re.I)
_CELL = re.compile(r"(?:(?:'((?:[^']|'')+)'|([^!]+))!)?\$?([A-Za-z]{1,3})\$?([1-9]\d{0,6})")


def _is_cell(val):
    """("model.xlsx", "Valuation!B21"), with a form behind it or not. In a pair of a text and its sum the text is no workbook."""
    return isinstance(val, (tuple, list)) and len(val) in (2, 3) and bool(_BOOK.search(str(val[0]).strip()))


def _read_cells(path, refs):
    """{ref: what stands in that cell, or a sentence that says why nothing can be taken from it}. One walk through each sheet."""
    import warnings
    from contextlib import closing

    import openpyxl
    from openpyxl.utils import column_index_from_string
    file, out, by_sheet = re.split(r"[\\/]", str(path))[-1], {}, {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with closing(openpyxl.load_workbook(path, data_only=True, read_only=True)) as wb:
            sheets = {ws.title: ws for ws in wb.worksheets}
            names = ", ".join(list(sheets)[:6]) + (", .." if len(sheets) > 6 else "")
            for ref in refs:
                m = _CELL.fullmatch(ref.strip())
                if not m:
                    out[ref] = f'"{ref}" is not one cell of {file}. Write the sheet and the cell, such as "{next(iter(sheets), "Sheet1")}!B21".'
                    continue
                asked = (m[1] or "").replace("''", "'") or m[2]
                alike = [n for n in sheets if n == asked] or [n for n in sheets if not asked or n.strip().lower() == asked.strip().lower()]
                sheet = alike[0] if len(alike) == 1 else None                # one sheet needs no name
                if sheet is None:
                    out[ref] = (f'{file} has no sheet "{asked}"' if asked else f'"{ref}" does not say which sheet of {file}') + f". It has: {names}."
                else:
                    by_sheet.setdefault(sheet, {}).setdefault((int(m[4]), column_index_from_string(m[3].upper())), []).append(ref)
            blank = []
            for sheet, wanted in by_sheet.items():
                ws, cols = sheets[sheet], {c for _, c in wanted}
                ws.reset_dimensions()
                head, block, above = {}, [], []              # the word over each column, and what the headings say the figures are in
                for r, row in enumerate(ws.iter_rows(max_row=max(r for r, _ in wanted)), 1):
                    for c in cols:
                        cell = row[c - 1] if c <= len(row) else None
                        value = getattr(cell, "value", None)
                        if (r, c) in wanted:
                            here = dict(sheet=sheet, value=value, fmt=getattr(cell, "number_format", "") or "General", error=getattr(cell, "data_type", "") == "e",
                                        near=[str(x.value) for x in row[:c - 1] if isinstance(x.value, str)] + [x for x in [head.get(c)] if x],
                                        block=[k for k, at in block if at in (0, c)], own=[k for k, at in block if at == c], above={k for k, at in above if at in (0, c)})
                            for ref in wanted[r, c]:
                                out[ref] = here
                            blank += [(sheet, r, c)] * (value is None)
                        if value is None or isinstance(value, str):
                            head[c] = value
                    words = [(x.value, k) for k, x in enumerate(row, 1) if isinstance(x.value, str)]
                    if not words and all(x.value is None for x in row):
                        block = []
                    elif words and len(above) < 200:         # headings, not every row of a long list
                        # a note over the table and its corner speak for all of it, "Stations (000)" only for its own column
                        said = [(x, 0 if k == words[0][1] else k) for text, k in words if (x := _scale_said(text))]
                        block, above = block + said, above + said
                blank += [(sheet, r, c) for (r, c), asked in wanted.items() if asked[0] not in out]          # under the last row
        if blank:
            with closing(openpyxl.load_workbook(path, read_only=True)) as wb:
                for sheet, r, c in blank:
                    ws = wb[sheet]
                    ws.reset_dimensions()
                    cell = next(iter(next(iter(ws.iter_rows(r, r, c, c)), ())), None)
                    for ref in by_sheet[sheet][r, c]:
                        out[ref] = (f"{ref} in {file} is a formula without a stored result. Let Excel or LibreOffice open and save the file, then run this again."
                                    if getattr(cell, "data_type", "") == "f" else f"{ref} in {file} is empty. Give the cell that holds the figure.")
    return out


_DIVIDES = re.compile(r"[0#?],+(?![0#?,])")                                        # 0.0,, is in millions


def _bare(fmt):
    """A number format without what it only writes: words in quotes, colours and currencies."""
    return re.sub(r'"[^"]*"|\\.|\[[^\]]*\]', "", str(fmt))


def _heading_scale(cell, money, ask=False):
    """What a cell is in by its number format, its row, its column and, for money, by what stands over the table. None: nothing says.
    ask: two notes over the table that differ are an error, and nobody guesses which of them is meant."""
    shown = _amounts_read(_written(1, cell["fmt"])[0], True)
    if _DIVIDES.search(_bare(cell["fmt"])):
        return 1.0
    if shown and shown[0][1] > 1:
        return shown[0][1]
    near = next((x for x in map(_scale_said, cell["near"]) if x), None)
    if near or not money:
        return near
    if cell["own"]:
        return cell["own"][-1]
    notes = set(cell["block"]) or cell["above"]
    if ask and len(notes) > 1:
        raise ValueError("the notes over the table say two different things")
    return next(iter(notes)) if len(notes) == 1 else None


def _in_form(v, form):
    """A loss is "EUR -1.6m" here, as in the words of a deck: in "-EUR 1.6m" a line could end behind the minus."""
    text, number = _written(v, form)
    return re.sub(rf"^-((?:{_CUR_CODES})\s)", r"\1-", text), number


def _cell_figure(ref, file, cell, form):
    """(text, number) of a cell in its own number format, or in form. Raises ValueError with what to do instead."""
    where, v = f"{ref} in {file}", cell["value"]
    if cell["error"]:
        raise ValueError(f"{where} holds the error {v}. Repair the workbook first.")
    if isinstance(v, str):
        try:
            v = float(v)                                     # a number stored as text
        except ValueError:
            pass
        if isinstance(v, float) and math.isfinite(v):
            pass
        elif not _looked_up(str(cell["value"])):
            raise ValueError(f'{where} holds the words "{str(cell["value"]).strip()[:60]}", no figure. Give the cell that holds the figure.')
        elif form:
            raise ValueError(f'{where} is a text, "{cell["value"].strip()[:60]}", so it takes no form. Leave the third item out.')
        else:
            return re.sub(r"\s+", " ", cell["value"]).strip(), None
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        said = str(v).removesuffix(" 00:00:00")[:40]
        raise ValueError(f"{where} holds {said}, no amount. Write a date, a time or a yes in the words yourself.")
    if not form:
        return _written(v, cell["fmt"])
    form, unquoted = str(form), _bare(form)
    if not re.search(r"[0#]|General", unquoted):
        raise ValueError(f'"{form}" is no form for {where}. Write one such as "EUR 0.0m", "#,##0" or "0.0%".')
    if ";" in unquoted or _DIVIDES.search(unquoted):         # written as Excel does it
        return _written(v, form)
    # A unit written plainly in the form is a wish, so the figure is turned into it. In quotes it is Excel's, and only written.
    plain = _amounts_read(_written(1, unquoted)[0], True)
    want, money = (plain[0][1], plain[0][4]) if plain else (1.0, False)
    if "%" in unquoted and "%" not in _bare(cell["fmt"]) and any(re.search(r"%|\bper ?cent\b", x, re.I) for x in cell["near"]):
        if 0 < abs(v) <= 1:
            raise ValueError(f"""{where} holds {v:.6g} under a heading in %. Write the form as '{form.replace("%", '"%"')}' for {v:.6g}%, or as '{form};-{form}' for {v * 100:.6g}%.""")
        return _in_form(v / 100, form)
    if want == 1:
        return _in_form(v, form)
    try:
        has = _heading_scale(cell, money, True) or (1.0 if abs(v) >= 1e6 else None)
    except ValueError as e:
        unit = re.search(r"[^0#?.,]*$", unquoted)[0]
        raise ValueError(f"""{where} holds {v:,.10g}, and {e} about what it is in. Look at the sheet, and write the figure as a text with its unit, or the form as '{form[:len(form) - len(unit)]}"{unit}"' to write it as it stands.""") from None
    if has is None and abs(v) >= 1000:
        unit = re.search(r"[^0#?.,]*$", unquoted)[0]
        base = form[:len(form) - len(unit)]
        raise ValueError(f"""{where} holds {v:,.10g} and no heading says in what. Write the form as '{base}{"," * max(1, round(math.log(want, 1000)))}{unit}' to divide it, or as '{base}"{unit}"' to write it as it stands.""")
    return _in_form(v * (has or want) / want, form)


def _claims_file(path, temp=None):
    """Where the script leaves word of a deck's figures for the app: in the temp folder, by the place of the deck."""
    folder = temp or tempfile.gettempdir()
    return os.path.join(folder, "meshpool-figures", hashlib.sha256(os.path.normcase(os.path.realpath(str(path))).encode("utf-8", "replace")).hexdigest() + ".json")


def _contents_of(path):
    """A mark of what the slides of a saved deck say: their words and the numbers of their charts, whatever else of the file is changed later. "" for none."""
    import zipfile
    try:
        with zipfile.ZipFile(path) as z:
            return hashlib.sha256(repr([(n, re.findall(rb"<\w+:(?:t|v|pt)(?: [^>]*)?>([^<]+)<", z.read(n))) for n in sorted(z.namelist()) if re.match(r"ppt/(?:slides|charts)/[^/]+\.xml$", n)]).encode()).hexdigest()
    except (OSError, zipfile.BadZipFile):
        return ""


PROOFS = ("numbers", "bars", "line", "scatter", "bridge", "table", "compare", "reasons", "case", "plan", "timeline", "steps", "picture", "text")
_NO_SPACE = re.compile(r"[\u3040-\u30ff\u31f0-\u31ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff66-\uff9f\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff]")


class Deck:
    """Deck(colors={"main": "7A3E2B"}, font="Calibri"): the look, set once in the theme. Right to left when rtl=True.
    paper="A4" or "Letter": upright sheets to print, with type for reading in the hand. paper="wall": large type for a wall or a big room.
    template="their.pptx": the look of a company's own file, its size, colours, fonts, layouts and logo, and none of its slides. The file
    stays as it is. colors= then only for a colour that is not to be theirs."""

    def __init__(self, colors=None, font="Calibri", rtl=False, paper="", template=""):
        kind = str(paper or "").strip().lower()
        prs, used = _their_deck(template) if template else (Presentation(), None)
        size = (prs.slide_width / 914400, prs.slide_height / 914400) if template else (W, H)
        if template and kind not in ("", "wall") and size[0] >= size[1]:
            raise ValueError(f'the pages of template="{os.path.basename(os.fspath(template))}" lie across, and paper="{paper}" stands upright: leave paper= out, or give a template that stands upright')
        globals().update(_sizes(*size, kind == "wall") if template else _WALL if kind == "wall" else {**_SHEET, **({"W": 8.5, "H": 11.0} if kind == "letter" else {})} if paper else _SCREEN)
        self._theirs = os.path.abspath(template) if template else ""
        self.prs, self.rtl, self.font, self.pages, self.faults, self.notes = prs, rtl, font, [], [], []
        self._figs, self._fig_norms, self._given, self._figures_called = _Figures(), {}, [], False
        self.story, self.hues, self.material = None, {}, []       # outline(), options(), given()
        self.colors = {**COLORS, **{k: str(v).lstrip("#").upper() for k, v in (colors or {}).items() if k in COLORS}}
        self._paper, self._swap = "FFFFFF", {}                    # the page; colours that the theme of a company does not have
        self._stand, self._frames = [], {}                        # what stands on each page of a company, and the places of the title and the line under it on its layouts
        _font.update(wider=_WIDER.get(font.lower(), (1.0, 1.03)), high=(1.3, 1.45) if rtl else (1.2, 1.2), own=1.2, rtl=bool(rtl), tongue="")
        if template:
            self._their_look(used, colors or {})
            return
        self.prs.slide_width, self.prs.slide_height = Inches(W), Inches(H)
        self._top = Box(EDGE, 0.45, W - 2 * EDGE, 2 * _high(TITLE, True), rtl)       # the place of the title, room for two lines
        self._area = Box(EDGE, 0, W - 2 * EDGE, H - 0.75, rtl)                       # how far to the sides and down a page may be filled
        self._foot = Box(EDGE + (0.8 if rtl else 0), H - 0.55, W - 2 * EDGE - 0.8, 0.34, rtl)      # the source, beside the number of the page
        self._theme()
        self._layouts()

    def figures(self, table):
        """One table of the deck's figures: f = d.figures({"revenue 2026": ("model.xlsx", "Valuation!B21"), "staff": "120", "gap": ("8 points", "26 - 18")}).
        A sum may name other figures, ("2.0x", "debt / ebitda"), and takes them as they are in their cells, unrounded.
        A figure is a text, a text with its sum, or a cell, written as the cell shows it or in a form given as the third item:
        ("model.xlsx", "Valuation!B21", "EUR 0.0m"). Returns a dict of names to the text to write. bars, line and bridge take
        f["staff"] or "staff" as a number; titles, words and table cells take {staff} in braces. May be called again to add more."""
        self._figures_called = True
        hows, cells, table = self.__dict__.setdefault("_fig_how", {}), self.__dict__.setdefault("_fig_cells", {}), dict(table)
        taken = self._from_cells({str(name): val for name, val in table.items() if _is_cell(val)})
        for name, val in table.items():
            how, number, heading, cell = None, None, None, taken.get(str(name)) if _is_cell(val) else None
            if cell:
                val, number, heading, how, cells[str(name)] = cell
            elif isinstance(val, (tuple, list)) and len(val) == 2:     # (text to write, how it came about)
                val, how = val[0], self._with_figures(str(val[1]), taken)
            key, text = str(name), str(val)
            if not cell:
                cells.pop(key, None)
            norm = re.sub(r"\s+", "", key.lower())
            old_name, old_val = self._fig_norms.setdefault(norm, (key, text))
            if _norm_fig_text(text) != _norm_fig_text(old_val) and not _same_amounts(text, old_val):
                note = (max(1, len(self.pages)), f'the figure "{old_name}" has two values, {old_val} and {text}')
                self.notes += [note] * (note not in self.notes)
            self._figs[key] = _figure(text, key, how, number, heading)
            self._given.append((key, text))
            hows[key] = how
            for n in self.__dict__.get("_braces", {}).pop(key, ()):
                self._no_name(n, key, "give d.figures() before the pages")
        return self._figs

    def _with_figures(self, how, taken):
        """A sum may name other figures, "debt / ebitda". They go in as they stand in their cells, not as they are rounded on the page."""
        known = {**self._figs, **{n: _figure(c[0], n, c[3], c[1], c[2]) for n, c in taken.items()}}
        found = sorted((n for n in known if n and re.search(rf"(?<!\w){re.escape(n)}(?!\w)", how) and known[n].number is not None), key=len, reverse=True)
        if not found or not re.search(r"[-+*/()]", how):
            return how
        worth = {n: known[n].scale if not known[n].kind else {"%": 0.01, "bps": 1e-4}.get(known[n].kind, 1.0) for n in found}
        least = min((w for n, w in worth.items() if not known[n].kind), default=1.0)
        put = {n: f"{_exact(known[n]) * (w if known[n].kind else w / least):.12g}" for n, w in worth.items()}
        said = re.sub("|".join(rf"\{{{re.escape(n)}\}}|(?<!\w){re.escape(n)}(?!\w)" for n in found), lambda m: (lambda v: f"({v})" if v[0] == "-" else v)(put[m[0].strip("{}") if m[0] not in put else m[0]]), how)
        return said if _SUM_HOW.fullmatch(said) else how

    def _from_cells(self, asked):
        """{name: (text, number, what its headings say it is in, origin, (file, cell, stored value))} for figures given as cells. Every one that can't be taken is in one error."""
        out, wrong, books = {}, [], {}
        for name, val in asked.items():
            books.setdefault(str(val[0]).strip(), []).append((name, str(val[1]).strip(), val[2] if len(val) == 3 else None))
        for file, wanted in books.items():
            path = file if os.path.isfile(file) else next((m for m in self.material if re.split(r"[\\/]", m)[-1] == file and os.path.isfile(m)), file)
            why, read = "", {}
            if not re.search(r"\.xl[st][xm]$", file, re.I):
                why = f"{file} is no .xlsx workbook. Save it as .xlsx, or write the figure as a text."
            elif not os.path.isfile(path):
                why = f"there is no file {file} in the folder the script runs in. Give its path as in d.given()."
            else:
                try:
                    read = _read_cells(path, dict.fromkeys(ref for _, ref, _ in wanted))
                except Exception as e:
                    why = f"{file} can't be read ({type(e).__name__}). It may be damaged or locked with a password: save it again as .xlsx."
            for name, ref, form in wanted:
                try:
                    cell = why or read[ref]
                    if isinstance(cell, str):
                        raise ValueError(cell)
                    text, number = _cell_figure(ref, file, cell, form)
                    at = ref.replace("$", "") if "!" in ref else f"{cell['sheet']}!{ref.replace('$', '')}"
                    out[name] = text, number, _heading_scale(cell, True), f"{file}, {at}", (file, at, None if number is None else float(cell["value"]))
                except ValueError as e:
                    wrong.append(f'd.figures(), "{name}": {e}')
        if wrong:
            raise ValueError("\n".join(wrong[:8]) + (f"\nand {len(wrong) - 8} more" if len(wrong) > 8 else ""))
        return out

    def _said(self, text, n=None):
        """The words with every {name} that is exactly a name in d.figures() written as its figure. Any other brace stays."""
        if "{" not in str(text) or isinstance(text, _Name):
            return text
        n = n or len(self.pages) + 1

        def write(m):
            name = m[1]
            if name in self._figs:
                return str(self._figs[name])
            near = difflib.get_close_matches(name.lower(), [k.lower() for k in self._figs], 1, 0.85)
            if near:
                self._no_name(n, name, f'the nearest is "{next(k for k in self._figs if k.lower() == near[0])}"')
            else:
                self.__dict__.setdefault("_braces", {}).setdefault(name, []).append(n)
            return m[0]
        return re.sub(r"\{([^{}]+)\}", write, str(text))

    def _no_name(self, n, name, what):
        fault = (n, f"{{{name}}} stands on the slide as it is typed: no figure had that name there, {what}")
        self.faults += [fault] * (fault not in self.faults)

    def _claims(self):
        """What the script says of each figure, for the check of the finished deck: a sum, a cell and its stored value, or neither."""
        hows, cells = self.__dict__.get("_fig_how") or {}, self.__dict__.get("_fig_cells") or {}
        out = []
        for name, text in self._figs.items():
            file, cell, value = cells.get(name) or (None, None, None)
            out.append({"name": name, "text": str(text), "how": None if file else hows.get(name), "file": file, "cell": cell, "value": value})
        return out

    def _hand_over(self, path):
        """Leaves the claims in the temp folder, where the app finds them when it checks the finished file. Never in the person's
        folder, and a deck is saved whether this works or not."""
        spare = ""
        if not isinstance(path, (str, os.PathLike)):         # saved into memory: there is no file to check
            return
        try:
            def whole(file):
                return os.path.abspath(next((m for m in self.material if not os.path.isfile(file) and re.split(r"[\\/]", m)[-1] == file), file))
            to = _claims_file(path)
            os.makedirs(os.path.dirname(to), mode=0o700, exist_ok=True)
            word = {"deck": os.path.realpath(str(path)), "contents": _contents_of(path), "given": [os.path.abspath(m) for m in self.material],
                    "claims": [{**c, "file": whole(c["file"]) if c["file"] else None} for c in self._claims()]}
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=os.path.dirname(to), suffix=".new", delete=False) as f:
                spare = f.name
                json.dump(word, f)
            os.replace(spare, to)
        except Exception:                                    # the app checks the file without it
            if spare and os.path.exists(spare):
                try:
                    os.remove(spare)
                except OSError:
                    pass

    def given(self, *files, text=""):
        """The files the figures come from, relative to the folder the script runs in. text: the lines with a figure that the person wrote
        in the chat. Called again, it adds to what was given before."""
        self.material = list(dict.fromkeys([*self.material, *map(str, files)]))
        self._given_text = "\n".join(dict.fromkeys(x for x in (self.__dict__.get("_given_text") or "", str(text or "")) if x.strip()))
        self._given_called = True

    # ------------------------------------------------------------------------- what a reader notices, said by save()
    def _advice(self):
        """[(slide, what)]: nothing is broken, but a reader would stumble. Never a fault: one that breaks says nothing."""
        out = []
        for look in (self._story_advice, self._reader_advice):
            try:
                out += [x for x in look() if x not in out]
            except Exception as e:
                print(f"A look at the pages did not run ({look.__name__}, {type(e).__name__}: {str(e)[:120]}).")
        return sorted(out, key=lambda x: x[0])

    def outline(self, answer, pages):
        """The deck's story, written before any page: d.outline("Expand into North first.", [("North grew 18% in 2026", "bars", ["north rev"])]).
        answer: the deck's answer in one sentence. pages: list of (title, proof, figures) for each content page in order (not cover or section);
        proof is one of numbers, bars, line, scatter, bridge, table, compare, reasons, case, plan, timeline, steps, picture, text; figures are names from d.figures() and may be left out."""
        example = 'd.outline("Expand into North first.", [("North grew 18% in 2026", "bars", ["revenue 2026"])])'
        if not isinstance(answer, str) or not answer.strip():
            raise ValueError(f"give the deck's answer as one sentence, followed by the list of pages: {example}")
        if not isinstance(pages, (list, tuple)) or not pages:
            raise ValueError(f"give a list of (title, proof, figures) entries after the answer: {example}")
        parsed = []
        for entry in pages:
            if not isinstance(entry, (list, tuple)) or not 2 <= len(entry) <= 3:
                raise ValueError(f"each page entry must be (title, proof) or (title, proof, figures): {example}")
            title, proof = entry[0], entry[1]
            raw_figs = entry[2] if len(entry) == 3 else None
            if not isinstance(title, str) or not title.strip():
                raise ValueError(f"each page entry needs a sentence as its title: {example}")
            if not isinstance(proof, str) or proof.strip().lower() not in PROOFS:
                raise ValueError(f"unknown proof {proof!r}: use one of {', '.join(PROOFS)}, as in {example}")
            if raw_figs is None:
                figs = []
            elif isinstance(raw_figs, str):
                figs = [raw_figs.strip()] if raw_figs.strip() else []
            elif isinstance(raw_figs, (list, tuple, set)):
                if not all(isinstance(x, str) and x.strip() for x in raw_figs):
                    raise ValueError(f"figures in a page entry must be names from d.figures(): {example}")
                figs = [x.strip() for x in raw_figs]
            else:
                raise ValueError(f"figures in a page entry must be a list of names from d.figures(): {example}")
            parsed.append({"title": title.strip(), "proof": proof.strip().lower(), "figures": figs})
        self.story = {"answer": answer.strip(), "pages": parsed}
        return self.story

    @staticmethod
    def _story_title(page):
        sh = page.slide.shapes.title
        return _unmarked(sh.text_frame.text or "") if sh is not None and sh.has_text_frame else ""

    @staticmethod
    def _story_key(text):
        s = _plain(_unmarked(text)).replace("\u00a0", " ").replace("\u202f", " ").replace("\u2212", "-")
        return re.sub(r"\s+", " ", s).strip().rstrip(".").lower()

    def _story_advice(self):
        visible = [p for p in self.pages if p.slide._element.get("show") not in ("0", "false")]
        content = [p for p in visible if not p.cover]
        first = visible[0].n if visible else 1
        out = []
        if self.story is None and len(content) >= 5 and self.prs.slide_width > self.prs.slide_height:
            out.append((first, "write d.outline(answer, [(title, proof, figures), ..]) before the pages: it keeps the deck to one argument and checks that every page has its proof"))
        if len(visible) > 1:
            for p in content:
                title = _plain(self._story_title(p)).strip()
                if _NO_SPACE.search(title):
                    continue
                words = [w for w in re.split(r"\s+", title) if any(c.isalnum() for c in w)]
                if len(words) < 4:
                    said = f'"{title}" is a label' if title else "the title is empty"
                    out.append((p.n, f"{said}: say what the page shows, as a sentence"))
        if self.story is None:
            return out
        entries = self.story["pages"]
        used, paired = set(), {}
        for p in content:
            key = self._story_key(self._story_title(p))
            idx = next((i for i, e in enumerate(entries) if i not in used and self._story_key(e["title"]) == key), None)
            if idx is not None:
                used.add(idx)
                paired[p] = idx
        if len(content) == len(entries):
            for p, idx in zip((p for p in content if p not in paired), (i for i in range(len(entries)) if i not in used)):
                used.add(idx)
                paired[p] = idx
        else:
            for p in content:
                if p not in paired:
                    title = _plain(self._story_title(p)).strip()
                    out.append((p.n, f'"{title}" is not in d.outline(): add it to the outline or drop the page'))
            missing = [e["title"] for i, e in enumerate(entries) if i not in used]
            if missing:
                shown = ", ".join(f'"{t}"' for t in missing[:3]) + (f" and {len(missing) - 3} more" if len(missing) > 3 else "")
                verb, what = ("was", "the page or drop it") if len(missing) == 1 else ("were", "the pages or drop them")
                out.append((first, f"d.outline() lists {shown}, which {verb} not drawn: add {what} from d.outline()"))
        for p, idx in paired.items():
            if p._slots():
                continue
            proof = entries[idx]["proof"]
            parts = {part for part, _, _ in p.made}
            met = bool(parts & {"text", "bullets"}) if proof == "text" else proof in parts
            if not met:
                want = "p.text() or p.bullets()" if proof == "text" else f"p.{proof}()"
                out.append((p.n, f'd.outline() names "{proof}" as the proof, but none was drawn: add {want} or update the outline'))
        slide_of = {idx: p.n for p, idx in paired.items()}
        bad_figs = {}
        for idx, entry in enumerate(entries):
            n = slide_of.get(idx, first)
            for name in entry["figures"]:
                if name not in self._figs and re.sub(r"\s+", "", name.lower()) not in self._fig_norms:
                    bad_figs.setdefault(n, [])
                    if name not in bad_figs[n]:
                        bad_figs[n].append(name)
        for n, names in bad_figs.items():
            shown = ", ".join(f'"{x}"' for x in names[:5])
            if len(names) == 1:
                out.append((n, f"figure {shown} in d.outline() is not in d.figures(): add it to d.figures() or drop it from the outline"))
            else:
                out.append((n, f"figures {shown} in d.outline() are not in d.figures(): add them to d.figures() or drop them from the outline"))
        return out

    def options(self, *names):
        """Two to four choices the deck weighs up, the recommended one first. Each keeps one colour in the whole deck."""
        self.hues = {str(n): c for n, c in zip(names, (MAIN, DARK, MARK, MUTED))}

    def limits(self, entries):
        """Limits on the choices in d.options(). Use numbers or sums, and give any reason to break a limit as the fifth item.
        An empty list means there are no limits. Calling again replaces the list."""
        example = 'd.limits([("work hours", "at most", 80, {"Rush": "7 * 12", "Steady": 72}, "a spare crew covers the extra work")])'
        if not isinstance(entries, list):
            raise ValueError(f"Give a list of limits. For example, {example}.")
        parsed = []
        for entry in entries:
            if not isinstance(entry, (list, tuple)) or len(entry) not in (4, 5):
                raise ValueError(f"Each limit needs a name, direction, bound, values by choice and optional reason. For example, {example}.")
            what, direction, bound, values = entry[:4]
            reason = entry[4] if len(entry) == 5 else None
            if (not isinstance(what, str) or not what.strip() or not isinstance(direction, str) or direction not in ("at most", "at least")
                    or not isinstance(values, dict)):
                raise ValueError(f'Give a name, "at most" or "at least", a bound and a dict of values by choice. For example, {example}.')
            if reason is not None and not isinstance(reason, str):
                raise ValueError(f"Write the optional reason as text after the dict. For example, {example}.")
            parsed.append((what.strip(), direction, bound, dict(values), (reason or "").strip()))
        self._limits = parsed

    def _reader_advice(self):
        """What a reader of a screen deck would stumble on, and what the parts themselves found on every paper. Silent on a hidden slide, and
        when in doubt."""
        pages = [p for p in self.pages if not p.cover and p.slide._element.get("show") not in ("0", "false")]
        if W < H:                                            # a sheet is read in the hand: how much a page says or leaves white is its own affair
            return [(p.n, what) for p in pages for what in dict.fromkeys(p.remarks)]
        out, kinds = [], set()

        def say(n, kind, what):
            if (n, kind) not in kinds:
                kinds.add((n, kind))
                out.append((n, what))

        for p in pages:
            if _chart_says_nothing_new(p):
                say(p.n, "chart", "show what the figures don't, over time, by part or against a limit, or leave the chart out")
            nwords, most = _page_words(p), 180 if any(kind == "reasons" for kind, _, _ in p.made) else 110         # the page of reasons is the whole case, for who reads no other
            if nwords > most:
                say(p.n, "words", f"this page has {nwords} words: cut to at most about {most}")
            told = _figure_told_thrice(p)
            if told:
                say(p.n, "figure", f"{told} is told three times or more on this page: say it once")
            for point in _read_aloud(p):
                short = _plain(point)[:40].rstrip() + ".." * (len(_plain(point)) > 40)
                say(p.n, point, f'"{short}" on the panel reads the chart aloud: say why, or what follows')
            src = p.source or ""
            english = not _ARABIC.search(src + (p.slide.shapes.title.text_frame.text if p.slide.shapes.title else ""))
            if english and _CAVEAT.search(src):
                say(p.n, "caveat", "say the caveat on the page: the source line only names where figures come from")
            if _FILE_SOURCE.fullmatch(src.strip()):
                say(p.n, "file", "name the source in words, with its date")
            losers = _more_than_the_only_loser(p)
            if losers:
                say(p.n, "only", f"the title says one alone loses, and the page shows a loss for {' and '.join(losers)}")
            if p.empty > (0.2 if any(_ALIKE.get(kind) == "chart or table" and kind != "plan" for kind, _, _ in p.made) else 0.38) and not _closes(p) and not _calm(p):          # words, steps and dates end where they end
                say(p.n, "empty", f"the lower {p.empty:.0%} of the page is empty: {_room_left(p)}")
            elif p.hole and not _calm(p):
                share, last, wide = p.hole
                say(p.n, "empty", f"{share:.0%} of the page is empty under {last.what}, beside what goes on: " + (
                    "say there what caused it and what follows, or give the exhibit more of the width with p.body.cols(3, 1)" if last.pane or last.what.startswith("the text")
                    else "put it over the rest of the page, with p.body.rows(1, 3)" if last.what.startswith("the headline")
                    else "put the two one under the other, with p.body.rows(1, 1), or leave out the one that the title does not need"))
            for what in p.remarks:
                say(p.n, what, what)
        for n, what in _same_shape_remarks(pages, [p.n for p in self.pages if p.cover]):
            say(n, "shape", what)
        if len(pages) >= 10 and not any(p.part for p in self.pages):
            say(pages[0].n, "section", "put d.section() before each part: in a deck this long every page then says where the reader is")
        late = _answer_comes_late(self, pages)
        if late:
            say(late[0], "answer", f"the choice is open until slide {late[1]}: say the answer on the cover or on the first page after it")
        against = _advice_against_own_page(self, pages)
        if against:
            say(against[0], "own page", against[1])
        left = _measures_left_out(self, pages)
        if left:
            say(left[0], "measures", f"the material holds more figures for {', '.join(left[1][:3])} than the deck shows: if they asked how these compare, put them side by side in a table")
        money = _money_without_currency(self.pages)
        if money:
            say(money, "currency", "write the currency with the amounts, such as EUR")
        return out

    def _hue(self, name):
        """The colour that stands for this option in the whole deck, None when the name is no option."""
        if not self.hues or name is None:
            return None
        text, hits = str(name).strip(), []
        own = next((col for opt, col in self.hues.items() if text.lower() == opt.lower()), None)
        if own is not None:                                      # "Buy later" is itself, not "Buy" as well
            return own
        for opt, col in self.hues.items():
            if re.search(r"(?<!\w)" + re.escape(opt) + r"(?!\w)", text, re.I):
                hits.append(col)
        return hits[0] if len(hits) == 1 else None

    def _hex(self, color, share=1.0):
        """RRGGBB of a theme colour in this deck. share: mixed so far with the page, as a pale fill is."""
        name = next((n for n, c in _THEMED.items() if c == color), None)
        code = str(color) if isinstance(color, RGBColor) else self._paper if name is None else self.colors[name]
        return "".join(f"{round(share * int(code[i:i + 2], 16) + (1 - share) * int(self._paper[i:i + 2], 16)):02X}" for i in (0, 2, 4))

    def _on(self, fill, share=1.0):
        """PAPER or INK, whichever reads better on this fill. Every word on a coloured shape or bar takes its colour from here."""
        behind = self._hex(fill, share)
        return max((PAPER, INK), key=lambda c: _contrast(self._hex(c), behind))

    def _reads(self, color, behind=PAPER):
        """This colour for words when it reads well enough on what is behind them, else DARK, else INK, or PAPER on a dark panel: a yellow
        fills bars and writes no heading."""
        return next((c for c in (color, DARK) if _contrast(self._hex(c), self._hex(behind)) >= 4.5), self._on(behind))

    # ------------------------------------------------------------------------------------------------ the frame
    def _theme(self):
        part = self.prs.slide_master.part.part_related_by(RT.THEME)
        root = etree.fromstring(part.blob)
        scheme = root.find(".//" + qn("a:clrScheme"))
        for name, slot in _SLOT.items():
            el = scheme.find(qn("a:" + slot))
            for old in list(el):
                el.remove(old)
            etree.SubElement(el, qn("a:srgbClr")).set("val", self.colors[name])
        for kind in ("a:majorFont", "a:minorFont"):
            root.find(".//" + qn(kind)).find(qn("a:latin")).set("typeface", self.font)
        part._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)

    def _layouts(self):
        names = {"Title Slide": "Cover", "Section Header": "Section", "Title Only": "Page"}
        for lay in list(self.prs.slide_layouts):
            if lay.name in names:
                lay.name = names[lay.name]
            else:
                self.prs.slide_layouts.remove(lay)
        master = self.prs.slide_master
        side = "r" if self.rtl else "l"
        for ph in master.placeholders:
            kind = ph.placeholder_format.type
            if "TITLE" in str(kind):
                _place(ph, self._top)
                body = ph._element.txBody.find(qn("a:bodyPr"))
                for k, v in {"anchor": "t", "lIns": "0", "rIns": "0", "tIns": "0", "bIns": "0"}.items():
                    body.set(k, v)
                for auto in list(body):
                    body.remove(auto)
        styles = master._element.find(qn("p:txStyles"))
        level = styles.find(qn("p:titleStyle")).find(qn("a:lvl1pPr"))
        level.set("algn", side)
        level.set("rtl", "1" if self.rtl else "0")
        _spaced(level, True)
        run = level.find(qn("a:defRPr"))
        run.set("sz", str(TITLE * 100))
        run.set("b", "1")
        over = _SCHEME[self._on(DARK)]                           # the words of a cover
        for lay in self.prs.slide_layouts:
            for ph in list(lay.placeholders):
                kind = str(ph.placeholder_format.type)
                if "SLIDE_NUMBER" in kind:
                    _place(ph, Box(EDGE if self.rtl else W - EDGE - 0.6, H - 0.52, 0.6, 0.28))
                    _style(ph, SOURCE, _SCHEME[self._reads(TC.ACCENT_6)] if lay.name == "Page" else over, "l" if self.rtl else "r", "ctr")
                elif "DATE" in kind or "FOOTER" in kind:
                    ph._element.getparent().remove(ph._element)
                elif lay.name == "Page":
                    xfrm = ph._element.spPr.find(qn("a:xfrm"))
                    if xfrm is not None:
                        ph._element.spPr.remove(xfrm)
                elif "TITLE" in kind and "SUBTITLE" not in kind:
                    _place(ph, self._cover_box())
                    _style(ph, COVER, over, side, "b")
                else:
                    _place(ph, Box(EDGE + 0.3, H * 0.31 + 1.65, W - 2 * EDGE - 1.2, 0.9))
                    _style(ph, round(18 * UNIT), over, side, "t")
            if lay.name != "Page":
                fill = lay.background.fill
                fill.solid()
                fill.fore_color.theme_color = DARK
        self._lays = {lay.name: lay for lay in self.prs.slide_layouts}

    def _their_look(self, used, asked):
        """The look of a company's file: its size, colours, fonts and layouts. The title goes where the file has it, what stands on every page
        is kept clear of, and a part takes the nearest colour of the theme, or one worked out from it, where the theme has none for that use:
        a third accent is seldom a grey, nor a fourth the green of a rise. asked: colours the script gives, unless they are the kit's own."""
        self._lays = _their_layouts(self.prs, used)
        page = self._lays["Page"]
        look, title = _Look(page), _holds(page)["title"][0]
        fonts = [el.get("typeface") or "Calibri" for el in (look.theme.find(".//" + qn(f"a:{k}Font") + "/" + qn("a:latin")) for k in ("minor", "major")) if el is not None] or ["Calibri"]
        self.font = fonts[0]
        # The font of a company is often not on the computer that draws the pages, and the one that takes its place is a wide one. Room to spare
        # is better than a line too many, so its letters are taken for as wide as those.
        plain = {"calibri": (1.0, 1.03), "carlito": (1.0, 1.03), **dict.fromkeys(("georgia", "garamond", "palatino"), (1.27, 1.1)), **{k: v for k, v in _WIDER.items() if k != "georgia"}}
        known = [next((w for name, w in plain.items() if f.lower().startswith(name)), (1.16, 1.09)) for f in fonts]
        _font.update(wider=tuple(map(max, *known, (0, 0))), own=max(next((x for name, x in _HIGHER.items() if f.lower().startswith(name)), 1.2) for f in fonts))
        how = look.type(title)
        if 0.8 * TITLE <= how["size"] <= 1.2 * TITLE:
            globals()["TITLE"] = round(how["size"])
        two, stand = 2 * _high(TITLE, True), look.standing(Box(0, 0, W, H))

        # the title
        own = _inside(title, how)
        if own.w < 0.4 * W:                                                            # a title at the side of the page: across the top it is a sentence of two lines, not of six
            own = Box(EDGE, 0.45, W - 2 * EDGE, two)
        y = max(0.15, own.y + {"ctr": (own.h - two) / 2, "b": own.h - two}.get(how["anchor"], 0.0))
        rules = [t for t in stand if t.w > 0.5 * own.w and t.h < 0.1 and own.y + 0.5 * own.h < t.y < y + two and t.x < own.x + own.w and t.x + t.w > own.x]
        y = max(0.15, min([y, *(t.y - two - 0.04 for t in rules)]))                    # a line under their title stays under it
        top = Box(own.x, y, own.w, two, self.rtl)
        top = _clear(top, [t for t in stand if t.w < 0.5 * top.w and _common(t, top) < 0.8 * top.w * top.h], "x")
        self._top = top if top.w > 0.4 * W else Box(own.x, y, own.w, two, self.rtl)

        # the number of the page, and the source beside it
        numbers = _holds(page)["number"] or [ph for ph in look.master.placeholders if "SLIDE_NUMBER" in str(ph.placeholder_format.type)]
        at = Box(*(x / 914400 for x in (numbers[0].left, numbers[0].top, numbers[0].width, numbers[0].height))) if numbers and numbers[0].left is not None else None
        by, high = max(1.0, UNIT if UNIT < 1.5 else 1.0), max(0.34, 2 * _high(SOURCE))
        if at is None:
            at = Box(EDGE if self.rtl else W - EDGE - 0.6, H - 0.52 * by, 0.6, 0.28)
        free = _clear(at, [t for t in stand if _common(t, at) < 0.8 * at.w * at.h], "x")      # a number half under their logo moves beside it
        moved, at = free.w >= 0.4 and free != at, free if free.w >= 0.4 else at
        body = next((ph for ph in look.master.placeholders if "BODY" in str(ph.placeholder_format.type) and ph.left is not None and ph.width > 0.5 * self.prs.slide_width), None)
        wide = _inside(body, look.type(body)) if body is not None else Box(EDGE, 0, W - 2 * EDGE, 0)
        left, right = wide.x, wide.x + wide.w
        left, right = self._top.x if abs(left - self._top.x) < 0.3 else left, right if abs(right - own.x - own.w) > 0.3 else own.x + own.w
        low = [at.y + at.h / 2 - high / 2] * (at.y > 0.8 * H) + [H - 0.55 * by]
        for y in [*low, *sorted((t.y - high - 0.06 for t in stand if t.y > 0.8 * H), reverse=True)]:
            y = min(y, H - high - 0.03)
            strip = Box(left, y, right - left, high, self.rtl)
            near = [t for t in [*stand, at] if _common(t, strip) < 0.8 * strip.w * strip.h]
            foot = _clear(strip, [t for t in near if t.w < 0.5 * strip.w], "x", 0.1)
            if foot.w > 0.4 * W and not any(_common(replace(t, y=t.y - 0.01, h=t.h + 0.02), foot) for t in near if t.w >= 0.5 * strip.w):
                self._foot = foot
                break
        else:
            self._foot = Box(left, low[0], right - left, high, self.rtl)

        # what is left for the page
        end = min(self._foot.y - 0.2 * by, wide.y + wide.h if wide.y + wide.h > 0.75 * H else H)
        self._area = Box(left, 0, right - left, end, self.rtl)
        room = Box(left, self._top.y + _high(TITLE, True) + 0.7 * GAP, right - left, end - self._top.y - _high(TITLE, True) - 0.7 * GAP)
        self._stand = [t for t in stand if _common(t, room) < 0.8 * room.w * room.h]
        self._their_colors(look, look.behind(self._room(1)), how["color"], {k: v for k, v in asked.items() if k in COLORS and self.colors[k] != COLORS[k]})

        for lay in self.prs.slide_layouts:                                             # the title in the two lines that were measured, and in letters as they are written
            for name in [k for k, x in self._lays.items() if x is lay and (k == "Page" or lay is not page)][:1]:
                its, view = _holds(lay), look if name == "Page" else _Look(lay)
                ph = its["title"][0]
                style = view.type(ph)
                align = "ctr" if style["align"] == "ctr" else "r" if self.rtl else "l"
                if name == "Page":
                    box, size, anchor = self._top, TITLE, "t"
                else:
                    box, anchor = _inside(ph, style), style["anchor"]
                    size = min(round(style["size"]), round(1.1 * COVER))
                    size = next((s for s in range(size, HEAD, -1) if 2 * _high(s, True) <= box.h + 0.02), HEAD)
                sides = (style["sides"][0], style["sides"][2]) if name == "Page" else (0.0, 0.0)      # the box of a title lies on that of their other pages
                _dress(ph, box, size, align, anchor, self.rtl, view, self._told_apart(view, style["color"], view.behind(box)), sides=sides)
                self._frames[name] = box, size, align, sides
                for words in its["words"][:1] if name != "Page" else ():
                    style = view.type(words)
                    box, size = _inside(words, style), min(round(style["size"]), round(24 * UNIT))
                    align = "ctr" if style["align"] == "ctr" else "r" if self.rtl else "l"
                    _dress(words, box, size, align, style["anchor"], self.rtl, view, self._told_apart(view, style["color"], view.behind(box)), False)
                    self._frames[name] += (box, size)
        for name in ("Cover", "Section"):                                              # one layout for both, or none of its own
            other = next((k for k in ("Page", "Cover") if self._lays[k] is self._lays[name]), name)
            self._frames.setdefault(name, self._frames[other])

        if not _holds(page)["number"]:
            new = copy.deepcopy(numbers[0]._element) if numbers else parse_xml(
                '<p:sp xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><p:nvSpPr><p:cNvPr id="9002" name="Slide number"/>'
                '<p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="sldNum" sz="quarter" idx="12"/></p:nvPr></p:nvSpPr><p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/><a:p>'
                '<a:fld id="{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}" type="slidenum"><a:rPr/><a:t>1</a:t></a:fld></a:p></p:txBody></p:sp>')
            page.shapes._spTree.append(new)
        number = _holds(page)["number"][0]
        if not numbers or moved or _contrast(look.type(number)["color"] or "808080", look.behind(at) or self._paper) < 4.5:
            behind = look.behind(at) or self._paper
            color = self.colors["soft"] if _contrast(self.colors["soft"], behind) >= 4.5 else max(("000000", "FFFFFF"), key=lambda c: _contrast(c, behind))
            _dress(number, at, SOURCE, "ctr" if numbers and look.type(number)["align"] == "ctr" else "r", "ctr", False, look, color, False)
            fill = number._element.find(".//" + qn("a:defRPr") + "/" + qn("a:solidFill"))
            for own in number._element.iterfind(".//" + qn("a:fld") + "/" + qn("a:rPr")):      # LibreOffice draws a page number in the master's colour
                for old in list(own):
                    own.remove(old)
                own.set("sz", str(SOURCE * 100))
                own.append(copy.deepcopy(fill))
        usual = self.prs.part._element.find(qn("p:defaultTextStyle"))                  # a text box takes from here what it doesn't say itself
        for el in list(usual.iter()) if usual is not None else ():
            if isinstance(el.tag, str) and re.fullmatch(r"lnSpc|spcBef|spcAft|bu\w+", etree.QName(el).localname):
                el.getparent().remove(el)
        if usual is None:                                                              # it stands before the few things that may follow it
            usual = etree.Element(qn("p:defaultTextStyle"))
            after = self.prs.part._element.find(qn("p:notesSz"))
            for name in ("custShowLst", "photoAlbum", "custDataLst", "kinsoku", "embeddedFontLst"):
                after = found if (found := self.prs.part._element.find(qn(f"p:{name}"))) is not None else after
            after.addnext(usual)
        for n in range(1, 10):                                                         # and its font: that of the theme, as in the charts and tables, whatever the program would take
            level = usual.find(qn(f"a:lvl{n}pPr"))
            if level is None:
                level = etree.Element(qn(f"a:lvl{n}pPr"))
                usual.insert(sum(el.tag in {qn("a:defPPr"), *(qn(f"a:lvl{k}pPr") for k in range(1, n))} for el in usual), level)
            run = level.find(qn("a:defRPr"))
            if run is None:
                run = etree.Element(qn("a:defRPr"))
                level.insert(sum(el.tag != qn("a:extLst") for el in level), run)
            for old in [el for el in run if el.tag in {qn(f"a:{k}") for k in ("latin", "ea", "cs", "sym")}]:
                run.remove(old)
            at = sum(etree.QName(el).localname not in ("hlinkClick", "hlinkMouseOver", "rtl", "extLst") for el in run)
            for k, (name, short) in enumerate((("latin", "lt"), ("ea", "ea"), ("cs", "cs"))):
                run.insert(at + k, etree.Element(qn(f"a:{name}"), typeface=f"+mn-{short}"))

    def _told_apart(self, look, color, behind):
        """None when words of this colour read well on what is behind them, or nobody can tell; else the one of the company's four plain colours that reads best."""
        if behind is None or color is None or _contrast(color, behind) >= 4.5:
            return None
        best = max(("tx1", "bg1", "tx2", "bg2"), key=lambda n: _contrast(look.scheme(n) or behind, behind))
        return look.scheme(best) if _contrast(look.scheme(best) or behind, behind) >= 4.5 else max(("000000", "FFFFFF"), key=lambda c: _contrast(c, behind))

    def _their_colors(self, look, paper, title, asked):
        """What each colour of the kit is in the theme of a company, on its light or dark page."""
        if paper is None:                                                              # a photograph behind the page: their title says whether it is a dark one
            paper = "FFFFFF" if _lum(title or "000000") < 0.4 else "1A1A1A"

        def on(color):
            return _contrast(color, paper)
        s = look.scheme
        ink = next((c for c in (s("tx1"), s("bg1")) if c and on(c) >= 4.5), max(("000000", "FFFFFF"), key=on))
        accents = [c for c in (s(f"accent{i}") for i in range(1, 7)) if c]
        main = next((c for c in accents if on(c) >= 1.3), ink)
        rest = [c for c in accents if c != main]
        tint = next((c for c in (s("bg2"),) if c and 1.04 <= on(c) <= 1.4 and _contrast(ink, c) >= 7), _mixed(paper, ink, 0.06 if _lum(paper) > 0.18 else 0.1))
        grey = [c for c in rest if _sat(c) <= 0.2]
        soft = next((c for c in grey if _contrast(c, paper) >= 4.5 <= _contrast(c, tint) and on(c) < 0.75 * on(ink)), None) or next(
            c for c in (_mixed(paper, ink, k / 100) for k in range(60, 101, 4)) if min(_contrast(c, paper), _contrast(c, tint)) >= 4.5 or c == ink)
        dark = next((c for c in (s("tx2"), s("bg2")) if c and on(c) >= 4.5), ink)

        def of(hues, usual):
            """The accent of this hue, else the usual colour, moved towards the ink until it can be seen."""
            got = next((c for c in rest if _sat(c) >= 0.25 and on(c) >= 1.8 and any(lo <= _hue_of(c) <= hi for lo, hi in hues)), None)
            return got or next(c for c in (_mixed(usual, ink, k / 10) for k in range(11)) if on(c) >= 3 or c == ink)
        got = {"ink": ink, "dark": dark, "tint": tint, "main": main, "soft": soft, "muted": next((c for c in grey if 1.6 <= on(c) <= 4), None) or _mixed(paper, ink, 0.36),
               "mark": next((c for c in rest if on(c) >= 2 and _sat(c) > 0.2), None) or of((), COLORS["mark"]),
               "good": of(((85, 170),), COLORS["good"]), "bad": of(((0, 18), (345, 360)), COLORS["bad"])}
        self.colors, self._paper = {**got, **{k: self.colors[k] for k in asked}}, paper
        names = {**_SLOT, "ink": "tx1", "dark": "tx2", "tint": "bg2"}
        self._swap = {names[k]: c for k, c in self.colors.items() if s(names[k]) != c}
        if s("bg1") != paper:
            self._swap["bg1"] = paper

    def _paint(self, root):
        """Writes a colour that the company's theme does not have, or has under another name, as it is. The others stay tied to the theme."""
        for el in list(root.iter(qn("a:schemeClr"))) if self._swap else ():
            code = self._swap.get(el.get("val"))
            if code:
                new = OxmlElement("a:srgbClr")
                new.set("val", code)
                for how in list(el):
                    new.append(how)
                el.getparent().replace(el, new)

    def _paint_pages(self):
        for p in self.pages if self._swap else ():
            own = {x._element for x in p._own()} if not p.cover else {x._element for x in p.slide.shapes}
            for sh in p.slide.shapes:
                if sh._element not in own and not sh.is_placeholder:
                    self._paint(sh._element)
                    for x, _ in _things([sh]):
                        if getattr(x, "has_chart", False) and x.has_chart:
                            self._paint(x.chart._chartSpace)

    def _add(self, layout, title):
        lay = self._lays[layout]
        sl = self.prs.slides.add_slide(lay)
        if self._frames:
            own = lay._element.find(qn("p:clrMapOvr"))                  # a layout with a map of colours of its own hands it to its pages, as PowerPoint does
            if own is not None and own.find(qn("a:overrideClrMapping")) is not None:
                old = sl._element.find(qn("p:clrMapOvr"))
                if old is not None:
                    sl._element.replace(old, copy.deepcopy(own))
            keep = [] if layout == "Page" or lay is self._lays["Page"] else [ph.placeholder_format.idx for ph in _holds(lay)["words"][:1]]
            for ph in list(sl.placeholders):                            # an empty box for a picture or a date is of no use to anybody
                if ph.placeholder_format.idx and ph.placeholder_format.idx not in keep:
                    ph._element.getparent().remove(ph._element)
        sl.shapes.title.text_frame.text = _signed(_held(title))          # measured held, so written held: no "EGP" / "95m"
        return sl

    # ------------------------------------------------------------------------------------------------ the pages
    def cover(self, title, under="", layout="Cover", company="", date=""):
        """The first page: the title as the answer, a line under it, the company over it and the date at the foot."""
        title, under, company, date = map(self._said, (title, under, company, date))
        sl = self._add(layout, title)
        if self._frames:
            under = "\n".join(t for t in (under, ", ".join(t for t in (company, date) if t)) if t)
        if self._frames:
            return self._their_cover(sl, title, under, self._frames[layout], layout)
        for ph in list(sl.placeholders):
            if ph.placeholder_format.idx:
                if under:
                    ph.text_frame.text = _held(under)
                else:
                    ph._element.getparent().remove(ph._element)
        page = Page(self, sl, cover=True)
        for name, text, y in (("Company", company, 0.09 * H), ("Date", date, 0.91 * H - _high(HEAD))):
            if text:
                page._text(Box(EDGE + 0.3, y, W - 2 * EDGE - 1.2, _high(HEAD), self.rtl), [text], HEAD, self._on(DARK), name == "Company", name=name)
        n = _lines(title, COVER, W - 2 * EDGE - 1.2, True)
        if n > 2:
            page.fault("the title takes more than two lines")
        elif n == 2:
            self._even(sl.shapes.title, title, COVER, self._cover_box())
        return page

    def _their_cover(self, sl, title, under, frame, layout):
        """A cover on the company's own layout: the title in its place and size, smaller where that place is small."""
        (box, size, align, sides), rest = frame[:4], frame[4:]
        page, first = Page(self, sl, cover=True), size

        def fits(s, most):
            return _lines(title, s, box.w, True) <= most and _lines(title, s, box.w, True) * _high(s, True) <= box.h + 0.02
        size = next((s for most in (2, 3) for s in range(first, max(MIN, round(0.6 * first)) - 1, -1) if fits(s, most)), None)
        if size is None:
            page.fault("the title is too long for its place on this layout: shorten it")
            size = max(MIN, round(0.6 * first))
        if size != first:
            _type(sl.shapes.title, size)
        if _lines(title, size, box.w, True) == 2:
            self._even(sl.shapes.title, title, size, box, align == "ctr", sides)
        words = next((ph for ph in sl.placeholders if ph.placeholder_format.idx), None)
        if words is not None and not under:
            words._element.getparent().remove(words._element)
        elif words is not None:
            words.text_frame.text = _held(under)
            place, size = rest
            smaller = next((s for s in range(size, LABEL - 1, -1) if _lines(under, s, place.w) * _high(s) <= place.h + 0.02), LABEL)
            if smaller != size:
                _type(words, smaller)
        elif under:                                                                     # a layout with no place for a second line
            look = _Look(self._lays[layout])
            place = Box(box.x, box.y + box.h + 0.1, box.w, 2 * _high(MID), self.rtl)
            behind = look.behind(place) or self._paper
            color = self._told_apart(look, self.colors["soft"], behind) or self.colors["soft"]
            page._text(place, [under], MID, RGBColor.from_string(color), align=PP_ALIGN.CENTER if align == "ctr" else None)
        return page

    def _cover_box(self):
        """The place of a title of two lines. It ends where the line under it begins, however high the lines are."""
        high = max(1.5, 2 * _high(COVER, True))
        return Box(EDGE + 0.3, H * 0.31 + 1.5 - high, W - 2 * EDGE - 1.2, high)

    def _even(self, shape, title, size, box, middle=False, sides=(0.0, 0.0)):
        """Two lines of about the same length, not one long line and a stray word."""
        w = box.w
        while w > 0.6 * box.w and _lines(title, size, w - 0.1, True) == 2:
            w -= 0.1
        w = min(box.w, w + 0.02 * box.w)
        _place(shape, Box(box.x + ((box.w - w) / 2 if middle else box.w - w if self.rtl else 0) - sides[0], box.y, w + sum(sides), box.h))

    def section(self, title, under=""):
        """A page that opens a part of the deck. In a deck of ten pages and more, every page then says in which part the reader is."""
        page = self.cover(title, under, "Section")
        page.part = self._story_title(page).strip()
        return page

    def _listen(self, *more):
        """Which language the titles are in, for the comma and the point in the figures that the kit writes."""
        titles = " ".join([*(self._story_title(p) for p in self.pages), *more])
        _font["tongue"] = _kit_tongue(self, titles, titles, doubt="")

    def page(self, title, source="", notes=""):
        """A page with its message as the title. source: where the figures come from, small at the foot."""
        title, source, notes = self._said(title), self._said(source), self._said(notes)
        self._listen(title)
        sl = self._add("Page", title)
        for ph in sl.slide_layout.placeholders:
            if "SLIDE_NUMBER" in str(ph.placeholder_format.type):
                sl.shapes._spTree.append(copy.deepcopy(ph._element))
        if notes:
            sl.notes_slide.notes_text_frame.text = str(notes)
        page = Page(self, sl)
        page.lines, page.source = _lines(title, TITLE, self._top.w, True), str(source or "")
        if page.lines > 2:
            page.fault("the title takes more than two lines: shorten it")
        elif page.lines == 2:
            self._even(sl.shapes.title, title, TITLE, self._top, *((self._frames["Page"][2] == "ctr", self._frames["Page"][3]) if self._frames else ()))
        page.body = self._room(page.lines)
        if source:
            behind = _Look(self._lays["Page"]).behind(self._foot) if self._frames else None
            page._text(self._foot, [str(source)], SOURCE, color=self._reads(TC.ACCENT_6, RGBColor.from_string(behind) if behind else PAPER), name="Source", anchor=MSO_ANCHOR.MIDDLE)
            if _lines(source, SOURCE, self._foot.w) > 2:
                page.fault("the source line is too long: name the files or documents and the date, the rest belongs in the notes")
        return page

    def _room(self, lines):
        top = self._top.y + min(2, lines) * _high(TITLE, True) + 0.7 * GAP
        room = Box(self._area.x, top, self._area.w, self._area.h - top, self.rtl)
        clear = _clear(room, self._stand)
        return clear if clear.w * clear.h > 0.4 * room.w * room.h else room

    def profile(self, title, figures, about, reasons, chart=None, table=None, more=None, steps=(), source=""):
        """A company on one page: a teaser, a fact sheet, a tear sheet. figures: three or four, as for numbers(). about, reasons
        and more: (heading, first, second, ...), about as paragraphs, the others as points. chart: (title, names, series), or a
        list of two. table: rows, the header first. steps: dated, as for steps(). With paper="A4" it all stands on one sheet."""
        p = self.page(title, source)
        charts = [] if not chart else [chart] if isinstance(chart[0], str) else list(chart)
        lists = [x for x in (reasons, more) if x]
        beside = len(charts) == 1 and table
        rows = ["figures", "about"] + ["charts"] * bool(charts) + ["table"] * bool(table and not beside) + ["lists"] + ["steps"] * bool(steps)
        at = dict(zip(rows, p.body.rows(*[1] * len(rows))))
        p.numbers(at["figures"], *figures)
        p.text(at["about"], *about[1:], head=about[0])
        for b, (name, names, series) in zip(at["charts"].cols(1, 1) if len(charts) + bool(beside) > 1 else [at.get("charts")], charts):
            p.bars(b, names, series, title=name)
        if table:
            p.table(at["charts"].cols(1, 1)[1] if beside else at["table"], table)
        for b, x in zip(at["lists"].cols(*[1] * len(lists)), lists):
            p.bullets(b, *x[1:], head=x[0])
        if steps:
            p.steps(at["steps"], *steps)
        return p

    def save(self, path):
        """Lays out every page, writes the file and prints the faults page by page. Fix those in the script, then look at the
        pages. A figure with another value in a file is a question, not a fault: is it the same figure?
        All pages start at one height and use one size of type: when one of them needs the smaller size, all take it."""
        if self._theirs and (os.path.abspath(path) == self._theirs or os.path.exists(path) and os.path.exists(self._theirs) and os.path.samefile(path, self._theirs)):
            name = os.path.basename(self._theirs)
            raise ValueError(f'"{name}" is the file that was given as template=, and saving the deck there would replace it with all its slides: give save() another name, such as "{os.path.splitext(name)[0]} new deck.pptx"')
        pages = [p for p in self.pages if not p.cover]
        self._listen()
        for p in pages:
            p._number_marks()
        for x in [x for p in self.pages for x in p.tracker]:                         # of an earlier save
            x._element.getparent().remove(x._element)
        self._point()
        room = self._room(max((p.lines for p in pages), default=1))
        pages = [(p, p._slots()) for p in pages]
        small = any(not p._fits(0, room, slots) for p, slots in pages)
        for p, slots in pages:
            p._settle(2 if not p._fits(1, room, slots) else 1 if small else 0, room, slots)
        for frame in (s for p in self.pages for s, _ in _slide_shapes(p.slide.shapes) if getattr(s, "has_chart", False) and s.has_chart):
            for code in frame.chart._chartSpace.iter(qn("c:numFmt")):
                if code.get("formatCode") != "General":
                    code.set("formatCode", _in_tongue(code.get("formatCode")))
        self.notes = [n for n in self.notes if "d.figures()" not in n[1]]            # said at an earlier save: a page may be hidden since
        with _books_open():
            self._checked()
        self._track()                                        # after the checks: names on every page say nothing about any of them, and would be read on each
        self._paint_pages()
        about = self.prs.core_properties                  # File > Info said "Steve Canny, 2013", from the library's own blank file
        about.title = _plain(_unmarked(self.pages[0].slide.shapes.title.text_frame.text))[:250] if self.pages and self.pages[0].slide.shapes.title else ""
        about.author = about.last_modified_by = about.comments = about.keywords = ""
        about.created = about.modified = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
        for sl in self.prs.slides:
            _own_side(sl)
        self.prs.save(str(path))
        try:                                                 # what the script knows of its figures, for the check of the finished file
            self._hand_over(path)
        except Exception as e:
            print(f"The figures were not handed on ({type(e).__name__}: {str(e)[:120]}). The deck is saved.")
        print(f"{path}: {len(self.pages)} slides")
        two = [f for f in self._trace_told[0] if f in self.faults]          # two values, and nobody here knows whether they are meant to be one figure
        for n, what in sorted((f for f in self.faults if f not in two), key=lambda f: f[0]):
            print(f"slide {n}: {what}")
        for n, what in sorted(two, key=lambda f: f[0]):
            print(f"slide {n} {what}")
        if two:
            print(_same_figure(len(two), {x.by == "source" for x in self._trace.differs}))
        if not self.faults:
            print("Nothing overlaps, runs over or leaves the page. Now look at the drawn pages.")
        advice = self._advice()
        if advice:
            print("What a reader will notice. Change it once, together with the faults above, where it makes the page better:")
            for n, what in advice:
                print(f"slide {n}: {what}")
        if self.notes:                                       # a comparison can misread a right figure, so it never asks for a repair
            print("Figures to compare, no faults: a right figure stays as it is.")
            for n, what in sorted(self.notes, key=lambda f: f[0]):
                print(f"slide {n}: {what}")
        told = [what for _, what in self.notes]
        for line in self.__dict__.get("_traced_said") or ():
            if not any(line.startswith(f"{m} ") and any(str(m) in what for what in told) for m in self.material):          # a missing file is said once
                print(line)
        return self.faults

    def _point(self):
        """Writes the number of the page that proves each reason, and links it. A page that is not there, or is not one, is a fault, and no number is written."""
        self.faults = [f for f in self.faults if f not in self.__dict__.get("_pointed", ())]          # said at an earlier save
        self._pointed, at = [], {sl.slide_id: n for n, sl in enumerate(self.prs.slides, 1)}
        for p in self.pages:
            for k, to, write in p.pointers:
                hits = [q for q in self._pages_that_start(to, p) if q.slide.slide_id in at]
                write(*((at[hits[0].slide.slide_id], hits[0].slide) if len(hits) == 1 else (None, None)))
                if len(hits) != 1:
                    said = _plain(self._story_title(to) if isinstance(to, Page) else str(to)).strip()
                    self._pointed.append((p.n, f'reason {k + 1} points to "{said}", and ' + (
                        f"slides {' and '.join(str(at[q.slide.slide_id]) for q in hits[:4])} have a title that starts so: give more of the one you mean, and each page a title of its own"
                        if hits else "no other page has a title that starts so: give the first words of its title")))
        self.faults += self._pointed

    def _pages_that_start(self, words, page):
        """The pages that are meant by the first words of a title, however they are typed: the one with just this title, else those that begin
        with these words, else with these letters. A section only when no page does. words may be the page itself, made earlier."""
        others = [q for q in self.pages if q is not page and q.slide._element.get("show") not in ("0", "false")]
        if isinstance(words, Page):
            return [q for q in others if q is words]

        def key(text):
            return re.sub(r"[‘’ʼ]", "'", re.sub(r"[“”„«»]", '"', self._story_key(text))).rstrip(" .…")
        want = key(str(words))
        for pages in ([q for q in others if not q.cover], [q for q in others if q.part]):
            titles = [(q, key(self._story_title(q))) for q in pages]
            for fits in (lambda t: t == want, lambda t: t.startswith(want) and not t[len(want)].isalnum(), lambda t: t.startswith(want)):
                hits = [q for q, t in titles if want and fits(t)]
                if hits:
                    return hits
        return []

    def _track(self):
        """In a deck of ten pages and more with sections, their names over each title, this one in the accent and each linked to where it begins.
        One line: names too long for it end at their first comma or colon, and when that is not enough only this section is named, "3 of 8, Pricing"."""
        at = {sl.slide_id: n for n, sl in enumerate(self.prs.slides, 1)}
        for p in self.pages:
            p.tracker = []
        pages = sorted((p for p in self.pages if p.slide.slide_id in at and p.slide._element.get("show") not in ("0", "false")), key=lambda p: at[p.slide.slide_id])
        parts = [p for p in pages if p.part]
        above = self._top.y - 0.28 * max(1.0, SOURCE / _SCREEN["SOURCE"])            # 0.17 on a screen
        if len(parts) < 2 or sum(not p.cover for p in pages) < 10 or above < 0.05:
            return

        def wide(name):
            return _wide(name, SOURCE, True) + 0.16                                 # in bold, so that a name stands at one place on every page, and half of the air after it

        def fits(names):
            return sum(map(wide, names)) + 0.12 * (len(names) - 1) <= self._top.w
        full = [" ".join(_plain(p.part).split()) for p in parts]
        cut = [re.split(r"\s*[,:;،؛](?:\s|$)", name)[0] or name for name in full]
        names = full if fits(full) else cut if fits(cut) and len(set(cut)) == len(set(full)) else None
        of = {"fr": "sur", "de": "von", "es": "de", "ar": "من"}.get(_kit_tongue(self, full[0], " ".join(full)), "of")
        now = None
        for p in pages:
            now = parts.index(p) if p.part else now
            if p.cover or names is None and now is None:
                continue
            if names:
                said = list(zip(names, parts, range(len(parts))))
            else:
                place = f"{now + 1} {of} {len(parts)}"
                comma = "،" if of == "من" else ","
                said = [(next((t for t in (f"{place}{comma} {full[now]}", f"{place}{comma} {cut[now]}") if fits([t])), place), parts[now], now)]
            x, boxes = 0.0, []
            for name, _, _ in said:
                boxes.append(Box(self._top.x + (self._top.w - x - wide(name) if self.rtl else x), above, wide(name), _high(SOURCE), self.rtl))
                x += wide(name) + 0.12
            strip = Box(min(b.x for b in boxes), above, x - 0.12, _high(SOURCE))
            if any(b.w * b.h < 0.5 * W * H and min(b.x + b.w, strip.x + strip.w) > max(b.x, strip.x) and min(b.y + b.h, strip.y + strip.h) > max(b.y, strip.y)
                   for b in [*self._stand, *(b for _, b in _things(p._own()))]):
                continue                                                            # a logo or a band of the script's own stands there
            for (name, to, k), b in zip(said, boxes):
                sh = p._text(b, [name], SOURCE, self._reads(MAIN if k == now else TC.ACCENT_6), k == now, name="Tracker")
                sh.click_action.target_slide = to.slide
                p.tracker.append(sh)

    def _checked(self):
        """A check that breaks is told, it never stops the deck from being saved."""
        try:
            self._check_trace()
        except Exception as e:
            print(f"The figures were not checked against their sources ({type(e).__name__}: {str(e)[:120]}). Compare them yourself.")
        try:
            self._check_figures()
        except Exception as e:
            print(f"The figures were not checked ({type(e).__name__}: {str(e)[:120]}). Compare them yourself.")
        try:
            self._check_material()
        except Exception as e:
            print(f"The material was not checked ({type(e).__name__}: {str(e)[:120]}). Compare the figures yourself.")
        try:
            self._check_limits()
        except Exception as e:
            print(f"The limits were not checked ({type(e).__name__}: {str(e)[:120]}). Compare the choices yourself.")

    def _check_trace(self):
        """Holds every figure on the slides against the files, sums and words it can come from. One that has another value there is named with both
        values and the place, and the writer is asked whether the two are the same figure. One that is not traced is no fault: it is counted, and named in one block."""
        old, self._trace_told, self._traced_said, self._trace = self.__dict__.get("_trace_told") or ((), ()), ((), ()), [], None
        self.faults, self.notes = [f for f in self.faults if f not in old[0]], [n for n in self.notes if n not in old[1]]
        sources = [_Source(m, m) for m in dict.fromkeys(self.material)]
        chat = self.__dict__.get("_given_text") or ""
        sources += [_Source("the chat", text=chat, accuse=False, kind="chat")] * bool(chat.strip())
        got = _trace(self.prs, sources, self._claims())
        open_bridge = {n for n, what in self.faults if what.startswith("the bridge does not add up")}          # its own script heard it from bridge()
        faults = list(dict.fromkeys((x.item.slide, _wrong_said(x)) for x in got.wrong if not (x.by == "sum" and "/bridge" in x.item.group and x.item.slide in open_bridge)))
        notes = list(dict.fromkeys((x.item.slide, _differ_said(x)) for x in got.traced if x.others))
        self.faults, self.notes = self.faults + faults, self.notes + notes
        self._trace, self._trace_told, self._traced_said = got, (faults, notes), _count_said(got, bool(sources), {p.n: " ".join(self._story_title(p).split()) for p in self.pages})

    def _traced_to_a_source(self):
        """{(slide, figure as shown)} that the check of the figures found in a source, so that no other remark asks where it is from."""
        got = self.__dict__.get("_trace")
        return {(t.item.slide, t.item.shown) for t in got.traced if t.by in ("source", "chat")} if got else set()

    def _check_figures(self):
        """Every amount in slide text (cover and section pages too, not source, slide number or notes) must stand in
        d.figures() or in a chart or table on the same slide."""
        table_refs = [r for _, val in self._given for t in _readings(val) for r in _extract_refs(t, from_visual=False)]
        counted = {w for item in self._given for w in _COUNTED_WORD.findall(" ".join(item).lower())}
        open_ones = []
        for p in self.pages:                                 # "phase 5 300 people" and "1 234 EUR": the reading that fits counts
            if p.slide._element.get("show") in ("0", "false"):
                continue
            lines = [[_extract_amounts(t, counted) for t in _readings(line)] for line in "\n".join(_slide_texts(p)).split("\n")]
            pool = table_refs + _slide_refs(p) if any(map(any, lines)) else []
            open_ones.append((p, [x for ways in lines for x in min(([a[0] for a in amts if not _matches_any(a, pool)] for amts in ways), key=len)]))
        if not self._figures_called:
            holding = [p for p, amts in open_ones if amts]
            if len(holding) >= 3:                            # one or two pages need no table
                self.notes.append((holding[0].n, "put the deck's figures into d.figures() once and write them from there, so the same number cannot drift across slides"))
            return
        known = self._traced_to_a_source()
        for p, amts in open_ones:
            bad = [a for a in dict.fromkeys(amts) if (p.n, a.strip()) not in known]
            if bad:
                self.notes.append((p.n, f"{', '.join(bad[:5])} {'is' if len(bad) == 1 else 'are'} not in d.figures() nor in a chart or table on the slide"))

    def _check_material(self):
        """A figure comes from the material, has a sum, or is called an assumption. Notes only: a missed point is better than a wrong remark."""
        bad_sum = "could not work out the sum for"
        keep = ("its sum gives", "not found in", "so no figure is called unknown", bad_sum)
        self.notes = [n for n in self.notes if not any(k in n[1] for k in keep)]
        at, hows, last, unreadable = max(1, len(self.pages)), self.__dict__.get("_fig_how") or {}, {}, {}
        for key, text in self._given:
            last[key] = text
        for key, text in last.items():
            how = hows.get(key)
            if how and _looks_sum(how):
                got = _safe_sum(how)
                if got is None:
                    unreadable[key] = how
                elif _sum_differs(text, got):
                    said = f"its sum gives {_sum_said(text, got)} ({how})"
                    note = (at, f'the figure "{key}" says {text}, {said}')
                    self.notes += [note] * (note not in self.notes and not any(said in what for _, what in self.faults))          # on a slide it is a fault, with its place
                elif (right := _rounds_to(text, got)) and str(text).strip() not in {shown for _, shown in self._traced_to_a_source()}:          # a source that says so rounded it from more than the sum has
                    self.notes.append((at, f'the figure "{key}" says {text}, and {keep[0]} {_sum_said(_with_points(text)[0], got)} ({how}), which is {right} when rounded. Rounded that way on purpose, it is right'))
                elif edge := _on_the_edge(text, how, self._figs.values()):
                    fig, exact, got = edge
                    self.notes.append((at, f'the figure "{key}" says {text}, and {keep[0]} {_sum_said(text, got)} with "{fig.name}" before it was rounded ({exact:.10g}): name the figure in the sum, not its number'))
        if unreadable:
            names = ", ".join(f'"{key}" ("{how}")' for key, how in list(unreadable.items())[:5])
            self.notes.append((at, f'{bad_sum} {names}. Write the sum like "25 + 15".'))
        if not self.__dict__.get("_given_called"):
            return
        blob, bad = _read_given(self.material, self.__dict__.get("_given_text") or "")
        self._blob = blob                                       # read once at each save()
        if bad:
            self.notes += [(at, line) for line in bad]
            return
        ask = [(k, t) for k, t in last.items() if (not hows.get(k) or k in unreadable) and _looked_up(t)]
        nums = _blob_nums(blob) if ask else []                  # once: a sheet can hold a hundred thousand figures
        known = {shown for _, shown in self._traced_to_a_source()}
        lost = [(k, t) for k, t in ask if not _found_in(t, nums) and str(t).strip() not in known]
        if lost:
            names = ", ".join(f'"{k}" ({t})' for k, t in lost[:5])
            where = ", ".join(self.material) or "the text you gave"
            eg = lost[0][1]
            self.notes.append((at, f'not found in {where}: {names}. Take it from there, give its sum as ("{eg}", "25 + 15"), or write ("{eg}", "assumed") and say so on the page. When the person wrote it in the chat, quote the line: d.given(.., text=".."). A figure nobody gave is written "not given", never made up.'))

    def _check_limits(self):
        """A known breach without a reason is a fault. Missing figures and reasons to put on a page are remarks."""
        for current, previous in zip((self.notes, self.faults), self.__dict__.get("_limit_messages", ((), ()))):
            current[:] = [item for item in current if item not in previous]
        notes, faults = [], []
        self._limit_messages = notes, faults
        at = max(1, len(self.pages))

        def say(what, fault=False):
            current, tracked = (self.faults, faults) if fault else (self.notes, notes)
            item = (at, what.encode("utf-8", "backslashreplace").decode("utf-8"))
            if item not in current:
                current.append(item)
                tracked.append(item)

        choices = {}
        for name in self.hues:
            name = name.strip()
            choices.setdefault(name.casefold(), name)
        entries = self.__dict__.get("_limits")
        if entries is None:
            if len(choices) >= 2:
                say("Use d.limits() to give the limits the material sets. Use d.limits([]) if nothing limits the choice.")
            return
        if not entries:
            return
        if not choices:
            say("Name the choices in d.options() so d.limits() can check them. Put the advised choice first.")
            return

        advised = next(iter(choices))
        breaches, broken, unknown = [], set(), set()
        for what, direction, raw_bound, raw_values, reason in entries:
            bound = _limit_number(raw_bound)
            if bound is None:
                say(f'Cannot work out the limit for "{what}" in d.limits().')
                unknown.update(choices)
            values = {}
            for choice, raw_value in raw_values.items():
                key = choice.strip().casefold() if isinstance(choice, str) else None
                if key in choices:
                    value = _limit_number(raw_value)
                    values[key] = value if values.get(key, value) == value else None
            for key, name in choices.items():
                value = values.get(key)
                if value is None:
                    said, how = ("Cannot work out the value", " Write plain numbers, such as -1250 or 1.25.") if key in values else ("Give a value", "")
                    say(f'{said} for "{name}" under "{what}" in d.limits().{how}')
                    unknown.add(key)
                elif bound is not None and _breaks_limit(value, direction, bound):
                    broken.add(key)
                    if key == advised:
                        breaches.append((what, direction, bound, value, reason))

        keepers = [f'"{name}"' for key, name in choices.items() if key not in broken and key not in unknown]
        if keepers:
            keeps = "keeps" if len(keepers) == 1 else "keep"
            advise = "it" if len(keepers) == 1 else "one of them"
            next_step = f'{", ".join(keepers)} {keeps} every limit. Advise {advise}, or give the reason'
        elif unknown - broken:
            next_step = "More figures are needed to tell which choices keep every limit. Give the reason"
        else:
            next_step = "None of the choices keeps every limit. Give the reason"
        page_words = None
        for what, direction, bound, value, reason in breaches:
            breach = f'the advised choice "{choices[advised]}" breaks a limit. {what} is {_limit_said(value)}, {direction} {_limit_said(bound)}.'
            if not _limit_words(reason or ""):
                say(f"{breach} {next_step} as a fifth entry and say it on a page.", fault=True)
                continue
            if page_words is None:
                page_words = [_limit_page_words(p) for p in self.pages if p.slide._element.get("show") not in ("0", "false")]
            words = _limit_words(reason)
            longer = {word for word in words if len(word) >= 4}
            told = any(len(longer & page) * 2 > len(longer) if longer else words <= page for page in page_words)
            if words and not told:
                say(f'{breach} Put the reason "{reason}" on a page.')


_SUM_HOW = re.compile(r"^=?\s*[0-9\s+\-*/().]+$")
_TEXT_FILE = {".md", ".markdown", ".txt", ".text", ".csv", ".tsv", ".json", ".html", ".htm", ".xhtml"}
_FILE_CAP, _FILE_MAX = 20, 5_000_000


def _looks_sum(how):
    """A sum is written with room around its signs, with a *, or after an =. A date, a telephone or 1940-1610 is none for sure."""
    s = str(how).strip()
    return len(s) <= 200 and bool(_SUM_HOW.fullmatch(s) and re.search(r"\d", s) and re.search(r"^=|\*|\s[-+/]{1,2}(?:\s|$)", s))


_ROOTS = decimal.Context(prec=60, Emax=400, Emin=-400,                                # 40 digits stay: a root taken and undone leaves nothing over
                         traps=[decimal.InvalidOperation, decimal.DivisionByZero, decimal.Overflow])


def _safe_sum(how):
    """The value of a sum of plain numbers, or None when it is not one. Never eval."""
    s = str(how).strip()
    s = s[1:].strip() if s.startswith("=") else s
    if not s or len(s) > 200:
        return None

    def walk(n):
        if isinstance(n, ast.Expression):
            return walk(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return Fraction(repr(n.value)) if math.isfinite(n.value) else None          # exact: 20000000.01 - 20000000 is 0.01
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.UAdd, ast.USub)):
            v = walk(n.operand)
            return None if v is None else (v if isinstance(n.op, ast.UAdd) else -v)
        if isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow)):
            a, b = walk(n.left), walk(n.right)
            if isinstance(n.op, ast.Pow) and a is not None and b is not None:
                if b.denominator == 1 and abs(b) <= 100 and max(a.numerator.bit_length(), a.denominator.bit_length()) <= 200:
                    return a ** int(b)
                with decimal.localcontext(_ROOTS):               # too large raises, and so does the root of a negative number
                    fine = (decimal.Decimal(a.numerator) / a.denominator) ** (decimal.Decimal(b.numerator) / b.denominator)
                    return Fraction(fine.quantize(decimal.Decimal(1).scaleb(fine.adjusted() - 40)))
            if a is None or b is None or (isinstance(n.op, ast.Div) and b == 0):
                return None
            if isinstance(n.op, (ast.Add, ast.Sub)):
                total = a + b if isinstance(n.op, ast.Add) else a - b
                return total if abs(total) * 10 ** 20 > max(abs(a), abs(b)) else Fraction(0)     # what a root leaves over is nothing
            return a * b if isinstance(n.op, ast.Mult) else a / b
        return None
    try:
        value = walk(ast.parse(s, mode="eval"))
        return None if value is None or not math.isfinite(float(value)) else float(value)
    except (SyntaxError, TypeError, ValueError, ArithmeticError, RecursionError):
        return None


_ONE_POINT_THREE = re.compile(r"(?<![\d.,])[1-9]\d{0,2}\.\d{3}(?![\d.,])")         # 1.250 is 1250 to one reader and 1.25 to another


_ALL_IN_BRACKETS = re.compile(r"\s*\([\d.,\s]+\)\s*")                                 # (1250) is a loss in accounts and 1250 in a sum
_TIGHT = re.compile(r"\d[-/]\d")                                                      # 2026-11-30 is a day, and 1985 when taken for a sum


def _limit_number(value):
    try:
        if isinstance(value, str):
            unclear = _TIGHT.search(value) or _ONE_POINT_THREE.search(value) or _ALL_IN_BRACKETS.fullmatch(value)
            value = None if unclear else _safe_sum(value)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
            return value
    except (OverflowError, ValueError):
        pass
    return None


def _breaks_limit(value, direction, bound):
    """A hair over the limit may be what a script loses in a sum: a breach is more than a billionth."""
    outside = value > bound if direction == "at most" else value < bound
    return outside and abs(value - bound) > 1e-6 + 1e-9 * max(abs(value), abs(bound))


def _limit_said(value):
    return f"{float(f'{value:.12g}') if isinstance(value, float) and not value.is_integer() else value:,}".removesuffix(".0")


def _limit_words(text):
    return set(re.findall(r"[^\W\d_]+", text.casefold()))


def _limit_page_words(page):
    texts = _slide_texts(page)
    texts += [cell.text for shape in page.slide.shapes if shape.has_table for cell in shape.table.iter_cells() if not cell.is_spanned]
    return _limit_words(" ".join(texts))


_ARABIC_FIGURE, _COMMA_TURNED = str.maketrans("٠١٢٣٤٥٦٧٨٩٫٬٪", "0123456789.,%"), str.maketrans(".,", ",.")
_IN_ARABIC = str.maketrans("0123456789.,%", "٠١٢٣٤٥٦٧٨٩٫٬٪")
_COMMA_FIGURE = re.compile(r"(?<![\d.,])(?:\d{1,3}(?:\.\d{3})+,\d{1,2}|\d{1,12},\d{1,2})(?![\d.,]*\d)")          # 2,1 and 1.234,5; 1,250 reads two ways and stays as it is


def _with_points(text):
    """(a figure with Latin digits and a decimal point, what writes another one as this one is written): 2,1x and ٢٫١ are 2.1."""
    was = str(text)
    s = was.translate(_ARABIC_FIGURE)
    comma = _COMMA_FIGURE.search(s)
    s = s.translate(_COMMA_TURNED) if comma else s
    return s, lambda new: (new.translate(_COMMA_TURNED) if comma else new).translate(_IN_ARABIC if re.search("[٠-٩]", was) else {})


def _plain_figure(text):
    """(number, what one step of its last digit is worth, is_pct) of a figure in a form that reads one way only: EUR 8.9m, 1,250, 12.5% or 9.4x.
    None for any other: a remark about a figure that was misread costs more than a wrong figure that is missed."""
    m = _PLAIN.fullmatch(str(text).strip())
    if not m:
        return None
    whole, _, behind = m["num"].replace(",", "").partition(".")
    step = 10.0 ** -len(behind) if behind else 10.0 ** (len(whole) - len(whole.rstrip("0") or "0"))          # 1,200 may be 1,180 rounded
    return float(m["num"].replace(",", "")), step, m["unit"] == "%"


def _sum_differs(text, got):
    """True when a plain figure cannot be its sum: not in thousands, millions, cents or percent either, and not rounded up or down."""
    shown = _plain_figure(text)
    if not shown:
        return False
    number, step, _ = shown
    return not any(abs(abs(got) * 1000.0 ** k * h - number) <= step * (1 + 1e-9) for k in range(-4, 5) for h in (1.0, 100.0, 0.01))


def _rounds_to(text, got):
    """What this sum gives when it is rounded as the figure is, where that is another one: 2.0497 is 2.0x and no 2.1x. None when the figure is
    right, and when it lies a whole step away, as the sum of parts that were each rounded does."""
    text, back = _with_points(text)
    number, step, _ = _plain_figure(text) or (0.0, 1.0, False)
    near = min((abs(got) * 1000.0 ** k * h for k in range(-4, 5) for h in (1.0, 100.0, 0.01)), key=lambda v: abs(v - number))
    if not number or not step / 2 * (1 + 1e-9) < abs(near - number) < step * (1 - 1e-9):
        return None
    found = re.search(r"\d[\d,]*(?:\.(\d+))?", text)
    right = f"{math.floor(near / step + 0.5) * step:{',' if ',' in found[0] else ''}.{len(found[1] or '')}f}"
    return text[:found.start()] + back(right) + back(text[found.end():])


def _exact(fig):
    """The number behind a figure before it was rounded for the page: that of its cell, or what its sum gives."""
    got = _safe_sum(fig.origin) if fig.origin and not fig.cell and _looks_sum(fig.origin) else None
    near = [abs(got) * 1000.0 ** k * h for k in range(-4, 5) for h in (1.0, 100.0, 0.01)] if got and fig.number else []
    shown = _plain_figure(fig)
    best = min(near, key=lambda v: abs(v - abs(fig.number)), default=None)
    return fig.number if best is None or not shown or abs(best - shown[0]) > shown[1] else math.copysign(best, fig.number)


def _on_the_edge(text, how, figures):
    """(the figure, what it is before it was rounded, what the sum gives with it) when a number typed in this sum is a rounded figure of the
    deck, and the answer is another one with the figure as it is: 310 / 151.2 is 2.1x, and 310 / 151.239 is 2.0x."""
    shown = _plain_figure(text)
    if not shown:
        return None
    fits = lambda got: any(abs(abs(got) * 1000.0 ** k * h - shown[0]) <= shown[1] / 2 * (1 + 1e-9) for k in range(-4, 5) for h in (1.0, 100.0, 0.01))
    if (got := _safe_sum(how)) is None or not fits(got):
        return None
    for m in re.finditer(r"\d+(?:\.\d+)?", how):
        places = len(m[0].partition(".")[2])
        for fig in figures:
            if fig.number is None or fig == text:
                continue
            exact = abs(_exact(fig))
            if exact != float(m[0]) and places <= 6 and math.floor(exact * 10 ** places + 0.5) == round(float(m[0]) * 10 ** places) and float(m[0]) > 9:
                got = _safe_sum(f"{how[:m.start()]}{exact:.12g}{how[m.end():]}")
                if got is not None and not fits(got):
                    return fig, exact, got
    return None


def _sum_said(text, got):
    """What a sum gives, written like the figure it was given for."""
    number, _, percent = _plain_figure(text)
    value = min((got, got * 100.0), key=lambda v: abs(abs(v) - number)) if percent else got
    return f'{value:,.{4 if percent else 10}g}{"%" * percent}'


def _looked_up(text):
    """A figure with an amount: years, quarters, dates and words without a number are left alone."""
    s = str(text).strip()
    if re.fullmatch(r"(?:19|20)\d{2}", s):
        return False
    masked = _mask_non_amounts(s)
    return any(_extract_refs(t) for t in _readings(masked))


_READS_ONE_WAY = re.compile(r"(?:[A-Za-z_]+\d*|\d+(?:\.\d+)?|[-:;()\"])?(?:[ \t]+(?:[A-Za-z_]+\d*|\d+(?:\.\d+)?|[-:;()\"])?)*")
_MAY_BELONG = re.compile(r"\d(?:\.|[ \t]+)\d{3}(?!\d)|\d[ \t]+[A-Za-z]")               # 1 234, 70.621 and 5 lakh


class _Nums(list):
    """The numbers of the material, in order. rates: those that stand as per cent, plain: the others."""
    rates = plain = ()


_NO_RATE = re.compile(r"(?<![\d.])\d+(?:\.\d+)?(?![\d.]*\d|\s*(?:%|٪|per ?cent\b))")


def _blob_nums(blob):
    """Every number of the material without its sign, each once and in order, so that one is found without a walk over all."""
    out, rates, odd = set(), set(), []
    for line in str(blob).split("\n"):                       # most rows of a large sheet hold plain numbers, which read one way only
        if _MAY_BELONG.search(line) or not _READS_ONE_WAY.fullmatch(line):
            odd.append(line)
        else:
            out |= {float(x) for x in re.findall(r"\d+(?:\.\d+)?", line)}
    plain, blob = set(out), "\n".join(odd)
    for t in dict.fromkeys([blob, _clean_scan(blob), *_readings(blob)]):
        for val, mant, mult, is_pct, *_ in _extract_refs(t):
            out |= {abs(val), abs(mant), *([abs(mant) / 100] if is_pct else [])}
            (rates if is_pct else plain).update((abs(val), abs(mant)))
        t = _clean_scan(t)
        out |= {float(x) for x in re.findall(r"\d+(?:\.\d+)?", t)}
        plain |= {float(x) for x in _NO_RATE.findall(t)}
    apart = {float(re.sub(r"\s", "", x)) for x in re.findall(r"(?<!\d)\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?!\d)", str(blob))}       # "volume,1 230 tonnes"
    nums = _Nums(sorted(out | apart))
    nums.rates, nums.plain = sorted(rates), sorted(plain | apart)
    return nums


def _found_in(text, nums):
    """Same digits at the precision shown, whatever the sign or the thousands. 12% stands as 12%, 12 or 0.12, and never as 1,200, and
    EUR 0.4m is not found in 41%. nums: from _blob_nums()."""
    shown = _plain_figure(text)
    if not shown:
        return True
    signed, step, is_pct = shown
    half = 0.5000001 * min(step, 1.0)
    scales = [(nums.plain, by) for by in (1.0, 1e3, 1e6, 1e9, 1e-3, 1e-6, 1e-9)]
    for held, by in [(nums.rates, 1.0), (nums.plain, 1.0), (nums.plain, 100.0)] if is_pct else scales + [(nums, 1.0)] * bool(re.fullmatch(r"[-+\d.,\s]+", str(text))):
        i = bisect.bisect_left(held, (abs(signed) - half) / by)
        if i < len(held) and held[i] <= (abs(signed) + half) / by:
            return True
    return False


def _cell_text(value, kind, date, base):
    """A cell of a workbook as text, as Python writes it: 7.6200000000000001 is 7.62, a day is 2026-03-31 00:00:00."""
    if kind == "b":
        return str(value == "1")
    if kind != "n":
        return value
    try:
        v = float(value)
        if date:
            return str(dt.datetime.combine(base, dt.time()) + dt.timedelta(seconds=round(v * 86400)))
        return str(v) if re.search(r"[.eE]", value) else str(int(value))
    except (ValueError, OverflowError):
        return value


def _read_one(path):
    """(text or None, reason the file cannot be checked in full)."""
    from pathlib import Path
    try:
        p = Path(path)
        if not p.is_file():
            return None, ""
        if p.stat().st_size > _FILE_MAX:
            return None, "large"
        suf = p.suffix.lower()
        if suf in _TEXT_FILE or suf == "":
            with p.open(encoding="utf-8", errors="replace") as f:
                text = f.read(_FILE_MAX + 1)
        elif suf == ".eml":
            text = _mail(p)[0]
        elif suf in (".xlsx", ".xlsm", ".xltx", ".xltm"):
            (z, sheets, strings, styles, base), over = _book_of(p)
            forms, lines, size, left, missing = [_format(c) for c in styles], [], 0, 1_500_000, False
            with over:
                for _, part, *_ in sheets:
                    width, last = 1, 0
                    for no, row in _sheet_rows(z, part, strings):
                        width = max(width, row[-1][0] + 1 if row else 0)
                        if no * width > left:                    # the area reached by actual rows, whatever the sheet claims
                            return None, "large"
                        cells = [""] * (row[-1][0] + 1 if row else 0)
                        for col, t, value, style, formula in row:
                            missing = missing or formula and t != "str" and not value       # an empty text is a stored result
                            if value:
                                cells[col] = _cell_text(value, t, forms[style].date if style < len(forms) else "", base)
                        size += no - last - 1 + bool(lines) + max(0, len(cells) - 1) + sum(map(len, cells))
                        if size > _FILE_MAX:
                            return None, "large"
                        lines += [""] * (no - last - 1) + [" ".join(cells)]
                        last = no
                    left -= last * width
            text = "\n".join(lines)
            if missing:
                return text, "formulas"
        elif suf in (".docx", ".docm"):
            from docx import Document
            doc = Document(str(p))
            bits = [para.text for para in doc.paragraphs]
            bits += [c.text for t in doc.tables for row in t.rows for c in row.cells]
            text = "\n".join(bits)
        elif suf in (".pptx", ".pptm"):
            from pptx import Presentation
            bits = []
            for sl in Presentation(str(p)).slides:
                for sh in sl.shapes:
                    if getattr(sh, "has_text_frame", False) and sh.has_text_frame:
                        bits.append(sh.text_frame.text or "")
                    if getattr(sh, "has_table", False) and sh.has_table:
                        bits += [c.text for row in sh.table.rows for c in row.cells]
            text = "\n".join(bits)
        elif suf == ".pdf":
            import pypdfium2 as pdfium
            doc = pdfium.PdfDocument(str(p))
            try:
                text = "\n".join((pg.get_textpage().get_text_range() or "") for pg in doc)
            finally:
                doc.close()
        else:
            return None, ""
        return (None, "large") if len(text) > _FILE_MAX else (text, "")
    except Exception:
        return None, ""


def _read_given(files, extra=""):
    """(all the material as one text, lines about files that could not be read)."""
    bits, bad, size, over = [], [], 0, ""
    bad += [f"only the first {_FILE_CAP} files are read, so no figure is called unknown"] * (len(files) > _FILE_CAP)
    for name in list(files)[:_FILE_CAP]:
        if size == _FILE_MAX:
            over = "the files hold"
            break
        got, reason = _read_one(name)
        new_size = size + len(got or "") + bool(bits)
        if reason == "large" or new_size > _FILE_MAX:
            over = "the files hold"
            break
        if reason == "formulas":
            bad.append(f"{name} holds formulas without stored results, so no figure is called unknown")
        elif not (got or "").strip():                           # a scan without text can hold figures too
            bad.append(f"{name} is missing or cannot be read, so no figure is called unknown")
            continue
        if got:
            bits.append(got)
            size = new_size
    if extra:
        if size + len(extra) + bool(bits) > _FILE_MAX:
            over = over or ("the material holds" if bits else "the text you gave holds")
        else:
            bits.append(extra)
    if over:
        bad.append(f"{over} more than can be looked through, so no figure is called unknown")
    return "\n".join(bits), bad


_AMOUNT = re.compile(r"\d\s?%|[$€£¥]\s?\d|\b(?:EUR|USD|GBP|EGP|AED|SAR|OMR|KWD|QAR|CHF)\s?\d")      # IPv6 and ISO 27001 are names


class _Name(str):
    """A name that stays as it was given, also when it is a word a table would say more plainly."""


class Part:
    """One thing on a page. slot: the box the script gave it, a wish for where and how big. high(step): the height it needs
    at that step of the type sizes. put(step, y, h): sets its sizes, moves it and returns the height it took. most: how
    high it may get. flex: a chart, which takes the room left over before anything else does."""

    def __init__(self, what, slot, shapes, high, put, most=None, flex=False):
        self.what, self.slot, self.shapes, self.high, self.put, self.most, self.flex = what, slot, shapes, high, put, most or high, flex
        self.y, self.h = slot.y, slot.h if flex else high(0)
        self.table = self.sum = self.pane = False            # sum: headline figures with "=" between them; pane: the points of a panel
        self.key = ()                                        # of a chart: the names of its bars with their colours, where they stand over it in place of a legend
        self.again, self.linked = None, False                # linked: a panel whose points explain the exhibit beside it

    def table_args(self, table_step):
        return (table_step,) if self.table and table_step is not None else ()

    def stay(self, step, slots):
        """Drawn where the script put it, with no air between its lines, and a chart no further than to what stands below."""
        self.y, self.h = self.slot.y, self.put(step, self.slot.y, _free(self, slots) if self.flex else self.high(step))

    def drawn(self):
        """Where the script meant it to stand, by the size of type its boxes are thought in."""
        return Box(self.slot.x, self.slot.y, self.slot.w, self.slot.h if self.flex else min(self.slot.h, self.high(ASKED)))


def _free(p, slots):
    """The height p may need where it stays where the script put it: its box, or down to the next thing when that begins inside
    the box. Text that reaches the next thing also in the smallest type grows no further than at the size its box is thought in, a
    chart too low for that keeps its box. slots: where everything on the page stands."""
    s = p.slot
    under = [q.y - s.y for q in slots if q is not s and q.y > s.y + 0.03 and min(s.x + s.w, q.x + q.w) - max(s.x, q.x) > 0.03]
    if p.flex:
        return min([s.h, *(u for u in under if min(s.h, 1.5) <= u)])
    if not under:
        return s.h
    least, asked = p.high(2), p.high(ASKED)                     # once: a table with a dot in every cell has a hundred things below it
    return min([s.h, *(u if least <= u + 0.04 else max(u, asked) for u in under)])


def _things(shapes, zx=1 / 914400, zy=1 / 914400, dx=0.0, dy=0.0):
    """Every shape with its box on the page. A group stands for its members: its outline also covers what is empty between them."""
    for x in shapes:
        if x.top is None:
            continue
        grp = x._element.find(qn("p:grpSpPr") + "/" + qn("a:xfrm"))
        if grp is None or x.rotation:                           # one turned by hand stays one block
            yield x, Box(x.left * zx + dx, x.top * zy + dy, x.width * zx, x.height * zy)
        elif grp.find(qn("a:chExt")) is not None:
            off, ext = grp.find(qn("a:chOff")), grp.find(qn("a:chExt"))
            kx, ky = zx * x.width / (int(ext.get("cx")) or 1), zy * x.height / (int(ext.get("cy")) or 1)
            yield from _things(x.shapes, kx, ky, x.left * zx + dx - int(off.get("x")) * kx, x.top * zy + dy - int(off.get("y")) * ky)


class Tree:
    """The parts of a page as the reader sees them: one under the other, or side by side, each again made of parts."""

    def __init__(self, parts):
        self.parts, self.kids, self.way = parts, [], "one" if len(parts) == 1 else "clash"
        for box in (lambda p: p.slot, lambda p: p.drawn()):
            for way, at, size in (("stack", "y", "h"), ("side", "x", "w")):
                groups = []
                for p in sorted(parts, key=lambda q: getattr(box(q), at)):
                    lo = getattr(box(p), at)
                    hi = lo + getattr(box(p), size)
                    if groups and lo < groups[-1][0] - 0.03:
                        groups[-1] = (max(groups[-1][0], hi), [*groups[-1][1], p])
                    else:
                        groups.append((hi, [p]))
                if len(groups) > 1:
                    self.way, self.kids = way, [Tree(g) for _, g in groups]
                    return

    def _sum(self, each):
        return sum(each) + GAP * (len(each) - 1) if self.way == "stack" else max(each)

    def _reach(self):
        return max(p.slot.y + p.drawn().h for p in self.parts) - min(p.slot.y for p in self.parts)

    def high(self, step, table_step=None):
        if self.way == "clash":
            return self._reach() if table_step is None else math.inf       # overlapping parts stay where the script put them
        if self.way == "one":
            p = self.parts[0]
            return p.high(step, *p.table_args(table_step))
        return self._sum([k.high(step, table_step) for k in self.kids])

    def most(self, step, table_step=None):
        if self.way == "clash":
            return self._reach()
        if self.way == "one":
            p = self.parts[0]
            return max(self.high(step, table_step), p.most(step, *p.table_args(table_step)))
        if self.way == "side":
            return max(k.most(step, table_step) for k in self.kids)
        return self._sum([k.most(step, table_step) for k in self.kids])

    def flex(self):
        return any(p.flex for p in self.parts)

    def put(self, step, y, h, table_step=None):
        """Lays the parts out in this height. Returns the height they cover."""
        if self.way == "clash":
            for p in self.parts:
                p.stay(step, [q.slot for q in self.parts])
            return max(p.y + p.h for p in self.parts) - y
        if self.way == "one":
            p = self.parts[0]
            p.y, p.h = y, p.put(step, y, h, *p.table_args(table_step))
            return p.h
        if self.way == "side":
            return max(k.put(step, y, h, table_step) for k in self.kids)
        each, most = [k.high(step, table_step) for k in self.kids], [k.most(step, table_step) for k in self.kids]
        for takes in ([k.flex() for k in self.kids], [True] * len(self.kids)):          # charts first, then rows and lines get air
            for _ in range(4):
                left = h - self._sum(each)
                want = [i for i, t in enumerate(takes) if t and each[i] < most[i] - 0.001]
                if left < 0.005 or not want:
                    break
                for i in want:
                    each[i] = min(most[i], each[i] + left / len(want))
        left = max(0.0, h - self._sum(each))
        gap = GAP + min(GAP, left / max(1, len(each) - 1))
        at = y
        for k, e in zip(self.kids, each):
            at += k.put(step, at, e, table_step) + gap
        return at - gap - y

    def sides(self):
        return ([self] if self.way == "side" else []) + [s for k in self.kids for s in k.sides()]


_EXHIBITS = ("the chart", "the table", "the comparison", "the timeline", "the picture", "the plan")      # how the name of such a part begins


def _in_a_box(box):
    if not isinstance(box, Box):
        raise TypeError("the first thing to give is the box to draw in: p.body, or one from p.body.cols(3, 2) or p.body.rows(1, 2)")


class Page:
    def __init__(self, deck, slide, cover=False):
        self.empty, self.hole = 0.0, None                    # the part of the page under the last thing on it, and (the share, what ends early) of a hole beside what goes on
        self.made = []                                       # (part, box, what it was given), in the order of the script
        self.deck, self.slide, self.cover, self.body, self.parts, self.source, self.lines = deck, slide, cover, None, [], "", 1
        self.air = {}
        self.points, self.dots = [], 0                       # (the mark a point of a panel names, the point, what numbers the points of that panel); how many have a number
        self.pointers, self.part, self.tracker = [], "", []  # the reasons that point to another page; the name of the part that this page opens; where the reader is
        self.remarks, self.marks = [], []                    # said by save() as no fault; what mark= brought out
        deck.pages.append(self)
        self.n = len(deck.pages)

    def __getattr__(self, name):
        """Yesterday's script runs with today's parts: callout() is a panel() of any length. Not in the guide."""
        if name == "callout":
            return functools.partial(self._panel, new=False)
        raise AttributeError(f"a page has no {name!r}: see help(Page)", name=name, obj=self)

    def fault(self, what):
        if (self.n, what) not in self.deck.faults:
            self.deck.faults.append((self.n, what))

    def _remark(self, what):
        """A judgement, which save() tells once and never as a fault."""
        if what not in self.remarks:
            self.remarks.append(what)

    def _mark(self, names, series, marks, show, spot=lambda j, i: (j, i)):
        """A part tells what its mark= brought out. show(numbers, marks) draws the numbers of some of them: save() calls it once, before the
        layout, and only for what a panel explains by its name. spot: where one stands among the marks of its part, from the left and from the top."""
        for j, i in marks:
            name = [str(among[at]) for among, at in ((names, j), (series, i)) if at is not None and at < len(among)]
            self.marks.append((self.parts[-1], spot(len(names) if j is None else j, -1 if i is None else i), " ".join(name), (j, i), show))

    def _number_marks(self):
        """What mark= brings out and a panel names as well, {"Leeds": "lost its largest customer"}, gets one number on both sides, from left to right
        and from the top down. One alone needs none, nor does what only one side names: the colour says it. A number stays, so a deck can be saved twice."""
        def like(t):
            return sorted(_plain(t).casefold().split())
        there = sorted(self.marks, key=lambda m: (round(m[0].slot.y, 1), -m[0].slot.x if self.deck.rtl else m[0].slot.x, m[1]))
        found, lost = [], []
        for name, k, number in self.points:
            hit = next((m for m in there if like(m[2]) == like(name) and all(m is not x for x, *_ in found)), None)
            found += [(hit, k, number)] if hit else []
            lost += [] if hit else [name]
        if lost and self.marks:
            self._remark(f"the panel explains {_some(lost)}, and no chart or table on the page brings {'it' if len(lost) == 1 else 'them'} out: give the same name to mark=")
        self.points, self.marks = [], []
        if self.dots + len(found) < 2:
            return
        found.sort(key=lambda x: next(n for n, m in enumerate(there) if m is x[0]))
        shows, panels = {}, {}
        for n, (m, k, number) in enumerate(found, self.dots + 1):
            shows.setdefault(id(m[4]), (m[4], []))[1].append((n, m[3]))
            panels.setdefault(id(number), (number, {}))[1][k] = n
        for show, them in shows.values():
            show([n for n, _ in them], [at for _, at in them])
        for number, them in panels.values():
            number(them)
        self.dots += len(found)

    def _add(self, what, slot, shapes, high, put, most=None, flex=False):
        if slot.x < -0.01 or slot.y < -0.01 or slot.x + slot.w > W + 0.01 or slot.y + slot.h > self.deck._foot.y:
            self.fault(f"{what} leaves the page or runs into the source line")
        put(0, slot.y, slot.h)
        self.parts.append(Part(what, slot, shapes, high, put, most, flex))

    # ----------------------------------------------------------------------------------------------- the layout
    def _own(self):
        """The shapes that the script drew itself."""
        ours = {x._element for p in self.parts for x in p.shapes}
        return [x for x in self.slide.shapes if x._element not in ours and not x.is_placeholder and x.name not in ("Source", "Tracker")]

    def _filled(self, room, own):
        """How much of the room holds something, on a page with shapes of the script's own. A part, or a large thing to look at, takes
        the whole width, as it does on a page without them. A small one speaks for the inch around it, so a square or a note fills
        no page and the many nodes of a drawing do. Lines, and a plain ground behind everything, hold nothing. own: those shapes and
        their boxes."""
        full, near = [(p.y - GAP, p.y + p.h + GAP) for p in self.parts], []
        for x, b in own:
            looks = x._element.tag == qn("p:grpSp") or any(True for _ in x._element.iter(qn("a:blip"), qn("p:graphicFrame")))
            words = x.text_frame.text.strip() if x.has_text_frame else ""
            if x._element.tag == qn("p:cxnSp") or min(b.w, b.h) < 0.05:
                continue
            if words and x._element.find(qn("p:style")) is None and not any(True for _ in x._element.spPr.iterchildren(qn("a:solidFill"), qn("a:gradFill"), qn("a:pattFill"), qn("a:ln"))):
                pars = [(q.text, max((r.font.size.pt for r in q.runs if r.font.size), default=18)) for q in x.text_frame.paragraphs if q.text.strip()]
                b = Box(b.x, b.y, min(b.w, max(_wide(t, s) for t, s in pars)), sum(_lines(t, s, max(b.w, 0.3)) * _high(s) for t, s in pars))        # its words, not its box
            elif not (words or looks) and b.w * b.h > 0.6 * room.w * room.h:
                continue
            if (words or looks) and min(b.w, b.h) >= 1:
                full.append((b.y - GAP, b.y + b.h + GAP))
            else:
                near.append(b.inset(-1))
        rows, held = 60, 0.0
        for i in range(rows):
            y = room.y + (i + 0.5) * room.h / rows
            if any(lo <= y <= hi for lo, hi in full):
                held += room.w
                continue
            at = room.x
            for lo, hi in sorted((max(b.x, room.x), min(b.x + b.w, room.x + room.w)) for b in near if b.y <= y <= b.y + b.h):
                held, at = held + max(0.0, hi - max(lo, at)), max(at, hi)
        return held / (rows * room.w)

    def _captioned(self, own):
        """Whether the script wrote a line of its own right under a part, from the same edge: it set this page by hand down to there, so
        that the rest is empty is a remark and no fault."""
        return any(x.has_text_frame and x.text_frame.text.strip() and abs(b.x - p.slot.x) < 0.05 and -0.02 <= b.y - p.y - p.h < GAP
                   for x, b in own for p in self.parts)

    def _slots(self):
        """None, or on a page where the script drew shapes of its own, where nothing is moved: where the parts and those shapes stand,
        by whether a chart asks. A chart gives way only to something to look at, words, a picture or a table, and not to a band of
        colour behind it. Words stop at every shape: they lose no size by it."""
        own = self._own()
        if not own:
            return None
        near = list(_things(own))
        full = [b for x, b in near if any(e.tag != qn("a:t") or (e.text or "").strip() for e in x._element.iter(qn("a:t"), qn("a:blip"), qn("p:graphicFrame")))]
        slots = [p.slot for p in self.parts]
        return {False: slots + [b for _, b in near], True: slots + full}

    def _fits(self, step, room, slots):
        if self.cover or not self.parts:
            return True
        if slots:
            return all(p.high(step) <= _free(p, slots[p.flex]) + 0.04 for p in self.parts)
        return Tree(self.parts).high(step) <= room.h + 0.04

    def _settle(self, step, room, slots):
        """Every part gets the height it needs, what stands side by side starts on one line, and charts take the room that
        is left. The shares given to rows() are only a first guess, so a script need not try them out."""
        if self.cover:
            return
        calm = _calm(self)
        bare = "the lower part of the page is empty: add the chart or table that proves the title, or join this page with another; more words are no cure"
        if [kind for kind, _, _ in self.made] == ["table"]:
            bare = f"the lower part of the page is empty: {_ROOM_LEFT['table']}"
        if not self.parts:
            if not slots:
                self.fault("there is nothing under the title")
            elif (held := self._filled(room, list(_things(self._own())))) < 0.25:            # a drawing alone may stand in white on purpose
                self.empty = 1 - held
                self.fault(bare)
            return
        if len(self.parts) > 3 and all(p.pane for p in self.parts):                     # a grid of words, such as strengths and weaknesses: its rows stand where the script put them
            for p in self.parts:
                p.most = lambda step, p=p: p.slot.h
                p.put = lambda step, y, h, put=p.put: max(h, put(step, y, h))
        whole = calm or {"timeline", "compare", "reasons", "case", "plan"} & {k for k, _, _ in self.made} or any(p.what.startswith("the steps") for p in self.parts) or _closes(self)      # three dates or one choice can be all there is to show
        if not self.source and (any(p.what.startswith(("the chart", "the table", "the headline")) for p in self.parts)
                                or any(re.search(r"\d", c[0]) for kind, _, given in self.made if kind == "case" for c in given["results"])):
            judged = any(kind == "scatter" and given.get("judged") for kind, _, given in self.made)
            self.fault('the page has figures and no source: d.page("...", source="' + ("Assessment by the project team, November 2026" if judged else "Management accounts, November 2026") + '")'
                       + ", with who gave the marks and when" * judged)
        for i, p in enumerate(self.parts):
            for q in self.parts[i + 1:]:
                a, b = p.drawn(), q.drawn()
                if min(a.x + a.w, b.x + b.w) - max(a.x, b.x) > 0.03 and min(a.y + a.h, b.y + b.h) - max(a.y, b.y) > 0.03:
                    self.fault(f"{p.what} and {q.what} overlap: give each a box of its own, from .cols() or .rows()")
        for p in self.parts:
            if p.sum and p.slot.w > 0.85 * room.w and any(q.slot.y < p.slot.y - 0.05 and q.what.startswith(_EXHIBITS)
                                                          for q in self.parts):
                self.fault("the calculation stands under the rest of the page as a summary: put it at the top, over the chart or table, or in a column beside it")
        if slots:
            for p in self.parts:
                p.stay(step, slots[p.flex])
                if p.high(step) > p.slot.h + 0.04:
                    self.fault(f"{p.what} is too long for its box: shorten it or give it more room")
            own = list(_things(self._own()))
            held = self._filled(room, own)
            if held < 0.5 and not whole:
                self.empty = 1 - held                            # save() says it as a remark too
                if not self._captioned(own):
                    self.fault(bare)
            return
        for p in self.parts:
            if p.what.startswith(("the reasons", "the case")) and self._sums_up(p):
                self.fault(f"{p.what} stands under the rest of the page as a summary: give it a page of its own, or a column beside, with l, r = p.body.cols(3, 2)")
            if p.pane and self._sums_up(p):
                self.fault(f"{p.what} stands under the rest of the page as a summary: give it a column of its own beside the exhibit, "
                           "with l, r = p.body.cols(3, 2), or say it in the title")
        tree = Tree(self.parts)
        over = tree.high(step) - room.h
        if over > 0.04:
            longest = max(self.parts, key=lambda p: 0 if p.flex else p.high(step))
            self.fault(f"the page holds {over:.1f} inches more than fits: shorten {longest.what} by about {math.ceil(over / _high(MIN))} lines, "
                       "or move a part to a page of its own")
        table_step = None
        if step and over <= 0 and any(p.table for p in self.parts):
            table_step = next((s for s in range(step) if tree.high(step, s) <= room.h), None)
        for grown in dict.fromkeys((table_step, None)):                              # a larger table must not leave the words beside it short
            self.air = {}
            used = tree.put(step, room.y, min(room.h, tree.most(step, grown)), grown)
            for body, size, _ in self.air.values():                                 # points stand equally far apart on the whole page
                _type(body, size, min(space for *_, space in self.air.values()))
            short = []
            for side in tree.sides():
                ends = [max(p.y + p.h for p in k.parts) - min(p.y for p in k.parts) for k in side.kids]
                short += [(k, e / max(ends)) for k, e in zip(side.kids, ends) if max(ends) > 2.6 and e < 0.25 * max(ends) and not all(p.pane for p in k.parts)]          # two short points beside a chart are a good page
            if not short:
                break
        self.empty, self.hole = 1 - used / room.h, None
        for side in tree.sides():
            foot = max(p.y + p.h for p in side.parts)
            for k in side.kids:
                wide = max(p.slot.x + p.slot.w for p in k.parts) - min(p.slot.x for p in k.parts)
                share = wide * (foot - max(p.y + p.h for p in k.parts)) / (room.w * room.h)
                if share > max(0.3 if all(p.pane or p.what.startswith("the text") for p in k.parts) else 0.2, self.hole[0] if self.hole else 0.0) and k not in [s for s, _ in short]:
                    self.hole = share, k.parts[-1], wide / room.w
        proofs = sum(p.what.startswith(("the chart", "the table")) for p in self.parts)              # a sheet with both lacks none, and ends where it ends
        if not whole and used < (0.5 if W > H or proofs > 1 else 0.65) * room.h:
            self.fault(bare)
        for k, part in short:
            chart, figures = any(p.what.startswith("the chart") for p in self.parts), k.parts[0].what.startswith("the headline figures")
            self.fault(f"{k.parts[0].what} {'fill' if figures else 'fills'} only about {max(5, 5 * round(20 * part))}% of the height beside {'them' if figures else 'it'}: "
                       + ("put them over the rest of the page, with t, b = p.body.rows(1, 3)" if figures else "say what caused the figures and what follows, or give "
                          + f"{'the chart' if chart else 'the rest of the page'} the whole width"))

    def _sums_up(self, p):
        """Whether this panel stands under the page as a summary: something other than panels is above it. What is also above the chart
        or table at its side, as a strip of figures is, belongs to both. Reasons or a case may stand under figures or a line of words, which
        lead up to them, and not under an exhibit. An upright sheet has no room beside a chart, so its points and its reasons stand under it."""
        if W < H and (not p.pane or p.linked):
            return False
        def over(q, r):
            return q.slot.y < r.slot.y - 0.05 and min(q.slot.x + q.slot.w, r.slot.x + r.slot.w) - max(q.slot.x, r.slot.x) > 0.05

        beside = [q for q in self.parts if q.what.startswith((*_EXHIBITS, "the reasons", "the case")) and min(q.slot.y + q.slot.h, p.slot.y + p.slot.h) - max(q.slot.y, p.slot.y) > 0.05
                  and min(q.slot.x + q.slot.w, p.slot.x + p.slot.w) - max(q.slot.x, p.slot.x) < 0.05]
        return any(over(q, p) and (not q.pane if p.pane else q.what.startswith(_EXHIBITS)) and not any(over(q, r) for r in beside) for q in self.parts)

    # ---------------------------------------------------------------------------------------------------- words
    def _text(self, box, paras, size, color=INK, bold=False, bullet=False, align=None, anchor=MSO_ANCHOR.TOP, name="Text", space=8):
        _in_a_box(box)
        sh = self.slide.shapes.add_textbox(Inches(box.x), Inches(box.y), Inches(box.w), Inches(box.h))
        sh.name = name
        tf = sh.text_frame
        tf.word_wrap, tf.vertical_anchor = True, anchor
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        for i, p in enumerate(paras):
            par = tf.paragraphs[0] if not i else tf.add_paragraph()
            _fill(par, p, size, color, bold)
            par.space_after = Pt(space if i < len(paras) - 1 else 0)
            self._side(par, align, bullet)
            if bullet:
                pr = par._p.get_or_add_pPr()
                pr.set("marL", str(Inches(_indent())))                  # the side the line starts from, right to left too
                pr.set("indent", str(-Inches(_indent())))
                etree.SubElement(pr, qn("a:buFont")).set("typeface", "Arial")
                etree.SubElement(pr, qn("a:buChar")).set("char", "•")
        return sh

    def _side(self, par, align=None, bullet=False):
        par.alignment = align or (PP_ALIGN.RIGHT if self.deck.rtl else PP_ALIGN.LEFT)
        if self.deck.rtl:
            said = _unmarked("".join(r.text for r in par.runs)).lstrip(" *\"'(0123456789.,%+\u2212-")          # an English sentence with an Arabic name in it runs from the left
            par._p.get_or_add_pPr().set("rtl", "0" if not bullet and re.match("[A-Za-z]", said) and len(re.findall("[A-Za-z]", said)) > 2 * len(_ARABIC.findall(said)) else "1")

    def _head(self, box, text, name="Heading", behind=PAPER):
        """The heading of a part: one look for words, charts and tables, a step smaller where the page is full. Returns its
        shapes, top(step): the height it takes with the gap under it, and set_at(step, y): sizes it and puts it there."""
        if not text:
            return [], lambda step: 0.0, lambda step, y: None
        sizes = [HEAD, HEAD_LOW, HEAD_LOW]
        tall = [_lines(text, s, box.w, True) * _high(s) for s in sizes]
        shape = self._text(Box(box.x, box.y, box.w, tall[0], box.rtl), [str(text)], HEAD, self.deck._reads(MAIN, behind), True, name=name)

        def set_at(step, y):
            _type(shape, sizes[step])
            _down([shape], y, tall[step])
        return [shape], lambda step: tall[step] + 0.09, set_at

    def text(self, box, *paras, head="", size=None):
        """Paragraphs; **bold** inside them works. head: a short heading above."""
        head, paras = self._said(head), self._said(paras)
        self.made.append(("text", box, {"head": head, "words": _flat(paras)}))
        self._words(box, _flat(paras), head, size, False)

    def bullets(self, box, *items, head="", size=None):
        """Three to five points, each with its figure."""
        head, items = self._said(head), self._said(items)
        self.made.append(("bullets", box, {"head": head, "words": _flat(items)}))
        self._words(box, _flat(items), head, size, True)

    def _words(self, box, paras, head, size, bullet):
        if not paras:
            raise ValueError("there are no words to write: give the text after the box, such as p.text(l, \"First paragraph.\", head=\"...\")")
        sizes = [BODY, MID, MIN]                    # words have one size in the whole deck: a size of their own is not taken
        body = self._text(box, paras, sizes[0], bullet=bullet)
        heads, top, head_at = self._head(box, head)

        def high(step, space=8):
            return top(step) + _tall(paras, sizes[step], box.w - (_indent() if bullet else 0), space)

        def put(step, y, h):
            space = max(8, min(AIR, 8 + (h - high(step)) * 72 / max(1, len(paras) - 1)))
            _type(body, sizes[step], space)
            if len(paras) > 1:
                self.air[id(body)] = (body, sizes[step], space)
            head_at(step, y)
            _down([body], y + top(step), high(step, space) - top(step))
            return high(step, space)
        self._add(f"the text {_plain(head or paras[0])[:40]!r}", box, [*heads, body], high, put, lambda step: high(step, AIR))

    def panel(self, box, *points, head=""):
        """What the chart or table beside it can't say, in one to three points: the cause, what follows. Each claim has its own figure, never
        one that the exhibit shows. Never under the rest of a page.
        Where two marks each need a word of their own, name them: {"Leeds": "Its largest customer left", "Hull": "A third shift since May"}."""
        self._panel(box, *points, head=head)

    def _panel(self, box, *points, head="", new=True):
        _in_a_box(box)
        named = {f"**{_one_line(' '.join(name) if isinstance(name, tuple) else name)}**: {t}": name for x in points if isinstance(x, dict) for name, t in x.items() if str(t or "").strip()}
        points = [[p for p, name in named.items() if name in x] if isinstance(x, dict) else x for x in points]
        head, points = self._said(head), [t for t in _flat(x for x in self._said(points) if x is not None) if t.strip()]
        if not points and not head:
            raise ValueError('there is nothing on the panel: give its points after the box, such as p.panel(b, "The rent doubled", "Two customers left", head="Why")')
        self.made.append(("panel", box, {"head": head, "words": points}))
        if new and len(points) > 4:
            self.fault(f"{len(points)} points are too many for a panel: keep the three that matter")
        gap, sizes, n, dots = 0.2 * UNIT if W > H else 0.14, [BODY, MID, MIN], len(points), {}
        heads, top, head_at = self._head(box, head)
        said = [self._text(box, [t], BODY) for t in points]
        shapes, wide, side = [*heads, *said], *((0.25 * UNIT, 0.38 * UNIT) if W > H else (0.2, 0.3))         # wide: of a circle; side: from its edge to the words

        def tall(step):
            return [_lines(t, sizes[step], box.w - side * bool(dots)) * _high(sizes[step]) for t in points]

        def number(them):
            """{point: its number}. The points that have one stand in the order of the numbers, and all start on the same line."""
            order = list(range(n))
            for at, k in zip(sorted(them), sorted(them, key=them.get)):
                order[at] = k
            points[:], said[:] = [points[k] for k in order], [said[k] for k in order]
            for shape, after in zip(said, said[1:]):
                shape._element.addnext(after._element)
            for at, (k, shape) in enumerate(zip(order, said)):
                _place(shape, Box(box.x + (0.0 if box.rtl else side), box.y, box.w - side, 0.3))
                if k in them:
                    dot = dots[at] = _number_dot(self.slide.shapes, them[k], self.deck._on(DARK))
                    dot.name = "Number"
                    _place(dot, Box(box.x + box.w - wide if box.rtl else box.x, box.y, wide, wide))
                    shape._element.addprevious(dot._element)                            # read out before its point
                    shapes.append(dot)

        def high(step):
            return top(step) + sum(tall(step)) + gap * (n - 1) if n else top(step) - 0.09

        def put(step, y, h):
            head_at(step, y)
            at = y + top(step)
            for k, (shape, t) in enumerate(zip(said, tall(step))):
                _type(shape, sizes[step])
                _down([shape], at, t)
                if k in dots:                                                           # level with the first line
                    _down([dots[k]], at + (_high(sizes[step]) - wide) / 2)
                at += t + gap
            return high(step)
        self._add(f"the panel {_plain(head or points[0])[:40]!r}", box, shapes, high, put)
        self.parts[-1].pane, self.parts[-1].linked = True, new
        names = {self._said(p): " ".join(map(str, name)) if isinstance(name, tuple) else str(name) for p, name in named.items()}
        self.points += [(self._said(names[p]), k, number) for k, p in enumerate(points) if p in names]

    def reasons(self, box, *items):
        """Two to four reasons for the title: (claim, support with its figure, first words of the title of the page that proves it).
        save() finds that page, writes its number and links it, so a page can move. Support and page may be left out."""
        example = 'p.reasons(p.body, ("Leeds loses money", "Six years in a row", "Leeds loses"), ("June is cheap", "The lease ends then", "The lease ends"))'
        _in_a_box(box)
        rows = []
        for it in self._said(items):
            it = [it] if it is None or isinstance(it, str) else it
            if not isinstance(it, (list, tuple)) or len(it) > 3 or any(isinstance(x, (list, tuple)) for x in it):
                raise ValueError(f"each of the reasons is a claim, its support and the first words of the page that proves it, in brackets: {example}")
            words = [str(x) for x in it[:2] if x is not None and str(x).strip()]
            if words:
                rows.append((words, it[2] if len(it) == 3 and (isinstance(it[2], Page) or str(it[2] or "").strip()) else None))
        if len(rows) < 2:
            raise ValueError(f"give two to four reasons, or use p.text(): {example}")
        self.made.append(("reasons", box, {"items": [[*words, ""][:2] for words, _ in rows]}))
        n, side = len(rows), 0.6 * UNIT if W > H else 0.45                                 # side: from the edge to the words, the place of the number
        if n > 4:
            self.fault(f"{n} reasons are too many: group them, a reader keeps four")
        claims, sizes, close = [HEAD, HEAD_LOW, MIN], [BODY, MID, MIN], 0.3 if W > H else 0.24          # close: between two reasons at least
        word = _page_word(self.deck.rtl, " ".join([self.deck._story_title(self), *(t for words, _ in rows for t in words)]))
        end = _wide(f"{word} 88", LABEL) + 0.35 if any(to is not None for _, to in rows) else 0.0
        width = box.w - side - end
        figs = [self._text(Box(box.x + box.w - side if box.rtl else box.x, box.y, side, _high(FIGURE), box.rtl), [str(k)], FIGURE, self.deck._reads(MAIN), True, name="Number")
                for k in range(1, n + 1)]
        said = [self._text(Box(box.x + (end if box.rtl else side), box.y, width, 0.4, box.rtl), words, sizes[0], space=4) for words, _ in rows]
        for shape in said:
            for run in shape.text_frame.paragraphs[0].runs:
                run.font.bold = True
        for fig, shape in zip(figs, said):
            shape._element.addprevious(fig._element)                                # read out before its reason
        lines, refs = [self._hairline(box.x, box.y, box.w) for _ in rows[1:]], {}
        shapes = [*figs, *said, *lines]

        def write(k, number, slide):
            """The page that proves reason k, or no word of it when it was not found."""
            old = refs.pop(k, None)
            if old is not None:
                shapes.remove(old)
                old._element.getparent().remove(old._element)
            if number is not None:
                w = _wide(f"{word} {number}", LABEL) + 0.15
                new = refs[k] = self._text(Box(box.x if box.rtl else box.x + box.w - w, box.y, w, _high(LABEL), box.rtl), [f"{word} {number}"], LABEL,
                                           self.deck._reads(TC.ACCENT_6), align=PP_ALIGN.LEFT if box.rtl else PP_ALIGN.RIGHT, name="Page reference")
                new.click_action.target_slide = slide                               # on the shape: PowerPoint draws linked words blue, with a line under them
                said[k]._element.addnext(new._element)
                shapes.append(new)

        def lead(step):
            return max(0.0, 0.79 * (_high(FIGURE) - _high(claims[step])))           # number and claim stand on one line

        def first(step):
            return -lead(step)                                                      # and the first claim is level with the heading of what stands beside it

        def tall(step):
            return [_lines(words[0], claims[step], width, True) * _high(claims[step]) + sum(4 / 72 + _lines(t, sizes[step], width) * _high(sizes[step]) for t in words[1:])
                    for words, _ in rows]

        def far():
            """Between two reasons at most: no further than what stands below them is from the last one, which would seem to belong to it."""
            below = any(q.slot.y > box.y + 0.05 and min(q.slot.x + q.slot.w, box.x + box.w) - max(q.slot.x, box.x) > 0.05 for q in self.parts)
            return 2 * GAP if below else close + 0.75

        def high(step, gap=close):
            return first(step) + sum(max(_high(FIGURE), lead(step) + t) for t in tall(step)) + gap * (n - 1)

        def put(step, y, h):
            gap = max(close, min(far(), close + (h - high(step)) / (n - 1)))
            at = y + first(step)
            for k, t in enumerate(tall(step)):
                _down([figs[k]], at, _high(FIGURE))
                _down([said[k]], at + lead(step), t)
                for i, par in enumerate(said[k].text_frame.paragraphs):
                    for run in par.runs:
                        run.font.size = Pt(sizes[step] if i else claims[step])
                if k in refs:
                    _down([refs[k]], at + 0.79 * (_high(FIGURE) - _high(LABEL)))
                at += max(_high(FIGURE), lead(step) + t) + gap
                if k < n - 1:
                    _down([lines[k]], at - gap / 2)
            return at - gap - y
        self._add(f"the reasons {_plain(rows[0][0][0])[:40]!r}", box, shapes, high, put, lambda step: high(step, far()))
        self.pointers += [(k, to, functools.partial(write, k)) for k, (_, to) in enumerate(rows) if to is not None]

    def case(self, box, situation, approach, *results):
        """What was done elsewhere and what came of it: the situation, up to five things done, and one to three results as for numbers():
        p.case(p.body, "Two sites did the work of one", ["Told customers first", "Moved at night"], ("EUR 2.6m", "saved a year", "rent and power")).
        The headings come by themselves."""
        example = 'p.case(p.body, "Two sites did the work of one", ["Told customers first", "Moved at night"], ("EUR 2.6m", "saved a year", "rent and power"))'
        _in_a_box(box)
        situation, done = ([str(t) for t in _flat([self._said(x)]) if t.strip() and t != "None"] for x in (situation, approach))
        cells = [["" if x is None else str(x) for x in (it if isinstance(it, (list, tuple)) else [it])] for it in self._said(results) if it]
        if not situation or not done:
            raise ValueError(f"a case needs its situation, a list of what was done, and what came of it: {example}")
        self.made.append(("case", box, {"words": [*situation, *done], "head": "", "results": cells}))
        if len(done) > 5:
            self.fault(f"{len(done)} things done are too many for one case: keep the three to five that made the difference")
        if len(cells) > 3:
            self._remark(f"the case has {len(cells)} results: keep the three that matter")
        if not any(re.search(r"\d", c[0]) for c in cells):
            self._remark("the case shows no figure as its result: say what changed, in a figure")
        heads = _CASE_HEADS[_kit_tongue(self.deck, self.deck._story_title(self), " ".join(situation), " ".join([*situation, *done, *(t for c in cells for t in c)]))]
        rows = W < H or box.w < 7
        boxes = box.rows(1, 1, 1)[:2 + bool(cells)] if rows else box.cols(*(1, 1.3, 1)[:2 + bool(cells)])
        mine = len(self.parts)
        self._words(boxes[0], situation, heads[0], None, False)
        self._words(boxes[1], done, heads[1], None, len(done) > 1)
        blocks = [(lambda step: 0.0, lambda step, y: None, p) for p in self.parts[mine:]]
        over = []
        if cells:
            over, top, head_at = self._head(boxes[2], heads[2])
            self._numbers(boxes[2], cells, upright=not rows)
            blocks.append((top, head_at, self.parts[-1]))
        kids = self.parts[mine:]
        del self.parts[mine:]                                                       # one part of the page, so its columns stay together
        lines = [self._hairline(a.x, a.y, a.w) if rows else self._hairline((min(a.x + a.w, b.x + b.w) + max(a.x, b.x)) / 2, a.y, 0, a.h) for a, b in zip(boxes, boxes[1:])]
        close, apart = 1.2 * GAP, 0.3                                               # between two rows, at least and how much more at most

        def high(step, most=False):
            each = [top(step) + (p.most if most else p.high)(step) for top, _, p in blocks]
            return sum(each) + (close + apart * most) * (len(each) - 1) if rows else max(each)

        def put(step, y, h):
            gap = max(close, min(close + apart, close + (h - high(step)) / (len(blocks) - 1)))
            at, ends = y, []
            for k, (top, head_at, p) in enumerate(blocks):
                head_at(step, at)
                own = top(step) + p.put(step, at + top(step), (p.high(step) if rows else h - top(step)))
                ends.append(at + own)
                if rows:
                    at += own + gap
                    if k < len(lines):
                        _down([lines[k]], at - gap / 2)
            if not rows:
                _down(lines, y, max(ends) - y)
            return max(ends) - y
        self._add(f"the case {_plain(situation[0])[:40]!r}", box, [*over, *(x for p in kids for x in p.shapes), *lines], high, put, lambda step: high(step, True))

    def _hairline(self, x, y, w, h=0.0):
        """A thin grey line between two things of one part, as long as they are."""
        line = self.slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x), Inches(y), Inches(x + w), Inches(y + h))
        line.name = "Line"
        st = line._element.find(qn("p:style"))
        if st is not None:
            line._element.remove(st)
        line.line.color.theme_color, line.line.width = MUTED, Pt(0.75)
        return line

    def steps(self, box, *items):
        """Next steps: ("12 May", "Call the bank", "CFO"), date, action and owner, one line of a table for each. Dated steps, options or parts
        with two things each, or with whole sentences, stand side by side on panels: ("By 15 December", "Rebook the two invoices")."""
        items = _entries(self._said(items), box, 'p.steps(box, ("12 May", "Call the bank", "CFO"), ("20 May", "Sign the lease", "COO"))')
        self.made.append(("steps", box, {"items": items}))
        if len(items) > 1 and any(len(it) == 3 and it[2] for it in items) and all(
                2 <= len(it) <= 3 and all(len(_plain(t)) <= most for t, most in zip(it, (40, 90, 60))) for it in items):
            self._step_rows(box, [[*it, ""][:3] for it in items])
            return
        self._panels(box, box.cols(*[1] * len(items), gap=0.6 * GAP) if len(items) > 1 else [box],
                     [(it[0], it[1:]) for it in items], f"the panels {items[0][0][:40]!r}")

    def _step_rows(self, box, rows):
        """Steps as a real table. Its headings are ours and stand there only when all three are sure: "Date" stands over dates and not over
        "Phase 1", and the old order ("By 12 May", "Board", "Decide") has no owner at the end. Without them there is no heavy line either."""
        sizes, gap = [TABLE, TABLE_MID, TABLE_MIN], [0.0, GAP, GAP]
        title, words = self.deck._story_title(self), " ".join(t for r in rows for t in r)
        tongue, arabic = _kit_tongue(self.deck, title, words), bool(_ARABIC.search(words))
        if self.deck.rtl and arabic and not re.search(r"[پچژگکیےٹڈڑ]", words):
            tongue = "ar"
        dated = all(_dated(r[0]) for r in rows) and (tongue == "ar" if self.deck.rtl else not arabic or bool(_page_tongue(title, words)))
        third = [re.sub(r"(?i)^(?:the|le|la|l['’]|les|der|die|das|el|los|las)(?:(?<=['’])|\s+)", "", re.sub(r"^([^\W\d_a-z]\S+(?: [^\W\d_a-z]\S+)+), .*", r"\1", _plain(r[2]))) for r in rows]      # "The CFO", "Anna Berg, head of finance"
        owned = (sum(map(len, third)) <= 0.8 * sum(len(_plain(r[1])) for r in rows)
                 and not any(len(t.split()) > 4 or t.endswith(".") or re.search(r"(?i)\d|\b(?:an?|the|eine?n?|une?|una?)\b", t) for t in third))
        head = list(_STEP_HEADS[tongue]) if dated and owned else ["", "", ""]                         # all three or none: a lone "Date" says that something is missing
        first = rows[0][0]
        led = any(head)
        rows = [head, *rows] if led else rows

        def shares(size):
            wide = [max(0.5, *(_wide(_plain(r[c]), size, not c or led and not i) + 0.08 for i, r in enumerate(rows))) + gap[c] for c in range(3)]
            while sum(wide) > box.w and max(wide) > 1.2:                            # the longest words wrap, dates and names do not
                wide[wide.index(max(wide))] -= 0.05
            return [box.w * w / sum(wide) for w in wide]
        cols = [shares(s) for s in sizes]

        def heights(step):
            return [max(_lines(t, sizes[step], cols[step][c] - gap[c], not c or led and not i) for c, t in enumerate(r)) * _high(sizes[step])
                    + sizes[step] * (0.005 if led and not i else 0.011) for i, r in enumerate(rows)]
        gf = self.slide.shapes.add_table(len(rows), 3, Inches(box.x), Inches(box.y), Inches(box.w), Inches(sum(heights(0))))
        t = gf.table                                                                # by its name the check of the figures knows that the first row is no heading, or the first column the last
        gf.name = _STEPS_TURNED if self.deck.rtl else "Table" if led else "Steps"
        pr = t._tbl.tblPr
        pr.set("firstRow", str(int(led)))
        pr.set("bandRow", "0")
        pr.find(qn("a:tableStyleId")).text = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"
        column = (lambda c: 2 - c) if self.deck.rtl else lambda c: c                # the date on the right: a table that only says so is drawn the other way round in LibreOffice and its PDF
        for i, r in enumerate(rows):
            top = led and not i
            for c, text in enumerate(r):
                cell = t.cell(i, column(c))
                cell.margin_left, cell.margin_right = Inches(0 if self.deck.rtl else gap[c]), Inches(gap[c] if self.deck.rtl else 0)
                cell.margin_top = cell.margin_bottom = Inches(0.03)
                cell.vertical_anchor = MSO_ANCHOR.BOTTOM if top else MSO_ANCHOR.MIDDLE
                par = cell.text_frame.paragraphs[0]
                if text:
                    _fill(par, text, sizes[0], INK if c or top else self.deck._reads(MAIN), top or not c)
                self._side(par)
                _rule(cell, "a:lnB", 12700 if top else 6350, "tx1" if top else "accent3")

        def high(step, table_step=None):
            return sum(heights(step if table_step is None else table_step))

        def put(step, y, h, table_step=None):
            step = step if table_step is None else table_step
            hs = heights(step)
            hs = hs[:led] + _evened(hs[led:], h - sum(hs[:led]), sizes[step])       # the headings stay as low as they are
            for c in range(3):
                t.columns[column(c)].width = Inches(cols[step][c])
            for i, x in enumerate(hs):
                t.rows[i].height = Inches(x)
                for c in range(3):
                    par = t.cell(i, c).text_frame.paragraphs[0]
                    for run in par.runs:
                        run.font.size = Pt(sizes[step])
                    for end in par._p.findall(qn("a:endParaRPr")):                  # an empty cell is as high as its size of type
                        par._p.remove(end)
                    etree.SubElement(par._p, qn("a:endParaRPr")).set("sz", str(sizes[step] * 100))
            _down([gf], y, sum(hs))
            return sum(hs)

        def most(step, table_step=None):
            step = step if table_step is None else table_step
            hs = heights(step)
            return sum(hs[:led]) + (len(hs) - led) * _row_most(hs[led:], sizes[step])
        self._add(f"the steps {first[:40]!r}", box, [gf], high, put, most)
        self.parts[-1].table = True

    def compare(self, box, options, rows, title="", pick=None, weights=()):
        """Options set side by side, for a decision: two to four option names, and rows of (criterion, answer, ...).
        pick: the recommended option, by name or number (0 is the first), brought out with a tinted column and bold header.
        weights: one for each row, [60, 40]; then every answer is a mark, 1 to 10 and the higher the better, up to eight options stand in the
        rows, and their scores are worked out and sorted here."""
        title, rows = self._said(title), [self._said(list(r)) for r in rows]
        opts = [str(o) for o in options]
        weights = list(weights) if isinstance(weights, (list, tuple, dict)) else [weights]
        if weights and not 2 <= len(opts) <= 8:
            raise ValueError(f'compare scores two to eight options and not {len(opts)}, such as p.compare(box, ["Buy", "Lease"], [("Cost", 8, 4), ("Risk", 6, 5)], weights=[60, 40])')
        if not weights and not 2 <= len(opts) <= 4:
            raise ValueError('compare takes two to four options, such as p.compare(box, ["Buy", "Lease"], [("Cost", "EUR 0.4m", "EUR 0.6m")])')
        rows = [list(r) for r in rows]
        if not rows or any(len(r) != len(opts) + 1 for r in rows):
            sample = ", ".join(repr(o) for o in opts)
            raise ValueError(f'compare rows need {len(opts) + 1} cells (criterion and one answer per option), such as [("What it costs", {sample})]')
        picked = None
        if pick is not None:
            if isinstance(pick, str) and pick in opts:
                picked = opts.index(pick)
            elif isinstance(pick, int) and not isinstance(pick, bool) and 0 <= pick < len(opts):
                picked = pick
            else:
                raise ValueError(f'pick must be an option name or 0 to {len(opts) - 1} ({", ".join(opts)}), got {pick!r}')
        if weights:
            self._scored(box, opts, rows, title, picked, weights)
        else:
            self.table(box, [["", *map(_Name, opts)], *rows], title=title)
        if not any(_AMOUNT.search(str(c)) for r in rows for c in r[1:]):
            self.parts[-1].what = self.parts[-1].what.replace("the table", "the comparison", 1)      # words need no source
        self.made[-1] = ("compare", box, {"options": opts, "rows": [["" if c is None else str(c) for c in r] for r in rows], "title": title, "pick": picked})
        if weights:
            return
        t, column = self.parts[-1].shapes[-1].table, self.parts[-1].column
        if len({t.cell(1, column(c)).text_frame.paragraphs[0].alignment for c in range(1, len(opts) + 1)}) > 1:          # "EUR 5m" at the right and "8 weeks" at the left
            for i in range(len(rows) + 1):
                for c in range(1, len(opts) + 1):
                    self._side(t.cell(i, column(c)).text_frame.paragraphs[0])
        for j, name in enumerate(opts):
            c = column(j + 1)
            hue = self.deck._hue(name)
            if picked is not None:                               # one colour on the page, for the one that is recommended
                color = INK if j != picked else self.deck._reads(MAIN if hue is None else hue, TINT)
            else:
                color = INK if hue is None else hue
            for i in range(len(rows) + 1):
                cell = t.cell(i, c)
                pad = Emu((cell.margin_left + cell.margin_right) // 2)     # even padding inside a tinted or coloured column
                cell.margin_left = cell.margin_right = pad
                if j == picked:
                    _solid(cell.fill, TINT)
            for run in t.cell(0, c).text_frame.paragraphs[0].runs:
                run.font.bold = picked is None or j == picked
                if isinstance(color, RGBColor):
                    run.font.color.rgb = color
                else:
                    run.font.color.theme_color = color

    def timeline(self, box, *items):
        """Dated points on one horizontal line: ("June 2027", "Lease ends", "Notice by March"). Add "key" at the end of the one that
        matters: it takes the accent and the others turn grey. Without one all have the accent."""
        items = _entries(self._said(items), box, 'p.timeline(box, ("June 2027", "Lease ends", "Notice by March"), ("July 2027", "Keys go back"))')
        self.made.append(("timeline", box, {"items": items}))
        if len(items) > 7:
            self.fault("a timeline holds at most seven points: group the smaller milestones or split them across two slides")
        parsed = []
        for raw in items:
            key = len(raw) >= 3 and raw[-1].strip().lower() == "key"
            core = raw[:-1] if key else raw
            parsed.append((core[0] if core else "", core[1] if len(core) > 1 else "", [w for w in core[2:] if w], key))
        plain = MUTED if any(key for *_, key in parsed) else MAIN                     # an accent on every date says nothing about any of them
        accent, dated = self.deck._reads(MAIN), self.deck._reads(TC.ACCENT_6 if plain == MUTED else MAIN)      # words need more contrast than a dot
        n, sizes = len(parsed), [BODY, MID, MIN]
        boxes = box.cols(*[1] * n, gap=0.5 * GAP) if n > 1 else [box]
        col_w = boxes[0].w
        def too_wide(s):
            return next((w for date, head, words, _ in parsed
                         for txt, b in ((date, True), (head, True), *((x, False) for x in words))
                         for w in re.split(r"[ \t\n]+", _plain(txt).strip()) if w and _wide(w, s, b) > col_w), None)
        wide = too_wide(sizes[-1])
        sizes = [next((s for s in sizes[i:] if not too_wide(s)), sizes[-1]) for i in range(len(sizes))]     # no word breaks in its middle
        if wide is not None:
            self.fault(f'"{wide}" is too wide for its timeline column: shorten the word, use fewer points, or give the timeline a wider box')
        cxs = [b.x + b.w / 2 for b in boxes]
        d_norm, d_key, lh = (0.20, 0.26, 0.03) if W > H else (0.16, 0.21, 0.025)
        g_top, g_bot = 0.4 * GAP, 0.45 * GAP
        lx, lw = (min(cxs), max(cxs) - min(cxs)) if n > 1 else (box.x, box.w)
        line = self._plain_shape(MSO_SHAPE.RECTANGLE, Box(lx, box.y, max(0.05, lw), lh, box.rtl), MUTED, "Timeline line")
        drawn = []
        for b, cx, (date, head, words, key) in zip(boxes, cxs, parsed):
            d = d_key if key else d_norm
            dot = self._plain_shape(MSO_SHAPE.OVAL, Box(cx - d / 2, box.y, d, d, box.rtl), MAIN if key else plain, "Timeline marker")
            date_sh = self._text(Box(b.x, box.y, col_w, 0.3, b.rtl), [date], sizes[0], accent if key else dated, True,
                                 align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.BOTTOM, name="Timeline date")
            paras = ([head] if head else []) + words
            below = self._text(Box(b.x, box.y, col_w, 0.4, b.rtl), paras, sizes[0], INK, False,
                               align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.TOP, name="Timeline text", space=4) if paras else None
            if below is not None and head:
                for run in below.text_frame.paragraphs[0].runs:
                    run.font.bold = True
                    run.font.color.theme_color = accent if key else INK
            drawn.append((dot, d, date_sh, below, date, head, words))

        def _below_h(head, words, s):
            if not head and not words:
                return 0.0
            hh = _lines(head, s, col_w, True) * _high(s) if head else 0.0
            wh = _tall(words, s, col_w, 4) if words else 0.0
            return hh + (4 / 72 if head and words else 0.0) + wh

        def _date_h(s):
            return max((_lines(d, s, col_w, True) for d, _, _, _ in parsed), default=1) * _high(s)

        def high(step):
            s = sizes[step]
            under = max((_below_h(head, words, s) for _, _, _, _, _, head, words in drawn), default=0.0)
            return _date_h(s) + g_top + d_key + (g_bot + under if under else 0.0)

        def put(step, y, h):
            s = sizes[step]
            dh = _date_h(s)
            line_cy = y + dh + g_top + d_key / 2
            below_y = line_cy + d_key / 2 + g_bot
            _down([line], line_cy - lh / 2, lh)
            for dot, d, date_sh, below, date, head, words in drawn:
                _down([dot], line_cy - d / 2, d)
                _type(date_sh, s)
                _down([date_sh], y, dh)
                if below is not None:
                    _type(below, s)
                    _down([below], below_y, _below_h(head, words, s))
            return high(step)
        shapes = [line, *[s for dot, _, date_sh, below, *_ in drawn for s in (dot, date_sh, *([] if below is None else [below]))]]
        self._add(f"the timeline {parsed[0][0][:40]!r}", box, shapes, high, put)

    def _plain_shape(self, kind, box, color, name):
        """A solid shape with no shadow or outline from the theme."""
        sh = self.slide.shapes.add_shape(kind, Inches(box.x), Inches(box.y), Inches(box.w), Inches(box.h))
        sh.name = name
        _solid(sh.fill, color)
        sh.line.fill.background()
        st = sh._element.find(qn("p:style"))
        if st is not None:
            sh._element.remove(st)
        return sh

    def _panels(self, box, boxes, items, what):
        """Panels of one height, each with a heading and words on it."""
        pad, drawn = 0.5 * GAP, []
        for b, (head, paras) in zip(boxes, items):
            sh = self.slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(b.x), Inches(b.y), Inches(b.w), Inches(b.h))
            sh.name = "Panel"
            _solid(sh.fill, TINT)
            sh.line.fill.background()
            sh._element.remove(sh._element.find(qn("p:style")))         # no shadow and no outline from the theme
            inner = Box(b.x + pad, b.y + pad, b.w - 2 * pad, max(0.2, b.h - 2 * pad), b.rtl)
            heads, top, head_at = self._head(inner, head, behind=TINT)
            drawn.append((sh, heads, top, head_at, self._text(inner, paras, BODY, self.deck._on(TINT), space=5) if paras else None, paras, inner.w))
        sizes = [BODY, MID, MIN]

        def high(step):
            return 2 * pad + max(top(step) + (_tall(paras, sizes[step], w, 5) if paras else -0.09) for _, _, top, _, _, paras, w in drawn)

        def put(step, y, h):
            for sh, _, top, head_at, body, paras, w in drawn:
                _down([sh], y, high(step))
                head_at(step, y + pad)
                if body is not None:
                    _type(body, sizes[step])
                    _down([body], y + pad + top(step), _tall(paras, sizes[step], w, 5))
            return high(step)
        self._add(what, box, [s for sh, heads, _, _, body, _, _ in drawn for s in (sh, *heads, *([] if body is None else [body]))], high, put)

    def numbers(self, box, *items):
        """Two to four headline figures: ("9.1 million", "EBITDA in November", "budget 10.5"). With "+", "-", "x", "/" and "="
        between them a sum, worked out again here: ("EUR 176m", "Offer", "letter of 4 May"), "-", ("EUR 41m", "Net debt", ""), "=", ("EUR 135m", "Left", "")."""
        _in_a_box(box)
        cells = [[str(x) for x in (it if isinstance(it, (list, tuple)) else [it])] for it in self._said(items)]
        self.made.append(("numbers", box, {"items": cells}))
        self._numbers(box, cells)

    def _numbers(self, box, cells, upright=False):
        """upright: the results of a case, one under the other. They grow a little to fill the height beside them, and more in a column of their own."""
        signs, figs, before = [_SIGNS.get(c[0].strip()) if len(c) == 1 else None for c in cells], [], {}
        for c, sign in zip(cells, signs):
            if sign is None:
                figs.append(c)
            else:
                before.setdefault(len(figs), []).append(sign)
        if not figs:
            raise ValueError('there is no figure to show: give them after the box, such as p.numbers(top, ("EUR 8.9m", "EBITDA", "2026"))')
        if any(len(v) > 1 or k in (0, len(figs)) for k, v in before.items()):
            self.fault("a sign in the headline figures stands beside no figure: one figure, one sign, the next figure")
        if len(figs) > 5:
            self.fault(f"{len(figs)} headline figures are too many to read at a glance: show the last step or the three that matter, and the rest in a table")
        turned = []
        for what in _strip_faults(cells, signs, None if _kit_tongue(self.deck, self.deck._story_title(self), *(" ".join(c[1:]) for c in figs), doubt="") else turned):
            self.fault(what)
        for what in turned:
            self._remark(what)
        n, step = len(figs), 0.42 * UNIT if W > H else 0.34                               # step: the place of a sign
        wide = [step if k in before else GAP for k in range(1, n)]                 # between two figures
        w = (box.w - sum(wide)) / n
        column = not upright and not before and box.w <= 0.55 * W and box.h > max(0.75 * box.w, 1.25 * n)                 # a tall, narrow box: one under the other, over its height
        under = upright or column or n > 1 and w < ((1.9 if W > H else 1.5) if before else 1.3)
        side = step if under and before else 0.0                                   # upright, a sign stands before its line
        w = box.w - side if under else w
        xs = [box.x + (0.0 if box.rtl else side)] * n if under else [box.x + sum(wide[:k]) + k * w for k in range(n)]
        if box.rtl and not under:
            xs = [2 * box.x + box.w - x - w for x in xs]
        size = next((s for s in range(round(1.2 * FIGURE), MIN - 1, -1) if all(_wide(_plain(c[0]), s, True) <= w for c in figs)), None)
        if size is None:
            size = MIN
            self.fault("a headline figure is too long for its place: only the number and its unit, the rest goes under it")
        results = _results(signs) or range(n)                                      # in a sum the accent is for what comes out of it
        first, rows, marks = _high(size) + 0.03, [], []
        for k, (x, (big, *more)) in enumerate(zip(xs, figs)):
            more = [t for t in more if t.strip()]
            shape = self._text(Box(x, box.y, w, first, box.rtl), [big], size, self.deck._reads(MAIN) if k in results else INK, True, name="Figure")
            label = self._text(Box(x, box.y + first, w, 0.3, box.rtl), more, MIN, name="Figure label", space=1) if more else None
            tall = [_lines(t, MIN, w, not i) * _high(MIN) for i, t in enumerate(more)]
            for i, par in enumerate(label.text_frame.paragraphs if more else []):
                for run in par.runs:                                               # what it is in bold, and softer what it rests on
                    run.font.bold = not i or run.font.bold
                    if i:
                        run.font.color.theme_color = self.deck._reads(TC.ACCENT_6)
            rows.append((shape, label, first + sum(tall) + max(0, len(more) - 1) / 72))
        for k, (sign, *_) in before.items():
            if 0 < k < n:
                at = (box.x + box.w - step if box.rtl else box.x) if under else xs[k] + w if box.rtl else xs[k] - step
                marks.append((k, self._text(Box(at, box.y, step, _high(TITLE), box.rtl), [sign], TITLE, self.deck._reads(TC.ACCENT_6), align=PP_ALIGN.CENTER,
                                            anchor=MSO_ANCHOR.MIDDLE, name="Figure sign")))
        most = max(r[2] for r in rows)
        highs, air, grow = [r[2] if under else most for r in rows], 0.5 * GAP, 2.2 if column else 1.4 if upright else 1.0

        def high(step, grown=1.0):
            return grown * sum(highs) + air * (n - 1) if under else most

        def put(step, y, h):
            grown = max(1.0, min(grow, (h - air * (n - 1)) / sum(highs)))
            tall = [grown * x for x in highs]
            ys = [y + sum(tall[:k]) + air * k if under else y for k in range(n)]
            for (big, label, _), at, own in zip(rows, ys, highs):
                _down([big], at, first)
                _down([label] if label is not None else [], at + first, own - first)
            for k, sign in marks:                                                  # in the line of the figures
                _down([sign], ys[k] + (first - _high(TITLE)) / 2, _high(TITLE))
            return high(step, grown)
        self._add("the headline figures", box, [x for r in rows for x in r[:2] if x is not None] + [x for _, x in marks], high, put,
                  (lambda step: high(step, grow)) if grow > 1 else None)
        self.parts[-1].sum = "=" in signs

    # --------------------------------------------------------------------------------------------------- tables
    def _scored(self, box, opts, rows, title, picked, weights):
        """The table of compare(weights=..): the options one below the other, the best first, each mark on a tint as strong as it is high."""
        try:
            parts = [float(str(w).strip().rstrip("%")) for w in weights]
        except ValueError:
            parts = []
        if len(parts) != len(rows) or not all(math.isfinite(w) and w >= 0 for w in parts) or not sum(parts):
            raise ValueError(f"compare needs a weight for each of its {len(rows)} rows, in their order, such as weights=[60, 40] for two")
        marks = []
        for r in rows:
            try:
                got, = self._plotted("compare", opts, {str(r[0]): r[1:]}, "", "").values()
            except ValueError:
                got = [None]
            if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in got):
                raise ValueError(f'compare with weights works out a score, and "{_one_line(r[0])}" has an answer that is no mark: give each from 1 to 10, such as ("Cost", 8, 4)')
            marks.append(got)
        whole = sum(parts)
        shares = [100 * w / whole for w in parts]
        shown = [f"{w:.{0 if all(abs(x - round(x)) < 0.05 for x in shares) else 1}f}%" for w in shares]
        if 80 <= whole <= 120 and abs(whole - 100) > 0.05:             # meant as percentages; 3, 2 and 1 are not
            self._remark(f"the weights add up to {whole:g} and not to 100: the table shows them as {', '.join(shown)}")
        highest = [max(got) for got in marks]
        if min(map(min, marks)) < 0 or max(highest) > 10 >= min(highest):
            self._remark("the marks do not stand on one scale, so the scores say little: give every answer from 1 to 10, the higher the better")
        scores = [sum(w * got[i] for w, got in zip(shares, marks)) / 100 for i in range(len(opts))]
        points = [f"{round(v + 1e-9, 1):.1f}" for v in scores]
        order = sorted(range(len(opts)), key=lambda i: (-float(points[i]), i != picked, -scores[i]))
        best = order[0]
        if picked is not None and float(points[picked]) < float(points[best]):
            self._remark(f"{_one_line(opts[picked])} is the pick, and {_one_line(opts[best])} scores higher ({points[best]} against {points[picked]}): say on the page why, or check the marks and weights")
        own = _kit_tongue(self.deck, self.deck._story_title(self), " ".join([title, *(str(r[0]) for r in rows)]))
        weight, score = {"fr": ("Poids", "Note"), "de": ("Gewicht", "Punkte"), "es": ("Peso", "Puntuación"), "ar": ("الوزن", "النتيجة")}.get(own, ("Weight", "Score"))
        comma = _font["tongue"] in _COMMAS or any(re.search(r"\d,\d(?!\d\d)", str(v)) for r in rows for v in r[1:])                 # a writer of 7,5 reads 7,2
        points, shown = ([v.replace(".", ",") for v in vs] if comma else vs for vs in (points, shown))
        grid = [["", *(r[0] for r in rows), score], [weight, *shown, "100%"], *([_Name(opts[i]), *(r[i + 1] for r in rows), points[i]] for i in order)]
        grid = [[_local(str(v)) if isinstance(v, (int, float)) else v for v in r] for r in grid]
        first = min(0.4 * box.w, max(_wide(r[0], TABLE, True) for r in grid) + 0.3)
        each = (box.w - first) / (len(rows) + 1)                         # the marks stand in even columns when their heads fit
        even = each > 0.2 + max(_wide(w, TABLE, True) for v in grid[0] for w in _pieces(v))
        self.table(box, grid, title=title, widths=[first, *[each] * (len(rows) + 1)] if even else None)
        t, column = self.parts[-1].shapes[-1].table, self.parts[-1].column
        low, high = min(map(min, marks)), max(highest)
        loud = order.index(best if picked is None else picked) + 2

        def reads(share):
            behind = self.deck._hex(MAIN, share)
            return _contrast(self.deck._hex(self.deck._on(MAIN, share)), behind) >= 4.6

        def tint(mark, top):
            return 0.08 + (top - 0.08) * ((mark - low) / (high - low) if high > low else 0.5)
        used = {v for got in marks for v in got}                 # a near black house colour is no ground for ink at half, nor for white at a third
        top = next((share for share in (0.55, 0.5, 0.45, 0.4, 0.35, 0.3, 0.25) if all(reads(tint(v, share)) for v in used)), 0.2)
        for i in range(len(grid)):
            for c in range(len(grid[0])):
                cell = t.cell(i, column(c))
                par = cell.text_frame.paragraphs[0]
                if c:
                    cell.margin_left = cell.margin_right = Inches(0.04)
                    par.alignment = PP_ALIGN.CENTER
                color, bold = (MAIN if i == loud else INK), i in (0, loud) or c == len(grid[0]) - 1
                if i == 1:
                    color = self.deck._reads(TC.ACCENT_6)
                if i > 1 and 0 < c < len(grid[0]) - 1:
                    share = tint(marks[c - 1][order[i - 2]], top)
                    cell.fill.solid()
                    self._tone(cell.fill, (MAIN, share))
                    full, left = (colorsys.rgb_to_hls(*(int(code[k:k + 2], 16) / 255 for k in (0, 2, 4)))[2] for code in (self.deck._hex(MAIN), self.deck._hex(MAIN, share)))
                    if full:                                 # a paler green is a calmer one and no turquoise
                        etree.SubElement(cell._tc.tcPr.find(qn("a:solidFill"))[0], qn("a:satMod")).set("val", str(round(100000 * left / full)))
                    color, bold = self.deck._on(MAIN, share), False
                    for side in ("a:lnL", "a:lnR", "a:lnT", "a:lnB") if i > 2 else ("a:lnL", "a:lnR", "a:lnB"):        # the page shows between the tints
                        _rule(cell, side, 38100, "bg1")
                elif not i:
                    _no_rule(cell, "a:lnB")
                elif i == 1:
                    _rule(cell, "a:lnB", 12700, "tx1")
                else:
                    _no_rule(cell, "a:lnB")
                for run in par.runs:
                    run.font.bold, run.font.color.theme_color = bold, self.deck._reads(color) if color == MAIN else color

    def table(self, box, rows, widths=None, total=False, mark=(), size=None, title=""):
        """rows[0] is the header. Columns of figures are set right by themselves. title: what it shows and its unit, when the
        header's first cell does not say it. Two or three figures are better drawn. total=True: the last row is the total. mark: numbers of the rows (header 0) to
        bring out, or their first words, five at most. widths: shares, such as [3, 1, 1]."""
        title, rows, mark = self._said(title), [self._said(list(r)) for r in rows], self._said(mark)
        self.made.append(("table", box, {"title": title, "rows": rows, "mark": mark}))
        rows = [[("" if c is None else c if isinstance(c, _Name) else _local(str(c)) if isinstance(c, float) else WORDS.get(str(c).strip(), str(c))) for c in r] for r in rows]
        nc = max(map(len, rows))
        rows = [r + [""] * (nc - len(r)) for r in rows]
        what = "the table" + f" {(title or rows[0][0])[:40]!r}" * bool(title or rows[0][0])
        mark = [j for j, _ in self._marked(mark, [r[0] for r in rows], what=what, row=1)]
        figs = [c > 0 and _figures([r[c] for r in rows[1:]]) for c in range(nc)]             # the first column names the rows, also when it holds prices or years
        rows = rows[:1] + [[re.sub(r"^(\*\*)?-(?=[\d€$£])", lambda m: (m[1] or "") + "\u2212", v) if figs[c] else v for c, v in enumerate(r)] for r in rows[1:]]
        strong = {0, *mark, *([len(rows) - 1] if total else [])}
        gap = [0.0 if not c else GAP if figs[c - 1] and not figs[c] else 0.5 * GAP for c in range(nc)]     # words after a column of figures
        given, lead, end = widths, 0.0, 0.08 if mark else 0.0       # lead: the column of the numbers; end: the tint of a row reaches past its words
        gap[0] = end

        def shares(size):
            room = box.w - lead
            if given:
                return [room * w / sum(given) for w in given]
            widths = [max(0.5, min(4.5, max(_wide(_plain(r[c]), size, i in strong) for i, r in enumerate(rows)) + 0.08)) + gap[c] + end * (c == nc - 1) for c in range(nc)]
            widest = max((w for w, f in zip(widths, figs) if f), default=0)
            if widest < 0.5 * sum(widths):
                widths = [max(w, 0.8 * widest) if f else w for w, f in zip(widths, figs)]       # figures stand in even columns
            while sum(widths) > room and max(widths) > 1.2:                         # the longest words wrap, dates and names do not
                widths[widths.index(max(widths))] -= 0.05
            return [room * w / sum(widths) for w in widths]

        def fitted(widths, size):
            """(the widths, the word that no column width holds in one piece or ""). A column too narrow for its longest word gets room from the
            others: programs break a figure in the middle, "1,234" over "567"."""
            least, longest = [], ""
            for c in range(nc):
                words = [(_wide(w, size, i in strong), w) for i, r in enumerate(rows) for w in _pieces(r[c])]
                wide, word = max(words, default=(0, ""))
                least.append(wide + 0.02 + gap[c] + end * (c == nc - 1))
                if least[c] > widths[c] + 0.03 and len(word) > len(longest):
                    longest = word
            if not longest:
                return widths, ""
            free = box.w - lead - sum(least)
            if given or free < 0:
                return widths, longest
            more = [max(0.0, w - m) for w, m in zip(widths, least)]
            return [m + free * (x / sum(more) if sum(more) else 1 / nc) for m, x in zip(least, more)], ""

        def fits():
            """The three sizes of type with the widths of their columns, without those at which a word breaks, and the word that breaks at the smallest."""
            ways = [(s, *fitted(shares(like), s)) for s, like in ((TABLE, TABLE), (TABLE_MID, TABLE_MID), (TABLE_MIN, TABLE_MID))]
            good = [w for w in ways if not w[2]] or ways[-1:]
            ways = [w if not w[2] else next(g for g in good if g[0] <= w[0]) if good[-1][0] <= w[0] else good[-1] for w in ways]
            return [w[0] for w in ways], [w[1] for w in ways], ways[-1][2]
        heads, top, head_at = self._head(box, title)
        sizes, cols, broken = fits()                                                # columns fit the size the words have

        def heights(step):
            s, cw = sizes[step], cols[step]
            return [max(_lines(r[c], s, cw[c] - gap[c] - end * (c == nc - 1), i in strong) for c in range(nc)) * _high(s) + s * (0.011 if i else 0.005) for i, r in enumerate(rows)]
        if given and end:                                                           # widths of the script hold its words: where the room beside the tint breaks one more line, the tint ends at the words
            tall = [sum(heights(step)) for step in range(3)]
            end = gap[0] = 0.0
            if all(sum(heights(step)) > x - 0.01 for step, x in enumerate(tall)):
                end = gap[0] = 0.08
        gf = self.slide.shapes.add_table(len(rows), nc, Inches(box.x), Inches(box.y + top(0)), Inches(box.w), Inches(sum(heights(0))))
        gf.name, t = _GRID_TURNED if self.deck.rtl else "Table", gf.table
        across = nc                                                                 # with the column of the numbers

        def column(c):
            """Where column c stands in the file. From right to left the kit turns them itself, so every program starts at the right."""
            return across - 1 - c if self.deck.rtl else c
        pr = t._tbl.tblPr
        pr.set("firstRow", "1")
        pr.set("bandRow", "0")
        pr.find(qn("a:tableStyleId")).text = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"
        for c in range(nc):
            t.columns[column(c)].width = Inches(cols[0][c])
        for i, r in enumerate(rows):
            last = total and i == len(rows) - 1
            for c, val in enumerate(r):
                cell = t.cell(i, column(c))
                sides = gap[c], end * (c == nc - 1)
                cell.margin_left, cell.margin_right = map(Inches, sides[::-1] if self.deck.rtl else sides)
                cell.margin_top = cell.margin_bottom = Inches(0.03)
                cell.vertical_anchor = MSO_ANCHOR.BOTTOM if not i else MSO_ANCHOR.MIDDLE
                par = cell.text_frame.paragraphs[0]
                _fill(par, val, sizes[0], self.deck._reads(MAIN, TINT) if i in mark else INK, i in strong)
                if i in mark:
                    _solid(cell.fill, TINT)
                self._side(par, PP_ALIGN.RIGHT if figs[c] else None)
                _rule(cell, "a:lnB", 12700 if not i else 6350, "tx1" if not i else "accent3") if not last else None
                _rule(cell, "a:lnT", 12700, "tx1") if last else None

        def high(step, table_step=None):
            return top(step) + sum(heights(step if table_step is None else table_step))

        def put(step, y, h, table_step=None):
            table_step = step if table_step is None else table_step
            if broken:
                self.fault(f'{what}: "{_one_line(broken)}" does not fit into its column of {nc} at {TABLE_MIN} points and breaks in the middle: '
                           + ("leave out widths=, " if given else "") + "put the unit in the title, round the figures, or make two tables of it")
            hs = heights(table_step)
            hs = hs[:1] + _evened(hs[1:], h - top(step) - hs[0], sizes[table_step])
            for c, w in enumerate([lead] * bool(lead) + cols[table_step]):
                t.columns[column(c)].width = Inches(w)
            for i, x in enumerate(hs):
                t.rows[i].height = Inches(x)
                for c in range(across):
                    par = t.cell(i, c).text_frame.paragraphs[0]
                    for run in par.runs:
                        run.font.size = Pt(sizes[table_step])
                        if not run.text:
                            par._p.remove(run._r)                               # LibreOffice gives a run without words 18 points
                    for end in par._p.findall(qn("a:endParaRPr")):              # an empty cell is as high as its size of type
                        par._p.remove(end)
                    etree.SubElement(par._p, qn("a:endParaRPr")).set("sz", str(sizes[table_step] * 100))
            head_at(step, y)
            _down([gf], y + top(step), sum(hs))
            return top(step) + sum(hs)

        def most(step, table_step=None):
            table_step = step if table_step is None else table_step
            hs = heights(table_step)
            return top(step) + hs[0] + (len(hs) - 1) * _row_most(hs[1:], sizes[table_step])
        self._add(what, box, [*heads, gf], high, put, most)
        self.parts[-1].table, self.parts[-1].column = True, column

        def number(numbers, there):
            """A narrow first column with the numbers of the marked rows. Circles over the table would stay behind when a row grows."""
            nonlocal cols, lead, sizes, broken, across
            lead, was = 0.4 if W > H else 0.3, column(0)
            sizes, cols, broken = fits()
            grid, first, side = t._tbl.tblGrid, {j: n for n, (j, _) in zip(numbers, there)}, "addnext" if was else "addprevious"
            new = copy.deepcopy(grid[was])
            for ext in new.findall(qn("a:extLst")):
                new.remove(ext)                                  # the id of the column it was copied from
            getattr(grid[was], side)(new)
            across += 1
            for i, tr in enumerate(t._tbl.tr_lst):
                getattr(tr.tc_lst[was], side)(copy.deepcopy(tr.tc_lst[was]))
                cell = t.cell(i, column(0))
                cell.margin_left = cell.margin_right = 0
                for run in cell.text_frame.paragraphs[0].runs:
                    run.text = str(first.get(i, ""))
                cell.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
        if mark:
            self._mark([_plain(r[0]) for r in rows], (), [(i, None) for i in mark], number)

    # --------------------------------------------------------------------------------------------------- charts
    def bars(self, box, names, series, title="", fmt="", mark=(), stacked=False, across=False, split=False, highlight=None):
        """Columns, or bars lying down with across=True. series: {"Budget": [..], "Actual": [..]}; the last one is the one that
        speaks, the others are grey. A series that never changes is a limit (a covenant, a minimum) and is drawn as a dashed line; over two names
        only when its name says so ("Your limit", "Target"). In a stack of columns that
        line is not counted in the total; over two names, and lying down, every series of a stack is a part.
        stacked: True, or "100%" for shares: they are drawn as they are given, and save() says where they do not add up to 100.
        mark: the one the title speaks of, "2025", a series, or ("2025", "Rent") for one bar of a group or one part of a stack; up to five.
        split=True: a small chart for each series, up to twelve, all on one scale. Returns the list of them.
        A range is a pair: {"Value": [(167, 211), (178, 222)], "Offer": [176, 176]}. It lies from the one to the other, and a series
        that never changes is a dashed line across all of them. An offer that is a range itself, "Offer": [(230, 250)] * 4, stands over them and is a band across them.
        What is brought out has the accent, and the others step back to grey."""
        title, names = self._said(title), self._said(list(names))
        if any(isinstance(v, (tuple, list)) for vs in dict(series).values() for v in vs):
            return self._ranges(box, names, dict(series), title, fmt, mark if highlight is None else highlight)
        series = self._plotted("bars", names, series, title, fmt)
        old = highlight is not None                          # the name of mark= in the scripts of before
        mark = self._said(highlight if old else mark)
        self.made.append(("bars", box, {"title": title, "names": list(names), "series": dict(series), "mark": mark, "stacked": stacked, "split": split}))
        if split and len(series) > 1:
            if stacked:
                raise ValueError("p.bars(): split=True gives each series a chart of its own, and a stack holds them in one: give one of the two")
            return self._small_charts(box, "bars", names, series, title, fmt, mark, across=across)
        limits = _limits(series, by_name=stacked and (across or len(names) < 3))
        total = None
        if stacked:
            total, series, limits = self._stack_of(names, series, limits, across)
        given = {total[0]: total[1]} if total else {}        # the figures of the writer, never worked out again
        whole, before = str(stacked).strip() in ("100%", "100") and len(series) - len(limits) > 1, len(self.remarks)
        if whole:
            whole = self._adds_up(names, {n: v for n, v in series.items() if n not in limits})
            if limits and all(abs(sum(v or 0 for v in c) - 100) <= 1.1 for c in zip(*series.values())):
                del self.remarks[before:]                    # nothing is missing: the line is the rest, and that is said already
        T, fmt = XL_CHART_TYPE, fmt or _fits_all(series if whole else {**series, **given})
        say = _writer(fmt) if "{" in fmt else lambda v: _say(fmt, v)
        stacked = stacked and len(series) - len(limits) > 1           # one part is no stack: its figure stands over the bar
        kind = (T.BAR_STACKED if stacked else T.BAR_CLUSTERED) if across else (T.COLUMN_STACKED if stacked else T.COLUMN_CLUSTERED)
        asked = [n for n in series if n not in limits] + limits
        series = {**{n: v for n, v in series.items() if n not in limits}, **{_limit(n, fmt, series[n][0]): series[n] for n in limits}}
        k = len(series) - len(limits)
        heights = [sum(v or 0 for v in c) for c in zip(*list(series.values())[:k])]
        over = stacked and not across and not whole and k > 1 and (bool(given) or len({round(h, 6) for h in heights}) > 1) and all((v or 0) >= 0 for vs in series.values() for v in vs)
        if over:                                         # the height of the whole stack, as a figure over it
            total = total or (next(n for n in ("Total", "Sum", "Grand total") if n not in series), heights)
            series[total[0]] = total[1]
        elif given and not (whole and len({round(v, 6) for v in total[1]}) == 1):                    # shares have 100 at the top, and nobody misses it
            self._remark(f'"{_one_line(total[0])}" is left out, as ' + ("bars that lie down have" if across else "a chart of shares has" if whole else "a stack with a loss in it has")
                         + " no place for it: say it in the text or in a table")
        asked += [total[0]] if total else []                 # it stands on the page, or the writer thinks it does, so it can be marked: the whole column is
        keyed = k > 1 and (not stacked if across else self.deck.rtl and not stacked and not all(TIME.search(str(n)) for n in names))          # their names stand over them in place of a legend
        if across and (mark and not old or limits or keyed):          # what is laid over the bars needs to know where they begin
            names = _names_in_lines(names, 0.4 * box.w - 0.15)
        ch = self._chart(box, kind, names, dict(list(series.items())[:k]) if across else series, title, fmt)
        marks = self._marked(mark, names, asked, [*list(series.values())[:k], *([] for _ in limits), *([total[1]] if total else [])], None if old else 5)
        last = {(None, len(asked) - 1): (max(j for j, v in enumerate(total[1]) if v is not None), None)} if total else {}               # the total as a whole: at its last figure
        brought = [m for m in marks if m not in last]
        marks, brought = ([(m[0], None) if total and m[1] == len(asked) - 1 and m[0] is not None else last.get(m, m) for m in ms] for ms in (marks, brought))
        if across:
            self._room_for_names(ch, names)
        plot, beside = ch.plots[0], ([], [])                 # the numbers of lying bars, and where each stands
        each = 1 if stacked else k                           # bars beside each other. Two of them over a whole page are no wider than they need be
        gap = min(450, max(45 if each == 1 else 60, round(100 * (0.9 * (box.h if across else box.w) / len(names) / ((0.11 if across else 0.2) * min(W, H)) - each))))
        if across and (limits or keyed):                     # no line of a chart stands upright: it is laid over the bars
            if limits:
                told = next(x for x in self._part_of(ch).shapes if x.name == "Chart")._element.nvGraphicFramePr.cNvPr
                told.set("descr", (told.get("descr") + "; " + "; ".join(list(series)[k:]))[:900])
            self._numbers_beside(ch, names, list(series.values())[:k], *beside, gap, say, stacked, {n: vs[0] for n, vs in list(series.items())[k:]})
        elif limits or over:
            _as_lines(ch, len(limits) + over, fmt if over else "")
        _from_zero(ch, series)
        if whole:
            ch.value_axis.maximum_scale = max([whole, *heights])                                    # 101 where the parts were rounded
        plot.gap_width, plot.overlap = gap, 100 if stacked else -5
        peak = max((abs(v) for vs in list(series.values())[:k] for v in vs if v is not None), default=0)
        if k > 1 and not stacked and not across and any(
                _wide(say(vs[i]), LABEL) + _wide(say(ws[i]), LABEL) > 2.2 * box.w / (len(names) * (k + 0.6)) and abs(vs[i] - ws[i]) < 0.08 * peak
                for vs, ws in zip(list(series.values())[:k], list(series.values())[1:k]) for i in range(len(names)) if None not in (vs[i], ws[i])):
            self.fault("figures over the columns run into each other: give the chart a wider box, fewer groups, or lay it down with across=True")
        if k == 1 and not across and any(
                _wide(say(v), LABEL) + _wide(say(w), LABEL) > 2 * box.w / len(names) and abs(v - w) < 0.08 * peak
                for vs in list(series.values())[:1] for v, w in zip(vs, vs[1:]) if None not in (v, w)):
            self.fault("figures over the columns run into each other: write them shorter, such as EUR bn in the title and 9.0, give the chart a wider box, or lay it down with across=True")
        ch.value_axis.visible = False
        if across or self.deck.rtl and not all(TIME.search(str(n)) for n in names):       # read from the right; time keeps its way
            ch.category_axis.reverse_order = True
        rows, points = {i for j, i in brought if j is None}, {(j, i) for j, i in brought if j is not None}
        pick = {j for j, _ in points} if k == 1 else set()
        order = [MAIN] if k == 1 else ([MAIN, MUTED, DARK, _PALE, TC.ACCENT_6, _LIGHT] if stacked else _speaks_last(k))
        order = [order[i % len(order)] for i in range(k)]
        if k > 1 and (rows | points):                        # what matters takes the accents, whole or in one place, and the rest the greys
            loud, quiet = itertools.cycle(_LOUD), itertools.cycle([_PALE, MUTED, TC.ACCENT_6] if k - len(rows) > 1 else [MUTED])
            order = [next(loud if i in rows else quiet) for i in range(k)]
        if k > 1 and points:                                 # each series of which something is brought out has one accent of its own: the one that the legend shows
            told = {i for _, i in points}
            touched = [i for i in range(k) if i not in rows and told & {None, i}]
            free = [c for c in _LOUD if c not in {order[i] for i in rows if i < k}] or list(_LOUD)
            accents = dict(zip(touched[::-1], itertools.cycle(free)))          # the last one speaks here too
            if k == 2 and len(touched) == 2:
                accents[0] = _LIGHT
        inks, tones, thin, bare = [], [], {}, set()                     # bare: columns without a figure over them; for a figure that stands inside its bar; {part: where it is too thin for one}
        for i, s in enumerate(plot.series):
            hue = self.deck._hue(s.name) if k > 1 else None  # a series that is an option keeps that colour in the whole deck
            color = MUTED if pick else order[i] if hue is None else hue
            s.invert_if_negative = False
            own = {j: MAIN for j in pick}
            if k == 1:
                hues = {j: hue for j, hue in enumerate(map(self.deck._hue, names)) if hue is not None}
                color = MUTED if hues else color             # a bar that is no option must not look like one
                own.update(hues)                             # wins over mark: the option keeps its colour
            here = {j: accents[i] for j in range(len(names)) if k > 1 and i not in rows and {(j, i), (j, None)} & points and s.values[j] is not None}
            if here:                                         # a legend shows the colour of the series, so that is the one of what is brought out, and the other bars step back one by one
                back, color = (color, accents[i]) if hue is None else ((color, 0.45), color)          # an option keeps its colour, and is paler elsewhere
                tone = {j: back if j not in here else here[j] if hue is None else color for j, v in enumerate(s.values) if v is not None}
                own = {j: c for j, c in tone.items() if c != color}
            elif hue is not None and k > 1 and points and i not in rows:
                color = (color, 0.45)
            inks.append([self.deck._on(*_shared(own.get(j, color))) for j in range(len(names))])
            tones.append((str(s.name), color))
            self._paint(s.format, color)
            for j, hue in own.items():
                self._paint(s.points[j].format, hue)
            _labels(s, fmt, XL_LABEL_POSITION.CENTER if stacked else XL_LABEL_POSITION.OUTSIDE_END, self.deck._on(*_shared(color)) if stacked else INK)
            least = 0.24 * max(map(abs, heights), default=0) / max(0.5, box.h - 1.3) if stacked and not across else 0
            small = [j for j, v in enumerate(s.values) if v is not None and abs(v) < least]
            if small and max(abs(v) for v in s.values if v is not None) < 1.5 * least:                  # with its figure in one column and without in the next it looks forgotten
                small = [j for j, v in enumerate(s.values) if v is not None]
            if any(s.values[j] for j in small):
                thin[str(s.name)] = [str(names[j]) for j in small if s.values[j]]
            for j, v in enumerate(s.values):
                if j in small:                               # too thin to hold its figure: the table or the text has it
                    _no_label(s, j)
                else:
                    _finer_label(s, j, fmt, s.data_labels.position, inks[i][j] if stacked else INK)
                    if stacked and v and inks[i][j] != self.deck._on(*_shared(color)) and _finer(fmt, v) == fmt:          # a marked part is darker than the others of its series
                        _own_label(s.points[j].data_label, fmt)
                        s.points[j].data_label.font.color.theme_color = inks[i][j]
        if over:                                             # the only part of a column says its figure already
            line = next(p for p in ch.plots if p._element.tag == qn("c:lineChart")).series[-1]
            for j in range(len(names)):
                full = [s for s in plot.series if s.values[j]]
                if len(full) == 1 and str(names[j]) not in thin.get(str(full[0].name), ()) and (total[1][j] is None or _say(fmt, total[1][j]) == _say(fmt, full[0].values[j])):
                    _no_label(line, j)
                    bare.add(j)
        if thin:
            self._remark("the stack has no room for the figures of its thin parts (" + "; ".join(f"{_one_line(n)}: {', '.join(map(_one_line, at[:4]))}{' ..' if len(at) > 4 else ''}" for n, at in list(thin.items())[:4])
                         + "): give the chart more height, join small parts into one, or say the figures in the text")
        if not across and (long := max((n for n in map(str, names) if len(n) > 45 and "\n" not in n), key=len, default="")):
            self._remark(f'names as long as "{" ".join(long.split())[:50]}.." take the height of the columns: lay the chart down with across=True, or shorten them')
        self._part_of(ch).key = tones if keyed else ()
        if (limits or keyed) and not across:
            self._limits_beside(ch, names, list(series.values())[:k + len(limits)], k, stacked)          # the total over a stack is no limit
        if limits and not stacked and not across:
            self._after(self._part_of(ch), lambda b: self._clear_of_limits(ch, names, list(series.values()), k, inks, fmt, b))
        if stacked and not across and not limits:
            self._names_beside(ch, names, list(series.values())[:k], rows | {i for _, i in points}, over)
        if marks and not old:
            bars = list(series.values())
            tops = [total[1][j] if over and j not in bare else None for j in range(len(names))]

            def show(numbers, marks):
                ends = [self._bar_end(bars, k, stacked, j, i, say, tops, across, {x for x, _ in marks}) for j, i in marks]
                if across:
                    beside[0].extend(numbers)
                    beside[1].extend(ends)
                    if not limits and not keyed:
                        self._numbers_beside(ch, names, bars[:k], *beside, plot.gap_width, say, stacked)
                    return
                at_part = [k > 1 and e[1] is not None for e in ends]                                # one bar of a group, one part of a stack
                for pick, put in ((False, lambda *a: self._numbers_over(ch, names, bars, k, *a, stacked)), (True, lambda *a: self._numbers_at(ch, names, bars[:k], *a, plot.gap_width, say, stacked))):
                    if pick in at_part:
                        put([n for n, p in zip(numbers, at_part) if p == pick], [e for e, p in zip(ends, at_part) if p == pick])
            self._mark(names, asked, marks, show, (lambda j, i: (j, -i)) if stacked and not across else lambda j, i: (j, i))
        return ch

    def _stack_of(self, names, series, limits, across):
        """(the total that the writer gives, or None; the series without it; those that are drawn as a line). A flat series over three or more columns
        is a line and not in the sum, unless the writer's own total counts it: then it is a part."""
        if limits and (across or len(names) < 3):
            self._remark(f'"{_one_line(limits[0])}" is drawn as a part of the stack and counts in its height: if it is a limit, leave it out of the series and say it in the text')
            limits = []
        before = len(self.remarks)
        total, parts = self._own_total(names, series)
        if total or not limits:
            return total, parts, []
        del self.remarks[before:]                            # they speak of a sum with the limit in it
        total, parts = self._own_total(names, {n: vs for n, vs in series.items() if n not in limits})
        sums = ", ".join(f"{sum(vs[j] or 0 for vs in [*parts.values(), *(series[n] for n in limits)]):.12g}" for j in range(len(names)))
        one = len(limits) == 1
        self._remark(f'{" and ".join(chr(34) + _one_line(n) + chr(34) for n in limits)} {"never changes, so it is drawn as a line and is" if one else "never change, so they are drawn as lines and are"} not counted in the total of the stack: '
                     f'if {"it is a part" if one else "they are parts"}, give the totals with {"it" if one else "them"} as well, "Total": [{sums}]')
        return total, {n: vs for n, vs in series.items() if n in parts or n in limits}, limits

    def _own_total(self, names, series):
        """((name, figures) of the total that the writer gives for a stack, or None; the parts). It is the total when it is the sum of the others
        within 1% or what rounding does, or more than that, as when small parts are left out. Its figures stand as they are given: where they are not the sum, that is said and nothing is changed."""
        for n in [n for n in series if len(series) > 2 and (_TOTAL_NAME.match(_level(n)) or re.search(r"(?i)\btotals?\W*$", _level(n)))]:
            parts = {m: vs for m, vs in series.items() if m != n}
            _as_long(names, series)
            both = [(str(names[j]), v, sum(vs[j] or 0 for vs in parts.values())) for j, v in enumerate(series[n]) if v is not None]
            unit = 10.0 ** -max((_digits_after(v) for vs in series.values() for v in vs if v is not None), default=0)
            sure = _TOTAL_NAME.fullmatch(_level(n))              # "Total cost" is the sum only when it is as much as the parts
            near = 0.51 * unit * (len(parts) + 1)                # each of them may have been rounded
            say = (lambda v: f"{v:,.6g}" if abs(v) < 1e5 else f"{v:,.0f}")
            off = [f"{say(v)} for {_one_line(name)}, where the parts add up to {say(rest)}" for name, v, rest in both if abs(v - rest) > near]
            if not _TOTAL_NAME.match(_level(n)):                 # "Cost total": who reads the file takes a hidden series of that name for the ground of a bridge
                if both and all(abs(v - rest) <= max(0.011 * abs(rest), near) for _, v, rest in both):
                    self._remark(f'"{_one_line(n)}" is the sum of the other parts and stands on top of them: call it Total, and it stands over the column as its sum')
                continue
            if both and all(abs(v - rest) <= max(0.011 * abs(rest), near) or v > rest > 0 and sure for _, v, rest in both):
                if off:
                    far = any(v - rest > max(0.011 * abs(rest), near) for _, v, rest in both)
                    self._remark(f'"{_one_line(n)}" says {off[0]}' + (f" (and {len(off) - 1} more like it)" if len(off) > 1 else "")
                                 + (": show what is missing as a part of its own, such as Other" if far else ": look at both, or say what is left out"))
                return (n, list(series[n])), parts
            if sure and both and all(v >= max(abs(vs[j] or 0) for vs in parts.values()) for j, v in enumerate(series[n]) if v is not None):
                self._remark(f'"{_one_line(n)}" says {off[0]}, so it is drawn as one more part on top of them: if it is their sum, correct it, and if it is a part, give it a fuller name')
        return None, series

    def _ranges(self, box, names, series, title, fmt, mark):
        """Lying bars from one figure to another. Both ends are real series over each other, the low one on top in the colour of the page,
        so that each end is what the workbook says and "Edit data" moves the bar. The dashed lines are laid over the chart, as a line
        that stands upright is none of the kinds a chart of lying bars can hold."""
        series = {n: [tuple(vs)] * len(names) if len(vs) == 2 != len(names) and not any(isinstance(v, (tuple, list)) for v in vs) else vs for n, vs in series.items()}
        own = [n for n, vs in series.items() if any(isinstance(v, (tuple, list)) for v in vs)]
        same = [n for n in own if len(own) == 2 and len(names) > 1 and None not in series[n] and len({tuple(v) if isinstance(v, (tuple, list)) else v for v in series[n]}) == 1]
        band = same[-1] if same else None
        if band:                                             # what is offered: a row of its own over the others, and a band down across them
            own.remove(band)
            offer = series.pop(band)[0]
            series, names = {n: [offer if n in own else vs[0], *vs] for n, vs in series.items()}, [band, *names]
            mark = [*([mark] if isinstance(mark, str) else mark or ()), band]
        if len(own) > 1:
            raise ValueError(f'p.bars(): "{own[0]}" and "{own[1]}" both hold ranges, and a row has room for one: give each a chart of its own')
        (what,), rows, flat = own, len(names), [n for n in series if n not in own]
        _as_long(names, {what: series[what]})
        for name, v in zip(names, series[what]):
            if v is not None and (not isinstance(v, (tuple, list)) or len(v) != 2 or None in v):
                raise ValueError(f'p.bars(), "{what}" for "{" ".join(str(name).split())}": a range is two figures, (167, 211), or None for a gap')
        drawn = {n: self._plotted("bars", names, {n: [v for v in series[n] if v is not None]}, title, fmt) for n in flat}
        limits = {n: vs for got in drawn.values() for n, vs in got.items()}
        for n, vs in limits.items():
            if not vs or len(set(vs)) > 1:
                raise ValueError(f'p.bars(): "{n}" stands beside ranges, so it is a line across all of them: give it one figure, [176] * {rows}')
        (what, ends), = self._plotted("bars", [n for n in names for _ in (0, 1)], {what: [x for v in series[what] for x in (v or (None, None))]}, title, fmt).items()
        pairs = [None if a is None else (a, b) for a, b in zip(ends[::2], ends[1::2])]
        mark = self._said(mark)
        self.made.append(("bars", box, {"title": title, "names": list(names), "series": {what: pairs, **limits}, "mark": mark, "stacked": False, "split": False}))
        lows, highs = ([None if v is None else end(v) for v in pairs] for end in (min, max))
        for name, v in zip(names, pairs):
            if v and v[0] == v[1]:
                self.fault(f'the range of "{" ".join(str(name).split())}" starts and ends at {v[0]:g}: give both of its ends')
        limits = {n: float(vs[0]) for n, vs in limits.items()}
        own_fmt, fmt = fmt, fmt or _fits_all({"": [v for v in [*lows, *highs, *limits.values()] if v is not None]})
        for k, finer in enumerate(("#,##0.0", "#,##0.00", "#,##0.000")):                                # 162.5 to 163.2 is no range from 163 to 163
            if not own_fmt and _places(fmt) <= k and any(v and v[0] != v[1] and len({math.floor(x * 10 ** k + 0.5) for x in v}) == 1 for v in pairs):
                fmt = finer
        say = _writer(fmt) if "{" in fmt else lambda v: _say(_finer(fmt, v), v)
        arab = bool(re.search(r"[\u0600-\u06ff]", str(what)))
        names = _names_in_lines(names, 0.4 * box.w - 0.15)
        said = [f"{what}{'، ' if arab else ', '}{x}" for x in (("الأعلى", "الأدنى") if arab else ("high", "low"))]
        ch = self._chart(box, XL_CHART_TYPE.BAR_CLUSTERED, names, {said[0]: highs, said[1]: lows}, title, fmt, legend=False)
        part, plot, va = self._part_of(ch), ch.plots[0], ch.value_axis
        frame = next(x for x in part.shapes if x.name == "Chart")
        if limits:
            told = frame._element.nvGraphicFramePr.cNvPr
            told.set("descr", (told.get("descr") + "; " + "; ".join(f"{n}: {v:g}" for n, v in limits.items()))[:900])
        self._room_for_names(ch, names)
        marks = self._marked(mark, names, [what, *limits], [highs])
        plot.gap_width, plot.overlap = 70, 100
        va.visible, va.crosses = False, XL_AXIS_CROSSES.MINIMUM
        ch.category_axis.reverse_order = True
        ch.category_axis.format.line.fill.background()
        loud, high, low = {j for j, _ in marks if j is not None}, *plot.series
        inks = [next(c for c in ((MUTED if loud and j not in loud else MAIN), DARK, INK) if not self._swallowed(c)) for j in range(rows)]
        for s, where in ((high, XL_LABEL_POSITION.OUTSIDE_END), (low, XL_LABEL_POSITION.INSIDE_END)):
            s.invert_if_negative = False
            s.format.fill.solid()
            s.format.fill.fore_color.theme_color = PAPER if s is low else inks[0]
            _labels(s, fmt, where, INK)
        for j, color in enumerate(inks):
            _solid(high.points[j].format.fill, color)
        lines, dots = {}, []                                 # the group of each limit, and the circles

        def show(numbers, marks):
            group = self.slide.shapes.add_group_shape()
            group.name = "Marks"
            part.shapes.append(group)
            dots.extend((_number_dot(group.shapes, n, self.deck._on(DARK)), j, i) for n, (j, i) in zip(numbers, marks))

        def place(b):
            for group in lines.values():
                part.shapes.remove(group)
                group._element.getparent().remove(group._element)
            lines.clear()
            ring, gap = _ring() / 72, 0.1
            words = {n: _name_and_figure(n, say(v)) for n, v in limits.items()}
            more = {n: 1.15 * ring * sum(1 for _, j, i in dots if j is None and i == 1 + k) for k, n in enumerate(limits)}
            size = {n: _wide(w, LABEL, True) + 0.05 + more[n] for n, w in words.items()}
            over = max(_high(LABEL), ring if any(more.values()) else 0) + 0.06 if limits else 0.05
            left = min(0.6 * b.w, max((_wide(bit, LABEL) for n in names for bit in str(n).split("\n")), default=0) + 0.15)
            wide, tall = b.w - left - 0.05, b.h - over - 0.05
            at_row = {j: sum(1 for _, x, i in dots if (0 if x is None else x) == j and (x is not None or i == 0)) for j in range(rows)}
            wordy = [(None if v is None else _wide(say(v), LABEL) + gap) for v in highs], [(None if v is None else _wide(say(v), LABEL) + gap) for v in lows]
            held = [(v, w + 1.2 * ring * at_row[j], 1) for j, (v, w) in enumerate(zip(highs, wordy[0])) if v is not None]
            held += [(v, w, -1) for v, w in zip(lows, wordy[1]) if v is not None] + [(v, 0.05, s) for v in limits.values() for s in (1, -1)]
            start, stop = _hold(held, wide, None)
            va.minimum_scale, va.maximum_scale = start, stop
            _pin(ch, left / b.w, over / b.h, wide / b.w, tall / b.h)

            def x(v):
                return (v - start) / (stop - start) * wide
            cuts = [x(v) for v in limits.values()]
            broken = set()                                   # (row, limit): the dashed line leaves a gap for a figure
            tops = {}
            for j, (lo, hi) in enumerate(zip(lows, highs)):
                if hi is None:
                    continue
                room = {}
                for s, v, w, out in ((high, hi, wordy[0][j], 1), (low, lo, wordy[1][j], -1)):
                    beside, inside = sorted((x(v), x(v) + out * w)), sorted((x(v), x(v) - out * w))
                    cut = [k for k, c in enumerate(cuts) if beside[0] - 0.03 < c < beside[1] + 0.03]
                    free = w + sum(room.values()) <= x(hi) - x(lo) and not any(inside[0] - 0.03 < c < inside[1] + 0.03 for c in cuts)
                    inner = bool(cut) and free
                    if inner:
                        room[out] = w
                    elif cut:
                        broken.update((j, k) for k in cut)
                    lab = s.points[j].data_label
                    lab.position = (XL_LABEL_POSITION.INSIDE_END if out > 0 else XL_LABEL_POSITION.OUTSIDE_END) if inner else XL_LABEL_POSITION.OUTSIDE_END if out > 0 else XL_LABEL_POSITION.INSIDE_END
                    _own_label(lab, _finer(fmt, v))
                    lab.font.color.theme_color = self.deck._on(inks[j]) if inner else INK
                tops[j] = x(hi) + (0.04 if 1 in room else wordy[0][j])
            if band:
                foot = tall / rows * (0.5 + 0.5 / (1 + plot.gap_width / 100))                             # of the bar of the offer
                lines[band] = sheet = self._plain_shape(MSO_SHAPE.RECTANGLE, Box(b.x + left + x(lows[0]), b.y + over + foot, x(highs[0]) - x(lows[0]), tall - foot), MAIN, "Band")
                etree.SubElement(sheet._element.spPr.find(qn("a:solidFill"))[0], qn("a:alpha")).set("val", "22000")
                part.shapes.append(sheet)
            spots = sorted((x(v), n) for n, v in limits.items())
            if sum(size.values()) > b.w:
                self.fault(f"the names of the lines ({', '.join(limits)}) don't fit side by side over the chart: shorten them or draw fewer")
            for (c, n), to in zip(spots, _side_by_side([(c, size[n]) for c, n in spots], -left, wide + 0.05)):
                group = lines[n] = self.slide.shapes.add_group_shape()
                group.name = f"{n} line"
                part.shapes.append(group)
                k, row, foot = list(limits).index(n), tall / rows, 0.0
                for j in [*(j for j in range(rows) if (j, k) in broken), rows]:                          # from gap to gap
                    end = tall if j == rows else (j + 0.5) * row - 0.6 * _high(LABEL)
                    if end - foot > 0.02:
                        _hairline(group.shapes, b.x + left + c, b.y + over + foot, b.x + left + c, b.y + over + end, True)
                    foot = (j + 0.5) * row + 0.6 * _high(LABEL)
                own_wide = size[n] - more[n]
                near = b.x + left + to - size[n] / 2
                self._tag(group.shapes, Box(near, b.y, own_wide, _high(LABEL)), words[n], True).name = "Limit"
                for q, (dot, *_) in enumerate(d for d in dots if d[1] is None and d[2] == 1 + k):
                    _place(dot, Box(near + own_wide + 1.15 * ring * q, b.y + (_high(LABEL) - ring) / 2, ring, ring))
                group._element.recalculate_extents()
            for dot, j, i in dots:
                if j is None and i:
                    continue
                j = 0 if j is None else j
                at = tops[j] + 0.03
                while any(at - 0.04 < c < at + ring + 0.04 for c in cuts):                            # past the line, not on it
                    at = min(c for c in cuts if at - 0.04 < c < at + ring + 0.04) + 0.05
                _place(dot, Box(b.x + left + at, b.y + over + (j + 0.5) * tall / rows - ring / 2, ring, ring))
                tops[j] = at + ring
            if dots:
                next(x for x in part.shapes if x.name == "Marks")._element.recalculate_extents()
        self._after(part, place)
        if marks:
            self._mark(names, [what, *limits], marks, show)
        return ch

    def _adds_up(self, names, series):
        """What the shares of each column add up to, 100 or 1, and 0 when they do not, which is said. No share is ever changed: 45 of 90 may be a
        rest left out, and 70 of 155 an answer that many gave beside others."""
        _as_long(names, series)
        below = next((n for n, vs in series.items() if any(v is not None and v < 0 for v in vs)), None)
        if below is not None:
            self.fault(f'"{_one_line(below)}" is below zero, and parts below zero make no whole: use stacked=True, which draws them under the line')
            return 0
        sums = [sum(v or 0 for v in c) for c in zip(*series.values())]
        empty = [_one_line(n) for n, x in zip(names, sums) if not x]
        if empty:
            self._remark(f"{', '.join(empty[:4])} has no amounts, so its column stays empty: leave it out, or say why")
        held = next((to for to in (100, 1) if any(sums) and all(abs(x - to) <= 0.011 * to for x in sums if x)), 0)
        if any(sums) and not held:
            to = 1 if max(sums) <= 2 else 100
            off = [f"{_one_line(n)}: {x:.6g}" for n, x in zip(names, sums) if x and abs(x - to) > 0.011 * to]
            self._remark(f"the parts of the shares do not add up to {to} ({', '.join(off[:4])}{' ..' if len(off) > 4 else ''}), and are drawn as they are given: correct them, or show what is missing "
                         'as a part of its own, such as "Other". If they are amounts, divide each by its sum')
        return held

    def line(self, box, names, series, title="", fmt="", low=None, mark=(), split=False):
        """Lines over time; the last series is the one that speaks and the last point of each is labelled. A series that never
        changes is a limit, drawn dashed; over two names only when its name says so. low: where the axis starts, when it should not be worked out from the figures.
        mark: what the title speaks of: a line, "2024", or ("2024", "Leeds") for one point of one line; up to five.
        split=True: a small chart for each line, up to twelve, all on one scale. Returns the list of them."""
        title, names = self._said(title), self._said(list(names))
        series = self._plotted("line", names, series, title, fmt)
        mark = self._said(mark)
        self.made.append(("line", box, {"title": title, "names": list(names), "series": dict(series), "mark": mark, "split": split}))
        if split and len(series) > 1:
            return self._small_charts(box, "line", names, series, title, fmt, mark, low=low)
        limits, fmt = _limits(series), fmt or _fits_all(series)
        asked = limits + [n for n in series if n not in limits]
        series = {**{_limit(n, fmt, series[n][0]): series[n] for n in limits}, **{n: v for n, v in series.items() if n not in limits}}
        ch = self._chart(box, XL_CHART_TYPE.LINE, names, series, title, fmt)
        marks = self._marked(mark, names, asked, [*([] for _ in limits), *list(series.values())[len(limits):]])
        va = ch.value_axis
        va.has_major_gridlines = True
        va.major_gridlines.format.line.color.theme_color = TINT
        va.format.line.fill.background()
        va.tick_labels.number_format, va.tick_labels.number_format_is_linked = _minus(fmt), False
        flat = [v for vs in series.values() for v in vs if v is not None]
        if flat:
            va.minimum_scale, va.maximum_scale, va.major_unit = _axis(min(flat), max(flat), fmt, low)
            if all(float(f"{x * _times_100(fmt):.6g}").is_integer() for x in (va.minimum_scale, va.major_unit)):
                va.tick_labels.number_format = _minus(re.sub(r"0\.0+", "0", fmt))          # 8x beside the line, not 8.0x
            va.crosses = XL_AXIS_CROSSES.MINIMUM if va.minimum_scale > 0 else va.crosses
        k = len(series) - len(limits)
        order = [INK] * len(limits) + _speaks_last(k)
        rows, points = {i for j, i in marks if j is None}, {(j, i) for j, i in marks if j is not None}
        named = rows | {i for _, i in points if i is not None}
        if named - set(range(len(limits))):                  # these lines are what matters, whole or at one point: they take the accents, the rest one grey
            loud = itertools.cycle([MAIN, DARK, _LIGHT])
            order = [INK if i < len(limits) else next(loud) if i in named else MUTED for i in range(len(series))]
        if k >= 6 and not rows - set(range(len(limits))):
            self._remark(f"{k} lines can't be told apart: split=True gives each a chart of its own, or mark= the two that matter and leave the others grey")
        inks = []
        for i, s in enumerate(ch.plots[0].series):
            hue = self.deck._hue(s.name) if i >= len(limits) else None
            color = order[i % len(order)] if hue is None else hue
            color = next((c for c in (color, DARK) if not self._swallowed(c)), INK)         # a line has no outline that could save it
            s.smooth = False
            s.format.line.width = Pt(2.75)
            self._tone(s.format.line, color)
            _dots_between_gaps(s, color, self._tone)
            for j in range(len(names)):
                if ((j, i) in points or (j, None) in points and i >= len(limits)) and s.values[j] is not None:
                    dot = s.points[j].marker
                    dot.style, dot.size = XL_MARKER_STYLE.CIRCLE, 9
                    dot.format.fill.solid()
                    self._tone(dot.format.fill, color)
                    dot.format.line.fill.background()
            if i < len(limits):
                _dashed(s)
            inks.append(color)
        loud = rows | {i for _, i in points if i is not None}
        boxes = self._line_ends(ch, names, list(series.values()), len(limits), fmt, inks, loud or {len(series) - 1}, bool(rows)) if flat else lambda *_: []
        if marks:
            lines = list(series.values())
            self._mark(names, asked, marks, lambda numbers, there: self._numbers_near(ch, names, lines, numbers, there, len(limits), boxes, lambda v: _say(fmt, v)),
                       lambda j, i: (j, -(lines[i][min(j, len(names) - 1)] or 0) if i >= 0 else 0))
        return ch

    def _small_charts(self, box, what, names, series, title, fmt, mark, across=False, low=None):
        """A chart for each series under its own name, side by side and one under the other, all from one scale. What is measured stands
        once over them and, for who reads the file by machine, as the title of each hidden axis."""
        _as_long(names, series)
        lying, lines, n, fmt = across and what == "bars", what == "line", len(series), fmt or _fits_all(series)
        said, every, gap = [str(x) for x in series], list(series.values()), 0.75 * GAP
        heads, top, head_at = self._head(box, title, "Chart title")
        if not title:
            self.fault('nobody can tell what the charts show: give them title="EBITDA by site, € million"')
        if n > 12:
            self.fault(f"{n} small charts are more than one page can show: take the twelve that matter, or two pages")

        def shape(c):                                        # how far charts of this many columns are from the best proportions
            rows = math.ceil(n / c)
            w, h = (box.w - gap * (c - 1)) / c, (box.h - top(0) - gap * (rows - 1)) / rows - 0.35
            return abs(math.log(max(0.05, w / max(0.05, h)) / 1.5)) + (rows * c - n) / n + 5 * (w < 1.7)
        per = min(range(1, min(4, n) + 1), key=shape)
        rows = math.ceil(n / per)
        cells = [b for _ in range(rows) for b in box.cols(*[1] * per, gap=gap)][:n]
        cw, size = cells[0].w, LABEL + 2
        if lying:
            names = _names_in_lines(names, 0.45 * cw - 0.12)
        if cw < 1.7:
            self.fault("the small charts are too narrow to read: give them a wider box")
        small, frames, kind = [], [], XL_CHART_TYPE.LINE if lines else XL_CHART_TYPE.BAR_CLUSTERED if lying else XL_CHART_TYPE.COLUMN_CLUSTERED
        tall = max(_lines(x, size, cw - 0.35, True) for x in said) * _high(size)
        for b, x, vs in zip(cells, said, every):
            small.append(self._text(Box(b.x, box.y, cw, tall, box.rtl), [x], size, INK, True, name="Heading"))
            frames.append(self._new_chart(Box(b.x, box.y, cw, 1), kind, names, {x: vs}, f"{x}: {title}"))
        made = [f.chart for f in frames]
        least = lambda step: top(step) + rows * (tall + (0.24 * sum(1 + n.count("\n") for n in names) if lying else 0.95)) + gap * (rows - 1)        # noqa: E731
        most = lambda step: top(step) + rows * (tall + max(1.6, 1.2 * cw)) + gap * (rows - 1)                            # noqa: E731
        self._add(f"the charts {str(title)[:40]!r}", box, [*heads, *small, *frames], least, lambda *_: 0.0, most, flex=True)
        part = self.parts[-1]
        marks = self._marked(mark, names, list(series), every)
        whole, points = {i for j, i in marks if j is None}, {(j, i) for j, i in marks if j is not None}
        flat = [v for vs in every for v in vs if v is not None]
        wide = [_wide(_say(_finer(fmt, v), v), LABEL) for v in flat]
        start = _axis(min(flat), max(flat), fmt, low)[0] if lines and flat else 0
        for i, (ch, vs) in enumerate(zip(made, every)):
            s, va = ch.plots[0].series[0], ch.value_axis
            _unseen_title(va, title)
            va.visible = False
            if lying or self.deck.rtl and not all(TIME.search(str(x)) for x in names):
                ch.category_axis.reverse_order = True
            hue = self.deck._hue(said[i])
            loud = MAIN if hue is None else hue
            own = {j for j in range(len(names)) if (j, i) in points or (j, None) in points}
            color = loud if hue is not None or i in whole or not marks or lines and own else MUTED
            if lines:
                s.smooth = False
                s.format.line.width = Pt(2.25)
                self._tone(s.format.line, color if not self._swallowed(color) else INK)
                _dots_between_gaps(s, color if not self._swallowed(color) else INK, self._tone)
                for j in own:
                    if vs[j] is not None:
                        dot = s.points[j].marker
                        dot.style, dot.size = XL_MARKER_STYLE.CIRCLE, 8
                        dot.format.fill.solid()
                        self._tone(dot.format.fill, color)
                        dot.format.line.fill.background()
            else:
                s.invert_if_negative, ch.plots[0].gap_width = False, 45
                self._paint(s.format, color)
                for j in own:
                    self._paint(s.points[j].format, loud)
                _labels(s, fmt, XL_LABEL_POSITION.OUTSIDE_END, INK)
        dots = []                                            # (circle, the chart it stands over, how many stand there before it)

        def show(numbers, marks):
            group = self.slide.shapes.add_group_shape()
            group.name = "Marks"
            part.shapes.append(group)
            for x, (_, i) in zip(numbers, marks):
                dots.append((_number_dot(group.shapes, x, self.deck._on(DARK)), i or 0, sum(1 for _, at, _ in dots if at == (i or 0))))

        def write(ch, vs, room):
            """The figures: at all bars where they fit, else at the first and the last and at what is marked, as at a line."""
            s, there = ch.plots[0].series[0], [j for j, v in enumerate(vs) if v is not None]
            i = made.index(ch)
            chosen = {*there[:1], *there[-1:], *(j for j, at in points if at in (None, i))} if lines or not lying and max(wide, default=0) + 0.04 > room else set(there)
            for j in there:
                if j not in chosen:
                    if not lines:
                        _no_label(s, j)
                    continue
                if lines:
                    lab, near = s.points[j].data_label, [vs[x] for x in there if abs(there.index(x) - there.index(j)) == 1]
                    lab.position = (XL_LABEL_POSITION.RIGHT if j == there[-1] else XL_LABEL_POSITION.LEFT if j == there[0]             # clear of the line itself
                                    else XL_LABEL_POSITION.BELOW if near and sum(near) / len(near) > vs[j] else XL_LABEL_POSITION.ABOVE)
                    _own_label(lab, _finer(fmt, vs[j]), j == there[-1])
                else:
                    _finer_label(s, j, fmt, XL_LABEL_POSITION.OUTSIDE_END, INK)
        for ch, vs in zip(made, every):
            write(ch, vs, 0.95 * cw / max(1, len(names)))

        def put(step, y, h):
            head_at(step, y)
            h = max(h, least(step))
            row = (h - top(step) - gap * (rows - 1)) / rows
            for i, (b, text, frame) in enumerate(zip(cells, small, frames)):
                at = y + top(step) + i // per * (row + gap)
                _down([text], at, tall)
                _down([frame], at + tall, row - tall)
            high = row - tall
            if lying:
                left = min(0.6 * cw, max((_wide(bit, LABEL) for x in names for bit in str(x).split("\n")), default=0) + 0.12)
                spot, long, room = (left, 0.02, cw - left - 0.02, high - 0.04), cw - left - 0.02, max(wide, default=0) + 0.1
            else:
                under, _ = _names_under(names, (cw - 0.1) / max(1, len(names)))
                side = max(0.03, 1.1 * max(wide, default=0) + 0.1 - cw / max(1, len(names)) / 2) if lines else 0.02
                spot = side, 0.03, cw - 2 * side, high - (under or 2) * _high(LABEL) - 0.12
                long, room = spot[3], _high(LABEL) + 0.08 if not lines or any(0 < j < len(names) - 1 for j, _ in points) else 0.55 * _high(LABEL)
            floor = [(v, room, -1) for v in flat if v < 0 or lines]
            scale = _hold([(v, room, 1) for v in flat if v >= 0 or lines] + floor, long, None if lines else 0.0, start if lines else None) if flat else (0.0, 1.0)
            for ch in made:
                _pin(ch, spot[0] / cw, spot[1] / high, spot[2] / cw, spot[3] / high)
                ch.value_axis.minimum_scale, ch.value_axis.maximum_scale = scale
                if lines and flat and min(flat) >= 0:
                    ch.value_axis.crosses = XL_AXIS_CROSSES.MINIMUM
                if not lying:
                    _write_under(ch, names, spot[2])
            for dot, i, before in dots:
                ring = 0.95 * _ring() / 72
                along = min(_wide(said[i], size, True), cw - ring - 0.06) + 0.08 + before * 1.15 * ring
                x = cells[i].x + (cw - along - ring if box.rtl else along)
                _place(dot, Box(x, small[i].top / 914400 + (_high(size) - ring) / 2, ring, ring))
            if dots:
                part.shapes[-1]._element.recalculate_extents()
            return h
        part.put = put
        put(0, box.y, box.h)
        if marks:
            self._mark(names, said, marks, show, lambda j, i: (i, j))
        return made

    def _line_ends(self, ch, names, lines, limits, fmt, inks, loud, quiet):
        """Each line says its name and its last figure where it ends, in place of a legend. loud: the lines that speak, in bold. quiet: when
        not all names fit, the grey lines may go without. When those that speak do not fit either, there is a legend and the last figures.
        Returns boxes(low, high, wide, tall): where the words stand on a plot area of that size, for what has to keep clear of them."""
        part, va, drawn = self._part_of(ch), ch.value_axis, list(ch.plots[0].series)
        said, label, top = [str(s.name) for s in drawn], _high(LABEL), va.maximum_scale
        last = [max((j for j, v in enumerate(vs) if v is not None), default=None) for vs in lines]
        words = [said[i] if i < limits else _name_and_figure(said[i], _say(_finer(fmt, lines[i][j]), lines[i][j])) if j is not None else "" for i, j in enumerate(last)]
        size = [_wide(w, LABEL, i in loud) + 0.1 for i, w in enumerate(words)]
        now = {}                                             # {line: (where its words stand, how far they are moved up)}

        def spot(i, j, low, high, wide, tall):
            return (j + 0.5) * wide / len(names), (lines[i][j] - low) / (high - low) * tall

        def runs(low, high, wide, tall):
            return [[spot(i, j, low, high, wide, tall) for j, v in enumerate(vs) if v is not None] for i, vs in enumerate(lines)]

        def boxes(low, high, wide, tall):
            out = []
            for i, (where, up) in now.items():
                (x, y), w = spot(i, last[i], low, high, wide, tall), (size[i] if named else _wide(_say(fmt, lines[i][last[i]]), LABEL, True) + 0.1)
                if where == XL_LABEL_POSITION.RIGHT:
                    x, y = x + 0.08 + w / 2, y + up
                else:
                    y += (label / 2 + 0.08) * (-1 if where == XL_LABEL_POSITION.BELOW else 1)
                out.append((x - w / 2, y - label / 2, x + w / 2, y + label / 2))
            return out

        def ends(those, low, high, wide, tall):
            """{line: (where, up)} with the names beside the last points, those of lines that end earlier where they are clear of the others."""
            full = sorted((spot(i, last[i], low, high, wide, tall)[1], i) for i in those if last[i] == len(names) - 1)
            out = {i: (XL_LABEL_POSITION.RIGHT, to - mid) for (mid, i), to in zip(full, _side_by_side([(mid, 1.05 * label) for mid, _ in full], 0, tall))}
            for i in those:
                if i not in out:
                    x, y = spot(i, last[i], low, high, wide, tall)
                    others = [r for n, r in enumerate(runs(low, high, wide, tall)) if n != i]

                    def clear(way):
                        mid = (x + 0.08 + size[i] / 2, y) if way == XL_LABEL_POSITION.RIGHT else (x, y + (label / 2 + 0.08) * (1 if way == XL_LABEL_POSITION.ABOVE else -1))
                        return round(min((_from_run((mid[0] + at * size[i], mid[1]), r) for r in others for at in (-0.5, -0.25, 0, 0.25, 0.5)), default=9), 2)
                    out[i] = max((XL_LABEL_POSITION.RIGHT, XL_LABEL_POSITION.ABOVE, XL_LABEL_POSITION.BELOW), key=clear), 0.0
            return out

        def write(i, where, up, b, name):
            j = last[i]
            lab = drawn[i].points[j].data_label
            lab.position = where
            _own_label(lab, _finer(fmt, lines[i][j]), i in loud or not name)
            if name or up:
                _name_label(lab, i >= limits, -up / b.h, said[i] if name else "")
            if name:
                lab.font.color.theme_color = self.deck._reads(MAIN) if inks[i] == MAIN else INK

        def by_key(b):
            """A legend, and the last figure of each line over or under its end."""
            _unpin(ch)
            _write_under(ch, names, b.w - 0.4)
            if len(lines) > 1:
                self._legend(ch, said, b.w)
            moving = [i for i in range(limits, len(lines)) if last[i] is not None]
            high, low = va.maximum_scale, va.minimum_scale
            at_end = sorted((lines[i][last[i]], i) for i in moving)
            near = {n for (v, m), (w, o) in zip(at_end, at_end[1:]) if w - v < 0.12 * (high - low) for n in (m, o)}
            _, tall = self._plot_size(ch, names, b)
            mids = [((v - low) / (high - low) * tall, label) for v, _ in at_end]
            ground = [i for (_, i), (mid, _) in zip(at_end[:1], mids) if mid < label + 0.05]          # under its end stand the names of the axis
            beside = {i: (XL_LABEL_POSITION.RIGHT, to - mid) for (_, i), (mid, _), to in zip(at_end, mids, _side_by_side(mids, 0, tall))} if len(near) > 2 or ground else {}
            for i in moving:
                v = lines[i][last[i]]
                falls = last[i] and v < next((x for x in reversed(lines[i][:last[i]]) if x is not None), v)
                under = i == at_end[0][1] if i in near else falls                                  # clear of the line and of the other label
                cut = any(0 <= (vs[0] - v) * (-1 if under else 1) < 0.12 * (high - low) for vs in lines[:limits])          # a limit runs where it would stand
                now[i] = beside[i] if i in beside and (i in near or i in ground) else ((XL_LABEL_POSITION.RIGHT if cut else XL_LABEL_POSITION.BELOW if under else XL_LABEL_POSITION.RIGHT if i in near and i != at_end[-1][1]
                                                                       else XL_LABEL_POSITION.ABOVE), 0.0)
                write(i, *now[i], b, False)

        def place(b, again=False):
            nonlocal named
            if not again:
                va.maximum_scale = top
            low, high = va.minimum_scale, va.maximum_scale
            for s in drawn:
                for old in s._element.findall(qn("c:dLbls")):
                    s._element.remove(old)
            now.clear()
            everyone = [i for i, j in enumerate(last) if j is not None]
            left = max(_wide(_say(fmt, v), LABEL) for v in (low, high)) + 0.12
            for those in [named] if again and named else ([everyone] if len(lines) > 1 else []) + ([[i for i in everyone if i in loud or i < limits]] if quiet else []):
                need = max(size[i] for i in those) + 0.08
                wide = min((b.w - left - need) / (1 - 0.5 / len(names)), b.w - left - 0.05)
                under, _ = _names_under(names, wide / len(names))
                tall = b.h - 0.1 - under * label - 0.15
                got = ends(those, low, high, wide, tall)
                if under and need <= 0.3 * b.w and max(abs(up) for _, up in got.values()) <= 1.3 * label or again and named:
                    named = those
                    now.update(got)
                    ch.has_legend = False
                    _pin(ch, left / b.w, 0.1 / b.h, wide / b.w, tall / b.h)
                    _write_under(ch, names, wide)
                    for i in those:
                        write(i, *got[i], b, True)
                    return
            named = None
            by_key(b)
        named = None                                         # the lines that have their name at their end
        part.again = lambda b: place(b, True)
        self._after(part, place)
        return boxes

    # ------------------------------------------------------------------------------------------- marks on an exhibit
    def _marked(self, mark, names, series=(), values=(), most=5, what="", row=0):
        """What mark= means here, in the order asked for: [(place among the names or None, place among the series or None)]. What is
        not there is a fault with the names there are, and so is a gap: a page that brings out nothing must not pass in silence."""
        def like(t):
            return " ".join(_plain(t).split()).casefold()

        def at(x, among):
            if isinstance(x, bool) or x is None or isinstance(x, (list, tuple)):
                return None
            if x in among:
                return among.index(x)
            for same in (like, lambda t: like(str(t).strip().split("\n")[0])):           # as typed in a hurry, and "Triage" for "Triage\n12% last year"
                hits = [i for i, n in enumerate(among) if same(str(n)) == same(str(x))]
                if hits and (len(hits) == 1 or same is like):
                    return hits[0]
            begin = [i for i, n in enumerate(among) if like(str(x)) and re.match(re.escape(like(str(x))) + r"(?![\w.,%]*\d|\w)", like(str(n)))]          # its first words, "Price free" for "Price free of debt", when one name alone begins so
            return begin[0] if len(begin) == 1 and not isinstance(x, (int, float)) else None

        def pair(x):
            if isinstance(x, (list, tuple)) and len(x) == 2 and series:
                for a, b in (x, x[::-1]):
                    if at(a, names) is not None and at(b, series) is not None:
                        return at(a, names), at(b, series)
            return None

        names, series, what = list(names), list(series), what or self.parts[-1].what
        if mark is None or isinstance(mark, (str, int, float)) or isinstance(mark, tuple) and pair(mark):
            mark = [] if mark is None else [mark]
        out, lost, gaps = [], [], []
        for x in mark:
            said = " ".join(", ".join(map(str, x)).split()) if isinstance(x, (list, tuple)) else " ".join(str(x).split())
            got = pair(x)
            if got is None and at(x, names) is not None:
                got = at(x, names), None
            if got is None and at(x, series) is not None:
                got = None, at(x, series)
            if got is None and isinstance(x, int) and not isinstance(x, bool) and 0 <= x < len(names):
                got = x, None
            if got is None:
                lost.append(f'"{said}"')
            elif (there := [v for i, vs in enumerate(values) if got[1] in (None, i) for v in (vs if got[0] is None else vs[got[0]:got[0] + 1])]) and set(there) == {None}:
                gaps.append(f'"{said}"')
            elif got not in out:
                out.append(got)
        if lost:
            some = [[t for n in among if (t := " ".join(_plain(str(n)).split()))] for among in (names[row:], series)]
            known = " and ".join(", ".join(s[:12]) + (", .." if len(s) > 12 else "") for s in some if s)
            self.fault(f"{what}: mark= names {', '.join(lost)}, and there is no such {'row' if row else 'name'}: it has {known}")
        if gaps:
            self.fault(f"{what}: mark= names {', '.join(gaps)}, where there is no figure: mark one that is there, or say in the text why it is missing")
        if most and len(out) > most:
            self.fault(f"{what} has {len(out)} marks: bring out at most five, the ones the page speaks of")
        return out[:most]

    def _swallowed(self, color):
        """Whether the page swallows a line or a bar of this colour."""
        return _contrast(self.deck._hex(*_shared(color)), self.deck._paper) < 1.6

    def _tone(self, form, color):
        """Gives a fill or a line a colour of the theme, a paler one as (colour, how much of it is left)."""
        color, share = _shared(color)
        to = form.fore_color if hasattr(form, "fore_color") else form.color
        to.theme_color = color
        if share < 1:
            to.brightness = 1 - share
            if _lum(self.deck._paper) <= 0.18:               # paler means nearer to the page: on a dark one not white, and not black either
                light = colorsys.rgb_to_hls(*(int(self.deck._paper[i:i + 2], 16) / 255 for i in (0, 2, 4)))[1]
                to._color._xClr.find(qn("a:lumOff")).set("val", str(round(100000 * (1 - share) * light)))

    def _paint(self, form, color):
        """Fills a bar or a part of one. One that the page would swallow has a thin edge of its own colour, a shade deeper."""
        form.fill.solid()
        self._tone(form.fill, color)
        if self._swallowed(color):
            form.line.width = Pt(0.75)
            form.line.color.theme_color, form.line.color.brightness = _shared(color)[0], -0.25 if _lum(self.deck._paper) > 0.18 else 0.4

    def _bar_end(self, bars, k, stacked, j, i, say, tops, lying=False, others=()):
        """(place among the names, place among the bars or None, where the bar or stack ends, the figure that stands there, its side: 1 or -1,
        and 0 for the line of a limit over standing bars). tops: the total over each stack. others: the columns that have a mark of their own."""
        if i is not None and i >= k and lying:               # a limit across lying bars: beside its name
            return len(bars[i]) - 1, i, bars[i][0], "", 1
        if i is not None and i >= k:                         # a limit over standing ones: on its line, in the column whose end is farthest from it
            highest = [sum(v for v in c if v and v > 0) if stacked else max(v or 0 for v in c) for c in zip(*bars[:k])]
            return max(range(len(highest)), key=lambda x: (abs(highest[x] - bars[i][0]) * (0.5 if x in others else 1), x)), None, bars[i][0], "", 0
        if j is None:                                        # a whole series: at its last bar
            j = max(x for x, v in enumerate(bars[i]) if v is not None)
        here = [vs[j] or 0 for vs in bars[:k]]
        if stacked:
            up, down = sum(v for v in here if v > 0), sum(v for v in here if v < 0)
            return (j, i, up, "" if tops[j] is None else say(tops[j]), 1) if up or not down else (j, i, down, "", -1)
        v = here[i] if i is not None else max(here, key=abs)
        return j, i, v, say(v), -1 if v < 0 else 1

    def _after(self, part, place):
        """place(box) runs after every layout of a chart, with the box that the chart has now: for what must fit its size."""
        put, frame = part.put, next(x for x in part.shapes if x.name == "Chart")

        def both(*asked):
            got = put(*asked)
            place(Box(*(Emu(v).inches for v in (frame.left, frame.top, frame.width, frame.height))))
            return got
        part.put = both
        place(Box(*(Emu(v).inches for v in (frame.left, frame.top, frame.width, frame.height))))          # also in a deck that is never saved

    def _room_for_names(self, ch, names):
        """Beside bars that lie down the programs leave out every second name when the rows are lower than a line, and say nothing."""
        told = (f"{len(names)} rows leave no room for a name beside each bar, and every second one is left out: give the chart more height, show fewer rows, "
                "or put them on two pages or in a table")

        def place(b):
            self.remarks[:] = [r for r in self.remarks if r != told]                       # of the layout before this one
            if len(names) > 2 and sum(str(n).count("\n") + 1 for n in names) * 1.15 * LABEL / 72 > b.h:
                self._remark(told)
        self._after(self._part_of(ch), place)

    def _clear_of_limits(self, ch, names, series, k, inks, fmt, b):
        """A figure over a column goes inside it where the line of a limit would run through it."""
        _, tall = self._plot_size(ch, names, b)
        high = 1.15 * max([0, *(v for vs in series for v in vs if v is not None)])
        for s, vs, ink in zip(ch.plots[0].series, series[:k], inks):
            for own in s._element.findall(qn("c:dLbls") + "/" + qn("c:dLbl")):
                own.getparent().remove(own)                      # of the layout before this one
            for j, v in enumerate(vs):
                _finer_label(s, j, fmt, XL_LABEL_POSITION.OUTSIDE_END, INK)
                if v and v > 0 and any(0 <= (x[0] - v) * tall / high <= 1.8 * _high(LABEL) for x in series[k:]) and v * tall / high > 2 * _high(LABEL):
                    lab = s.points[j].data_label
                    lab.position = XL_LABEL_POSITION.INSIDE_END
                    _own_label(lab, fmt)
                    lab.font.color.theme_color = ink[j]

    def _limits_beside(self, ch, names, series, k, stacked):
        """A limit across standing columns says its name where its line ends, and the line reaches from edge to edge. Where the names do not
        fit they stay in the legend. Without a limit it only makes room for the names of the series over the columns."""
        part, va, turned = self._part_of(ch), ch.value_axis, ch.category_axis.reverse_order
        lines = [s for p in ch.plots if p._element.tag == qn("c:lineChart") for s in p.series if str(s.name) in dict(part.data[1])][:len(series) - k]
        lines, at = zip(*sorted(zip(lines, (vs[0] for vs in series[k:k + len(lines)])), key=lambda x: x[1])) if lines else ((), ())         # from the lowest up, as the names are moved apart
        said, bars = [str(s.name) for s in lines], series[:k]
        ups, downs = ([sum(v for v in c if v and s * v > 0) if stacked else s * max(s * (v or 0) for v in c) for c in zip(*bars)] for s in (1, -1))
        known, group = [str(s.name) for s in ch.plots[0].series], None

        def place(b, axis=True):
            nonlocal group
            if group is not None:
                part.shapes.remove(group)
                group._element.getparent().remove(group._element)
                group = None
            room = min(0.3 * b.w, 0.06 + max((_wide(n, LABEL) for n in said), default=0.0))
            size = [_lines(n, LABEL, room) * _high(LABEL) for n in said]
            key = math.ceil(sum(0.4 + _wide(n, LABEL) for n in known) / b.w) * 1.5 * _high(LABEL) + 0.1 * (max(ups) <= 0) if k > 1 else 0.05         # where all is below zero the line of zero is the top
            wide = b.w - room - 0.08
            under, _ = _names_under(names, wide / len(names))
            tall = b.h - key - under * _high(LABEL) - 0.15
            if not under or max(size, default=0) > 2.1 * _high(LABEL) or any(_wide(w, LABEL) > room for n in said for w in n.split()):
                _unpin(ch)
                _write_under(ch, names, b.w)
                self._legend(ch, known + said, b.w)
                return
            ch.has_legend = False
            if k > 1 and not part.key:
                self._legend(ch, known, b.w)
                for s in lines:
                    _not_in_legend(ch, s._element)
            left = room + 0.08 if turned else 0
            _pin(ch, left / b.w, key / b.h, wide / b.w, tall / b.h)
            _write_under(ch, names, wide)
            if axis:
                label = _high(LABEL) + 0.08
                va.minimum_scale, va.maximum_scale = _hold([(v, label, 1) for v in ups] + [(v, label, -1) for v in downs if v < 0] + [(v, 0.1, 1 if v > 0 else -1) for v in at], tall)
            low, high = va.minimum_scale, va.maximum_scale
            group = self.slide.shapes.add_group_shape()
            group.name = "Names"
            part.shapes.append(group)
            mids, half = [(v - low) / (high - low) * tall for v in at], wide / len(names) / 2
            for i, (mid, to) in enumerate(zip(mids, _side_by_side(list(zip(mids, size)), 0, tall))):
                line = b.y + key + tall - mid
                for x in (left, left + wide - half):                    # the chart draws it from the middle of the first column to that of the last
                    _hairline(group.shapes, b.x + x, line, b.x + x + half, line, True)
                self._tag(group.shapes, Box(b.x + (0 if turned else wide + 0.08), b.y + key + tall - to - size[i] / 2, room, size[i]), said[i], False,
                          PP_ALIGN.RIGHT if turned else PP_ALIGN.LEFT).name = "Series name"          # read with its chart
            if part.key:
                self._key(group.shapes, b, part.key)
            group._element.recalculate_extents()
        part.again = lambda b: group is not None and place(b, False)
        self._after(part, place)

    def _key(self, shapes, b, said):
        """The names of the series over bars, in the order of the bars: what a program makes of the legend of bars that lie down, or that are
        read from the right, is not the same everywhere. said: [(name, colour)]."""
        side, x, y = 0.6 * _high(LABEL), 0.0, b.y
        for name, color in said:
            wide = side + 0.07 + _wide(name, LABEL) + 0.05
            if x and x + wide > b.w:
                x, y = 0.0, y + 1.5 * _high(LABEL)
            at = b.x + b.w - x - side if self.deck.rtl else b.x + x
            square = shapes.add_shape(MSO_SHAPE.RECTANGLE, *(Inches(v) for v in (at, y + 0.2 * _high(LABEL), side, side)))
            square.name = "Series"
            square._element.remove(square._element.find(qn("p:style")))
            square.line.fill.background()
            self._paint(square, color)
            words = wide - side - 0.07
            self._tag(shapes, Box(at - 0.07 - words if self.deck.rtl else at + side + 0.07, y, words, _high(LABEL)), name, align=PP_ALIGN.RIGHT if self.deck.rtl else PP_ALIGN.LEFT).name = "Series name"
            x += wide + 0.2

    def _names_beside(self, ch, names, bars, loud, over):
        """The parts of a standing stack are named beside its last column, each at its height, in place of a legend. Thin parts have
        their names moved apart and a hairline to each. Where the names do not fit, or a part is missing there, the legend stays."""
        part, plot, va = self._part_of(ch), ch.plots[0], ch.value_axis
        said, last, turned = [str(s.name) for s in plot.series], [vs[-1] or 0 for vs in bars], ch.category_axis.reverse_order
        ups, downs = ([sum(v for v in c if v and s * v > 0) for c in zip(*bars)] for s in (1, -1))
        first = va.minimum_scale, va.maximum_scale
        group = None

        def place(b, axis=True):
            nonlocal group
            if group is not None:
                part.shapes.remove(group)
                group._element.getparent().remove(group._element)
                group = None
            room = min(0.3 * b.w, 0.06 + max(_wide(n, LABEL, i in loud) for i, n in enumerate(said)))
            size = [_lines(n, LABEL, room, i in loud) * _high(LABEL) for i, n in enumerate(said)]
            wide = b.w - room - 0.08
            under, _ = _names_under(names, wide / len(names))
            tall = b.h - 0.05 - under * _high(LABEL) - 0.15
            if not all(last) or not under or max(size) > 2.1 * _high(LABEL) or sum(size) > tall or any(_wide(w, LABEL, True) > room for n in said for w in n.split()):
                va.minimum_scale, va.maximum_scale = first
                _unpin(ch)
                _write_under(ch, names, b.w)
                self._legend(ch, self._part_of(ch).legend, b.w)
                return
            ch.has_legend = False
            left = room + 0.08 if turned else 0
            _pin(ch, left / b.w, 0.05 / b.h, wide / b.w, tall / b.h)
            _write_under(ch, names, wide)
            if axis:
                label = _high(LABEL) + 0.08 if over else 0.03
                low, high = _hold([(v, label, 1) for v in ups] + [(v, 0.03, -1) for v in downs if v < 0], tall)
                va.minimum_scale, va.maximum_scale = low, first[1] or high
            low, high = va.minimum_scale, va.maximum_scale
            at, up, down = [], 0.0, 0.0
            for i, v in enumerate(last):                         # the middle of each part, from the foot of the plot
                foot = up if v > 0 else down
                at.append((((foot + v / 2) - low) / (high - low) * tall, i))
                up, down = (up + v, down) if v > 0 else (up, down + v)
            at.sort()
            group = self.slide.shapes.add_group_shape()
            group.name = "Names"
            part.shapes.append(group)
            edge = wide / len(names) * plot.gap_width / 200 / (1 + plot.gap_width / 100)          # from the last column to the end of the plot
            for (mid, i), to in zip(at, _side_by_side([(mid, size[i]) for mid, i in at], 0, tall)):
                y, x = b.y + 0.05 + tall - to, b.x + (0 if turned else wide + 0.08)
                if abs(mid - to) > 0.06:
                    ends = (b.x + left + edge - 0.03, b.x + left - 0.04) if turned else (b.x + wide - edge + 0.03, b.x + wide + 0.04)
                    _hairline(group.shapes, ends[0], b.y + 0.05 + tall - mid, ends[1], y)
                self._tag(group.shapes, Box(x, y - size[i] / 2, room, size[i]), said[i], i in loud, PP_ALIGN.RIGHT if turned else PP_ALIGN.LEFT)
            group._element.recalculate_extents()
        part.legend, part.again = said + ["Total"] * bool(over), lambda b: group is not None and place(b, False)
        self._after(part, place)

    def _tag(self, shapes, b, text, bold=False, align=PP_ALIGN.CENTER):
        """A name laid over a chart: one text box, as high as its words."""
        sh = shapes.add_textbox(*(Inches(v) for v in (b.x, b.y, b.w, b.h)))
        sh.name = "Name"
        tf = sh.text_frame
        tf.word_wrap, tf.vertical_anchor = True, MSO_ANCHOR.MIDDLE
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        _fill(tf.paragraphs[0], text, LABEL, INK, bold)
        self._side(tf.paragraphs[0], align)
        return sh

    def _part_of(self, ch):
        return next(p for p in self.parts for x in p.shapes if x.name == "Chart" and x.chart._chartSpace is ch._chartSpace)

    def _in_chart(self, ch, numbers, places):
        """The numbers of the marks as points of the chart, so that they move with it: each is a line of its own without a line, named
        "1", "2" .., whose one point has the circle and shows the name. Returns tell({number: its height on the axis}), which sets them."""
        names, series = (part := self._part_of(ch)).data
        size = len(names)

        def rows(at):
            return [*series, *((str(n), [at.get(n, 0.0) if x == j else None for x in range(size)]) for n, j in zip(numbers, places))]
        made = parse_xml(_chart_data(names, rows({})).xml_bytes(XL_CHART_TYPE.LINE))
        plot = ch._chartSpace.find(".//" + qn("c:lineChart"))
        plot = _line_plot(ch) if plot is None else plot
        sers = {}
        for n, j, ser in zip(numbers, places, made.findall(".//" + qn("c:ser"))[len(series):]):
            _as_number(ser, j, self.deck._on(DARK))
            old = plot.findall(qn("c:ser"))
            (old[-1] if old else plot.find(qn("c:varyColors"))).addnext(ser)
            sers[n] = ser
            if ch.has_legend:
                _not_in_legend(ch, ser)

        def tell(at):
            at = {n: float(f"{v:.6g}") for n, v in at.items()}
            if at != part.told:
                for n, v in at.items():
                    next(sers[n].iterfind(qn("c:val") + "//" + qn("c:v"))).text = f"{v:.12g}"
                ch.part.chart_workbook.update_from_xlsx_blob(_chart_data(names, rows(at)).xlsx_blob)          # "Edit data" would lose them otherwise
                part.told = at
        part.told = None
        return tell

    def _plot_size(self, ch, names, b):
        """(width, height) of the plot area of a chart in this box, near enough to keep a number clear of a line or a figure."""
        if (pinned := _pinned(ch)):
            return pinned[2] * b.w, pinned[3] * b.h
        key = sum(0.4 + _wide(n, LABEL) for n, _ in self._part_of(ch).data[1]) if ch.has_legend else 0
        under = max((_lines(str(n), LABEL, 0.95 * b.w / max(1, len(names))) for n in names), default=1)
        return b.w, max(0.8, b.h - math.ceil(key / b.w) * 1.5 * _high(LABEL) - min(3, under) * _high(LABEL) - 0.2)

    def _numbers_over(self, ch, names, series, k, numbers, ends, stacked):
        """The numbers of marked columns: over the figure of the bar, or under it where the bar hangs down. The axis grows to hold them."""
        tell, ring, label = self._in_chart(ch, numbers, [e[0] for e in ends]), _ring() / 72, _high(LABEL) + 0.08
        bars, limits = series[:k], [vs[0] for vs in series[k:] if vs and len(set(vs)) == 1]
        tops = [sum(v for v in c if v and v > 0) for c in zip(*bars)] if stacked else [max((v for v in c if v is not None), default=0) for c in zip(*bars)]
        feet = [sum(v for v in c if v and v < 0) for c in zip(*bars)] if stacked else [min((v for v in c if v is not None), default=0) for c in zip(*bars)]

        def place(b):
            _, tall = self._plot_size(ch, names, b)
            there, held = {}, [(v, label, 1) for v in tops] + [(v, label, -1) for v in feet if v < 0] + [(v, 0.1, 1 if v > 0 else -1) for v in limits]
            for n, (j, _, end, figure, side) in sorted(zip(numbers, ends), key=lambda x: not x[1][-1]):
                if not side:                                         # over the line, or on it where a bar stands behind it
                    clear = tops[j] < end
                    there[n] = ((j, 1), end, (0.05 + 0.55 * ring) * clear)
                    held.append((end, 1.15 * ring, 1))
                    continue
                top = max(end, tops[j]) if side > 0 else min(end, feet[j])                        # over the whole group: it stands in its middle
                off = (label if figure else 0.05) + 0.55 * ring + 1.15 * ring * sum(1 for m, *_ in there.values() if m == (j, side))
                there[n] = ((j, side), top, off)
                held.append((top, off + 0.6 * ring, side))
            low, high = _hold(held, tall)
            ch.value_axis.minimum_scale, ch.value_axis.maximum_scale = low, high
            tell({n: top + key[1] * off * (high - low) / tall for n, (key, top, off) in there.items()})
            if part.again:
                part.again(b)                                    # the names beside the stack follow the axis
        self._after(part := self._part_of(ch), place)

    def _numbers_at(self, ch, names, bars, numbers, ends, gap, say, stacked):
        """The number of one part of a stack or one bar of a group, as a circle over the chart: on the edge of the part, or over the figure of
        its bar. A point of the chart always stands in the middle of the group and over the sum, where it speaks of the whole column."""
        part, k, turned = self._part_of(ch), len(bars), ch.category_axis.reverse_order
        group = self.slide.shapes.add_group_shape()
        group.name = "Marks"
        part.shapes.append(group)
        dots = {n: _number_dot(group.shapes, n, self.deck._on(DARK)) for n in numbers}
        thick = 1 / ((1 if stacked else k + 0.05 * (k - 1)) + gap / 100)                          # of a bar, as a share of its column
        va = ch.value_axis

        def place(b):
            label, ring = _high(LABEL), _ring() / 72
            if not _pinned(ch):
                key = math.ceil(sum(0.4 + _wide(s.name, LABEL) for s in ch.plots[0].series) / b.w) * 1.5 * label if ch.has_legend else 0
                under, _ = _names_under(names, (b.w - 0.04) / len(names))
                _pin(ch, 0.02 / b.w, (key + 0.05) / b.h, (b.w - 0.04) / b.w, max(0.5, b.h - key - 0.2 - (under or 2) * label) / b.h)
                _write_under(ch, names, b.w - 0.04)
            left, top, wide, tall = (v * size for v, size in zip(_pinned(ch), (b.w, b.h, b.w, b.h)))
            sums = [[sum(v for v in c if v and s * v > 0) if stacked else s * max((s * v for v in c if v is not None), default=0) for c in zip(*bars)] for s in (1, -1)]
            held = [(v, label + 0.08, s) for s, vs in zip((1, -1), sums) for v in vs if s > 0 or v < 0]
            if not stacked:
                held += [(bars[i][j], label + 0.08 + 1.1 * ring, side) for j, i, _, _, side in ends]
            if va.maximum_scale is None or not stacked:
                low, high = _hold(held, tall)
                va.minimum_scale, va.maximum_scale = min(low, va.minimum_scale or 0), max(high, va.maximum_scale or high)
            low, high = va.minimum_scale or 0, va.maximum_scale

            def y(v):
                return b.y + top + (high - v) / (high - low) * tall
            for n, (j, i, _, _, side) in zip(numbers, ends):
                v, slot = bars[i][j], (len(names) - 1 - j if turned else j)
                if stacked:                                      # the names stand beside the last column, so the circle is on the other edge
                    foot = sum(vs[j] or 0 for vs in bars[:i] if (vs[j] or 0) * v > 0)
                    edge = thick / 2 + min((1 - thick) / 2, 0.45 * ring * len(names) / wide)
                    at, up = 0.5 + (edge if turned else -edge), y(foot + v / 2)
                else:
                    at = thick * (gap / 200 + 1.05 * i + 0.5)
                    at, up = 1 - at if turned else at, y(v) - side * (label + 0.08 + 0.5 * ring)
                x = max(b.x + ring / 2, b.x + left + (slot + at) * wide / len(names))
                _place(dots[n], Box(x - ring / 2, up - ring / 2, ring, ring))
            group._element.recalculate_extents()
        self._after(part, place)

    def _numbers_near(self, ch, names, lines, numbers, marks, limits, labels, say):
        """The numbers of marked points and lines: over or under the point, where no line, figure or other number stands."""
        def alone(i):
            """The last place where a line has most room beside it. Its end is taken where the names stand there."""
            all_, whole = [x for x, v in enumerate(lines[i]) if v is not None], ch.value_axis.maximum_scale - ch.value_axis.minimum_scale
            if ch.has_legend or len(all_) < 2 or len(lines) < 2:
                return all_[-1]

            def room(j):
                off = [vs[j] - lines[i][j] for n, vs in enumerate(lines) if n != i and vs[j] is not None]
                return round(min(0.15 * whole, max(min((d for d in off if d >= 0), default=whole), min((-d for d in off if d <= 0), default=whole))), 9)
            return max(all_[:-1], key=lambda j: (room(j), j))

        def point(j, i):
            if i is not None:
                j = alone(i) if j is None else j
                return j, lines[i][j]
            return j, max(vs[j] for vs in lines[limits:] or lines if vs[j] is not None)
        at = [point(j, i) for j, i in marks]
        tell, ring, va = self._in_chart(ch, numbers, [j for j, _ in at]), _ring() / 72, ch.value_axis
        low, high, unit = va.minimum_scale, va.maximum_scale, va.major_unit

        def place(b):
            wide, tall = self._plot_size(ch, names, b)
            if not _pinned(ch):
                wide -= max(_wide(say(v), LABEL) for v in (low, high)) + 0.1                      # the figures of the axis stand beside it
            for more in range(4):
                top, taken, sure = high + more * unit, [], True

                def spot(j, v):
                    return (j + 0.5) * wide / len(names), (v - low) / (top - low) * tall
                runs = [[spot(j, v) for j, v in enumerate(vs) if v is not None] for vs in lines]
                boxes = labels(low, top, wide, tall)
                for j, v in at:
                    x, y = spot(j, v)
                    best = None
                    for far in (1.15, 1.6, 2.1, 2.7):
                        for side in (1, -1):
                            c = y + side * far * ring
                            free = min([_from_run((x, c), run) for run in runs] + [math.hypot(max(l - x, 0, x - r), max(d - c, 0, c - u)) for l, d, r, u in boxes]
                                       + [math.dist((x, c), o) - ring / 2 for o in taken])
                            free = free if 0.6 * ring <= c <= tall - 0.6 * ring else -1.0
                            if best is None or min(free, 0.6 * ring) > min(best[0], 0.6 * ring) + 0.01:
                                best = free, c
                    sure &= best[0] >= 0.5 * ring
                    taken.append((x, best[1]))
                if sure:
                    break
            va.maximum_scale = round(top, 6)
            tell({n: low + c / tall * (top - low) for n, (_, c) in zip(numbers, taken)})
            if part.again:
                part.again(b)
        self._after(part := self._part_of(ch), place)

    def _numbers_beside(self, ch, names, bars, numbers, ends, gap, say, stacked, limits=None):
        """The numbers of marked bars that lie down, and the dashed lines of limits across them, {name with its figure: value}. A line cannot be
        combined with such bars, so these are laid over the chart, where the place is known because the plot area is pinned. The circles are
        one group, and each limit with its name is one, so that they can be moved as one. numbers may be filled in later."""
        part, dots, lines, limits = self._part_of(ch), {}, [], limits or {}
        k, rows = len(bars), len(names)
        thick = 1 / (1 if stacked else k + 0.05 * (k - 1) + gap / 100)                             # of a bar, as a share of its row

        def place(b):
            if numbers and not dots:
                group = self.slide.shapes.add_group_shape()
                group.name = "Marks"
                part.shapes.append(group)
                dots.update((n, _number_dot(group.shapes, n, self.deck._on(DARK))) for n in numbers)
            key = math.ceil(sum(0.4 + _wide(s.name, LABEL) for s in ch.plots[0].series) / b.w) * 1.5 * _high(LABEL) if ch.has_legend or part.key else 0
            tag = key
            key += max(_high(LABEL), _ring() / 72) + 0.06 if limits else 0                          # the names of the lines stand under the legend
            left = min(0.6 * b.w, max(max(_wide(bit, LABEL) for bit in str(n).split("\n")) for n in names) + 0.15)
            wide, tall = b.w - left - 0.05, b.h - key - 0.1
            ring = max(0.16, min(_ring() / 72, 0.95 * tall / rows * (1 if stacked else max(thick, 0.7 / k))))
            sums = [[sum(v for v in c if v and s * v > 0) for c in zip(*bars)] if stacked else [s * max((s * v for v in c if v is not None), default=0) for c in zip(*bars)] for s in (1, -1)]
            held = [(v, _wide(say(v), LABEL) + 0.12, s) for s, vs in zip((1, -1), sums) for v in vs if s > 0 or v < 0]
            held += [(v, 0.05, s) for v in limits.values() for s in (1, -1)]
            there = {}
            for n, (j, i, end, figure, side) in zip(numbers, ends):
                if i is not None and i >= k:
                    continue                                 # the number of a line stands beside its name
                off = (_wide(figure, LABEL) + 0.12 if figure and not stacked else 0.05) + 0.55 * ring + 1.15 * ring * sum(1 for row, *_ in there.values() if row == (j, None if stacked else i, side))
                there[n] = ((j, None if stacked else i, side), end, off)
                held.append((end, off + 0.6 * ring, side))
            low, high = _hold(held, wide)
            _pin(ch, left / b.w, (key + 0.05) / b.h, wide / b.w, tall / b.h)
            ch.value_axis.minimum_scale, ch.value_axis.maximum_scale = low, high
            rings = []                                       # (how far from the left, how far down) of each circle
            for n, ((j, i, side), end, off) in there.items():
                x = b.x + left + (end - low) / (high - low) * wide + side * off
                inner = 0.5 if i is None else thick * (gap / 200 + 1.05 * i + 0.5)
                y = b.y + key + 0.05 + tall * (j + inner) / rows
                rings.append((x - b.x, y - b.y - key - 0.05))
                _place(dots[n], Box(x - ring / 2, y - ring / 2, ring, ring))
                _type(dots[n], round(11 * ring * 72 / 17))
            for group in lines:
                part.shapes.remove(group)
                group._element.getparent().remove(group._element)
            lines.clear()
            if part.key:
                ch.has_legend = False
                lines.append(self.slide.shapes.add_group_shape())
                lines[0].name = "Names"
                part.shapes.append(lines[0])
                self._key(lines[0].shapes, b, part.key)
                lines[0]._element.recalculate_extents()

            def at(v):
                return left + (v - low) / (high - low) * wide
            loose = [n for n in numbers if n not in there]
            of = {n: next((x for x in loose if list(limits).index(n) == ends[numbers.index(x)][1] - k), None) for n in limits}
            size = {n: _wide(n, LABEL, True) + 0.05 + (1.15 * ring if of[n] is not None else 0) for n in limits}           # its name, and its number beside it
            if sum(size.values()) > b.w:
                self.fault(f"the names of the lines ({', '.join(limits)}) don't fit side by side over the chart: shorten them or draw fewer")
            spots = sorted((at(v), n) for n, v in limits.items())
            for (c, n), to in zip(spots, _side_by_side([(c, size[n]) for c, n in spots], 0, b.w)):
                cuts = []                                    # a gap in the line for each figure it would run through
                for j, i in itertools.product(range(rows), range(k)):
                    v = bars[i][j]
                    if v is None:
                        continue
                    need, foot = _wide(say(v), LABEL), sum(vs[j] or 0 for vs in bars[:i] if (vs[j] or 0) * v > 0)
                    mid = at(foot + v / 2) if stacked else at(v) + (-1 if v < 0 else 1) * (need / 2 + 0.07)
                    if abs(c - mid) < need / 2 + 0.05:
                        cuts.append((tall * (j + (0.5 if stacked else thick * (gap / 200 + 1.05 * i + 0.5))) / rows, 0.6 * _high(LABEL)))
                for dot_at, dot_y in rings:               # and for each circle
                    if abs(c - dot_at) < ring / 2 + 0.03:
                        cuts.append((dot_y, ring / 2 + 0.03))
                group, foot = self.slide.shapes.add_group_shape(), 0.0
                group.name = f"{n} line"
                part.shapes.append(group)
                lines.append(group)
                for top, bottom in sorted((y - half, y + half) for y, half in [*cuts, (tall + 1, 1)]):
                    if top - foot > 0.02:
                        _hairline(group.shapes, b.x + c, b.y + key + 0.05 + foot, b.x + c, b.y + key + 0.05 + top, True)
                    foot = max(foot, bottom)
                named = size[n] - (1.15 * ring if of[n] is not None else 0)
                self._tag(group.shapes, Box(b.x + to - size[n] / 2, b.y + tag, named, _high(LABEL)), n, True).name = "Limit"
                group._element.recalculate_extents()
                if of[n] is not None:
                    _place(dots[of[n]], Box(b.x + to + size[n] / 2 - ring, b.y + tag + (_high(LABEL) - ring) / 2, ring, ring))
            if dots:
                next(x for x in part.shapes if x.name == "Marks")._element.recalculate_extents()
        self._after(part, place)

    def bridge(self, box, steps, title="", fmt=""):
        """From one total to another: [("Budget", 10.5), ("Price", -1.6), ("Cost", 0.8), ("Actual", 9.7)]. The first and the last
        are totals, what is between them changes; a subtotal is ("Gross profit", 8.2, "total"). A rise is green and a fall
        red; where that is the wrong way round (a cost, a gap) say so: ("Not covered", 106, "bad"), ("Rent", -0.4, "good"). It has to add up."""
        title, steps = self._said(title), [self._said(tuple(st)) for st in steps]
        plotted = self._plotted("bridge", [st[0] for st in steps], {"": [st[1] for st in steps]}, title, fmt)[""]
        steps = [(st[0], v, *st[2:]) for st, v in zip(steps, plotted)]
        self.made.append(("bridge", box, {"title": title, "steps": [tuple(st) for st in steps]}))
        typed = max(len(f"{float(st[1]):.10g}".partition(".")[2]) for st in steps)
        off = max(1.6 * 10 ** -typed if typed < 2 else 0, 0.051 * max(1, 10 ** (len(str(int(max(abs(float(st[1])) for st in steps)))) - 3)))    # figures rounded before
        fmt = fmt or "{:,.%df}" % _places(_fits_all({"": [st[1] for st in steps]}))
        say = _writer(fmt) if "{" in fmt else lambda v: _say(fmt, v)            # "#,##0", as the other charts take it
        spans, at, tiny = [], 0.0, len(steps) * math.ulp(sum(abs(float(st[1])) for st in steps))
        drawn = lambda x: x if abs(x) > tiny else 0.0                           # 0.3 - 0.1 - 0.2 leaves 0.00000000000000003, the computer's own rounding
        for i, st in enumerate(steps):
            name, v = st[0], float(st[1])
            tot = i in (0, len(steps) - 1) or (len(st) > 2 and st[2] == "total")
            if tot and i and abs(at - v) > off:
                self.fault(f"the bridge does not add up: {name} is {v:g}, the steps before it give {at:g}")
            lo, hi = (min(0, v), max(0, v)) if tot else (drawn(min(at, at + v)), drawn(max(at, at + v)))
            at = v if tot else at + v
            how = st[2] if len(st) > 2 else ""
            spans.append((name, v, lo, hi, tot, how == "good" or v >= 0 and how != "bad"))
        ends, start = [x for s in spans for x in s[2:4] if x], 0
        moves = [s[2:4] for s in spans if not s[4]]
        tops = [s[3] for s in spans if s[4]]
        if moves and min(tops) > 0 and min(m[0] for m in moves) > 0:
            low, high = min(tops + [m[0] for m in moves]), max(tops + [m[1] for m in moves])
            if high - low < 0.2 * high:                  # small steps between large totals: they could not be seen from zero
                step = 10 ** math.floor(math.log10(high - low or high))
                start = max(0, math.floor((low - (high - low)) / step) * step)
        if start:
            title = f"{title} ({_AXIS_FROM[_kit_tongue(self.deck, self.deck._story_title(self), ' '.join([title, *(s[0] for s in spans)]))]} {say(start)})".strip()
        pad = (max((abs(x) for x in ends), default=1) - start) * 0.09
        data = {"Below": [s[2] if s[2] > 0 else s[3] if s[3] < 0 else 0 for s in spans],
                "Change": [max(0, s[3]) - max(0, s[2]) for s in spans],
                "Change under zero": [min(0, s[2]) - min(0, s[3]) for s in spans],
                "Label": [-pad if s[3] < 0 or s[3] == 0 and (s[2] < 0 or max(ends, default=1) < 0) else pad for s in spans]}      # at the end of its bar
        if not any(data["Change under zero"]):
            del data["Change under zero"]
        for n in {"Change", "Change under zero"} & set(data):      # nothing, not a bar of no height: it left a coloured line on the axis
            data[n] = [v or None for v in data[n]]
        ch = self._chart(box, XL_CHART_TYPE.COLUMN_STACKED, [s[0] for s in spans], data, title, "0.0", legend=False)
        ch.value_axis.visible = False
        dated = all(re.search(r"(?<!\d)(?:19|20)\d\d(?!\d)", _level(spans[i][0])) for i in (0, -1))
        ch.category_axis.reverse_order = self.deck.rtl and not dated    # it starts where one starts to read; from year to year it runs as the lines and columns beside it do
        _from_zero(ch, {n: v for n, v in data.items() if n != "Label"})
        if start:
            ch.value_axis.minimum_scale = start
        plot = ch.plots[0]
        plot.gap_width, plot.overlap = 35, 100
        for s in plot.series:
            s.invert_if_negative = False
            if s.name in ("Below", "Label"):
                s.format.fill.background()
            else:
                for j, sp in enumerate(spans):
                    self._paint(s.points[j].format, DARK if sp[4] else GOOD if sp[5] else BAD)
            if s.name == "Label":
                for j, sp in enumerate(spans):
                    lab = s.points[j].data_label
                    lab.position = XL_LABEL_POSITION.INSIDE_BASE                # against the bar at any height of the chart; centred it touched low ones
                    par = lab.text_frame.paragraphs[0]
                    # LibreOffice writes "+18.2" as "18.2+" in a chart with Arabic names, whatever marks it gets: there the green bar says it
                    _fill(par, ("\u200e" if self.deck.rtl else "") + ("" if sp[4] or sp[1] < 0 or self.deck.rtl or any(_ARABIC.search(str(x[0])) for x in spans) else "+") + say(sp[1]).replace("-", "\u2212"), LABEL + 1, INK, True)
        self.slide.shapes[-1]._element.nvGraphicFramePr.cNvPr.set("descr", (f"{title or 'Bridge'}. " + ", ".join(
            f"{sp[0]} {'' if sp[4] or sp[1] < 0 else '+'}{say(sp[1])}" for sp in spans))[:900])
        return ch

    def scatter(self, box, points, title="", x="", y="", fmt="", mark=(), corners=()):
        """Points on two measures: {"Leeds": (3, 0.6), "Hull": (7, 4.1)}. x and y: what they measure, with the unit; "Ease, 0 to 10" also
        sets the ends of that axis. A third figure is the size of the dot: the title says what it stands for.
        mark: the names the title speaks of, up to five.
        corners: four names make a two-by-two, from the top left as the page is seen, the top row first, in a right-to-left deck too:
        ["Later", "Now", "Leave", "Refit"]. The one with most of the marked points is tinted. The lines between them stand in the middle
        of each axis: at 5 on "Ease, 0 to 10", and at 6 when it says "Ease, 0 to 12".
        Of more than 25 points only the marked and the outermost ones say their names."""
        example = 'p.scatter(box, {"Leeds": (3, 0.6), "Hull": (7, 4.1)}, x="Ease, 0 to 10", y="Saving, EUR m")'
        title, x, y, corners, mark = (self._said(v) for v in (title, x, y, corners, mark))
        try:
            points = [(self._said(str(n)), v) for n, v in dict(points).items()]
        except (TypeError, ValueError):
            points = []
        if not points:
            raise ValueError(f"p.scatter() takes every point by its name, with its two figures: {example}")
        for n, v in points:
            if not isinstance(v, (tuple, list)) or len(v) not in (2, 3) or any(c is None or isinstance(c, (bool, tuple, list, dict)) for c in v) or len(v) != len(points[0][1]):
                raise ValueError(f'p.scatter(), "{_one_line(n)}": a point is two figures, or three when every point has a size: {example}')
        corners = [corners] if isinstance(corners, str) else ["" if c is None else str(c) for c in corners or ()]
        if len(corners) not in (0, 4):
            raise ValueError(f'p.scatter(): a two-by-two has four corners and not {len(corners)}: corners=["Later", "Now", "Leave", "Refit"], from the top left, the top row first')
        names = [n for n, _ in points]
        given = [self._plotted("scatter", names, {said: [v[k] for _, v in points]}, said, fmt if k == 1 else "") for k, said in enumerate((x, y, "")[:len(points[0][1])])]
        places = list(zip(*(vs for got in given for vs in got.values())))
        for n, p in zip(names, places):
            if not all(isinstance(c, (int, float)) and math.isfinite(c) for c in p) or len(p) > 2 and p[2] <= 0:
                raise ValueError(f'p.scatter(), "{_one_line(n)}": {"the size of a dot is a figure above 0" if len(p) > 2 else "a point is two figures"}: {example}')
        self.made.append(("scatter", box, {"title": title, "names": names, "points": places, "mark": mark, "judged": all(_ENDS_SAID.search(str(t).translate(_DIGITS)) for t in (x, y))}))
        return self._point_chart(box, names, [tuple(map(float, p)) for p in places], title, (x, y), fmt, mark, corners)

    def _point_chart(self, box, names, at, title, axes, fmt, mark, corners):
        """The chart of scatter(). Every point is a series named by it, so that its name is a label of the chart and moves with it. The tint,
        the lines and the names of a two-by-two are one group behind the chart, which has no ground of its own."""
        sized, shown, screen = len(at[0]) > 2, _read_from_right(names), W > H

        def make(b):
            gf = self.slide.shapes.add_chart(XL_CHART_TYPE.BUBBLE if sized else XL_CHART_TYPE.XY_SCATTER, *(Inches(v) for v in (b.x, b.y, b.w, b.h)), _point_data(shown, at))
            gf.name, ch = "Chart", gf.chart
            told = "; ".join(f"{_one_line(n)}: " + ", ".join(f"{_one_line(a)} {v:g}" for a, v in zip((*axes, "size"), p)) for n, p in zip(names, at))
            gf._element.nvGraphicFramePr.cNvPr.set("descr", f"{title or 'Chart'}. {told}"[:900])
            ch.font.size, ch.font.color.theme_color = Pt(LABEL), INK
            ch.has_title = ch.has_legend = False
            _see_through(ch)
            return gf
        ch = self._chart(box, None, names, {}, title, fmt, legend=False, make=make)
        part = self._part_of(ch)
        frame = next(s for s in part.shapes if s.name == "Chart")
        marks = [j for j, _ in self._marked(mark, names)]
        for side, words in zip("xy", axes):
            if not words.strip():
                self.fault(f'nobody can tell what the points of the chart measure: give {side}="Saving, EUR m"')
        if len(names) < 4 and not corners:
            self._remark("a table says this better than a chart of " + ("one point" if len(names) == 1 else f"{len(names)} points"))
        if sized and len(names) > 12:
            self._remark(f"{len(names)} dots of different sizes hide each other: show the twelve largest, or leave the size out")
        if sized and not _SIZE_SAID.search(" ".join((title, *axes))):
            self._remark('nothing says what the size of the dots stands for: say it in the title, such as "Saving by ease; size: orders a year"')
        ends, ticks = [], []                                 # of each axis: (low, high), and the figures written at it
        for k, (words, ax) in enumerate(zip(axes, (ch.category_axis, ch.value_axis))):
            vs = [p[k] for p in at]
            own = fmt if k and fmt and "{" not in fmt else "0" if _years_on([_heading(words)] if words.strip() else [], vs) else _fits_all({"": vs})
            low, high, unit, out = _point_axis(words, vs, own, bool(corners))
            if out is not None:
                self._remark(f'"{_one_line(words)}" says how far the axis runs, and {_one_line(names[out])} stands at {vs[out]:g}: correct the one or the other')
            steps = [low + n * unit for n in range(round((high - low) / unit) + 1)]
            code = _tick_format(own, steps)
            ends.append((low, high))
            ticks.append([_say(code, t) for t in steps])
            ax.minimum_scale, ax.maximum_scale, ax.major_unit = low, high, unit
            ax.has_major_gridlines = not corners
            if not corners:
                ax.major_gridlines.format.line.color.theme_color = TINT
            ax.format.line.color.theme_color = MUTED
            ax.tick_label_position, ax.major_tick_mark = XL_TICK_LABEL_POSITION.LOW, XL_TICK_MARK.NONE
            ax.tick_labels.number_format, ax.tick_labels.number_format_is_linked = _minus(code), False
            ax.tick_labels.font.size, ax.tick_labels.font.color.theme_color = Pt(LABEL), INK
            if corners or low > 0 or high < 0:
                ax.crosses = XL_AXIS_CROSSES.MINIMUM
        middle = [(low + high) / 2 for low, high in ends]
        if corners:
            near = [_one_line(n) for n, p in zip(names, at) if any(abs(p[k] - middle[k]) < 0.02 * (ends[k][1] - ends[k][0]) for k in (0, 1))]
            if near:
                self._remark(f'{_some(near)} {"stands" if len(near) == 1 else "stand"} on the line between two corners: say on the page which side is meant, or move the line with the ends of the axis, as in "Ease, 0 to 12"')
        axes = [_ends_in_arabic(words) for words in axes]
        homes = [2 * (p[1] < middle[1]) + (p[0] >= middle[0]) for p in at]                        # the corner each point lies in
        full = [sum(homes[j] == q for j in marks) for q in range(4)]
        loud = next((homes[j] for j in marks if full[homes[j]] == max(full)), None) if corners else None
        hues = [self.deck._hue(n) or (MAIN if not marks or j in marks else MUTED) for j, n in enumerate(names)]
        hues = [next((c for c in (own, DARK) if not self._swallowed(c)), INK) for own in hues]
        speaks = range(len(names))
        if len(names) > 25:                                  # a cloud: the points that the page speaks of and those furthest out
            speaks = sorted({*marks, *(pick(speaks, key=lambda j: at[j][k]) for pick in (min, max) for k in (0, 1))})
            if not marks:                                    # who marks some has chosen which ones speak
                self._remark(f"{len(names) - len(speaks)} of the {len(names)} points stand without their name, as there is no room for all: mark= the ones the page speaks of, or give the names in a table")
        dots = list(ch.plots[0].series)
        for s, hue in zip(dots, hues):
            look = s.format if sized else s.marker.format
            if sized:                                        # where two lie on each other, their edges show
                look.line.width, look.line.color.theme_color = Pt(0.75), PAPER
            else:
                s.marker.style = XL_MARKER_STYLE.CIRCLE
                s.format.line.fill.background()
                look.line.fill.background()
            _solid(look.fill, hue)
        numbers, ring, tell, group, circles, told = {}, _ring() / 72, None, None, None, []

        def show(asked, there):
            nonlocal tell, circles
            numbers.update((j, n) for n, (j, _) in zip(asked, there))
            if not sized:
                tell = self._numbers_on(ch, shown, at, numbers)
                return
            circles = self.slide.shapes.add_group_shape()    # dots with a size share a chart with no other kind
            circles.name = "Marks"
            part.shapes.append(circles)
            for n in asked:
                _number_dot(circles.shapes, n, self.deck._on(DARK))

        def place(b):
            nonlocal group
            line, wide, tall = _high(LABEL), b.w - 1, b.h - 1
            for _ in range(2):                               # the name of each axis takes room from the other axis
                words = [_in_lines(t, LABEL, min(room, 0.76 * side)) for t, room, side in zip(axes, (wide, tall), (b.w, b.h))]      # LibreOffice breaks a longer line itself
                left = max(0.51, max(_wide(t, LABEL) for t in ticks[1]) + 0.12 + (len(words[1]) * line + 0.08 if words[1] else 0))
                foot = line + 0.1 + (len(words[0]) * line + 0.13 if words[0] else 0)
                edge, over = max(0.12, _wide(ticks[0][-1], LABEL) / 2), max(0.1, line / 2)
                wide, tall = b.w - left - edge, max(0.6, b.h - foot - over)
            _pin(ch, left / b.w, over / b.h, wide / b.w, tall / b.h)
            for k, (ax, lines, room) in enumerate(zip((ch.category_axis, ch.value_axis), words, (wide, tall))):
                if lines:
                    size = max(_wide(t, LABEL) for t in lines)
                    if len(lines) > 2 or size > room + 0.05:
                        self.fault(f'the name of an axis, "{_one_line(axes[k])[:60]}", is longer than the axis: shorten it')
                    spot = (0.0, over + (tall - size) / 2) if k else (left + (wide - size) / 2, b.h - len(lines) * line - 0.12)          # over the edge by a hair, and LibreOffice squeezes the whole chart
                    _axis_name(ax, lines, k == 1, max(0.0, spot[0] / b.w), max(0.0, spot[1] / b.h), self.deck.rtl)
            spots = [tuple((p[k] - low) / (high - low) * room for k, ((low, high), room) in enumerate(zip(ends, (wide, tall)))) for p in at]
            largest = max(p[-1] for p in at)
            half = [0.125 * min(wide, tall) * math.sqrt(p[2] / largest) if sized else (12 if screen else 9) / 144 for p in at]      # both programs draw the largest a quarter as wide as the plot
            rings = _off_each_other([spots[j] for j in numbers], ring)
            if not sized:
                half = [ring / 2 if j in numbers else r for j, r in enumerate(half)]
                for s, r in zip(dots, half):
                    s.marker.size = round(144 * r)
                for j, spot in zip(numbers, rings):          # LibreOffice draws the dot over the circle of its number: one colour where they are one
                    _solid(dots[j].marker.format.fill, DARK if math.dist(spot, spots[j][:2]) < 0.01 else hues[j])
                if numbers:
                    tell([[low + v / room * (high - low) for v, (low, high), room in zip(p, ends, (wide, tall))] for p in rings])
            taken = [(_around(p, r), j) for j, (p, r) in enumerate(zip(spots, half))] + [(_around(p, ring / 2), None) for p in rings]
            walls = [(wide / 2, 0, wide / 2, tall), (0, tall / 2, wide, tall / 2)] if corners else []           # no name lies across these: it would stand in two corners
            cuts = []
            if not corners and ends[1][0] < 0 < ends[1][1]:              # the line at zero
                zero = -ends[1][0] / (ends[1][1] - ends[1][0]) * tall
                cuts = [(0, zero - 0.02, wide, zero + 0.02)]
            best = None
            for size in dict.fromkeys((LABEL, LABEL - 1, SOURCE)):
                asked = {j: _beside(spots[j], half[j], _wide(names[j], size, j in marks) + 0.02, _high(size), sized and j not in numbers) for j in speaks}
                for there in self._corner_names(corners, loud, wide, tall, [box for box, _ in taken]):
                    got, lost = _free_places(asked, taken + [(home[1], None) for home in there] + [(wall, None) for wall in walls], cuts, (-0.05, -0.02, wide + edge, tall + over), marks)
                    missed = len(lost) + sum(home[-1] for home in there)
                    if best is None or missed < best[0]:
                        best = missed, size, there, got, lost
                    if not missed:
                        break
                if not best[0]:
                    break
            _, size, there, got, lost = best
            for j, s in enumerate(dots):
                for old in s._element.findall(qn("c:dLbls") + "/" + qn("c:dLbl")):
                    old.getparent().remove(old)              # of the layout before this one
                if j in got:
                    _point_name(s, got[j], size, j in marks, self.deck._on(hues[j]) if got[j] == XL_LABEL_POSITION.CENTER else INK, b.h)
            for old in told:
                self.remarks.remove(old)
            told[:] = [f"there is no room for the name of {_some([_one_line(names[j]) for j in lost])}: give the chart the whole width, shorten the names, or show fewer points"] if lost else []
            if any(home[-1] for home in there):
                told.append(f'a point lies on the name of the corner {_some([corners[home[0]] for home in there if home[-1]])}: shorten the name, or show fewer points')
            told[:] = [what for what in told if what not in self.remarks]
            self.remarks += told
            if group is not None:
                part.shapes.remove(group)
                group._element.getparent().remove(group._element)
            if corners:
                group = self.slide.shapes.add_group_shape()
                group.name = "Corners"
                part.shapes.append(group)
                x0, y0 = b.x + left, b.y + over
                if loud is not None:
                    ground = group.shapes.add_shape(MSO_SHAPE.RECTANGLE, *(Inches(v) for v in (x0 + loud % 2 * wide / 2, y0 + loud // 2 * tall / 2, wide / 2, tall / 2)))
                    ground.name = "Ground"
                    ground._element.remove(ground._element.find(qn("p:style")))
                    _solid(ground.fill, TINT)
                    ground.line.fill.background()
                _hairline(group.shapes, x0 + wide / 2, y0, x0 + wide / 2, y0 + tall)
                _hairline(group.shapes, x0, y0 + tall / 2, x0 + wide, y0 + tall / 2)
                for q, (l, d, r, u), type_, side, _ in there:
                    name = self._tag(group.shapes, Box(x0 + l, y0 + tall - u, r - l, u - d), corners[q], q == loud, side)
                    _type(name, type_)
                    for run in name.text_frame.paragraphs[0].runs:
                        run.font.color.theme_color = self.deck._reads(MAIN, TINT) if q == loud else self.deck._reads(TC.ACCENT_6)
                group._element.recalculate_extents()
                frame._element.addprevious(group._element)
            if circles is not None:
                for dot, (c, u) in zip(circles.shapes, rings):
                    _place(dot, Box(b.x + left + c - ring / 2, b.y + over + tall - u - ring / 2, ring, ring))
                circles._element.recalculate_extents()
        self._after(part, place)
        if marks:
            self._mark(names, (), [(j, None) for j in marks], show, lambda j, _: (-at[j][0] if self.deck.rtl else at[j][0], -at[j][1]))
        return ch

    def _corner_names(self, corners, loud, wide, tall, taken):
        """Where the names of a two-by-two can stand, the best way first: all four at the same place of their quarters, the top on the side
        where one starts to read, else each where no point lies on it. A way is [(corner, its box on the plot, size of type, side, whether a point lies on it)]."""
        ways = []
        for up, start in itertools.product((True, False), (True, False)):
            way = []
            for q, name in enumerate(corners):
                if not name.strip():
                    continue
                room, right = wide / 2 - 0.24, start == self.deck.rtl
                size = next((s for s in (MIN, LABEL) if _lines(name, s, room, True) <= (1 if s > LABEL else 2) and all(_wide(w, s, True) <= room for w in name.split())), SOURCE)
                high, long = _lines(name, size, room, q == loud) * _high(size), min(room, _wide(name, size, q == loud) + 0.05)
                l = (q % 2 + 1) * wide / 2 - 0.12 - long if right else q % 2 * wide / 2 + 0.12
                d = (2 - q // 2) * tall / 2 - 0.08 - high if up else (1 - q // 2) * tall / 2 + 0.08
                box = l, d, l + long, d + high
                way.append((q, box, size, PP_ALIGN.RIGHT if right else PP_ALIGN.LEFT, any(_crossing(box, t) for t in taken)))
            ways.append(way)
        ways.sort(key=lambda way: sum(home[-1] for home in way))
        return ways + [[min(homes, key=lambda home: home[-1]) for homes in zip(*ways)]]

    def _numbers_on(self, ch, names, at, numbers):
        """The numbers of marked points stand on their dots, each a point of the chart without a figure for the reader, as over bars.
        Returns tell([place on both axes, ..])."""
        def data(places):
            return _point_data([*names, *map(str, numbers.values())], [*at, *places])
        made, last, sers, now = parse_xml(data([(0.0, 0.0)] * len(numbers)).xml_bytes(XL_CHART_TYPE.XY_SCATTER)), ch.plots[0]._element.findall(qn("c:ser"))[-1], [], None
        for ser in made.findall(".//" + qn("c:ser"))[len(names):]:
            dot = etree.Element(qn("c:marker"))
            etree.SubElement(dot, qn("c:symbol")).set("val", "none")
            ser.find(qn("c:spPr")).addnext(dot)
            _as_number(ser, 0, self.deck._on(DARK))
            last.addnext(ser)
            last = ser
            sers.append(ser)

        def tell(places):
            nonlocal now
            places = [tuple(float(f"{v:.6g}") for v in p) for p in places]
            if places != now:
                for ser, p in zip(sers, places):
                    for tag, v in zip(("c:xVal", "c:yVal"), p):
                        next(ser.iterfind(qn(tag) + "//" + qn("c:v"))).text = f"{v:.12g}"
                ch.part.chart_workbook.update_from_xlsx_blob(data(places).xlsx_blob)               # "Edit data" would lose them otherwise
                now = places
        return tell

    # --------------------------------------------------------------------------------------------------- a plan
    def plan(self, box, streams, gates=(), title=""):
        """Who does what from when to when: {"Sites": [("Move the stock", "Jan", "Mar", "Ada"), ..], "People": [..]}, a task with its start, its
        end and its owner, 14 tasks at most. Dates as people write them: "12 May", "March 2027", "Q3", "end of June", "2028", or counted from the
        start: "Week 5". An end counts to its last day. Days are drawn in weeks; long plans in months, quarters or years.
        gates: dates on which somebody decides or something opens, [("12 Apr", "Board decides on the hall")]. A month alone stands in its middle. A third item is the date the gate had before, ("Jul", "Hull runs alone", "May"): its old place is drawn hollow
        and its name says when that was."""
        _in_a_box(box)
        example = 'p.plan(box, {"Sites": [("Move the stock", "Jan", "Mar", "Ada")]}, gates=[("Apr", "Board decides")])'
        title, items = self._said(title), []
        try:
            given = list(dict(streams).items())
        except (TypeError, ValueError):
            given = []
        if not given:
            raise ValueError(f"p.plan() takes the tasks of each workstream by its name: {example}")
        for stream, tasks in given:
            if not isinstance(tasks, (tuple, list)) or not tasks or not all(isinstance(t, (tuple, list)) and 3 <= len(t) <= 4 and str(t[0] or "").strip() for t in tasks):
                raise ValueError(f'p.plan(), "{_one_line(stream)}": a workstream is a list of tasks, each with its start, its end and its owner: {example}')
            items += [["" if x is None else str(x).strip() for x in self._said([str(stream), *t, ""][:5])] for t in tasks]
        gates = [gates] if gates and isinstance(gates, (tuple, list)) and isinstance(gates[0], str) else list(gates or ())
        if not all(isinstance(g, (tuple, list)) and 2 <= len(g) <= 3 and str(g[1] or "").strip() for g in gates):
            raise ValueError(f"p.plan(): a gate is a date and what happens then: {example}")
        gates = [["" if x is None else str(x).strip() for x in self._said(list(g))] for g in gates]
        self.made.append(("plan", box, {"title": title, "items": items, "gates": gates}))
        what = f"the plan {_one_line(title or items[0][0])[:40]!r}"
        times, stones, unit, years, wrong = _plan_dates([(t, a, b) for _, t, a, b, _ in items], [(g[1], g[0], g[2] if len(g) > 2 else "") for g in gates])
        if wrong:
            arabic = any(_ARABIC.search(x) for it in items for x in it[2:4])
            wrong = "; ".join(wrong[:3]) + (f"; and {len(wrong) - 3} more" if len(wrong) > 3 else "") + ". Dates are written like " + (
                '"12 مايو", "مارس 2027", "الربع الثالث" or "الأسبوع 5"' if arabic else '"12 May", "March 2027", "Q3" or "Week 5"')
            if not any(times):
                raise ValueError(f"p.plan(): {wrong}")
            self.fault(f"{what}: {wrong}")
        self._plan_remarks(what, items, times, stones, unit, years)
        self._draw_plan(box, title, what, items, times, [(g[1], *s, g[-1]) for g, s in zip(gates, stones) if s], unit, years)

    def _plan_remarks(self, what, items, times, stones, unit, years):
        """What a reader of the plan would ask."""
        if len(items) > 14:
            self.fault(f"{what} has {len(items)} tasks, and a page holds 14: one line for each piece of work, or one page for each workstream")
        if len(items) < 3:
            self._remark(f'{what} has {"one task" if len(items) == 1 else "two tasks"}, which is little for a plan: p.steps(box, ("12 May", "Call the bank", "CFO"), ..) says it in less room')
        alone = [_one_line(it[1]) for it in items if not it[4]]
        if alone:
            self._remark(f"{what} names no owner for {'any task' if len(alone) == len(items) else _some(alone)}: say who does it")
        if not years and unit[:3] != "in ":                      # "Nov" and then "Jan", with no year, stand in the wrong order
            taken = sorted([t for t in times if t] + [s[0] for s in stones if s])
            end, holes = 0, []
            for lo, hi in taken:
                if end and lo - end > 120:
                    holes.append(end)
                end = max(end, hi)
            if any(times[0] and times[0][0] >= h for h in holes):
                self._remark(f"nothing happens for months in the middle of {what}, and its first task stands after that: if it runs over new year, "
                             'give the dates their year, such as "Nov 2026" and "Jan 2027"')

    def _draw_plan(self, box, title, what, items, times, stones, unit, years):
        """A real table of the tasks and, over it, a group of bars and a group of gates. The rows are given the height that their words need and
        no word is left to wrap by itself: shapes over a table stay behind when a row grows. From right to left the columns are turned here,
        and the table is not told so, since programs differ in what they turn themselves."""
        streams = [(k, len(list(g))) for k, g in itertools.groupby(it[0] for it in items)]
        page_title = self.slide.shapes.title.text_frame.text if self.slide.shapes.title is not None else ""
        said = " ".join(x for it in items for x in it[:2])
        sure = _kit_tongue(self.deck, page_title or title, said, doubt="")
        if self.deck.rtl and _ARABIC.search(said) and not re.search(r"[پچژگکیےٹڈڑ]", said):
            sure = "ar"                                          # its words are Arabic, whatever a short title or its months are
        dates = [x for it in items for x in it[2:4]]
        letters = {w for x in dates for w in re.findall(r"[^\W\d_]{3,}", x.casefold())} & set(_plan_months())
        tongue = sure or next((t for t in _PLAN_MONTHS if all(any(m.startswith(w) for m in _PLAN_MONTHS[t].split()) for w in letters)), "en")       # of the deck, however its months were typed; in doubt they tell it
        heads, owned = _PLAN_HEADS[tongue], any(it[4] for it in items)
        own_digits = any(re.search(r"[٠-٩]", x) for x in dates)
        pad, rtl, n = 0.5 * GAP, box.rtl, len(items)
        rows = [[it[1], *([it[4] or "\u2013"] if owned else [])] for it in items]
        first = 1 + len(rows[0])                                 # the first column of the time

        def widths(size):
            """The columns of words at this size and the task or owner that is too long for one line, with the letters it has too many."""
            each = [max(_wide(heads[c + 1], LABEL), *(_wide(_plain(r[c]), size) * 1.02 for r in rows)) + 0.04 for c in range(first - 1)]
            whole = max(_wide(heads[0], LABEL), *(_wide(_plain(s), size, True) for s, _ in streams)) + 0.04
            word = max(_wide(w, size, True) for s, _ in streams for w in _plain(s).split() or [""]) + 0.04
            room = 0.55 * box.w - pad * first
            free, most, long = room - sum(each), max(0.3 * box.w, 0.217 * size), None              # most: a longer task leaves no plan beside it
            if free < word or each[0] > most:
                c = 1 if owned and each[0] <= most and each[1] > max(0.1 * size, 0.6 * each[0]) else 0
                each[c] = max(0.5, min(each[c] - max(0.0, word - free), math.inf if c else most))
                text = max((_plain(r[c]) for r in rows), key=lambda t: _wide(t, size))
                left = next((k for k in range(len(text), 0, -1) if _wide(text[:k], size) * 1.02 + 0.04 <= each[c]), 0)
                long, free = (text, len(text) - left), max(word, room - sum(each))
            stream, line = min(whole, max(word, 0.09 * size)), _high(size)
            while stream < min(whole, free) and any(_lines(s, size, stream, True) * line + 0.3 * line > k * 1.3 * line for s, k in streams):
                stream = min(whole, free, stream + 0.1)          # a name takes a second line only where its rows have the room
            return [stream, *each], long

        def layout(size):
            cols, long = widths(size)
            f = SimpleNamespace(size=size, cols=cols, long=long, line=_high(size), left=sum(cols) + pad * first)
            f.low = max(1.3 * f.line, *((_lines(s, size, cols[0], True) + 0.3) * f.line / k for s, k in streams),
                        *((_lines(x, size, w) + 0.3) * f.line for r in rows for x, w in zip(r, cols[1:])))
            f.tall = max(f.low, 2.4 * f.line)
            return f
        ways = [layout(s) for s in (TABLE, TABLE_MID, TABLE_MIN)]
        good = [f for f in ways if not f.long and f.low <= 2 * f.line]
        ways = [next((g for g in good if g.size <= f.size), ways[-1]) for f in ways]
        if ways[-1].long:
            text, over = ways[-1].long
            self.fault(f'{what}: "{_one_line(text)}" is {over} letter{"s" * (over != 1)} too long for its line at {TABLE_MIN} points, so shorten it by that much')
        times_known = [t for t in times if t] + [t for _, new, old, _ in stones for t in (new, old) if t]
        low, high = min(a for a, _ in times_known), max(b for _, b in times_known)
        least = box.w - max(f.left for f in ways)

        def heads_fit(names, wide):
            """(size, lines) at which the names of the columns fit, all of them on one line or all on two, None when they don't."""
            return next(((s, k) for s in (LABEL, SOURCE) for k in (1, 2)
                         if all(_wide(w, s) <= wide - 0.04 for x in names for w in (x.split(" ") if k > 1 else [x]))), None)

        def tried(u):
            at = _plan_periods(u, low, high)
            names, over = _plan_names(u, at, tongue, [y for y in years if len(years) > 1 or str(y) not in _level(title)])
            return at, names, over, len(names) <= 16 and heads_fit(names, least / len(names))
        way = [f"{k} {unit}" for k in (1, 2, 4, 13, 26, 52)] if unit[:3] == "in " else ["day", "week", "month", "quarter", *(["year", "2 year", "5 year", "10 year", "20 year"] if years else [])]          # nobody named a year: none is shown
        at = 0 if unit[:3] == "in " else way.index({"day": "week", "half": "quarter"}.get(unit, unit))
        fine = {i: tried(way[i]) for i in range(len(way)) if i >= at or (high - low) < 800}
        pick = next((i for i in range(at, len(way)) if fine[i][3]), len(way) - 1)
        if len(fine[pick][1]) < 4:                               # few long columns say less than some short ones
            pick = next((i for i in range(pick - 1, -1, -1) if i in fine and len(fine[i][1]) >= 4 and fine[i][3]), pick)
        if len(fine[pick][1]) == 1:                              # one head over a plan of three days says nothing
            pick = max((i for i in range(pick) if i in fine and fine[i][3]), key=lambda i: len(fine[i][1]), default=pick)
        edges, names, over, fit = fine[pick]
        type_, deep = fit or (SOURCE, 1)
        names = [x.replace(" ", "\n") for x in names] if deep > 1 else names
        if not fit:
            names = [""] * len(names) if len(names) > 40 else names
            self.fault(f"{what} is too narrow for the names of its {len(names)} columns: give it the whole width")
        if own_digits:
            digits = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
            names, over = [x.translate(digits) for x in names], [(x.translate(digits), i, k) for x, i, k in over]
        count = len(names)

        def place(t, f):
            """How far a moment lies from the side the lines start from."""
            i = max(0, min(count - 1, bisect.bisect_right(edges, t) - 1))
            return f.left + (box.w - f.left) / count * (i + (t - edges[i]) / (edges[i + 1] - edges[i]))
        def moment(span):
            """Where a gate stands: a day at its end, and a month, a quarter or a week in its middle, as nobody said which day of it is meant."""
            return span[1] if span[1] - span[0] <= 1 and unit not in ("in week", "in month", "in year") else sum(span) / 2
        # gates on one day share a diamond
        gates = {}
        for words, new, old, was in sorted(stones, key=lambda s: moment(s[1])):
            held, moved = gates.setdefault(moment(new), [[], []]), old and old[1] != new[1]
            held[0].append(f"{words} ({_PLAN_WAS[tongue]} {was})" if moved else words)
            held[1] += [moment(old)] if moved else []
        gates = [((", " if tongue != "ar" else "، ").join(words), day, olds) for day, (words, olds) in gates.items()]
        stone = 1.3 * LABEL / 72
        for f in {id(f): f for f in ways}.values():
            f.wide = (box.w - f.left) / count
            f.heads = [_high(type_) + 0.06] * bool(over) + [max(_high(LABEL), deep * _high(type_)) + 0.06]
            f.xs = [place(day, f) for _, day, _ in gates]
            beside = title and gates and _lines(title, HEAD, f.left - pad, True) <= 2
            f.names = _names_over(f.xs, [g[0] for g in gates], f.left if beside else 0.0, box.w, LABEL)
            f.beside, f.crowded = beside, f.names is None
            if f.crowded:
                f.names = [(max(0.0, min(x - 0.6, box.w - 1.2)), 1.2, _lines(g[0], LABEL, 1.2, True), i % 3) for i, (x, g) in enumerate(zip(f.xs, gates))]
            f.level = max((k for _, _, k, _ in f.names), default=0) * _high(LABEL) + 0.05
            f.band = f.level * (1 + max(level for *_, level in f.names)) + stone + 0.05 if gates else 0.0
            said = [(f.left + (i + 0.5) * f.wide, max(_wide(w, type_) for w in x.split("\n")) / 2) for i, x in enumerate(names)] + [(f.left + i * f.wide + 0.03 + w / 2, w / 2) for x, i, _ in over for w in [_wide(x, type_, True)]]
            f.under = any(abs(x - mid) < half + 0.05 for x in f.xs for mid, half in said)          # a line through the name of a month: all begin under the names
        if gates and ways[-1].crowded:
            self.fault(f"{what}: there is no room for " + ("the name of its gate: shorten it" if len(gates) == 1 else f"the names of its {len(gates)} gates: shorten them, or leave out the smaller ones"))
        two = 1 + bool(over)

        def x_of(a, w):
            return box.x + (box.w - a - w if rtl else a)

        def column(c):
            return first + count - 1 - c if rtl else c
        f = ways[0]
        drawn = []
        narrow = min((g.left - pad for g in ways if g.beside), default=box.w)
        said, top, head_at = self._head(Box(x_of(0, narrow), box.y, narrow, box.h, rtl), title)
        soft = self.deck._reads(TC.ACCENT_6)
        gf = self.slide.shapes.add_table(two + n, first + count, Inches(box.x), Inches(box.y), Inches(box.w), Inches(1))
        gf.name, t = _PLAN_TURNED if rtl else "Plan", gf.table
        gf._element.nvGraphicFramePr.cNvPr.set("descr", (f"{title or 'Plan'}. " + "; ".join(f"{_one_line(task)}: {a} \u2013 {b}{', ' * bool(who)}{who}" for _, task, a, b, who in items)
                                                         + "".join(f"; {g[0]}: {g[1]}" for g in self.made[-1][2]["gates"]))[:900])
        pr = t._tbl.tblPr
        pr.set("firstRow", "1")
        pr.set("bandRow", "0")
        pr.find(qn("a:tableStyleId")).text = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"
        starts = list(itertools.accumulate((k for _, k in streams), initial=0))
        sized = []                                               # the words that follow the size of the page

        def write(i, c, text, size, color=INK, bold=False, align=None, anchor=MSO_ANCHOR.MIDDLE):
            cell = t.cell(i, column(c))
            inner = (0, pad) if c < first else (0, 0)
            cell.margin_left, cell.margin_right = map(Inches, inner[::-1] if rtl else inner)
            cell.margin_top = cell.margin_bottom = Inches(0.02)
            cell.vertical_anchor = anchor
            par = cell.text_frame.paragraphs[0]
            if text:
                for k, line in enumerate(text.split("\n")):
                    if k:
                        par.add_line_break()
                    _fill(par, line, size, color, bold)
                self._side(par, align)
            for end in par._p.findall(qn("a:endParaRPr")):       # an empty cell is as high as its size of type
                par._p.remove(end)
            etree.SubElement(par._p, qn("a:endParaRPr")).set("sz", str(int(min(size, LABEL) * 100)))
            return cell
        for i in range(two + n):
            for c in range(first + count):
                if i == two - 1:
                    write(i, c, heads[c] if c < first else names[c - first], LABEL if c < first else type_, soft, align=None if c < first else PP_ALIGN.CENTER, anchor=MSO_ANCHOR.BOTTOM)
                elif i < two:
                    write(i, c, "", type_, anchor=MSO_ANCHOR.BOTTOM)
                else:
                    sized += [write(i, c, rows[i - two][c - 1], f.size, INK if c == 1 else soft)] if 0 < c < first else []
                    if c >= first:
                        write(i, c, "", type_)
                if i == two - 1:
                    _rule(t.cell(i, column(c)), "a:lnB", 12700, "tx1")
                elif i >= two and i - two + 1 in starts:
                    _rule(t.cell(i, column(c)), "a:lnB", 6350, "accent3")
        if two > 1:
            for x, i, k in over:
                cell = write(0, first + i, x, type_, soft, True, anchor=MSO_ANCHOR.BOTTOM)
                cell.margin_left, cell.margin_right = (0, Inches(0.03)) if rtl else (Inches(0.03), 0)
                if k > 1:
                    t.cell(0, column(first + i)).merge(t.cell(0, column(first + i + k - 1)))
        firsts = []
        for (name, k), i in zip(streams, starts):
            firsts.append(write(two + i, 0, name, f.size, bold=True, anchor=MSO_ANCHOR.TOP))
            for j in range(1, k):
                write(two + i + j, 0, "", f.size)
            if k > 1:
                firsts[-1].merge(t.cell(two + i + k - 1, column(0)))
                _rule(firsts[-1], "a:lnB", 6350, "accent3")      # LibreOffice takes the line of a joined cell from its first one

        def group(name):
            g = self.slide.shapes.add_group_shape()
            g.name = name
            drawn.append(g)
            return g

        def solid(shapes, kind, name, color):
            sh = shapes.add_shape(kind, 0, 0, 1, 1)
            sh._element.remove(sh._element.find(qn("p:style")))  # no shadow and no outline from the theme
            sh.name = name
            sh.line.fill.background()
            self._paint(sh, color)
            return sh
        tasks = group("Bars") if any(times) else None
        bars = [(i, solid(tasks.shapes, MSO_SHAPE.RECTANGLE, f"Bar, {_one_line(items[i][1])}"[:80], MAIN)) for i, span in enumerate(times) if span]
        signs = []
        if gates:
            above = group("Gates")
            for words, _, olds in gates:
                moved = [(_hairline(above.shapes, 0, 0, 1, 0), solid(above.shapes, MSO_SHAPE.DIAMOND, "Gate before", PAPER)) for _ in olds]
                for path, hollow in moved:
                    path.line.color.theme_color = hollow.line.color.theme_color = DARK
                    hollow.line.width = Pt(1.25)
                hang, line = _hairline(above.shapes, 0, 0, 0, 1), _hairline(above.shapes, 0, 0, 0, 1, dashed=True)
                line.line.width = Pt(1.25)
                hang.line.color.theme_color = INK
                signs.append((moved, hang, line, solid(above.shapes, MSO_SHAPE.DIAMOND, "Gate", DARK), self._tag(above.shapes, Box(0, 0, 1, 1), words, True)))

        def over_table(f, step):
            return max(top(step), f.band) if f.beside else top(step) + f.band

        def high(step):
            f = ways[step]
            return over_table(f, step) + sum(f.heads) + n * f.low

        def most(step):
            f = ways[step]
            return over_table(f, step) + sum(f.heads) + n * f.tall

        def put(step, y, h):
            f = ways[step]
            start = y + over_table(f, step)
            row = max(f.low, min(f.tall, (h - (start - y) - sum(f.heads)) / n))
            foot, body = start + sum(f.heads) + n * row, start + sum(f.heads)
            head_at(step, y)
            for c in range(first + count):
                t.columns[column(c)].width = Inches(f.cols[c] + pad if c < first else f.wide)
            for i, tall in enumerate([*f.heads, *[row] * n]):
                t.rows[i].height = Inches(tall)
            for cell in [*sized, *firsts]:
                for run in cell.text_frame.paragraphs[0].runs:
                    run.font.size = Pt(f.size)
            for cell, (name, k) in zip(firsts, streams):         # its first line stands level with its first task
                cell.margin_top = Inches(max(0.02, min((row - f.line) / 2, k * row - _lines(name, f.size, f.cols[0], True) * f.line - 0.03)))
            gf.left, gf.top, gf.width, gf.height = (Inches(v) for v in (box.x, start, box.w, foot - start))
            thick = 0.46 * row
            for i, bar in bars:
                a, b = (place(v, f) for v in times[i])
                a, b = (a + 0.01, b - 0.01) if b - a > 0.08 else (max(f.left, (a + b) / 2 - 0.04), min(box.w, (a + b) / 2 + 0.04))         # one that ends and one that begins don't touch
                _place(bar, Box(x_of(a, b - a), body + (i + 0.5) * row - thick / 2, b - a, thick))
            mid = start - stone / 2 - 0.02
            for (_, _, olds), (moved, hang, line, sign, tag), x, (left, wide, k, level) in zip(gates, signs, f.xs, f.names):
                under = mid - stone / 2 - 0.02 - level * f.level
                _place(sign, Box(x_of(x - stone / 2, stone), mid - stone / 2, stone, stone))
                from_ = body if f.under else mid + stone / 2
                _place(line, Box(x_of(x, 0), from_, 0, foot - from_))
                _place(hang, Box(x_of(x, 0), under, 0, mid - stone / 2 - under if level else 0))
                _place(tag, Box(x_of(left, wide), under - k * _high(LABEL), wide, k * _high(LABEL)))
                for day, (path, hollow) in zip(olds, moved):
                    was = place(day, f)
                    _place(hollow, Box(x_of(was - stone / 2, stone), mid - stone / 2, stone, stone))
                    cut = any(min(was, x) < other < max(was, x) for other in f.xs)              # it would seem to lead to the gate between
                    _place(path, Box(x_of(min(was, x), 0 if cut else abs(was - x)), mid, 0 if cut else abs(was - x), 0))
            for g in drawn:
                g._element.recalculate_extents()
            return foot - y
        self._add(what, box, [*said, gf, *drawn], high, put, most)

    def _said(self, words):
        """A text, or a list or tuple of them, with each {name} written as its figure. What is no text stays what it is."""
        if isinstance(words, (list, tuple)):
            return type(words)(self._said(x) for x in words) if type(words) in (list, tuple) else words
        return self.deck._said(words, self.n) if isinstance(words, str) else words

    def _plotted(self, part, names, series, title, fmt):
        """The series with a number for every f["name"], "name" and "EUR 8.9m", in the unit of the chart. That unit is what fmt, the
        name of the series or the title says; when none does, the largest one among its figures. A number stays as it is given."""
        series = {self._said(n): vs for n, vs in dict(series).items()}
        if not any(isinstance(v, str) for vs in series.values() for v in vs):
            return series
        figs, read = self.deck._figs, {}
        for n, vs in series.items():
            for j, v in enumerate(vs):
                if not isinstance(v, str):
                    continue
                if not isinstance(v, _Figure):
                    try:
                        read[n, j] = float(v)
                    except ValueError:
                        v = figs[v] if v in figs else _figure(v)
                    else:
                        if math.isfinite(read[n, j]):
                            continue
                        v = _Figure(v)                       # "nan"
                read[n, j] = v
                if v.number is None:
                    two = len(_amounts_read(v)) > 1
                    where = " for ".join(x for x in (f'"{n}"' * bool(n), f'"{names[j]}"' if j < len(names) else "") if x)
                    near = difflib.get_close_matches(str(v), list(figs), 3) or list(figs)[:5]
                    raise ValueError(f'p.{part}(), {where}: "{str(v)[:60]}" ' + ("can be read two ways: write 1,250 or 1.25." if two else "is not one figure. Give a number, a text with one amount such as \"38%\", None for a gap, or a name in d.figures()"
                                     + (f": {', '.join(near)}." if near else ".")))
        full = [v for v in read.values() if isinstance(v, _Figure)]
        bare = _bare(fmt) if "{" not in fmt else "".join(re.findall(r"\{[^{}]*\}", fmt))
        in_fmt = _amounts_read(fmt.format(1) if "{" in fmt else _written(1, fmt)[0], True) if fmt else []
        by_fmt = 1.0 if _DIVIDES.search(bare) and "{" not in fmt else in_fmt[0][1] if in_fmt and in_fmt[0][1] > 1 else None
        scaled = any(v.scale > 1 for v in full)
        by_title, most = _scale_said(title, scaled), max((v.scale for v in full if v.money or v.scale > 1), default=1.0)

        def number(n, v):
            if not isinstance(v, _Figure):
                return v
            x, said = v.number, by_fmt or _scale_said(n, scaled) or by_title
            if v.money or v.scale > 1:
                x = x if (said or most) == v.scale else x * v.scale / (said or most)
            elif v.cell and not v.kind and said and _CUR_NAMED.search(f"{n} {title} {fmt}"):      # a bare cell in a chart of money
                if v.heading:
                    x = x if said == v.heading else x * v.heading / said
                elif said >= 1e6 and abs(x) >= 1e6:
                    raise ValueError(f'p.{part}(): "{v.name}" is {v} and the chart is in another unit. Give the cell a form in d.figures(), such as ("model.xlsx", "Model!B2", "EUR 0.0m").')
            elif v.kind == "%" and "%" in bare:
                x /= 100
            elif v.kind == "bps" and "%" in bare:
                x /= 10000
            elif v.kind == "bps" and "%" in str(title) and not re.search(r"\bbps\b|basis point", str(title), re.I):
                x /= 100
            return float(f"{x:.12g}")
        return {n: [number(n, read.get((n, j), v)) for j, v in enumerate(vs)] for n, vs in series.items()}

    def _chart(self, box, kind, names, series, title, fmt, legend=True, make=None):
        """make(box): draws a chart of another kind than one with names along an axis, and returns its frame."""
        series = series if isinstance(series, dict) else dict(series)
        _as_long(names, series)
        heads, top, head_at = self._head(box, title, "Chart title")
        if not title and not make:                           # the axes of a scatter say what its points measure
            self.fault('nobody can tell what the chart shows: give it title="EBITDA by site, € million"')
        room = Box(box.x, box.y + top(0), box.w, max(1, box.h - top(0)))
        gf = make(room) if make else self._new_chart(room, kind, names, series, title)
        ch = gf.chart
        ch.has_legend = False
        if legend and len(series) > 1:
            self._legend(ch, series, box.w)
        least, most = (1.7, max(3.5, box.w)) if W > H else (1.5, max(2.6, 0.8 * box.w))
        if box.w < 2.8:
            self.fault("a chart is too narrow to read: give it a wider box")

        def put(step, y, h):
            head_at(step, y)
            _down([gf], y + top(step), max(least, h - top(step)))
            return top(step) + max(least, h - top(step))
        self._add(f"the chart {str(title)[:40]!r}", box, [*heads, gf], lambda step: top(step) + least, put, lambda step: top(step) + most, flex=True)
        self.parts[-1].data = _read_from_right([str(n) for n in names]), [(str(n), list(v)) for n, v in series.items()]          # for the numbers of the marks
        return ch

    def _new_chart(self, b, kind, names, series, title):
        names = _read_from_right(names)
        gf = self.slide.shapes.add_chart(kind, Inches(b.x), Inches(b.y), Inches(b.w), Inches(b.h), _chart_data(names, series.items()))
        gf.name, ch = "Chart", gf.chart
        gf._element.nvGraphicFramePr.cNvPr.set("descr", f"{title or 'Chart'}. " + "; ".join(     # read out to people who can't see it
            f"{s}: " + ", ".join(f"{_one_line(n)} {round(v, 2):g}" for n, v in zip(names, vs) if v is not None)
            for s, vs in series.items() if s not in ("Below", "Label"))[:900])
        ch.font.size = Pt(LABEL)
        ch.font.color.theme_color = INK
        ch.has_title = False
        ch.has_legend = False
        ca = ch.category_axis
        ca.has_major_gridlines = ch.value_axis.has_major_gridlines = False
        ca.format.line.color.theme_color = MUTED
        ca.tick_label_position, ca.major_tick_mark = XL_TICK_LABEL_POSITION.LOW, XL_TICK_MARK.NONE
        if kind not in (XL_CHART_TYPE.BAR_CLUSTERED, XL_CHART_TYPE.BAR_STACKED):
            _write_under(ch, names, b.w - (0.4 if kind == XL_CHART_TYPE.LINE else 0))
        return gf

    def _legend(self, ch, series, wide):
        """The names of the series over the chart, where they cannot stand beside what they name."""
        ch.has_legend = True
        ch.legend.position, ch.legend.include_in_layout = XL_LEGEND_POSITION.TOP, False
        ch.legend.font.size = Pt(LABEL)
        key = (0.75 if ch.chart_type == XL_CHART_TYPE.LINE else 0.35) * max(1, LABEL / _SCREEN["LABEL"])          # the sign before each name, and the gap after it: larger on a wall
        if not self.deck.rtl and sum(key + _wide(str(n), LABEL) for n in series) < wide:
            # it starts where the heading and the page start; one of two lines is left where it falls, as only then is
            # room kept for it: it stood on the axis' top figure
            lay = ch.legend._element.find(qn("c:layout"))
            if lay is None:
                lay = etree.Element(qn("c:layout"))
                ch.legend._element.find(qn("c:legendPos")).addnext(lay)
            for old in list(lay):                            # a legend is written again when the chart gets another height
                lay.remove(old)
            man = etree.SubElement(lay, qn("c:manualLayout"))
            for k, v in (("xMode", "edge"), ("yMode", "edge"), ("x", "0.004"), ("y", "0.012")):
                etree.SubElement(man, qn("c:" + k)).set("val", v)
        for ser in ch._chartSpace.iterfind(".//" + qn("c:lineChart") + "/" + qn("c:ser")):
            if ser.find(f"{qn('c:spPr')}/{qn('a:ln')}/{qn('a:noFill')}") is not None:         # the numbers of the marks and the sum over a stack
                _not_in_legend(ch, ser)

    def picture(self, box, path, about=""):
        """A picture inside the box, never stretched. about: what it shows, for people who can't see it."""
        self.made.append(("picture", box, {"about": about}))
        pic = self.slide.shapes.add_picture(str(path), Inches(box.x), Inches(box.y))
        f = min(Inches(box.w) / pic.width, Inches(box.h) / pic.height)
        pic.width, pic.height = Emu(int(pic.width * f)), Emu(int(pic.height * f))
        pic.name = "Picture"
        pic._element.nvPicPr.cNvPr.set("descr", about)
        high = Emu(pic.height).inches

        def put(step, y, h):
            _down([pic], y)
            return high
        self._add("the picture", box, [pic], lambda step: high, put)


# ------------------------------------------------------------------------------------------------------- small parts
def _flat(items):
    return [str(x) for it in items for x in (it if isinstance(it, (list, tuple)) else [it])]


_STEPS_TURNED, _GRID_TURNED, _PLAN_TURNED = "Steps from the right", "Table from the right", "Plan from the right"          # their columns are written the other way round and not marked rtl="1", which LibreOffice does not know
_STEP_HEADS = {"en": ("Date", "Step", "Owner"), "fr": ("Date", "Étape", "Responsable"), "de": ("Termin", "Schritt", "Zuständig"), "es": ("Fecha", "Paso", "Responsable"),
               "ar": ("الموعد", "الخطوة", "المسؤول")}
_SMALL_WORDS = {"en": "the and of to for by with from", "fr": "les des et du une au aux pour dans est sur", "de": "der die das und den dem ein eine mit für ist im zum zur",
                "es": "el los las del una para con por se"}


def _page_tongue(title, text):
    """The language of a page where the kit adds a word of its own: "en", "fr", "de", "es" or "ar", and "" when in doubt. The title says whether
    it is Arabic: an English page may quote Arabic, and the other way round."""
    def arabic(t):
        return sum(1 if _ARABIC.search(w) else -1 for w in re.findall(r"[^\W\d_]+", _plain(t))) > 0
    words = re.findall(r"[^\W\d_]+", _plain(f"{title} {text}").casefold())
    if arabic(title):
        return "ar" if sum(w.startswith("ال") or w in ("في", "من", "على", "إلى") for w in words) > 1 else ""
    found = sorted(((sum(w in small.split() for w in words), name) for name, small in _SMALL_WORDS.items()), reverse=True)
    return found[0][1] if found[0][0] > 1 and found[0][0] > found[1][0] else ""


_AXIS_FROM = {"en": "axis starts at", "fr": "axe à partir de", "de": "Achse ab", "es": "eje desde", "ar": "المحور يبدأ من"}
_AXIS_SAID = re.compile(rf"\s*\((?:{'|'.join(_AXIS_FROM.values())})[^)]*\)")
_CASE_HEADS = {"en": ("Situation", "Approach", "Result"), "fr": ("Situation", "Démarche", "Résultat"), "de": ("Ausgangslage", "Vorgehen", "Ergebnis"),
               "es": ("Situación", "Enfoque", "Resultado"), "ar": ("الوضع", "النهج", "النتيجة")}


def _kit_tongue(deck, title, *texts, doubt="en"):
    """The language of a word that the kit has to add: that of the title with the first of these texts that shows it, else with the titles of the
    deck, and English or what doubt= says when nothing shows it. A few letters tell Hebrew, Persian and Urdu, for which the kit has no words."""
    texts = [*texts, " ".join([texts[-1], *(deck._story_title(p) for p in deck.pages)])]
    if deck.rtl and re.search(r"[\u0600-\u06ff]", title):
        return doubt if re.search(r"[پچژگکیےٹڈڑ]", f"{title} {texts[0]}") else "ar"
    return next(filter(None, (_page_tongue(title, t) for t in texts)), doubt and _font["tongue"] or doubt)


def _page_word(rtl, text):
    """What stands before the number of a page."""
    if rtl:
        return "עמוד" if re.search(r"[\u05d0-\u05ea]", text) else "صفحة"
    return {"de": "Seite", "es": "página"}.get(_page_tongue("", text), "page")


def _entries(items, box, example):
    """The entries of a timeline or of steps as lists of texts. A lone text would be drawn letter by letter."""
    _in_a_box(box)
    if not items or any(not isinstance(it, (list, tuple)) or not it for it in items):
        raise ValueError(f"{example[2:example.index('(')]} needs a date and what happens for each entry, in brackets, such as {example}")
    return [["" if x is None else str(x) for x in it] for it in items]


def _indent():
    return 0.25 * UNIT if W > H else 0.18


def _tall(paras, size, width, space):
    """The height of paragraphs with this space (points) between them."""
    return sum(_lines(p, size, width) for p in paras) * _high(size) + space * (len(paras) - 1) / 72


def _type(shape, size, space=None):
    pars = shape.text_frame.paragraphs
    for i, par in enumerate(pars):
        for run in par.runs:
            run.font.size = Pt(size)
        if space is not None and i < len(pars) - 1:
            par.space_after = Pt(round(space, 1))


def _down(shapes, y, h=None):
    for x in shapes:
        x.top = Inches(y)
        if h is not None:
            x.height = Inches(h)


def _place(shape, b):
    shape.left, shape.top, shape.width, shape.height = Inches(b.x), Inches(b.y), Inches(b.w), Inches(b.h)


def _style(ph, size, color, side, anchor):
    body = ph._element.txBody
    pr = body.find(qn("a:bodyPr"))
    for k, v in {"anchor": anchor, "lIns": "0", "rIns": "0", "tIns": "0", "bIns": "0"}.items():
        pr.set(k, v)
    for auto in list(pr):
        pr.remove(auto)
    lst = body.find(qn("a:lstStyle"))
    for old in list(lst):
        lst.remove(old)
    lvl = etree.SubElement(lst, qn("a:lvl1pPr"))
    for k, v in {"marL": "0", "indent": "0", "algn": side, "rtl": "1" if side == "r" else "0"}.items():
        lvl.set(k, v)
    _spaced(lvl, size > 20)
    etree.SubElement(lvl, qn("a:buNone"))
    run = etree.SubElement(lvl, qn("a:defRPr"))
    run.set("sz", str(size * 100))
    run.set("b", "1" if size > 20 else "0")
    run.set("cap", "none")
    etree.SubElement(etree.SubElement(run, qn("a:solidFill")), qn("a:schemeClr")).set("val", color)
    for own in body.iterfind(".//" + qn("a:fld") + "/" + qn("a:rPr")):     # LibreOffice draws a page number in the master's pale grey
        for old in list(own):
            own.remove(old)
        own.set("sz", str(size * 100))
        etree.SubElement(etree.SubElement(own, qn("a:solidFill")), qn("a:schemeClr")).set("val", color)
        etree.SubElement(own, qn("a:latin")).set("typeface", "+mn-lt")


def _spaced(ppr, title=False):
    """The line spacing that _high() counts with, as a share of the font's own line, so it holds when somebody changes the size of type."""
    if abs(_font["high"][bool(title)] - _font["own"]) > 0.01:
        for old in ppr.findall(qn("a:lnSpc")):
            ppr.remove(old)
        own = etree.Element(qn("a:lnSpc"))
        etree.SubElement(own, qn("a:spcPct")).set("val", str(round(_font["high"][bool(title)] / _font["own"] * 100000)))
        ppr.insert(0, own)


def _signed(text):
    """In a line that runs right to left a sign is drawn behind its figure, "35%\u2212", unless a mark says that the two run left to right.
    It stands before the currency too, which stays part of the figure for whoever reads the file: "USD \u22125.2m".
    A line without a letter that is read from the right has a mark at both ends, or its full stop would stand at its head."""
    if _font["rtl"] and re.search("[A-Za-z]", text) and not _ARABIC.search(text) and not (text[0].isalpha() and text[-1].isalnum()):
        return f"\u200e{text}\u200e"
    return re.sub(r"(?<![\w.,)\u200e])((?:[A-Z]{3}\u00a0|[$€£¥])?[\u2212+-](?:[A-Z]{3}\u00a0|[$€£¥])?)(?=[\d\u0660-\u0669])", "\u200e\\1", text) if _font["rtl"] else text


def _unmarked(text):
    """A text without the marks that say which way it runs: they are the kit's, and no reader sees them."""
    return re.sub("[\u200e\u200f\u2060]", "", text)


def _fill(par, text, size, color, bold):
    if abs(_font["high"][0] - _font["own"]) > 0.01:
        _spaced(par._p.get_or_add_pPr())
    cell = par._p.getparent().getparent().tag == qn("a:tc")
    for i, bit in enumerate(re.split(r"\*\*(.+?)\*\*", _signed(_held(text, not cell)))):
        if bit or not i:
            run = par.add_run()
            run.text = bit
            run.font.size, run.font.bold = Pt(size), bool(bold or i % 2)
            if isinstance(color, RGBColor):
                run.font.color.rgb = color
            else:
                run.font.color.theme_color = color


def _one_line(text):
    return " ".join(str(text).split())


def _some(names):
    """A few names for a sentence: "Hull, York and 3 more"."""
    return ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")




def _as_long(names, series):
    bad = next((n for n, v in series.items() if len(v) != len(names)), None)
    if bad is not None:
        raise ValueError(f"{bad!r} has {len(series[bad])} values for {len(names)} names")


_A_LIMIT = (r"(?:limits?|covenants?|ceiling|threshold|hurdle(?: rate)?|targets?|goal|break-?even(?: point)?"
            r"|limite|plafond|seuil|objectif|cible|l[ií]mite|umbral|objetivo|\w*grenze|höchstwert|mindestwert|\w*ziel|zielwert)")
_A_LEAST = (r"(?:(?:the|our|your|their|its|required|agreed|legal|allowed|covenant|contract|bank(?:['’]s)?|price|rate|cash)\s+){0,3}"          # "Loyer minimum" and "Ground floor" are figures of their own
            r"(?:minimum|maximum|m[ií]nimo|m[áa]ximo|floor|capacity)")
_A_LIMIT_IS_NAMED = re.compile(                              # "Your limit", "Bank covenant", "Limit of the bank"; the words after it say whose it is
    rf"(?i)(?!(?:.*\s)?(?:over|above|below|under|within|outside|past|up to|to|at|on|off|in|from|near|against|no|non|breach\w*|broke\w*|missed|au-dessus|sous|über|unter|sobre|bajo)\s)(?:[^\W\d][\w'’.&-]*\s+){{0,3}}{_A_LIMIT}"
    r"|(?:most|least|worst|highest|lowest|maximum|minimum)\s(?:.*\s)?(?:allowed|permitted|(?:we|you|they) may \w+)"
    rf"|{_A_LEAST}|(?:{_A_LIMIT}|{_A_LEAST})\s+(?:of|set|by|from|allowed|required|agreed|de|du|des|del|der|von|laut)(?!\w).*"
    r"|(?:ال)?(?:حد|سقف|هدف)(?:\s+(?:الأقصى|الأدنى)(?:\s+(?:المسموح|المطلوب|المتفق)(?:\s.*)?)?|\s+(?!الأقصى|الأدنى)\w+)?")


def _named_limit(name):
    """Does the name of a series say that it is a limit, a target or the like? As the thing that is named, as in "Your limit 4.0x", not as a
    word inside another name: "Minimum rent", "Limit orders", "Speed limit fines" and "Above the limit" are figures of their own."""
    said = re.sub(r"[(\[][^)\]]*[)\]]", " ", str(name))
    said = " ".join(re.sub(r"(?<![^\W\d_])(?:[A-Z]{3}\s?)?[-+−]?[$€£]?[\d٠-٩][\d٠-٩.,٫٬\s]*(?:%|٪|x\b|[a-z]{1,2}\b)?|[:;,=]", " ", said).split())
    return bool(_A_LIMIT_IS_NAMED.fullmatch(said))


def _limits(series, by_name=False):
    """The series that hold one figure all along, beside others that move: a covenant, a minimum, a target. Two equal figures can be chance, so over
    two names it must be named as a limit, and with by_name over more as well."""
    flat = [n for n, v in series.items() if None not in v and len(set(v)) == 1 and (len(v) > 2 and not by_name or len(v) > 1 and _named_limit(n))]
    return flat if len(flat) < len(series) else []


def _fits_all(series):
    """The number format that says what a reader needs and no more: 57.2 and 1,240, but 0.4 beside 120 keeps its place."""
    full = [abs(float(v)) for vs in series.values() for v in vs if v]
    if all(v == int(v) for v in full) or max(full) >= 1000 or max(full) >= 100 and min(full) >= 2:
        return "#,##0"
    return "#,##0.00" if max(full) < 1 else "#,##0.0"


def _places(fmt):
    m = re.search(r"0\.(0+)", fmt)
    return len(m[1]) if m else 0


def _times_100(fmt):
    """What a number format makes of a figure: 0% writes 0.25 as 25%. In 0"%" the sign is only written."""
    return 100 if "%" in _bare(fmt) else 1


def _finer(fmt, v):
    """The format, with the places that a figure needs which it would write as nothing: 0.1 beside 9 billion is no 0."""
    x, n = abs(v or 0) * _times_100(fmt), _places(fmt)
    if not x or round(x, n) or "{" in fmt or _DIVIDES.search(_bare(fmt)):
        return fmt
    return re.sub(r"0(?:\.0+)?(?![0#,.])", "0." + "0" * min(12, next((k for k in range(n, 12) if round(x, k)), 12)), fmt, count=1)


_COMMAS = {"fr": ("[$-40C]", "\u202f"), "de": ("[$-407]", "."), "es": ("[$-C0A]", ".")}          # 1,234.5 in a number format, and what stands between the thousands


def _local(text):
    """A figure as the language of the deck writes it: 1,234.5 is 1.234,5 in German."""
    group = _COMMAS.get(_font["tongue"], ("", ""))[1]
    return re.sub(r"\d[\d,]*(?:\.\d+)?", lambda m: m[0].replace(",", ";").replace(".", ",").replace(";", group), text) if group else text


def _in_tongue(code):
    """A number format of a chart that writes the comma of the language."""
    lead = _COMMAS.get(_font["tongue"], ("", ""))[0]
    return ";".join(re.sub(r"^((?:\s*\[(?:[A-Za-z]{3,}\s*\d*|[<>=][^\]]*)\])*)", lambda m: m[0] + lead, part) if lead and lead not in part and re.search(r"[0#]", part) else part
                    for part in code.split(";"))


def _say(fmt, v):
    """One figure as the chart's number format writes it, with every place it has: 3.75x, not 3.8x."""
    v, n = v * _times_100(fmt), _places(fmt)
    while n < 3 and abs(round(v, n) - v) > 1e-9:
        n += 1
    before, _, after = re.sub(r"[\"\\\\]", "", fmt.split(";")[0]).partition("0" if "#" not in fmt else "#")
    return before + _local(f"{v:{',' if ',' in fmt else ''}.{n}f}".replace("-", "\u2212")) + re.sub(r"^[#0,.]*", "", after)


def _writer(fmt):
    """What "{:,.0f}" makes of a figure, with a half rounded up as the labels of a chart round it: 834.5 is 835 there and here."""
    m = re.search(r"\{[^{}]*?(?:\.(\d+))?([f%])\}", fmt)
    if not m:
        return lambda v: _local(fmt.format(v))
    places = decimal.Decimal(1).scaleb(-(int(m[1] or 6) + 2 * (m[2] == "%")))
    return lambda v: _local(fmt.format(float(decimal.Decimal(repr(float(v))).quantize(places, decimal.ROUND_HALF_UP)) if math.isfinite(v) else v))


def _limit(name, fmt, v):
    """The name of a limit with its figure, unless the name says it: "Hurdle 20%" and not "Hurdle 20% 20.0"."""
    own = [float(x.replace(",", "." if _font["tongue"] in _COMMAS and "." not in x else "")) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", str(name)) if x.count(",") < 2]
    if _font["tongue"] in _COMMAS:                           # "Grenze 1.000", "Seuil 12 500,5"
        own += [float(re.sub(r"[.\s]", "", x).replace(",", ".")) for x in re.findall(r"(?<![\d.,])\d{1,3}(?:[.\s]\d{3})+(?:,\d+)?(?![\d.,]*\d)", str(name))]
    return str(name) if any(abs(x - y) < 1e-6 for x in own for y in (v, v * 100)) else _name_and_figure(str(name), _say(fmt, v))


def _axis(lo, hi, fmt, low=None):
    """(where the axis starts, where it ends, its step): about four steps, each a figure the format can write. It starts at
    zero unless every figure lies far from it, when the lines would be one flat band at the top."""
    start = low if low is not None else 0 if 0 <= lo < 0.5 * hi else lo - 0.3 * (hi - lo) if lo != hi else lo * (0.8 if lo > 0 else 1.2)
    least = 10.0 ** -(_places(fmt) + (2 if _times_100(fmt) > 1 else 0))
    want, step = max((hi - start) / 4, least), least
    for k in range(40):
        step = least * (1, 2, 5)[k % 3] * 10 ** (k // 3)
        if step >= want * 0.8:
            break
    start = low if low is not None else math.floor(start / step + 1e-9) * step
    if low is None and lo >= 0:
        start = max(0, start)
    end = start + math.ceil((hi - start) / step + 0.15) * step
    return round(start, 6), round(end, 6), round(step, 6)


def _from_zero(ch, series):
    """Bars are read by their length: PowerPoint would start them at, say, 80 when all figures are near 100."""
    flat = [v for vs in series.values() for v in vs if v is not None]
    if flat and min(flat) >= 0:
        ch.value_axis.minimum_scale = 0
    elif flat and max(flat) <= 0:
        ch.value_axis.maximum_scale = 0


def _dashed(s):
    s.smooth = False
    s.format.line.width, s.format.line.dash_style = Pt(1.75), MSO_LINE.DASH
    s.format.line.color.theme_color = INK


def _dots_between_gaps(s, color, tone):
    """A figure with a gap before and after it: no line reaches it, so it is a dot."""
    vs = [None, *s.values, None]
    for j in range(len(vs) - 2):
        if vs[j + 1] is not None and vs[j] is None and vs[j + 2] is None:
            dot = s.points[j].marker
            dot.style, dot.size = XL_MARKER_STYLE.CIRCLE, 7
            dot.format.fill.solid()
            tone(dot.format.fill, color)
            dot.format.line.fill.background()


def _own_label(lab, fmt, bold=False):
    """The figure of one point, for a point that has its label in a place of its own."""
    lab.has_text_frame = False
    dl = lab._get_or_add_dLbl()
    dl.find(qn("c:showVal")).set("val", "1")
    lab.font.size, lab.font.bold = Pt(LABEL), bold
    for old in dl.findall(qn("c:numFmt")):                       # labels are written again after every layout, and PowerPoint asks to repair two
        dl.remove(old)
    num = etree.Element(qn("c:numFmt"))
    num.set("formatCode", _minus(fmt))
    num.set("sourceLinked", "0")
    dl.insert(1 + (dl.find(qn("c:layout")) is not None), num)


def _unseen_title(axis, words):
    """Says what a small chart measures to whatever reads the file. A reader has it once, over all of them, and does not see this one."""
    axis.has_title = True
    title = axis.axis_title
    title.text_frame.text = str(words)
    run = title.text_frame.paragraphs[0].runs[0]
    run.font.size, run.font.bold, run.font.color.theme_color = Pt(1), False, PAPER
    _title_at(title, 0, 0)


def _title_at(title, x, y):
    """The name of an axis stands with its upper left corner at these shares of the chart, and the plot area keeps its size."""
    lay = title._element.find(qn("c:layout"))
    if lay is None:
        lay = etree.Element(qn("c:layout"))
        title._element.find(qn("c:tx")).addnext(lay)
    man = etree.SubElement(lay, qn("c:manualLayout"))
    for k, v in (("xMode", "edge"), ("yMode", "edge"), ("x", f"{x:.5g}"), ("y", f"{y:.5g}")):
        etree.SubElement(man, qn("c:" + k)).set("val", v)
    over = title._element.find(qn("c:overlay"))
    if over is None:
        over = etree.Element(qn("c:overlay"))
        lay.addnext(over)
    over.set("val", "1")


def _axis_name(axis, lines, upright, x, y, rtl):
    """What an axis measures, in one or two lines, at a place of its own: LibreOffice set the upright one over the figures of its axis."""
    axis.has_title = False                                   # of the layout before this one
    axis.has_title = True
    frame = axis.axis_title.text_frame
    for i, line in enumerate(lines):
        par = frame.paragraphs[0] if not i else frame.add_paragraph()
        run = par.add_run()
        run.text = _signed(line)
        run.font.size, run.font.bold, run.font.color.theme_color = Pt(LABEL), False, INK
        if rtl:
            par._p.get_or_add_pPr().set("rtl", "1")
    for k, v in (("rot", "-5400000" if upright else "0"), ("vert", "horz")):
        frame._txBody.find(qn("a:bodyPr")).set(k, v)
    _title_at(axis.axis_title, x, y)


def _names_in_lines(names, room):
    """The names beside bars that lie down, a longer one in lines that fit this room. The programs break a long name each in its own way and
    take the room for it from the bars, and what the kit lays over them would stand beside its place."""
    return ["\n".join(x for part in str(n).split("\n") for x in (_in_lines(part, LABEL, room) if _wide(part, LABEL) > room else [part])) for n in names]


def _in_lines(text, size, width):
    """The words of a text in lines of this width. A line keeps the space at its end, so that the words stay apart for who reads the file."""
    out = []
    for word in str(text).split():
        if out and _wide(f"{out[-1]} {word}", size) <= width:
            out[-1] += f" {word}"
        else:
            out.append(word)
    return [line + " " * (i < len(out) - 1) for i, line in enumerate(out)]


def _name_and_figure(name, figure):
    """"Leeds 12" at the end of a line, and "Phase 2: 12" where the name ends in a figure itself."""
    return f"{name}{_after_name(name)}{figure}"


def _after_name(name):
    return ": " if re.search(r"\d\W*$", name) else " "


def _name_label(lab, figure, down, name=""):
    """The label of a point says the name of its series too, and stands so far lower (a share of the chart) than its place."""
    dl = lab._get_or_add_dLbl()
    dl.find(qn("c:showSerName")).set("val", str(int(bool(name))))
    dl.find(qn("c:showVal")).set("val", str(int(figure)))
    gap = etree.Element(qn("c:separator"))
    gap.text = _after_name(name)
    dl.find(qn("c:showBubbleSize")).addnext(gap)
    dl.find(qn("c:txPr") + "/" + qn("a:bodyPr")).set("wrap", "none")
    _moved(dl, down)


def _moved(dl, down):
    """The label stands so far lower (a share of the chart) than its place."""
    if dl.getparent().find(qn("c:extLst")) is None:                # or a label that is moved is tied to its point by a line
        dl.getparent().append(parse_xml('<c:extLst xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart"><c:ext uri="{CE6537A1-D6FC-4f65-9D91-7224C49458BB}" '
                                        'xmlns:c15="http://schemas.microsoft.com/office/drawing/2012/chart"><c15:showLeaderLines val="0"/></c:ext></c:extLst>'))
    if abs(down) > 0.002:
        lay = etree.Element(qn("c:layout"))
        man = etree.SubElement(lay, qn("c:manualLayout"))
        for k, v in (("x", 0), ("y", down)):
            etree.SubElement(man, qn("c:" + k)).set("val", f"{v:.5f}")
        dl.find(qn("c:idx")).addnext(lay)


def _finer_label(s, j, fmt, where, color):
    """The figure of a point gets a format of its own where the one of the chart would write it as nothing."""
    v = s.values[j]
    if v and _finer(fmt, v) != fmt:
        lab = s.points[j].data_label
        lab.position = where
        _own_label(lab, _finer(fmt, v))
        lab.font.color.theme_color = color


def _no_label(s, j):
    dl = s.points[j].data_label._get_or_add_dLbl()
    for old in list(dl)[1:]:
        dl.remove(old)
    etree.SubElement(dl, qn("c:delete")).set("val", "1")


def _chart_data(names, series):
    """What a chart draws and its sheet holds. series: [(name, values)]."""
    cd = CategoryChartData()
    cd.categories = [str(n) for n in names]
    for n, vs in series:
        cd.add_series(str(n), [None if v is None else float(f"{v:.12g}") for v in vs])       # whole, as 17.448% cut to 17.45% shows as 17.5%
    return cd


def _point_data(names, at):
    """What a chart of points draws and its sheet holds: a series for each point, (x, y) or (x, y, size)."""
    cd = BubbleChartData() if len(at[0]) > 2 else XyChartData()
    for n, p in zip(names, at):
        cd.add_series(str(n)).add_data_point(*(float(f"{v:.12g}") for v in p))
    return cd


def _see_through(ch):
    """What stands behind the chart shows, in every program."""
    clear = '<c:spPr xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:noFill/><a:ln><a:noFill/></a:ln></c:spPr>'
    space = ch._chartSpace
    space.find(".//" + qn("c:plotArea")).append(parse_xml(clear))
    space.find(qn("c:chart")).addnext(parse_xml(clear))


_ENDS_SAID = re.compile(r"(?<![\w.,])([-\u2212]?\d+(?:\.\d+)?)\s?%?\s?(?:to|-|\u2013|\u2014|bis|à|a|إلى|الى)\s?([-\u2212]?\d+(?:\.\d+)?)(?![\w]|[.,]\d)")
_SIZE_SAID = re.compile(r"(?i)\b(?:sizes?|sized|dots?|bubbles?|circles?|areas?|größe|kreise?|blasen?|taille|bulles?|cercles?|tamaño|círculos?|burbujas?)\b|حجم|دائرة|دوائر|فقاع")


def _all_years(vs):
    """Whether these can be the years in which something opened: 2019, and not 2,019."""
    return all(1900 <= v <= 2100 and v == int(v) for v in vs)


# An axis of years says so: "Year", "Opened", "Year of opening", "Opening year". Any other whole numbers between 1900 and 2100 are counted, as
# 1,950 may be people, a price, "Units a year" or "Stores opened".
_YEARS_SAID = re.compile(r"""(?ix)\W*(?:
    (?:when|since|date|depuis|seit|desde)(?:\s\D*)?
    | years?(?:\s(?:of|in|built|opened|founded|bought|started|when|it|we|they)\b\D*)? | (?!(?:a|per|each|every|by|this|last|next|one|first)\s)[^\W\d]+\syear
    | (?:opened|opening|opens|built|founded|established|started|launched|bought|acquired|completed|renewed|expiry|expires|vintage)(?:\s(?:in|on|date|year))?
    | (?:date|ann[ée]e)(?:\s(?:de|d['’]|du|des)\D*)? | ouvert(?:ure)?(?:\sen)? | construit(?:\sen)?
    | (?:[^\W\d]+)?jahr(?:\s(?:der|des)\D*)? | er[öo]ffnet | gebaut | gegr[üu]ndet | a[ñn]o(?:\sde\D*)?
    | (?:سنة|سنوات|عام|تاريخ|منذ)(?:\s\D*)? | الافتتاح | التأسيس
    )\W*""")


def _years_on(headings, vs):
    """Whether these figures of the points of a chart are years, by what the axis they are read from says. In doubt they are figures."""
    return _all_years(vs) and (not headings or any(_YEARS_SAID.fullmatch(h.text) for h in headings) and not any(h.unit not in ("", "year") or h.cur or h.scale for h in headings))


def _ends_in_arabic(words):
    """"السهولة، 0 to 10" with its ends in the language of the axis: the "to" of another alphabet turned the line round, "10 السهولة، 0 to"."""
    end = r"[-\u2212]?[\d٠-٩]+(?:[.,٫][\d٠-٩]+)?(?:\s?[%٪])?"
    return re.sub(rf"(?<![\w.,])(?:from\s+|من\s+)?({end})\s?(?:to|bis|à|a|-|\u2013|\u2014)\s?({end})(?![\w])", r"من \1 إلى \2", str(words)) if _ARABIC.search(str(words)) else words


def _point_axis(words, vs, fmt, halves):
    """(low, high, step, None or the place of a point that lies outside the ends the name gives). The name of an axis can say its ends,
    "Ease, 0 to 10"; they count when every point lies between them. halves: the axis is cut in the middle, by the lines of a two-by-two."""
    said = _ENDS_SAID.search(str(words).translate(_DIGITS))
    low, high = (float(x.replace("\u2212", "-")) for x in said.groups()) if said else (0.0, 0.0)
    out = [j for j, v in enumerate(vs) if not low <= v <= high] if low < high else []
    if low < high and not out:
        low, high, step = low, high, 0
        nice = [m * 10.0 ** k for k in range(math.floor(math.log10(high - low)) - 1, math.ceil(math.log10(high - low)) + 1) for m in (1, 2, 2.5, 5)]
        nice = [x for x in nice if 2 <= (high - low) / x <= 12 and _divides(x, high - low) and _divides(x, low)]
        step = min(nice, key=lambda x: abs((high - low) / x - 5), default=high - low)
    else:
        a, b = min(vs), max(vs)
        if halves and a < 0 < b and min(-a, b) >= 0.2 * max(-a, b):          # losses and gains: the line between the corners is zero
            _, high, step = _axis(0, max(-a, b), fmt)
            low = -high
        else:
            low, high, step = _axis(a, b, fmt)
    half = (high - low) / 2
    if halves and (_divides(half, low) or not step or not _divides(step, half)):
        step = half                                          # LibreOffice counts its steps from zero, so only then its middle is the middle
    stray = out[0] if low < high and said and out and len(out) < len(vs) / 2 and float(said[1].replace("\u2212", "-")) in (0, 1) else None
    return low, high, step, stray


def _divides(step, v):
    return step > 0 and abs(v / step - round(v / step)) < 1e-6


def _tick_format(fmt, ticks):
    """The format for the figures at an axis: with as many places as its steps have, 0 and 10 beside points of 4.1, and 2.5 between 0 and 5."""
    if _DIVIDES.search(_bare(fmt)):
        return fmt
    full = [t * _times_100(fmt) for t in ticks]
    n = next((k for k in range(5) if all(abs(t - round(t, k)) < 1e-6 * max(1.0, abs(t)) for t in full)), 5)
    return re.sub(r"0(?:\.0+)?(?![0#,.])", "0." + "0" * n if n else "0", fmt, count=1)


def _around(p, r):
    return p[0] - r, p[1] - r, p[0] + r, p[1] + r


def _crossing(a, b, apart=0.02):
    """Whether two boxes (left, foot, right, top) touch."""
    return min(a[2], b[2]) - max(a[0], b[0]) > -apart and min(a[3], b[3]) - max(a[1], b[1]) > -apart


def _off_each_other(spots, size):
    """The places of round things this wide: one that would lie on another is moved beside it."""
    out = []
    for x, y in spots:
        ways = [(0.0, 0.0), *((far * size * a, far * size * b) for far in (1.1, 2.2) for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, 1), (1, -1), (-1, -1)))]
        free = next(((x + a, y + b) for a, b in ways if all(math.dist((x + a, y + b), o) >= 1.02 * size for o in out)), (x, y))
        out.append(free)
    return out


def _beside(p, r, wide, high, inside):
    """{the place of a label: its box} for a name of this size at a dot with this radius. inside: a large dot can hold its name."""
    (x, y), p = p, XL_LABEL_POSITION
    out = {p.RIGHT: (x + r + 0.06, y - high / 2, x + r + 0.06 + wide, y + high / 2), p.LEFT: (x - r - 0.06 - wide, y - high / 2, x - r - 0.06, y + high / 2),
           p.ABOVE: (x - wide / 2, y + r + 0.03, x + wide / 2, y + r + 0.03 + high), p.BELOW: (x - wide / 2, y - r - 0.03 - high, x + wide / 2, y - r - 0.03)}
    up = high / 2 + 0.03                                         # beside a point in the corner of the axes there is room only over the line
    out |= {(w, up): (l, d + up, r_, u + up) for w, (l, d, r_, u) in list(out.items())[:2]}
    return {p.CENTER: (x - wide / 2, y - high / 2, x + wide / 2, y + high / 2), **out} if inside and wide <= 1.7 * r else out


def _free_places(asked, taken, cuts, area, first):
    """({j: the place of its label}, [the labels without a place]). asked: {j: {place: box}}, the one liked best first. taken: [(box, the j it
    belongs to)]. cuts: lines that a label crosses only when it has no other place. first: the labels that must stand, if any can."""
    def alone(j, n, box):
        bad = sum(_crossing(box, t) for t, own in taken if own != j)
        bad += box[0] < area[0] or box[1] < area[1] or box[2] > area[2] or box[3] > area[3]
        return bad, 10 * sum(_crossing(box, c, 0) for c in cuts) + n
    cost = {j: {w: alone(j, n, box) for n, (w, box) in enumerate(ways.items())} for j, ways in asked.items()}
    now = {}

    def bad(j, w, but=None):
        return cost[j][w][0] + sum(_crossing(asked[j][w], asked[i][v]) for i, v in now.items() if i not in (j, but)), cost[j][w][1]
    for j in sorted(asked, key=lambda j: (j not in first, j)):
        now[j] = min(asked[j], key=lambda w: bad(j, w))
    for _ in range(8):
        before = dict(now)
        for j in now:
            now[j] = min(asked[j], key=lambda w: (bad(j, w), w != now[j]))
        for j, i in itertools.combinations(list(now), 2):    # two that are in each other's way move together
            if _crossing(asked[j][now[j]], asked[i][now[i]]):
                def both(pair):
                    (a, x), (b, y) = bad(j, pair[0], i), bad(i, pair[1], j)
                    return a + b + _crossing(asked[j][pair[0]], asked[i][pair[1]]), x + y
                now[j], now[i] = min(itertools.product(asked[j], asked[i]), key=both)
        if now == before:
            break
    lost = []
    while (hit := [j for j in now if bad(j, now[j])[0]]):
        worst = max(hit, key=lambda j: (j not in first, bad(j, now[j])[0], j))
        lost.append(worst)
        del now[worst]
    return now, sorted(lost)


def _point_name(s, where, size, bold, color, tall):
    """The label of a point is the name of its series. where: its place, or (its place, how many inches it is moved up). tall: the chart."""
    where, up = where if isinstance(where, tuple) else (where, 0)
    lab = s.points[0].data_label
    lab.position = where
    lab.font.size, lab.font.bold, lab.font.color.theme_color = Pt(size), bold, color
    dl = lab._get_or_add_dLbl()
    dl.find(qn("c:showVal")).set("val", "0")
    dl.find(qn("c:showSerName")).set("val", "1")
    dl.find(qn("c:txPr") + "/" + qn("a:bodyPr")).set("wrap", "none")
    if up:
        _moved(dl, -up / tall)


def _pin(ch, x, y, w, h):
    """The plot area without its axes stands at these shares of the chart in every program, so that what is laid over it has a place."""
    area = ch._chartSpace.find(".//" + qn("c:plotArea"))
    lay = area.find(qn("c:layout"))
    if lay is None:
        lay = etree.Element(qn("c:layout"))
        area.insert(0, lay)
    for old in list(lay):
        lay.remove(old)
    man = etree.SubElement(lay, qn("c:manualLayout"))
    for k, v in (("layoutTarget", "inner"), ("xMode", "edge"), ("yMode", "edge"), ("x", x), ("y", y), ("w", w), ("h", h)):
        etree.SubElement(man, qn("c:" + k)).set("val", v if isinstance(v, str) else f"{v:.5f}")


def _pinned(ch):
    """The shares _pin() gave the plot area, None where the program chooses."""
    man = ch._chartSpace.find(".//" + qn("c:plotArea") + "/" + qn("c:layout") + "/" + qn("c:manualLayout"))
    return None if man is None else [float(man.find(qn("c:" + k)).get("val")) for k in "xywh"]


def _unpin(ch):
    man = ch._chartSpace.find(".//" + qn("c:plotArea") + "/" + qn("c:layout") + "/" + qn("c:manualLayout"))
    if man is not None:
        man.getparent().remove(man)


def _read_from_right(names):
    """The names of a chart. An Arabic line that starts with a figure gets the mark that says where to start: LibreOffice put the figure
    at the end of it. The space before the mark keeps a second line at its distance from the first there."""
    start = re.compile(r"(?m)^(?=[\d(+\-\u2212][^\n]*[\u0600-\u06ff])")
    return [start.sub(lambda m: " \u200f" if m.start() else "\u200f", n) if isinstance(n, str) else n for n in names]


def _write_under(ch, names, wide):
    """The names under an axis of this width stand level: every one, or only the first of every 2, 3 .. where months or years are close.
    Left alone, LibreOffice sets two lines aslant, and they took half of the chart. Returns _names_under()."""
    lines, step = _names_under(names, wide / max(1, len(names)))
    ax = ch.category_axis._element
    for old in ax.findall(qn("c:tickLblSkip")):
        ax.remove(old)
    if step > 1:
        new = etree.Element(qn("c:tickLblSkip"))
        new.set("val", str(step))
        [x for x in ax if etree.QName(x).localname in ("crossAx", "crosses", "crossesAt", "auto", "lblAlgn", "lblOffset")][-1].addnext(new)
    font = ch.category_axis.tick_labels.font
    font.size, font.color.theme_color = Pt(LABEL), INK
    body = ax.find(qn("c:txPr") + "/" + qn("a:bodyPr"))
    for k, v in (("rot", "0"), ("vert", "horz")):
        if lines and step == 1:                              # with a step LibreOffice still writes them all, and would break "Jan" in two
            body.set(k, v)
        elif k in body.attrib:
            del body.attrib[k]
    return lines, step


def _names_under(names, pitch):
    """(how many lines the names under an axis take, the step from one to the next that is written). (0, 1) when they do not fit in three lines: then the
    program that draws the chart finds a way of its own. Only times may be left out, as a reader counts on from the others."""
    def fits(width):
        return all(_wide(w, LABEL) <= width for n in names for w in str(n).split()) and max((_lines(str(n), LABEL, width) for n in names), default=1)
    if (got := fits(0.95 * pitch)) and got <= 3:
        return got, 1
    if all(TIME.search(str(n)) for n in names):
        for step in range(2, len(names)):
            if fits(0.95 * pitch * step) == 1:
                return 1, step
    return 0, 1


def _side_by_side(spots, low, high):
    """[(middle, size)] in rising order, moved as little as possible so that none touches the next and all lie between low and high."""
    def held(start, size):
        return max(low, min(start, high - size))
    blocks = []                                              # [where it starts, its size, how many are in it]
    for mid, size in spots:
        blocks.append([held(mid - size / 2, size), size, 1])
        while len(blocks) > 1 and blocks[-2][0] + blocks[-2][1] > blocks[-1][0] + 1e-9:
            b, a = blocks.pop(), blocks.pop()
            size = a[1] + b[1]
            blocks.append([held((a[0] * a[2] + (b[0] - a[1]) * b[2]) / (a[2] + b[2]), size), size, a[2] + b[2]])
    out, sizes = [], iter(size for _, size in spots)
    for at, _, count in blocks:
        for size in itertools.islice(sizes, count):
            out.append(at + size / 2)
            at += size
    return out


# --------------------------------------------------------------------------------------------------- the dates of a plan
_PLAN_MONTHS = {"en": "january february march april may june july august september october november december",
              "fr": "janvier février mars avril mai juin juillet août septembre octobre novembre décembre",
              "de": "januar februar märz april mai juni juli august september oktober november dezember",
              "es": "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre",
              "ar": "يناير فبراير مارس أبريل مايو يونيو يوليو أغسطس سبتمبر أكتوبر نوفمبر ديسمبر"}
_PLAN_FRENCH = "janv. févr. mars avr. mai juin juil. août sept. oct. nov. déc."
_PLAN_HEADS = {"en": ("Workstream", "Task", "Owner"), "fr": ("Chantier", "Action", "Responsable"), "de": ("Bereich", "Aufgabe", "Zuständig"),
               "es": ("Frente", "Tarea", "Responsable"), "ar": ("المسار", "العمل", "المسؤول")}
_PLAN_WAS = {"en": "was", "fr": "avant :", "de": "vorher:", "es": "antes:", "ar": "سابقاً:"}          # the date of a gate that moved
# A plan may count its time from its own start: "Week 5", "Month 3". The words for it, and what stands before the number over a column.
_PLAN_COUNTS = {"day": (r"days?|d|jours?|j|tag|d[ií]a|يوم", {"en": "D", "fr": "J", "de": "T", "es": "D", "ar": "اليوم "}),
                "week": (r"weeks?|wk|w|semaine|sem|s|kw|woche|semana|[أا]سبوع", {"en": "W", "fr": "S", "de": "W", "es": "S", "ar": "الأسبوع "}),
                "month": (r"months?|m|mois|monat|mes|شهر", {"en": "M", "fr": "M", "de": "M", "es": "M", "ar": "الشهر "}),
                "year": (r"years?|y|ann[ée]e|an|jahr|año|سنة|عام", {"en": "Y", "fr": "A", "de": "J", "es": "A", "ar": "السنة "})}
_PLAN_ORDINALS = {w: i for i, ws in enumerate(("first premi[eè]re? erste[sr]? primer 1st 1er [أا]ول[ى]?", "second deuxi[eè]me zweite[sr]? segundo 2nd 2e ثاني[ة]?",
                                          "third troisi[eè]me dritte[sr]? tercer 3rd 3e ثالث[ة]?", "fourth quatri[eè]me vierte[sr]? cuarto 4th 4e رابع[ة]?", "خامس[ة]?", "سادس[ة]?",
                                          "سابع[ة]?", "ثامن[ة]?", "تاسع[ة]?", "عاشر[ة]?"), 1) for w in ws.split()}
_PLAN_PARTS = [(r"(?:start|beginning|begin|d[eé]but|anfang|بداية|مطلع)", 0, 0), (r"(?:early|أوائل)", 0, 1 / 3), (r"(?:mid|middle|mi|mitte|منتصف|أواسط)", 1 / 3, 2 / 3),
            (r"(?:late|أواخر)", 2 / 3, 1), (r"(?:end|fin|ende|نهاية)", 1, 1)]
_PLAN_IDLE = re.compile(r"\b(?:by|until|till|on|from|the|in|of|le|la|du|de|d|des|am|bis|ab|im|del|في|من|حتى|قبل|سنة|عام|"
                   r"mon|tues?|wed|thu(?:rs?)?|fri|sat|(?:mon|tues|wednes|thurs|fri|satur|sun)day|lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|"
                   r"(?:ال)?(?:[أا]حد|[إا]ثنين|ثلاثاء|[أا]ربعاء|خميس|جمعة|سبت))\b")
_PLAN_UNITS = ("day", "week", "month", "quarter", "half", "year")


def _plan_months():
    """{the name of a month, whole or cut short, in the languages of the kit: its number}."""
    out = {**_MONTH_NO, "janv": 1, "févr": 2, "fevr": 2, "juil": 7}
    for names in _PLAN_MONTHS.values():
        for i, name in enumerate(names.split(), 1):
            out[name] = i
            if not _ARABIC.search(name) and name[:3] != "jui":   # juin or juillet
                out.setdefault(name[:3], i)
    return out


def _plan_span(year, month, count):
    """(the first day, the day after the last) of so many months, as numbers of days."""
    end = month - 1 + count
    return dt.date(year, month, 1).toordinal(), dt.date(year + end // 12, end % 12 + 1, 1).toordinal()


def _plan_date(text, day_last=False):
    """(unit, year or None, span) of a date as people write it, where span(year) gives its first day and the day after its last one:
    "12 May", "March 2027", "end of June", "Q3 2027", "2027-05-04", "الربع الأول". A unit "in week" is a place counted from the start of
    the plan, "Week 5", and has no calendar. day_last: "May 27" is the day and not the year. ValueError says what is wrong with the text."""
    told, months = f'"{_one_line(text)}"', _plan_months()
    month = "|".join(sorted(map(re.escape, months), key=len, reverse=True))
    s = " ".join(_level(text).replace("\u00a0", " ").casefold().split())

    def day(y, m, d):
        try:
            first = dt.date(int(y), int(m), int(d)).toordinal()
        except ValueError:
            raise ValueError(f"{told} is a day that does not exist") from None
        return first, first + 1
    if re.search(r"(?<![^\W\d_])fy ?\d", s):                  # it can begin in any month
        raise ValueError(f'{told} is a year of the accounts, and nothing says when it begins: write its months, such as "Apr 2027"')
    if m := re.fullmatch(r"(\d{4})[-/.](\d\d?)(?:[-/.](\d\d?))?(?:[t ]\d\d:.*)?", s):
        if not 1 <= int(m[2]) <= 12:
            raise ValueError(f"{told} is a day that does not exist")
        return ("day", int(m[1]), lambda y: day(y, m[2], m[3])) if m[3] else ("month", int(m[1]), lambda y: _plan_span(y, int(m[2]), 1))
    if m := re.fullmatch(r"(\d\d?)([-/.])(\d\d?)\2(\d{4}|\d\d)", s):
        a, b, y = int(m[1]), int(m[3]), int(_year4(m[4]))
        if a <= 12 and b <= 12 and a != b and m[2] != ".":
            raise ValueError(f"{told} can be day {a} of the month or day {b}, so write the month as a word")
        return "day", y, lambda y: day(y, *((b, a) if b <= 12 else (a, b)))
    if (m := re.fullmatch(r"(\d\d?)[-/.](\d{4})", s)) and 1 <= int(m[1]) <= 12:
        return "month", int(m[2]), lambda y: _plan_span(y, int(m[1]), 1)
    s = re.sub(r"(?<!\w)'(\d\d)(?!\d)", r"20\1", s)
    s = re.sub(r"(?<=\d)(?:st|nd|rd|th|er|e)\b(?=\s+(?:of\s+|de\s+)?(?:" + month + r")\b)|(?<=\d)(?:st|nd|rd|th)$", "", s)
    for word, n in _PLAN_ORDINALS.items():
        s = re.sub(r"\b(?:ال)?" + word + r"\b", str(n), s)
    s = " ".join(_PLAN_IDLE.sub(" ", re.sub(r"[-.,/'()]", " ", s)).split())
    part = None
    if (m := re.fullmatch(r"(?:w c|week commencing|week beginning|week) (?=.*(?:" + month + r"))(.*)", s)) or (m := re.fullmatch(r"(?:w c) (.*)", s)):
        unit, year, span = _plan_date(m[1], day_last)
        if unit == "day":
            return "week", year, lambda y: (span(y)[0], span(y)[0] + 7)
    for words, a, b in _PLAN_PARTS:
        if m := re.fullmatch(words + r"\s+(.+)", s):
            part, s = (a, b), m[1]
            break
    got, y4 = None, r"((?:19|20)\d\d)"
    for unit, (words, _) in _PLAN_COUNTS.items():
        if m := re.fullmatch(r"(?:ال)?(?:" + words + r")\s?(\d{1,3})", s):
            n = int(m[1])
            if n:
                got = "in " + unit, None, lambda y: (n - 1, n)
    s = re.sub(r"^شهر ", "", s)
    if m := re.fullmatch(r"(?:(\d\d?) )?(" + month + r")(?: " + y4 + r"| (\d\d))?", s):
        n, late = months[m[2]], m[4]
        if late and not m[1] and int(late) < 32:                 # "May 27"
            if int(late) > 23 and not day_last:
                raise ValueError(f'{told} can be a day or a year: write "{late} {m[2].capitalize()}" or "{m[2].capitalize()} 20{late}"')
            got = "day", None, lambda y: day(y, n, late)
        else:
            y = int(m[3]) if m[3] else 2000 + int(late) if late else None
            got = ("day", y, lambda y: day(y, n, m[1])) if m[1] else ("month", y, lambda y: _plan_span(y, n, 1))
    elif m := re.fullmatch(r"(" + month + r") (\d\d?) " + y4, s) or re.fullmatch(r"(" + month + r") (\d)", s):
        got = "day", int(m[3]) if m.re.groups > 2 else None, lambda y: day(y, months[m[1]], m[2])
    else:
        for unit, words, count in (("quarter", r"q|t|quarter|trimestre|quartal|(?:ال)?ربع", 3), ("half", r"h|half|semestre|halbjahr|(?:ال)?نصف", 6)):
            for form in (r"(?P<y>(?:20)?\d\d) (?:{0}) ?(?P<n>\d)", r"(?:{0}) ?(?P<n>\d)(?: (?P<y>(?:20)?\d\d))?", r"(?P<n>\d) ?(?:{0})(?: ?(?P<y>(?:20)?\d\d))?"):
                if (m := re.fullmatch(form.format(words), s)) and 1 <= int(m["n"]) <= 12 // count and got is None:
                    first = (int(m["n"]) - 1) * count + 1
                    got = unit, int(_year4(m["y"])) if m["y"] else None, lambda y, count=count, first=first: _plan_span(y, first, count)
        if got is None and (m := re.fullmatch(r"(?:cy ?)?" + y4, s)):
            got = "year", int(_year4(m[1])), lambda y: _plan_span(y, 1, 12)
    if got is None:
        raise ValueError(f"{told} is no date that can be read" if s else "a date is missing")
    if part is None:
        return got
    unit, year, whole = got
    if unit[:3] == "in ":
        return got                                               # "end of week 5" is in week 5

    def piece(y):
        lo, hi = whole(y)
        a, b = (lo + math.floor(p * (hi - lo)) for p in part)
        return (a, b) if a < b else (hi - 1, hi) if part[0] else (lo, lo + 1)
    return unit, year, piece


def _plan_dates(tasks, gates):
    """The time of a plan. tasks: (name, start, end); gates: (name, when, where it was before or ""). Returns (one (first day, day after the
    last) for each task, one (the same, that of the old place or None) for each gate, None where a date is wrong; the finest unit in use;
    the years that were named; what is wrong). A date without a year takes it from the other end of its task or from the only year
    that is named; where that leaves two ways, it is asked for."""
    texts = [t for _, *two in [*tasks, *gates] for t in two if t]
    days = any(re.fullmatch(r"(?i)[^\W\d]+\.? (?:0?[1-9]|1\d|2[0-3])(?:st|nd|rd|th)?", _level(t).strip()) for t in texts)
    read, wrong = {}, []

    def look(name, text):
        try:
            read.setdefault(text, _plan_date(text, days))
            return read[text]
        except ValueError as e:
            wrong.append(f'"{_one_line(name)}": {e}')
    rows = [(name, look(name, a), look(name, b)) for name, a, b in tasks]
    stones = [(name, look(name, when), look(name, was) if was else None) for name, when, was in gates]
    kinds = collections.Counter(d[0] if d[0][:3] == "in " else "date" for d in read.values())
    main = kinds.most_common(1)[0][0] if kinds else "date"
    years = sorted({d[1] for d in read.values() if d[1]})

    def spans(d, near=()):
        """The place of a date in each year that it can stand in."""
        if d[0][:3] == "in ":
            return [d[2](0)]
        out, bad = [], None
        for y in [d[1]] if d[1] else near or years or [2000]:    # no year at all: any one will do, and a leap year has all days
            try:
                out.append(d[2](y))
            except ValueError as e:
                bad = e
        if not out:
            raise bad
        return out

    def odd(name, *said):
        """A plan counts its weeks or names its dates, not both."""
        if any(d and (d[0] if d[0][:3] == "in " else "date") != main for d in said):
            wrong.append(f'"{_one_line(name)}" is dated in another way than the rest: a whole plan counts, "Week 5", or names its dates, "12 May"')
            return True
        return any(d is None for d in said)
    at = []
    for name, a, b in rows:
        at.append(None)
        if odd(name, a, b):
            continue
        try:
            firsts, lasts = spans(a, [b[1], b[1] - 1] if b[1] else ()), spans(b, [a[1], a[1] + 1] if a[1] else ())
        except ValueError as e:
            wrong.append(f'"{_one_line(name)}": {e}')
            continue
        ways = [(x[0], y[1]) for x in firsts for y in lasts if x[0] < y[1]]
        if not (a[1] or b[1]) and len(ways) > 1:
            ways = [w for w in ways if w[1] - w[0] < 366]
        if a[1] or b[1]:
            ways = sorted(ways, key=lambda w: w[1] - w[0])[:1]   # "Nov 2026" to "Jan": the next January
        at[-1] = ways
        if not ways:
            wrong.append(f'"{_one_line(name)}" ends before it starts' + ("" if a[1] and b[1] or main != "date" else ': over new year, both dates need their year, such as "Nov 2026" and "Jan 2027"'))
    sure = [w[0] for w in at if w and len(w) == 1]
    low, high = min((a for a, _ in sure), default=-math.inf), max((b for _, b in sure), default=math.inf)

    def settled(name, ways, first=None):
        if len(ways) > 1:
            ways = [w for w in ways if low <= w[0] and w[1] <= high] or ways
        if len(ways) > 1:
            wrong.append(f'"{_one_line(name)}": say the year, as the plan has more than one')
        return ways[0] if len(ways) == 1 else None
    at = [settled(rows[i][0], w) if w else None for i, w in enumerate(at)]
    marks = []
    for name, new, old in stones:
        marks.append(None)
        if new is None or odd(name, *([new, old] if old else [new])):
            continue
        try:
            new, old = settled(name, spans(new)), old and settled(name, spans(old))
        except ValueError as e:
            wrong.append(f'"{_one_line(name)}": {e}')
            continue
        marks[-1] = new and (new, old)
    units = [d[0] for d in read.values() if (d[0] if d[0][:3] == "in " else "date") == main]
    return at, marks, min(units, key=lambda u: _PLAN_UNITS.index(u.removeprefix("in ")), default="month"), years, list(dict.fromkeys(wrong))


def _plan_periods(unit, low, high):
    """The edges of the columns that hold the time from low to high, one more than there are columns. unit: "week", "quarter", "2 years", or
    "4 in week" for a plan that counts its weeks."""
    count = int(unit.split()[0]) if unit[0].isdigit() else 1
    name = unit.lstrip("0123456789 ")
    if name[:3] == "in ":
        at = [math.floor(low / count) * count]
        while at[-1] < high - 1e-9:
            at.append(at[-1] + count)
        return at
    if name in ("day", "week"):
        step = 1 if name == "day" else 7
        return [low + step * i for i in range(math.ceil((high - low) / step) + 1)]
    months = {"month": 1, "quarter": 3}.get(name, 12 * count)
    first = dt.date.fromordinal(low)
    at = first.year * 12 + first.month - 1
    at -= at % min(months, 12)
    out = []
    while not out or out[-1] < high:
        out.append(dt.date(at // 12, at % 12 + 1, 1).toordinal())
        at += months
    return out


def _plan_names(unit, at, tongue, years):
    """([the name of each column], [(the year over a group of columns, its first column, how many)]). A bare number would be read as a figure, by
    a person and by the check of the figures, so a week is "4 May" or "W5". years: those that the page has to name."""
    count, name = int(unit.split()[0]) if unit[0].isdigit() else 1, unit.lstrip("0123456789 ")
    if name[:3] == "in ":
        letter = _PLAN_COUNTS[name[3:]][1][tongue]
        return [letter + (str(int(a) + 1) if count == 1 else f"{int(a) + 1}\u2013{int(b)}") for a, b in zip(at, at[1:])], []
    full, days = _PLAN_MONTHS[tongue].split(), [dt.date.fromordinal(a) for a in at[:-1]]
    short = full if tongue == "ar" else _PLAN_FRENCH.split() if tongue == "fr" else [m[:3] if tongue == "es" else m[:3].capitalize() for m in full]
    if name in ("day", "week"):
        names = [f"{d.day} {short[d.month - 1]}" for d in days]
    elif name == "month":
        names = [short[d.month - 1] for d in days]
    elif name == "quarter":
        names = [("الربع الأول", "الربع الثاني", "الربع الثالث", "الربع الرابع")[d.month // 3] if tongue == "ar" else f"{'T' if tongue in ('fr', 'es') else 'Q'}{d.month // 3 + 1}" for d in days]
    else:
        return [str(d.year) if count == 1 else f"{d.year}\u2013{(d.year + count - 1) % 100:02d}" for d in days], []
    over = [d.year for d in days]
    return names, [(str(y), over.index(y), over.count(y)) for y in dict.fromkeys(over) if years]


def _names_over(xs, texts, low, high, size):
    """Where the names of points at xs stand over them, between low and high: [(left, width, lines, level)], level 0 right over the points. A
    name on a higher level hangs on a line down to its point, which no other name may cut. None when there is no way."""
    forms = []
    for text in texts:
        words, one = _plain(text).split(), _wide(_plain(text), size, True) + 0.04
        two = min((max(_wide(" ".join(words[:i]), size, True), _wide(" ".join(words[i:]), size, True)) + 0.04 for i in range(1, len(words))), default=one)
        forms.append([(one, 1)] if one < 0.09 * size or two > 0.95 * one else [(two, 2), (one, 1)])
    ways, tried = [], 0
    for x, form in zip(xs, forms):
        ways.append([(left, w, n, level) for level in range(4) for w, n in form if w <= high - low
                     for left in dict.fromkeys((max(low, min(x - w / 2, high - w)), x - 0.03, x + 0.03 - w)) if low - 0.001 <= left and left + w <= high + 0.001])

    def free(i, a, j, b):
        if a[3] == b[3]:
            return a[0] + a[1] + 0.12 <= b[0] or b[0] + b[1] + 0.12 <= a[0]
        (p, up), (_, down) = sorted(((i, a), (j, b)), key=lambda w: -w[1][3])
        return not down[0] - 0.05 < xs[p] < down[0] + down[1] + 0.05

    def put(done, top):
        nonlocal tried
        if len(done) == len(xs):
            return done
        for way in ways[len(done)]:
            tried += 1
            if tried > 20000:
                return None
            if way[3] <= top and all(free(len(done), way, j, b) for j, b in enumerate(done)) and (out := put([*done, way], top)):
                return out
        return None
    all_ways, ways = ways, [[w for w in each if w[2] == 1] for each in ways]
    if xs and all(ways) and (plain := put([], 0)):           # each on one line right over its point while there is room
        return plain
    ways, tried = all_ways, 0
    return next(filter(None, (put([], top) for top in range(4))), None) if xs else []


def _hairline(shapes, x, y, to_x, to_y, dashed=False):
    """A thin line from what is meant to its name, or the dashed line of a limit."""
    line = shapes.add_connector(MSO_CONNECTOR.STRAIGHT, *(Inches(v) for v in (x, y, to_x, to_y)))
    line._element.remove(line._element.find(qn("p:style")))
    line.line.width = Pt(1.75 if dashed else 0.75)
    line.line.color.theme_color = INK if dashed else MUTED
    if dashed:
        line.line.dash_style = MSO_LINE.DASH
    return line


def _ring():
    """The circle around the number of a mark, in points: a sheet is read from nearer."""
    return round((17 if W > H else 14) * _ring_by())


def _ring_by():
    """How much larger the numbers of the marks are than usual: on a wall they grow with the names beside them."""
    return max(1.0, LABEL / (_SCREEN if W > H else _SHEET)["LABEL"])


def _hold(held, long, zero=0.0, start=None):
    """(low, high) of an axis this many inches long, with zero on it, that holds every (value, inches needed beyond it, side 1 or -1).
    zero=None: an axis that need not start there. start: a place it holds, if there is one."""
    ends = [v for v, *_ in held] + [x for x in (zero, start) if x is not None]
    low, high = float(min(ends)), float(max(ends))
    high = high if high > low else low + (abs(low) or 1.0)
    for _ in range(80):
        per = (high - low) / long
        low, high = (min([low, *(v - min(d, 0.4 * long) * per for v, d, s in held if s < 0)]), max([high, *(v + min(d, 0.4 * long) * per for v, d, s in held if s > 0)]))
    return tuple(float(f"{x:.4g}") for x in (low, high))


def _from_run(p, run):
    """How far a place is from a drawn line, both in inches."""
    best = min((math.dist(p, q) for q in run), default=9.0)
    for (ax, ay), (bx, by) in zip(run, run[1:]):
        t = max(0.0, min(1.0, ((p[0] - ax) * (bx - ax) + (p[1] - ay) * (by - ay)) / (((bx - ax) ** 2 + (by - ay) ** 2) or 1)))
        best = min(best, math.dist(p, (ax + t * (bx - ax), ay + t * (by - ay))))
    return best


def _line_plot(ch):
    """An empty group of lines on the axes of a column chart, drawn over its columns."""
    bars, new = ch._chartSpace.find(".//" + qn("c:barChart")), OxmlElement("c:lineChart")
    for k, v in (("grouping", "standard"), ("varyColors", "0"), ("marker", "1")):
        etree.SubElement(new, qn("c:" + k)).set("val", v)
    for ax in bars.findall(qn("c:axId")):
        new.append(copy.deepcopy(ax))
    bars.addnext(new)
    return new


def _not_in_legend(ch, ser):
    legend, idx = ch._chartSpace.find(".//" + qn("c:legend")), ser.find(qn("c:idx")).get("val")
    if any(x.get("val") == idx for x in legend.iterfind(qn("c:legendEntry") + "/" + qn("c:idx"))):
        return
    gone = etree.Element(qn("c:legendEntry"))
    etree.SubElement(gone, qn("c:idx")).set("val", idx)
    etree.SubElement(gone, qn("c:delete")).set("val", "1")
    (legend.findall(qn("c:legendEntry")) or [legend.find(qn("c:legendPos"))])[-1].addnext(gone)


def _as_number(ser, j, color):
    """A line of a chart that is only the number of a mark: a filled circle on its point j with the name of the line in it. The point
    has no c:spPr and the line no label of its own, so that nobody reads it as a figure, neither LibreOffice nor the trace."""
    def sub(parent, tag, **more):
        el = etree.SubElement(parent, qn(tag))
        for k, v in more.items():
            el.set(k, str(v))
        return el

    def shows(parent, name):
        for k in ("LegendKey", "Val", "CatName", "SerName", "Percent", "BubbleSize"):
            sub(parent, "c:show" + k, val=int(name and k == "SerName"))
    for old in ser.findall(qn("c:spPr")) + ser.findall(qn("c:dLbls")) + ser.findall(qn("c:dPt")):
        ser.remove(old)
    look = etree.Element(qn("c:spPr"))
    sub(sub(look, "a:ln"), "a:noFill")
    ser.find(qn("c:tx")).addnext(look)
    point, labels = etree.Element(qn("c:dPt")), etree.Element(qn("c:dLbls"))
    sub(point, "c:idx", val=j)
    mark = sub(point, "c:marker")
    sub(mark, "c:symbol", val="circle")
    sub(mark, "c:size", val=_ring())
    fill = sub(mark, "c:spPr")
    sub(sub(fill, "a:solidFill"), "a:schemeClr", val="tx2")
    sub(sub(fill, "a:ln"), "a:noFill")
    sub(point, "c:bubble3D", val=0)
    ser.find(qn("c:marker")).addnext(point)
    lab = sub(labels, "c:dLbl")
    sub(lab, "c:idx", val=j)
    sub(sub(lab, "c:spPr"), "a:noFill")
    words = sub(lab, "c:txPr")
    sub(words, "a:bodyPr", wrap="none", lIns=0, tIns=0, rIns=0, bIns=0, anchor="ctr")
    par = sub(words, "a:p")
    run = sub(sub(par, "a:pPr"), "a:defRPr", sz=round(100 * _ring() * 11 / 17), b=1)
    sub(sub(run, "a:solidFill"), "a:schemeClr", val="bg1" if color == PAPER else "tx1")
    sub(par, "a:endParaRPr", lang="en-US")
    sub(lab, "c:dLblPos", val="ctr")
    shows(lab, True)
    shows(labels, False)
    point.addnext(labels)


def _number_dot(shapes, n, color):
    """The number of a mark as a circle of its own, for a place that a chart has no point for."""
    dot = shapes.add_shape(MSO_SHAPE.OVAL, 0, 0, Pt(_ring()), Pt(_ring()))
    dot.name = "Mark"
    dot._element.remove(dot._element.find(qn("p:style")))
    _solid(dot.fill, DARK)
    dot.line.fill.background()
    tf = dot.text_frame
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.word_wrap, tf.vertical_anchor = False, MSO_ANCHOR.MIDDLE
    _fill(tf.paragraphs[0], str(n), round(11 * _ring_by()), color, True)
    tf.paragraphs[0].alignment = PP_ALIGN.CENTER
    return dot


def _as_lines(ch, n, total=""):
    """The last n series of a column chart become lines on the same axes. total: the last one is only figures, in this format."""
    new, bars = _line_plot(ch), ch._chartSpace.find(".//" + qn("c:barChart"))
    for ser in bars.findall(qn("c:ser"))[-n:]:
        for old in ser.findall(qn("c:invertIfNegative")):
            ser.remove(old)
        mark = OxmlElement("c:marker")
        etree.SubElement(mark, qn("c:symbol")).set("val", "none")
        ser.insert([etree.QName(x).localname for x in ser].index("tx") + 1, mark)
        new.find(qn("c:marker")).addprevious(ser)
    line = next(x for x in ch.plots if x._element.tag == qn("c:lineChart"))
    for s in line.series:
        _dashed(s)
    if total:
        s.format.line.fill.background()
        _labels(s, total, XL_LABEL_POSITION.ABOVE, INK)
        s.data_labels.font.bold = True
        _not_in_legend(ch, s._element)


def _shared(color):
    return color if isinstance(color, tuple) else (color, 1.0)


def _speaks_last(k):
    """The colours of k series of which the last one speaks: the accent for it, greys for the others."""
    return [c for c, _ in zip(itertools.cycle([MUTED, TC.ACCENT_6, DARK, _LIGHT]), range(k - 1))] + [MAIN]


def _solid(fill, color):
    fill.solid()
    fill.fore_color.theme_color = color


def _own_side(slide):
    """Every row of bars and every bar in a colour of its own says that a negative value is not turned round, also in a chart the
    script drew itself: without it LibreOffice draws a loss as a profit. (The same as engines/forge/axis_ids.py own_side.)"""
    for rel in slide.part.rels.values():
        if not rel.is_external and rel.reltype.endswith("/chart"):
            for bars in rel.target_part._element.iter(qn("c:barChart"), qn("c:bar3DChart")):
                for ser in bars.findall(qn("c:ser")):
                    for el in [ser, *ser.findall(qn("c:dPt"))]:
                        if el.find(qn("c:invertIfNegative")) is None:
                            before = [qn("c:" + t) for t in ("idx", "order", "tx") + (("spPr",) if el is ser else ())]
                            own = etree.Element(qn("c:invertIfNegative"))
                            own.set("val", "0")
                            el.insert(max((i + 1 for i, x in enumerate(el) if x.tag in before), default=0), own)


def _minus(fmt):
    """The number format with a real minus sign, as in the text and the bridge. A colour stays first in its part (LibreOffice drops the format otherwise),
    and a format with a condition of its own ([>=1000]) is left as it is, but for "from nothing up"."""
    below = re.sub(r"\[>=?0\]", "", fmt)
    color = re.match(r"(?:\s*\[[A-Za-z]{3,}\s*\d*\])*", below).group()
    return fmt if ";" in fmt or re.search(r"\[[<>=]", below) else f'{fmt};{color}"\u2212"{below[len(color):]}'


def _labels(series, fmt, where, color):
    d = series.data_labels
    d.show_value, d.number_format, d.number_format_is_linked, d.position = True, _minus(fmt), False, where
    d.font.size, d.font.bold = Pt(LABEL), False
    d.font.color.theme_color = color


def _pieces(text):
    """The words of a cell that a program keeps on one line while there is room. An address breaks where it must."""
    return [w for word in re.split(r"[ \t\n]+", _plain(text)) if word and "://" not in word and "@" not in word for w in re.split(r"(?<=[-\u2013\u2014/])(?=[^\W\d])", word) if w]


def _figures(cells):
    """A column of figures: most cells that hold something start or end as one."""
    full = [_plain(c).strip() for c in cells if _plain(c).strip() not in ("", "-", "–", "n/a")]
    return bool(full) and sum(bool(re.fullmatch(r"[^\w]{0,3}(?:[A-Z]{2,3}\s?)?[\d.,\s'\u202f]*\d[\d.,]*\s?[^\w\s]{0,2}\s?(?:x|m|mn|bn|k|pp|bps|%|pts)?\)?(?:, .*\d.*)?", c))
                              for c in full) >= 0.7 * len(full)


def _evened(hs, room, size):
    """The heights of the rows of a table that fill this room: all of one height as far as their words let them, and none far higher than it needs."""
    s, most = sorted(hs), _row_most(hs, size)
    if sum(hs) >= room or not hs:
        return hs
    level = min(most, *((room - sum(s[k:])) / k for k in range(1, len(s) + 1)))
    return [max(x, level) for x in hs]


def _row_most(hs, size):
    return max(TALL * (_high(size) + 0.011 * size), 1.3 * max(hs, default=0.0))


def _no_rule(cell, tag):
    for old in cell._tc.get_or_add_tcPr().findall(qn(tag)):
        old.getparent().remove(old)


def _rule(cell, tag, width, color):
    _no_rule(cell, tag)
    pr = cell._tc.get_or_add_tcPr()
    ln = etree.Element(qn(tag))
    ln.set("w", str(width))
    etree.SubElement(etree.SubElement(ln, qn("a:solidFill")), qn("a:schemeClr")).set("val", color)
    order = ["lnL", "lnR", "lnT", "lnB"]
    at = sum(1 for el in pr if etree.QName(el).localname in order and order.index(etree.QName(el).localname) < order.index(tag[2:]))
    pr.insert(at, ln)


# ------------------------------------------------------------------------------------------------ a company's own file
_PML = "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def _their_deck(path):
    """The company's file as the ground of a new deck, without its slides. It is read once and never written to. A file that is no use says
    so in one sentence, with what to do."""
    path = os.path.expanduser(os.fspath(path))
    name = re.split(r"[\\/]", path.rstrip("\\/"))[-1]
    again = "open it in PowerPoint, save it as a presentation (.pptx) and give that file"

    def no(why):
        return ValueError(f'template="{name}" {why}')
    if name.startswith("~$"):
        raise no("is only the sign of PowerPoint that the file is open: give the file of the same name without the ~$")
    if os.path.isdir(path):
        raise no("is a folder: give the .pptx file in it")
    try:
        with open(path, "rb") as f:
            data = f.read()
    except FileNotFoundError:
        raise no("is not there: check the folder and the name, or leave template= out") from None
    except OSError as e:
        raise no(f"cannot be opened ({e.strerror or 'the system refused'}): close it elsewhere, or give a copy of it") from None
    if data[:8] == bytes.fromhex("D0CF11E0A1B11AE1"):
        raise no("is locked with a password: open it in PowerPoint, take the password off under File, Info, save it and give it again"
                 if "EncryptedPackage".encode("utf-16-le") in data else f"is in the old format of PowerPoint: {again}")
    if b"%PDF" in data[:1024]:
        raise no("is a PDF, which has pages and no layouts: give the PowerPoint file it was made from")
    if data[:2] != b"PK":
        raise no("is empty: give the .pptx file again" if not data.strip(b"\0 \r\n") else "is no PowerPoint file: give the company's .pptx file")
    damaged = "is damaged and cannot be read: open it in PowerPoint, let it repair the file, save it and give it again"
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = set(z.namelist())
            kinds = z.read("[Content_Types].xml").decode("utf-8", "replace") if "[Content_Types].xml" in names else ""
            main = re.search(r"application/vnd\.(?:openxmlformats-officedocument\.presentationml|ms-powerpoint)\.(?:presentation|template|slideshow|addin)(?:\.macroEnabled)?\.main\+xml", kinds)
            if main is None:
                raise no(f"is not in the format of PowerPoint: {again}" if "mimetype" in names or not kinds or re.search(r"(?i)\.(?:pptx|potx|ppsx|odp|key)$", name) and "ml.sheet" not in kinds and "ml.document" not in kinds
                         else "is no PowerPoint file: give the company's .pptx file")
            if any(b"purl.oclc.org/ooxml" in z.read(n) for n in names if n.endswith("ppt/presentation.xml")):
                raise no("is saved as a Strict Open XML presentation: open it in PowerPoint, save it as a usual presentation (.pptx) and give that file")
            if main.group() != _PML:                          # a template, a show, or a file with macros: the new deck is a presentation without them
                out = io.BytesIO()
                with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as new:
                    for n in z.namelist():
                        new.writestr(n, kinds.replace(main.group(), _PML) if n == "[Content_Types].xml" else z.read(n))
                data = out.getvalue()
        prs = Presentation(io.BytesIO(data))
        used = _emptied(prs)
        w, h = prs.slide_width / 914400, prs.slide_height / 914400
    except ValueError as e:
        if str(e).startswith("template="):
            raise
        raise no(damaged) from None
    except Exception:                                         # whatever a broken file makes the readers of it say
        raise no(damaged) from None
    if not len(prs.slide_layouts) or min(w, h) < 2:
        raise no(f"has no page layouts to work with: {again}")
    try:
        theme = etree.fromstring(prs.slide_masters[0].part.part_related_by(RT.THEME).blob, etree.XMLParser(resolve_entities=False, no_network=True))
        whole = len(theme.find(".//" + qn("a:clrScheme"))) > 0
    except (KeyError, TypeError, AttributeError, etree.XMLSyntaxError):
        whole = False
    if not whole:
        raise no("has no theme, the part that holds its colours and fonts: open it in PowerPoint, choose a theme under Design, save it and give it again")
    return prs, used


def _emptied(prs):
    """Takes out everything of the file but its look: slides and notes, the names of its sections and shows, the lists of titles, people and
    comments, a picture of page 1, the footers typed for one meeting, and masters that came along with pages pasted in from elsewhere.
    Returns how often each layout was used, by the name of its part."""
    part, root, used, whose = prs.part, prs.part._element, collections.Counter(), collections.Counter()
    for slide in prs.slides:
        used[str(slide.slide_layout.part.partname)] += 1
        whose[str(slide.slide_layout.slide_master.part.partname)] += 1
    masters = list(prs.slide_masters)
    ours = max(masters, key=lambda m: whose[str(m.part.partname)])                       # the first one when none is used more
    for m in list(root.find(qn("p:sldMasterIdLst"))):
        if part.related_part(m.get(_R + "id")) is not ours.part:
            m.getparent().remove(m)
    stay = ("sldMasterIdLst", "notesMasterIdLst", "sldIdLst", "sldSz", "notesSz", "embeddedFontLst", "kinsoku", "defaultTextStyle")
    for el in list(root):
        if not isinstance(el.tag, str) or etree.QName(el).localname not in stay:
            root.remove(el)
        elif el.tag == qn("p:sldIdLst"):
            for x in list(el):
                el.remove(x)
    held = {v for el in root.iter() for k, v in el.attrib.items() if k.startswith(_R)}
    for rid, rel in list(part.rels.items()):
        if rid not in held and rel.reltype.rsplit("/", 1)[-1] not in ("theme", "tableStyles"):
            part.rels.pop(rid)
    package = part.package
    for rid, rel in list(package._rels.items()):
        if rel.reltype != RT.OFFICE_DOCUMENT:
            package._rels.pop(rid)
    parts = [ours.part, *(lay.part for lay in ours.slide_layouts)]
    parts += [rel.target_part for rel in part.rels.values() if rel.reltype == RT.NOTES_MASTER]
    for own in parts:
        for rid, rel in list(own.rels.items()):
            kind = rel.reltype.rsplit("/", 1)[-1]
            if kind in ("slide", "notesSlide", "tags", "customXml", "comments") or rel.is_external and not re.match(r"(?i)https?:", rel.target_ref):
                for el in [x for x in own._element.iter() if isinstance(x.tag, str) and rid in [v for k, v in x.attrib.items() if k.startswith(_R)]]:
                    if el.tag == qn("a:blip"):
                        el.attrib.pop(_R + "link")
                    else:
                        el.getparent().remove(el)
                own.rels.pop(rid)
        for lst in list(own._element.iter(qn("p:custDataLst"))):
            if not len(lst):
                lst.getparent().remove(lst)
        for sp in own._element.iter(qn("p:sp")):
            ph = sp.find(".//" + qn("p:ph"))
            if ph is not None and ph.get("type") in ("ftr", "dt", "hdr"):
                for t in sp.iter(qn("a:t")):
                    t.text = ""
    return used


def _named_color(name):
    try:
        from PIL import ImageColor
        return "%02X%02X%02X" % ImageColor.getrgb(re.sub("^dk", "dark", re.sub("^lt", "light", re.sub("^med", "medium", name))))[:3]
    except (ImportError, ValueError):
        return None


def _mixed(a, b, share):
    """RRGGBB of the first colour with so much of the second in it."""
    return "".join(f"{round((1 - share) * int(a[i:i + 2], 16) + share * int(b[i:i + 2], 16)):02X}" for i in (0, 2, 4))


def _sat(color):
    r, g, b = (int(color[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return colorsys.rgb_to_hls(r, g, b)[2] if 0.06 < (max(r, g, b) + min(r, g, b)) / 2 < 0.97 else 0.0


def _inside(ph, how):
    """Where the words of a placeholder may stand: its box without the space it keeps at its edges. A file that some other program wrote may
    name no place for it: then the usual one."""
    left, top, right, low = how["sides"]
    if None in (ph.left, ph.top, ph.width, ph.height):
        kind = str(ph.placeholder_format.type)
        return Box(EDGE, 0.55 * H, W - 2 * EDGE, 0.2 * H) if "BODY" in kind or "SUBTITLE" in kind else Box(EDGE, 0.3 * H if "CENTER" in kind else 0.45, W - 2 * EDGE, 0.2 * H if "CENTER" in kind else 0.8)
    x, y, w, h = (v / 914400 for v in (ph.left, ph.top, ph.width, ph.height))
    return Box(x + left, y + top, max(0.5, w - left - right), max(0.2, h - top - low))


def _dress(ph, box, size, align, anchor, rtl, look, color=None, title=True, sides=(0.0, 0.0)):
    """Sets how a placeholder of a company's layout holds its words, and leaves the rest of it as it is: font, weight, and colour unless one is
    given. box: the place of the words; sides: the space beside them that belongs to the placeholder."""
    _place(ph, Box(box.x - sides[0], box.y, box.w + sum(sides), box.h))
    body = ph._element.txBody
    pr = body.find(qn("a:bodyPr"))
    for k, v in {"anchor": anchor, "lIns": str(Inches(sides[0])), "rIns": str(Inches(sides[1])), "tIns": "0", "bIns": "0", "wrap": "square"}.items():
        pr.set(k, v)
    for auto in [x for x in pr if etree.QName(x).localname.endswith("utofit") or etree.QName(x).localname.endswith("AutoFit")]:
        pr.remove(auto)
    lst = body.find(qn("a:lstStyle"))
    if lst is None:
        lst = etree.Element(qn("a:lstStyle"))
        pr.addnext(lst)
    lvl = lst.find(qn("a:lvl1pPr"))
    if lvl is None:
        lvl = etree.Element(qn("a:lvl1pPr"))
        lst.insert(1 if lst.find(qn("a:defPPr")) is not None else 0, lvl)
    for k, v in {"marL": "0", "indent": "0", "algn": align, "rtl": "1" if rtl else "0"}.items():
        lvl.set(k, v)
    for old in [x for x in lvl if re.fullmatch(r"lnSpc|spcBef|spcAft|bu\w+", etree.QName(x).localname)]:
        lvl.remove(old)
    parts = []
    for tag, kind, val in (("a:lnSpc", "a:spcPct", round(100000 * _font["high"][title] / _font["own"])), ("a:spcBef", "a:spcPts", 0), ("a:spcAft", "a:spcPts", 0)):
        parts.append(etree.Element(qn(tag)))
        etree.SubElement(parts[-1], qn(kind)).set("val", str(val))
    for i, x in enumerate([*parts, etree.Element(qn("a:buNone"))]):
        lvl.insert(i, x)
    run = lvl.find(qn("a:defRPr"))
    if run is None:
        run = etree.Element(qn("a:defRPr"))
        lvl.insert(len([x for x in lvl if x.tag != qn("a:extLst")]), run)
    run.set("sz", str(size * 100))
    run.set("cap", "none")
    if color:
        for old in [x for x in run if etree.QName(x).localname.endswith("Fill")]:
            run.remove(old)
        fill = etree.Element(qn("a:solidFill"))
        name = next((n for n in ("tx1", "bg1", "tx2", "bg2") if look.scheme(n) == color), None)
        etree.SubElement(fill, qn("a:schemeClr" if name else "a:srgbClr")).set("val", name or color)
        run.insert(1 if run.find(qn("a:ln")) is not None else 0, fill)


def _hue_of(color):
    return 360 * colorsys.rgb_to_hls(*(int(color[i:i + 2], 16) / 255 for i in (0, 2, 4)))[0]


class _Look:
    """The look of one layout of a company's file: what each of its colours is, what lies behind a place, and what stands there already."""

    def __init__(self, layout):
        self.layout, self.master = layout, layout.slide_master
        theme = self.master.part.part_related_by(RT.THEME)
        self.theme = etree.fromstring(theme.blob, etree.XMLParser(resolve_entities=False, no_network=True))
        self.slots = {}
        for el in self.theme.find(".//" + qn("a:clrScheme")):
            if isinstance(el.tag, str) and len(el):
                self.slots[etree.QName(el).localname] = self._one(el[0], {}) or "808080"
        own = layout._element.find(qn("p:clrMapOvr") + "/" + qn("a:overrideClrMapping"))
        self.map = dict((self.master._element.find(qn("p:clrMap")) if own is None else own).attrib)
        self.shapes = []                                        # what stands on every page, from the back to the front
        for part in ([] if layout._element.get("showMasterSp") in ("0", "false") else [self.master]) + [layout]:
            self.shapes += [(sh, b, part) for sh, b in _things(x for x in part.shapes if not x.is_placeholder) if sh._element.find(".//" + qn("p:cNvPr")).get("hidden") not in ("1", "true")]

    def scheme(self, name):
        return self.slots.get(self.map.get(name, name))

    def _one(self, el, slots=None, ph=None):
        """RRGGBB of one colour element, with what makes it lighter or darker."""
        kind, val = etree.QName(el).localname, el.get("val") or ""
        if kind == "srgbClr":
            code = val.upper()
        elif kind == "sysClr":
            code = el.get("lastClr") or ("FFFFFF" if val == "window" else "000000")
        elif kind == "schemeClr":
            code = ph if val == "phClr" else self.scheme(val)
        elif kind == "prstClr":
            code = _named_color(val)
        elif kind == "scrgbClr":
            code = "".join(f"{round(255 * (min(1, max(0, int(el.get(k, '0').rstrip('%')) / 100000)) ** (1 / 2.2))):02X}" for k in "rgb")
        elif kind == "hslClr":
            code = "".join(f"{round(255 * v):02X}" for v in colorsys.hls_to_rgb(int(el.get("hue", 0)) / 21600000, int(el.get("lum", 0)) / 100000, int(el.get("sat", 0)) / 100000))
        else:
            code = None
        if not code or not re.fullmatch(r"[0-9A-Fa-f]{6}", code):
            return None
        for how in el:
            by, kind = int(re.sub(r"[^\d-]", "", how.get("val") or "") or 0) / 100000, etree.QName(how).localname
            if kind in ("lumMod", "lumOff"):
                hue, light, sat = colorsys.rgb_to_hls(*(int(code[i:i + 2], 16) / 255 for i in (0, 2, 4)))
                light = light * by if kind == "lumMod" else light + by
                code = "".join(f"{round(255 * v):02X}" for v in colorsys.hls_to_rgb(hue, min(1, max(0, light)), sat))
            elif kind in ("tint", "shade"):
                by, light = min(1, max(0, by)), []                                     # mixed as light is, not as numbers: three quarters of black are a middle grey
                for v in (int(code[i:i + 2], 16) / 255 for i in (0, 2, 4)):
                    v = (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4) * by + (1 - by if kind == "tint" else 0)
                    light.append(v * 12.92 if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055)
                code = "".join(f"{round(255 * v):02X}" for v in light)
        return code.upper()

    def color(self, el, ph=None):
        """RRGGBB of the first colour in this element, None when it has none."""
        found = None if el is None else next((x for x in el.iter() if isinstance(x.tag, str) and etree.QName(x).localname.endswith("Clr")), None)
        return None if found is None else self._one(found, ph=ph)

    def fill(self, holder, part, ph=None):
        """(whether it is filled, RRGGBB of the filling): a shaded one by its middle, a picture by its average. None: no telling."""
        for el in holder:
            kind = etree.QName(el).localname if isinstance(el.tag, str) else ""
            if kind == "noFill":
                return False, None
            if kind == "solidFill":
                own = next(iter(el), None)
                thin = own is not None and next((int(a.get("val")) for a in own.iter(qn("a:alpha"))), 100000) < 50000
                return not thin, None if thin else self.color(el, ph)
            if kind == "gradFill":
                stops = [c for c in (self.color(gs, ph) for gs in el.iter(qn("a:gs"))) if c]
                return True, "".join(f"{round(sum(int(c[i:i + 2], 16) for c in stops) / len(stops)):02X}" for i in (0, 2, 4)) if stops else None
            if kind == "pattFill":
                return True, self.color(el.find(qn("a:bgClr")), ph)
            if kind == "grpFill":
                return True, None
            if kind == "blipFill":
                return self._picture(el, part)
        return False, None

    def _picture(self, el, part):
        try:
            from PIL import Image
            with Image.open(io.BytesIO(part.part.related_part(el.find(qn("a:blip")).get(_R + "embed")).blob)) as im:
                r, g, b, a = im.convert("RGBA").resize((16, 16)).resize((1, 1)).getpixel((0, 0))
            return (True, f"{r:02X}{g:02X}{b:02X}") if a > 200 else (a > 60, None)
        except Exception:                                      # a drawing in a format that only Office reads
            return True, None

    def ground(self):
        """RRGGBB of the page itself."""
        for part in (self.layout, self.master):
            bg = part._element.find(qn("p:cSld") + "/" + qn("p:bg"))
            if bg is None:
                continue
            if bg.find(qn("p:bgPr")) is not None:
                got = self.fill(bg.find(qn("p:bgPr")), part)
                return got[1] if got[0] else self.scheme("bg1")
            ref = bg.find(qn("p:bgRef"))
            if ref is not None:
                base, at = self.color(ref), int(ref.get("idx") or 0) - 1001
                kinds = self.theme.find(".//" + qn("a:bgFillStyleLst"))
                if kinds is not None and 0 <= at < len(kinds):
                    got = self.fill([kinds[at]], self.master, base)
                    return got[1] or base
                return base or self.scheme("bg1")
        return self.scheme("bg1") or "FFFFFF"

    def filled(self, sh, part):
        pr = sh._element.find(qn("p:spPr"))
        if sh._element.tag == qn("p:pic"):
            return self.fill(sh._element.iterchildren(qn("p:blipFill")), part)
        if pr is None:
            return False, None
        if any(isinstance(x.tag, str) and etree.QName(x).localname.endswith("Fill") for x in pr):
            return self.fill(pr, part)
        ref = sh._element.find(qn("p:style") + "/" + qn("a:fillRef"))
        return (True, self.color(ref)) if ref is not None and ref.get("idx") != "0" else (False, None)

    def behind(self, box):
        """RRGGBB of what lies behind this place, None when it is a picture nobody can tell the colour of."""
        color = self.ground()
        for sh, b, part in self.shapes:
            if _common(b, box) >= 0.7 * box.w * box.h:
                full, own = self.filled(sh, part)
                color = own if full else color
        return color

    def standing(self, box):
        """The boxes of what is to be seen on every page and must not be drawn over: a logo, a line, a band, a fixed text. What lies behind
        most of this box is its ground."""
        out = []
        for sh, b, part in self.shapes:
            line = sh._element.find(qn("p:spPr") + "/" + qn("a:ln"))
            ref = sh._element.find(qn("p:style") + "/" + qn("a:lnRef"))
            drawn = line is not None and line.find(qn("a:noFill")) is None and any(etree.QName(x).localname.endswith("Fill") for x in line if isinstance(x.tag, str)) \
                or line is None and ref is not None and ref.get("idx") != "0"
            words = getattr(sh, "has_text_frame", False) and sh.text_frame.text.strip()
            if (self.filled(sh, part)[0] or drawn or words or sh._element.tag == qn("p:graphicFrame")) and _common(b, box) < 0.8 * box.w * box.h:
                out.append(b)
        return out

    def type(self, ph):
        """How the words of a placeholder look: its own list of styles, that of the master's, and the master's for titles or for words."""
        kind = str(ph.placeholder_format.type)
        same = next((x for x in self.master.placeholders if ("TITLE" in str(x.placeholder_format.type) and "SUB" not in str(x.placeholder_format.type)) == ("TITLE" in kind and "SUB" not in kind)
                     and ("SLIDE_NUMBER" in str(x.placeholder_format.type)) == ("SLIDE_NUMBER" in kind)), None)
        both = [x._element for x in (ph, same) if x is not None]
        styles = self.master._element.find(qn("p:txStyles"))
        usual = None if styles is None else styles.find(qn("p:titleStyle" if "TITLE" in kind and "SUB" not in kind else "p:otherStyle" if "SLIDE_NUMBER" in kind else "p:bodyStyle"))
        levels = [x for x in [*(e.find(qn("p:txBody") + "/" + qn("a:lstStyle") + "/" + qn("a:lvl1pPr")) for e in both if e.find(qn("p:txBody")) is not None),
                              None if usual is None else usual.find(qn("a:lvl1pPr"))] if x is not None]
        runs = [x for x in (lvl.find(qn("a:defRPr")) for lvl in levels) if x is not None]
        if "SLIDE_NUMBER" in kind:                              # the number has colours of its own in its field
            runs[:0] = [r for e in both[:1] for r in e.iterfind(".//" + qn("a:fld") + "/" + qn("a:rPr"))]
        bodies = [x for x in (e.find(qn("p:txBody") + "/" + qn("a:bodyPr")) for e in both) if x is not None]

        def first(els, key, usual):
            return next((e.get(key) for e in els if e.get(key) is not None), usual)
        sides = [int(first(bodies, k, d)) / 914400 for k, d in (("lIns", 91440), ("tIns", 45720), ("rIns", 91440), ("bIns", 45720))]
        solid = next((x for x in (r.find(qn("a:solidFill")) for r in runs) if x is not None), None)
        return dict(size=int(first(runs, "sz", 1800)) / 100, color=self.color(solid) if solid is not None else self.scheme("tx1"), align=first(levels, "algn", "l"),
                    anchor=first(bodies, "anchor", "t"), sides=sides, upright=first(bodies, "vert", "horz") == "horz")


def _common(a, b):
    """The area that two boxes share, in square inches."""
    return max(0.0, min(a.x + a.w, b.x + b.w) - max(a.x, b.x)) * max(0.0, min(a.y + a.h, b.y + b.h) - max(a.y, b.y))


def _clear(box, things, ways="xy", by=0.12):
    """The largest part of this box that keeps clear of those things. ways="x": only from the sides."""
    for _ in range(60):
        hit = next((t for t in things if min(box.x + box.w, t.x + t.w + by) - max(box.x, t.x - by) > 0.001 and min(box.y + box.h, t.y + t.h + by) - max(box.y, t.y - by) > 0.001), None)
        if hit is None:
            break
        cuts = [replace(box, x=hit.x + hit.w + by, w=box.x + box.w - hit.x - hit.w - by), replace(box, w=hit.x - by - box.x)]
        if "y" in ways:
            cuts += [replace(box, y=hit.y + hit.h + by, h=box.y + box.h - hit.y - hit.h - by), replace(box, h=hit.y - by - box.y)]
        box = max(cuts, key=lambda c: max(0.0, c.w) * max(0.0, c.h))
    return box


def _holds(layout):
    """The placeholders of a layout by what they are for: "title", "number", "small" (date and footer), "words", "other"."""
    out = collections.defaultdict(list)
    for ph in layout.placeholders:
        kind = str(ph.placeholder_format.type)
        out["words" if "SUBTITLE" in kind else "title" if "TITLE" in kind else "number" if "SLIDE_NUMBER" in kind else "small" if re.search("DATE|FOOTER|HEADER", kind)
            else "words" if "BODY" in kind else "other"].append(ph)
    return out


def _their_layouts(prs, used):
    """{"Page", "Cover", "Section"}: a layout with a title and nothing else, or the closest there is, and those that open a deck and a part of it."""
    w, h, all_ = prs.slide_width, prs.slide_height, list(prs.slide_layouts)

    def often(lay):
        return used[str(lay.part.partname)]

    def shown(lay):
        return next(iter(_holds(lay)["title"]), None)

    def at_top(lay):
        ph = shown(lay)
        return ph is not None and None not in (ph.top, ph.width) and ph.top < 0.4 * h and ph.width > 0.4 * w and _Look(lay).type(ph)["upright"]

    def kind(lay):
        return lay._element.get("type")
    pages = [x for x in all_ if at_top(x) and kind(x) not in ("title", "secHead")] or [x for x in all_ if shown(x) is not None]
    if pages:
        page = min(pages, key=lambda x: (len(_holds(x)["words"]) + len(_holds(x)["other"]), kind(x) != "titleOnly", -often(x)))
    else:
        page = next((x for x in all_ if kind(x) == "blank"), all_[-1])
        sp = etree.fromstring('<p:sp xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><p:nvSpPr>'
                              '<p:cNvPr id="9001" name="Title"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr><p:spPr/><p:txBody><a:bodyPr/>'
                              '<a:lstStyle/><a:p><a:endParaRPr/></a:p></p:txBody></p:sp>')
        page.shapes._spTree.append(parse_xml(etree.tostring(sp)))
        _place(shown(page), Box(EDGE, 0.45, w / 914400 - 2 * EDGE, 0.8))
    covers = [x for x in all_ if shown(x) is not None and kind(x) == "title"]
    cover = max(covers, key=often) if covers else page
    parts = [x for x in all_ if shown(x) is not None and kind(x) == "secHead"]
    return {"Page": page, "Cover": cover, "Section": max(parts, key=often) if parts else cover}


# ------------------------------------------------------------------------------- the sum between headline figures
_SIGNS = {"+": "+", "-": "\u2212", "\u2212": "\u2212", "\u2013": "\u2212", "x": "\u00d7", "X": "\u00d7", "\u00d7": "\u00d7", "*": "\u00d7", "/": "\u00f7", "\u00f7": "\u00f7", ":": "\u00f7", "=": "="}


def _results(signs):
    """The places of the results among the figures: what follows "=", or the first figure of "135 = 176 - 41"."""
    if signs.count("=") == 1 and signs[:2] == [None, "="] and len([s for s in signs if s is None]) > 2:
        return {0}
    return {sum(x is None for x in signs[:i]) for i, s in enumerate(signs) if s == "="}


@dataclass
class _Term:
    """A figure of a sum as a range, since what is printed is rounded. kind: "%", "x", "" or a unit such as tonne."""
    low: float
    high: float
    mid: float
    kind: str
    cur: str
    big: bool                   # it says millions or the like

    def __post_init__(self):
        self.low, self.high = sorted((self.low, self.high))


_SHARE_UNDER = re.compile(r"(?i)[%\u066a\u2030]|\b(?:bps?|basis points?|points?|pp|pts?|per ?cent\w*|prozent\w*|punkte?|pour cent|por ciento|puntos)\b|نقطة|نقاط|بالمئة|بالمائة")


_WAY_SAID = re.compile(r"(?i)\b(?:short\w*|gap|missing|lacking|deficit|loss(?:es)?|lost|over(?:spen[dt]|run|shoot|drawn)?|above|under|below|less|lower|fewer|down|behind|needed|needs?|to (?:find|fund|raise|borrow|cover|save|cut)|cuts?|"
                       r"owed|debt|decrease|decline|drop|fall|fell|reduction|saving|saved|difference|"
                       r"manque|écart|déficit|perte|dépassement|baisse|recul|moins|besoin|à (?:trouver|financer|couvrir)|différence|"
                       r"fehl\w*|lücke|\w*lücke|defizit|verlust|über\w*|unter\w*|weniger|rückgang|bedarf|differenz|unterschied|"
                       r"falta\w*|brecha|pérdida|exceso|menos|caída|necesidad|diferencia)\b|عجز|نقص|ناقص|فجوة|خسارة|تجاوز|أقل|انخفاض|تراجع|مطلوب|الفرق|فرق")


def _strip_faults(cells, signs, turned_round=None):
    """What a reader who works out the sum between the headline figures would find wrong, with both values. Only what is certain: every
    figure is read in one way, all are in one unit, and no rounding of what is printed explains the difference. Else nothing. "EUR 5m - EUR 8m = EUR 3m" is right
    over "Short"; where the label says nothing of the kind, it is a fault, or goes to the list turned_round, for a page in a language whose words are not known here."""
    texts = [c[0] for c in cells]
    figs = [c for c, s in zip(cells, signs) if s is None]
    if "=" not in signs or any((s is None) == bool(i % 2) for i, s in enumerate(signs)) or signs[-1] is not None:
        return []
    comma = _comma_locale("\n".join(c[0] for c in figs))
    said = _level(" ".join(t for c in figs for t in c))
    spans = {k for k, pat in {**_SPANS, **_MEASURES}.items() if re.search(rf"(?i)(?<![\w]){'(?:' + pat + ')'}(?!\w)", said)}
    if comma == 3 or len(spans) > 1 or any(re.search(r"[~<>\u2248\u2264\u2265]", c[0]) or comma and re.search(r"(?<!\d)\d{1,3},\d{3}(?!\d)", _level(c[0])) for c in figs):
        return []                                                # "18 months" times "EUR 2m a year"
    read = [_cell_of(t, comma) if s is None else None for t, s in zip(texts, signs)]
    if any(s is None and (c is None or c.kind != "n" or c.period or not comma and len(_amounts_read(t)) > 1) for t, s, c in zip(texts, signs, read)):
        return []
    heads = [[_heading(t) for t in c[1:]] for c in figs]                           # the unit can stand in the words under the figure
    for i, words, hs in zip([i for i, s in enumerate(signs) if s is None], [" ".join(c[1:]) for c in figs], heads):
        if not (read[i].unit or read[i].cur or read[i].scale) and _SHARE_UNDER.search(words):          # "0.8", "% of loans"
            units = {h.unit for h in hs if h.unit in ("%", "pp")}
            if len(units) != 1 or re.search(r"[\d\u0660-\u0669]\s?[%\u066a]", words):
                return []                                        # "20", "bps", or "360", "jobs, 10% fewer"
            read[i] = replace(read[i], unit=units.pop())
    scales = {next((h.scale for h in hs if h.scale), 0.0) for c, hs in zip([c for c in read if c], heads) if not c.scale and c.unit != "%"}
    curs = {_cur_code(x) for c, hs in zip([c for c in read if c], heads) for x in ([c.cur] if c.cur else [h.cur for h in hs]) if x}
    if len(scales) > 1 or any(not _curs_agree(a, b) for a in curs for b in curs):
        return []
    sides, start = [], 0
    for i in [i for i, s in enumerate(signs) if s == "="] + [len(signs)]:
        sides.append((start, i))
        start = i + 1
    out = []
    for (a, b), (c, d) in zip(sides, sides[1:]):
        turned = b - a == 1 and d - c > 1                        # 135 = 176 - 41
        (a, b), (c, d) = ((c, d), (a, b)) if turned else ((a, b), (c, d))
        if b - a == 1 or scales - {0.0} and {"\u00d7", "\u00f7"} & set(signs[a:b]):
            continue
        got, page = _worked_out(read[a:b], signs[a:b], read[c]), _term(read[c])
        if got is None or not _one_unit(got, page) or _meet(got, page):
            continue
        if page.kind == "%" and not any(c and c.unit in ("%", "pp") for c in read[a:b]) and (
                "\u00f7" not in signs[a:b] or _meet(_Term(got.low - 1, got.high - 1, got.mid - 1, "%", "", False), page)):
            continue                                             # the growth from the one to the other: 104 less 100 is 4%, and so is 104 divided by 100
        if d - c > 1 and ((whole := _worked_out(read[c:d], signs[c:d], None)) is None or _meet(got, whole)):
            continue                                             # both sides are sums
        if not (page.cur or page.big or page.kind) and any(_meet(got, page, by) for by in (100, 0.01, 1e3, 1e-3, 1e6, 1e-6)):
            continue                                             # its unit may stand elsewhere
        shown = "".join(f" {x} " if x else _plain(t) for t, x in zip(texts[a:b], signs[a:b]))
        if page.mid > 0 > got.mid and _meet(got, replace(page, low=-page.high, high=-page.low, mid=-page.mid)):
            if not _WAY_SAID.search(_level(" ".join(map(_plain, cells[c][1:])))):
                (out if turned_round is None else turned_round).append(f"{shown} is {_as_shown(got.mid, texts[c], read[c], comma)}, the page says {_plain(texts[c])}: "
                                                                       "write the sign, or a label that says which way, such as Short or Over")
            continue
        out.append(f"{shown} is {_as_shown(got.mid, texts[c], read[c], comma)}, the page says {_plain(texts[c])}: correct what is wrong, or show one more decimal where it is rounded")
    return out


def _term(c, step=None):
    """step: what the last digit is worth, 0 for a count or a figure that is taken as it stands."""
    by = 0.01 if c.unit in ("%", "pp") else c.scale or 1.0
    half = (c.step if step is None else step) / 2
    return _Term((c.raw - half) * by, (c.raw + half) * by, c.raw * by, "%" if c.unit == "pp" else c.unit, c.cur, c.scale > 1)


def _worked_out(cells, signs, result):
    """The sum from left to right, times and divided by first, as a _Term. None when it can't be worked out for certain. result: the
    figure on the other side, or nothing."""
    only_sums = not {"\u00d7", "\u00f7"} & set(signs)
    whole = [c for c in cells if c is not None and c.raw == int(c.raw) and c.step >= 1]
    alike = result is not None and all(c is None or c in whole and c.scale == result.scale for c in cells) and result.step >= 1
    terms = []
    for c in cells:
        if c is None:
            continue
        step = c.step
        if c in whole:
            bare = not (c.unit or c.cur or c.scale)
            if only_sums:                                        # 100 less 40 is not 63: the figure beside it says how exact they are. Nobody rounds 3 and 4 to get 8
                step = 0 if abs(c.raw) < 10 and alike else min(x.step for x in whole if x.scale == c.scale)
            elif bare and abs(c.raw) < 100:
                step = 0
        terms.append(_term(c, step))
    ops = [s for s in signs if s]
    i = 0
    while i < len(ops):
        if ops[i] in "\u00d7\u00f7":
            joined = (_times if ops[i] == "\u00d7" else _divided)(terms[i], terms[i + 1])
            if joined is None:
                return None
            terms[i:i + 2] = [joined]
            ops.pop(i)
        else:
            i += 1
    total = terms[0]
    for op, t in zip(ops, terms[1:]):
        if total.kind != t.kind or not _one_unit(total, t) or op == "\u2212" and t.high < 0:          # less (41): the brackets may say the same as the sign
            return None
        low, high, mid = (total.low + t.low, total.high + t.high, total.mid + t.mid) if op == "+" else (total.low - t.high, total.high - t.low, total.mid - t.mid)
        total = _Term(low, high, mid, total.kind, total.cur or t.cur, total.big or t.big)
    return total


def _times(a, b):
    if a.cur and b.cur or {a.kind, b.kind} - {"", "%", "x"}:
        return None
    ends = [x * y for x in (a.low, a.high) for y in (b.low, b.high)]
    return _Term(min(ends), max(ends), a.mid * b.mid, "", a.cur or b.cur, a.big or b.big)


def _divided(a, b):
    if b.cur and not a.cur or not _curs_agree(a.cur, b.cur) or {a.kind, b.kind} - {"", "%", "x"} or b.low <= 0 <= b.high:
        return None
    ends = [x / y for x in (a.low, a.high) for y in (b.low, b.high)]
    return _Term(min(ends), max(ends), a.mid / b.mid, "", "" if b.cur else a.cur, a.big and not b.big)


def _one_unit(a, b):
    """Whether two figures can be compared: 41m beside EUR 176m is money too, 41 beside it may be anything."""
    if a.cur and b.cur:
        return _curs_agree(a.cur, b.cur)
    if (a.kind or b.kind) and (a.cur or b.cur or a.kind != b.kind and {a.kind, b.kind} - {"", "%", "x"}):
        return False
    return not (a.cur or b.cur) or a.big == b.big


def _meet(a, b, by=1.0):
    slack = 1e-9 * max(1.0, abs(a.mid), abs(b.mid * by))
    return a.low <= b.high * by + slack and b.low * by <= a.high + slack


def _as_shown(value, text, cell, comma):
    """The value as this text would write it: 135e6 like "EUR 132m" is "EUR 135m"."""
    value /= 0.01 if cell.unit in ("%", "pp") else cell.scale or 1.0
    s = _plain(text)
    if not (found := re.search(r"([(+\-\u2212]*)(" + _NUMBER + r")\)?", _level(s))):
        return f"{value:g}"
    was = found[2]
    places = len(m[1]) if cell.step < 1 and (m := re.search(r"[.,\u066b](\d+)$", was)) else 0
    point, group = (",", next((c for c in was[:-places or None] if c in ".' "), " ")) if comma else (".", ",")
    lead = re.sub("[-\u2212]", "", s[:found.start()])        # "-EUR 3m": the sign that stood there was that of the other figure
    number = f"{abs(value):,.{places}f}".translate({ord(","): group, ord("."): point})
    less = "\u2212" if value < 0 and re.search("[1-9]", number) else ""
    if re.search("[\u0660-\u0669]", s):
        number = number.translate({ord(str(i)): chr(0x660 + i) for i in range(10)} | {ord("."): "\u066b", ord(","): "\u066c"})
    front = (lead, less) if re.search("[-\u2212]", found[1]) else (less, lead)                    # "EUR -5.0m" keeps its sign beside the figure
    return re.sub(r"[()]", "", "".join(front) + number + s[found.end():]).strip()


# --------------------------------------------------------------------------------------------------- figure checks
_CUR_CODES = r"EUR|USD|GBP|EGP|SEK|NOK|DKK|CHF|AUD|CAD|JPY|CNY|RMB|SAR|AED|INR|ZAR|PLN|BRL|MXN|SGD|HKD|NZD|KRW|TRY|QAR|KWD|BHD|OMR|MAD"
_PLAIN = re.compile(r"[-\u2212]?(?:(?:[$€£¥]|(?:" + _CUR_CODES + r")\s?)-?)?(?P<num>[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]{1,2})?|[0-9]{1,12}(?:\.[0-9]{1,6})?)"
                    r"(?P<unit>%|x|\s?(?:k|m|mn|bn|thousand|million|billion))?(?:\s(?:" + _CUR_CODES + r"))?")

_CUR_PRE = r"(?:(?:US|AU|CA|NZ|HK|SG|A|C)\$|[$€£¥]|(?:" + _CUR_CODES + r")(?=[^\S\n\v]*[-+]?\d))"
_CUR_POST = r"(?:[^\S\n\v]+(?:" + _CUR_CODES + r")\b(?![^\S\n\v]*[-+]?\d))"          # not the one in front of the next amount
_SCALE_PAT = r"(?i:thousand|million|billion|crore|lakh|mn|mm|bn|k|m)\b"
_SCALE_MULT = {"k": 1e3, "thousand": 1e3, "m": 1e6, "mn": 1e6, "mm": 1e6, "million": 1e6, "bn": 1e9, "billion": 1e9, "lakh": 1e5, "crore": 1e7}
_CUR_NORM = {"€": "EUR", "$": "USD", "us$": "USD", "£": "GBP"}
_CUR_CODE_SET = set(_CUR_CODES.split("|"))
# The other spellings _CUR_PRE reads. RMB and CNY are one money.
_CUR_ALSO = {"us$": "USD", "a$": "AUD", "au$": "AUD", "c$": "CAD", "ca$": "CAD", "hk$": "HKD", "nz$": "NZD", "sg$": "SGD", "rmb": "CNY"}
# A bare sign stands for more than one currency, so it must never clash with one of those.
_CUR_BARE = {"$": {"USD", "AUD", "CAD", "HKD", "NZD", "SGD", "MXN", "BRL"}, "£": {"GBP", "EGP"}, "¥": {"JPY", "CNY"}}
_MONTHS = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|"
           r"oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|(?:ال)?(?:يناير|فبراير|مارس|[أا]بريل|مايو|يونيو|يوليو|[أا]غسطس|سبتمبر|"
           r"[أا]كتوبر|نوفمبر|ديسمبر))")
_NON_AMOUNTS = [
    re.compile(r"(?<![\w.,])(?:0\d{8,}|\+\d{10,15}(?!\d|\s*[$€£¥%A-Z])|(?:\+|0(?=\d))\d*(?:(?:[ /-]|\) ?| ?\()\d+){2,})(?![.,]?\d)"),       # a telephone number
    re.compile(r"\b\d{4}[-/.]\d{1,2}[-/.]\d{1,2}\b"),
    re.compile(r"\b\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}\b"),
    re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?(?:\s*(?:am|pm|a\.m\.|p\.m\.))?\b", re.I),
    re.compile(r"\b(?:[01]?\d|2[0-4])\s*(?:am|pm|a\.m\.|p\.m\.)\b", re.I),
    re.compile(r"\b(?:[12]?\d|3[01])(?:st|nd|rd|th)?\s+" + _MONTHS + r"(?:\s*,?\s*(?:19|20)\d{2})?\b", re.I),
    re.compile(r"\b" + _MONTHS + r"\s+(?:[12]?\d|3[01])(?:st|nd|rd|th)?(?:\s*,?\s*(?:19|20)\d{2})?\b", re.I),
    re.compile(r"\b(?:Q[1-4]|H[12]|[1-4]Q|6M|9M|12M|FY|CY)\s*'?(?:(?:19|20)\d{2}|\d{2})(?:/\d{2})?\b", re.I),
    re.compile(r"\b(?:Q[1-4]|H[12]|[1-4]Q)\b", re.I),
    re.compile(r"\b(?:pages?|pp?\.|slides?|sections?|sec\.|chapters?|clauses?|articles?|appendix|versions?|ver\.)\s*\d+(?:\.\d+)*(?:\s*[-–]\s*\d+(?:\.\d+)*)?(?!\s*(?:%|thousand|million|billion|mn|mm|bn|k|m)\b)", re.I),
    re.compile(r"\bv\.?\s*\d+(?:\.\d+)+\b", re.I),
    re.compile(r"\b(?:ISO|IAS|IFRS|ASC|IEC|DIN|ASTM|IEEE|ANSI|NIST|RFC|SOC|PCI|FIPS|FTSE|DAX|CAC|S&P|MSCI|EN|BS)\s+\d+(?:[-.:]\d+)*(?!\s*(?:%|(?i:thousand|million|billion|mn|mm|bn|k|m)\b))"),
    re.compile(r"(?<![$€£¥\w])\b(?:19|20)\d{2}\s*[-–/]\s*(?:(?:19|20)\d{2}|\d{2})\b"),
    re.compile(r"(?<![$€£¥\w.,])\d+[\s-]+(?:day|week|month|year|hour|minute)s?\b", re.I),                  # a length of time
    # the number after one of these is a name: phase 25, sites 21 and 22
    re.compile(r"\b(?:phase|step|option|stage|week|day|month|site|store|shop|unit|tier|level|team|lot|zone|region|item|no\.|number|building|floor|room|"
               r"route|branch|class|series|round|sprint|case|scenario|figure|table|exhibit|paragraph|note|annex|gate|rule|law|row|column|question|line)s?\s+\d+(?:(?:\s*,\s*|\s+(?:and|or|to)\s+|\s*[-–]\s*)\d+)*\b"
               r"(?![.,]\d|\s*(?:%|" + _SCALE_PAT + r"))", re.I),
]
_RANGE = re.compile(r"(?<![\w.,/-])(\d[\d,]*(?:\.\d+)?)\s*[-–]\s*(\d[\d,]*(?:\.\d+)?)\s*(%|" + _SCALE_PAT + r")")
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫٬٪", "0123456789.,%")
_AMT_RE = re.compile(
    r"(?<![A-Za-z0-9_/\-.])"
    r"(?:(?P<cur>" + _CUR_PRE + r")\s*(?P<sign1>[-+])?"
    r"|(?P<sign2>[-+])?(?P<cur2>" + _CUR_PRE + r")\s*"
    r"|(?P<sign3>[-+])?)"
    r"(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+|\d+)"
    r"(?:\s*(?P<scale>" + _SCALE_PAT + r")|\s*(?P<pct>%)|\s?(?P<multx>[xX]\b|×))?"
    r"(?P<cur3>" + _CUR_POST + r")?"
    r"(?![A-Za-z0-9_]|\.\d)"
)
_COUNTED_WORD = re.compile(r"[^\W\d_]{4,}")
_WORD_AFTER = re.compile(r"\s+(" + _COUNTED_WORD.pattern + ")")


def _norm_fig_text(text):
    return re.sub(r"\s+", " ", str(text).replace("\u00a0", " ").replace("\u202f", " ").replace("\u2212", "-").strip())


_AFTER_AMOUNT = re.compile(r"(?<![\w.,])(?!(?:19|20)\d\d\s)\d[\d,.]*[^\S\n\v]*(?:" + _SCALE_PAT + r"[^\S\n\v]*)?$")


def _cur_of(m):
    """The currency the amount parser read, in front of the number or behind it. None between two amounts on one line:
    "100.00 EUR 109.00 USD" does not say whose it is."""
    if (m.group("cur") or m.group("cur2") or "").strip().isalpha() and _AFTER_AMOUNT.search(m.string[max(0, m.start() - 40):m.start()]):
        return ""
    return (m.group("cur") or m.group("cur2") or m.group("cur3") or "").strip()


def _cur_code(raw):
    """One spelling of a currency. A bare sign stays itself, because _CUR_NORM would turn it into one country."""
    s = (raw or "").strip()
    if not s or s in _CUR_BARE:
        return s
    low = s.lower()
    if low in _CUR_ALSO:
        return _CUR_ALSO[low]
    if low in _CUR_NORM:
        return _CUR_NORM[low]
    up = s.upper()
    return up if up in _CUR_CODE_SET else s


def _curs_agree(a, b):
    """When either side has no currency, they agree. A bare sign agrees with every currency it can stand for."""
    if not a or not b:
        return True
    ca, cb = _cur_code(a), _cur_code(b)
    if ca == cb:
        return True
    return (ca in _CUR_BARE and cb in _CUR_BARE[ca]) or (cb in _CUR_BARE and ca in _CUR_BARE[cb])


_IN_BRACKETS = re.compile(r"\s*(?:(?:" + _CUR_CODES + r"|(?:US|AU|CA|NZ|HK|SG|A|C)?[$€£¥])\s*)?\([^()]*\)\s*(?:" + _CUR_CODES + r"|[$€£¥])?\s*")      # (8.9m), USD (8.9m), (8.9m) USD


def _amounts_of(text):
    """What a figure is worth, whatever its unit: EUR 8.9m and EUR 8,900k are one. The text itself when it holds no number."""
    s = _clean_scan(text)
    less = [bool(m.group("sign1") or m.group("sign2") or m.group("sign3")) and "-" in m.group(0) for m in _AMT_RE.finditer(s)]
    less = less if len(less) != 1 else [less[0] or bool(_IN_BRACKETS.fullmatch(s))]
    refs = _extract_refs(text)
    less = less if len(less) == len(refs) else [False] * len(refs)
    return [(-round(v, 6) if neg else round(v, 6), pct, cur) for (v, _, _, pct, _, cur), neg in zip(refs, less)] or text


_MINUS_LAST = re.compile(r"\d[^-()]{0,12}-$")


def _same_amounts(a, b):
    """Same worth, and the same money when both sides name a currency, in one of the ways to read them."""
    if any(_same_worth(x, y) for x in _readings(a) for y in _readings(b)):
        return True
    if not any(_MINUS_LAST.search(_norm_fig_text(t)) for t in (a, b)):
        return False
    return _same_amounts(*(re.sub(r"[-()]", " ", _norm_fig_text(t)).strip() for t in (a, b)))      # 120,000- in an export is (120,000)


def _same_worth(a, b):
    aa, bb = _amounts_of(a), _amounts_of(b)
    if not isinstance(aa, list) or not isinstance(bb, list) or len(aa) != len(bb):
        return aa == bb
    return all(x[0] == y[0] and x[1] == y[1] and _curs_agree(x[2], y[2]) for x, y in zip(aa, bb))


def _clean_scan(text):
    s = str(text).translate(_DIGITS).replace("\u00a0", " ").replace("\u202f", " ").replace("\u2212", "-")
    s = re.sub(r"(?<![\d,.])(\d{1,3}(?:\.\d{3})+),(\d{1,2})(?![\d,])", lambda m: f"{m.group(1).replace('.', '')}.{m.group(2)}", s)      # 1.234,56
    return re.sub(r"(?<![\d,.])(\d{1,3}),(\d{1,2})(?![\d,])", r"\1.\2", s)      # 8,9 with a decimal comma


_THOUSANDS = [re.compile(r"(?<![\w.,'’])(?!0)\d{1,3}(?:" + sep + r"\d{3})+(?!\d|[.,]\d{3})") for sep in (" ", r"\.", "['’]")]
_THOUSANDS.append(re.compile(r"(?<![\w.,])\d{1,2}(?:,\d\d)+,\d{3}(?![\d,])"))          # lakh and crore
_SCALE_WORDS = [(re.compile(r"(?i)(?<=\d)\s*(?:" + words + r")(?!\w)\.?"), " " + scale) for scale, words in (
    ("million", "millions|millionen|mio|mln|مليون|ملايين"), ("billion", "billions|milliarden|milliards?|mrd|مليار|مليارات"), ("thousand", "tausend|tsd|mille|ألف|الف|آلاف"),
    ("crore", "crores?"), ("lakh", "lakhs?|lacs?"), ("%", "per ?cent"))]
_SCALE_ONCE = re.compile(r"(?<!\d)(?<!\d,)(\d+(?:,\d+)*,?(?:\.\d+)?)(\s+(?:and|to|or)\s+(?:" + _CUR_PRE + r")?\s*\d[\d,]*(?:\.\d+)?\s*)(%|" + _SCALE_PAT + r")")      # $0.9 and $1.2bn


def _scaled(s):
    for pat, scale in _SCALE_WORDS:
        s = pat.sub(scale, s)
    return s


def _joined(text):
    """The text with thousands written the European, Swiss or Indian way (1 234 or 1.234, 1'234, 12,34,567) as one number, the
    words for a million in other languages as "million", and a scale said once for two figures at both."""
    s = str(text).translate(_DIGITS).replace("\u00a0", " ").replace("\u202f", " ").replace("\u2009", " ")
    for pat in _THOUSANDS:
        s = pat.sub(lambda m: re.sub(r"\D", "", m.group()), s)
    s = _scaled(re.sub(r"(?i)(?<=\d)\s*cr\b\.?", " crore", s))          # and "USD 12,500 CR", a credit, in the other reading
    s = _SCALE_ONCE.sub(r"\1\3\2\3", s)
    return re.sub(r"(?<![\d,.])(\d{4,}),(\d{1,2})(?![\d,])", r"\1.\2", s)


def _mask_non_amounts(text):
    s = _clean_scan(text)
    for pat in _NON_AMOUNTS:
        s = pat.sub(lambda m: " " * len(m.group(0)), s)
    return _RANGE.sub(r"\1\3 to \2\3", s)                     # 10-15% is 10% to 15%


def _readings(text):
    return list(dict.fromkeys((_scaled(str(text)), _joined(text))))


def _extract_amounts(text, counted=()):
    """Amounts in slide text. A bare number is one only before a word the table of figures has: "112 staff" where it says 120 staff.
    Rooms, telephones, laws, versions and "1.5x pay" are bare numbers too. [(raw, val, mantissa, mult, dec, is_pct, has_cur, has_scale, cur)]."""
    s, out = _mask_non_amounts(text), []
    for m in _AMT_RE.finditer(s):
        num = m.group("num")
        cur = _cur_of(m)
        has_cur = bool(cur)
        scale = (m.group("scale") or "").lower()
        is_pct = bool(m.group("pct"))
        has_comma = "," in num
        if m.group("multx"):                                 # 25x earnings, 1.5x pay, 10,000x magnification: worked out, or no figure of the deck
            continue
        mantissa = float(num.replace(",", ""))
        if not (has_cur or scale or is_pct or has_comma):
            if 1900 <= mantissa <= 2100:
                continue
            word = _WORD_AFTER.match(s, m.end())
            if mantissa < 20 or not word or word.group(1).lower() not in counted:
                continue
        mult = _SCALE_MULT.get(scale, 1.0)
        dec = len(num.partition(".")[2])
        raw = m.group(0).strip().lstrip("+")
        out.append((raw, mantissa * mult, mantissa, mult, dec, is_pct, has_cur, bool(scale), cur))
    return out


def _extract_refs(text, from_visual=True):
    """All numeric figures in a d.figures() entry, table cell or chart label: [(val, mantissa, mult, is_pct, from_visual, cur)]."""
    s, out = _RANGE.sub(r"\1\3 to \2\3", _clean_scan(text)), []
    for m in _AMT_RE.finditer(s):
        num = m.group("num")
        scale = (m.group("scale") or "").lower()
        is_pct = bool(m.group("pct"))
        mantissa = float(num.replace(",", ""))
        mult = _SCALE_MULT.get(scale, 1.0)
        out.append((mantissa * mult, mantissa, mult, is_pct, from_visual, _cur_of(m)))
    return out


def _detect_scale(text):
    t = _clean_scan(text)
    if re.search(r"(?:^|[\s,($€£])(?:(?:US|AU|CA|NZ|HK|SG|A|C)\$|[$€£¥]|" + _CUR_CODES + r")?\s*(?i:billions?|milliarden|milliards?|mrd|bn)\b|مليار", t):
        return 1e9
    if re.search(r"(?:^|[\s,($€£])(?:(?:US|AU|CA|NZ|HK|SG|A|C)\$|[$€£¥]|" + _CUR_CODES + r")?\s*(?i:millions?|millionen|mio|mln|mn|mm|m)\b|مليون|ملايين", t):
        return 1e6
    if re.search(r"(?:^|[\s,($€£])(?:(?:US|AU|CA|NZ|HK|SG|A|C)\$|[$€£¥]|" + _CUR_CODES + r")?\s*(?i:thousands?|tausend(?:en)?|tsd|k)\b|ألف|آلاف", t):
        return 1e3
    return 1e7 if re.search(r"(?i)\bcrores?\b", t) else 1e5 if re.search(r"(?i)\b(?:lakh|lac)s?\b", t) else 1.0


def _is_skipped_shape(sh):
    if sh.name in ("Source", "Tracker", "Number", "Mark", "Series name"):   # the names of the sections stand on every page; the number of a point, a reason or a mark counts nothing
        return True
    if sh.is_placeholder and "SLIDE_NUMBER" in str(sh.placeholder_format.type):
        return True
    return any(f.get("type") == "slidenum" for f in sh._element.iter(qn("a:fld")))


def _slide_texts(page):
    shapes = list(page.slide.shapes)
    out, i = [], 0
    while i < len(shapes):
        sh = shapes[i]
        if _is_skipped_shape(sh) or (getattr(sh, "has_table", False) and sh.has_table) or (getattr(sh, "has_chart", False) and sh.has_chart):
            i += 1
            continue
        if getattr(sh, "has_text_frame", False) and sh.has_text_frame:
            t = sh.text_frame.text or ""
            if sh.name == "Chart title":
                t = _AXIS_SAID.sub("", t)
            if sh.name == "Figure" and i + 1 < len(shapes) and shapes[i + 1].name == "Figure label" and shapes[i + 1].has_text_frame:
                t = f"{t} {shapes[i + 1].text_frame.text or ''}"
                i += 1
            if t.strip():
                out.append(t)
        i += 1
    return out


def _rows_read(shape):
    """The cells of a table row by row, the first column first, also where the kit turned the columns itself."""
    return [list(r.cells)[::-1 if shape.name in (_GRID_TURNED, _STEPS_TURNED, _PLAN_TURNED) else 1] for r in shape.table.rows]


def _slide_refs(page):
    """Reference figures from every chart and table on this slide."""
    part_heads = {}
    for part in page.parts:
        ht = " ".join(s.text_frame.text for s in part.shapes if s.name in ("Heading", "Chart title") and getattr(s, "has_text_frame", False))
        for s in part.shapes:
            part_heads[id(s._element)] = ht
    refs = []
    for sh in page.slide.shapes:
        if getattr(sh, "has_table", False) and sh.has_table:
            t_scale = _detect_scale(part_heads.get(id(sh._element), ""))
            t_rows = [[c.text for c in r] for r in _rows_read(sh)]
            row0_scale = _detect_scale(t_rows[0][0]) if t_rows and t_rows[0] else 1.0
            col_scales = [_detect_scale(h) for h in t_rows[0]] if t_rows else []
            for r in t_rows:
                for c, cell_text in enumerate(r):
                    sc = col_scales[c] if c < len(col_scales) and col_scales[c] != 1.0 else (row0_scale if row0_scale != 1.0 else t_scale)
                    for val, mant, mult, is_pct, fv, cur in (x for t in _readings(cell_text) for x in _extract_refs(t, from_visual=True)):
                        refs.append((val, mant, mult, is_pct, fv, cur))
                        if mult == 1.0 and not is_pct and sc > 1.0:
                            refs.append((val * sc, mant, sc, False, fv, cur))
        elif getattr(sh, "has_chart", False) and sh.has_chart:
            ch_title = part_heads.get(id(sh._element), "")
            ch_scale = _detect_scale(ch_title)
            ch_pct = "%" in ch_title or bool(re.search(r"\bpercent", ch_title, re.I))
            for pie in sh.chart._chartSpace.iter(*(qn(f"c:{kind}Chart") for kind in ("pie", "pie3D", "ofPie", "doughnut"))):
                for ser in pie.iter(qn("c:ser")):            # a pie of 120 and 80 shows 60% and 40%
                    vals = [abs(float(v.text)) for v in ser.iterfind(qn("c:val") + "//" + qn("c:v")) if re.fullmatch(r"[-+\d.eE]+", v.text or "")]
                    refs += [(100 * v / sum(vals), 100 * v / sum(vals), 1.0, True, True, "") for v in vals if sum(vals)]
            try:
                plots = [(plot, list(plot.categories or ()), list(plot.series)) for plot in sh.chart.plots]
            except (ValueError, NotImplementedError):                               # a kind python-pptx has no reader for (3-D, surface, stock): from the XML
                plots = []
                for v in sh.chart._chartSpace.iterfind(".//" + qn("c:pt") + "/" + qn("c:v")):
                    try:
                        av = abs(float(v.text))
                        refs += [(av, av, 1.0, ch_pct, True, "")] + [(av * ch_scale, av, ch_scale, False, True, "")] * (ch_scale > 1.0 and not ch_pct)
                    except (TypeError, ValueError):
                        refs += _extract_refs(v.text or "", from_visual=True)
            for plot, cats, series in plots:
                for cat in cats:
                    for val, mant, mult, is_pct, fv, cur in _extract_refs(str(cat), from_visual=True):
                        refs.append((val, mant, mult, is_pct, fv, cur))
                for s in series:
                    if s.name == "Below":
                        continue
                    if s.name == "Label":
                        for pt in s.points:
                            if pt.data_label.has_text_frame:
                                for val, mant, mult, is_pct, fv, cur in _extract_refs(pt.data_label.text_frame.text, from_visual=True):
                                    refs.append((val, mant, mult, is_pct, fv, cur))
                                    if mult == 1.0 and not is_pct and ch_scale > 1.0:
                                        refs.append((val * ch_scale, mant, ch_scale, False, fv, cur))
                        continue
                    nf = s._element.find(".//" + qn("c:numFmt"))
                    is_pct_fmt = nf is not None and "%" in (nf.get("formatCode") or "")
                    for v in _values(s):
                        if isinstance(v, (int, float)) and not isinstance(v, bool):
                            av = abs(float(v))
                            refs.append((av, av, 1.0, ch_pct, True, ""))
                            if is_pct_fmt:
                                refs.append((av * 100.0, av * 100.0, 1.0, True, True, ""))
                            if ch_scale > 1.0 and not is_pct_fmt and not ch_pct:
                                refs.append((av * ch_scale, av, ch_scale, False, True, ""))
    return refs


def _values(series):
    """The figures of a series, of a cloud of points both coordinates. A point that holds #N/A is left out: the library's own reader stops at it."""
    return [float(v.text) for v in series._element.iter(qn("c:v"))
            if re.fullmatch(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", v.text or "") and any(a.tag in (qn("c:val"), qn("c:xVal"), qn("c:yVal"), qn("c:bubbleSize")) for a in v.iterancestors())]


def _matches_any(amt, refs):
    raw, val, mant, mult, dec, is_pct, has_cur, has_scale, cur = amt
    letter = not has_cur and bool(re.search(r"\s[mMkK]$", raw))          # 1,250 M&A deals, 1,250 m of cable: a word or metres, as well as millions
    half = (0.5 + 1e-6) * (10.0 ** -dec) * mult
    half_m = (0.5 + 1e-6) * (10.0 ** -dec)
    for r_val, r_mant, r_mult, r_pct, r_visual, r_cur in refs:
        if not _curs_agree(cur, r_cur):
            continue                                         # both name a currency, and they are two different ones
        if (is_pct or has_scale) and not (r_visual or r_pct or r_cur) and r_mult == 1.0 and abs(r_mant - mant) <= half_m:
            return True                                      # {"share": 45}, written "45% of sales": a bare number takes the unit beside it
        if is_pct:
            if r_pct and abs(r_val - val) <= half:
                return True
            if r_visual and r_mult == 1.0 and (abs(r_val - val) <= half or abs(r_val * 100.0 - val) <= half):
                return True
            if not r_pct and r_mult == 1.0 and 0 < r_val <= 1.0 and abs(r_val * 100.0 - val) <= half:
                return True
        else:
            if r_pct:
                continue
            if abs(r_val - val) <= half:
                return True
            if has_scale and r_mult == 1.0 and (letter or not r_visual and r_mant < 1000) and abs(r_mant - mant) <= half_m:
                return True                                 # {"revenue": 48.6}, written "EUR 48.6 million"
            if not has_scale and not has_cur and dec > 0 and r_mult > 1.0 and abs(r_mant - mant) <= half_m:
                return True
    return False


# ------------------------------------------------------------------------------- what a reader notices, helpers
_CAVEAT = re.compile(r"\b(?:not included|does not include|excluding|excludes|excluded|assumes|assumed|assumption|"
                     r"estimate|estimated|unaudited|provisional|before tax)\b", re.I)
_FILE_SOURCE = re.compile(r"[\w.-]+\.(?:md|xlsx|xls|csv|pdf|docx?|pptx?|txt|json)", re.I)
_MONEY = r"(?:costs?|spend(?:ing)?|rents?|revenues?|turnover|sales|profits?|ebitda|budgets?|loans?|debts?|cash|prices?|fees?|wages|salaries)"
_MONEY_WORD = re.compile(r"\b" + _MONEY + r"\b", re.I)
_AFTER_MONEY = re.compile(r"\s*(?:$|[.,;:)]|(?:in|a|per|by|from|to|for|and|or|than|on|this|last|below|under|over|above|less|more|net|gross|operating|total|staff|" + _MONEY + r")\b)", re.I)
_CUR_WORDS = "TRY|MAD|ALL|TOP"                                 # codes that are words in capitals too: only beside an amount
_CUR_NAMED = re.compile(r"[$€£¥]|\b(?!(?:" + _CUR_WORDS + r")\b)(?:" + _CUR_CODES + r")\b|"
                        r"\b(?i:euros?|dollars?|pounds?|francs?|dirhams?|riyals?|dinars?|liras?|yen|yuan|rupees?)\b|"
                        r"\b(?:" + _CUR_WORDS + r")(?=[ \t]*\(?[ \t]*[-+]?[ \t]*\d)|"
                        r"(?<![\w.,])\d[\d.,]*(?:[ \t]*" + _SCALE_PAT + r")?\)?[ \t]*(?:" + _CUR_WORDS + r")\b")


def _chart_says_nothing_new(page):
    """A bars chart of one or two bars that is not the whole page, or whose every value already stands in a table or the headline figures."""
    charts = [given for kind, _, given in page.made if kind == "bars"
              and not any(isinstance(v, (list, tuple)) for vs in (given.get("series") or {}).values() for v in vs)]          # ranges are the comparison
    if not charts or any(kind == "panel" for kind, *_ in page.made):         # a panel says why: that is not in the figures
        return False
    rank = re.compile(r"(?:#|rank(?:ing)?|position|place)\.?", re.I)
    rank_series = {name for chart in charts for name in chart.get("series") or {} if rank.fullmatch(_plain(name).strip())}
    tabled = copy.copy(page)
    tabled.made, original, wide = [], [], False
    for kind, box, given in page.made:
        if kind == "numbers":
            tabled.made.append((kind, box, given))
            original.append((kind, box, given))
        elif kind == "table":
            rows = given.get("rows")
            if not isinstance(rows, (list, tuple)) or not rows or not all(isinstance(row, (list, tuple, range)) for row in rows):
                continue
            wide |= sorted((len(rows), max(map(len, rows)))) >= [4, 5]
            rank_cols = {i for i, cell in enumerate(rows[0]) if rank.fullmatch(_plain(cell).strip())}
            kept = [[cell for i, cell in enumerate(row) if i not in rank_cols] for j, row in enumerate(rows)
                    if not (j and row and rank.fullmatch(_plain(row[0]).strip()))]
            tabled.made.append((kind, box, {**given, "rows": kept}))
            original.append((kind, box, given))
    shown = _table_and_headline_refs(tabled)
    tabled.made = original
    ranks_shown = _table_and_headline_refs(tabled) if rank_series else []
    for given in charts:
        series, names = given.get("series") or {}, given.get("names") or []
        if len(series) == 1 and len(names) <= 2 and not (len(names) == 2 and page.body and len(page.made) == 1 and page.made[0][1].w * page.made[0][1].h > 0.9 * page.body.w * page.body.h):
            return True                                      # two bars over the whole page are the comparison that its title names
        vals = [(name, v) for name, vs in series.items() for v in vs if v is not None]
        if vals and (shown or ranks_shown) and not (wide and len(series) == 1 and len(names) >= 4) and all(
                _chart_amount_shown(v, given.get("title") or "", ranks_shown if name in rank_series else shown) for name, v in vals):
            return True
    return False


_ALONE = re.compile(r"\b(?:only|sole|alone)\b", re.I)
_LOSES = re.compile(r"\b(?:los(?:es|ing|s|t money)|lose money|in the red|negative result|unprofitable)\b", re.I)
_RESULT = re.compile(r"\b(?:results?|profits?|loss(?:es)?|ebit(?:da)?|margins?|earnings|surplus)\b", re.I)
_ALL = re.compile(r"\b(?:total|sum|group|company|all)\b", re.I)
_BELOW = re.compile(r"\s*(?:[-\u2212]\s*[^\d\s-]{0,3}\s?\d|\(\s*[^\d\s(]{0,3}\s?\d[\d.,]*\s*%?\s*\)|[^\d\s(]{1,3}\s?[-\u2212]\s?\d)")


def _same_year(title, head):
    """Not when both name a year and it is another one: last year's losses say nothing about this year's title."""
    a, b = (set(re.findall(r"\b(?:19|20)\d\d\b", str(t))) for t in (title, head))
    return not (a and b) or bool(a & b)


def _more_than_the_only_loser(page):
    """The names with a loss, where the title says that one alone makes one and a chart or table of results shows two or more."""
    title = _unmarked(page.slide.shapes.title.text_frame.text) if page.slide.shapes.title else ""
    if not (_ALONE.search(title) and _LOSES.search(title)):
        return []
    for kind, _, given in page.made:
        pairs = []
        if kind == "bars":
            for name, vals in (given.get("series") or {}).items():
                if _RESULT.search(f"{given.get('title') or ''} {name}") and _same_year(title, name):
                    pairs.append([(str(n), v is not None and (max(v) if isinstance(v, (tuple, list)) else v) < 0) for n, v in zip(given["names"], vals)])          # a range is below when all of it is
        elif kind == "table" and given.get("rows"):
            head, *rows = [[str(c) for c in r] for r in given["rows"]]
            pairs = [[(r[0], bool(_BELOW.match(r[i]))) for r in rows if i < len(r)] for i, h in enumerate(head) if i and _RESULT.search(h) and _same_year(title, h)]
        for col in pairs:
            out = [n.replace("*", "") for n, below in col if below and not _ALL.search(n)]
            if len(out) > 1 and any(n.lower() in title.lower() for n in out):            # it is about one of these, not about years
                return out
    return []


def _table_and_headline_refs(page):
    refs = []
    for kind, _, given in page.made:
        if kind == "table":
            rows = given.get("rows") or []
            heads = [given.get("title") or ""] + ([str(c) for c in rows[0]] if rows else [])
            scale = max((_detect_scale(h) for h in heads), default=1.0)
            for row in rows:
                for cell in row:
                    got = [x for t in _readings(str(cell)) for x in _extract_refs(t)]
                    refs += got
                    if scale > 1:
                        refs += [(val * scale, mant, scale, pct, fv, cur) for val, mant, mult, pct, fv, cur in got if mult == 1.0 and not pct]
        elif kind == "numbers":
            for item in given.get("items") or []:
                for bit in item:
                    refs += [x for t in _readings(str(bit)) for x in _extract_refs(t)]
    return refs


def _chart_amount_shown(v, title, refs):
    av, scale = abs(float(v)), _detect_scale(title)
    want = [av] + ([av * scale] if scale > 1 else [])
    for r_val, r_mant, r_mult, r_pct, _, _ in refs:
        if r_pct:
            continue
        if any(abs(r_val - w) <= 1e-6 * max(1.0, abs(w)) or abs(r_mant - w) <= 1e-6 for w in want):
            return True
        if r_mult > 1 and abs(r_mant - av) <= 1e-6:
            return True
    return False


_ROOM_LEFT = {"reasons": "say under each claim what proves it, in a sentence or two with its figure",
              "case": "a further result with its figure, or a chart of what changed beside the case",
              "plan": "join it with another page",
              "compare": "join it with another page, or add the measures that are missing",
              "steps": "join it with another page",
              "timeline": "join it with another page",
              "table": "add what the title is measured against as a column, such as last year or the budget, or join it with another page"}


_A_DATE = re.compile(rf"(?<!\w)(?:{_MONTH})(?!\w)|\b[QHTS][1-4]\b|\b20\d\d-[01]\d\b|"
                     r"(?i:(?:^|\b(?:in|by|of|end|mid|early|late|year|from|since|until|before|after|half|spring|summer|autumn|winter|en|fin|d[ée]but|mi|d['’]ici|ende|anfang|mitte|bis|ab|"
                     r"finales de|para|في|نهاية|بداية|منتصف|قبل|بعد|عام|سنة|حتى)[ -])20\d\d\W*$)|"
                     r"(?i:\b(?:now|today|tonight|tomorrow|immediately|at once|asap|(?:mon|tues|wednes|thurs|fri|satur|sun)days?|(?:days?|weeks?|months?|quarters?|years?)(?![-\u2010\u2011])|"
                     r"maintenant|aujourd['’]hui|demain|(?:lun|mar|mercre|jeu|vendre|same)di|dimanche|jours?|semaines?|mois|trimestre|ann[ée]e|"
                     r"jetzt|sofort|heute|morgen|(?:mon|diens|donners|frei|sams|sonn)tag|mittwoch|tag(?:e|en)?|wochen?|monat(?:e|en|s)?|quartal|jahr(?:e|en|es)?|"
                     r"ahora|hoy|mañana|lunes|martes|mi[ée]rcoles|jueves|viernes|s[áa]bado|domingo|d[ií]as?|semanas?|mes(?:es)?|año)\b)|"
                     r"(?<!\w)(?:و|ب|قبل )?(?:ال)?(?:يوم|[أا]يام|غد[اً]*|[آأا]ن|[أا]سبوع|[أا]سابيع|شهر|[أا]شهر|ربع|سنة|عام|فور[اً]*|[أا]حد|[إا]ثنين|ثلاثاء|[أا]ربعاء|خميس|جمعة|سبت)(?!\w)")
# A day and a month in figures: 12.05, 3.5. and 12/5. "1.1" may count steps, and in "Version 1.12" a word says what the figures are.
_A_DAY = re.compile(r"(?i)(?:(?:by|on|until|till|from|to|before|after|le|du|au|avant|d[èe]s|am|bis|ab|vom|zum|vor|el|hasta|antes del|قبل|حتى|في)\s+)?"
                    r"(?:(?:0?[1-9]|[12]\d|3[01])\.(?:0?[1-9]|1[0-2])\.|(?:[012]\d|3[01])\.(?:0[1-9]|1[0-2])|(?=\d*/?\d\d)(?:(?:0?[1-9]|[12]\d|3[01])/(?:0?[1-9]|1[0-2])|(?:0?[1-9]|1[0-2])/(?:[12]\d|3[01])))(?![\d./])")


def _dated(text):
    """Whether a text says when: a date, a day of the week, "within two weeks", "now"."""
    s = " ".join(_level(text).split())
    return bool(_A_DATE.search(s) or _A_DAY.match(s))


def _closes(page):
    """Whether this is the last page and holds only the next steps, as a table or as steps: three of them are enough to end on."""
    shown = [p for p in page.deck.pages if p.slide._element.get("show") not in ("0", "false")]
    if len(shown) < 3 or shown[-1] is not page or len(page.made) != 1:
        return False
    kind, _, given = page.made[0]
    if kind == "table":                                      # one column of dates, and no figures
        cells = [[str(c).strip() for c in row] for row in given["rows"][1:]]
        dated = [c for c in range(min(map(len, cells), default=0)) if all(_dated(row[c]) for row in cells)]
        return bool(dated) and not any(re.search(r"\d", t) for row in cells for c, t in enumerate(row) if c not in dated)
    return kind in ("steps", "timeline", "plan")


def _calm(page):
    """Whether a page is empty on purpose: one headline figure, one picture, or one text right across it, as a quote is."""
    if len(page.made) != 1:
        return False
    kind, box, given = page.made[0]
    return (kind == "numbers" and len(given["items"]) == 1 or kind == "picture"
            or kind == "text" and len(given["words"]) <= 2 and box.w > 0.6 * page.body.w and sum(len(t.split()) for t in given["words"]) >= 6)


def _room_left(page):
    """What would fill the lower part of this page, by what stands on it."""
    kinds = [kind for kind, _, _ in page.made]
    if "panel" in kinds and any(_ALIKE.get(kind) == "chart or table" for kind in kinds):
        return "join it with another page; more words are no cure"
    return next((_ROOM_LEFT[kind] for kind in kinds if kind in _ROOM_LEFT), "a table or chart in place of the panels, or join it with another page; more words are no cure" if "panel" in kinds else "join it with another page")


_WORDED = ("text", "bullets", "panel", "reasons", "case", "steps", "timeline")      # the parts that are words to read


def _told(page, *kinds):
    """The words of these parts of a page, piece by piece, as the script gave them."""
    out = []
    for kind, _, given in page.made:
        if kind in kinds:
            out += [given["head"] or "", *given["words"]] if "words" in given else [x for it in given.get("items") or [] for x in it]
            out += [x for it in given.get("results") or [] for x in (" ".join(it[:2]), *it[2:])]          # of a case: "31% of sales"
    return [str(t) for t in out if t]


# The words that a sentence needs to read figures out, in the languages of most decks. Any other word may be a reason, so the point is left alone.
_READING = frozenset(("a an the it its this is was are were be been had has have in on at of by to from for and then with after against versus vs than between over under "
                      "went goes rose rises risen fell falls fallen grew grows grown reached reaches stood stands came comes moved increased increases decreased decreases dropped "
                      "drops climbed climbs up down more less higher lower year years while each both respectively compared "
                      "le la les l un une des de du d en à au aux et est était sont puis passe passé atteint contre par ans "
                      "der die das den dem ein eine im von vom zu zum auf und ist war waren stieg steigt fiel fällt dann nach bei lag liegt gegen jahr "
                      "في من إلى الى و ب على كان كانت بلغ بلغت ثم ارتفع ارتفعت انخفض انخفضت مقابل عام سنة "
                      "m bn k x million millions billion billions thousand mio mrd مليون مليار ألف euro euros dollar dollars pound pounds percent").split())


def _read_aloud(page):
    """The points of the panels that only say again what the chart or table on the page shows: two or more figures, all of them there, and no word
    beside them but the names in the exhibit and what a sentence needs to read them out."""
    shown, names = set(), set()

    def look(x):
        if isinstance(x, (int, float)) and not isinstance(x, bool):
            shown.update((round(abs(x), 6), round(abs(100 * x), 6)))
        elif isinstance(x, str):
            words, figures = split(x)
            names.update(words, figures)
            shown.update(figures)
        elif isinstance(x, (list, tuple, dict)):
            for y in [*x, *(x.values() if isinstance(x, dict) else ())]:
                look(y)

    def split(text):
        text = _joined(_clean_scan(_plain(text)))
        return [w.casefold() for w in re.findall(r"[^\W\d_]+", text)], [round(float(n.replace(",", "")), 6) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)]

    for kind, _, given in page.made:
        if kind in ("bars", "line", "bridge", "scatter", "table", "compare"):
            look({k: v for k, v in given.items() if k in ("title", "names", "series", "steps", "points", "rows", "options")})
    out = []
    for point in _told(page, "panel"):
        words, figures = split(point)
        figures = [n for n in figures if not (n in names and 1900 <= n <= 2100)]                     # the year of a column is its name
        if len(figures) > 1 and all(n in shown for n in figures) and all(w in _READING or w in names or re.fullmatch(_CUR_CODES, w.upper()) for w in words):
            out.append(point)
    return out


def _page_words(page):
    return sum(len(_plain(t).split()) for t in _told(page, *_WORDED))


def _figure_told_thrice(page):
    """The first figure that the words of the page tell three times. Years, dates and counts below 10 stay out."""
    following = re.compile(r"[ \t]+([^\W\d_]{2,})\b")
    bits = [page.slide.shapes.title.text_frame.text or ""] if page.slide.shapes.title else []
    bits += _told(page, *_WORDED)
    for kind, _, given in page.made:
        if kind == "numbers":
            for item in given.get("items") or []:
                bits += [" ".join(item[:2]), *item[2:]] if len(item) > 1 and following.match(" " + item[1]) else item
    linking = set(("above about after also and are around as at before below between by during for from had has have in into is less more "
                   "near of on only onto or over per than that the then to under was were will with without").split())
    seen = {}
    for bit in bits:
        ways = []
        for reading in reversed(_readings(_plain(bit))):
            text, found = _mask_non_amounts(reading), []
            for m in _AMT_RE.finditer(text):
                if m["multx"]:
                    continue
                num, scale, is_pct = m["num"], (m["scale"] or "").lower(), bool(m["pct"])
                val = float(num.replace(",", "")) * _SCALE_MULT.get(scale, 1.0)
                if not math.isfinite(val):
                    continue
                raw, noun, after = m[0].strip().lstrip("+"), "", set()
                if not (scale or is_pct or _cur_of(m)):
                    if val < 10 or 1900 <= val <= 2100:
                        continue
                    words, at = [], m.end()
                    while len(words) < 3 and (word := following.match(text, at)) and word[1].casefold() not in linking:
                        words.append(word[1])
                        at = word.end()
                    if "," in num or val >= 1000 and words:      # long enough to be the same figure, unless the nouns differ
                        after = {w.casefold() for w in words}
                    elif words:
                        noun = words[0].casefold()
                        raw += " " + words[0]
                        if m["sign3"] == "-":
                            val = -val
                    else:
                        continue
                found.append(((round(val, 6), is_pct, noun), raw, after))
            ways.append(found)
        for key, raw, after in max(ways, key=len, default=[]):
            seen.setdefault(key, []).append((raw, after))
    hits = []
    for told in seen.values():
        nouns = [w for _, after in told for w in after]
        n = sum(not after for _, after in told) + max(map(nouns.count, nouns), default=0)
        if n >= 3:
            hits.append((n, told[0][0]))
    return max(hits)[1] if hits else ""


_ALIKE = ({k: "chart or table" for k in ("table", "compare", "bars", "line", "scatter", "bridge", "picture", "plan")}
          | {"text": "words", "bullets": "words", "reasons": "words", "case": "case"})


def _page_shape(page):
    """The parts and their rough place, as a reader sees them: a table beside three points and a chart beside three points are
    one page. A lone full-width table or chart does not count, nor does a case: several of them are read against each other."""
    if not page.made or page.body is None:
        return None
    if len(page.made) == 1 and _ALIKE.get(page.made[0][0]) in ("chart or table", "case") and page.made[0][1].w >= 0.9 * page.body.w:
        return None
    out = []
    mid_x, mid_y = page.body.x + page.body.w / 2, page.body.y + page.body.h / 2
    for kind, box, _ in page.made:
        side = "full" if box.w >= 0.9 * page.body.w else ("left" if box.x + box.w / 2 < mid_x else "right")
        band = "upper" if box.y + box.h / 2 < mid_y - 0.01 else "lower"
        out.append((_ALIKE.get(kind, kind), side, band))
    return tuple(sorted(out))


def _same_shape_remarks(pages, breaks=()):
    """Three alike in a row, or more than two thirds of six and more: which ones to build again, all at once, so that it is said
    once. breaks: the numbers of the section pages, where a row ends."""
    shapes, remarks = [_page_shape(p) for p in pages], []
    for sh in dict.fromkeys(x for x in shapes if x is not None):
        hold = [p for p, x in zip(pages, shapes) if x == sh]
        run, again, last = 0, [], 0
        for p, x in zip(pages, shapes):
            run = 0 if x != sh else 1 if any(last < b < p.n for b in breaks) else run + 1
            last = p.n
            if run == 3:
                again.append(p)
                run = 0
        if len(pages) >= 6 and len(hold) > 2 * len(pages) / 3:             # half would send a page to and fro between two layouts
            rest = [p for p in hold if p not in again]
            again += rest[len(pages) // 2:]
        if again:
            again.sort(key=lambda p: p.n)
            remarks.append((again[0].n, f"slides {', '.join(str(p.n) for p in hold)} have the same shape: rebuild {' and '.join(str(p.n) for p in again)} as the "
                                        "message asks and unlike the pages beside it: a wide chart over short p.text() in a row, words left and chart right, two charts side by side"))
    return remarks


_ADVICE = re.compile(r"recommend|\badvi[sc]e|\bpropos", re.I)              # said in other words than the option's name


def _answer_comes_late(deck, pages):
    """(slide, slide) when the advised option is first said well after the first page. A deck without a choice may build up as it likes."""
    name = next(iter(deck.hues), "")
    if len(deck.hues) < 2 or not pages or re.search(r"[^\W\d_a-zA-Z\u00c0-\u024f]", name):
        return None
    keys = [w[:4].lower() for w in re.findall(r"\w{3,}", name)]

    def says(text):
        return bool(keys) and "?" not in text and all(k in text.lower() for k in keys)

    early = [p for p in deck.pages if p.n <= pages[0].n and p.slide._element.get("show") not in ("0", "false")]
    if any(says(t) or _ADVICE.search(t) for p in early for t in [sh.text_frame.text for sh in p.slide.shapes if sh.has_text_frame] + _told(p, "numbers", "text", "bullets", "panel", "reasons", "case")):
        return None
    if any(kind == "compare" and given.get("pick") is not None for kind, _, given in pages[0].made):
        return None
    late = next((p.n for p in pages[2:] if says(deck._story_title(p))), None)
    return (early[0].n, late) if late else None


_WHEN = re.compile(r"\d|\b" + _MONTHS + r"\b", re.I)


def _measures_left_out(deck, pages):
    """(slide, names) of the first chart of things whose own rows in the material hold at least two more figures each, when no
    table of the deck lists them. Only short, plain rows count: what cannot be read as such is left alone."""
    blob = deck.__dict__.get("_blob") or ""
    if not 0 < len(blob) < 300_000:                             # a comparison is a short table, an export of every sale is none
        return None
    cells = [c for p in pages for kind, _, given in p.made if kind in ("table", "compare")
             for c in [*(given.get("options") or []), *((given.get("rows") or [[]])[0]), *(row[0] for row in given.get("rows") or [] if row)]]
    tabled = {_plain(str(c)).strip().lower() for c in cells}
    lines = None
    for p in pages:
        for kind, _, given in p.made:
            names = [_plain(str(n)).strip() for n in given.get("names") or []] if kind == "bars" else []
            if not 3 <= len(names) <= 12 or any(len(n) < 3 or _WHEN.search(n) for n in names) or sum(n.lower() in tabled for n in names) >= 3:
                continue
            if lines is None:
                lines = [x.strip(" |\t*\"") for x in blob.split("\n")]
            more = 0
            for n in names:
                rests = [x[len(n):] for x in lines if x.lower().startswith(n.lower()) and x[len(n):len(n) + 1] in tuple("|;,\t *\"")]
                cells = [[c for c in re.split(r"[|;\t]" if re.search(r"[|;\t]", r) else r"," if "," in r else r"\s+", r) if re.search(r"\d", c)] for r in rests]
                more += any(len(given.get("series") or [1]) + 2 <= len(c) <= 8 for c in cells)
            if more >= 3:
                return p.n, names
    return None


def _money_without_currency(pages):
    """The first slide with a money unit, when the deck never writes a currency and at least five such amounts stand."""
    money, first = 0, None
    for p in pages:
        if p.slide._element.get("show") in ("0", "false"):
            continue
        bits = [p.slide.shapes.title.text_frame.text] if p.slide.shapes.title else []
        bits += _told(p, *_WORDED)
        for kind, _, given in p.made:
            if kind in ("bars", "line", "scatter", "bridge", "plan"):
                bits.append(given.get("title") or "")
            elif kind == "table":
                rows = given.get("rows") or []
                bits += [given.get("title") or "", *([str(c) for c in rows[0]] if rows else [])]
            elif kind == "compare":
                bits += [given.get("title") or "", *(str(c) for row in given.get("rows") or [] for c in row)]
            elif kind == "numbers":
                for item in given.get("items") or []:
                    bits += [" ".join(item[:2]), *item[2:]]
        for bit in bits:
            text = _clean_scan(_readings(_plain(bit))[-1])
            if _CUR_NAMED.search(text):
                return None
            text = _RANGE.sub(r"\1\3 to \2\3", text)
            if not _MONEY_WORD.search(text):                     # 140k active users: only what the words call money is money
                continue
            for m in _AMT_RE.finditer(text):
                if _SCALE_MULT.get((m["scale"] or "").lower()) in (1e3, 1e6, 1e9) and _AFTER_MONEY.match(text, m.end()):
                    money += 1
                    first = first or p.n
    return first if money >= 5 else None


def _advice_against_own_page(deck, pages):
    """The first page that says an option other than the advice is the only one that works."""
    from fractions import Fraction
    from unicodedata import name as letter_name

    names = list(deck.hues)
    if len(names) < 2 or any(not isinstance(n, str) or not any(c.isalnum() for c in n)
                             or any(c.isalpha() and not letter_name(c, "").startswith("LATIN ") for c in n) for n in names):
        return None
    labels = [_norm_fig_text(_plain(n)) for n in names]
    keys = [n.casefold() for n in labels]
    leading = {}
    for i, key in enumerate(keys):
        words = key.split()
        for end in range(1, len(words) + 1):
            leading.setdefault(" ".join(words[:end]), []).append(i)

    figures = re.compile(_AMT_RE.pattern, re.I)
    joined = re.compile(r"[-/\u2013\u2014]|\s+[-/\u2013\u2014]\s*\d|[.,]\d")

    def amount(m):
        if not m or m["multx"] or len(m["num"]) > 18 or joined.match(m.string, m.end()):
            return None
        sign = -1 if "-" in (m["sign1"], m["sign2"], m["sign3"]) else 1
        scale = int(_SCALE_MULT.get((m["scale"] or "").lower(), 1))
        return Fraction(m["num"].replace(",", "")) * sign * scale, bool(m["pct"]), _cur_of(m)

    def same(a, b):
        return a is not None and b is not None and a[:2] == b[:2] and bool(a[2]) == bool(b[2]) and _curs_agree(a[2], b[2])

    amounts = [amount(found[0]) if len(found) == 1 else None for found in (list(figures.finditer(n)) for n in labels)]
    advised = "|".join(re.escape(k) for k, owners in leading.items() if k == keys[0] or owners == [0])
    mentions = re.compile(r"(?<![\w-])(?:" + advised + r")(?![\w-]|[.,]\d)")
    concession = re.compile(r"\b(?:but|still|yet|because|although|even so)\b", re.I)
    doubt = re.compile(r"[?\uff1f]|\b(?:if|unless|whether|assuming|provided|as long as|no|not|never|none|nothing|"
                       r"previously|formerly|yesterday|or so|last (?:day|week|month|quarter|year|season|time)|"
                       r"(?:days?|weeks?|months?|quarters?|years?) ago)\b|n['’]t\b", re.I)
    subject = re.compile(r"(?:(?P<scope>(?:across|among|at|by|during|for|from|in|on|under|with|within) (?:[^,?!;:]|(?<=\d),(?=\d))+), )?"
                         r"(?:only (?P<first>.+)|(?P<own>.+) (?:alone|is the only (?:one|option|price) that))", re.I)
    # "Fit" by itself can also be past tense.
    predicate = re.compile(r"(?<= )(?:fits|works?|pass(?:es)?|holds?|stays? within|keeps? to|meets?|is (?:within|possible|allowed|affordable))\b(?![-'’])", re.I)
    whole = re.compile(r"^(?:across|among|for|in) (?:all|every)\b", re.I)
    part = re.compile(r"^[A-Z]|(?i:\b(?:across|among|at|by|during|for|from|in|on|over|through|until|with)\b)")

    for p in pages:
        bits = [deck._story_title(p)] + _told(p, "numbers", *_WORDED)
        sentences = [_norm_fig_text(s) for bit in bits for s in re.split(r"(?<=[.!?])\s+|[\n\v]+", _plain(bit)) if s.strip()]
        explained = {i for i, s in enumerate(sentences) if concession.search(s) and
                     (mentions.search(s.casefold()) or any(same(amount(m), amounts[0]) for m in figures.finditer(s)))}
        for i, s in enumerate(sentences):
            if doubt.search(s):
                continue
            for verb in reversed(list(predicate.finditer(s))):
                m = subject.fullmatch(s[:verb.start()].rstrip())
                if not m:
                    continue
                label = (m["first"] or m["own"]).strip()
                key = label.casefold()
                hits = [j for j, name in enumerate(keys) if key == name]
                if not hits:
                    value = amount(figures.fullmatch(label))
                    owners = leading.get(key, ())
                    hits = [j for j, a in enumerate(amounts) if j in owners or same(a, value)]
                if not hits:
                    continue
                scope = m["scope"]
                scoped = (scope and not whole.match(scope)) or part.search(s[verb.end():].lstrip())
                if len(hits) == 1 and hits[0] != 0 and not (scoped and explained - {i}):
                    return p.n, (f'this page says only "{names[hits[0]]}" qualifies, and the advice is "{names[0]}": '
                                 "change the advice or say on the same page why the advice stands")
                break
    return None


# ------------------------------------------------------------------------------- every figure traced to its source
# One reader for both sides: _slide_items() says what a reader of a finished deck sees, _facts() what a source says, with the same
# rules for numbers, units, periods and words. Used by save() and, at the end of a turn, by the app (deck_trace.py). This file is
# also copied alone beside a script, so it reads every kind of source itself.
@dataclass
class _Source:
    name: str
    path: str = ""
    text: "str | None" = None
    accuse: bool = True
    kind: str = "file"          # file | folder (it only lies there) | chat | web | ocr | made


@dataclass
class _Item:
    """One figure on a slide. value holds the scale (8.9 under EUR m is 8.9e6), raw is the number as it is written. words belong to
    the figure itself; more is what stands over it (the title of its chart or table, a word in front of a sentence)."""
    slide: int
    where: str
    label: str
    words: frozenset
    shown: str
    value: float
    step: float
    unit: str                   # "%", "pp" (points), "x", "year", "tonne" .. or "" for money and counts
    cur: str
    period: str                 # "2026", "2026 Q3", "2026-03", "2022-2026" or ""
    group: str                  # slide/kind and number/column or series: "3/pie1/0", "3/stack1/2", "3/table1/2", "3/words4/0"
    pos: int                    # the row, category or place in the sentence
    raw: float = 0.0
    more: frozenset = frozenset()
    said: str = ""              # the whole sentence, or the names over the figure
    end: str = ""               # "low" or "high": one end of a range; "was" or "now": from the one to the other
    part: str = ""              # in a bridge: "total" for a bar that stands on the ground, "step" for one that hangs
    open: bool = False          # 12.400 on slides that say nowhere whether that is twelve or twelve thousand


@dataclass
class _Fact:
    file: str
    place: str
    quote: str
    words: frozenset
    value: float
    step: float
    unit: str
    cur: str
    period: str
    raw: float = 0.0
    more: frozenset = frozenset()
    label: str = ""             # the names over it, or its part of the sentence
    shown: str = ""
    end: str = ""
    names: tuple = ()           # of a row with more than one name, the words of each, and at last those of their headings: (("quay", "house"), ("leeds",), ("asset", "city"))
    row: int = 0                # in a table, its row and its column; 0 and -1 in a sentence
    col: int = -1
    parts: frozenset = frozenset()         # of a year, named over the whole table: {"H2"}, see _parts_in()


@dataclass
class _Found:
    item: _Item
    state: str                  # traced | differs | untraced
    by: str = ""                # source | sum | rule | assumed | chat | page
    fact: "_Fact | None" = None
    should: str = ""
    why: str = ""
    others: list = field(default_factory=list)
    doubt: "_Fact | None" = None          # what says something else under this name, if the figures beside it show that it speaks of the same
    like: tuple = ()            # (a fact of the same value, the words of the figure that no source has for it)
    firm: bool = False          # traced by its full name, by its cell or by the person: no sum overrules it
    whole: str = ""             # what differs, when it is not one figure: "the slices add up to 90%, not 100%"
    seen: "_Fact | None" = None           # the line of a source that why quotes, though it says another value
    remark: bool = False        # not traced, and why says what does not fit: worth a look, and no proof
    unnamed: bool = False       # traced by its value and its place alone: its name is in another language in the source, and nothing compares the two
    stands: bool = False        # not traced, though its very value stands in a source: under other words, or while another source has another value


@dataclass
class _Trace:
    found: list
    unread: list                # [(file name, reason)]
    passed: bool = False        # the slides hold numbers that are not among the figures: "28 months", "9 out of 10"

    @property
    def traced(self):
        return [x for x in self.found if x.state == "traced"]

    @property
    def differs(self):
        return [x for x in self.found if x.state == "differs"]

    wrong = differs             # its older name

    @property
    def unnamed(self):
        return [x for x in self.traced if x.unnamed]

    @property
    def untraced(self):
        return [x for x in self.found if x.state == "untraced"]

    @property
    def total(self):
        return len(self.found)

    @property
    def slides(self):
        return sorted({x.item.slide for x in self.found if x.state != "traced"})


@dataclass(slots=True)
class _Seen:
    """A figure with what stands around it, before it is known whether it is on a slide or in a source."""
    words: frozenset
    more: frozenset
    label: str
    shown: str
    value: float
    raw: float
    step: float
    unit: str
    cur: str
    period: str
    row: int = 0
    col: int = 0
    quote: str = ""
    end: str = ""
    part: str = ""
    names: tuple = ()
    parts: frozenset = frozenset()         # of a year, named over the whole table: {"H2"}, see _parts_in()


@dataclass(slots=True)
class _Cell:
    kind: str                   # n a figure, p a period, u only a unit, t words
    text: str
    raw: float = 0.0
    step: float = 1.0
    unit: str = ""
    cur: str = ""
    scale: float = 0.0          # 0: the cell does not say one
    period: str = ""


# ---- numbers. Every change to the text keeps its length, so what is found can be cut from the text as it stands on the page.
_LEVEL = {**_DIGITS, **{ord("۰") + i: str(i) for i in range(10)}, ord("\u2212"): "-", ord("\u2010"): "-", ord("\u2011"): "-", ord("’"): "'",
          **dict.fromkeys(map(ord, "\u202f\u2009\u2007"), "\u00a0"), **dict.fromkeys(map(ord, "\u200b\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\ufeff\t"), " ")}
_CODES = _CUR_CODES + r"|JOD|LBP|PKR|NGN|KES|THB|MYR|IDR|HUF|CZK|TWD|PHP|ILS"
_MONEY_NAMES = {"euro": "EUR", "dollar": "USD", "pound": "GBP", "rupee": "INR", "يورو": "EUR", "دولار": "USD", "جنيه": "EGP", "ريال": "SAR", "درهم": "AED",
                "rs": "INR", "₹": "INR", "le": "EGP", "e£": "EGP", "r$": "BRL", "s$": "SGD", "円": "JPY", "元": "CNY", "人民币": "CNY", "원": "KRW", "tl": "TRY", "₺": "TRY", "руб": "RUB"}
_CUR_ANY = (r"(?:(?:US|AU|CA|NZ|HK|SG|[ACRS])?\$|E£|[€£¥₹]|(?:" + _CODES + r")(?![A-Za-z])|(?:Rs\.?|LE)(?![A-Za-z])|"
            r"(?i:euros?|dollars?|pounds?|rupees?)(?![A-Za-z])|(?:يورو|دولار|جنيه|ريال|درهم)(?!\w)|円|人民币|元|원|₺|TL(?![A-Za-z])|(?i:руб)(?:\.|(?!\w)))")
_SCALES = ((1e3, r"[kK]|(?i:thousands?|tsd\.?|tausend|mille|milliers|miles|milhares|migliaia|mila|duizend|tys\.?|тыс\.?|tkr)|ألف|الف|آلاف|千|천"),
           (1e6, r"[mM]|(?i:mn|mm|mio\.?|mln|millions?|millionen|milh(?:ões|ão)|mill(?:ones|ón)|milion[ei]|miljoen|milyon|млн\.?|mkr)|مليون|ملايين|百万|백만"),
           (1e9, r"(?i:bn|billions?|mrd\.?|milliards?|milliarden|bilh(?:ões|ão)|miliard[oi]|miljard|milyar|mld|млрд\.?)|Md|مليار|مليارات|十億|十亿|십억"), (1e12, r"(?i:tn|trn|trillions?)"),
           (1e5, r"(?i:lakhs?|lacs?)"), (1e7, r"(?i:crores?|cr\.?)"), (1e4, r"万|萬|만"), (1e8, r"億|亿|억"))
# Scales only beside a currency: "R$ mil" and "mil euros" are thousands, "$5 mil" is millions, "Bin TL" is thousands and "bin" alone a bin
_SCALE_BESIDE = r"(?i:mil(?!\w)(?!\.)|bin(?=\s?(?:TL|TRY|₺)))"
_SCALE_ANY = "(?:" + "|".join(p for _, p in _SCALES) + ")"
_OF_CUR = r"\s?(?:d['’]\s?|(?i:de|di|of|van)\s)?"             # "milliers d'euros", "millions of dollars"
_SCALE_END = r"(?=(?:" + _CUR_ANY + r")|[^\w]|$)"
_PER_CENT = r"%|(?i:per\s?cent|percent|pour\s?cents?|prozent)(?!\w)|(?:في|ب)\s?(?:ال)?(?:مئة|مائة)"
_POINTS = r"(?i:-?(?:percentage|%)[\s-]?points?|%\s?pts|points?|pts?|ppts?|pp)(?!\w)|نقاط|نقطة"
_BASIS = r"(?i:bps?|basis\spoints?)(?!\w)"
_SPANS = {"year": r"years?|yrs?|ans|années?|jahre?n?|سنوات|سنة|أعوام", "month": r"months?|mois|monate?n?|أشهر|شهر", "week": r"weeks?|semaines?|wochen?|أسابيع|أسبوع",
          "day": r"days?|jours?|tage?n?|أيام|يوم", "hour": r"hours?|hrs?|heures?|stunden?|ساعات|ساعة", "minute": r"minutes?|mins?|minuten|دقائق|دقيقة"}
_SPAN_ANY = r"(?i:" + "|".join(_SPANS.values()) + r")(?!\w)"
_MEASURES = {"kilotonne": r"kt|kilotonnes?", "tonne": r"t|tonnes?|tons?|طن", "kg": r"kg|kilos?", "km": r"km", "kwh": r"kWh", "mwh": r"MWh", "gwh": r"GWh", "twh": r"TWh", "kw": r"kW", "mw": r"MW", "gw": r"GW",
             "litre": r"litres?|liters?", "sqm": r"sqm|m2|m²|sq\sm", "sqft": r"sq\.?\s?ft", "hectare": r"ha|hectares?", "barrel": r"bbl|barrels?", "°c": r"°C"}
_MEASURE_ANY = "(?:" + "|".join(_MEASURES.values()) + r")(?!\w)"
_NUMBER = r"\d{1,3}(?:,\d{3})+(?!\d)(?:\.\d+)?|\d{1,3}(?:\.\d{3})+(?!\d)(?:,\d+)?|\d{1,3}(?:[\u00a0']\d{3})+(?!\d)(?:[.,]\d+)?|\d{1,2}(?:,\d\d)+,\d{3}(?!\d)(?:\.\d+)?|\d+(?:[.,]\d+)?"
_FIGURE_IN = re.compile(
    r"(?<![\w/#])(?<!\w[.,])(?:(?P<c1>" + _CUR_ANY + r")\s?(?P<neg>\(|-)?\s?)?(?:(?P<ahead>%)\s?(?=\d))?(?P<num>" + _NUMBER + r")(?:\)(?=\s?" + _SCALE_ANY + r"(?!\w)))?"
    r"(?:\s?(?P<pp>" + _POINTS + r")|\s?(?P<bps>" + _BASIS + r")|\s?(?P<pct>" + _PER_CENT + r")|[\s-]?(?P<span>" + _SPAN_ANY + r")|\s?(?P<x>[xX×](?!\w)|times(?!\w))"
    r"|\s?(?P<scale>" + _SCALE_ANY + "|" + _SCALE_BESIDE + r")" + _SCALE_END + r"|\s?(?P<measure>" + _MEASURE_ANY + r"))?"
    r"(?:(?<=[\w%)])\s?(?P<then>" + _MEASURE_ANY + r"))?"
    r"(?=(?:" + _OF_CUR + r"(?P<c3>" + _CUR_ANY + r"))?)(?![A-Za-z\d]|[.,/]\d|-[A-Za-z])")
_BIG_SPACE = re.compile(r"(?<![\w.,\u00a0])\d{1,3}(?: \d{3})+(?!\d)")
_ABOUT = re.compile(r"(?i)(?:\b(?:about|around|some|roughly|approximately|approx\.?|nearly|almost|over|more than|less than|fewer than|under|up to|at least|at most|circa|ca?\.|"
                    r"environ|près de|plus de|moins de|etwa|rund|fast|über|knapp)|[~≈<>≥≤]|حوالي|نحو|قرابة|أكثر من|أقل من)\s*$")


def _level(text):
    return str(text).translate(_LEVEL)


_NO_ENGLISH = re.compile(r"(?i)[äöüßãõñışğ]|(?<!\w)(?:und|der|für|von|umsatz|kosten|gewinn|tonnen|stück|mitarbeiter|t€|teur|tsd|mrd|receita|custos?|vendas|ventas|ingresos|costes|ricavi|costi|omzet|gelir|gider|milyon|ventes|chiffre d'affaires)(?!\w)")


def _comma_locale(text, semicolons=False):
    """2: this text writes 7,6 and 1.250 or 1 250. 1: it writes 7,6. 0: it writes 7.6. What 1,250 is worth hangs on it. 3: it has
    12.400 and nothing that says whether that is twelve or twelve thousand. semicolons: a file that needs its commas for the numbers."""
    s = _level(text)
    commas = len(re.findall(r"(?<![\d.,])\d+,\d{1,2}(?![\d,]|\.\d)", s)) + len(re.findall(r"\d\.\d{3},\d", s))
    dots = len(re.findall(r"(?<![\d.,])(?:\d+\.\d{1,2}|0\.\d{3,}|\d+\.\d{4,})(?![\d.]|,\d)", s)) + len(re.findall(r"\d,\d{3}(?:\.\d|(?![\d.,]))", s))
    if commas <= dots:
        if dots or not _POINT_AND_THREE.search(s):
            return 0
        return 2 if semicolons or re.search(r"(?<![\d.,])[1-9]\d{0,2}(?:\.\d{3}){2,}(?![\d.,])", s) or _NO_ENGLISH.search(s) else 3
    return 2 if re.search(r"(?<![\d.,])[1-9]\d{0,2}(?:\.\d{3})+(?![\d.])|\d[ \u00a0]\d{3}(?!\d)", s) else 1


_POINT_AND_THREE = re.compile(r"(?<![\d.,])[1-9]\d{0,2}\.\d{3}(?![\d.,]|\s?%)")


def _number(num, comma=0):
    """(value, places behind the point, zeros at its end) of the digits as they are written."""
    s = re.sub(r"[\u00a0' ]", "", num)
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif s.count(",") > 1 or s.count(".") > 1:
        s = re.sub(r"[.,]", "", s)
    elif "," in s:
        grouped = re.fullmatch(r"[1-9]\d{0,2},\d{3}", s) and comma != 2
        s = s.replace(",", "" if grouped else ".")
    elif comma in (1, 2) and re.fullmatch(r"[1-9]\d{0,2}\.\d{3}", s):
        s = s.replace(".", "")
    whole, _, behind = s.partition(".")
    return float(s), len(behind), 0 if behind else len(whole) - len(whole.rstrip("0")) if whole.strip("0") else 0, len(whole)


def _step_of(num, comma=0, about=False):
    """What the last digit that counts is worth: 8.9 is 0.1, and 1,200 is 100, as it may be 1,187 rounded. Two digits always count,
    so 40 is 40 and not 38, unless the text says "about"."""
    value, places, zeros, digits = _number(num, comma)
    if places:
        return 10.0 ** -places * (5 if about else 1)
    step = 10.0 ** min(zeros, max(0, digits - (1 if about else 2)))
    return step * 5 if about and value % (step * 10) == step * 5 else step * 2 if about and step == 1 else step


def _currency(raw):
    s = (raw or "").strip().rstrip(".")
    low = s.lower()
    return _MONEY_NAMES.get(low) or _MONEY_NAMES.get(low.rstrip("s")) or _cur_code(s)


def _scale_of(token, cur=""):
    if not token:
        return 0.0
    if token.lower() in ("mil", "bin"):
        return 0.0 if not cur else 1e6 if token.lower() == "mil" and cur in ("$", "USD", "GBP", "£", "CAD", "AUD") else 1e3
    return next(by for by, pat in _SCALES if re.fullmatch(pat, token))


def _named(token, table):
    return next((name for name, pat in table.items() if re.fullmatch(pat, token, re.I)), "")


def _hard_spaces(s, comma):
    """1 234 is one number where the text writes numbers that way, or where a currency or a scale stands beside it."""
    def one(m):
        beside = re.match(r"\s?(?:" + _CUR_ANY + "|" + _SCALE_ANY + _SCALE_END + "|%)", s[m.end():m.end() + 40]) or re.search(_CUR_ANY + r"\s?$", s[max(0, m.start() - 20):m.start()])
        return m.group().replace(" ", "\u00a0") if comma or beside else m.group()
    return _BIG_SPACE.sub(one, s) if " " in s else s


@dataclass(slots=True)
class _Amount:
    start: int
    end: int
    raw: float
    step: float
    unit: str
    cur: str
    scale: float                # 0: none is written
    bare: bool                  # only digits
    about: bool
    linked: bool = False        # the second end of a range


_BETWEEN = re.compile(r"\s*(?:-|–|—|\bto\b|\band\b|\bor\b|à|\bbis\b|إلى|الى)\s*")


def _amounts_in(s, comma=0):
    """Every amount in a text that went through _level(), as it stands: whether it is a figure at all is for the caller to say."""
    out, last_cur = [], ""
    s = _hard_spaces(s, comma)
    for m in _FIGURE_IN.finditer(s):
        if len(m["num"]) > 40:
            continue                                             # a key or a dump of digits
        c1, c3 = _currency(m["c1"]), _currency(m["c3"])
        if c1 and c3 and c1 != c3 and last_cur == c1:             # 100 EUR 109 USD: the first one's EUR stands before the second number too
            c1 = ""
        cur = c1 or c3
        start = m.start() if c1 or not m["c1"] else m.start("num")
        end = m.end("c3") if c3 and not c1 else m.end()
        about = bool(_ABOUT.search(s[max(0, start - 40):start]))
        raw, step = _number(m["num"], comma)[0], _step_of(m["num"], comma, about)
        unit = "pp" if m["pp"] or m["bps"] else "%" if m["pct"] or m["ahead"] else "x" if m["x"] else _named(m["span"], _SPANS) if m["span"] else _named(m["measure"] or m["then"] or "", _MEASURES)
        if m["bps"]:
            raw, step = raw / 100, step / 100
        before = s[start - 1:start] if start else ""
        if before == "-" and re.search(r"(?<!\d)(?<!\d[A-Za-z])[^\W\d_]-$", s[max(0, start - 4):start]):
            continue                                             # COVID-19, F-16
        minus = m["neg"] or before == "-" and re.fullmatch(r"|[\s(:;=\u00a0\"~]", s[max(0, start - 2):start - 1])
        if before == "-" and minus:
            start -= 1
        if m["neg"] == "(" and s[end:end + 1] == ")" and ")" not in m[0]:
            end += 1
        if unit == "%" and step >= 10 and not about:
            step = 1.0                                           # 110% is not 112%, though EUR 110m may be 112
        a = _Amount(start, end, -raw if minus else raw, step, unit, cur, _scale_of(m["scale"], cur), not (c1 or c3 or unit or m["scale"] or re.search(r"\D", m["num"])), about)
        if out and _BETWEEN.fullmatch(s[out[-1].end:a.start + (1 if minus and before == "-" else 0)]):
            p = out[-1]                                          # 10-15%, EUR 4 to 5m: what is said once holds for both
            a.linked = not (p.unit and p.unit != a.unit) and not (p.linked or p.bare and 1900 <= p.raw <= 2100)
            if a.linked and s[p.end:a.start].strip() not in ("and", "or"):
                p.unit, p.scale, p.cur = p.unit or (a.unit if not p.scale and not p.cur else ""), p.scale or a.scale, p.cur or a.cur
                a.cur = a.cur or p.cur
                p.bare = p.bare and a.bare
            elif a.linked and p.bare and a.unit and re.search(r"(?i)\bbetween\s*$", s[max(0, p.start - 20):p.start]):
                p.unit, p.bare = a.unit, False
        out.append(a)
        last_cur = c3 if not c1 else ""
    return out


# ---- periods
_MONTH_NO = {name: i for i, names in enumerate((
    "jan january janvier januar يناير", "feb february février fevrier februar فبراير", "mar march mars märz مارس", "apr april avril أبريل ابريل", "may mai مايو", "jun june juin juni يونيو",
    "jul july juillet juli يوليو", "aug august août aout أغسطس اغسطس", "sep sept september septembre سبتمبر", "oct october octobre oktober أكتوبر اكتوبر", "nov november novembre نوفمبر",
    "dec december décembre decembre dezember ديسمبر"), 1) for name in names.split()}
_MONTH_ANY = r"(?i:" + "|".join(sorted(_MONTH_NO, key=len, reverse=True)) + r")(?!\w)\.?"
_YEAR = r"(?:19|20)\d\d"
_PERIOD_IN = re.compile(
    r"(?P<a>(?<![\w.,])" + _YEAR + r")\s?(?:[-–/]|to|and|bis|à|et|إلى)\s?(?P<b>" + _YEAR + r"|(?<=[-–/])\d\d)(?![\w%]|[.,-]\d)"
    r"|(?<![\w.,/-])(?P<iy>" + _YEAR + r")[-/.](?P<im>\d\d?)[-/.]\d\d?(?!\d)"
    r"|(?<![\w.,/-])\d\d?[-/.](?P<dm>\d\d?)[-/.](?P<dy>" + _YEAR + r"|\d\d)(?!\d)"
    r"|(?<!\w)(?:\d\d?(?:st|nd|rd|th|\.)?\s+)?(?P<mon>" + _MONTH_ANY + r")(?:\s\d\d?(?:st|nd|rd|th)?,)?(?:[\s,-]\s?|\s?')(?P<my>" + _YEAR + r"|(?<=')\d\d)(?!\d|[.,]\d)"
    r"|(?<!\w)(?P<q>[QTH][1-4]|[1-4][QTH])(?!\w)(?:\s?/?\s?(?:FY\s?)?'?(?P<qy>" + _YEAR + r"|(?<=[\s'Y])\d\d)(?![\w%]|[.,]\d))?"
    r"|(?<!\w)(?:FY|CY)\s?'?(?P<fy>" + _YEAR + r"|\d\d)(?:/\d\d)?(?P<fs>[EFBAP])?(?!\w)"
    r"|(?<![\w.,$€£¥/])(?<![\d]-)(?P<y>" + _YEAR + r")(?P<s>[EFBAP](?!\w))?(?![\w%]|[.,/]\d|-\d|\s?%|\s?(?i:thousand|million|billion|bn|mn|per\s?cent)(?!\w))")
_CUR_BEFORE = re.compile(_CUR_ANY + r"\s?-?$")
_KINDS = {"E": "forecast", "F": "forecast", "B": "budget", "P": "plan", "A": ""}


def _year4(y):
    return y if len(y) == 4 else ("19" if int(y) > 60 else "20") + y


def _periods_in(s):
    """[(start, end, "2026" | "2026 Q3" | "2026-03" | "2022-2026" | "Q3", "forecast" | "")] of a text that went through _level()."""
    out = []
    for m in _PERIOD_IN.finditer(s):
        if _CUR_BEFORE.search(s[max(0, m.start() - 8):m.start()]):
            continue                                             # EUR 2026 is money
        kind = _KINDS.get(m["s"] or m["fs"] or "", "")
        if m["a"]:
            a, b = m["a"], m["b"] if len(m["b"]) == 4 else m["a"][:2] + m["b"]
            if len(m["b"]) == 2 and int(b) <= int(a):
                if not 1 <= int(m["b"]) <= 12:
                    continue
                said = f"{a}-{m['b']}"                           # 2026-03 is a month
            else:
                said = f"{a}-{b}" if int(a) < int(b) else a      # "2025/2024" over two columns or two amounts: the newer one first, and no span
        elif m["iy"] or m["dy"]:
            y, mon = _year4(m["iy"] or m["dy"]), int(m["im"] or m["dm"])
            said = f"{y}-{mon:02d}" if 1 <= mon <= 12 else y
        elif m["mon"]:
            said = f"{_year4(m['my'])}-{_MONTH_NO[m['mon'].lower().rstrip('.')]:02d}"
        elif m["q"]:
            q = "".join(sorted(m["q"], reverse=True)).replace("T", "Q")
            said = f"{_year4(m['qy'])} {q}" if m["qy"] else q
        else:
            said = _year4(m["fy"] or m["y"])
        out.append((m.start(), m.end(), said, kind))
    return out


_YEAR_END = re.compile(r"(?i)(?<!\d)31(?:st)?(?!\d)")


def _closing(s, periods):
    """"Portfolio at 31 December 2025" is the year 2025, and not a month of it. Only beside words: a row of a ledger is of its day."""
    return [(a, b, said[:4] if re.fullmatch(r"\d{4}-12", said) and _YEAR_END.search(s[max(0, a - 3):b]) else said, kind) for a, b, said, kind in periods]


def _one_period(*said):
    """The period that several headings give together: 2026 over Q3 is 2026 Q3."""
    said = list(dict.fromkeys(x for x in said if x))
    if len(said) < 2:
        return said[0] if said else ""
    part, year = next((x for x in said if re.fullmatch(r"[QH]\d", x)), ""), next((x for x in said if re.fullmatch(r"\d{4}", x)), "")
    return f"{year} {part}" if part and year else max(said, key=len)


def _blank(s, spans):
    for a, b in spans:
        s = s[:a] + " " * (b - a) + s[b:]
    return s


# ---- words
_NO_WORD = frozenset("""the a an of in on at to by for from with and or as our we us its it is are was were be been being has have had this that these those than then there their they per each
 about around some roughly approximately approx nearly almost over more reach reached went go goes moved against versus vs compared until till stand stands stood came come comes want wants make makes made give gives gave show shows shown run runs ran also still now
 today earlier previous prior year yearly annual annually annum month monthly figure figures key value values amount number data item items actual actuals company will would can could may might did does do so if when while which who
 what how much many up into out within across between both all any one two three first second last next n
 fin début ende anfang nombre anzahl عدد نهاية بداية
 le la les un une des du de et en au aux passe passent par pour sur est sont était avec dans ce cette nos notre plus moins environ an ans année contre atteint atteignent
 der die das den dem ein eine einer von im am zu mit und auf für ist sind war waren wir unser etwa rund jahr um gegen betrug beträgt erreicht erreichte
 في من على إلى الى عن مع أن ان هو هي هذا هذه كان كانت بلغ بلغت وصل وصلت التي الذي حوالي نحو سنة عام سنويا لكل مقابل و""".split())
_LIMITING = re.compile(r"(?i)(?<!\w)(?:excl|incl|without|before|after|net|gross|only|except|adjusted|underlying|like-for-like|hors|sans|ohne|vor|nach|باستثناء|بدون|قبل|بعد)")
_WORD_IN = re.compile(r"[^\W_]{2,}|\d|(?<=[a-z]\s)[A-Z](?![\w'’&])|^\s*[A-Z]\s*$")              # Plant A is not plant B
_SAME = {**dict.fromkeys("grew grow grows growing growth rose rise rises risen rising increase increased increases up gain gained widen widens widened improve improves improved improving climb climbs climbed croissance hausse augmenté progressé wachstum stieg steigt gestiegen نمو ارتفع ارتفعت زاد زادت زيادة نما ترتفع يرتفع تزيد يزيد".split(), "growth"),
         **dict.fromkeys("fell fall falls fallen falling decline declined declines decrease decreased decreases narrow narrows narrowed shrink shrinks shrank drop dropped down lower baisse baissé reculé rückgang sank sinkt gesunken انخفض انخفضت انخفاض تراجع تنخفض ينخفض".split(), "fall"),
         **dict.fromkeys("proportion".split(), "share"), **dict.fromkeys("save saves saved saving savings".split(), "saving"), **dict.fromkeys("employ employs employed employing employee employees".split(), "employee"),
         **{form: many for many, forms in {"فروع": "فرع فرعا الفرع الفروع", "موظفين": "موظف موظفا موظفون الموظفون الموظفين موظفي", "متاجر": "متجر متجرا المتجر المتاجر", "عملاء": "عميل عميلا العميل العملاء",
                                           "مصانع": "مصنع مصنعا المصنع المصانع", "شركات": "شركة الشركات", "طلبات": "طلب طلبا الطلبات", "عقود": "عقد عقدا العقود"}.items() for form in forms.split()}}          # one shop and many shops
_stems = {}


def _stem(word):
    """One form of a word: brands and brand, الإيرادات and إيرادات. "" for a word that says nothing about which figure it is."""
    got = _stems.get(word)
    if got is None:
        import unicodedata
        low = word.casefold()
        s = "".join(c for c in unicodedata.normalize("NFKD", low) if not unicodedata.combining(c))
        if len(low.strip()) == 1 and word.strip().isupper():
            got = word.strip()                                   # the A of plant A
        elif word not in ("US", "IT") and (low in _NO_WORD or s in _NO_WORD):
            got = ""
        elif low in _SAME:
            got = _SAME[low]
        elif re.match(r"[\u0600-\u06ff]", s):
            s = s.replace("ى", "ي").replace("ة", "ه").replace("ـ", "")
            got = re.sub(r"^(?:وال|بال|كال|فال|ال|لل)(?=\w{2})", "", s)
        elif len(s) > 8 and re.fullmatch(r"(?:aus|ab|an|auf|ein|ge|ver|be)\w{4,}te[nrsm]?", s):
            got = re.sub(r"e[nrsm]?$", "", s)                    # "ausgelieferte Teile" and "Teile ausgeliefert"
        elif len(s) > 3 and s.endswith("ies"):
            got = s[:-3] + "y"
        else:
            got = s[:-1] if len(s) > 3 and s.endswith("s") and not s.endswith(("ss", "us", "is")) else s
        if len(_stems) > 200_000:
            _stems.clear()
        _stems[word] = got
    return got


def _words_in(s):
    return frozenset(filter(None, map(_stem, _WORD_IN.findall(s))))


# ---- a heading: "Sales (EUR m)", "Gross margin, % of sales", "€'000"
_HEAD_UNIT = re.compile(
    r"(?<![A-Za-z])(?P<c>" + _CUR_ANY + r")\s?(?P<s>'?000s?(?!\w)|(?:" + _SCALE_ANY + "|" + _SCALE_BESIDE + r")(?![\w]))?|(?<![A-Za-z])(?P<s2>" + _SCALE_ANY + "|" + _SCALE_BESIDE + r"|T(?=EUR|USD|CHF|€))" + _OF_CUR + r"(?P<c2>" + _CUR_ANY + r")"
    r"|(?P<k>'000s?|(?:(?<=\()|(?<=\bin )|(?<=, ))000s?(?=\s*(?:[),]|$|[^\W\d]{1,8}\))))(?!\w)|(?<!\w)(?P<s3>(?i:thousands?|millions?|billions?|lakhs?|crores?|millionen|milliarden|milliards?|mio|mrd|tsd|milh(?:ões|ares)|millones|milioni|milyon|milyar|млн|тыс|млрд)|مليون|ملايين|مليار|ألف|آلاف|百万|億|亿|万|千)(?!\w)(?:\s+(?P<u4>" + _MEASURE_ANY + r")(?=\s*(?:[)\],]|$)))?"          # "Cargo, thousand tonnes"
    r"|(?P<pct>" + _PER_CENT + r")|(?:^|(?<=[(,\[]))\s*(?:in\s)?(?P<u>" + _POINTS + "|[xX]|" + _SPAN_ANY + "|" + _MEASURE_ANY + "|" + _SCALE_ANY + r")\s*(?=[)\],]|$)"
    r"|(?<=[^\W\d_]{2}\s)(?P<u2>" + _MEASURE_ANY + r")\s*(?=[)\],]|$)"                 # "Output GWh"
    r"|(?<=[^\W\d_]{2}\s)(?P<u3>" + _SPAN_ANY + r")\s*$")                               # "Queue time hours", where two words stand before it: "Working days" are days
_MULTIPLE = re.compile(r"(?i)(?<![\w/])(?:EV|P|price|(?:net )?debt)\s?/\s?(?:E|B|S|EBITDA?|EBIT|sales|revenue|earnings|book)(?![\w/])|(?<=\w\s)multiples?\s*$|^\s*multiples\s*$|(?<!\w)KGV(?!\w)")
_ODD_SCALE = re.compile(r"(?:^|[(,]|\s)([^\W\d_]{2,5})\.\s?(?:" + _CUR_ANY + ")")          # "hilj. EUR": an amount of something this reader does not know
_KIND_CACHE = {}


@dataclass(slots=True)
class _Heading:
    """What the words over or beside a figure say: its unit, its period, and which figure it is."""
    text: str
    words: frozenset
    unit: str = ""
    cur: str = ""
    scale: float = 0.0
    period: str = ""
    only: str = ""              # p: nothing but a period, u: nothing but a unit


def _heading(text):
    text = " ".join(_plain(str(text)[:1000]).split()) if text else ""          # what is longer is no heading
    got = _KIND_CACHE.get(text)
    if got is None and "_" in text:                               # revenue_eur_m, as a database names its columns
        got = _heading(" ".join(w.upper() if w.upper() in _CUR_CODES.split("|") else w for w in text.replace("_", " ").split()))
    if got is None:
        s = _AXIS_SAID.sub(lambda m: " " * len(m[0]), _level(text))
        periods = _periods_in(s)
        s = _blank(s, [p[:2] for p in periods])
        unit, cur, scale, spans = "", "", 0.0, []
        for m in _HEAD_UNIT.finditer(s):
            c, sc, u = m["c"] or m["c2"], m["s"] or m["s2"] or m["s3"] or m["k"], m["u"] or m["u2"] or m["u3"]
            if m["u3"] and len(_words_in(s[:m.start()])) < 2:
                continue
            if (m["u"] or m["u2"] or m["u3"]) and re.search(r"(?i)(?<!\w)(?:by|per|each|every|nach|pro|je|par|حسب)\s*$", s[:m.end()][:-len(m[0].lstrip()) or None]):
                continue                                         # "Customer metrics by year"
            if m["pct"] or u and re.fullmatch(_POINTS, u):
                if not (unit or cur or scale):
                    unit = "%" if m["pct"] else "pp"
            elif u and re.fullmatch(_SCALE_ANY, u):
                scale = scale or (_scale_of(u) if not unit else 0.0)
            elif u:
                unit = unit or ("x" if u in "xX" else _named(u, _SPANS) or _named(u, _MEASURES)) if not (cur or scale) else unit
            elif m["u4"] and not (unit or cur or scale):
                unit, scale = _named(m["u4"], _MEASURES), _scale_of(m["s3"])
            elif not unit:
                cur, scale = cur or _currency(c), scale or (1e3 if sc and "000" in sc or sc == "T" else _scale_of(sc, _currency(c)))
            spans.append(m.span())
        if not (unit or cur or scale) and (m := _MULTIPLE.search(s)):
            unit = "x"
        elif cur and not scale and (m := _ODD_SCALE.search(s)) and m[1].lower() not in ("incl", "excl", "approx", "ca", "est", "avg", "max", "min", "tot"):
            unit = "?" + m[1].lower()
        rest = _blank(s, spans)
        if not (unit or cur) and (m := _WEIGHED_IN.search(rest)) and not re.search(r"(?i)(?<!\w)(?:per|by|each|every|nach|pro|je|par|حسب)\s*$", rest[:m.start()]):
            unit = _named(m[0], _MEASURES)                       # "Tonnes 2025" and "Tonnes (000)" over a column, and "61.2 kt" in a sentence
            spans.append(m.span())
            rest = _blank(s, spans)
        if periods:                                              # "2025 (previous year)", "2025, last year in brackets": how the column is laid out, and no name
            rest = re.sub(r"(?i)\(\s*(?:vs\.?\s+)?(?:" + _EARLIER.pattern[4:] + r")\s*\)|[,;]\s*(?:" + _EARLIER.pattern[4:] + r"|(?:19|20)\d\d)?\s*in (?:brackets|parentheses|klammern)(?!\w)", lambda m: " " * len(m[0]), rest)
        words = _words_in(rest) | {p[3] for p in periods if p[3]}
        if _WORD_IN.search(rest):
            periods = _closing(_level(text), periods)
        band = _BAND.fullmatch(_level(text).strip())
        if band and _band_of(band):
            words, unit, cur, scale, spans, rest = frozenset((_band_of(band),)), "", "", 0.0, [], "band"
        only = "" if _WORD_IN.search(re.sub(r"(?i)\b(?:in|en|as|at)\b", " ", rest)) else "p" if periods and not spans else "u" if spans and not periods else "p" if periods else ""
        got = _Heading(text, words, unit, cur, scale, _one_period(*(p[2] for p in periods)) if len({p[2] for p in periods}) < 3 else "", only)
        if len(_KIND_CACHE) > 50_000:
            _KIND_CACHE.clear()
        _KIND_CACHE[text] = got
    return got


_WEIGHED_IN = re.compile(r"(?i)(?<!\w)(?:kilotonnes?|tonnes|tonnen|kilos|litres|liters|hectares|barrels)(?!\w)")
_PEOPLE = frozenset(map(_stem, "staff headcount employees fte ftes shops stores count qty quantity days موظفين موظفون موظف عدد effectif salariés magasins mitarbeiter".split()))


def _priced(raw, step, unit, cur, scale, heads, loose, label):
    """(value, step, unit, cur) of a number: its own unit first, then that of its row and column (heads), then that of the table (loose)."""
    for near, h in [(True, h) for h in heads] + [(False, h) for h in loose]:
        if not near and unit and h.unit == unit and h.scale and not scale:
            scale = h.scale                                      # the column says "Tonnes", and the title "thousand tonnes"
            break
        if unit or not (h.unit or h.cur or h.scale):
            continue
        if not near and (h.cur or h.scale) and not (cur or scale) and _PEOPLE & _words_in(_BAND.sub(" ", _level(label))) and not _MONEY_WORD.search(label):
            break                                                # "Staff 1,200" in a table in EUR m is people
        if not near and h.cur and scale and not cur and not (_MONEY_WORD.search(label) or _MONEY_SAID.search(_level(label))):
            break                                                # "Visits 2025 (thousand)" on a sheet in CHF k
        if h.unit and not cur and not scale:
            unit, scale = h.unit, h.scale                         # "thousand tonnes"
        elif not h.unit and (not cur or not h.cur or _curs_agree(cur, h.cur)):
            cur, scale = cur if cur and cur not in _CUR_BARE else h.cur or cur, scale or h.scale
        if unit and (scale or unit not in _MEASURES) or cur and scale:
            break
    by = scale or 1.0
    return round(raw * by, 9), step * by, unit, cur


# ---- a sentence: which words belong to which amount
_ONE_IN = re.compile(r"(?i)\b(?:one|\d)\s(?:in|out of)\s(?:every\s)?\d+(?![\d.,%])")
_NAMES_ONLY = [p for p in _NON_AMOUNTS if "hour|minute" not in p.pattern] + [
    re.compile(r"\(?\d{3}\)?[ .-]\d{3}[.-]\d{4}(?!\d)"), re.compile(r"(?<!\w)24/7(?!\w)"), _ONE_IN, re.compile(r"(?i)\b(?:top|basel|vision|covid|web|industry|tier|grade|size|model|type|level|rank(?:ed)?)[\s-]\d+(?![\d.,%]|\s?%)"),
    re.compile(r"(?:https?://|www\.)\S+|[^\s@]+@[^\s@]+\.\w+")]
_FRAMEWORK = re.compile(r"(?i)(?:options?|steps?|phases?|reasons?|priorit|scenarios?|ways?|questions?|levers?|workstreams?|pages?|slides?|things?|parts?|areas?|themes?|goals?|pillars?|points?|cases?|"
                        r"topics?|actions?|decisions?|stages?|findings?|messages?|risks?|initiatives?|moves?|blocks?|choices?)")
_TIME_FRAME = re.compile(r"(?i)(?:\b(?:in|over|within|next|last|past|for|after|every|each|during|first|the|coming|previous|under|dans|pendant|sur|in den|خلال|بعد|كل)\s*)$")
# "Runs for 25 years" says how long, as "lasts 25 years" does. "Sales are flat for 3 years" only says when
_TERM = re.compile(r"(?i)(?<!\w)(?:runs?|ran|running|lasts?|lasted|in business|in service|in operation|valid|fixed|locked|leased?|rented|let|signed|granted|guaranteed?|warrant\w*|insured|licen[cs]ed|contract(?:ed)?|agreement|lease|concession|patent|loan|"
                   r"bond|term|open|operat\w+|exist\w*|serv(?:es|ed|ing)|works?|worked|employed|läuft|gilt|besteht|dure|valable|court|يمتد|يسري|مدة)(?!\w)[^.;]*?(?<!\w)(?:for|seit|pendant|pour|für|sur|auf|لمدة)\s*$")
_AGE = re.compile(r"(?i)(?<!\w)(?:(?:aged?|ages)\s+(?:(?:over|under|above|below)\s+)?|(?:people|persons?|men|women|residents?|volunteers?|patients?|members?|citizens?|voters?|drivers?|population|adults?|children|staff|employees|customers?|visitors?|"
                  r"are|is|were|those|anyone|everyone)\s+(?:aged?\s+)?(?:over|under|above|below|older than|younger than)\s+)[1-9]\d(?=\s*(?:s|\+|years? old|and (?:over|older|above|under|younger))?\s*(?:$|[.,;:)?!%]?\s*$|[.,;:)]\s|(?:who|that|live|need|are|is|have|and|or|in|of|by)\s))")
_VERB = re.compile(r"(?i)(?<!\w)(?:is|are|was|were|be|been|being|has|have|had|will|would|can|could|may|might|must|should|do|does|did|grew|grows?|rose|rises?|fell|falls?|reach\w*|stood|stands?|came|comes?|took|takes?|"
                   r"adds?|added|made|makes?|needs?|needed|wants?|runs?|ran|gives?|gave|gets?|got|went|goes|kept|keeps?|lost|los\w+|won|wins?|costs? (?:us|about|around)|say|says|said|earns?|earned|increased?|decreased?|"
                   r"declined?|dropped|improved?|paid|pays?|spent|spends?|sold|sells?|bought|buys?|opened|closed|shows?|showed|est|sont|était|a atteint|hat|haben|hatten?|ont|ist|sind|war|waren|wird|stieg|كان|كانت|بلغ|بلغت|ارتفع|انخفض)(?!\w)")
_MONTHS_OR_SPANS = "|".join(_SPANS.values()) + "|" + "|".join(sorted(_MONTH_NO, key=len, reverse=True))
_AGAINST = (r"(?:(?:up |down )?(?:against|versus|vs\.?|compared (?:with|to)|than|from|gegen|contre|مقابل)\s(?=[^\d,.;]{0,14}\d)"
            r"|(?:after|following|nach|après|بعد)\s(?!\D{0,14}(?:19|20)\d\d(?!\d|[.,]\d))(?=[^\d,.;]{0,14}\d[\d.,]*(?![\d.,])(?!\s?(?:" + _MONTHS_OR_SPANS + r")(?!\w))))")
_TURN = r"(?:but|because|although|while|whereas|mais|parce que|tandis que|aber|weil|obwohl|während|لأن|بينما|لكن)\s"
_CUT = re.compile(r"(?i)(?:,\s|;|،)\s*(?:(?P<then>" + _AGAINST + r")|(?P<turn>" + _TURN + r"))?|\s(?P<turns>" + _TURN + r")|\sas\s|\s[–—-]\s|\s(?P<weak>and|with|et|und)\s|\s(?P<against>" + _AGAINST + ")")
_SENTENCE = re.compile(r"(?<=[.!?؟؛;])\s+(?=\S)|[\n\v\r]+")
_SHORTENED = re.compile(r"(?i)(?:\b(?:approx|ca|c|vs|incl|excl|no|nos|e\.g|i\.e|est|avg|mio|mrd|rs|cr|inc|ltd|st|dr|mr|fig|[a-z]))\.$")
_LINKS_TO = re.compile(r"(?i)[\s,(]*(?:(?:in|for|by|at|during|through|of|as of|until|the end of|end of|year|en|im|jahre?|ende|à fin|fin|l'année|für|في|عام|سنة|نهاية|بحلول)\s*)*[\s(]*")


_PART_OF = re.compile(r"(?i)\s+(?:out\s+of|of|von|sur|من)\s+(?:(?:the|its|our|their|all|a total of|den|der|insgesamt)\s+)*(?=(?:" + _CUR_ANY + r"\s?)?\d)|\s?/\s?(?=(?:" + _CUR_ANY + r"\s?)\d)")
_NAMED_NO = re.compile(r"(?i)(?<!\w)(phase|step|option|site|store|shop|unit|tier|team|lot|zone|region|building|floor|room|route|branch|class|series|round|case|scenario|gate|line|plant|hall|block|tower|terminal|depot)\s(\d{1,3})(?![\w%]|[.,-]\d|\s?%)")
_BAND = re.compile(r"(?i)(?P<way>over|more than|older than|above|under|less than|younger than|below|up to|[><≥≤]=?|über|unter|bis|plus de|moins de|أكثر من|أقل من)?\s?(?<![\w.,])(?P<a>\d{1,3})(?:\s?[-–]\s?(?P<b>\d{1,3})(?![\w.,])|\s?(?P<plus>\+))?"
                   r"(?:\s(?P<span>" + _SPAN_ANY + r"))?(?:\s(?:old|overdue|late|past due))?")
_BAND_SAID = re.compile(_BAND.pattern[4:] + r"(?=\s(?:buckets?|bands?|groups?|brackets?|class(?:es)?|cohorts?|year[\s-]olds?)(?!\w))", re.I)


def _band_of(m):
    """The word for a band of ages or days, however it is written: "60+" and "Over 60 days" are one name."""
    if not (m["b"] or m["plus"] or m["way"]):
        return ""
    if m["b"]:
        return f"{m['a']}-{m['b']}" if int(m["a"]) < int(m["b"]) else ""
    return m["a"] + ("-" if re.match(r"(?i)under|less|younger|below|up|[<≤]|unter|bis|moins|أقل", m["way"] or "") else "+")


def _counts(a, s, clause_start):
    """Whether a reader takes this amount in a text for a figure. A bare number is one before or after a word in small letters
    (45 shops, want 60), not in a name (Airbus 320) nor in the way a page is built (3 options)."""
    if a.unit in _SPANS:
        if s[a.start:a.end].count("-") and not a.linked or a.raw < 2 and a.raw == int(a.raw):
            return False                                         # a 10-year lease, in 1 year
        return a.linked or a.raw != int(a.raw) or not _TIME_FRAME.search(s[max(0, a.start - 40):a.start]) or bool(_TERM.search(s[clause_start:a.start]))
    if not a.bare or a.raw >= 2 and a.raw == int(a.raw) and _PART_OF.match(s, a.end):
        return True
    if (name := re.search(r"([^\W\d_]{3,})\s$", s[max(0, a.start - 30):a.start])) and 0 < a.raw < 100 and _FRAMEWORK.fullmatch(name[1]):
        return False                                             # phase 2 costs ..
    if re.search(r"\D", s[a.start:a.end].strip("-")):
        return True                                              # 1,200 or 8.9
    if 1900 <= a.raw <= 2100 or abs(a.raw) < 2 or len(s[a.start:a.end]) > 9:
        return False
    after, before = re.match(r"\s+([^\W\d_]{2,})", s[a.end:]), re.search(r"([^\W\d_]+)\s*$", s[max(clause_start, a.start - 60):a.start])
    if after and _stem(after[1]):
        return not _FRAMEWORK.match(after[1]) and not (before and before[1][:1].isupper() and _stem(before[1]))
    if re.search(r"[=:]\s*$", s[max(0, a.start - 5):a.start]):
        return True
    return a.raw >= 10 and bool(before) and not before[1][:1].isupper() and not re.match(r"\s*(?:-|/|:\d)", s[a.end:])


_ENDS_A_YEAR = re.compile(r"(?i)(?:31[./]12[./]|12/31/|31(?:st)?\s(?:dec\w*|dez\w*|déc\w*|ديسمبر)\.?\s|dec\w*\.?\s31,?\s)(?P<a>(?:19|20)\d\d)|(?P<b>(?:19|20)\d\d)-12-31(?:[ T]00:00.*)?")
_TWO_IN_ONE = re.compile(r"[^/|]*\d[^/|]*\s[/|]\s[^/|]*\d[^/|]*")


def _prose(text, comma=0, heads=(), lead=(), near=()):
    """[_Seen] of a text. heads: headings over it, which only explain. lead: the line a list hangs on ("Gross margin by brand:"),
    near: the row and column of a cell; the words of both belong to the figures."""
    out, whole = [], _plain(str(text)) if "**" in str(text) else str(text)
    if not re.search(r"\d", whole.translate(_LEVEL)):
        return out
    s, at = _level(whole).replace("\r", "\n"), 0
    over = frozenset().union(*(h.words for h in (*heads, *lead)))
    spans = []
    for m in _SENTENCE.finditer(s):
        if m.group().strip(" ") or not _SHORTENED.search(s[max(at, m.start() - 12):m.start()]):
            spans.append((at, m.start()))
            at = m.end()
    pieces = []
    for a, b in [*spans, (at, len(s))]:
        while b - a > 800:                                      # a file without full stops: no sentence is as long as this
            cut = max(s.rfind(", ", a, a + 800), s.rfind("; ", a, a + 800)) + 1 or s.rfind(" ", a, a + 800) + 1 or a + 800
            pieces.append((a, cut))
            a = cut
        pieces.append((a, b))
    for a, b in pieces:
        a += len(re.match(r"\s*(?:(?:[-*•–]|\(?\d{1,2}[.)])\s+)?", s[a:b])[0])
        if re.search(r"\d", s[a:b]):
            got = _sentence(whole[a:b], s[a:b], comma, heads, lead, near, over)
            if out and len(got) == 1 and s[max(0, a - 20):a].rstrip().endswith(";") and got[0].period and not got[0].words - _FILL and got[0].unit == out[-1].unit and _curs_agree(got[0].cur, out[-1].cur):
                got[0].words, got[0].more = out[-1].words - _MOVES or out[-1].words, got[0].more | out[-1].more          # "2025 revenue: EUR 247.7m; 2024: EUR 231.0m"
            if out and got and _IT_IS.match(s[a:b]) and got[0].words <= over | _FILL and got[0].unit == out[-1].unit and _curs_agree(got[0].cur, out[-1].cur):          # "leverage below 3.0x; we stand at 2.4x"
                got[0].words = _of_what(out[-1]) or got[0].words
            out += got
    return out


_IT_IS = re.compile(r"(?i)\s*(?:(?:but|and|today|now|currently|so far|aber|mais)\s+)*(?:we|it|they|this|that|es|sie|wir|heute|elle|il|nous|on)\s+(?:now |today |currently )?(?:is|are|was|were|stands?|stood|ha(?:s|ve)|sits?|runs?|comes?|ist|sind|liegt|liegen|stehen|est|sommes|sont|atteint)(?!\w)")
_LIMIT_WORDS = frozenset(map(_stem, "ask asks asked require requires required allow allows allowed demand demands want wants may must shall should can cannot not never pass exceed fall rise stay remain below above under over least most limit limits minimum maximum cap "
                                    "ceiling floor covenant threshold target goal needs need have has keep kept set sets at muss darf nicht unter über grenze doit limite plafond seuil".split()))


def _of_what(seen):
    """What a limit is for: "the bank asks for a leverage below 3.0x" is about the leverage."""
    before = _level(seen.label).partition(_level(seen.shown))[0]
    asked = re.split(r"(?i)(?<!\w)(?:asks? (?:for|that)|requires?|demands?|allows?|wants?|limits?|sets?|caps?|expects?|verlangt|exige|limit on|limit for|for|on)(?!\w)", before)
    times = _words_in((re.match(r"\s*([^\W\d_]+)", _level(seen.label).partition(_level(seen.shown))[2]) or [""])[0]) & seen.words if seen.unit == "x" else frozenset()          # "3.5x EBITDA"
    return next((w for part in reversed(asked) if (w := (_words_in(part) & (seen.words | seen.more)) - _LIMIT_WORDS)), seen.words - _LIMIT_WORDS) | times


_STARTS = re.compile(r"(?i)\s*(?:then\s+|also\s+)?(?:" + _VERB.pattern.partition("(?<!\\w)")[2] + r"|[a-z]{3,}ed(?!\w))")
_UNTIL = re.compile(r"(?i)\b(?:by|until|till|bis|d'ici)\s*$|بحلول\s*$")
_LEADS_TO_TIME = r"(?:(?:in|en|im|at|for|the|its|their|our|fin|end of|start of|beginning of|levels? of|level in|في|عام|سنة)\s+)*$"
_AT_TIME = re.compile(r"(?i)(?:^|[\s,(:])(?:in|for|during|by|of|as of|at|until|till|through|from|to|end of|year|fy|im|in der|für|jahre?|ende|bis|en|fin|pour|exercice|au cours de|في|عام|سنة|لعام|بحلول|نهاية)\s*(?:the |fiscal |financial |full |calendar |jahre? |l'année |l'exercice |year |عام |سنة )*$")
_BASE_TIME = re.compile(r"(?i)(?<!\w)(?:than|versus|vs\.?|against|compared (?:with|to)|gegenüber|als|qu'|que|par rapport à|مقارنة ب|مقابل)\s*" + _LEADS_TO_TIME)
_SINCE_TIME = re.compile(r"(?i)(?<!\w)(?:since|on|after|following|past|beyond|ahead of|below|above|under|over|seit|nach|unter|über|depuis|après|منذ|بعد)\s*" + _LEADS_TO_TIME)
_BELONGS = re.compile(r"(?i)\s*(?:of|des?|du|der|von|من)\s")
_MOVED = re.compile(r"(?i)(?<!\w)(?:grew|grows?|rose|risen|rises?|rising|increase[ds]?|gain(?:s|ed)|widen(?:s|ed)?|narrow(?:s|ed)|shr[aiu]nks?|fell|fall(?:s|en|ing)?|decline[ds]?|decrease[ds]?|drop(?:s|ped)?|improve[ds]?|climb(?:s|ed)?|moves?|moved|goes|went|came|ترتفع|يرتفع|تنخفض|ينخفض|stieg|gestiegen|sank|gesunken|augmenté|progressé|baissé|reculé|passé|ارتفع\w*|انخفض\w*|تراجع\w*|زاد\w*)(?!\w)")
_FROM = re.compile(r"(?i)(?<!\w)(?:from|von|de|من)\s*$")
_AND_TO = re.compile(r"(?i)\s*(?:auf|à|إلى|الى|naar|na|do)\s*")          # "von 63,8 % auf 70,1 %" always tells of two times
_MEAN_OR_SUM = re.compile(r"(?i)(?<!\w)(?:averag\w*|mean|add(?:s|ed|ing)? up|in all|altogether|total(?:s|led|ed)?|cumulat\w*|durchschnitt\w*|moyenne|insgesamt|متوسط|مجموع)(?!\w)")
# what stands in brackets behind an amount is mostly the year before: "EUR 247.7m (2024: EUR 231.0m)", "247.7 (231.0)" under "2025 (2024)"
_EARLIER = re.compile(r"(?i)(?<!\w)(?:(?:the |in the )?(?:previous|prior|last|preceding) (?:financial |fiscal )?(?:year|period|quarter|month)(?:'s)?(?: figures?| values?)?|(?:the |a |one )?year (?:before|earlier|ago)|p\.?y\.?|l\.?y\.?|(?:im |des )?vorjahr\w*|v\.?j\.?|n-1|"
                      r"l'année précédente|année précédente|exercice précédent|l'an dernier|un an (?:plus tôt|avant)|a[nñ]o anterior|anno precedente)(?!\w)|(?:السنة|العام) (?:السابقة?|الماضية?)|قبل (?:عام|سنة)")
_YEAR_BEFORE = re.compile(r"(?i)^\s*(?:(?:a|one|the) year (?:earlier|before|ago)|(?:in the |the )?(?:previous|prior|last) year|un an plus tôt|l'année précédente|im vorjahr|قبل عام|العام السابق)")
_OR_SO = re.compile(r"(?i)\s*(?:or|i\.e\.|that is|equal to|equivalent to|oder|soit|أي)(?!\w)")
_LEVEL_AT = re.compile(r"(?i)(?<!\w)(?:up|down|back) (?:to|at|from)\s*$")
_KEEPS = re.compile(r"(?i)(?<!\w)(?:keeps?|kept|earns?|earned|behält|garde)(?!\w)")
_KEPT = frozenset(map(_stem, "keep keeps kept earn earns earned sale sales revenue turnover income umsatz ventes garde behält".split()))
_OF_SALES = re.compile(r"(?i)\s*(?:of|on|vom|de|von)\s+(?:its|their|our|the|every|all|ses|seines|ihres)?\s*(?:sales|revenue|turnover|umsatz\w*|ventes)(?!\w)")
_MONTHS_READ = frozenset(filter(None, map(_stem, _MONTH_NO)))
_INCLUDING = frozenset(map(_stem, "including included includes include incl".split()))
_HAS_TO_MOVE = re.compile(r"(?i)(?<!\w)(?:(?:has|have|had|needs?|ought) to|must|should|muss|müssen|soll|sollen|doit|doivent) (?:[^\W\d_]+ ){1,2}(?:from|von|de)(?!\w)")          # "has to rise from 88% to 94%"
_AIM = re.compile(r"(?i)\bto (?:reach|hit|get to)\b|(?<!\w)(?:has|have|had|needs?|ought|is|are) to (?:[a-z]+ ){1,2}(?:to|below|above|under|over)(?!\w)|(?<!\w)(?:must|should|muss|müssen|soll|sollen|doit|doivent) (?:[^\W\d_]+ ){1,2}(?:to|below|above|under|over|auf|à|sous|unter|über)(?!\w)")
_BY_HOW_MUCH = re.compile(r"(?i)(?<!\w)(?:by|um|de|d'|d'environ|بمقدار|بنحو|بـ)\s*(?:about |around |nearly |some |rund |etwa |environ )?(?:" + _CUR_ANY + r"\s?)?$")
_UP_BY = re.compile(r"(?i)\s*(?:up|down|more|less|higher|lower|mehr|weniger|de plus|de moins|أكثر|أقل)(?!\w)")
_UP_TO = re.compile(r"(?i)(?<!\w)(?:up to|until|till|through|to|by|to the end of|bis|bis ende|jusqu'(?:à|en|au)|jusqu'à fin|à fin|fin|حتى|لغاية|حتى نهاية)\s*(?:the\s+)?(?:end\s+of\s+|fin\s+|ende\s+)?$")


def _a_year_before(period):
    m = re.fullmatch(r"(\d{4})((?: [QH]\d|-\d\d)?)", period)
    return f"{int(m[1]) - 1}{m[2]}" if m else ""


def _both_times(h):
    """The second time a heading names: 2024 of "2025 (2024)", "2025 / 2024" and "2025 (previous year)"; "" when it names one, None when its
    brackets say something else, as in "EUR m (USD m)"."""
    text = _level(h.text)
    times = list(dict.fromkeys(m for a, b, *_ in _periods_in(text) for m in re.findall(_YEAR, text[a:b])))
    if len(times) == 2:
        return times[1]
    if times and _EARLIER.search(text):
        return _a_year_before(h.period)
    return None if re.search(r"\([^()]*[^\W\d_][^()]*\)", _blank(text, [p[:2] for p in _periods_in(text)])) else ""


def _beside_it(x, p, s, hole, bare, periods, near):
    """An amount alone in brackets behind the amount p: ("2024", "") when it is that of the year before for sure, ("2024" or "", "aside")
    when only its place says so, or None for anything else in the brackets."""
    rest = _EARLIER.sub(" ", bare[hole[0] + 1:hole[1] - 1])
    if re.search(r"\w", re.sub(r"(?i)(?<!\w)(?:in|vs\.?|versus|against|from|after|up|down|im|en|gegen|nach|contre|FY)(?!\w)", " ", rest)) or re.search(r"[^\W\d_]", re.sub(r"(?i)(?<!\w)(?:in|im|en|for|the|year|FY|jahre?|of|at|end|في|عام)(?!\w)", " ", bare[p.end:hole[0]])):
        return None
    if x.unit and x.unit != p.unit or x.cur and not _curs_agree(x.cur, p.cur) or p.raw and not 0.2 <= abs((x.raw * (x.scale or p.scale or 1)) / (p.raw * (p.scale or 1))) <= 5:
        return None                                              # "EUR 316.7m (1.08)" is a rate, "USD 342m (EUR 317m)" the same in other money
    told = next((q[2] for q in periods if hole[0] < q[0] < hole[1]), "")
    if told:
        return told, ""
    if _EARLIER.search(s[hole[0]:hole[1]]):
        return None, ""                                          # that of the year before, whatever year that is
    over = [t for h in near if h.text and re.search(r"\d|\(", h.text) and (t := _both_times(h)) != ""]
    return (over[0], "") if over and over[0] else (None, "aside") if not over else ("", "aside")


_THERE_TOO = re.compile(r"\s+(?:in|at|on|en|au|aux|à|im|bei|auf|في)\s+(?:(?:the|der|dem|la|le|les)\s+)?[A-ZÀ-Þء-ي][\w'’-]*(?:\s+[\w'’-]+){0,3}\s*[.;]?\s*")          # "38 shops in Spain and 21 in France"


def _sentence(whole, s, comma, heads, lead, near, over):
    periods, masked = _closing(s, _periods_in(s)), s
    masked = _blank(s, [p[:2] for p in periods])
    named = [(m.start(), w) for m in _BAND_SAID.finditer(masked) if (w := _band_of(m))]          # names with a number in them: (where, the word)
    masked = _BAND_SAID.sub(lambda m: " " * len(m[0]) if _band_of(m) else m[0], masked)
    for m in _NAMED_NO.finditer(masked):
        named += [(m.start(), _stem(m[1])), (m.start(), m[2])]
    for pat in (*_NAMES_ONLY, _AGE):
        masked = pat.sub(lambda m: " " * len(m[0]), masked)
    found, end = _amounts_in(masked, comma), len(s)
    if len(found) > 60:
        return []                                                # numbers one after the other and no words: a dump, not a sentence
    head = re.match(r"([^:]{2,70}):\s+(?=\S)", s)
    if head and any(x.start < head.end() for x in found):
        head = None
    body = head.end() if head else 0
    # what stands in brackets with an amount in it is a clause of its own
    holes = [m.span() for m in re.finditer(r"\([^()]*\)", masked) if m.start() >= body and any(m.start() < x.start < m.end() for x in found)]

    def inside(x):
        return next((h for h in holes if h[0] < x < h[1]), None)
    clauses = []                                                 # [(start, end, against, hole, joined by "and" or "with")]
    for lo, hi, hole in [(body, end, None), *((p + 1, q - 1, (p, q)) for p, q in holes)]:
        inner = [x for x in found if lo <= x.start < hi and inside(x.start) == hole]
        at, against, weak = lo, False, False
        for m in _CUT.finditer(masked, lo, hi):
            if m.start() < at or inside(m.start()) != hole:
                continue
            joins = any(x.linked and p.end <= m.start() + 1 and m.end() - 1 <= x.start for p, x in zip(inner, inner[1:]))
            if not joins and (m["turn"] or m["turns"] or any(at <= x.start < m.start() for x in inner)):
                clauses.append((at, m.start(), against, hole, weak))
                at, against, weak = m.end(), bool(m["against"] or m["then"]), bool(m["weak"])
        clauses.append((at, hi, against, hole, weak))
    clauses.sort(key=lambda c: c[:2])
    said = _heading(whole[:head.end(1)]) if head else None
    mine_of = [[x for x in found if lo <= x.start < hi and inside(x.start) == hole] for lo, hi, _, hole, _ in clauses]
    listed = bool(said) and len({p[2] for p in periods if p[0] >= body}) > 1 and len(found) > 3
    counted = []
    for c, mine in zip(clauses, mine_of):                        # "45 shops today and 60 by 2028": the 60 are shops too
        goes_on = any(counted) and len(mine) == 1 and mine[0].bare and mine[0].raw >= 10 and (re.fullmatch(r"(?i)\s*(?:by|in|until|from|at)?\s*[.;]?\s*", masked[mine[0].end:c[1]])
                                                                                                                 or not 1900 <= mine[0].raw <= 2100 and _THERE_TOO.fullmatch(masked[mine[0].end:c[1]]))
        alone = near and len(found) == 1 and found[0].bare and 10 <= found[0].raw and not 1900 <= found[0].raw <= 2100 and not re.search(r"\w", _blank(masked, [(found[0].start, found[0].end)]))
        counted.append([x for x in mine if _counts(x, masked, c[0]) or alone or listed and x.bare or goes_on and not masked[c[0]:x.start].strip()])
    if not any(counted):
        return []
    for x in found:                                              # "store 3 sold ..", "line 2 made ..": the number is part of the name
        if x.bare and 0 < x.raw < 1000 and x.raw == int(x.raw) and not any(x is y for kept in counted for y in kept):
            before = re.search(r"([^\W\d_]{3,})\s$", masked[max(0, x.start - 30):x.start])
            if before and _stem(before[1]) and not _VERB.fullmatch(before[1]):
                named.append((x.start, str(int(x.raw))))
    kinds, bare = {p[2]: p[3] for p in periods}, _blank(masked, [(x.start, x.end) for x in found])

    def words(lo, hi, hole):
        text = bare[lo:hi] if hole else _blank(bare, holes)[lo:hi]
        return _words_in(re.sub(r"[~≈<>≥≤]", " ", text)) | {w for at, w in named if lo <= at < hi}
    is_list = bool(head or lead) and all(not _VERB.search(bare[lo:hi]) and len(words(lo, hi, hole)) <= 6 for (lo, hi, _, hole, _), kept in zip(clauses, counted) if kept)
    before = frozenset(w for h in (*lead, *([said] if said else [])) for w in h.words) if is_list else frozenset()
    more = (over | (said.words if said else frozenset())) - before
    beside = frozenset(w for h in near for w in h.words)
    around = [*near, *lead, *([said] if said else []), *heads]
    whole_of, parts = frozenset(), False                         # "the budget is EUR 52.6m, including 21.3m for glass and 7.8m for heating"
    does = False
    out, last, first, subject, counts, seen_of = [], frozenset(), frozenset(), frozenset(), False, []          # seen_of: the amount of each in out
    for i, ((lo, hi, against, hole, weak), mine, kept) in enumerate(zip(clauses, mine_of, counted)):
        every = words(lo, hi, hole)
        if not kept:
            if out and not mine and (weak or _LIMITING.match(bare[lo:hi].strip())):       # "grew 9%, excluding returns" is another figure than "grew 9%"
                out[-1].words, last = out[-1].words | every, last | every
            continue
        starts = _STARTS.match(bare[lo:hi]) or subject and does and re.match(r"(?i)\s*(?:and\s+|then\s+)*(?:costs?|kostet|coûte)\s*$", bare[lo:kept[0].start])
        if starts and any(lo <= at < lo + starts.end() for at, _ in named):
            starts = None                                        # "Phase 1 takes 4 months": its name has a number in it
        if out and _OF_WHICH.match(bare[lo:hi].lstrip(" ,;(")):
            parts, whole_of = True, frozenset(out[-1].words) if not parts else whole_of
        elif _VERB.search(bare[lo:hi]):
            parts = False
        if parts:
            every = every - _INCLUDING
        if starts and subject:                         # "two peers took 4 years and invested $40M": who did it stands before
            every = every | subject
        elif against:                                            # "EUR 1.4m in the north against 0.9m in the south"
            every = every | {w for w in first or (frozenset() if before else last) if w not in _MONTHS_READ or not every & _MONTHS_READ}
        elif _OR_SO.match(bare, lo, hi):                         # "transport costs were EUR 3.9m, or 8% of revenue"
            every = every | (first or last)
        elif not every and hole:                                 # "France (27%) and Italy (12%)"
            before_it = re.split(r"[(),;]|\s(?:and|et|und)\s", bare[body:hole[0]])[-1]
            every = _words_in(before_it) or last
        elif not every:
            every = last
        verb = _VERB.search(bare, lo, hi)
        first = words(lo, min(x.start for x in mine), hole)      # what the clause is about, for each of its amounts
        does = bool(verb and verb.start() < kept[0].start and not re.match(r"(?i)(?:is|are|was|were|ist|sind|war|est|sont)(?!\w)", verb[0]) or starts)          # "takes 4 months and costs EUR 310,000", and not "revenue is EUR 5m and costs EUR 3m"
        if not starts:
            subject = words(lo, min(verb.start(), kept[0].start) if verb else kept[0].start, hole) or every
        else:
            first = first | subject
        same = len({(x.unit, bool(x.cur or x.scale)) for x in mine}) < 2
        moved = {z.start: end for p, q in zip(mine, mine[1:]) if _FROM.search(_ABOUT.sub("", s[max(lo, p.start - 40):p.start])) and (q.linked and s[p.end:q.start].strip().isalpha() and _MOVED.search(s[lo:p.start])
                                                                                                                                         or (p.unit, p.cur) == (q.unit, q.cur) and _AND_TO.fullmatch(_ABOUT.sub("", s[p.end:q.start])))
                 for z, end in ((p, "was"), (q, "now"))}         # "rose from 36 to 41": two figures at two times, no range
        apart = [z.start for p, q in zip(mine, mine[1:]) if q.linked and _BY_HOW_MUCH.search(s[max(lo, p.start - 24):p.start]) and (_MOVED.search(s[lo:p.start]) or last & _MOVES or out and out[-1].words & _MOVES) for z in (p, q)]          # "rose by 16.7 to 247.7"
        base = {p[2] for p in periods if _BASE_TIME.search(s[max(0, p[0] - 40):p[0]])}          # "USD 768, 9% less than in 2024": the 768 is not of 2024
        # "EUR 66.5m, 9% above 2024" and "the highest since 2019": a level is not of that year. For a rate, a change, a sum or a mean the year is one end of it.
        ends_there = {p[2] for p in periods if not _ends_of(p[2]) and _SINCE_TIME.search(s[max(0, p[0] - 40):p[0]])}
        # "fell to 3.8%, below its 2023 level", "topping the 2023 peak": a year that comes after the figure, with no "in" before it, is not when the figure was
        loose = {p[2] for p in periods if not _ends_of(p[2]) and any(y.end <= p[0] for y in mine) and not _AT_TIME.search(s[max(0, p[0] - 40):p[0]]) and re.search(r"[^\W\d_]", s[max(y.end for y in mine if y.end <= p[0]):p[0]])
                 or not _ends_of(p[2]) and any(y.end <= p[0] for y in mine) and re.search(r"(?i)[^\W\d_]{3,}\s+(?:in|of|im|von|de|en|du|في|من)\s*(?:the |jahre? )?$", s[max(0, p[0] - 40):p[0]]) and "," in s[max(y.end for y in mine if y.end <= p[0]):p[0]]}
        here = {p[2] for p in periods if lo <= p[0] < hi and inside(p[0]) == hole} - base
        others = {p[2] for (a, b, vs, h, _), some in zip(clauses, mine_of) if vs and h == hole and a != lo and some for p in periods if a <= p[0] < b}          # "EUR 61, against EUR 68 in 2024"
        for x in kept:
            own = every
            if not same:                                         # "$40M each to reach 30% of sales": what stands around each of them
                k = mine.index(x)
                ahead = words(mine[k - 1].end, x.start, hole) if k and not _BELONGS.match(bare, mine[k - 1].end) else frozenset()
                behind = words(x.end, mine[k + 1].start if k + 1 < len(mine) else hi, hole) if k + 1 == len(mine) or _BELONGS.match(bare, x.end) else frozenset()
                own = first | ahead | behind or every
            if same and len(mine) > 1:                           # "debt of EUR 84m less cash of EUR 19m": each has its own name before it
                k = mine.index(x)
                ahead = re.search(r"(?i)([^\W\d_][\w' -]*?)\s(?:of|von|de)\s*$", _ABOUT.sub("", bare[mine[k - 1].end if k else lo:x.start]))
                own = _words_in(re.split(r"(?i)\b(?:the|less|plus|minus|and|under|over|with|for|to|leaves?|leaving)\b", ahead[1])[-1]) or own if ahead else own
            level = re.search(r"(?i)(?<!\w)(?:to|from|at|auf|von|bei|à|إلى|الى|من)\s*$", _ABOUT.sub("", s[max(lo, x.start - 60):x.start]))
            if (level or against) and _MOVED.search(s[:x.start]) or _LEVEL_AT.search(_ABOUT.sub("", s[max(lo, x.start - 40):x.start])):
                own = own - {"growth", "fall"}                   # "rose 17% to EUR 8.9m": the 17% is growth, the 8.9m is not
            counts = said and x.bare and not lead and (words(x.end, hi, hole) or counts and not words(lo, hi, hole))       # "Demand: 45 shops": the shops are counted, demand only stands over them
            own = own | (before - said.words if counts else before) | beside or (said.words if said else own)
            if _AIM.search(s[max(lo, max((y.end for y in mine if y.end <= x.start), default=lo)):x.start]) or moved.get(x.start) == "now" and _HAS_TO_MOVE.search(s[lo:x.start]):
                own = own | {"target"}
            after = next((p for p in periods if p[0] >= x.end and inside(p[0]) == hole and _LINKS_TO.fullmatch(s[x.end:p[0]])), None)
            ahead = next((p for p in reversed(periods) if p[1] <= x.start and re.fullmatch(r"[\s:,(]*", s[p[1]:x.start])), None)
            level_only = ends_there - base if not (_MOVED.search(s[lo:hi]) and not (level and x.unit not in ("%", "pp")) or _MEAN_OR_SUM.search(s[lo:hi]) or x.unit in ("%", "pp") and any(p[0] >= x.end and _SINCE_TIME.fullmatch(s[x.end:p[0]].strip() + " ") for p in periods)) else set()
            if loose and (x.unit not in ("%", "pp") or level or not any(p[0] >= x.end and re.fullmatch(r"\s*[^\W\d_]+\s+(?:(?:of|the|its|dem|der|das|le|la)\s+)?", s[x.end:p[0]]) for p in periods) and not own & _MOVES and not _MOVED.search(s[lo:x.start])) and not _MEAN_OR_SUM.search(s[lo:hi]) and not (_MOVED.search(s[lo:x.start]) and not level and not _LEVEL_AT.search(s[max(lo, x.start - 40):x.start])):
                level_only = level_only | loose
            of_it = here - level_only
            told = of_it or {p[2] for p in periods if not _UNTIL.search(s[max(0, p[0] - 20):p[0]]) and (hole or not inside(p[0]))} - base - others - level_only         # "45 shops today and 60 by 2028": the year is the second one's
            if after and ahead and "," in s[x.end:after[0]]:
                after = None                                     # "2025 12%, 2026 14%"
            period = after[2] if after else ahead[2] if ahead and len(told) > 1 else next(iter(told)) if len(told) == 1 else ""
            came_from = level and _MOVED.search(s[:x.start]) and _FROM.search(_ABOUT.sub("", s[max(lo, x.start - 40):x.start]))
            if after and after[2] in level_only:
                after, period = None, next(iter(told)) if len(told) == 1 else ""
            if period and not after and (came_from or against and period not in here):
                period = ""                                      # "EUR 8.9m in 2026, up from EUR 7.6m": the 7.6 is not of 2026
                if len(told) == 1 and _YEAR_BEFORE.search(s[x.end:hi]) and re.fullmatch(r"\d{4}", next(iter(told))):
                    period = str(int(next(iter(told))) - 1)
            elif not told:
                period = next((h.period for h in around if h.period), "")
            if kinds.get(period):
                own = own | {kinds[period]}
            change = next((w for w in (last, *([out[-1].words] if out else [])) if w & _MOVES), frozenset()) & _MOVES if i else frozenset()
            if change and not own & _MOVES and x.unit not in ("%", "pp") and not level and not against and not _VERB.search(bare[lo:hi]) and (
                    _BY_HOW_MUCH.search(s[max(lo, x.start - 24):x.start]) or _UP_BY.match(s, x.end) or (out[-1].unit, out[-1].cur) == (x.unit, x.cur) and out[-1].words & change):
                own = own | change                               # "Revenue grew by EUR 16.7m, EBITDA by EUR 3.4m": the verb holds for both
            till = [p for p in periods if (p is after or p is ahead or len(periods) == 1) and re.fullmatch(r"\d{4}(?:-\d\d| Q\d)", p[2]) and x.unit not in ("%", "pp", "x") and _UP_TO.search(s[max(0, p[0] - 24):p[0]]) and not _FROM_TO.search(s[max(0, p[0] - 60):p[1]])]
            if till:
                period = till[0][2]                              # "Sales up to June 2025": no sales of June
            if x.unit == "%" and _KEEPS.search(s[lo:x.start]) and _OF_SALES.match(s, x.end):
                own = (own - _KEPT) | {"margin"}                 # "Alps keeps 38% of its sales" is its margin
            held = found[found.index(x) - 1] if hole and len(mine) == 1 and found.index(x) and out else None
            aside = _beside_it(x, held, s, hole, bare, periods, near) if held is not None and held.start < hole[0] and any(held is y for y in seen_of) else None
            if not hole and out and seen_of and re.fullmatch(r"\s*/\s*", s[seen_of[-1].end:x.start]) and (then := next((t for h in around if (t := _both_times(h))), "")):
                held, aside = seen_of[-1], (then, "")            # "Revenue 2025/2024: EUR 247.7m / EUR 231.0m"
            if aside:                                            # its name, and its unit when it has none, are those of the amount before the brackets
                first_one = out[next(k for k, y in enumerate(seen_of) if y is held)]
                own, period = (first_one.words - _MOVES or first_one.words) | {kinds[p] for p in (aside[0],) if kinds.get(p)}, _a_year_before(first_one.period) if aside[0] is None else aside[0]
                seen_of.append(x)
                x = replace(x, unit=x.unit or held.unit, cur=x.cur or held.cur, scale=x.scale or held.scale)
            else:
                seen_of.append(x)
            value, step, unit, cur = _priced(x.raw, x.step, x.unit, x.cur, x.scale, near, heads if near else [said] if said and is_list and (said.scale or said.cur) else (), "")
            if parts:
                own = own - _INCLUDING - whole_of or own
            if x.bare and len(seen_of) > 1 and seen_of[-2].bare and _THERE_TOO.fullmatch(masked[x.end:hi]) and (what := re.match(r"\s+([^\W\d_]{2,})", masked[next(y for y in seen_of if y.bare).end:])):
                own = own | _words_in(what[1])                   # and the 21 in France are shops
            out.append(_Seen(own, (more | before | (whole_of if parts else frozenset())) - own, " ".join(whole[lo:hi].split())[:120], " ".join(whole[x.start:x.end].split()), value, x.raw, step, unit, cur, period,
                             i, len(out), " ".join(whole.split())[:200], aside[1] if aside else "" if x.start in moved and _HAS_TO_MOVE.search(s[lo:x.start]) else moved[x.start] if x.start in moved else "till" if till else "" if x.start in apart else "high" if x.linked else "low" if any(p is x and y.linked for p, y in zip(mine, mine[1:])) else
                             "of" if any(0 <= x.start - p.end < 40 and (m := _PART_OF.search(masked, p.end)) and m.end() == x.start and p.unit == x.unit not in ("%", "x") and _curs_agree(p.cur, x.cur)
                                         and len(masked[p.end:m.start()].split()) < 3 for p in found) else ""))
        last = every
    return out


# ---- a table, on a slide or in a file: the figures under their headings
_NOTHING = frozenset(("", "-", "–", "—", "n/a", "na", "n.a.", "nil", "..", "...", "tbd", "not given"))
_YEAR_HEAD = re.compile(r"(?i)\s*(?:(?:fiscal|financial|calendar)?\s*(?:years?|period|month|quarter|date)|fy|année|exercice|jahr|السنة|العام|الفترة|الشهر)\s*")
_ID_COL = re.compile(r"(?i)\s*(?:#|no\.?|nr\.?|row|line|(?:\w+[\s_-])?(?:id|code|number|no\.|nr\.?|phone|telephone|mobile|zip|postcode|postal code|sku|ean|iban|vat)|الرقم|رقم|م)\s*")
_BARE_NO = re.compile(r"(?i)\s*n[or]\.?\s*")
_ANSWER = re.compile(r"(?i)\s*(?:yes|si|sí|oui|ja|sim|maybe|perhaps|partly|don.t know|not sure|unsure|undecided|no answer|neutral|n/a|نعم)\s*")
_SINCE = re.compile(r"(?i)\s*(?:founded|established|since|opened|opening|built|launched|joined|born|start(?:ed)?|gründung|gegründet|création|créée? en|تأسست|منذ)(?: in)?\s*")
_ASIDE = re.compile(r"(?i)\s*(?:source|comments?|notes?|remarks?|owner|status|description|link|url|المصدر|ملاحظات?|remarque|bemerkung)\s*")


_CELL_MAX = 32_767                                               # letters in one cell of Excel: what is longer is no cell, but the rest of a file after a quote that nobody closed
_PASSED = threading.local()                                      # .long: this thread met such a cell, and _facts() says so
_ONLY_DIGITS = re.compile(r"-?(?:0|[1-9]\d{0,8})(?:\.(\d{1,2}|\d{4,9}))?")          # not 1.234, which is 1234 to some


def _cell_of(text, comma=0, exact=False):
    """A cell that holds text: a figure, a period, a unit, words, or None for an empty one. exact: a file of data, where 1200 is no round figure."""
    if exact and (m := _ONLY_DIGITS.fullmatch(text)):            # most cells of a large export, a hundred times faster than reading them as words
        v = float(text)
        return _Cell("n", text.replace("-", "\u2212"), v, 10.0 ** -len(m[1] or ""), period=text if len(text) == 4 and 1900 <= v <= 2100 else "")
    if len(str(text)) > _CELL_MAX:
        _PASSED.long = True
        return None
    text = _plain(str(text)).strip()
    if text.lower() in _NOTHING:
        return None
    s = _level(text)
    if len(s) > 300:                                             # a note, and no figure with its unit
        return _Cell("t", text)
    if not re.search(r"\d", s):
        h = _heading(text)
        return _Cell("u", text, unit=h.unit, cur=h.cur, scale=h.scale) if h.only == "u" else _Cell("t", text)
    s = s.strip().rstrip("*†").strip()
    minus = s[:1] == "(" and s[-1:] == ")" or s[-1:] == "-" and not re.search(r"[-()]", s[:-1])          # (1,250) in accounts, 1,250- in an export
    s = re.sub(r"^\+\s?", "", s.strip("()").rstrip("-") if minus else s)
    got = _amounts_in(s, comma)
    if len(got) == 1 and not s[:got[0].start].strip(" ~<>≈≤≥") and not s[got[0].end:].strip():
        a = got[0]
        year = a.bare and 1900 <= a.raw <= 2100 and "." not in s  # a year or a figure: the row it stands in says which
        step = 10.0 ** -_number(re.search(_NUMBER, s)[0], comma)[1] if exact else a.step
        return _Cell("n", text, -abs(a.raw) if minus else a.raw, step, a.unit, a.cur, a.scale, str(int(a.raw)) if year else "")
    h = _heading(text)
    return _Cell("p", text, period=h.period) if h.only == "p" and h.period else _Cell("t", text)


_DAY_IN = re.compile(r"(?i)(?:\d{4}-\d\d?-(?P<a>\d\d?)(?:[ T]00:00.*)?|(?P<b>\d\d?)(?:[-/.]\d\d?[-/.]|(?:st|nd|rd|th|\.)?[\s-][^\W\d_]{3,}\.?[\s-])(?:\d{4}|\d\d)|[^\W\d_]{3,}\.? (?P<c>\d\d?)(?:st|nd|rd|th)?,? \d{4})")
_NO_YEARS = re.compile(r"(?i)(?<!\w)(?<!\d )(?<!\d\. )(?<!\dst )(?:" + "|".join(_MONTH_NO) + r"|months?|monthly|quarter\w*|weeks?|weekly|[QH][1-4]|[MQ]TD|mois|trimestre\w*|monat\w*|quartal\w*)(?!\w)|شهر|ربع")


def _years_ended(cells, over):
    """A row of headings whose dates are year ends, 31/12/2025 | 31/12/2026 or the last of another month one year apart, as the years they
    close. Not under a word that speaks of months: "December" over the two is a month of each year."""
    dates = {k: c for k, c in cells.items() if c.kind == "p" and re.fullmatch(r"\d{4}-\d\d", c.period)}
    ends = sorted({c.period for c in dates.values()})
    years = [int(x[:4]) for x in ends]
    if len(ends) < 2 or len(set(years)) < len(years) or len({x[5:] for x in ends}) > 1 or ends[0][5:] != "12" and years != list(range(years[0], years[0] + len(years))) or any(_NO_YEARS.search(_level(t)) for t in over):
        return cells
    for c in dates.values():
        day = re.fullmatch(_DAY_IN, _level(c.text).strip())
        if int(c.raw or (day and (day["a"] or day["b"] or day["c"])) or 0) != calendar.monthrange(int(c.period[:4]), int(c.period[5:]))[1]:
            return cells
    return {k: replace(c, text=c.period[:4], period=c.period[:4]) if k in dates else c for k, c in cells.items()}


def _grid(rows, title="", comma=0):
    """rows: (row number, {column: _Cell}), in order. Yields a _Seen for each figure with the words and the unit of the headings that
    belong to it. What is a heading, a note, a row number or a second table further down is told by what the cells hold."""
    top = [_heading(title)] if title else []
    levels, heads, fresh, intro, waiting, section, seen, names_at = [], {}, False, [], [], None, False, 0
    count = 0

    def over(col):
        got = heads.get(col)
        if got is None:
            got = []
            for lev in levels:
                c = lev.get(col)
                if c is None and lev is not levels[-1]:          # 2026 is written once over Budget and Actual
                    left = [x for x in lev if names_at < x < col]
                    c = lev[max(left)] if left else None
                got += [_heading(c.text)] if c is not None else []
            heads[col] = got
        return got

    def no_figures(col):
        """A column headed "No." numbers the rows when its whole numbers go up from row to row. Beside "Yes", or over shares, "No" is an answer."""
        got = numbered.get(col)
        if got is None:
            if not _BARE_NO.fullmatch(over(col)[-1].text):
                got = True
            elif any(_ANSWER.fullmatch(c.text) for c in levels[-1].values() if c) or set(nums) == {col}:
                got = False
            else:
                ahead.extend(itertools.islice(rows, 40 - min(40, len(ahead))))
                down = [x for x in (cells.get(col), *(row.get(col) for _, row in ahead)) if x is not None and x.kind == "n"]
                got = all(x.raw == int(x.raw) and not (x.unit or x.cur or x.scale) for x in down) and all(a.raw < b.raw for a, b in zip(down, down[1:]))
            numbered[col] = got
        return got

    rows, ahead, numbered = iter(rows), collections.deque(), {}
    while (row := ahead.popleft() if ahead else next(rows, None)) is not None:
        r, cells = row
        cells = {k: c for k, c in cells.items() if c is not None}
        if not cells:
            fresh = False
            continue
        first = min(cells)
        names_at = first
        nums = {k: c for k, c in cells.items() if c.kind == "n"}
        if nums and all(c.period for c in nums.values()) and not any(h.period or _YEAR_HEAD.fullmatch(h.text) for k in nums for h in over(k)):
            if len(nums) == 1 and levels and cells[first].kind == "t":
                continue                                         # "Founded | 1998"
            nums = {}                                            # 2025 | 2026 over the figures
        talks = {k: c for k, c in cells.items() if c.kind == "t" and k > first and re.search(r"\d", _level(c.text)) and _prose(c.text, comma)} if levels or nums else {}
        if not nums and not talks:
            if len(cells) == 1 and (first == 0 or levels):
                waiting.append(_heading(cells[first].text[:200]))
                fresh = False
                continue
            if any(len(c.text) > 90 for c in cells.values()) and seen:
                continue
            if not fresh:
                if levels or seen:
                    intro, section = waiting, None
                else:
                    top += waiting
                levels, waiting = [], []
            cells = _years_ended(cells, [h.text for h in (*top, *intro, *waiting)] + [c.text for lev in (*levels, cells) for c in lev.values() if c.kind == "t"])
            levels, heads, fresh, numbered = [*levels, cells], {}, True, {}
            continue
        if waiting:
            if levels or seen:
                section = waiting[-1]
            else:
                top += waiting
            waiting = []
        fresh, seen = False, True
        names, asides, own_units, when = [], [], [], ""
        for k in sorted(cells):
            c, named = cells[k], over(k)[-1].text if over(k) else ""
            if c.period and _SINCE.fullmatch(named):
                nums.pop(k, None)                                # founded in 1998
            elif c.kind == "u":
                own_units.append(_heading(c.text))
            elif c.kind == "p" or c.period and _YEAR_HEAD.fullmatch(named):
                when = _one_period(when, c.period or _heading(c.text).period)
                nums.pop(k, None)
            elif c.kind == "t" and (k in talks or len(c.text) > 90 or _ASIDE.fullmatch(named)):
                asides.append((k, c))
            elif c.kind == "t":
                names.append((k, c))
        if len(names) > 1:                                       # a phone or an account number beside the name of a customer
            names = [(k, c) for k, c in names if not (over(k) and _ID_COL.fullmatch(over(k)[-1].text))] or names[:1]
        if first in nums and len(nums) + len(talks) > 1:
            c, named = nums[first], over(first)[-1].text if over(first) else ""
            whole = c.raw == int(c.raw) and not (c.unit or c.cur or c.scale)
            count += 1
            if whole and names and len(cells) > 2 and c.raw == count:
                named = "id"                                     # "Call | Agent | Minutes" over 1, 2, 3: the calls are numbered, not counted
            if whole and (names or _ID_COL.fullmatch(named)) and not (names and named and not _ID_COL.fullmatch(named)):
                del nums[first]                                  # a row number
                names = names or [(first, c)]
            elif not names and not when:
                del nums[first]                                  # a table of prices: the first column names the row
                names = [(first, c)]
        row_heads = [_heading(c.text) for _, c in names]
        row_text, line = ", ".join(c.text for _, c in names), ", ".join(cells[k].text for k in sorted(cells))
        row_words = frozenset().union(*(h.words for h in row_heads))
        each = (*(h.words for h in row_heads), frozenset().union(*(h.words for k, _ in names for h in over(k)))) if len(row_heads) > 1 else ()
        when = _one_period(when, *(h.period for h in row_heads))
        corner = [h for k in dict.fromkeys([first, *(k for k, _ in names)]) for h in over(k) if not _YEAR_HEAD.fullmatch(h.text)] if first not in nums else []
        loose = [*([section] if section else []), *reversed(intro), *corner, *reversed(top)]
        above = frozenset().union(*(h.words for h in loose))
        table_when = next((h.period for h in loose if h.period), "")
        parts = frozenset().union(*(_parts_said(h.text) for h in loose))
        for k, c in sorted(nums.items()):
            hs = over(k)
            if hs and _ID_COL.fullmatch(hs[-1].text) and no_figures(k):
                continue
            words = row_words.union(*(h.words for h in hs))
            label = ", ".join(x for x in (row_text, *(h.text for h in hs if h.only != "p")) if x)
            value, step, unit, cur = _priced(c.raw, c.step, c.unit, c.cur, c.scale, [*own_units, *row_heads, *reversed(hs)], loose, label)
            yield _Seen(words, above - words, label, " ".join(c.text.split()), value, c.raw, step, unit, cur, _one_period(when, *(h.period for h in hs)) or table_when, r, k, line, names=each, parts=parts)
        for k, c in asides:                                      # "8.9 (plan 9.1)", or a remark beside the figures
            near = [_Heading(row_text, row_words, period=when), *(h for h in over(k) if not _ASIDE.fullmatch(h.text))]
            told = _prose(c.text, comma, loose, near=near)
            if len(told) == 2 and _TWO_IN_ONE.fullmatch(_level(c.text)):       # "247.7 / 231.0": nothing says what the second one is
                told[1].end, told[1].period = "aside", ""
            for x in told:
                x.row, x.col, x.label = r, k, ", ".join(y for y in (row_text, x.label) if y)
                yield x


# ---- number formats, of a chart and of a workbook
_FORMATS = {}


@dataclass(slots=True)
class _Format:
    unit: str = ""
    cur: str = ""
    scale: float = 0.0          # "0.0m" with 8.9 stored is 8.9 million
    places: "int | None" = None          # None: as many as the number has
    by: float = 1.0             # "#,##0," shows thousands of what is stored, "0%" hundred times what is
    date: str = ""              # y, ym, or ymd where it shows the day
    commas: bool = True


def _format(code):
    got = _FORMATS.get(code)
    if got is None:
        s = (code or "General").split(";")[0]
        s = re.sub(r"\[\$([^\]-]*)[^\]]*\]", r'"\1"', s)
        s = re.sub(r"\[[^\]]*\]|[_*].", "", s)
        said = " ".join("".join(x) for x in re.findall(r'"([^"]*)"|\\(.)|([$€£¥])', s))
        core = re.sub(r'"[^"]*"|\\.|[$€£¥]', " ", s)
        if not re.search(r"[0#?]", core) and re.search(r"(?i)[ymd]", core) and "eneral" not in core:
            got = _Format(date="ymd" if re.search(r"(?i)d", core) else "ym" if re.search(r"(?i)m", core) else "y")
        elif not re.search(r"[0#?]", core):
            got = _Format()
        else:
            h, tail = _heading(said), re.search(r"[0#?](,+)(?![0#?])", core)
            got = _Format("%" if "%" in core else h.unit, h.cur, h.scale, _places(core), (1000.0 ** len(tail[1]) if tail else 1.0) / (100 if "%" in core else 1), "", "," in core.strip(" ,"))
        _FORMATS[code] = got
    return got


def _digits_after(v):
    """The places a stored number has: 7.62 has two, 7.6200000000000001 as well."""
    s = f"{v:.12g}"
    if "e" in s:
        return 0 if abs(v) > 1 else 12
    return len(s.partition(".")[2])


def _formatted(v, f):
    """(as it is shown, the number shown, the worth of its last digit) of a stored number."""
    raw = float(f"{v / f.by:.12g}")                              # a "%" in quotes only stands behind the number: 59"%" is 59%, not 5,900%
    own = _digits_after(raw)
    n = own if f.places is None else f.places
    shown = f"{raw:{',' if f.commas else ''}.{n}f}"
    after = {"%": "%", "x": "x"}.get(f.unit, "") or {1e3: "k", 1e6: "m", 1e9: "bn"}.get(f.scale, "")
    return (f"{f.cur} " if f.cur else "") + shown + after, raw, 10.0 ** -own


# ---- what a reader sees on a slide
_NO_NAME = re.compile(r"(?i)\s*(?:(?:data)?\s?(?:series|serie|reihe|datenreihe|column|سلسلة)\s?\d*|values?|label|change(?: under zero)?|below)\s*")
_PLOTS = {"barChart": "bars", "bar3DChart": "bars", "lineChart": "line", "line3DChart": "line", "pieChart": "pie", "pie3DChart": "pie", "ofPieChart": "pie", "doughnutChart": "pie",
          "areaChart": "area", "area3DChart": "area", "radarChart": "radar", "scatterChart": "points", "bubbleChart": "points", "stockChart": "line", "surfaceChart": "area", "surface3DChart": "area"}
_SOURCE_LINE = re.compile(r"(?i)\s*(?:sources?|quellen?|المصدر|المصادر)\s*:")
_TOTAL_NAME = re.compile(r"(?i)\s*(?:(?:grand|overall|group|sub)[\s-]?total|totals?|sum|gesamt(?:summe)?|summe|insgesamt|ensemble|(?:ال)?إجمالي|(?:ال)?اجمالي|(?:ال)?مجموع)(?!\w)")


def _slide_shapes(shapes, zx=1 / 914400, zy=1 / 914400, dx=0.0, dy=0.0):
    """(shape, box) of everything a reader sees, also inside groups turned by hand; what is hidden is left out."""
    for x in shapes:
        nv = next(x._element.iter(qn("p:cNvPr")), None)
        if nv is not None and nv.get("hidden") in ("1", "true"):
            continue
        at = Box(0, 0, 0, 0) if x.top is None or x.width is None else Box(x.left * zx + dx, x.top * zy + dy, x.width * zx, x.height * zy)
        if not x._element.tag.endswith("}grpSp"):
            yield x, at
            continue
        kx, ky, ox, oy = zx, zy, dx, dy
        off, ext = (x._element.find(f"{qn('p:grpSpPr')}/{qn('a:xfrm')}/{qn(t)}") for t in ("a:chOff", "a:chExt"))
        if off is not None and ext is not None:
            kx, ky = zx * x.width / (int(ext.get("cx")) or 1), zy * x.height / (int(ext.get("cy")) or 1)
            ox, oy = at.x - int(off.get("x")) * kx, at.y - int(off.get("y")) * ky
        yield from _slide_shapes(x.shapes, kx, ky, ox, oy)


_NOTE_MARK = re.compile(r"\s*[(\[]?(?:\d{1,2}|[a-z*†‡§¹²³⁰-⁹])(?:\s?[,;–-]\s?(?:\d{1,2}|[a-z*†‡§]))*[)\]]?\s*")


def _raised(text, before):
    """What a raised run says: "" for the mark of a note, which is no digit of the figure before it, and "²" for the 2 of a square metre."""
    if not _NOTE_MARK.fullmatch(text):
        return text
    if text.strip() in ("2", "3") and (m := re.search(r"([^\s\d]*)\s?[\d.,]*\d\s?(?:m|km|cm|mm|ft)$|(?:^|[\s(,])(?:m|km|cm|ft)$", before[-24:])) and not re.search(_CUR_ANY + r"$", m[1] or ""):
        return "²" if text.strip() == "2" else "³"
    return ""


def _words_of(frame):
    """The text of a text frame or a cell as a reader takes it, without the raised marks of notes."""
    body = getattr(frame, "_txBody", None)
    body = frame._tc.txBody if body is None and hasattr(frame, "_tc") else body
    if body is None or not any(r.get("baseline", "0").lstrip("+") not in ("0", "0%") and not r.get("baseline").startswith("-") for r in body.iter(qn("a:rPr"))):
        return _TYPED_MARK.sub("", _unmarked(frame.text))
    out = []
    for par in body.iterchildren(qn("a:p")):
        said = ""
        for x in par.iterchildren(qn("a:r"), qn("a:br"), qn("a:fld")):
            text = "\v" if x.tag == qn("a:br") else "".join(t.text or "" for t in x.iterchildren(qn("a:t")))
            up = x.find(qn("a:rPr"))
            said += _raised(text, said) if up is not None and re.match(r"\+?[1-9]", up.get("baseline") or "") else text
        out.append(said)
    return _TYPED_MARK.sub("", _unmarked("\n".join(out)))


_TYPED_MARK = re.compile(r"(?<=[\d%)])[¹²³⁰-⁹]+|(?<=\d[kmKM])[¹⁰⁴-⁹]+|(?<=\d(?:bn|mn))[¹²³⁰-⁹]+|(?<=[^\W\d_]{4})[¹²³⁰-⁹]+")          # typed as a small digit: "EUR 247.7m¹", "Revenue²"


def _text_of(shape):
    return _words_of(shape.text_frame) if getattr(shape, "has_text_frame", False) and shape.has_text_frame else ""


def _without_marks(rows):
    """Takes the numbers of mark= out of a table as a slide has it: 1, 2, 3 in a first column without a heading, blank beside the other rows. Beside
    rows that are named by years they were read as figures of their own."""
    first = [row.get(0) for _, row in rows]
    said = [c.text.strip() for c in first[1:] if c is not None and c.text.strip()]
    if said and not (first[0] and first[0].text.strip()) and all(re.fullmatch("[1-9]", t) for t in said) and sorted(map(int, said)) == list(range(int(min(said)), int(min(said)) + len(said))):
        for _, row in rows:
            row.pop(0, None)


def _joined_down(rows, joined):
    """rows as _grid() takes them, where a name in a cell that goes over several rows stands in each of them: "North" over Pumps and
    Valves. joined: {(row, column): row of the cell it belongs to}. A figure stays one figure."""
    first, of_row = {}, {}
    for (r, k), top in joined.items():
        of_row.setdefault(r, []).append((k, top))
    for r, cells in rows:
        for k, top in of_row.get(r, ()):
            c = first.get((top, k))
            if c is not None and cells.get(k) is None:
                cells[k] = c
        first.update({(r, k): c for k, c in cells.items() if c is not None and (c.kind != "n" or c.period)} if joined else {})
        yield r, cells


def _title_over(at, texts, alone, page_title):
    """The words that stand over a chart or a table: its own heading, or the title of a slide that holds nothing else."""
    near = [(at.y - (b.y + b.h), t) for s, b, t in texts if t.strip() and len(t) <= 140 and s.name not in ("Figure", "Figure label") and not (s.is_placeholder and t == page_title)
            and b.y < at.y and -0.2 <= at.y - (b.y + b.h) <= 0.8 and min(b.x + b.w, at.x + at.w) - max(b.x, at.x) > 0.3 * min(b.w, at.w)]
    if near:
        return min(near, key=lambda x: abs(x[0]))[1]
    return page_title if alone and len(page_title.split()) <= 8 and not _VERB.search(_level(page_title)) else ""


def _slide_items(prs):
    """Every figure a reader of the finished deck sees, as [_Item]: chart points, cells of tables, amounts in words and headline
    figures, whoever made the deck. Hidden slides and series, notes, source lines, axes, slide numbers, years and names are none."""
    slides = [(n, s) for n, s in enumerate(prs.slides, 1) if s._element.get("show") not in ("0", "false")]
    shapes = {n: list(_slide_shapes(s.shapes)) for n, s in slides}
    said = [_text_of(x) for n, _ in slides for x, _ in shapes[n]]
    said += [_words_of(c) for n, _ in slides for x, _ in shapes[n] if getattr(x, "has_table", False) and x.has_table for c in x.table.iter_cells()]
    comma = _comma_locale("\n".join(said))
    out = []
    for n, slide in slides:
        title = slide.shapes.title
        page_title = " ".join((_text_of(title) if title is not None else "").split())
        for kind, no, where, x in _seen_on(slide, shapes[n], page_title, comma, 0.88 * (prs.slide_height or 6858000) / 914400):
            out.append(_Item(n, where, x.label, x.words, x.shown, x.value, x.step, x.unit, x.cur, x.period, f"{n}/{kind}{no}/{x.col}", x.row, x.raw, x.more, x.quote, x.end, x.part, comma == 3 and bool(_POINT_AND_THREE.search(_level(x.shown)))))
    _rounded_together(out)
    return out


def _rounded_together(items):
    """410 in a table is only 412 rounded when the others in its row or its column are round too. A whole number in a chart is
    exact as it is stored, unless every point of its line is a round one."""
    groups, rows = {}, {}
    for x in items:
        kind = re.match(r"\d+/([a-z]+)", x.group)[1]
        if kind not in ("words", "headline", "bridge") and x.raw and not x.unit and not _ABOUT.search(_level(x.shown).partition(re.search(_NUMBER, _level(x.shown))[0])[0]):
            groups.setdefault(x.group, []).append(x)
            rows.setdefault((x.group.rpartition("/")[0], x.pos), []).append(x)

    def zeros(x):
        return 0 if x.raw != int(x.raw) else len(n := str(abs(int(x.raw)))) - len(n.rstrip("0"))
    new = []
    for (table, _), row in rows.items():
        for x in row:
            by, col = abs(x.value / x.raw), groups[x.group]
            if x.raw != int(x.raw) or not zeros(x):
                continue
            beside = [min(map(zeros, others)) for line in (row, col) if (others := [y for y in line if y is not x]) and (len(others) > 1 or "table" in table)]
            n = min(zeros(x), max(beside, default=0), max(0, len(str(abs(int(x.raw)))) - 2))
            if beside and abs(x.step - 10 ** n * by) > 1e-9 * by and (x.step > by * 1.5 or n and len(col) > 2):
                new.append((x, 10.0 ** n * by))
    for x, step in new:
        x.step = step


def _seen_on(slide, shapes, page_title, comma, foot):
    """(kind, its number on the slide, where it stands, _Seen). For words, col is 0 and row the place in the text. foot: where the
    lower edge begins, in inches; a number alone there is the number of the page."""
    texts = [(s, b, _text_of(s)) for s, b in shapes if not _is_skipped_shape(s) and not _SOURCE_LINE.match(_text_of(s))
             and not (s.is_placeholder and any(k in str(s.placeholder_format.type) for k in ("DATE", "FOOTER")))]
    parts = [(s, b) for s, b in shapes if s._element.tag.endswith("}graphicFrame")]
    labels = {}                                                  # a figure in large type: the shape with its words
    for i, (s, b, t) in enumerate(texts):
        c = _cell_of(t, comma) if t.strip() and len(t) < 40 and "\n" not in t.strip() else None
        if s.name != "Figure" and (c is None or c.kind != "n" or c.period):
            continue
        mates = [(o, x) for o, x, u in texts if o is not s and u.strip() and o.name != "Figure" and not (o.is_placeholder and u == page_title) and len(u) <= 160
                 and not (len(u) < 40 and "\n" not in u.strip() and (n := _cell_of(u, comma)) is not None and n.kind == "n" and not n.period)]          # one number is no name for another
        if s.name == "Figure":
            labels[i] = texts[i + 1][0] if i + 1 < len(texts) and texts[i + 1][0].name == "Figure label" else None
            continue
        below = [(x.y - (b.y + b.h), o) for o, x in mates if -0.25 <= x.y - (b.y + b.h) <= 0.6 and min(b.x + b.w, x.x + x.w) - max(b.x, x.x) > 0.3 * min(b.w, x.w)]
        beside = [(x.x - (b.x + b.w), o) for o, x in mates if -0.1 <= x.x - (b.x + b.w) <= 0.8 and min(b.y + b.h, x.y + x.h) - max(b.y, x.y) > 0.3 * min(b.h, x.h)]
        above = [(b.y - (x.y + x.h), o) for o, x in mates if -0.25 <= b.y - (x.y + x.h) <= 0.4 and min(b.x + b.w, x.x + x.w) - max(b.x, x.x) > 0.3 * min(b.w, x.w)]
        near = below or beside or above
        if below and above:                                      # cards side by side, each with its name over the number and a remark under it
            row = [o for o, x, u in texts if o is not s and abs(x.y - b.y) < 0.1 and len(u) < 40 and (n := _cell_of(u, comma)) is not None and n.kind == "n" and not n.period]
            near = above if row and min(abs(d) for d, _ in above) < min(abs(d) for d, _ in below) else below
        elif beside and above and not below:
            near = above                                         # the name over it, not that of the next card
        best = min(near, key=lambda y: abs(y[0]), default=None)
        labels[i] = best[1] if best else None
    lone = {i: int(_level(t)) for i, (_, _, t) in enumerate(texts) if re.fullmatch(r"\s*\d{1,2}\s*", _level(t))}
    marks = set(lone.values()) == set(range(1, len(set(lone.values())) + 1)) and len(set(lone.values())) > 1           # 1, 2, 3 beside three steps
    marks = {i for i in lone if marks or labels.get(i) is None or _level(texts[i][2]).strip().startswith("0") and len(_level(texts[i][2]).strip()) > 1}
    count, limits = {}, []                                       # the names of lines laid over lying bars: read with their chart
    for i, (s, b, t) in enumerate(texts):
        if i in marks:
            continue
        if s.name == "Limit" and any(hasattr(x, "has_chart") and x.has_chart for x, _ in parts):
            limits.append((b, t))
            continue
        if not re.search(r"\d", t.translate(_LEVEL)):
            continue
        no = count["words"] = count.get("words", 0) + 1
        t = _AXIS_SAID.sub("", t)
        if i in labels:
            said = [p for p in _text_of(labels[i]).split("\n") if p.strip()] if labels[i] is not None else []
            plain = [_heading(p) for p in said if not _prose(p, comma)] or [_heading(p) for p in said[:1]]
            c = _cell_of(t, comma)
            words, when = frozenset().union(*(h.words for h in plain)), _one_period(*(h.period for h in plain))
            if labels[i] is None and b.y >= foot and re.fullmatch(r"\s*\d{1,3}(?:\s*/\s*\d{1,3})?\s*", _level(t)):
                continue
            if c is not None and c.kind == "n":
                value, step, unit, cur = _priced(c.raw, c.step, c.unit, c.cur, c.scale, plain, [], "")
                yield "headline", no, "the headline figure", _Seen(words, frozenset(), ", ".join(p.strip() for p in said)[:120], " ".join(t.split()), value, c.raw, step, unit, cur, when)
            else:
                for k, x in enumerate(_prose(t, comma, near=[_Heading("", words, period=when)])):
                    x.row, x.col, x.label = k, 0, ", ".join(p.strip() for p in said)[:120] or x.label
                    yield "headline", no, "the headline figure", x
            continue
        where = "the title" if s.is_placeholder and t.strip() == page_title else ""
        over = [_heading(_text_of(o)) for o in (labels[k] for k in labels) if o is s][:1]        # "budget 10.5" under a headline figure
        lead, k = [], 0
        pars = [p for p in re.split(r"[\n\v]", t) if p.strip()]
        alone = [(c := _cell_of(p, comma)) is not None and c.kind == "n" for p in pars]
        for at, par in enumerate(pars):
            near = []
            if alone[at] and len(pars) > 1:                      # "8.9m" on a line of its own: its name is the line under or over it
                mate = at + 1 if alone[0] else at - 1
                if 0 <= mate < len(pars) and not alone[mate] and not _prose(pars[mate], comma):
                    near = [_heading(pars[mate].strip().rstrip(":："))]
            for x in _prose(par, comma, over, [] if near else lead, near):
                x.row, x.col, k = k, 0, k + 1
                x.label = near[0].text[:120] if near else x.label
                short = " ".join(par.split())
                yield "words", no, where or f'the words "{short[:60]}{"…" * (len(short) > 60)}"', x
            lead = [_heading(par.strip().rstrip(":："))] if par.strip().endswith((":", "：")) else lead
    for tree in _new_charts(slide):
        no = count["chart"] = count.get("chart", 0) + 1
        for kind, head, x in _new_chart_seen(tree, comma):
            yield kind, no, f'chart "{head}"' if head else "the chart", x
    for s, b in parts:
        alone = len(parts) == 1
        if getattr(s, "has_table", False) and s.has_table:
            no = count["table"] = count.get("table", 0) + 1
            head = " ".join(_title_over(b, texts, alone, page_title).split())
            rows, joined = [], {}
            for r, row in enumerate(_rows_read(s)):
                rows.append((r, {c: _cell_of(_words_of(x), comma) for c, x in enumerate(row) if not x.is_spanned}))
                joined.update({(r, c): joined.get((r - 1, c), r - 1) for c, x in enumerate(row) if r and x._tc.vMerge and not x._tc.hMerge})
            _without_marks(rows)
            if s.name in ("Steps", _STEPS_TURNED) and len(s.table.columns) == 3 and s.table._tbl.tblPr.get("firstRow") == "0":           # steps of the kit without headings
                rows.insert(0, (-1, {c: _cell_of(t, comma) for c, t in enumerate(_STEP_HEADS["en"])}))
            for x in _grid(_joined_down(rows, joined), head, comma):
                yield "table", no, f'table "{head}"' if head else "the table", x
            continue
        space, data = _chart_of(s)
        if space is not None:
            no = count["chart"] = count.get("chart", 0) + 1
            own = "".join(x.text or "" for x in space.iterfind(f"{qn('c:chart')}/{qn('c:title')}//{qn('a:t')}"))
            head = " ".join((own or _title_over(b, texts, alone, page_title)).split())
            for kind, x in _chart_seen(space, head, comma):
                yield kind, no, f'chart "{head}"' if head else "the chart", x
            for k, (_, t) in enumerate((at, t) for at, t in limits if b.x - 0.1 <= at.x + at.w / 2 <= b.x + b.w + 0.1 and b.y - 0.1 <= at.y + at.h / 2 <= b.y + b.h + 0.1):
                for x in _limit_seen(t, head, comma, k):
                    yield "bars", no, f'chart "{head}"' if head else "the chart", x
        for par in data:
            no = count["words"] = count.get("words", 0) + 1
            for k, x in enumerate(_prose(par, comma)):
                x.row, x.col = k, 0
                yield "words", no, "the diagram", x


def _chart_of(shape):
    """(the chart's XML or None, the paragraphs of a SmartArt diagram)."""
    if getattr(shape, "has_chart", False) and shape.has_chart:
        try:
            return shape.chart._chartSpace, []
        except (KeyError, etree.XMLSyntaxError):                 # its part is gone: the slide shows an empty frame
            return None, []
    ids = next((x for x in shape._element.iter() if isinstance(x.tag, str) and x.tag.endswith("}relIds")), None)
    if ids is None:
        return None, []
    try:
        rel = next(v for k, v in ids.attrib.items() if k.endswith("}dm"))
        tree = etree.fromstring(shape.part.related_part(rel).blob, etree.XMLParser(resolve_entities=False, no_network=True))
        return None, [t for t in ("".join(x.text or "" for x in p.iter(qn("a:t"))) for p in tree.iter(qn("a:p"))) if t.strip()]
    except (StopIteration, KeyError, etree.XMLSyntaxError):
        return None, []


_CX = "{http://schemas.microsoft.com/office/drawing/2014/chartex}"


def _new_charts(slide):
    """The XML of the charts PowerPoint has had since 2016 (waterfall, funnel, treemap ..), which stand in the slide in a form of their own."""
    for ref in slide.shapes._spTree.iter(_CX + "chart"):
        try:
            yield etree.fromstring(slide.part.related_part(ref.get(qn("r:id"))).blob, etree.XMLParser(resolve_entities=False, no_network=True))
        except (KeyError, etree.XMLSyntaxError):
            continue


def _new_chart_seen(tree, comma):
    head = " ".join("".join(t.text or "" for t in tree.iterfind(f"{_CX}chart/{_CX}title//{qn('a:t')}")).split())
    data = {d.get("id"): d for d in tree.iterfind(f"{_CX}chartData/{_CX}data")}
    loose = [_heading(head)]
    for no, ser in enumerate(tree.iter(_CX + "series")):
        ref = ser.find(_CX + "dataId")
        box = data.get(ref.get("val")) if ref is not None else None
        if ser.get("hidden") in ("1", "true") or box is None or ser.get("layoutId") in ("clusteredColumn", "boxWhisker"):
            continue                                             # a histogram and a box plot draw counts and quartiles of what is stored
        name = next((v.text or "" for v in ser.iterfind(f"{_CX}tx/{_CX}txData/{_CX}v")), "")
        name = _heading("" if _NO_NAME.fullmatch(name) else name)
        cats = {}
        for lvl in box.iterfind(f"{_CX}strDim/{_CX}lvl"):
            for p in lvl.iterfind(_CX + "pt"):
                cats[p.get("idx")] = ", ".join(x for x in (p.text or "", cats.get(p.get("idx"), "")) if x)
        lvl = next(box.iterfind(f"{_CX}numDim/{_CX}lvl"), None)
        totals = {x.get("val") for x in ser.iterfind(f"{_CX}layoutPr/{_CX}subtotals/{_CX}idx")}
        for p in lvl.iterfind(_CX + "pt") if lvl is not None else ():
            try:
                shown, raw, step = _formatted(float(p.text), f := _format(lvl.get("formatCode")))
            except (TypeError, ValueError):
                continue
            cat = _heading(cats.get(p.get("idx"), ""))
            value, step, unit, cur = _priced(raw, step, f.unit, f.cur, f.scale, [cat, name], loose, cat.text)
            words = cat.words | name.words
            label = ", ".join(x for x in ("" if cat.only == "p" else cat.text, name.text) if x) or head
            yield {"waterfall": "bridge"}.get(ser.get("layoutId"), "bars"), head, _Seen(
                words, loose[0].words - words, label, shown, value, raw, step, unit, cur, _one_period(cat.period, name.period) or loose[0].period, int(p.get("idx") or 0), no, label,
                part=("total" if p.get("idx") in totals or p.get("idx") == "0" else "step") if ser.get("layoutId") == "waterfall" else "")


def _points(ser, tag, numbers=True):
    """({place: value}, number format, how many places) of one row of figures or names in the chart's own copy."""
    box = ser.find(qn("c:" + tag))
    if box is None:
        return {}, "", 0
    levels = [x for x in box.iter(qn("c:lvl"))]
    code = next((x.text for x in box.iter(qn("c:formatCode"))), "") or ""
    size = max((int(x.get("val") or 0) for x in box.iter(qn("c:ptCount"))), default=0)

    def read(el):
        got = {}
        for pt in el.iter(qn("c:pt")):
            v = pt.find(qn("c:v"))
            if v is not None and v.text is not None:
                try:
                    got[int(pt.get("idx"))] = float(v.text) if numbers else v.text
                except ValueError:
                    continue                                     # #N/A
        return got
    if not numbers and levels:                                   # 2026 stands once over its quarters
        got = read(levels[0])
        for lev in levels[1:]:
            outer, now = read(lev), ""
            for i in range(size):
                now = outer.get(i, now)
                if i in got and now:
                    got[i] = f"{now}, {got[i]}"
        return got, code, size
    return read(box), code, size


def _drawn(el, line, dots=False):
    """Whether bars or areas have a fill or an outline, and lines a line or a marker. A bridge stands on bars that have neither."""
    pr = el.find(qn("c:spPr"))
    ln = pr.find(qn("a:ln")) if pr is not None else None
    lined = ln is not None and ln.find(qn("a:noFill")) is None and any(ln.find(qn("a:" + t)) is not None for t in ("solidFill", "gradFill", "pattFill"))
    if line:
        mark = el.find(f"{qn('c:marker')}/{qn('c:symbol')}")
        return ln is None or ln.find(qn("a:noFill")) is None or (mark.get("val") != "none" if mark is not None else dots)
    return pr is None or pr.find(qn("a:noFill")) is None or lined


def _labels_of(ser, plot):
    """(who has a label, its format or "", {place: the words written there by hand}) of a series."""
    def on(el):
        x = el.find(qn("c:showVal")) if el is not None else None
        return None if x is None else x.get("val") not in ("0", "false")

    def code(el):
        x = el.find(qn("c:numFmt")) if el is not None else None
        return x.get("formatCode") if x is not None and x.get("sourceLinked") in (None, "0", "false") else ""
    own, all_of = ser.find(qn("c:dLbls")), plot.find(qn("c:dLbls"))
    base = next((x for x in (on(own), on(all_of)) if x is not None), False)
    fmt, each, typed = code(own) or code(all_of), {}, {}
    for d in own.findall(qn("c:dLbl")) if own is not None else ():
        i = int(d.find(qn("c:idx")).get("val"))
        gone = d.find(qn("c:delete"))
        if gone is not None and gone.get("val") not in ("0", "false"):
            each[i] = (False, "")
            continue
        words = "".join(t.text or "" for t in d.iterfind(f"{qn('c:tx')}//{qn('a:t')}"))
        if words.strip():
            typed[i] = words
        else:
            each[i] = (on(d) if on(d) is not None else base, code(d) or fmt)
    return lambda i: each.get(i, (base, fmt)), typed


def _date_said(serial, date, base=dt.date(1899, 12, 30)):
    try:
        d = base + dt.timedelta(days=int(serial))
    except (OverflowError, ValueError):
        return ""
    return str(d.year) if date == "y" else f"{d.year}-{d.month:02d}"


def _limit_seen(text, title, comma, k):
    """The figure of a limit whose dashed line is laid over a chart: "Offer 176", in the unit that the title of the chart says."""
    level = _level(text)
    said = _amounts_in(level, comma)
    if not said:
        return
    a, over = said[-1], _heading(title)
    name = _heading(" ".join(_blank(level, [(a.start, a.end)]).split()).rstrip(" :"))
    value, step, unit, cur = _priced(a.raw, a.step, a.unit, a.cur, a.scale, [name], [over], name.text)
    yield _Seen(name.words, over.words - name.words, name.text or text, level[a.start:a.end].strip(), value, a.raw, step, unit, cur, name.period or over.period, 0, 1000 + k, name.text)


def _chart_seen(space, title, comma):
    """(kind, _Seen) of each point a reader sees. col is the series, row the category. A line that never moves is one figure, a limit."""
    title = _AXIS_SAID.sub("", title)
    area = space.find(f"{qn('c:chart')}/{qn('c:plotArea')}")
    axes, across = [], []
    for ax in area.iterfind(qn("c:valAx")) if area is not None else ():
        name, side = ax.find(qn("c:title")), ax.find(qn("c:axPos"))
        if name is not None:
            lies = side is not None and side.get("val") in ("b", "t") and area.find(qn("c:catAx")) is None and area.find(qn("c:dateAx")) is None
            (across if lies else axes).append(_heading("".join(t.text or "" for t in name.iter(qn("a:t")))))
    loose = [*axes, _heading(title)]
    above = frozenset().union(*(h.words for h in loose))
    table_when = next((h.period for h in loose if h.period), "")
    rows = []
    for plot in area if area is not None else ():
        kind = _PLOTS.get(etree.QName(plot).localname) if isinstance(plot.tag, str) else None
        if not kind:
            continue
        group = plot.find(qn("c:grouping"))
        stacked = group is not None and group.get("val") in ("stacked", "percentStacked")
        for ser in plot.findall(qn("c:ser")):
            tx = ser.find(qn("c:tx"))
            name = next((v.text or "" for v in tx.iter(qn("c:v"))), "") if tx is not None else ""
            vals, code, _ = _points(ser, "yVal" if kind == "points" else "val")
            cats, cat_code, _ = _points(ser, "cat", False)
            f = _format(cat_code)
            if f.date:
                cats = {i: _date_said(float(c), f.date) if re.fullmatch(r"\d+(?:\.\d+)?", c) else c for i, c in cats.items()}
            cats = {i: re.sub(r"^(\d+)\.0$", r"\1", c) for i, c in cats.items()}
            shows, typed = _labels_of(ser, plot)
            seen = _drawn(ser, kind in ("line", "points", "radar"), kind == "points")
            points = {int(d.find(qn("c:idx")).get("val")) for d in ser.findall(qn("c:dPt")) if d.find(qn("c:spPr")) is not None and _drawn(d, False)} if not seen else set()
            gone = {int(d.find(qn("c:idx")).get("val")) for d in ser.findall(qn("c:dPt")) if d.find(qn("c:spPr")) is not None and not _drawn(d, False)}
            rows.append(dict(kind=kind, stacked=stacked, gone=gone, name=name, vals=vals, code=code, cats=cats, shows=shows, typed=typed, seen=seen, points=points, no=len(rows)))
            if kind == "points":
                xs, x_code, _ = _points(ser, "xVal")
                rows.append(dict(rows[-1], vals=xs, code=x_code, typed={}, no=len(rows), across=True))
    bridge = any(r["stacked"] and not r["seen"] and not _TOTAL_NAME.match(_level(r["name"])) for r in rows)          # an unseen "Total" on a stack only carries its label
    ground = [r for r in rows if r["stacked"] and not r["seen"] and not r["typed"] and not any(r["shows"](i)[0] for i in r["vals"])] if bridge else []
    said = next((r for r in rows if bridge and not r["seen"] and r["typed"] and set(r["typed"]) >= set(r["vals"])), None)
    if said:                                                     # the labels of a bridge say its steps; the bars are parts of them
        rows = [said]
    moves = [r for r in rows if r["seen"] and len(set(r["vals"].values())) > 1]
    for r in rows:
        kind = "bridge" if bridge else "stack" if r["stacked"] else r["kind"]
        vals = r["vals"]
        whole = 100.0 if kind == "pie" and 0.98 <= sum(vals.values()) <= 1.02 and len(vals) > 1 else 1.0
        flat = len(vals) > 2 and len(set(vals.values())) == 1 and moves and not r["typed"]
        name = "" if _NO_NAME.fullmatch(r["name"]) else r["name"]
        ser = _heading(name)
        named = across if r.get("across") else axes
        unsaid = r["kind"] == "points" and not named
        if r["kind"] == "points" and vals and _years_on(named, vals.values()):
            continue                                             # years along an axis
        if r["kind"] == "points":                                # what a dot says is named by the axis it is read from
            name = ", ".join(h.text for h in [ser, *named] if h.text)
            ser, loose = _heading(name), [*named, _heading(title)]
        if flat:                                                 # "US average 26": the figure of the limit is in its name
            v = next(iter(vals.values()))
            level = _level(name)
            keep = _blank(level, [(a.start, a.end) for a in _amounts_in(level, comma) if abs(a.raw - v) < 1e-6 or abs(a.raw - 100 * v) < 1e-6])
            ser = _Heading(name, _heading(keep).words, ser.unit, ser.cur, ser.scale, ser.period)
        ends = {str(x).split(" 00:")[0] for x in r["cats"].values() if x}
        ends = len(ends) > 1 and all(_ENDS_A_YEAR.fullmatch(_level(x).strip()) for x in ends)          # 31.12.2023, 31.12.2024: an axis of years
        fine = [n for v in vals.values() if v is not None and (n := _digits_after(v))]
        for i, v in sorted(vals.items()):
            on, label_code = r["shows"](i)
            typed = r["typed"].get(i)
            if not (r["seen"] or i in r["points"] or on or typed):
                continue
            if kind == "pie" and i in r["gone"] and not (on or typed):
                continue                                         # the lower half of a gauge
            part = ("step" if any(abs(g["vals"].get(i) or 0) > 1e-9 for g in ground) else "total") if ground else ""
            cat = _heading(_ENDS_A_YEAR.sub(lambda m: m["a"] or m["b"], _level(str(r["cats"].get(i, "")))) if ends else r["cats"].get(i, ""))
            near, words = [cat, ser], ser.words if flat else cat.words | ser.words
            label = ", ".join(x for x in ("" if flat or cat.only == "p" else cat.text, name) if x) or title
            when = ser.period if flat else _one_period(cat.period, ser.period) or table_when
            if typed:
                c = _cell_of(typed, comma)
                if c is not None and c.kind == "n":
                    value, step, unit, cur = _priced(c.raw, c.step, c.unit, c.cur, c.scale, near, loose, label)
                    yield kind, _Seen(words, above - words, label, _level(typed).strip(), value, c.raw, step, unit, cur, when, i, r["no"], label, part=part)
                    continue
                told = _prose(typed, comma, loose, near=[_Heading("", words, ser.unit, ser.cur, ser.scale, when)])
                for x in told:
                    x.row, x.col, x.label = i, r["no"], label
                    yield kind, x
                if told or not r["seen"]:
                    continue
            f = _format(label_code or r["code"])
            if whole > 1 and not f.unit:
                f = _Format("%", "", 0.0, max(0, _digits_after(v) - 2), 0.01)
            shown, raw, step = _formatted(v, f)
            if f.places is None and raw == int(raw) and fine:    # a 3 beside 2.35 in a chart is 3.00, and not a rounded 2.71
                step = min(step, 10.0 ** -max(0, min(fine) + (_digits_after(raw) - _digits_after(v))))
            if on and label_code and f.places is not None:
                step = max(step, 10.0 ** -f.places)              # what is read is what the label says
            elif f.places is not None:
                shown = _formatted(v, _Format(f.unit, f.cur, f.scale, max(f.places, _digits_after(raw)), f.by, "", f.commas))[0]
            # "Sales (EUR m) and margin" over the dots does not say which of the two an axis is: it may be traced, and proves nothing wrong
            value, step, unit, cur = _priced(raw, step, f.unit, f.cur, f.scale, near, [] if unsaid else loose, label)
            yield kind, _Seen(words, above - words, label, shown, value, raw, step, unit, cur, when, i, r["no"], label, part=part, end="aside" if unsaid else "")
            if flat:
                break


# ---- what the sources say
_BOOK_MAX, _TEXT_MAX, _PAGES_MAX = 260_000_000, 20_000_000, 400          # bytes of XML, letters, pages: about ten seconds of reading each
_BOOK_ALL = 4_000_000                                             # a sheet up to this many bytes gives every figure, a larger one the rows the deck speaks of
_TEXT_KIND, _PAGE_KIND = {".md", ".markdown", ".txt", ".text", ""}, {".html", ".htm", ".xhtml"}
_MADE_BY_HAND = etree.XMLParser(resolve_entities=False, no_network=True)


class _Unread(Exception):
    """A source that cannot be used in full, with the reason in words that follow its name: "is empty"."""


@dataclass
class _Need:
    """What a deck speaks of: from a sheet of a hundred thousand rows only those rows are taken."""
    words: frozenset
    periods: frozenset

    def wants(self, texts):
        words = _words_in(_level(" ".join(texts)))
        both = words & self.words
        if any(len(w) > 1 and any(c.isdigit() for c in w) and not re.fullmatch(_YEAR, w) for w in words - both):
            return False                                         # "Account 000417, North": the deck speaks of accounts and of the North, and not of this one
        return bool(both) and (2 * len(both) > len(words) or any(any(c.isdigit() for c in w) and len(w) > 1 for w in both))


def _need_of(items):
    return _Need(frozenset().union(*(x.words | x.more for x in items)), frozenset(x.period for x in items if x.period))


_BOOKS = []                                                      # while save() checks: [{path: what _open_book gave}]


def _book_of(path):
    """(what _open_book gives, what to leave it with). Two checks of one save() read a workbook, and it is opened once."""
    if not _BOOKS:
        got = _open_book(path)
        return got, got[0]
    if str(path) not in _BOOKS[-1]:
        _BOOKS[-1][str(path)] = _open_book(path)
    return _BOOKS[-1][str(path)], contextlib.nullcontext()


@contextlib.contextmanager
def _books_open():
    _BOOKS.append({})
    try:
        yield
    finally:
        for got in _BOOKS.pop().values():
            got[0].close()


def _open_book(path):
    """(zip file, [(sheet name, its part, bytes, whether it is hidden)], shared strings, [number format of each style], first day of the calendar)."""
    import zipfile
    with open(path, "rb") as f:
        start = f.read(8)
    if start.startswith(b"\xd0\xcf\x11\xe0"):
        raise _Unread("is locked with a password or in an old format")
    try:
        z = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError):
        raise _Unread("is damaged or not a workbook") from None

    def part(name):
        return etree.fromstring(z.read(name), _MADE_BY_HAND)

    def beside(base, target):
        import posixpath
        return target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join(posixpath.dirname(base), target))
    try:
        names = {n.lower(): n for n in z.namelist()}
        main = next((beside("", r.get("Target")) for r in part("_rels/.rels") if (r.get("Type") or "").endswith("/officeDocument")), "xl/workbook.xml")
        rels = {r.get("Id"): (r.get("Type") or "", beside(main, r.get("Target") or "")) for r in part(re.sub(r"([^/]+)$", r"_rels/\1.rels", main))}
        book, sheets = part(main), []
        for s in book.iterfind("{*}sheets/{*}sheet"):
            kind, target = rels.get(next((v for k, v in s.attrib.items() if k.endswith("}id")), ""), ("", ""))
            if kind.endswith("/worksheet") and target.lower() in names:
                sheets.append((s.get("name") or "", names[target.lower()], z.getinfo(names[target.lower()]).file_size, s.get("state") in ("hidden", "veryHidden")))
        pr = book.find("{*}workbookPr")
        base = dt.date(1904, 1, 1) if pr is not None and pr.get("date1904") in ("1", "true") else dt.date(1899, 12, 30)
        codes, styles = {}, []
        for kind, target in rels.values():
            if kind.endswith("/styles") and target.lower() in names:
                tree = part(names[target.lower()])
                codes = {int(x.get("numFmtId")): x.get("formatCode") or "" for x in tree.iterfind("{*}numFmts/{*}numFmt")}
                styles = [int(x.get("numFmtId") or 0) for x in tree.iterfind("{*}cellXfs/{*}xf")]
        strings = []
        for kind, target in rels.values():
            if kind.endswith("/sharedStrings") and target.lower() in names:
                if z.getinfo(names[target.lower()]).file_size > _BOOK_MAX:
                    raise _Unread("is too large to be read here")
                with z.open(names[target.lower()]) as f:
                    for _, si in etree.iterparse(f, tag="{*}si", resolve_entities=False, no_network=True, huge_tree=True):
                        strings.append(_rich(si))
                        _let_go(si)
    except _Unread:
        z.close()
        raise
    except Exception:                                            # any part missing, cut short or not XML
        z.close()
        raise _Unread("is damaged or not a workbook") from None
    return z, sheets, strings, [codes.get(i) or _BUILT_IN.get(i, "General") for i in styles], base


_BUILT_IN = {1: "0", 2: "0.00", 3: "#,##0", 4: "#,##0.00", 9: "0%", 10: "0.00%", 11: "0.00E+00", 14: "yyyy-mm-dd", 15: "d-mmm-yy", 16: "d-mmm", 17: "mmm-yy", 18: "h:mm", 19: "h:mm", 20: "h:mm",
             21: "h:mm", 22: "yyyy-mm-dd h:mm", 37: "#,##0", 38: "#,##0", 39: "#,##0.00", 40: "#,##0.00", 41: "#,##0", 42: "#,##0", 43: "#,##0.00", 44: "#,##0.00", 45: "mm:ss", 46: "h:mm:ss", 47: "mm:ss"}


def _rich(el):
    """The words of a cell without the reading aid some languages add above them."""
    if len(el) == 1 and not len(el[0]):
        return el[0].text or ""
    out = ""
    for t in el.iter("{*}t"):
        if etree.QName(t.getparent()).localname != "rPh":
            up = t.getparent().find("{*}rPr/{*}vertAlign")
            out += _raised(t.text or "", out) if up is not None and up.get("val") == "superscript" else t.text or ""
    return out


def _let_go(el):
    el.clear()
    while el.getprevious() is not None:
        del el.getparent()[0]


_COLS = {}


def _col_no(letters):
    n = _COLS.get(letters)
    if n is None:
        n = 0
        for c in letters:
            n = n * 26 + ord(c) - 64
        _COLS[letters] = n = n - 1
    return n


def _col_name(n):
    s, n = "", n + 1
    while n:
        n, k = divmod(n - 1, 26)
        s = chr(65 + k) + s
    return s


def _sheet_rows(z, part, strings, wants=None):
    """(row number, [(column, type, value as it is written, style, holds a formula)]) of a sheet, read as a stream. wants: a test on the words
    of a row; one that fails it is passed over before its numbers are looked at."""
    known, no = {}, 0
    with z.open(part) as f:
        for _, row in etree.iterparse(f, tag="{*}row", resolve_entities=False, no_network=True, huge_tree=True):
            ref = row.get("r")
            no = int(ref) if ref else no + 1
            if wants is not None and no > 60:
                texts, plain = [], 0
                for c in row:
                    t = c.get("t")
                    if t == "s":
                        try:
                            texts.append(strings[int(c[-1].text)])
                        except (IndexError, TypeError, ValueError):
                            pass
                    elif t == "inlineStr":
                        texts.append(_rich(c[-1]) if len(c) else "")
                    elif t is None or t == "n":
                        plain += len(c) > 0
                    elif t == "str":
                        texts.append(c[-1].text or "" if len(c) else "")
                if plain and texts:                              # a row without a number may be a heading: it is kept
                    key = texts[0] if len(texts) == 1 else tuple(texts)
                    ok = known.get(key)
                    if ok is None:
                        ok = wants([x for x in texts if len(x) <= 90])
                        if len(known) < 300_000:
                            known[key] = ok
                    if not ok:
                        _let_go(row)
                        continue
            cells, at, digits = [], -1, len(str(no))
            for c in row:
                ref = c.get("r")
                at = _col_no(ref[:-digits]) if ref else at + 1
                t, value, formula = c.get("t") or "n", None, False
                for x in c:
                    tag = x.tag[-2:]
                    if tag == "}v":
                        value = x.text
                    elif tag == "}f":
                        formula = True
                    elif tag == "is":
                        value = _rich(x)
                if t == "s" and value is not None:
                    try:
                        value = strings[int(value)]
                    except (IndexError, ValueError):
                        value = None
                cells.append((at, t, value, int(c.get("s") or 0), formula))
            _let_go(row)
            yield no, cells


_HIDDEN = " (hidden sheet)"                                       # behind the place of a fact, so that whoever reads the place reads this too
_NO_SHEET_NAME = re.compile(r"(?i)(?:sheet|tabelle|feuil(?:le)?|hoja|foglio|blad|ورقة|data|export)[\s_]?\d*")


def _book_facts(path, need):
    (z, sheets, strings, styles, base), over = _book_of(path)
    forms, out, bare, left = [_format(c) for c in styles], [], [], []
    with over:
        budget = _BOOK_MAX
        for sheet, part, size, hidden in sorted(sheets, key=lambda s: (s[3], s[2])):         # the small ones first: a summary is worth more than its postings. What a reader can't see comes last
            if size > budget:
                left.append(sheet)
                continue
            budget -= size
            wants = need.wants if need is not None and size > _BOOK_ALL else None
            kept = {}                                            # {cell: how many times more is stored than its format shows}

            def rows(part=part, wants=wants, sheet=sheet, kept=kept):
                times = {}
                for no, cells in _sheet_rows(z, part, strings, wants):
                    got = {}
                    for col, t, value, style, formula in cells:
                        f = forms[style] if style < len(forms) else _FORMAT_PLAIN
                        if value is None or value == "":
                            if formula and t != "str":           # a program wrote it and nobody opened it
                                bare.append(sheet)
                            continue
                        if t == "n":
                            try:
                                v = float(value)
                            except ValueError:
                                continue
                            if f.date:
                                said = _date_said(v, f.date, base)
                                got[col] = _Cell("p", said, (base + dt.timedelta(days=int(v))).day if f.date == "ymd" else 0.0, period=said) if said else None
                                continue
                            shown, raw, step = _formatted(v, f)
                            if f.by >= 1000:
                                kept[no, col] = f.by
                            year = v == int(v) and 1900 <= v <= 2100 and not (f.unit or f.cur or f.scale or f.places)
                            got[col] = _Cell("n", str(int(v)) if year else shown, raw, step, f.unit, f.cur, f.scale, str(int(v)) if year else "")
                        elif t == "d":
                            got[col] = _Cell("p", value[:10], period=value[:7])
                        elif t in ("s", "str", "inlineStr"):
                            got[col] = _cell_of(value, 0, True) if value.strip() else None
                    if wants is not None and no > 60:            # postings: one label over and over says nothing about a single figure
                        key = tuple(c.text for c in got.values() if c is not None and c.kind != "n")
                        times[key] = times.get(key, 0) + 1
                        if times[key] > 12:
                            continue
                    yield no, got
            joined = {}
            if size <= _BOOK_ALL:
                for a, top, b, end in re.findall(rb'mergeCell [^>]*?ref="([A-Z]+)(\d+):([A-Z]+)(\d+)"', z.read(part)):
                    if int(top) < int(end) < int(top) + 500:
                        joined.update({(r, _col_no(a.decode())): int(top) for r in range(int(top) + 1, int(end) + 1)})
            try:
                for x in _grid(_joined_down(rows(), joined) if joined else rows(), "" if _NO_SHEET_NAME.fullmatch(sheet) or re.fullmatch(r"\w", sheet) else sheet):
                    when = f", {x.period}" if x.period and x.period not in x.label else ""
                    if (x.row, x.col) in kept and x.value == x.raw:          # "#,##0," shows 231 for 231,000, and no heading says thousands
                        x.value, x.step = x.raw * kept[x.row, x.col], x.step * kept[x.row, x.col]
                    out.append(_Fact("", f"{sheet}!{_col_name(x.col)}{x.row}{_HIDDEN * hidden}", f"{x.label}{when}: {x.shown}".lstrip(", :"), x.words, x.value, x.step, x.unit, x.cur, x.period, x.raw, x.more, x.label, x.shown, x.end, x.names, x.row, x.col, x.parts))
            except _Unread:
                raise
            except Exception:                                    # cut short in the middle: nothing of a damaged file is used
                raise _Unread("is damaged or not a workbook") from None
    if left:
        return out, f"is too large to be read in full: {', '.join(left[:3])} {'was' if len(left) == 1 else 'were'} left out", False
    if bare:
        return out, f"holds formulas without stored results ({', '.join(dict.fromkeys(bare[:50]))}): open and save it in Excel once", False
    return out, "", True


_FORMAT_PLAIN = _Format()


def _decoded(path):
    with open(path, "rb") as f:
        data = f.read(4 * _TEXT_MAX + 1)
    if len(data) > 4 * _TEXT_MAX:
        raise _Unread("is too large to be read here")
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = data.decode("utf-16", errors="replace")
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252", errors="replace")       # Excel's own CSV in Western Europe
    if text.count("\0") > 3:
        raise _Unread("is damaged or not a text file")
    if len(text) > _TEXT_MAX:
        raise _Unread("is too large to be read here")
    return text


def _mail(path):
    """(what a saved mail says, whether that is a web page). Its attachments are files of their own."""
    import email
    import email.policy
    with open(path, "rb") as f:
        data = f.read(4 * _TEXT_MAX + 1)
    if len(data) > 4 * _TEXT_MAX:
        raise _Unread("is too large to be read here")
    body = email.message_from_bytes(data, policy=email.policy.default).get_body(("plain", "html"))
    return (body.get_content(), body.get_content_subtype() == "html") if body else ("", False)


def _fact(x, place, quote=""):
    return _Fact("", place, (quote or x.quote).strip()[:240], x.words, x.value, x.step, x.unit, x.cur, x.period, x.raw, x.more, x.label, x.shown, x.end, x.names, x.row, x.col if x.shown not in x.label or not re.search(r"(?<![\w.,])" + re.escape(x.shown) + r"(?!\w|[.,]\d)", x.label) else -1, x.parts)


def _both_ways(facts, comma):
    """12.400 in a file that says nowhere how it writes numbers is twelve or twelve thousand: a slide may mean either, and as the two
    differ neither says anything about another figure."""
    return facts if comma != 3 else facts + [replace(f, value=f.value * 1000, raw=f.raw * 1000, step=f.step * 1000) for f in facts if _POINT_AND_THREE.search(_level(f.shown))]


def _csv_facts(text, tab, need=None):
    import csv
    import io
    if len(text) > 200_000 and not re.search(r"[^\W\d_]{2}", text):          # any figure at all is somewhere in it
        return [], "holds only numbers without a name, so no figure was traced to it", True
    head = [line for line in text.splitlines()[:40] if line.strip()]
    mark = "\t" if tab else max(";\t|,", key=lambda c: (min((line.count(c) for line in head[1:6] or head), default=0) > 0, sum(line.count(c) for line in head)) if c != "," else (any("," in x for x in head), 0))
    old = csv.field_size_limit(10_000_000)
    try:
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=mark)
        lines, at = [], 0
        for row in reader:
            lines.append((at + 1, row))
            at = reader.line_num
    except csv.Error:
        raise _Unread("is damaged or not a table") from None
    finally:
        csv.field_size_limit(old)
    comma = _comma_locale("\n".join(c for _, row in lines[:3000] for c in row), mark == ";")
    if need is not None and len(lines) > 5000:                   # as in a large workbook: the rows the deck speaks of
        known, kept = {}, lines[:60]
        for no, row in lines[60:]:
            key = tuple(c for c in row if len(c) <= 90 and re.search(r"[^\W\d_]", c))
            if key and key not in known:
                known[key] = 0 if need.wants(key) else 99
            if not key or known[key] < 12:                       # one label over and over says nothing about a single figure
                known[key] = known.get(key, 0) + bool(key)
                kept.append((no, row))
        lines = kept
    rows = ((no, {i: _cell_of(c, comma, True) for i, c in enumerate(row)}) for no, row in lines)
    return _both_ways([_fact(x, f"line {x.row}") for x in _grid(rows, "", comma)], comma)


_WIDE_GAP = re.compile(r"\t+| {2,}")


def _laid_out(lines, comma):
    """[(line number, {column: _Cell})] of lines whose cells stand at places ([(from, to, text)]): a cell belongs to the column it stands under."""
    widest = max((cells for _, cells in lines), key=len)
    cols = [(a, b) for a, b, _ in widest]
    out = []
    for no, cells in lines:
        got = {}
        for a, b, text in cells:
            k = min(range(len(cols)), key=lambda i: (max(0, max(a, cols[i][0]) - min(b, cols[i][1])), min(abs(a - cols[i][0]), abs(b - cols[i][1]), abs(a + b - sum(cols[i])) / 2)))
            got[k] = f"{got[k]} {text}" if k in got else text
        out.append((no, {k: _cell_of(t, comma) for k, t in got.items()}))
    return out


def _text_facts(text, place="line {}", title="", need=None):
    """Facts of plain text or Markdown: sentences, lists under a line that ends in a colon, tables with bars or wide gaps."""
    comma, lines, out = _comma_locale(text), re.split(r"\r\n|[\n\r\v\f]", text), []
    first = next((x for x in lines if x.strip()), "")
    over = [_heading(re.sub(r"^\s*#+\s*", "", first))] if len(first) <= 90 and not _prose(first, comma) else [_heading(title)] if title else []
    section, lead, i = [], [], 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if not line.strip():
            continue
        if need is not None and len(text) > 400_000 and "|" not in line and not line.lstrip().startswith("#") and not _words_in(_level(line[:3000])) & need.words:
            continue                                             # a long report: the lines the deck speaks of
        if line.count("|") >= 2 or line.strip().startswith("|"):
            block = [(i, line)]
            while i < len(lines) and "|" in lines[i]:
                i += 1
                block.append((i, lines[i - 1]))
            rows = [(no, {k: _cell_of(c.strip().strip("*_`"), comma) for k, c in enumerate(x.strip().strip("|").split("|"))}) for no, x in block if not re.fullmatch(r"[\s|:-]+", x)]
            out += [_fact(x, place.format(x.row), lines[x.row - 1]) for x in _grid(rows, ", ".join(h.text for h in [*over, *section, *lead]), comma)]
            lead = []
            continue
        if _WIDE_GAP.search(line.strip()):
            j, block = i - 1, []
            while j < len(lines) and _WIDE_GAP.search(lines[j].strip()):
                x = lines[j].expandtabs(8) if "\t" not in lines[j].strip() else lines[j]
                if "\t" in x:
                    block.append((j + 1, [(2 * k, 2 * k + 1, c.strip()) for k, c in enumerate(x.split("\t")) if c.strip()]))
                else:
                    block.append((j + 1, [(m.start(), m.end(), m[0]) for m in re.finditer(r"\S+(?: \S+)*", x)]))
                j += 1
            if len(block) > 1:
                i = j
                out += [_fact(x, place.format(x.row), lines[x.row - 1]) for x in _grid(_laid_out(block, comma), ", ".join(h.text for h in [*over, *section, *lead]), comma)]
                lead = []
                continue
        if re.match(r"\s{0,3}#{1,6}\s", line):
            section, lead = [_heading(re.sub(r"^\s*#+\s*", "", line))], []
        got = _prose(re.sub(r"^\s*#+\s*|[*_`]{2}|`", "", line), comma, [*over, *section], lead)
        out += [_fact(x, place.format(i)) for x in got]
        if line.strip().endswith((":", "：")):
            lead = [_heading(re.sub(r"[*_`#]", "", line).strip().rstrip(":："))]
        elif not re.match(r"\s*(?:[-*•–]|\d{1,2}[.)])\s", line) and not (got and len(line) < 60):
            lead = []
    return _both_ways(out, comma)


def _docx_facts(path):
    import docx
    body = docx.Document(str(path)).element.body
    w = "{" + body.nsmap["w"] + "}"

    def said(el):
        out = ""
        for x in el.iter(w + "t", w + "tab", w + "br"):
            up = x.getparent().find(f"{w}rPr/{w}vertAlign") if x.tag == w + "t" else None
            out += "\t" if x.tag == w + "tab" else "\n" if x.tag == w + "br" else _raised(x.text or "", out) if up is not None and up.get(w + "val") == "superscript" else x.text or ""
        return _TYPED_MARK.sub("", out)
    comma, out, section, lead, tables, pars = _comma_locale("\n".join(said(p) for p in body.iter(w + "p"))), [], [], [], 0, 0
    if not said(body).strip():
        raise _Unread("holds no text that can be read")

    def table(t):
        rows, joined = [], {}
        for r, tr in enumerate(t.iterchildren(w + "tr"), 1):
            cells, k = {}, 0
            for tc in tr.iterchildren(w + "tc"):
                span, merged = tc.find(f"{w}tcPr/{w}gridSpan"), tc.find(f"{w}tcPr/{w}vMerge")
                if merged is None or merged.get(w + "val") == "restart":
                    cells[k] = _cell_of(" ".join(said(p) for p in tc.iterchildren(w + "p")), comma)
                else:
                    joined[r, k] = joined.get((r - 1, k), r - 1)
                k += int(span.get(w + "val") or 1) if span is not None else 1
            rows.append((r, cells))
        return list(_joined_down(rows, joined))
    for el in body.iter(w + "p", w + "tbl"):
        if el.tag == w + "tbl":
            tables += 1
            title = ", ".join(h.text for h in [*section, *lead])
            out += [_fact(x, f"table {tables}, row {x.row}") for x in _grid(table(el), title, comma)]
            continue
        if any(a.tag == w + "tbl" for a in el.iterancestors()):
            continue
        pars, text = pars + 1, said(el)
        if not text.strip():
            continue
        style = el.find(f"{w}pPr/{w}pStyle")
        if style is not None and re.match(r"(?i)heading|title|berschrift|titre", style.get(w + "val") or ""):
            section, lead = [_heading(text)], []
        got = _prose(text, comma, section, lead)
        out += [_fact(x, f"paragraph {pars}") for x in got]
        if text.strip().endswith((":", "：")) or len(text) <= 90 and not got:
            lead_line = _heading(text.strip().rstrip(":："))
            lead = [lead_line] if text.strip().endswith((":", "：")) else lead
            section = section if text.strip().endswith((":", "：")) or section else [lead_line]
        elif el.find(f"{w}pPr/{w}numPr") is None and not (got and len(text) < 60):
            lead = []
    return _both_ways(out, comma)


def _pptx_facts(path):
    prs = Presentation(str(path))
    out = [_Fact("", f"slide {x.slide}, {x.where}", f"{x.label}{f', {x.period}' if x.period and x.period not in x.label else ''}: {x.shown}".lstrip(", :"), x.words, x.value, x.step, x.unit, x.cur, x.period,
                 x.raw, x.more, x.label, x.shown, x.end) for x in _slide_items(prs)]
    for n, s in enumerate(prs.slides, 1):
        if s.has_notes_slide and s.notes_slide.notes_text_frame is not None:
            text = s.notes_slide.notes_text_frame.text
            out += [_fact(x, f"slide {n}, notes") for line in text.split("\n") for x in _prose(line, _comma_locale(text))]
    if not out and not any(_text_of(x).strip() or x._element.tag.endswith("}graphicFrame") for s in prs.slides for x, _ in _slide_shapes(s.shapes)):
        raise _Unread("holds no text that can be read")
    return out


def _pdf_lines(page):
    """[[(from, to, text)]] of a page: pieces of one line with a gap between them are cells of a table."""
    text = page.get_textpage()
    try:
        rects = [(*text.get_rect(i),) for i in range(text.count_rects())]
        pieces = [(x0, x1, y0, y1, text.get_text_bounded(x0, y0, x1, y1).replace("\r\n", " ").strip()) for x0, y0, x1, y1 in rects]
    finally:
        text.close()
    lines = []
    for x0, x1, y0, y1, t in sorted((p for p in pieces if p[4]), key=lambda p: (-(p[2] + p[3]) / 2, p[0])):
        mid, high = (y0 + y1) / 2, max(1.0, y1 - y0)
        if lines and abs(lines[-1][0] - mid) < 0.5 * max(high, lines[-1][1]):
            lines[-1][2].append((x0, x1, t))
        else:
            lines.append((mid, high, [(x0, x1, t)]))
    out = []
    for _, high, parts in lines:
        cells = []
        for x0, x1, t in sorted(parts):
            gap = x0 - cells[-1][1] if cells else 0
            if cells and gap < 0.9 * high:
                a, b, before = cells[-1]
                cells[-1] = (a, max(b, x1), before + (" " if gap > 0.12 * high else "") + t)
            else:
                cells.append((x0, x1, t))
        out.append(cells)
    return out


def _pdf_facts(path):
    import pypdfium2 as pdfium
    try:
        doc = pdfium.PdfDocument(str(path))
    except pdfium.PdfiumError as e:
        raise _Unread("is locked with a password" if "assword" in str(e) else "is damaged or not a PDF") from None
    try:
        if len(doc) > _PAGES_MAX:
            raise _Unread(f"has {len(doc)} pages, too many to be read here")
        pages = []
        for n in range(len(doc)):
            page = doc[n]
            try:
                pages.append(_pdf_lines(page))
            finally:
                page.close()
    finally:
        doc.close()
    if not any(pages):
        raise _Unread("holds no text that can be read, as a scan does")
    comma, out, section = _comma_locale("\n".join(t for lines in pages for cells in lines for *_, t in cells)), [], []
    for n, lines in enumerate(pages, 1):
        i = 0
        while i < len(lines):
            j = i
            while j < len(lines) and (len(lines[j]) > 1 or j > i and j + 1 < len(lines) and len(lines[j + 1]) > 1 and len(lines[j][0][2]) < 60):
                j += 1
            if j - i > 1:
                title = lines[i - 1][0][2] if i and len(lines[i - 1]) == 1 and len(lines[i - 1][0][2]) <= 120 else ""
                block = _laid_out(list(enumerate(lines[i:j], 1)), comma)
                out += [_fact(x, f"page {n}") for x in _grid(block, title, comma)]
                i = j
                continue
            words = [" ".join(t for *_, t in lines[i])]
            while i + 1 < len(lines) and len(lines[i + 1]) == 1 and not re.search(r"[.!?:;]\s*$", words[-1]) and len(words[-1]) > 45:
                i += 1                                           # a sentence runs on in the next line
                words.append(lines[i][0][2])
            i += 1
            text = " ".join(words)
            got = _prose(text, comma, section)
            section = [_heading(text)] if not got and len(text) <= 80 else section
            out += [_fact(x, f"page {n}") for x in got]
    out = _both_ways(out, comma)
    empty = [n for n, lines in enumerate(pages, 1) if not lines]
    if len(empty) * 4 > len(pages):                              # some pages are pictures: what is found holds, what is missing proves nothing
        return out, f"has pages without text that can be read ({', '.join(map(str, empty[:5]))}{', ..' * (len(empty) > 5)})", True
    return out


def _html_facts(text):
    from lxml import html
    try:
        root = html.document_fromstring(text.encode("utf-8"), parser=html.HTMLParser(encoding="utf-8", no_network=True, huge_tree=True))
    except (etree.ParserError, etree.XMLSyntaxError, ValueError):
        raise _Unread("is damaged or not a web page") from None
    for x in list(root.iter("script", "style", "noscript", "template", "svg")):
        x.drop_tree()
    for x in list(root.iter("sup")):
        last = x.getprevious()
        x.text = _raised(x.text_content(), (last.tail if last is not None else x.getparent().text) or "")
        for c in list(x):
            x.remove(c)
    comma, out, tables, section, lead = _comma_locale(root.text_content()), [], 0, [], []
    blocks = {"p", "li", "h1", "h2", "h3", "h4", "h5", "h6", "div", "td", "th", "dd", "dt", "blockquote", "figcaption", "caption", "section", "article", "body", "pre", "span", "main", "table", "ul", "ol"}

    def own_text(el):
        bits = [el.text or ""]
        for c in el:
            if isinstance(c.tag, str) and (c.tag not in blocks or c.tag == "span"):
                bits.append("\n" if c.tag == "br" else own_text(c))
            bits.append(c.tail or "")
        return "".join(bits)
    for el in root.iter():
        if not isinstance(el.tag, str) or el.tag not in blocks or el.tag == "span":
            continue
        if el.tag == "table":
            if el.find(".//table") is not None:
                continue                                         # a table that only lays out the page
            tables, rows, below, joined = tables + 1, [], {}, {}
            for r, tr in enumerate(el.iter("tr"), 1):
                cells, k = {}, 0
                for td in tr.iterchildren("td", "th"):
                    while below.get(k, 0) > r:
                        k += 1
                    cells[k] = _cell_of(" ".join(td.text_content().split()), comma)
                    wide, deep = (int(re.sub(r"\D", "", td.get(a) or "") or 1) for a in ("colspan", "rowspan"))
                    joined.update({(q, k): r for q in range(r + 1, r + min(deep, 200))})
                    for q in range(k, k + min(wide, 200)):
                        below[q] = r + deep
                    k += wide
                rows.append((r, cells))
            title = el.find("caption")
            title = title.text_content() if title is not None else ", ".join(h.text for h in [*section, *lead])
            out += [_fact(x, f"table {tables}, row {x.row}") for x in _grid(_joined_down(rows, joined), title, comma)]
            continue
        if any(isinstance(a.tag, str) and a.tag == "table" and a.find(".//table") is None for a in el.iterancestors()):
            continue
        said = "\n".join(" ".join(x.split()) for x in own_text(el).split("\n")).strip()
        if not said:
            continue
        if re.fullmatch(r"h\d", el.tag):
            section, lead = [_heading(said)], []
        out += [_fact(x, f'under "{section[0].text[:60]}"' if section else "the page") for x in _prose(said, comma, section, lead if el.tag == "li" else [])]
        if el.tag != "li":
            lead = [_heading(said.rstrip(":"))] if said.endswith(":") and len(said) < 140 else []
    if not root.text_content().strip():
        raise _Unread("holds no text that can be read")
    return _both_ways(out, comma)


_AS_IT_WAS = re.compile(r"(?i)(?<!\w)(?:actuals?|ist|istwerte|réel|réalisé|réalisation|(?:ال)?فعلي)(?!\w)")


def _called_by(text):
    """The words of a name, and "actual", which is no word of a figure anywhere else."""
    return _words_in(text) | ({"actual"} if _AS_IT_WAS.search(text) else set())


def _named_apart(facts):
    """alder.csv beside boreal.csv, budget.csv beside actual.csv, 2024.csv beside 2025.csv, or sheets like that: the rows are called the same,
    and only the name of the file or the sheet says whose they are. That name is added to each of their facts, a year as their time.
    Returns {table: (its own words, the words of the others)}."""
    names, rows, over = {}, {}, {}
    for f in facts:
        if f.col >= 0:
            at = _sheet_of(f)
            over[at] = over[at] & f.more if at in over else f.more          # what stands over the whole table: "Boreal SpA, EUR m"
            names.setdefault(at, set()).add((f.words, f.period, f.col)) if len(names.get(at, ())) < 400 else None
    if not 1 < len(names) < 400:
        return {}
    for at, keys in names.items():
        for k in keys:
            rows.setdefault(k[:2], set()).add(at)
    sheets = collections.Counter(file for file, _ in names)
    alike, out = {}, {}
    for at, keys in names.items():
        many = collections.Counter(o for k in keys for o in rows[k[:2]] if o != at)
        alike[at] = frozenset(o for o, n in many.items() if 2 * n >= min(len(keys), len(names[o])))

    def called(at):
        file, sheet = at
        stem = re.sub(r"\.\w+$", "", re.split(r"[\\/]", file)[-1])
        return re.sub(r"[_-]+", " ", f"{stem} {sheet.rstrip('!') if sheet.endswith('!') else ''}")
    said = {at: _level(called(at)) for at in names}
    for at, others in alike.items():
        others = [o for o in others if o[0] != at[0] or sheets[at[0]] > 1]
        if not others:
            continue
        whose = {o: _called_by(said[o]) | over[o] for o in (at, *others)}
        mine, theirs = whose[at], frozenset().union(*(whose[o] for o in others))
        shared = frozenset.intersection(*whose.values())
        when = {o: {p[2] for p in _periods_in(said[o])} for o in (at, *others)}
        year = next(iter(when[at])) if len(when[at]) == 1 and all(len(w) == 1 for w in when.values()) and len(set.union(*when.values())) == len(when) else ""
        out[at] = frozenset(w for w in mine - shared if not w.isdigit()), frozenset(w for w in theirs - mine if not w.isdigit()), year
    for f in facts:
        got = out.get(_sheet_of(f)) if f.col >= 0 else None
        if got:
            f.more = f.more | got[0]
            f.period = f.period or got[2]
    return {at: got[:2] for at, got in out.items() if got[1]}


def _facts(source, need=None):
    """([_Fact], why the source cannot be used in full or "", whether it may say that a figure differs from it). Never raises for a bad file:
    one that is damaged, locked, empty or too large gives a reason, and nothing of a file cut short is used."""
    from pathlib import Path
    _PASSED.long = False
    try:
        if source.text is not None and not source.path:
            got, at = [], 0
            for part in source.text.split("\f") if source.kind == "chat" else [source.text]:          # each message on its own: the first line of one is no heading over the next
                more = _text_facts(part, "{}")
                for x in more:
                    x.place = f"{'the chat, ' if source.kind == 'chat' else ''}line {at + int(x.place)}"
                got, at = got + more, at + part.count("\n")
        else:
            got = _file_facts(Path(source.path or source.name), need)
        facts, why, sure = got if isinstance(got, tuple) else (got, "", True)
    except _Unread as e:
        return [], str(e), False
    except FileNotFoundError:
        return [], "can't be found", False
    except PermissionError:
        return [], "can't be opened: it is locked or open in another program", False
    except Exception as e:                                       # a file no reader expected: named, never a silent gap
        return [], f"can't be read ({type(e).__name__})", False
    if _PASSED.long:
        why, sure = why or f"has a cell of more than {_CELL_MAX:,} letters, which was not read: perhaps a quotation mark that is never closed", False
    for x in facts:
        x.file = source.name
    return facts, why, sure and source.accuse and source.kind not in ("chat", "web", "ocr")


def _file_facts(p, need):
    import zipfile
    st, suf = p.stat(), p.suffix.lower()
    if p.is_dir():
        raise _Unread("is a folder")
    if getattr(st, "st_file_attributes", 0) & 0x441000 or getattr(st, "st_flags", 0) & 0x40000000:
        raise _Unread("is still in the cloud and not on this computer")
    if not st.st_size:
        raise _Unread("is empty")
    if suf in (".xlsx", ".xlsm", ".xltx", ".xltm") or suf == ".xls" and zipfile.is_zipfile(p):          # many programs call an .xlsx so
        return _book_facts(p, need)
    if suf in (".docx", ".pptx", ".docm", ".pptm"):
        if not zipfile.is_zipfile(p):
            with p.open("rb") as f:
                old = f.read(4) == b"\xd0\xcf\x11\xe0"
            raise _Unread("is locked with a password or in an old format" if old else f"is damaged or not a {'Word' if suf[1] == 'd' else 'PowerPoint'} file")
        try:
            return (_docx_facts if suf[1] == "d" else _pptx_facts)(p)
        except (KeyError, ValueError, etree.XMLSyntaxError, zipfile.BadZipFile):
            raise _Unread(f"is damaged or not a {'Word' if suf[1] == 'd' else 'PowerPoint'} file") from None
    if suf == ".pdf":
        return _pdf_facts(p)
    if suf in (".csv", ".tsv") or suf in _TEXT_KIND or suf in _PAGE_KIND:
        text = _decoded(p)
        if not text.strip():
            raise _Unread("is empty")
        return _csv_facts(text, suf == ".tsv", need) if suf in (".csv", ".tsv") else _html_facts(text) if suf in _PAGE_KIND else _text_facts(text, need=need)
    if suf == ".json":
        return _json_facts(_decoded(p))
    if suf == ".eml":
        text, page = _mail(p)
        if text.strip():                                         # one that holds only attachments has nothing to read here
            return _html_facts(text) if page else _text_facts(text, need=need)
    raise _Unread("is of a kind that can't be read here")


def _json_facts(text):
    import json
    try:
        data = json.loads(text)
    except ValueError:
        raise _Unread("is damaged or not JSON") from None
    out, comma = [], 0

    def cell(v):
        return None if v is None or isinstance(v, bool) else _cell_of(repr(v) if isinstance(v, float) else str(v), comma, True)

    def walk(v, path):
        if isinstance(v, dict):
            flat = {k: x for k, x in v.items() if not isinstance(x, (dict, list))}
            out.extend(_fact(x, ".".join(path) or "top level") for x in _grid([(i, {0: _Cell("t", str(k)), 1: cell(x)}) for i, (k, x) in enumerate(flat.items())], " ".join(path), comma))
            for k, x in v.items():
                walk(x, [*path, str(k)]) if isinstance(x, (dict, list)) else None
        elif v and all(isinstance(x, dict) for x in v):
            keys = list(dict.fromkeys(k for x in v for k in x))
            rows = [(0, {i: _Cell("t", str(k)) for i, k in enumerate(keys)}), *((n, {i: cell(x.get(k)) if not isinstance(x.get(k), (dict, list)) else None for i, k in enumerate(keys)}) for n, x in enumerate(v, 1))]
            out.extend(_fact(x, f"{'.'.join(path) or 'list'}, entry {x.row}") for x in _grid(rows, " ".join(path), comma))
    try:
        walk(data, []) if isinstance(data, (dict, list)) else None
    except RecursionError:
        raise _Unread("is nested too deeply to be read here") from None
    return out


# ---- the two sides held against each other
_WORTH = {"month": ("time", 1.0), "year": ("time", 12.0), "week": ("time", 12 / 52.18), "day": ("time", 12 / 365.25), "hour": ("time", 12 / 8766), "minute": ("time", 12 / 525960),
          "kg": ("mass", 1.0), "tonne": ("mass", 1e3), "kilotonne": ("mass", 1e6), "kwh": ("energy", 1.0), "mwh": ("energy", 1e3), "gwh": ("energy", 1e6), "twh": ("energy", 1e9),
          "kw": ("power", 1.0), "mw": ("power", 1e3), "gw": ("power", 1e6), "sqm": ("area", 1.0), "hectare": ("area", 1e4)}
_POWERS = (1e3, 1e6, 1e9, 1e5, 1e7, 1e-3, 1e-6, 1e-9, 1e-5, 1e-7, 1e4, 1e8, 1e-4, 1e-8)
_ONE_WORD = {"fall": "growth", "loss": "result", "losse": "result", "profit": "result"}
_LOSING = frozenset(("lose", "lost", "losing"))
_SIGNED = re.compile(r"(?i)\b(?:results?|profits?|loss(?:es)?|ebit(?:da)?|margins?|earnings|surplus|deficit|income|cash ?flow|change|variance|growth|grew|fell|growing|falling|résultat|bénéfice|perte|marge|variation|"
                     r"ergebnis|gewinn|verlust|marge|veränderung)\b|ربح|أرباح|خسارة|خسائر|نتيجة|تغير|نمو|هامش")
_RATIO = re.compile(r"(?i)margin|share|retention|occupancy|utili[sz]ation|(?<!\w)ratio|auslastung|\brate\b|churn|growth|per ?cent|quota|marge|\btaux\b|anteil|هامش|حصة|نسبة|معدل")
_FILL = frozenset(map(_stem, "stands stood remain remains remained stay stays stayed keep keeps kept hold holds held hit hits get gets got post posted posts record recorded achieve achieved "
                      "reach reaches reached worth outstanding equal equals category categories region regions country countries segment segments channel channels division divisions type breakdown solid strong healthy already just only answer answers respondent respondents "
                      "passed pass topped crossed surpassed amounted amounts came comes totalled totaled ended closed dépasse dépassé compte comptait affiche ressort übertraf تجاوز تجاوزت سجل سجلت "
                      "wurde wurden wird werden war waren hatte hatten haben lagen liegen gab لدينا لديها كان كانت هناك "
                      "liegt lag bei beträgt betrug erreicht erreichte stieg steigt sank machte wächst wuchs atteint élève établit représente tient تبلغ بلغ بلغت يبلغ وصلت وصل".split())) - {"growth", "fall"}          # "net debt fell by EUR 0.3m" is not the net debt
# Verbs that may stand on one side only when enough other words agree: "lost 4.1 GWh to a fault" and "a fault cost 4.1 GWh"
_VERBS_TOO = frozenset(map(_stem, """say says said find finds found see sees use uses take takes make makes give gives cost costs have has show shows showed cover covers covered
 font fait coûte coûtent coûté dit disent kostet kosteten sagen sagt تكلف بلغ يقول""".split()))
# And those that make another figure of a short name: "opened 12 stores" is not the number of stores
_VERBS_LONG = _VERBS_TOO | frozenset(map(_stem, """lost lose loses open opens opened serve serves served sell sells sold spend spends spent pay pays paid earn earns earned bring brings brought carry carries carried offer offers offered
 ouvre ouvrent perd perdu emploie vend öffnet verlor beschäftigt يعمل يفتتح خسر""".split()))
_RATE_WORDS = frozenset(("rate", "ratio", "level", "percentage", "quota"))
_COMMON_WORDS = frozenset(("growth", "share", "sale", "result", "average", "total", "market", "cost", "price"))          # shared by too many figures to name one
_GENERAL = frozenset(map(_stem, """key figure figures financial financials number numbers result results performance profitability summary overview highlight highlights headline main core account accounts accounting management
 board report annual interim data survey research study model input inputs output assumption assumptions note notes fact facts market business company group table chart kpi kpis p&l pnl profit loss income statement balance sheet
 cash flow operating operations development trend trends evolution comparison detail details information material appendix introduction background context margin margins ratio ratios sale sales cost costs revenue growth share
 people staff customer customers finance finances economics money plant review update status current brief memo paper document discussion page section chapter part total chiffre chiffres clé clés cles résultats résumé rapport données
 kennzahlen zahlen ergebnisse überblick bericht wichtige الأرقام أرقام الرئيسية النتائج ملخص تقرير بيانات المؤشرات""".split()))
_COLUMN_NAMES = frozenset(map(_stem, "region channel category segment country product line division unit item type name brand site plant shop store land kanal kategorie produkt région canal catégorie produit pays المنطقة القناة الفئة المنتج الدولة".split()))          # over a column of names: they name none of them
_NOT_NOW = re.compile(r"(?i)(?<!\w)(?:target\w*|plan(?:ned|s)?|budget\w*|forecast\w*|outlook|goal|ambition|aim\w*|scenario\w*|option\w*|case|proposal|proposed|potential|benchmark\w*|peers?|competitors?|rivals?|industry|"
                      r"best|pro ?forma|simulat\w*|sensitivity|(?:after|before)(?! (?:income )?tax)|objectif\w*|prévision\w*|ziel\w*|prognose|هدف|المستهدف|خطة|موازنة|توقعات|سيناريو)(?!\w)")
_CONTAINER = _GENERAL - frozenset(map(_stem, "plan report market business company group people staff customer customers loss balance current assumption assumptions".split()))          # "facts.md" and the sheet "Overview" are called after what they hold
_MERE_LIST = frozenset(w for n in "key figure figures financial financials number numbers result results performance summary overview highlight highlights headline main kpi kpis p&l pnl data income statement chiffres clés résultats kennzahlen zahlen ergebnisse überblick الأرقام الرئيسية النتائج".split() for w in (n, _stem(n)) if w)          # over a table: a list, and nothing about what is in it
_PLACES = frozenset(map(_stem, """Germany German France French Italy Italian Spain Spanish Portugal Netherlands Dutch Belgium Austria Switzerland Swiss Poland Polish Sweden Swedish Norway Denmark Finland Ireland Britain British
 England Scotland UK USA America Canada Mexico Brazil Argentina Chile Colombia Egypt Egyptian Saudi Arabia KSA UAE Emirates Dubai Qatar Kuwait Oman Bahrain Jordan Lebanon Morocco Tunisia Algeria Nigeria Kenya Ghana Africa
 African Turkey Greece Romania Hungary Russia Ukraine India Indian Pakistan China Chinese Japan Japanese Korea Singapore Malaysia Indonesia Thailand Vietnam Australia Europe European EMEA APAC LATAM MENA GCC DACH Asia Asian
 Nordics Iberia Benelux Cairo London Paris Berlin Madrid Rome Hamburg Milan Riyadh Alexandria Deutschland Frankreich Allemagne Espagne Italie Égypte North South East West Northern Southern Eastern Western مصر السعودية الإمارات
 الكويت قطر عمان البحرين الأردن لبنان المغرب تونس الجزائر ألمانيا فرنسا الهند أوروبا""".split()))
# Small words that make another figure of the same one: "EUR 1.3m more revenue", "EUR 0.7m a month", "could reach 35%". [(what they say, the words)]
_TURNS = [(kind, re.compile(r"(?i)(?<!\w)(?:" + words + r")(?!\w)")) for kind, words in (
    ("more", r"(?:over|beyond|past|above) (?:(?:its|the|their|our|his|her) )?(?:budget|plan|target|limit)|more|higher|extra|additional|further|above|plus|on top|another|added?|adds|zusätzlich\w*|mehr|höher|supplémentaires?|de plus|supérieure?|إضافية?|أعلى|أكثر"),
    ("part", r"(?:its|their|our|his|her) own|owned|leased|rented|without|excluding|excl\.?|except\w*|apart from|other(?:s| than)?|the rest|remaining|(?:who |that |we )?(?:stay(?:s|ed)?|keep|kept|remain(?:s|ed)?|renew(?:s|ed)?|return(?:s|ed)?|leaves?|lose|lost)(?= *(?:$|[,.;]|with|us|on|in|a year|each))|bleiben|restent|left|still ha(?:s|ve)|unspent|unused|to go|open|vacant|eigene\w*|ohne|außer|übrige\w*|sans|hors|propres?|autres?|restants?|بدون|باستثناء|المتبقي\w*"),
    ("less", r"(?:under|below|short of) (?:(?:its|the|their|our|his|her) )?(?:budget|plan|target|limit)|less|fewer|lower|below|short of|missing|saved?|saves|saving|cuts?|weniger|niedriger|unter|moins|inférieure?|أقل|أدنى"),
    ("than", r"than|from|against|versus|vs\.?|compared|instead|gegenüber|statt|contre|مقابل|مقارنة"),
    ("past", r"earlier|previous(?:ly)?|prior|ago|last|former\w*|was once|vorjahr\w*|vorher|précédente?|السابقة?|الماضية?"),
    ("next", r"next|coming|following|nächste\w*|prochaine?|القادمة?|المقبلة?"),
    ("each", r"each|apiece|every|je|chaque|chacune?|لكل"),
    ("some", r"one|two|three|both|half|first|second|third|all|together|combined|zwei|deux|beide|كلا"),
    ("year", r"(?:(?:a|per|each|every) year|par an|im jahr|pro jahr)(?! (?:ago|earlier|before))|annually|yearly|per annum|jährlich\w*|سنويا"),
    ("month", r"month(?:ly|s)?|a month|monat\w*|mensuel\w*|mois|شهري\w*|شهر"), ("week", r"week(?:ly|s)?|woche\w*|semaine|أسبوع\w*"),
    ("quarter", r"quarter(?:ly|s)?|quartal\w*|trimestre\w*|ربع"), ("day", r"day|daily|täglich\w*|jour|quotidien\w*|يومي\w*"),
    ("maybe", r"(?:is|are|has|have|had|got|ought) to [a-z]+|muss|müssen|devons|devez|doivent|hat zu|a à|si|يجب|if|would|could|can|may|might|will|should|must|needs?|wants?|hopes?|wishes|asks? for|to reach|reach|raise|lift|bring|get to|aim\w*|target\w*|assum\w*|wenn|würde\w*|könnte\w*|wird|soll\w*|si|serait|pourrait|sera|doit|إذا|لو|قد|يمكن|سوف|سي\w+"))]
_BOUND = r"(?:(?P<least>more than|over|passed|topped|crossed|surpassed|dépass\w*|franchi\w*|übertr\w*|تجاوز\w*|at least|above|exceed\w*|upwards of|plus de|au moins|mehr als|über|mindestens|أكثر من|على الأقل)|(?P<most>less than|fewer than|under|below|up to|at most|nearly|almost|moins de|jusqu'à|weniger als|bis zu|unter|höchstens|أقل من|حتى))"
_BOUND_BEFORE = re.compile(r"(?i)(?<!\w)" + _BOUND + r"\s*(?:" + _CUR_ANY + r"\s?)?$")
_BOUND_ANY = re.compile(r"(?i)(?<!\w)(?:" + _BOUND + r"|about|around|some|roughly|approximately)(?=\s*(?:" + _CUR_ANY + r"\s?)?-?\d)")
_WITH_PERIOD = re.compile(r"(?i)(?<!\w)(?:from|than|since|of|in)\s+(?=" + _YEAR + r"|FY|[QH][1-4])")
_LENGTH = re.compile(r"\d[\d.,]*[\s-]*" + _SPAN_ANY)                  # "18 months" is a length, "a month" is not
_ASSUMED = re.compile(r"(?i)assum|estimat|project|target|plan|expect|guess|forecast|hypoth|scenario|proposal|annahme|schätz|ziel|prognos|supposé|estimé|prévu|objectif|افتراض|تقدير|هدف|خطة|متوقع")
_SAYS_ASSUMED = re.compile(r"(?i)(?<!\w)(?:assum\w+|annahme\w*|angenommen|hypothèse\w*|par hypothèse)(?!\w)|افتراض|نفترض|بافتراض")


def _sense(words, value):
    """"Fell 4%" and "growth -4%" are one statement, and so are "a loss of 1,250" and "result (1,250)"."""
    less = "fall" in words and "growth" not in words or bool(words & {"loss", "losse"}) and "profit" not in words
    return frozenset(_ONE_WORD.get(w, w) for w in words), -abs(value) if less else value


def _when(a, b):
    """3: the same time, or none on both sides. 2: one side does not say. 1: one holds the other (a quarter and its year). 0: two times."""
    if a == b:
        return 3
    if not a or not b or re.fullmatch(r"[QH]\d", a) and b.endswith(a) or re.fullmatch(r"[QH]\d", b) and a.endswith(b):
        return 2
    return 1 if a.startswith(b) or b.startswith(a) else 0


def _near(a, b, step, other_step):
    """a on the slide, b in the source. same: b rounds to a. close: the source is less exact, or it was rounded the other way. other: neither."""
    off, hair = abs(a - b), 1e-9 * max(abs(a), abs(b)) + 1e-12
    if off <= 0.5000001 * step + hair:
        return "same"
    if other_step > step * 1.01 and off <= 0.5000001 * other_step or other_step < step * 0.99 and off < step - hair:
        return "close"
    return "other"


_MONEY_SAID = re.compile(r"(?i)(?<!\w)" + _MONEY + r"(?!\w)|(?<!\w)(?:income|earnings|ebit|ebitda|surplus|deficit|assets?|liabilit\w+|equity|value|worth|amount|expens\w+|capex|opex|investments?|payroll|payments?|savings?|funding|grants?|orders?|backlog|"
                         r"invoice\w*|receivables?|payables?|inventor\w+|interest|tax(?:es)?|dividends?|arr|mrr|gmv|aum|premiums?|claims?|donations?|umsatz\w*|kosten|gewinn|ergebnis|ventes|revenus?|coûts?|bénéfice|résultat|receita|custos?|ventas|"
                         r"ingresos|ricavi|costi|omzet|gelir|gider|loyer|miete)(?!\w)|\w*(?:kosten|umsatz|erlöse?)(?!\w)|إيراد|تكلفة|تكاليف|مبيعات|ربح|أرباح|مصروف|売上|利益|费用|收入|利润")


_MONEY_STEMS = frozenset(map(_stem, "sales revenue turnover cost costs profit loss price budget spend spending margin wages salaries fees rent debt cash umsatz kosten gewinn".split()))
_NOTHING_COUNTED = re.compile(r"(?i)\s*(?:$|[,.;:()]|(?:as|for|in|and|not|is|was|instead|of|als|für|im|pour|en|comme)(?!\w)|ل|في)")          # "take 8.8 as revenue": no 8.8 things


@functools.lru_cache(maxsize=65536)
def _speaks_of_money(text, more=()):
    return bool(_MONEY_SAID.search(_level(f"{text} {' '.join(more)}")))


def _stands(x, a, f, b):
    """How the value on the slide stands to the one in the source: same, close, unsaid (the unit of one side is not said, so nothing is proven),
    other, or "" for two kinds of figure, such as points and per cent or EUR and USD. a and b: the values, as _sense() gave them."""
    if not _curs_agree(x.cur, f.cur):
        return ""
    (kind, by), (other, over) = _WORTH.get(x.unit, (x.unit, 1.0)), _WORTH.get(f.unit, (f.unit, 1.0))
    if a * b < 0 and not _SIGNED.search(f"{x.label} {f.label}"):
        a, b = abs(a), abs(b)                                    # costs stand as minus in one book and as plus in the next
    if kind == other == "" and x.cur and not f.cur and f.value == f.raw and not f.more & _MONEY_STEMS and not _speaks_of_money(f.label, f.more) \
            and not (f.col < 0 and _speaks_of_money(f.quote) and _NOTHING_COUNTED.match(_level(f.quote).partition(_level(f.shown))[2])):
        return ""                                                # "320 employees made EUR 48m": the 320 are people, and no other word on the 48m
    if kind != other:
        bare, share = (x, f) if other == "%" else (f, x)
        if {kind, other} == {"%", ""} and bare is f and 0 < abs(f.raw) < 3 and f.raw != int(f.raw) and (f.cur or f.value != f.raw) and _RATIO.search(f.label):
            k = f.value / f.raw / 100 or 1.0                            # "Churn rate 0.12" on a sheet headed EUR k. It may be money after all, so it proves nothing wrong
            return "same" if _near(a, b / k, x.step, f.step / k) == "same" else ""
        if {kind, other} != {"%", ""} or bare.cur or abs(bare.value - bare.raw) > 1e-9:
            return ""
        ways = [1.0, 100.0] if abs(bare.raw) <= 1 or abs(bare.raw) < 10 and bare.raw != int(bare.raw) else [1.0]     # 0.183 in a cell is 18.3%, and 1.104 is 110.4%
        if bare.raw == int(bare.raw) and abs(bare.raw) > 1 and not _RATIO.search(f"{bare.label} {getattr(bare, 'where', '')} {' '.join(bare.more)}"):
            return "unsaid"                                      # 24 women are not 24%
        got = {_near(a * w, b, x.step * w, f.step) if bare is x else _near(a, b * w, x.step, f.step * w) for w in ways}
        sure = 0 < abs(f.raw) < 1 or 1 < abs(f.raw) < 3 and f.raw != int(f.raw) and (_RATIO.search(f.label) or 50 < abs(x.raw) and 0.5 < abs(x.raw / f.raw) / 100 < 2) if bare is f else abs(x.raw) > 1 and _RATIO.search(x.label)          # retention 1.08 is 108%, and 118% is wrong
        return "same" if "same" in got else "other" if got == {"other"} and sure else "unsaid"
    got = _near(a * by, b * over, x.step * by, f.step * over)
    if got != "other":
        return got
    said, told = abs(x.value - x.raw) > 1e-9 * abs(x.value), abs(f.value - f.raw) > 1e-9 * abs(f.value)
    if not (said and told):
        for k in _POWERS:
            if _near(a * k, b, x.step * k, f.step) == "same":    # "Revenue 8,940" and no word that it is in thousands
                whole = f if said else x                         # "Sales EUR" over 18,645,755.60: whole euros, and nobody meant thousands
                if whole.cur and said != told and (abs(whole.raw) >= 1e6 or abs(whole.raw) >= 1e4 and whole.raw != int(whole.raw)):
                    return "other"
                return "same" if said != told and (x.cur or f.cur) and not whole.cur else "unsaid"
    return "other"


_FROM_TO = re.compile(r"(?i)(?<!\w)(?:from|von|de|من)(?=\s(?:[^.;]|\.\d)*\d(?:[^.;]|\.\d)*(?<!\w)(?:to|auf|à|إلى)(?!\w))")


def _turns(text):
    text = _FROM_TO.sub(" ", _level(text))                       # "falls from 1,350 to 1,150" names two figures, and none against another
    text = _LENGTH.sub(" ", _WITH_PERIOD.sub(" ", _BOUND_ANY.sub(" ", text)))
    return {kind for kind, pat in _TURNS if pat.search(text)}


def _letters(words):
    """The script most of the words are written in."""
    text = "".join(words)
    many = {k: len(re.findall(p, text)) for k, p in (("latin", r"[a-zà-ÿ]"), ("arabic", r"[\u0600-\u06ff]"), ("other", r"[\u0370-\u05ff\u0900-\u1fff\u3040-\uffff]"))}
    return max(many, key=many.get) if any(many.values()) else ""


_SCRIPTS = {}


def _script(word):
    if word not in _SCRIPTS:
        _SCRIPTS[word] = _letters((word,))
    return _SCRIPTS[word]


def _digits_that_count(raw):
    """8.94 has three, 1,200 has two."""
    return len(re.sub(r"\D", "", f"{abs(raw):.10g}".partition("e")[0]).strip("0"))


def _over(left, words, theirs):
    """The words of a source that a slide leaves out. "Dairy / الألبان" says one name twice: a slide in one of the two scripts leaves nothing out."""
    if not left:
        return left
    ours = {"", *map(_script, words)}                            # a number is of no script, and "Store 14" is not the store
    return frozenset(w for w in left if _script(w) in ours) if len(ours) > 1 and any(_script(w) for w in theirs & words) else left


class _Known:
    """All facts of the sources, found by their words and by their value."""

    def __init__(self, facts, sure, kinds):
        self.apart = {}                                          # of tables that are alike, what each is called: see _named_apart()
        self.guessed = set()                                     # items whose value alone was found
        self.proven, self.against = set(), {}                    # parts of files that the deck shows to speak of, and how often it says something else than each part
        self.sure, self.kinds, self.by_word, self.by_value, self.common, self.sections, self.places = sure, kinds, {}, {}, {}, set(), {}
        self.all = [(f, *_sense(f.words, f.value)) for f in facts]
        for f in facts:                                          # words over every figure of a file name the file, not a part of it
            over = f.words | f.more
            self.common[f.file] = self.common[f.file] & over if f.file in self.common else over
        shared = frozenset().union(*self.common.values()) if self.common else frozenset()
        self.shared, self.own, self.told = shared, shared, frozenset()
        for one in self.all:
            f, words, v = one
            part = f.more - self.common[f.file] if f.more else f.more
            self.sections |= part
            for w in words | part:
                self.by_word.setdefault(w, []).append(one)
            kind, by = _WORTH.get(f.unit, (f.unit, 1.0))
            self.by_value.setdefault(kind, []).append((abs(v) * by, id(one), one))
            self.places.setdefault((re.split(r"[\\/]", f.file)[-1].lower(), f.place.removesuffix(_HIDDEN).replace("$", "").lower()), one)
        self.parts, self.totals = {}, [one for one in self.all if one[1] & _TOTAL_WORDS]
        for got in self.by_value.values():
            got.sort(key=lambda t: t[0])
        self.values = {k: [t[0] for t in got] for k, got in self.by_value.items()}
        self.laid = set()       # tables and charts of the slides that lie over one table of a source, row on row and column on column
        self.vocabulary, self.deck_says = {}, frozenset()        # of each table and text its words, and what the cover and the source line of the deck say
        named = {}
        for f in {(f.file, _sheet_of(f) if f.col >= 0 else ""): f for f in facts if kinds.get(f.file) != "chat"}.values():
            over = _as_written(_named_as(f)) | self.common[f.file]
            named[f.file] = named[f.file] & over if f.file in named else over
        self.everywhere = frozenset.intersection(*map(frozenset, named.values())) if named else frozenset()          # what stands over every figure of every source
        self.lines, self.sheets, self.rows, self.raws, self.of_row, self.of_quote, self.items = {}, {}, None, None, None, None, ()
        self.claims, self.said_to_us = (), ""                    # what d.figures() has, and the person's messages

    def in_sheet(self, sheet):
        """All facts of one table of the sources: [(fact, its words, its value)]."""
        if not self.sheets:
            for one in self.all:
                if one[0].col >= 0:
                    self.sheets.setdefault(_sheet_of(one[0]), []).append(one)
        return self.sheets.get(sheet, ())

    def in_row(self, f):
        """All facts of one row of a table of the sources."""
        if self.of_row is None:
            self.of_row = {}
            for one in self.all:
                if one[0].col >= 0:
                    self.of_row.setdefault((_sheet_of(one[0]), one[0].row), []).append(one)
        return self.of_row.get((_sheet_of(f), f.row), ())

    def in_quote(self, f):
        """All facts of one sentence of the sources."""
        if self.of_quote is None:
            self.of_quote = {}
            for one in self.all:
                if one[0].col < 0:
                    self.of_quote.setdefault((one[0].file, one[0].place, one[0].quote), []).append(one)
        return self.of_quote.get((f.file, f.place, f.quote), ())

    def line_of(self, f):
        """{period: (fact, value)} of the row a fact of a table stands in."""
        if f.col < 0 or not f.period:
            return {}
        if not self.lines:
            for g, _, v in self.all:
                if g.col >= 0 and g.period:
                    self.lines.setdefault((g.file, g.more, g.words - _MONTHS_READ, g.unit), {}).setdefault(g.period, (g, v))
        return self.lines.get((f.file, f.more, f.words - _MONTHS_READ, f.unit), {})

    def part(self, f):
        """The words over a fact that name a part of its file: "France", and not "Key figures"."""
        return frozenset(w for w in f.more.difference(self.common.get(f.file, frozenset()), _GENERAL, _COLUMN_NAMES, *f.names[-1:]) if not w.isdigit())

    def about(self, words, more, unit):
        """[(fact, its words, its value)] with a name that leaves no word over on either side."""
        ways = [w for w in sorted(words) if w in self.by_word and w not in _FILL]          # a set comes in another order in every start of Python
        pick = min([w for w in ways if w not in self.shared] or ways, key=lambda w: len(self.by_word[w]), default=None)
        fill = _FILL | _RATE_WORDS if unit == "%" else _FILL
        for one in self.by_word.get(pick, ()):
            f, theirs, _ = one
            if theirs & words and not words - theirs - f.more - fill and not _over(theirs - words - more - fill - _spare(f, words), words, theirs):
                yield one

    def worth(self, x, value):
        """The facts of that value, whatever their words."""
        kind, by = _WORTH.get(x.unit, (x.unit, 1.0))
        a, half = abs(value) * by, 0.5000001 * x.step * by
        tries = [(kind, a, half)] + ([("", a, half), ("", a / 100, half / 100)] if kind == "%" else [("", a / k, half / k) for k in (1e3, 1e6, 1e9)] if kind == "" and x.cur and x.value != x.raw else [])
        for k, v, h in tries:
            keys = self.values.get(k, [])
            h += 1e-9 * v + 1e-12
            for i in range(bisect.bisect_left(keys, v - h), min(bisect.bisect_right(keys, v + h), bisect.bisect_left(keys, v - h) + 2000)):
                one = self.by_value[k][i][2]
                lost = value < 0 < one[2] and x.words & {"loss", "losse"} and one[1] & _LOSING or one[2] < 0 < value and one[0].words & {"loss", "losse"} and x.words & _LOSING          # "the store loses 1.4" and "losses of 1.4"
                if _stands(x, abs(value) if lost else value, one[0], abs(one[2]) if lost else one[2]) == "same":
                    yield one


def _set_in(cell):
    """A name that stands further in is a detail of the row over it."""
    pr = cell.text_frame.paragraphs[0]._p.pPr
    return pr is not None and (int(pr.get("lvl") or 0) > 0 or int(pr.get("marL") or 0) + int(pr.get("indent") or 0) > 0)


class _Page:
    """What a slide says around its figures."""

    def __init__(self, slide):
        texts = [(s, _text_of(s)) for s, _ in _slide_shapes(slide.shapes)]
        title = slide.shapes.title
        self.title = " ".join((_text_of(title) if title is not None else "").split())
        source = [t for s, t in texts if s.name == "Source" or _SOURCE_LINE.match(t)]
        self.words = _words_in(_level(self.title))
        self.places = {}                                         # of each table and chart, the places it has a row or a line for
        self.years = [p[2] for t in [self.title, *source] for p in _periods_in(_level(t))]
        self.all = frozenset().union(*(_words_in(_level(t)) for _, t in texts))
        self.sources = source
        self.texts = [t for s, t in texts if t.strip() and t not in source]
        notes = slide.notes_slide.notes_text_frame if slide.has_notes_slide else None
        said = [t for s, t in texts if t not in source and not _is_skipped_shape(s) and not (title is not None and s._element is title._element)]
        self.says = [one.strip() for t in [*said, notes.text if notes is not None else ""] for one in _SENTENCE.split(t) if re.search(r"[^\W\d_]{2}", one)]          # every sentence beside the title, the figures and the source line, and the speaker notes
        self.tables = [[[" " * (not k and _set_in(c)) + _words_of(c) if not c.is_spanned else "" for k, c in enumerate(row)] for row in _rows_read(s)] for s, _ in _slide_shapes(slide.shapes) if getattr(s, "has_table", False) and s.has_table]


def _others_of(fits, f):
    """What other files say of the same figure, one of each value: [(file, fact)]."""
    out = []
    for level, held, g, _, _ in fits:
        if level > 1 and held == "other" and g.file != f.file and not any(o.file == g.file for o in out):
            out.append(g)
    return out[:3]


def _trace(prs, sources, claims=()):
    """Holds every figure of a finished deck against the sources, and says for each whether it is traced, differs from its source or is not traced.
    It judges nothing: a figure that differs may have been changed on purpose. "Differs" says that the source has another value for the same
    figure (_only_the_same_figure). Where it is open whether the two are the same, the figure is only not traced."""
    items = _slide_items(prs)
    need, facts, unread, sure, kinds, sources = _need_of(items), [], [], set(), {}, list(sources)
    named = {re.split(r"[\\/]", s.name)[-1].lower() for s in sources}
    for name in dict.fromkeys(str(c["file"]) for c in claims if c.get("file")):
        if re.split(r"[\\/]", name)[-1].lower() not in named:    # the workbook a figure was taken from
            sources.append(_Source(name, name, accuse=False))
    for src in sources:
        got, why, may = _facts(src, need)
        facts += got
        kinds[src.name] = src.kind
        if why:
            unread.append((src.name, why))
        if may:
            sure.add(src.name)
    apart = _named_apart(facts)
    known, pages = _Known(facts, sure, kinds), {n: _Page(s) for n, s in enumerate(prs.slides, 1)}
    known.apart = apart
    if len(pages) > 1:                                           # what the cover names is what the deck is about: "Northwind serves 541 customers"
        known.own |= pages[1].words if not any(x.slide == 1 for x in items) else frozenset()
    known.told = frozenset().union(*(_words_in(_level(n.text)) for n in sources if n.kind == "chat" and n.text))          # what the person speaks of, all through the message
    known.said_to_us = _level(" ".join(n.text for n in sources if n.kind == "chat" and n.text))
    if "avg" in known.told:
        known.told |= {"average"}
    known.own |= frozenset().union(*(_words_in(_level(re.sub(r"\.\w+$", "", re.split(r"[\\/]", n.name)[-1]).replace("_", " "))) for n in sources if n.kind in ("file", "folder")))
    items = _with_their_years([_with_its_growth(x, pages[x.slide]) for x in items], facts, pages)
    deck_words = frozenset().union(*(p.all for p in pages.values()), *(x.words | x.more for x in items))
    known.pages, known.items = pages, items
    known.deck_says = frozenset().union(*(_as_written(t) for p in pages.values() for t in p.sources), _as_written(pages[1].title) if len(pages) > 1 else ())
    for x in items:
        pages[x.slide].places.setdefault(x.group.rpartition("/")[0], set()).update(x.words & _PLACES)
    said = known.claims = _claims_read(claims)
    out = [_judged(x, known, pages[x.slide], deck_words, said) for x in items]
    shown = {}
    for t in out:
        if t.state == "traced" and t.firm and t.fact and _digits_that_count(t.item.raw) > 1:
            shown.setdefault((t.fact.file, known.part(t.fact)), set()).add((t.item.words, t.item.period, t.item.value))
    open_ones = {(t.item.words, t.item.period, t.item.value) for t in out if t.state == "untraced"}
    known.proven = {k for k, got in shown.items() if k[1] and len(got) > max(2, len(known.against.get(k, set()) & open_ones))}
    if known.proven:                                             # no slide says "Harbour & Finch, trading results", and ten figures come from under it
        out = [_judged(t.item, known, pages[t.item.slide], deck_words, said) if t.state == "untraced" else t for t in out]
    _one_subject(out)
    _laid_over(out, known)
    _worked_out_again(out, known)
    _times_added(out, known)
    _with_neighbours(out)
    _of_its_row(out, known)
    _fit_each_other(out, known, pages, said)
    _only_told_as_the_source_has_it(out, known, pages)
    _only_the_same_figure(out, known)
    for t in out if known.apart else ():
        if t.state == "traced" and t.by in ("source", "page") and t.fact and _of_another_table(t.item, t.fact, pages[t.item.slide], known):
            f = t.fact
            t.state, t.by, t.fact, t.why = "untraced", "", None, f'{f.shown} is in {_file_said(f.file)}, {f.place}, and the slide speaks of another one than that'
    for t in out:                                                # two sources differ on a figure when both speak of the same time
        t.others = [o for o in t.others if _same_stretch(t.item, o, pages[t.item.slide])]
    traced = {}
    for t in out:
        if t.state == "traced":
            traced.setdefault((t.item.unit, float(f"{t.item.value:.6g}")), []).append(t)
    for t in out:                                                # the title says again what the table under it says
        x = t.item
        if t.state == "untraced" and not t.should and not t.why.startswith(_ELSE_SAID) and not (t.remark and (_in_a_table(x) or _OTHER_WORDS not in t.why)) and _digits_that_count(x.raw) > 1 and not (t.like and not _in_a_table(x)) and not _RIVAL.search(_level(x.label)):
            twin = next((o for o in traced.get((x.unit, float(f"{x.value:.6g}")), ()) if _when(x.period, o.item.period) > 1 and _curs_agree(x.cur, o.item.cur)
                         and not (_in_a_table(x) and x.group.rpartition("/")[0] == o.item.group.rpartition("/")[0])          # never another cell of the same table
                         and (x.words & (o.item.words | o.item.more) - _COMMON_WORDS or x.words == o.item.words)
                         and not (x.words & _MOVES and o.item.words & _MOVES and x.words & _MOVES != o.item.words & _MOVES)), None)          # "rose by 1.4" is not "fell by 1.4"
            if twin:
                t.state, t.by, t.fact, t.why = "traced", "page", twin.fact, f"the same figure as in {twin.item.where} on slide {twin.item.slide}"
        if t.state == "untraced" and not t.should and x.words & _GAP_NAMES and not x.words - _GAP_NAMES - _FILL:
            twin = next((o for o in traced.get((x.unit, float(f"{x.value:.6g}")), ()) if o.by == "sum" and o.item.slide == x.slide and _curs_agree(x.cur, o.item.cur)
                         and _when(x.period, o.item.period)), None)
            if twin:                                             # "8 points, gap to close" under "8 points below the US average", which was worked out
                _prove(t, "page", f"the same figure as in {twin.item.where}")
    _with_a_true_reason(out, known)
    _by_place_alone(out, known, pages)
    return _Trace(out, unread, _passed_over(prs, items))


_PART_OF_YEAR = re.compile(r"(?i)(?<!\w)(?:(?:first|second|third|fourth|last|1st|2nd|3rd|4th|erste[ns]?|zweite[ns]?|premier|second)[\s-]+(?:half|quarter|(?:three|six|nine|\d+) months|halbjahr|quartal|semestre|trimestre)|half[\s-]?year\w*|H[12]|Q[1-4]|by (?:march|june|september)|"
                           r"(?:three|six|nine) months|to date|so far|halbjahr\w*|bis (?:märz|juni|september)|semestre|monthly|a month|per month|quarterly|a quarter)(?!\w)|النصف (?:الأول|الثاني)|الربع|شهري")
_NTH_OF_YEAR = (r"(?:first|second|third|fourth|last|[1-4](?:st|nd|rd|th|er|ère|e|º|ª|\.)?|erste[nrs]?|zweite[nrs]?|dritte[nrs]?|vierte[nrs]?|letzte[nrs]?|premi(?:er|ère)|seconde?|(?:deux|trois|quatr)ième|derni(?:er|ère)|"
                r"primera?|segund[oa]|tercer|cuarto|últim[oa])")
_MONTHS_OF_IT = (r"(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|drei|sechs|neun|trois|neuf|tres|seis|nueve|[1-9]|1[01])[\s-]*(?:months?|monate?n?|mois|meses)")
_PART_NAMED = (rf"(?<!\w)(?:{_NTH_OF_YEAR}[\s-]+(?:half|quarter|quartal|hj|trimestre|semestre|mitad)|half[\s-]?year\w*|halbjahr\w*|jahreshälfte|hj|vierteljahr\w*|quartale?n?|semestr\w+|trimestr\w+|medio año|ytd|year[\s-]to[\s-]date|ltm|ttm|interim|"
               r"(?:last|trailing|rolling) (?:twelve|12) months)(?!\w)|(?<!\w)[بلو]?(?:ال|ل)(?:نصف|ربع)(?!\w)|(?:نصف|ربع)\s?(?:ال)?(?:سنو|سنة|عام)|منذ بداية")
_PART_IN_WORDS = re.compile(rf"(?i){_PART_NAMED}|(?<!\w)(?:quarters?(?! of)|{_MONTHS_OF_IT})(?!\w)|[أا]شهر")
_PART_IN_A_TITLE = re.compile(rf"(?i){_PART_NAMED}|(?<!\w)(?:{_NTH_OF_YEAR}n?s?|primeros|les|ersten) {_MONTHS_OF_IT}(?!\w)|(?<!\w){_MONTHS_OF_IT} (?:to|ended|ending|of|bis|à|a|until)(?!\w)|(?:أول|[اأ]ول[ىي]?) \w+ [أا]شهر|[أا]شهر (?:\w+ )?ال[أا]ول|(?<!\w)(?:trois|six|neuf|[369]) premiers mois(?!\w)")
_PART_CODE = r"(?:(?:[HS]|HJ\s?)[12]|[12](?:[HS]|\.?\s?HJ)|[QT][1-4]|[1-4][QT]|(?:[1-9]|1[01])\s?M)"
_PART_OF_A_YEAR = re.compile(rf"(?i)(?<!\w)({_PART_CODE})[\s/.'-]*(?:(?:FY|CY)\s?)?'?(?:(?:19|20)\d\d|\d\d)(?!\w)|(?<!\w)(?:19|20)\d\d[\s/.-]*({_PART_CODE})(?!\w)")
_PART_ALONE = re.compile(rf"(?i)(?:^|,)\s*({_PART_CODE})\.?\s*(?=,|$)")
_ANY_PART = re.compile(rf"(?i)(?<!\w)({_PART_CODE})(?:'?\d\d)?(?!\w)")
_PART_OVER = re.compile(rf"(?i)(?:^\s*|(?<!\w)(?!\d\d?\s?M))({_PART_CODE})(?!\w)")          # "9M results", and not "a cost of 5M"
_WHOLE_YEAR = re.compile(r"(?i)(?<!\w)(?:(?:full|whole|entire|record|best|the)[\s-]+year(?! (?:before|ago|earlier))|annual\w*|fy|gesamtjahr\w*|geschäftsjahr\w*|exercice|annuel\w*|année (?:entière|complète)|año completo|anual\w*)(?!\w)|السنة|كامل العام")


def _parts_in(text, *codes, words=_PART_IN_WORDS):
    """The parts of a year that a text names: {"H2"} for "2H25", "S2 2025" and "2. HJ 2025", and "" for one that is said in words: "second half", "YTD"."""
    out = set()
    for m in (m for one in codes for m in one.finditer(text)):
        code = re.sub(r"[\s.]", "", next(g for g in m.groups() if g)).upper().replace("HJ", "H").replace("S", "H").replace("T", "Q")
        out.add({"6M": "H1", "3M": "Q1"}.get(code) or "".join(sorted(code, reverse=True)) if code[-1] != "M" or code in ("6M", "3M") else code)
    return out | ({""} if words.search(re.sub(_ANY_PART, " ", text)) else set())


@functools.lru_cache(maxsize=4096)
def _parts_said(text):
    """The parts of a year that stand anywhere in a heading of a source."""
    return frozenset(_parts_in(_level(text), _ANY_PART))


def _of_a_part(x, f, known, page):
    """"for the whole of 2026", where the slide heads a figure with "H2", "9M" or "YTD" and the source has it for the year, or for another
    part. A heading over the whole table counts too, unless it speaks of the year as well: "Q4 closed a record year"."""
    if not re.fullmatch(r"\d{4}", f.period):
        return ""
    label, before = _level(x.label), _level(x.said).partition(_level(x.shown))[0].rstrip()
    if before.endswith(":") and not _in_a_table(x):              # "Half-year revenue 2026: EUR 247.7m"
        label = re.split(r"[.;!?]\s", before)[-1].rstrip(": ")
    if _in_a_table(x) or _level(x.shown) not in label:
        ours = _parts_in(label, _PART_OF_A_YEAR, _PART_ALONE)
    else:                                                        # "H2 lifted revenue to EUR 247.7m in 2026" gives the year's
        ours = _parts_in(label, _PART_OF_A_YEAR) - {""} | ({""} if x.words & {"ytd", "ltm", "ttm"} else set())
    ours |= {x.period[-2:]} if re.fullmatch(r"\d{4} [QH]\d", x.period) else set()
    over = _level(", ".join(dict.fromkeys((_over_of(x), _over_and_corner(x, page))))) if _in_a_table(x) and not ours else ""
    if over and not _WHOLE_YEAR.search(_PART_IN_WORDS.sub(" ", over)):
        ours = _parts_in(over, _PART_OF_A_YEAR, _PART_OVER, words=_PART_IN_A_TITLE)
    if not ours:
        return ""
    chat = known.kinds.get(f.file) == "chat"
    theirs = _parts_in(_level(f"{f.quote} {f.label}"), _ANY_PART) | ({""} if _PART_OF_YEAR.search(_level(f.label)) else set()) or _parts_in(_level(f"{_named_as(f)} {known.said_to_us if chat else ''}"), _ANY_PART) | f.parts
    if theirs and ("" in ours | theirs or ours & theirs):
        return ""
    return f"for the whole of {f.period}" if not theirs else f"for {' and '.join(sorted(theirs))} {f.period}"


def _same_stretch(x, o, page):
    """Whether a figure of a source is of the same stretch of time as the one on the slide. The first half is not the year, nor a sum of quarters one of them."""
    if o.period != x.period:
        return False
    ours, theirs = _level(f"{x.said} {x.label} {_over_of(x)} {page.title if _in_a_table(x) else ''}"), _level(f"{o.quote if o.col < 0 else ''} {o.label}")
    return len(o.period) > 4 or len(x.period) > 4 or bool(_PART_OF_YEAR.search(ours)) == bool(_PART_OF_YEAR.search(theirs))


_MONTH_STEMS = {_stem(name): no for name, no in _MONTH_NO.items() if _stem(name)}


_ALL_GROWTH = re.compile(r"(?i)\W*(?:%\s*)?(?:growth|change|increase|wachstum|veränderung|croissance|évolution|النمو|نمو|التغير)(?:(?:\W+|\s)(?:on|over|vs|versus|against|from|to|in|of|by|the|a|year|years|before|previous|prior|last|yoy|per|cent|"
                         r"zum|gegenüber|vorjahr|sur|un|an|l|année|précédente|en|عن|على|في|العام|السابق|سنة|(?:19|20)\d\d))*\W*")


def _with_its_growth(x, page):
    """"Growth on the year before" over Revenue 7.2% and EBIT 26.5%: each of them is a growth."""
    if x.unit == "%" and _in_a_table(x) and not x.words & (_MOVES | _MARGIN) and any(_ALL_GROWTH.fullmatch(_level(t)) for t in (_over_of(x), page.title)):
        return replace(x, words=x.words | {"growth"})
    return x


_NTH = {w: n for n, ws in enumerate(("first 1st erste ersten erstes premier", "second 2nd zweite zweiten zweites deuxième", "third 3rd dritte dritten drittes troisième", "fourth 4th last vierte vierten viertes quatrième"), 1) for w in ws.split()}
_NTH_PART = re.compile(r"(?i)(?<!\w)(?P<nth>" + "|".join(_NTH) + r")\s+(?P<part>quarter|quartal|trimestre|half|halbjahr|semestre)(?!\w)")


def _of_a_quarter(x, months):
    """"Load in the first quarter came to 1,150 GWh, of which wind gave 255": the time is said in words, and the sources have the months of one year."""
    if not (x.period == "" or re.fullmatch(r"\d{4}|Q[1-4]", x.period)) or _in_a_table(x) or x.end or x.words & _MOVES:
        return x
    text = _level(x.label)
    found = [*_NTH_PART.finditer(text)] or ([*_NTH_PART.finditer(_level(x.said))] if _OF_WHICH.match(x.label) else [])
    if len(found) == 1:
        half = found[0]["part"].lower() in ("half", "halbjahr", "semestre")
        no = _NTH[found[0]["nth"].lower()]
        no = min(no, 2) if half else no
    else:
        return x
    size = 6 if half else 3
    want = range((no - 1) * size + 1, no * size + 1)
    if no * size > 12 or not all(m in months for m in want):
        return x
    of = set.intersection(*(months[m] for m in want))
    of = of & {x.period} if len(x.period) == 4 else of
    return replace(x, period=f"{next(iter(of))} {'H' if half else 'Q'}{no}", words=x.words - _words_in(" ".join(m[0] for m in found))) if len(of) == 1 else x


def _with_their_years(items, facts, pages):
    """"Jan", "Feb" and "Mar" over a table, where the sources have January of one year only, or the page says which year it is about."""
    years = {}
    for f in facts:
        if re.fullmatch(r"\d{4}-\d\d", f.period):
            years.setdefault(int(f.period[5:]), set()).add(f.period[:4])
    if not years:
        return items
    out = []
    for x in items:
        said = {int(_MONTH_STEMS[w]) for w in x.words if w in _MONTH_STEMS} if not x.period or re.fullmatch(r"\d{4}", x.period) else ()
        if len(said) == 1:
            has = years.get(next(iter(said)), set())
            of = {x.period} if x.period else has if len(has) == 1 else {p for p in pages[x.slide].years if p in has}
            if len(of) == 1 and of <= has:
                x = replace(x, period=f"{next(iter(of))}-{next(iter(said)):02d}", words=frozenset(w for w in x.words if w not in _MONTH_STEMS))
        elif not said:
            x = _of_a_quarter(x, years)
        out.append(x)
    return out


_TIME_NAMES = frozenset(map(_stem, "january february march april may june july august september october november december spring summer autumn winter quarter half month week year".split()))
_AT_A_TIME = frozenset(map(_stem, "last this previous prior now today then before after current earlier later start end first second third fourth vorjahr aktuell heute damals vorher nachher avant après aujourd'hui السابق الحالي اليوم".split()))
_ANY_TABLE = _GENERAL - frozenset(map(_stem, "cost costs sales sale revenue margin profit loss income cash growth ratio share people staff customer customers finance money plant company business".split()))


def _in_a_table(x):
    return x.where.startswith(("table", "the table", "chart", "the chart"))


def _one_subject(out):
    """"Rival Aldra serves 300,000 clients with 1,856 staff": who does it stands once, and holds for every figure of the sentence."""
    told = {}
    for t in out:
        x = t.item
        if _in_a_table(x):
            continue
        key = x.slide, x.group, x.said
        label = _level(x.label)
        before = label.partition(_level(x.shown))[0]
        if t.like and t.like[1] & _words_in(before):
            told.setdefault(key, t.like[1])
        if key in told and not t.like and t.state == "traced" and t.by in ("source", "chat") and not _VERB.search(before) and not told[key] & (t.fact.words | t.fact.more | _words_in(_level(t.fact.quote)) if t.fact else frozenset()):
            f = t.fact
            t.state, t.by, t.fact, t.like = "untraced", "", None, (f, told[key])
            t.why = f'no source has this figure for "{" ".join(sorted(told[key]))}"; {f.shown} is in {_file_said(f.file)} for another one: {f.place}, "{f.quote[:120]}"'


_RIVAL = re.compile(r"(?i)(?:^|[.:;,]|\s[-–]|(?<!\w)(?:and|but|while|und|et))\s*(?:(?:our |the |a |its |one )?(?:best |nearest |largest |main |closest |biggest )?(?:rivals?|competitors?|peers?)|wettbewerber\w*|konkurrent\w*|concurrents?|منافس\w*|المنافس\w*)(?!\w)")


def _by_its_name(t):
    """Whether the figure was found under its whole name and its time. A list with a row for each year has the shop in two rows, and both are right."""
    x, f = t.item, t.fact
    own = x.words - {x.period} - _FILL
    return bool(own) and own <= f.words | f.more and _when(x.period, f.period) > 1 and bool(f.period or not x.period)


def _sheet_of(f):
    m = re.match(r"(.*)!|table \d+", f.place)
    return f.file, m[0] if m else ""


def _laid_over(out, known):
    """A table or a chart whose names are in another language than the source, laid over the table it comes from: every line of the one has to be
    one line of the other. Then "Berne" is the row Bern without a dictionary, two figures in each other's place are not traced, and an odd
    figure among right ones is held against the cell it should come from."""
    groups = {}
    for t in out:
        if _in_a_table(t.item) and t.item.raw and _digits_that_count(t.item.raw) > 1:
            groups.setdefault(t.item.group.rpartition("/")[0], []).append(t)
    for some in groups.values():
        if len(some) < 3 or all(t.firm and t.state == "traced" for t in some) or len(some) > 400:
            continue
        cands = {}
        for t in some:
            got = {}
            for f, _, _ in known.worth(t.item, _sense(t.item.words, t.item.value)[1]):
                if f.col >= 0 and not f.end and _when(t.item.period, f.period) > 1:
                    got[f.file, f.place] = f
                if len(got) > 60:
                    break
            cands[id(t)] = sorted(got.values(), key=lambda f: f.place.endswith(_HIDDEN))
        sheets = collections.Counter(k for t in some for k in dict.fromkeys(_sheet_of(f) for f in cands[id(t)]))
        best = None
        for sheet, many in sheets.most_common(3):
            if many < 2:
                continue
            wide = len({t.item.group for t in some}) > 1         # a line of the slide is a row of its table, or the only series
            for by_row in (True, False):                         # and in the source a row or a column
                got = _lay(some, cands, sheet, wide, by_row)
                if got and (best is None or got[0] > best[0]):
                    best = got
        if best:
            _settle_lines(best, cands, known)
            if best[0] > 3 and len(best[1]) > 1 and len(best[5]) > 1:          # rows and columns, each told by more than one figure
                known.laid.add((some[0].item.slide, some[0].item.group.rpartition("/")[0]))


def _lay(some, cands, sheet, by_pos, by_row):
    """(how many figures fit, {line of the slide: its figures}, {line: its line in the source, or None for two}, which line of the source a fact stands in, sheet)"""
    line_of = (lambda t: t.item.pos) if by_pos else (lambda t: t.item.group.rpartition("/")[2])
    across_of = (lambda t: t.item.group.rpartition("/")[2]) if by_pos else (lambda t: t.item.pos)
    mine, other = (lambda f: f.row if by_row else f.col), (lambda f: f.col if by_row else f.row)
    lines, columns = {}, {}
    for t in some:
        lines.setdefault(line_of(t), []).append(t)
        columns.setdefault(across_of(t), []).append(t)
    if max(map(len, lines.values())) < 2:
        return None
    cross = {}
    for j, ts in columns.items():
        votes = collections.Counter(k for t in ts for k in dict.fromkeys(other(f) for f in cands[id(t)] if _sheet_of(f) == sheet)).most_common(2)
        if votes and votes[0][1] > 1 and 2 * votes[0][1] > len(ts) and (len(votes) < 2 or votes[0][1] > votes[1][1]):
            cross[j] = votes[0][0]
    fits, where = 0, {}
    for i, ts in lines.items():
        votes = collections.Counter(k for t in ts for k in {mine(f) for f in cands[id(t)] if _sheet_of(f) == sheet and (by_row if across_of(t) not in cross else other(f) == cross[across_of(t)])}).most_common(2)
        if votes and votes[0][1] > 1 and (len(votes) < 2 or votes[0][1] > votes[1][1]):
            where[i] = votes[0][0]
            fits += votes[0][1]
        elif len(votes) > 1:
            where[i] = None
    return (fits, lines, where, mine, other, cross, across_of, sheet) if fits > 1 else None


def _settle_lines(best, cands, known):
    _, lines, where, mine, other, cross, across_of, sheet = best
    everything = [one for one in known.in_sheet(sheet)]
    names = {}
    for f, words, _ in everything:
        names.setdefault(mine(f), []).append(words)
    names = {k: frozenset.intersection(*ws) for k, ws in names.items()}
    common = frozenset.intersection(*names.values()) if len(names) > 1 else frozenset()
    over = {}
    for f, words, _ in everything:
        over.setdefault(other(f), []).append(words)
    over = {k: frozenset.intersection(*ws) for k, ws in over.items()}
    shared = frozenset.intersection(*over.values()) if len(over) > 1 else frozenset()

    def of_another(x, f):                                        # "Zurich 86.7": the 86.7 stands in the right column, and in the row Bern
        mine_too = x.words - shared - _FILL
        return not mine_too & over[other(f)] and any(mine_too & (w - over[other(f)]) for k, w in over.items() if k != other(f))
    taken = collections.Counter(v for v in where.values() if v is not None)
    for i, ts in lines.items():
        at = where.get(i, "")
        own = frozenset.intersection(*(t.item.words for t in ts)) - common - _FILL
        if at is None:                                           # its figures stand in two lines of the source
            if not any(t.firm and t.state == "traced" for t in ts):
                for t in ts:
                    if t.state == "traced" and t.by == "source" and not _by_its_name(t):
                        f = t.fact
                        t.state, t.by, t.fact, t.why = "untraced", "", None, f'the figures beside it are from another row than this one: {_file_said(f.file)}, {f.place}, "{f.quote[:120]}"'
            continue
        if at == "" or taken[at] > 1 or not own & names[at] and any(own & (w - names[at]) for k, w in names.items() if k != at):
            continue                                             # the name on the slide is that of another line of the source
        hit = {id(t): next((f for f in cands[id(t)] if _sheet_of(f) == sheet and mine(f) == at and other(f) == cross.get(across_of(t), other(f)) and not of_another(t.item, f)), None) for t in ts}
        good = sum(f is not None for f in hit.values())
        for t in ts:
            f, x = hit[id(t)], t.item
            if t.firm and t.state == "traced" or t.state == "differs" or t.by in ("chat", "assumed"):
                continue
            if f is not None:
                if t.state != "traced" or t.fact is not f:
                    t.state, t.by, t.fact, t.why, t.should, t.doubt, t.others = "traced", "source", f, "", "", None, []
                t.firm = True
                continue
            j = across_of(t)
            g = [one for one in everything if mine(one[0]) == at and (other(one[0]) == cross[j] if j in cross else bool(x.period) and one[0].period == x.period)]
            g = g[0] if len(g) == 1 else None
            if g is None or own & names[at] and not x.words - names[at] - _FILL - known.by_word.keys() or _stands(x, _sense(x.words, x.value)[1], g[0], g[2]) != "other":
                continue
            if good >= 2 and good > len(ts) - good and g[0].file in known.sure and not _NOT_NOW.search(_level(f"{x.label} {_over_of(x)}")) and not _MADE.search(_level(f"{x.label} {_over_of(x)}")):
                t.state, t.by, t.fact, t.should, t.why, t.doubt = "differs", "source", g[0], g[0].shown, "the figures beside it are from this row of the source", None
            else:
                t.should, t.why = g[0].shown, f'the figures beside it are from the row "{g[0].quote[:120]}" ({_file_said(g[0].file)}, {g[0].place}), which has {g[0].shown} here'


def _worked_out_again(out, known):
    """An index and a running total from the figures of the source: 100, 110, 125 for 80, 88, 100, and 80, 168, 268."""
    lines = {}
    for t in out:
        if _in_a_table(t.item) and t.item.period:                # the sums say it, whatever they are called
            lines.setdefault((t.item.group.rpartition("/")[0], t.item.words), []).append(t)
    for line in lines.values():
        line, said = sorted(line, key=lambda t: t.item.period), any(_made(t.item, known.pages[t.item.slide]) for t in line)
        if len(line) < 2 or len({t.item.period for t in line}) < len(line) or all(t.state == "traced" for t in line):
            continue
        names = line[0].item.words
        words = frozenset(w for w in names if not _MADE.search(w)) or names
        got = {}
        for f, _, v in known.about(words, names | line[0].item.more, ""):
            if f.unit in ("", *_MEASURES) and f.period:
                got.setdefault((f.file, f.more, f.words), {})[f.period] = (f, v)
        for facts in got.values():
            if any(t.item.period not in facts for t in line):
                continue
            if not said and len(line) < 3:
                continue                                         # of two figures one may add up by chance: 2.8 where 1.2 and 1.6 stand
            base = next((t for t in line if t.item.raw == 100), None)
            ways = [(lambda t: 100 * facts[t.item.period][1] / facts[base.item.period][1], lambda x: x.raw, "worked out against")] if base and facts[base.item.period][1] else []
            first = min(facts)
            ways += [(lambda t, since=since: sum(v for p, (_, v) in facts.items() if since <= p <= t.item.period), lambda x: x.value, "the sum up to") for since in dict.fromkeys((first, line[0].item.period, line[0].item.period[:4]))]
            for work, mine, how in ways:
                if all(abs(work(t) - mine(t.item)) <= 0.5000001 * t.item.step * (1.0 if how.endswith("to") or not t.item.value else abs(t.item.raw / t.item.value)) + 1e-9 * abs(work(t)) + 1e-9 for t in line):
                    for t in line:
                        _prove(t, "sum", f"{how} {(facts[t.item.period][0] if how.endswith('to') else facts[base.item.period][0]).period}, {_file_said(facts[t.item.period][0].file)}, {facts[t.item.period][0].place}")
                    break


def _parts_of_time(line, period):
    """The periods of a row that make up a longer one: the four quarters of 2025, the first six months for "2025 H1"."""
    m = re.fullmatch(r"(\d{4})(?: ([QH])(\d))?", period)
    if not m:
        return []
    for kind, many in ((r"-(\d\d)", 12), (r" Q(\d)", 4), (r" H(\d)", 2)):
        got = {int(k[1]): p for p in line if (k := re.fullmatch(m[1] + kind, p))}
        size = many // {"Q": 4, "H": 2}.get(m[2], 1)
        want = range(1 + size * (int(m[3] or 1) - 1), 1 + size * int(m[3] or 1))
        if size > 1 and all(n in got for n in want):
            return [got[n] for n in want]
    return []


def _with_neighbours(out):
    """What a table or a chart measures is told by its rows together. "Total 104" under "Units sold" is no wrong EUR 213m: no figure
    beside it is in that source. Digits of the source itself, in another unit or in each other's place, need no neighbour."""
    key = lambda t: (t.item.group.rpartition("/")[0], t.fact.file)
    of_source = [t for t in out if t.fact and t.by == "source" and _in_a_table(t.item)]
    agree = {key(t) for t in of_source if t.state == "traced"}
    wrong = [(t, key(t), t.fact) for t in of_source if t.state == "differs"]
    for t, k, _ in wrong:
        if k not in agree and abs(t.item.raw) != abs(t.fact.raw) and not any(k == other and _stands(t.item, t.item.value, f, f.value) == "same" for _, other, f in wrong):
            f = t.fact
            t.state, t.by, t.fact, t.why = "untraced", "", None, f'{_file_said(f.file)} has {f.shown} under this name, but nothing shows that it measures the same: {f.place}, "{f.quote[:120]}"'


def _times_added(out, known):
    """A half-year and a year from the quarters of the source, and the share a region has in the growth of all of them. Where most figures of a
    table are such sums, one that is not is told as it is."""
    tables = {}
    for t in out:
        x = t.item
        if t.state != "untraced" or x.end:
            continue
        words, value = _sense(x.words, x.value)
        if re.fullmatch(r"\d{4}(?: [QH]\d)?", x.period) and x.unit not in ("%", "pp", "x"):
            lines = {}
            for f, _, _ in known.about(words, x.more, x.unit):
                if f.period.startswith(x.period[:4]) and f.period != x.period and _curs_agree(x.cur, f.cur) and f.unit == x.unit:
                    lines.setdefault((f.file, f.more, f.words - _MONTHS_READ), f)
                if len(lines) > 3:
                    break
            if len(lines) == 1:
                f = next(iter(lines.values()))
                line = known.line_of(f)
                many = _parts_of_time(line, x.period) if x.period not in line else []
                if many:
                    worth = sum(line[p][1] for p in many)
                    fits = abs(worth - value) <= 0.5000001 * (x.step + sum(line[p][0].step for p in many)) + 1e-9 * abs(worth)
                    if fits:
                        _prove(t, "sum", f"the sum of {many[0]} to {many[-1]}, {_file_said(f.file)}, {f.place}")
                    if _in_a_table(x):
                        tables.setdefault(x.group.rpartition("/")[0], []).append((t, fits, worth, many, f))
    for some in tables.values():
        good = sum(fits for _, fits, *_ in some)
        for t, fits, worth, many, f in some:
            if not fits and good >= 2 and good > len(some) - good and f.file in known.sure and _digits_that_count(t.item.raw) > 1 and not _NOT_NOW.search(f"{t.item.label} {_over_of(t.item)}"):
                _refute(t, "rule", f"{many[0]} to {many[-1]} add up to {_num(worth, t.item)} ({_file_said(f.file)}, {f.place})", _num(worth, t.item))


_ABOVE_ZERO, _BELOW_ZERO = (frozenset(map(_stem, w.split())) for w in ("surplus profit gain überschuss gewinn excédent bénéfice فائض ربح", "deficit loss shortfall fehlbetrag verlust déficit perte عجز خسارة"))


_PLAN_STEMS = frozenset(map(_stem, "budget plan target forecast goal ziel objectif base downside upside case الميزانية الخطة".split()))
_ACTUAL = frozenset(map(_stem, "actual actuals result ist réel réalisé réalisation فعلي الفعلي".split()))


_MOVED_IT = re.compile(r"(?i)(?<!\w)(?:lift(?:s|ed)?|rais(?:es|ed?)|cuts?|push(?:es|ed)?|brings?|brought|takes?|took|driv(?:es|en|e)|drove|reduc(?:es|ed?)|increas(?:es|ed?)|lower(?:s|ed)|boost(?:s|ed)?|help(?:s|ed)|sen[dt]s?|pull(?:s|ed)?)\s+"
                       r"(?:the |our |its |total |group )*(?P<what>[^\d,.;:]{3,60}?)\s+(?:up |down |back )?(?:to|by|from)\s*$")


_OWN_SUM = "its sum gives "
_GRAMMAR_ONLY = frozenset(map(_stem, "the a an of in for at to was is were are be total and".split())) | {""}
_ONLY_JOINS = frozenset("the a an of in and by is was are were le la les l un une d du de des et der die das den dem des ein eine und von im ist war و في من".split())


def _only_the_same_figure(out, known):
    """The one place that lets a figure be told as differing from its source. Whether it differs on purpose nobody here can know, so nothing is
    judged: the slide has one value, the source another, and both are said. What has to hold is that they are the same figure: name, time, unit and
    money are each read from a label on the slide and from a label of one cell or sentence of the source, and nothing is left over on either side.
    Where that is open, where two sources disagree and where the script has said how the figure came about it is "not traced", with the line of
    the source beside it. Apart from that only the writer's own sum that gives something else is told, and one point off a rule that a source states."""
    homes, changed = _homes(out), _changed_places(out)
    for t in out:
        x, f = t.item, t.fact if t.state == "differs" else t.doubt
        if t.state == "traced" or t.state == "untraced" and (f is None or not t.why.startswith(_ELSE_SAID)):
            continue
        if t.state == "differs" and (t.by != "source" or f is None):
            if t.why.startswith(_OWN_SUM) or t.by == "rule" and _in_a_table(x):
                continue
            why = t.why                               # rows and total, or two columns: how they belong together is a guess
        elif c := _handed_over(x, known):
            why = f'the script gives it as {"assumed" if not _looks_sum(c["how"]) else "worked out (" + c["how"] + ")"}{_without_a_source(c["how"], known)}, and {_file_said(f.file)} says {_worth_said(f)} under the same name: {f.place}, "{f.quote[:120]}"'
        elif said := _said_elsewhere(x, f, known):
            t.stands = True
            of = "the message" if known.kinds.get(said.file) == "chat" else _file_said(said.file)
            why = f'{of} says {said.shown} ("{said.quote[:80]}"), and {_file_said(f.file)} says {_worth_said(f)}: {f.place}, "{f.quote[:120]}"'
        elif (g := _is_the_same_figure(x, f, known, homes, id(t) in changed)) and not _of_other_rows(x, g, out, known, homes):
            t.state, t.by, t.fact, t.should, t.doubt, t.why = "differs", "source", g, g.shown, None, "the source has another value for the same figure"
            continue
        elif t.state == "untraced":
            continue
        else:
            why = f'{_ELSE_SAID}, but not for sure of the same figure: {_file_said(f.file)}, {f.place}, "{f.quote[:120]}"'
        t.state, t.by, t.fact, t.should, t.why, t.doubt, t.remark = "untraced", "", None, "", why, f, True


def _own_name(x, known):
    """The words that tell a figure from those beside it: "Leeds", and not "sales", in a table of the sales of three shops."""
    words = x.words - {x.period} - _FILL or x.words
    for line in (x.group, x.group.rpartition("/")[0]) if _in_a_table(x) else ():
        beside = [y.words for y in known.items if y.words != x.words and y.group.startswith(line + "/" * (line != x.group)) and (line != x.group or y.group == line)]
        if beside and (own := words - frozenset.intersection(*beside)):
            return own
    return words


def _of_other_rows(x, f, out, known, homes):
    """Whether the figure is of other rows than the one of the source: a total of the rows that the slide shows, or "Other" with a row in it that the
    slide leaves out."""
    column = {g.row: g for g, *_ in known.in_sheet(_sheet_of(f)) if g.col == f.col and g.unit == f.unit and g.row != f.row} if f.col >= 0 else {}
    of_all = (f.words | x.words) & _TOTAL_WORDS or len(column) > 1 and abs(sum(g.value for g in column.values()) - f.value) <= 0.5 * (len(column) + 1) * f.step
    at, lines = lambda y: (y.pos, int(y.group.rpartition("/")[2])), {}
    for o in out if of_all else ():
        if o.item is not x and o.item.slide == x.slide and _in_a_table(o.item) and o.item.unit == x.unit:
            for key in ((o.item.group, o.item.period), (o.item.group.rpartition("/")[0], "row", o.item.pos)):
                lines.setdefault(key, []).append(o.item)
    for line in lines.values():
        for some in (line, [y for y in line if at(y) < at(x)], [y for y in line if at(y) > at(x)]):
            total, half = sum(y.value for y in some), 0.5000001 * (x.step + sum(y.step for y in some))
            if len(some) > 1 and abs(total - x.value) <= half and abs(total - f.value) > half or len(some) > 2 and abs(total / len(some) - x.value) <= x.step:
                return True                                      # what stands over it or under it adds up to it, or it is their mean
    if not column or not _in_a_table(x):
        return False
    shown = {g.row for _, g in homes.get((x.slide, x.group.rpartition("/")[0]), (0, ()))[1] if _sheet_of(g) == _sheet_of(f)}
    left = [g.value for row, g in column.items() if row not in shown and not g.words & _TOTAL_WORDS]
    return bool(left) and bool(of_all or any(abs(abs(x.value - f.value) - abs(v)) <= x.step for v in (*left, sum(left)) if v))


_ELSE_SAID = "the source says something else"
_NEUTRAL = frozenset(w for words in (                            # they join a name to a figure and say nothing about either
    "to from at with than against on as it its has have had about some around so there we our they their this that which into out was is were are be been came come stands stood reach reached reaches amounts",
    "zu zum zur auf bei mit gegen als nach es wir unser hat haben rund etwa sind waren erreichte beträgt betrug", "en à au aux contre avec sur par que qui il elle nous notre environ sont était atteint s'élève", "من إلى على مع عن بلغ بلغت هو هي نحو حوالي كان كانت")
    for w in (_stem(one) or one for one in words.split())) | {one for one in "reach to from at with than against on as it its has have had was is were are be auf bei mit zu en من إلى على".split()}
_NOT_NEUTRAL = frozenset(map(_stem, "closed ended pass passed outstanding remain remains remained respondent respondents".split()))          # "Stores closed" are not the stores
_RID_OF = frozenset(map(_stem, "lost lose loses close closes closed verlor verliert perd perdu خسر".split()))
_MEANT = re.compile(r"(?i)(?<!\w)(?:wants?|asks? for|has to|have to|needs? to|must|should|aims?|is to|requires?|soll\w*|muss|müssen|will|doit|doivent|vise|يجب|نريد)(?!\w)")
_UP_OR_DOWN = re.compile(r"(?i)(?<!\w)(?:go(?:es)? |went |gone |come |came )?(?:up|down)(?!\w)")
_OTHER_WORDS = "in other words"
_MERE_VERBS = frozenset("made make makes gave give gives run runs ran go goes went comes show shows shown moved also still now leave leaves ont company".split())
_SAID_WHEN = _TIME_NAMES | _AT_A_TIME | frozenset(map(_stem, "ago only just already".split()))
_TURNED = re.compile(r"(?i)(?<!\w)(?:not|no|never|none|without|n't|cannot|nicht|kein\w*|nie|ohne|pas|jamais|sans|aucun\w*|لا|لم|لن|ليس\w*|غير|بدون)(?!\w)|n't(?!\w)")
_ROUGHLY = re.compile(r"(?i)(?<!\w)(?:about|around|some|roughly|approximately|approx|nearly|almost|circa|ca|rund|etwa|fast|knapp|environ|près de|quasi|نحو|حوالي|تقريبا)(?!\w)|[~≈]")
_A_STRETCH = re.compile(r"(?i)(?<!\w)(?:(?:a|per|each|every|pro|je|par|في|كل) ?(?:month|week|day|quarter|hour|monat|woche|tag|quartal|mois|semaine|jour|trimestre|شهر|أسبوع|يوم|ربع)|(?:over|within|across|in|for|über|sur|en|خلال) (?:the )?(?:last |past |next )?(?:\d+|two|three|four|five|six|ten|zwei|drei|vier|fünf|deux|trois|quatre|cinq) (?:years|months|quarters|weeks|days|jahre\w*|monate\w*|ans|années|mois))(?!\w)")


def _only_told_as_the_source_has_it(out, known, pages):
    """The one place that lets a figure keep "traced". That its value stands in a source is not enough: the slide has to say of it what the
    source says. A word of its sentence, its row, its column or its title that the source does not have there, a "not", another stretch of
    time or a rise where the source has a fall leaves it "not traced", with the line of the source to read beside it. It accuses nobody."""
    row_of = lambda x, f: (x.slide, x.group.rpartition("/")[0], _sheet_of(f), f.row)
    below = {row_of(t.item, t.fact) for t in out if t.state == "traced" and t.by == "source" and t.fact and t.fact.col >= 0 and t.fact.value < 0 and t.item.raw < 0 and _in_a_table(t.item)}
    for t in out:
        x, f = t.item, t.fact
        if t.state != "traced" or t.by not in ("source", "chat") or f is None:
            continue
        if more := _of_a_part(x, f, known, pages[x.slide]) if t.by == "chat" else _told_otherwise(x, f, known, pages[x.slide]) or (f.value < 0 < x.raw and f.col >= 0 and row_of(x, f) in below and "without its minus, which stands beside it in the same row"):
            t.state, t.by, t.fact, t.remark, t.stands = "untraced", "", None, True, True
            t.why = f'{_file_said(f.file)} has {_worth_said(f)}, but {more}: {f.place}, "{f.quote[:120]}"'


def _with_a_true_reason(out, known):
    """What is said beside a figure that is not traced. A line of the source that has its very value and is about the same is quoted before one
    that has another value, and "no source" is only said where there is none. A figure of one month is never held against the sum of a year."""
    for t in out:
        x, f = t.item, t.seen or t.doubt
        nothing = t.why.startswith(_NOTHING_FOUND)
        if t.state != "untraced" or not nothing and not (f and t.why.startswith((_ELSE_SAID, "it may be the figure of"))):
            continue
        ours = (x.words | x.more) - _FILL
        near = lambda g: len(ours & (g.words | g.more)) + sum(_kin(w, g.words) for w in ours - g.words)
        there = [g for g, *_ in known.worth(x, x.value) if g.unit == x.unit and _curs_agree(x.cur, g.cur)]
        if f and not nothing:
            there = [g for g in there if near(g) and (g.col >= 0 and _sheet_of(g) == _sheet_of(f) and g.row == f.row or g.col < 0 and (g.file, g.place) == (f.file, f.place) or near(g) >= near(f))]
        else:
            there = [g for g in there if near(g) or _digits_that_count(x.raw) > (1 if len({(g.file, g.place) for g in there}) == 1 else 2)]
        if there:
            g = max(there, key=lambda g: (near(g), _when(x.period, g.period), g.file in known.sure))
            named = "as the value before" if g.end == "was" or g.col < 0 and _was_before(g.quote, g.shown) else "not under this name" if not x.period or not g.period or _when(x.period, g.period) or not ours <= g.words | g.more else f"not for {x.period}"
            if named.startswith("not for ") and f and f.period == x.period:
                named += f" ({_worth_said(f)} there)"
            t.remark, t.doubt, t.stands = True, g, True
            t.why = f'{_file_said(g.file)} has {_worth_said(g)}, but {named}: {g.place}, "{g.quote[:120]}"'
        elif f and len(x.period) > 4 and len(f.period) < 5 and f.col >= 0:
            pick = min(sorted(ours & f.words), key=lambda w: len(known.by_word[w]), default=None)
            own = [g for g, *_ in known.by_word.get(pick, ()) if g.period and _when(x.period, g.period) > 1 and g.unit == x.unit and f.words & g.words - _FILL and (ours & f.words) - _FILL <= g.words | g.more]
            t.doubt = own[0] if len({(g.file, g.place) for g in own}) == 1 else None
            t.why = f'{_ELSE_SAID}, but not for sure of the same figure: {_file_said(own[0].file)}, {own[0].place}, "{own[0].quote[:120]}"' if t.doubt else f"no source says it for {x.period}"


def _in_another_language(x, f, known, page):
    """Whether a figure stands in a table that was laid over one of a source in another language, see _laid_over()."""
    return (x.slide, x.group.rpartition("/")[0]) in known.laid and _tongue(f"{page.title} {_over_of(x)} {x.label} {' '.join(page.sources)}") not in ("", "en", _tongue(f"{f.quote} {f.label}"))


def _by_place_alone(out, known, pages):
    """Marks the figures that are found and not proved: value, year and place fit, and the name of the row or of the column is in another
    language in the source. Two rows that changed places on the slide fit as well, so a person has to look at the names."""
    lines, marked = {}, set()

    def name_of(f, by):
        """The words that only the row, or only the column, of a cell has in its table."""
        key = _sheet_of(f), by
        if key not in lines:
            got = {}
            for g, words, _ in known.in_sheet(key[0]):
                at = getattr(g, by)
                got[at] = got[at] & words if at in got else words
            common = frozenset.intersection(*got.values()) if len(got) > 1 else frozenset()
            lines[key] = {at: frozenset(w for w in words - common if re.search(r"[^\W\d_]", w)) for at, words in got.items()}
        return lines[key].get(getattr(f, by), frozenset())
    for t in out:
        x, f = t.item, t.fact
        if t.state == "traced" and t.by == "source" and f and f.col >= 0 and _in_a_table(x) and _in_another_language(x, f, known, pages[x.slide]):
            ours = _sense(x.words, 0)[0] | x.words
            t.unnamed = any(theirs and not theirs & ours for theirs in (name_of(f, "row"), name_of(f, "col")))
            if t.unnamed:
                marked.add((f.file, f.place))
    for t in out:                                                # the title says again what the table under it says
        t.unnamed |= t.state == "traced" and t.by == "page" and t.fact is not None and (t.fact.file, t.fact.place) in marked


def _told_otherwise(x, f, known, page):
    """What the slide says of a figure and the source does not, in words for its writer, or ""."""
    if then := _at_another_time(x, f, known, page):
        return then
    if len(x.period) == 4 and len(f.period) > 4 and _sense(f.words, 0)[0] & _FLOWS:
        return f"for {f.period} alone"
    if re.fullmatch(f.period + r"-\d\d", x.period) and _sense(f.words, 0)[0] & _FLOWS:
        return f"for the whole of {f.period}"
    if part := _of_a_part(x, f, known, page):
        return part
    if _in_a_table(x):
        spoken = _spoken_of(f, known) | known.everywhere | known.told
        if _in_another_language(x, f, known, page):
            return ""                                            # its names are in another language, and all its figures tell which row and which column they are
        left = {w for w in _as_written(x.label, x.shown) - spoken - _NEUTRAL if not any(c.isdigit() for c in w)}
        if x.unit == f.unit:
            left.discard(f.unit)                                 # "Tonnes" over figures in tonnes
        left = _but_its_month(left, f)
        if not _PLANS.search(f"{f.quote} {f.label} {' '.join(f.more)}"):
            left = {w for w in left if not _AS_IT_WAS.fullmatch(w)}                                    # "Actual" over figures that no word calls a plan
        if _MEANT.search(_level(f.quote)):
            left -= _PLAN_STEMS                                  # "Goal" over what "the board wants"
        if left or any(re.fullmatch(r"[A-Z]", name.strip()) and not re.search(rf"(?<!\w){name.strip()}(?!\w)", f"{f.quote} {f.label}") for name in x.label.split(",")):
            return f'not under the name "{x.label[:60]}"'
        table = x.group.rpartition("/")[0]
        both = any(_NOT_NOW.search(_level(y.label)) for y in known.items if y.slide == x.slide and y.group.rpartition("/")[0] == table) and not _NOT_NOW.search(_level(x.label))
        who = _who_is_who(x, f, page)
        for title in (_over_and_corner(x, page), page.title):
            if who:
                title = _WHO.sub(" ", title)
            if both or _MEANT.search(_level(f.quote)):
                title = _NOT_NOW.sub(" ", _level(title))         # "against the 60% target": the target is a series of its own there
            if title and (_of_a_case(_COMPARED_WITH.sub(" ", title), spoken | known.deck_says) or _names_another(title, spoken | known.deck_says)):
                return f'the slide says "{title[:60]}" over it'
        return ""
    theirs = _level(f"{f.quote} {f.label}").replace("_", " ")
    if _TURNED.search(_level(x.label)) and not _TURNED.search(theirs):
        return "does not say it with a \"not\""
    if (m := _A_STRETCH.search(_level(x.label))) and m[0] not in theirs and not _PART_OF_YEAR.search(theirs):
        return f'not "{m[0]}"'
    bound = any(p.search(text) for p in (_LIMIT_SAID, _BOUND_ANY) for text in (_level(x.label), theirs))
    if f.col < 0 and x.unit == f.unit and x.raw and f.raw and abs(x.value / x.raw - f.value / f.raw) < 1e-9 * abs(f.value / f.raw) and abs(abs(x.raw) - abs(f.raw)) > 0.5000001 * (_last_place(x.raw) if not bound else _last_place(x.raw, False)) \
            and not _ROUGHLY.search(_level(x.label)):
        return "with another value"                         # "at most 50%" is not what "at most 55%" says
    moved = x.words & _MOVES or _words_in(_level(x.said)) & _MOVES
    if f.col < 0 and len(moved) == 1 and len(theirs_move := _words_in(theirs) & _MOVES) == 1 and moved != theirs_move:
        return "it says that it went the other way"
    if (f.end == "was" or f.col < 0 and _was_before(f.quote, f.shown)) and not (x.end == "was" or _was_before(x.said, x.shown) or x.period and x.period == f.period
            and not any(g.period == f.period and g.unit == f.unit and g.end != "was" and not _was_before(g.quote, g.shown) for g, *_ in known.in_quote(f))):          # under "Report for 2025" the value of a year earlier has that year too
        return "as the value before"
    if f.col < 0:                                                # "approved EUR 4.0m for Lyon and rejected EUR 6.5m for Metz": what is said there of another figure
        own, mine = _as_written(f.label, f.shown), _as_written(x.label, x.shown)
        theirs = frozenset().union(*(_as_written(g.label, g.shown) for g, *_ in known.in_quote(f) if g.shown != f.shown)) - own
        of_them = re.search(r"\d%?\s+(?:of|von|sur|من)\s+(?:the |all |our |den |les )*$", _level(x.said).partition(_level(x.shown))[0])
        if _EARLIER.search(_level(f.label)) or of_them:          # "12 of the 31 aircraft are leased": what follows is said of the 12
            own = frozenset()                                    # "(previous year: EUR 231.0m)" is the same thing at another time
        if (stray := mine & theirs - _NEUTRAL - _SAID_WHEN) and any(not w.isdigit() for w in own - mine - _NEUTRAL - _SAID_WHEN - _MOVES - _FILL - _LIMIT_WORDS):
            return f"\"{sorted(stray)[0]}\" is said there of another figure"
    if x.words & _BELOW_ZERO and f.words & _ABOVE_ZERO and f.value > 0:
        return "with the other sign"                             # "a deficit of 4.9" where the row "Surplus / (deficit)" has 4.9
    words = (_as_written(f.quote) if f.col < 0 else _spoken_of(f, known)) | f.words | f.more | known.everywhere
    label, went = _level(x.label), _way_it_went(x.label)
    if went and x.end != "was" and f.col >= 0 and (before := _value_before(f, known)) is not None and (f.value - before) * went < 0:
        return "it went the other way there"
    if went:
        label = _UP_OR_DOWN.sub(" ", label)
    if (m := _MOVED_IT.search(_ABOUT.sub("", label.partition(_level(x.shown))[0]))) and (what := _words_in(m["what"]) - _FILL) and what <= words:
        label = m["what"] + label.partition(_level(x.shown))[2]                      # "Lower grades cut copper sold to 106.9 kt" gives a figure for the copper sold
    left = {w for w in _as_written(label, x.shown) - words - _NEUTRAL - _MOVES - _SAID_WHEN - (_FILL - _NOT_NEUTRAL) if not any(c.isdigit() for c in w) and w not in _MERE_VERBS}
    left = {w for w in left if not _kin(w, words)}               # "Mitarbeitern" and "Mitarbeiter"
    if words & _STAFF:
        left -= _STAFF | {"people"}
    if not f.more & _PLACES:
        left -= _SELF                                            # "The group runs 90 sites", where the source has "Sites, 90"
    if _MEANT.search(_level(f.quote)) or (f.words | f.more) & _PLAN_STEMS:
        left -= _as_written(" ".join(m[0] for m in _MEANT.finditer(label))) | _LIMIT_WORDS          # "NPS must reach 45" under the heading "Goal"
    left = _but_its_month(left, f)
    if f.value < 0:
        left -= _RESULT_WORDS | _RID_OF                          # a loss is a result below zero
    if known.kinds.get(f.file) == "chat":
        return ""                                                # the person knows what they wrote
    if f.col < 0 and sum(y.said == x.said and y.slide == x.slide and any(y.unit == g.unit and y.raw == g.raw for g, *_ in known.in_quote(f)) for y in known.items) > 2:
        return ""                                                # three figures of one sentence of the source in one sentence of the slide: it is that statement, in other words
    if left - (_DOES - _RID_OF if f.col >= 0 else frozenset()):
        return _OTHER_WORDS
    return ""


_LATEST = re.compile(r"(?i)(?<!\w)(?:this year|current year|now|today|currently|latest|after(?!\s+\w)|cy|heute|jetzt|aktuell\w*|dieses jahr|aujourd'hui|cette année|هذا العام|الآن|اليوم)(?!\w)")
_THE_YEAR_BEFORE = re.compile(r"(?i)(?<!\w)(?:(?:last|previous|prior|preceding) year|(?:a )?year (?:ago|earlier|before)|before(?!\s+\w)|then|py|vorjahr\w*|letztes jahr|voriges jahr|damals|l'an dernier|l'année (?:dernière|précédente)|avant|العام (?:الماضي|السابق)|سابقا)(?!\w)")


def _last_place(raw, tens=True):
    """What the last digit of a number is worth: 0.1 in 24.3, and 100 in 1,200, which rounds 1,187. A limit is not rounded."""
    text = f"{abs(raw):.10g}"
    whole, _, rest = text.partition(".")
    return 10.0 ** -len(rest) if rest or not tens else 10.0 ** min(len(whole) - len(whole.rstrip("0")), len(whole) - 2 if len(whole) > 1 else 0)


def _way_it_went(text):
    """1 for a rise, -1 for a fall, 0 when the words do not say it or say both. "Improved" and "narrowed" are left out: they say it of what is good."""
    text = _level(text)
    ways = {1 if _stem(w) == "growth" else -1 for w in _WORD_IN.findall(text) if _stem(w) in ("growth", "fall") and not re.match(r"(?i)improv|narrow|widen", w)}
    ways |= {1 if m[0].endswith("up") else -1 for m in _UP_OR_DOWN.finditer(text)}
    return ways.pop() if len(ways) == 1 else 0


def _value_before(f, known):
    """What the row of a cell has for the time before it, or, for a goal, for the latest time that was reached."""
    row = [g for g, *_ in known.in_row(f) if g.unit == f.unit and re.fullmatch(r"\d{4}(?:-\d\d)?", g.period) and not (g.words | g.more) & _PLAN_STEMS]
    row = [g for g in row if g.period < f.period] if f.period and not (f.words | f.more) & _PLAN_STEMS else row
    return max(row, key=lambda g: g.period).value if row and len({g.period for g in row}) == len(row) else None


def _at_another_time(x, f, known, page):
    """"This year" over the figure of the year before: which year is meant is told by the years that the source has for that row."""
    text = _level(x.label)
    latest, earlier = _LATEST.search(text), _THE_YEAR_BEFORE.search(text)
    if bool(latest) == bool(earlier) or not re.fullmatch(r"\d{4}", f.period):
        return ""
    beside = known.in_row(f) if f.col >= 0 else known.in_quote(f)
    years = sorted({g.period for g, *_ in beside if re.fullmatch(r"\d{4}", g.period) and g.unit == f.unit and not _PLANS.search(" ".join(g.words | g.more))})
    if len(years) < 2 or latest and f.period == years[-1] or earlier and f.period == years[-2]:
        return ""
    if x.period == f.period or any(p[2] == f.period for p in _periods_in(_level(f"{x.said} {_over_of(x)} {page.title}"))):
        return ""                                                # the slide says which year it is
    return f'for {f.period}, and the slide says "{(latest or earlier)[0]}"'


_COMPARED_WITH = re.compile(r"(?i)(?<!\w)(?:against|versus|vs\.?|than|as|below|above|gegen|gegenüber|als|contre|que)\s+(?:the |our |its |dem |den |das |die |le |la |les )?[\w-]+")


def _names_another(title, spoken):
    """Whether a title has a name that no source has: "Passengers of Norrline" over our own figures."""
    names = {m[0] for m in re.finditer(r"(?<=[^\W\d_][ ,] )[A-ZÀ-Þ][\w'’-]+|(?<=[^\W\d_] )[A-ZÀ-Þ][\w'’-]+|^[A-ZÀ-Þ][\w'’-]+(?=[,:])", title)}
    if _GERMAN.search(title):
        names = {n for n in names if title.startswith(n)}        # every noun has a capital there
    mine = _as_written(title) - _MERE_LIST - _COMMON_WORDS - _FLOWS - _GENERAL          # "Sales, EUR m" names a measure
    return any((w := _stem(n) or n.casefold()) in mine and w not in spoken and n.casefold() not in _MONTH_NO and not _WEIGHED_IN.fullmatch(n) for n in names)


_TONGUES = {"de": re.compile(r"(?i)(?<!\w)(?:der|die|das|den|dem|des|und|ist|sind|je|im|mit|von|für|auf|nach|zum|zur|ein|eine)(?!\w)|[äöüß]"), "fr": re.compile(r"(?i)(?<!\w)(?:le|la|les|des|du|et|est|sont|par|pour|dans|avec|sur|une?|aux?|chiffre|en)(?!\w)|[éèêçàùœ]"),
            "en": re.compile(r"(?i)(?<!\w)(?:the|of|and|is|are|by|for|with|in|to|was|were|our)(?!\w)")}


def _tongue(text):
    """The language of a text by its letters or its small words: "ar", "el", "de", "fr", "en" .., or "" when it does not say."""
    if m := re.search(r"[\u0370-\u03ff\u0400-\u04ff\u0590-\u05ff\u0600-\u06ff\u3040-\u9fff\uac00-\ud7af]", text):
        return unicodedata.name(m[0], "?").split()[0].lower()
    many = {k: len(p.findall(text)) for k, p in _TONGUES.items()}
    best = max(many, key=many.get)
    return best if many[best] else ""


def _changed_places(out):
    """The figures of one slide of which two stand in each other's place: each has the value that the source gives for the other."""
    lines, got = {}, set()
    for t in out:
        f = t.fact if t.state == "differs" and t.by == "source" else t.doubt if t.state == "untraced" else None
        if f and _digits_that_count(t.item.raw) > 1:
            lines.setdefault((t.item.slide, t.item.group.rpartition("/")[0] if _in_a_table(t.item) else t.item.said), []).append((t, f))
    for line in lines.values():
        for i, (a, f) in enumerate(line):
            for b, g in line[:i]:
                if a.item.unit == b.item.unit and _sheet_of(f) == _sheet_of(g) and all(_stands(t.item, _sense(t.item.words, t.item.value)[1], h, _sense(h.words, h.value)[1]) == "same" for t, h in ((a, g), (b, f))):
                    got |= {id(a), id(b)}
    return got


def _said_elsewhere(x, f, known):
    """The value of the slide in another source than the table or the sentence that has another one: the person's message, whatever its language, or a
    file that has it for the same thing or the same time. Only where it is said of another row of that table, or of another year, does it excuse nothing."""
    rows = {w for g, *_ in (known.in_sheet(_sheet_of(f)) if f.col >= 0 else ()) for w in g.words - f.words}
    own = _own_name(x, known)
    for g, *_ in known.worth(x, _sense(x.words, x.value)[1]):
        if g.period and x.period and _when(x.period, g.period) < 1 or g.words & rows and not g.words & x.words:
            continue
        if known.kinds.get(g.file) == "chat":
            return g
        same = _sheet_of(g) == _sheet_of(f) if g.col >= 0 and f.col >= 0 else (g.file, g.place) == (f.file, f.place)
        if not same and (own & (g.words | g.more | _words_in(_level(g.quote))) or g.file != f.file and g.period and g.period == x.period):
            return g
    return None


def _handed_over(x, known):
    """The entry of d.figures() that has this very value with a sum that works out, or as an assumption: whatever a source says, the writer has said
    how it came about."""
    for c, a, worth in known.claims:
        how = str(c.get("how") or "")
        if not how or a.unit != x.unit or not _curs_agree(a.cur, x.cur) or abs(abs(worth) - abs(x.value)) > 1e-9 * abs(worth) + 1e-9 and not (not a.scale and not a.cur and abs(a.raw) == abs(x.raw)):
            continue
        if _works_out(how, a) if _looks_sum(how) else _ASSUMED.search(how) and (_is_about(c, x, known.pages[x.slide]) or not re.search(r"[^\W\d_]{3}", str(c.get("name") or ""))):
            return c                                             # "price rise": 12% assumed is no word on the snacks, and a name such as "s" may be anybody's
    return None


def _works_out(how, a):
    got = _safe_sum(how)
    return got is not None and any(abs(abs(got) * k - abs(a.raw)) <= a.step * (1 + 1e-9) for k in (1.0, 100.0, 0.01, *_POWERS[:3], *_POWERS[5:8]))


def _homes(out):
    """{table or chart on a slide: ({table of a source: how many of its figures are traced to it}, [(figure, its cell)])}."""
    homes = {}
    for t in out:
        if _in_a_table(t.item) and t.state == "traced" and t.by == "source" and t.fact and t.fact.col >= 0:
            count, pairs = homes.setdefault((t.item.slide, t.item.group.rpartition("/")[0]), (collections.Counter(), []))
            count[_sheet_of(t.fact)] += 1
            pairs.append((t.item, t.fact))
    return homes


@functools.lru_cache(maxsize=65536)
def _as_written(text, shown=""):
    """The words of a label as they are written, without its times, its unit and "the", "of" or "in". "Invoices outstanding" is not "Invoices",
    and "To budget" is not "Budget": here no word is taken for one that says nothing."""
    s = _plain(_level(text))
    if shown:
        s = s.replace(_plain(_level(shown)), " ", 1)
    periods = _periods_in(s)
    s = _blank(s, [p[:2] for p in periods])
    s = _blank(s, [m.span() for m in _HEAD_UNIT.finditer(s)])
    return frozenset(_stem(w) or w.casefold() for w in _WORD_IN.findall(s) if w.casefold() not in _ONLY_JOINS and not w.isdigit()) | {p[3] for p in periods if p[3]}


def _spoken_of(f, known):
    """Every word that the table, or the text, of a source has: its names, its headings, what stands over it and what it is called."""
    at = _sheet_of(f) if f.col >= 0 else f.file
    if at not in known.vocabulary:
        facts = [g for g, *_ in (known.in_sheet(at) if f.col >= 0 else [one for one in known.all if one[0].file == f.file])]
        said = {t for g in facts for t in (g.label, g.quote)} if len(facts) < 5000 else {t for g in facts[:5000] for t in (g.label,)}
        known.vocabulary[at] = frozenset().union(*map(_as_written, said), *{g.words | g.more for g in facts}) | _as_written(_named_as(f))
    return known.vocabulary[at]


def _named_as(f):
    """What the file and the sheet of a fact are called."""
    file, sheet = _sheet_of(f) if f.col >= 0 else (f.file, "")
    return re.sub(r"[_-]+", " ", f"{re.sub(chr(92) + '.' + chr(92) + 'w+$', '', _file_said(file))} {sheet.rstrip('!') if sheet.endswith('!') else ''}")


def _says_no_more(said, shown):
    """Whether a sentence is understood whole: every word and every amount in it belongs to a figure that was read from it, or is a time or
    a mere "the", "of" or "was". shown: [(the figure as it stands, the words of its item)]."""
    said, words = _level(said), frozenset()
    for one, names in sorted(shown, key=lambda n: -len(n[0])):
        said, words = said.replace(_level(one), " ", 1), words | names
    for a, b, *_ in reversed(_periods_in(said)):
        said = said[:a] + " " + said[b:]
    return not _amounts_in(said) and _words_in(said) <= words | _GRAMMAR_ONLY


def _is_the_same_figure(x, f, known, homes, changed=False):
    """The fact that is the same figure with another value, or None. Both labels are compared as they are written, and what stands over them counts too:
    a word on either side that the other does not have is something this check does not understand, and then it is open whether the two are one."""
    in_table, page = _in_a_table(x), known.pages[x.slide]
    if f.file not in known.sure or x.open or x.end or f.end:
        return None
    count, pairs = homes.get((x.slide, x.group.rpartition("/")[0]), (collections.Counter(), []))
    home = _sheet_of(f) if f.col >= 0 else None
    at_home = home is not None and count[home] > 1 and count[home] == sum(count.values())          # the figures beside it come from this table, and from no other
    over = _over_and_corner(x, page)
    if _who_is_who(x, f, page):
        over = _WHO.sub(" ", over)
    ours, title, page_says = _as_written(x.label if in_table else x.said, "" if in_table else x.shown), _as_written(_ROW_BY_ROW.sub(" ", over)), _as_written(page.title)
    spoken = _spoken_of(f, known)
    # ---- the slide says nothing that the source does not
    name = _as_written(f.label) if f.col >= 0 else _as_written(f.quote, f.shown) | f.words
    if not in_table:                                             # the other figures of the sentence are no words of it
        ours = {w for w in ours if not any(w in _level(y.shown) and any(c.isdigit() for c in w) for y in known.items if y.said == x.said and y.slide == x.slide)}
    if len(x.label.strip()) == 1 and re.search(rf"(?<!\w){re.escape(x.label.strip())}(?!\w)", f.label):
        name |= ours                                             # the line "B"
    if _but_its_month(ours, f) - name - f.more - _as_written(_named_as(f)) - (frozenset() if in_table else _NEUTRAL):
        return None                                              # "Energy cost was" is "Energy cost", and "Invoices outstanding" is not "Invoices"
    slip = changed or _is_a_slip(x, f)
    if in_table and title and over != page.title and title - spoken - _MERE_LIST and not at_home and not (changed and not _of_a_case(over, spoken) and not _names_another(over, spoken)):
        return None                                              # "Nordic segment" over a table of which no other figure is in this source
    for text in (over if in_table else "", _FIGURE_IN.sub(" ", page.title) if x.where != "the title" else ""):
        if _of_a_case(text, spoken | known.deck_says) or _names_another(text, spoken | known.deck_says):
            return None                                          # a plan, a rival or a company that the source has no word of
    # ---- the source says nothing that the slide does not
    said = ours | title | page_says | x.words | x.more
    left = min((_as_written(one) - said for one in f.label.split(" / ")), key=len) if f.col >= 0 else f.words - said          # "Juice / العصائر" is one name in two languages
    if left and not (f.col >= 0 and len(f.names) > 1 and ours & name and left <= frozenset().union(*f.names) and len({g.names[:-1] for g, *_ in known.in_sheet(home) if ours & name - f.more <= _as_written(g.label)}) == 1):
        return None                                              # "Ashby" is "Ashby, North" where the table has only one Ashby
    around = said | known.deck_says
    of_all = {w for w in known.everywhere if not _NOT_NOW.search(w)}   # the only file of the turn: its name tells no figure of it from another
    over_it = of_all - _as_written(_named_as(f)) - f.words - around
    if f.col >= 0 and len(over_it) > 1 and page_says - spoken - _MERE_LIST:          # nor what stands over its table, unless the page has a heading of its own: "The group as a whole" and "Lyon plant"
        of_all -= over_it                                        # one word alone, "Metric", names the rows
    others = (f.more | _as_written(_named_as(f))) - around - _CONTAINER - of_all
    if others and not at_home and (not slip or _NOT_NOW.search(" ".join(others))):
        return None
    # ---- one time
    same_name = [g for g, *_ in known.about(x.words & f.words, x.more, "") if g.file in known.sure and g.words == f.words and (not at_home or g.col >= 0 and _sheet_of(g) == home)]
    if in_table and title and not at_home and len({_sheet_of(g) for g in same_name if g.col >= 0}) > 1:          # "Sick days" over the table is the name of one of the sheets
        called = {at for at in {_sheet_of(g) for g in same_name if g.col >= 0} if (w := _words_in(_level(at[1].rstrip("!")))) and w <= x.more | x.words}
        if called == {home}:
            same_name = [g for g in same_name if g.col >= 0 and _sheet_of(g) == home]
    years = {}
    for g in same_name:
        years.setdefault(g.period, set()).add(g.value)
    any_year = False
    if x.period != f.period:
        others = {p[2] for text in (page.title, x.said, x.where) for p in _periods_in(_level(text))} - {x.period}
        if x.period and not (re.fullmatch(r"[QH]\d", x.period) and f.period.endswith(x.period) and len({p for p in years if p.endswith(x.period)}) == 1 and not others - {f.period, f.period[:4]}) \
                and not (at_home and not f.period and any(y.period == x.period for y, _ in pairs)):
            return None
        if not x.period and (others - {f.period} or set(years) - {f.period}):
            if others or in_table or not all(re.fullmatch(r"\d{4}", p) for p in years):
                return None
            any_year = True                                      # whichever year is meant, it has another value
    # ---- a sentence is understood whole
    beside = known.in_quote(f) if f.col < 0 else ()
    if beside and not _says_no_more(f.quote, [(g.shown, (x.words | x.more) if g is f else g.words | g.more) for g, *_ in beside]):
        return None
    if not in_table and not _says_no_more(x.said, [(y.shown, (f.words | f.more) if y == x else y.words | y.more) for y in known.items if y.said == x.said and y.group == x.group and y.slide == x.slide]):
        return None
    # ---- one value, and another one
    if any_year:
        newest = max((g for g in same_name if g.period), key=lambda g: g.period)
        values = [_sense(g.words, g.value)[1] for g in same_name]
        whole = [sum(values), sum(values) / len(values), *(a - b for a in values for b in values if a != b)]
        if any(len(v) > 1 for v in years.values()) or any(_differs(x, g, known, pairs) is not True for g in same_name) or any(_near(abs(_sense(x.words, x.value)[1]), abs(v), x.step, f.step) != "other" for v in whole):
            return None
        return newest
    return f if len({g.value for g in same_name if g.period == f.period and g.unit == f.unit}) < 2 and _differs(x, f, known, pairs) else None


_ROW_BY_ROW = re.compile(rf"(?i)(?<!\w)(?:by|nach|par|حسب)\s+(?!{_NOT_NOW.pattern[4:]})[^\W\d_]+(?=\s*(?:$|[,;:(]|and\b|in\b))")          # "Sales by shop": what the rows are, and nothing about their figures


def _but_its_month(words, f):
    """Without the "Jan" that stands for the January 2025 of the source."""
    return {w for w in words if _MONTH_NO.get(w) != int(f.period[5:])} if re.fullmatch(r"\d{4}-\d\d", f.period) else set(words)


_WHO = re.compile(r"(?i)(?<!\w)(?:peers?|competitors?|rivals?|benchmark\w*|wettbewerber|concurrents?|المنافس\w*)(?!\w)")


def _corner_of(x, page):
    """What stands in the first cell of the table of a figure."""
    at = re.search(r"/table(\d+)/", x.group)
    rows = page.tables[int(at[1]) - 1] if at and int(at[1]) <= len(page.tables) else None
    return rows[0][0].strip() if rows and rows[0] else ""


def _who_is_who(x, f, page):
    """A table whose first column is headed "Company", and the row is that company in the source too: "Peers" over it only says who the rows are."""
    return re.fullmatch(r"(?i)\s*(?:compan(?:y|ies)|firms?|peers?|competitors?|rivals?|unternehmen|firma|entreprise|société|(?:ال)?شركة)\s*", _corner_of(x, page)) is not None \
        and f.col > 0 and _as_written(x.label.partition(",")[0]) <= _as_written(f.label)


def _over_and_corner(x, page):
    """What stands over a table or a chart. "With the new tariff, EUR m" in the corner of a table does too; "Store" there only names the rows."""
    over, corner = _over_of(x), _corner_of(x, page)
    if corner and not re.fullmatch(r"[^\W\d]+", corner):
        return ", ".join(one for one in (over if over != page.title else "", corner) if one)
    return over


def _of_a_case(text, spoken):
    """Whether a title speaks of a plan, a rival, a scenario or the like that the source has no word of."""
    return any(not {_stem(m[0]), m[0].casefold()} & spoken for m in _NOT_NOW.finditer(_level(text)))


def _is_a_slip(x, f):
    """Whether the figure on the slide is the one of the source typed wrong: two of its digits have changed places, or it is a thousand or a
    million times as much. Three digits at least. Another case, another year or another company does not come out like that but by rare chance,
    so this counts as proof under a title that this check does not understand."""
    if _digits_that_count(x.raw) < 3 or not x.raw or not f.value:
        return False
    a, b = _sense(x.words, x.value)[1], _sense(f.words, f.value)[1]
    if (x.cur or x.value != x.raw) and any(abs(abs(a) * k - abs(b)) <= max(x.step * k, f.step) * 0.5000001 for k in (1e3, 1e6, 1e-3, 1e-6)):
        return True
    scale = x.value / x.raw * (0.01 if x.unit == "%" and not f.unit and 0 < abs(f.raw) < 3 else 1)
    ours, theirs = (f"{abs(n):.{max(0, -math.floor(math.log10(x.step / abs(x.value / x.raw)) + 0.5))}f}" for n in (x.raw, f.value / scale))
    apart = [i for i, (one, two) in enumerate(zip(ours, theirs)) if one != two]
    return len(ours) == len(theirs) and len(apart) == 2 and ours[apart[0]] == theirs[apart[1]] and ours[apart[1]] == theirs[apart[0]]


def _differs(x, f, known, pairs):
    """Whether the two are amounts of one kind and differ by more than rounding. pairs: the figures of the same table that were found, each with
    its cell. How they were read is how this one is read: 74.2% out of 0.742, 512 clients on a sheet in USD thousand."""
    a, b = _sense(x.words, x.value)[1], _sense(f.words, f.value)[1]
    if f.col >= 0:
        line = [(y, g) for y, g in pairs if _sheet_of(g) == _sheet_of(f) and (g.row == f.row or g.col == f.col and g.col > 0)]
    else:
        line = []
    if x.unit == "%" and f.unit == "" and not f.cur:
        if not any(y.unit == "%" and g.unit == "" and 0 < abs(g.raw) < 3 and _near(abs(y.raw), abs(100 * g.raw), y.step, 100 * g.step) != "other" for y, g in line):
            return False
        return _near(abs(x.raw), abs(100 * f.raw), x.step, 100 * f.step) == "other"
    if x.unit != f.unit:
        return False
    if f.cur and not x.cur and x.value == x.raw:
        row = [(y, g) for y, g in line if g.row == f.row]
        if not row or not all(g.raw == y.raw and not y.cur for y, g in row):
            return False
        return abs(x.raw - f.raw) > 0.5000001 * x.step
    if x.cur != f.cur and not (x.cur and f.cur and _curs_agree(x.cur, f.cur) and (any(y.cur == x.cur for y, _ in pairs) or {g.cur for g, *_ in known.all if _curs_agree(x.cur, g.cur)} <= {"USD", "$", ""})):
        return False                                             # "$24.7bn", where every dollar of the sources is a USD
    return _stands(x, a, f, b) == "other"


_RESULT_WORDS = frozenset(map(_stem, "result results profit loss losses earnings ebit ebitda income operating net ergebnis gewinn verlust betriebsergebnis résultat bénéfice perte ربح أرباح خسارة خسائر نتيجة نتائج صافي تشغيلي تشغيلية".split())) | {"result"}


_NOTHING_FOUND = "no source, sum or assumption was found for it"


def _row_name(f, known):
    """The words that all cells of its row have, which the columns do not add."""
    names = [g.words - {g.period} for g, *_ in known.in_row(f)]
    return (frozenset.intersection(*names) if len(set(names)) > 1 else f.words - {f.period}) - _MONTHS_READ - _FILL


def _claims_read(claims):
    out = []
    for c in claims:
        text = _level(c.get("text") or "")
        for a in _amounts_in(text, _comma_locale(text)):
            out.append((c, a, a.raw * (a.scale or 1.0)))
    return out


def _assumes(x):
    """Whether the words say that this very figure is assumed: "we assume 3% growth" says nothing of the sales before it."""
    said = _level(x.said)
    m = next((m for m in _SAYS_ASSUMED.finditer(said) if m.end() <= max(said.find(_level(x.shown)), 0)), None)
    return bool(m) and not _VERB.search(said[m.end():said.find(_level(x.shown))])          # "Assumptions: 3% growth, 12 new shops"


def _is_about(c, x, page):
    """Whether a name in d.figures() is that of this figure: "price rise" is not the snacks, though both are 12%."""
    name = _heading(re.sub(r"[_-]", " ", str(c.get("name") or "")))
    words = {w for w in name.words if not w.isdigit()} - _FILL - _GENERAL
    own = x.words | ({x.period} if x.period else set())
    return words <= x.words | x.more | page.words | _words_in(_level(f"{x.label} {_over_of(x)}")) and bool(words & x.words or name.period and name.period == x.period or name.words & own)


def _parts_unknown(how, known):
    """The numbers of a sum that no source has and that were not handed over as assumed or worked out themselves; None when it has none to look for.
    6 / 50 proves nothing when no source has a 6 or a 50."""
    how = str(how)
    if mean := re.fullmatch(r"\s*=?\s*\(([^()]+)\)\s*/\s*(\d+)\s*", how):          # (412 + 288 + 655) / 3: the 3 only counts the others
        how = mean[1] if len(re.findall(r"\d[\d,.]*", mean[1])) == int(mean[2]) else how
    parts = [float(re.sub(r",(?=\d{3})", "", n)) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", how)]
    parts = [n for n in parts if n not in (0, 1, 2, 3, 4, 10, 12, 52, 100, 365, 1000, 1e6, 1e9)]
    if known.raws is None:
        known.raws = {float(f"{abs(f.raw) * k:.6g}") for f, *_ in known.all for k in (1.0, 100.0, 1e-3, 1e-6, 1e-9)} | {float(f"{abs(f.value):.6g}") for f, *_ in known.all}
        known.raws |= {float(f"{abs(n):.6g}") for c, a, worth in known.claims if c.get("how") and not _looks_sum(str(c["how"])) and _ASSUMED.search(str(c["how"])) for n in (a.raw, worth)}
        for _ in known.claims:                                   # a sum of sums
            more = {float(f"{abs(n):.6g}") for c, a, worth in known.claims if c.get("how") and _looks_sum(str(c["how"])) and _works_out(c["how"], a) and _parts_unknown(c["how"], known) == [] for n in (a.raw, worth)}
            if more <= known.raws:
                break
            known.raws |= more
    return [n for n in parts if float(f"{n:.6g}") not in known.raws] if parts else None


def _without_a_source(how, known):
    left = _parts_unknown(how, known) if _looks_sum(how) else None
    return f", where no source has the {' and the '.join(f'{n:.10g}' for n in left)}" if left else ""


def _claimed(x, known, said, against=False):
    """A figure of d.figures() with a sum that gives it, a cell that holds it, or the word that it is assumed.
    against: a source has another figure under this name. Then only what was said of this very figure counts, and a sum only with numbers from the sources."""
    page = known.pages[x.slide]
    for c, a, worth in said:
        if a.unit != x.unit or not _curs_agree(a.cur, x.cur) or abs(abs(worth) - abs(x.value)) > 1e-9 * abs(worth) + 1e-9 and not (not a.scale and not a.cur and not a.unit and abs(a.raw) == abs(x.raw)):
            continue
        if c.get("file"):
            one = known.places.get((re.split(r"[\\/]", str(c["file"]))[-1].lower(), str(c.get("cell") or "").replace("$", "").lower()))
            if one and _stands(x, x.value, one[0], one[2]) in ("same", "unsaid") and (not against or _is_about(c, x, page)):
                return _Found(x, "traced", "source", one[0], firm=True)
        elif against and not _is_about(c, x, page):
            continue
        elif c.get("how") and _looks_sum(c["how"]):
            if _works_out(c["how"], a) and (not against or _parts_unknown(c["how"], known) == []):
                return _Found(x, "traced", "sum", why=str(c["how"]))
        elif c.get("how") and _ASSUMED.search(str(c["how"])):
            return _Found(x, "traced", "assumed", why=str(c["how"]))
    return _Found(x, "traced", "assumed", why=x.said) if not against and _assumes(x) else None


_DIFFER = "the sources differ, "
_BEFORE_IT = re.compile(r"(?i)(?<!\w)(?:(?:up|down|after|compared|risen|fallen|increase|decrease)\s+(?:from|with|to|on)?|from|against|versus|vs\.?|gegenüber|nach|contre|مقابل|من)\s*(?:about |around |just |only )?$")


def _was_before(text, shown):
    """"Up from EUR 131": the figure is what something is held against."""
    text, shown = _level(text), _level(shown)
    return bool(shown) and text.count(shown) == 1 and bool(_BEFORE_IT.search(text.partition(shown)[0]))


def _of_another_table(x, f, page, known):
    """"Boreal" on the slide, and a fact out of alder.csv: the name of the file is part of the name of its figures."""
    mine, others = known.apart.get(_sheet_of(f), (None, None)) if f.col >= 0 and known.apart else (None, None)
    if not others:
        return False
    for said in (x.words | _called_by(_level(x.label)), x.more | _called_by(_level(_over_of(x))), _called_by(_level(x.said)), page.words - _PLAN_STEMS - _ACTUAL):
        if said & others or said & mine:
            return bool(said & others) and not said & mine
    return False


def _judged(x, known, page, deck_words, said):
    words, value = _sense(x.words or x.more, x.value)
    fits = []                                                    # [(how the times stand, how the values stand, fact, its words, its value)]
    for f, theirs, v in known.about(words, x.more, x.unit):
        if known.apart and _of_another_table(x, f, page, known):
            continue
        level = _when(x.period, f.period)
        ends = x.end.replace("now", "").replace("till", ""), f.end.replace("now", "").replace("till", "")          # what it came to is the figure itself, what it was is not
        held = _stands(x, value, f, v) if level and not (x.end not in ("", "till", "aside") and f.end not in ("", "till", "aside") and x.end != f.end) else ""
        if held == "other" and x.end != "was" and not x.period and _was_before(f.quote, f.shown) and f.col < 0 and not f.period and not _was_before(x.said, x.shown):
            continue                                             # "EUR 142 a night, up from EUR 131": the rate is the first, and the second says nothing against it
        if held:
            fits.append((level, "close" if held == "other" and (ends[0] != ends[1]) else held, f, theirs, v))
    if x.end == "till" and not any(t[1] == "same" and t[2].period == x.period for t in fits) and (month := next((t[2] for t in fits if t[2].period == x.period and not t[2].end), None)):
        return _Found(x, "untraced", should=month.shown, why=f"it is the sum up to {x.period}, and the source has {month.shown} for {x.period} alone: {_file_said(month.file)}, {month.place}")
    top = max((t[0] for t in fits), default=0)

    def wrong(f, why):
        """It differs, unless the script says how the figure came about: a sum that is right or an assumption is no fault, only worth a remark."""
        got = _claimed(x, known, said, True)
        return replace(got, others=[f]) if got else _Found(x, "differs", "source", f, should=f.shown, why=why)
    same = max((t for t in fits if t[1] == "same" and (t[0] > 1 or top < 3)), key=lambda t: (t[0], not t[2].place.endswith(_HIDDEN), t[2].file in known.sure, abs(abs(t[2].raw) - abs(x.raw)) < 1e-9 * abs(x.raw), -t[2].step), default=None)          # the cell with the 180, and not the plan of 175 that rounds to it
    if same:
        f = same[2]
        if x.period and not f.period and not x.end:              # "31% of sales in 2024", where the sentence goes on "against 26% in 2024"
            for g, theirs, v in (t for w in sorted(words) if len(got := known.by_word.get(w, ())) < 3000 for t in got):
                if (g.file, g.place, g.quote, g.period) == (f.file, f.place, f.quote, x.period) and g.shown in g.label and theirs <= f.words and len(theirs & words - _COMMON_WORDS) > 1 and _stands(x, value, g, v) == "other":
                    return _Found(x, "untraced", should=g.shown, why=f"the source has {g.shown} for {x.period}: {_file_said(g.file)}, {g.place}")
        old = _older(x, f, fits, known) if not x.period else None
        if old:
            return _Found(x, "untraced", should=old.shown, why=_of_an_older(x, f, old))
        if same[0] == top or not any(t[0] == top and t[1] == "other" and t[2].file == f.file for t in fits):
            return _Found(x, "traced", "chat" if known.kinds.get(f.file) == "chat" else "source", f, others=_others_of([t for t in fits if t[0] > 1 and t[1] == "other" and t[2].file != f.file and _may_accuse(x, t[2], page, deck_words, known)], f), firm=True)
    at_top = [t for t in fits if t[0] == top]
    here = x.words | x.more | page.words                         # the revenue on the sheet "France" is no rival of the group's when the slide does not speak of France
    at_top = [t for t in at_top if t[1] == "same" or not known.part(t[2]) - here] or at_top
    near = next((t for t in at_top if t[1] != "other"), None)
    if at_top and not near:
        values = [t[4] * _WORTH.get(t[2].unit, ("", 1.0))[1] for t in at_top]
        one_value = max(values) - min(values) <= max(t[2].step * _WORTH.get(t[2].unit, ("", 1.0))[1] for t in at_top) * 0.5000001
        first = next((t for t in at_top if t[2].file in known.sure), None)
        sure = first and top > 1 and (one_value or len({t[2].file for t in at_top}) > 1) and all(_may_accuse(x, t[2], page, deck_words, known) for t in at_top)
        if sure and not one_value and len({t[2].file for t in at_top}) > 1 and not _claimed(x, known, said):
            each = {t[2].file: t[2] for t in reversed(at_top)}
            return _Found(x, "untraced", should=first[2].shown, why=_DIFFER + " and ".join(f"{name} says {_worth_said(f)} ({f.place})" for name, f in list(each.items())[:3]))
        if first and top > 1 and one_value and not sure and not _persons_word(x, words, value, known) and not _claimed(x, known, said) and all(_held_back(x, t[2], page, deck_words, known) != "hard" for t in at_top):
            return _Found(x, "untraced", should=first[2].shown, doubt=first[2], why=f'the source says something else, but not for sure of the same figure: {_file_said(first[2].file)}, {first[2].place}, "{first[2].quote[:120]}"')
        if one_value and sure:
            told = _persons_word(x, words, value, known)
            if told:
                return _Found(x, "traced", "chat", told, others=[first[2]], firm=True)
            return wrong(first[2], "the same figure has another value in the source")
    got = _claimed(x, known, said, bool(fits))
    if got:
        return replace(got, others=[(near or at_top[0])[2]]) if fits and got.by in ("sum", "assumed") else got
    if fits and all(t[1] == "unsaid" for t in fits) and (other := _alike(x, words, value, page, known)) and other.state == "traced":
        return other                                             # 31 under "% of respondents" is the share of 0.31 and says nothing on the 820 respondents
    if fits:
        f = (near or at_top[0])[2]
        rows = {(t[2].file, t[2].names[:1], t[2].words - {t[2].period} - _MONTHS_READ) for t in at_top}
        if not near and not x.period and len(at_top) > 1 and len(rows) == 1 and all(t[2].period for t in at_top):          # no year on the slide, and the figure is that of none in the source
            f = max((t[2] for t in at_top), key=lambda g: g.period)
            if f.file in known.sure and x.where.startswith(("the title", "the words", "the headline")) and not x.end and _digits_that_count(x.raw) > 1 and not x.words & _MOVES \
                    and not (len(f.period) > 4 and _LONGER.search(_level(x.said))) and not _turns(x.label) and _may_accuse(x, f, page, deck_words, known) and not _persons_word(x, words, value, known) \
                    and _near(value, sum(t[4] for t in at_top) / len(at_top), x.step, f.step) == "other":
                return wrong(f, f"the source has no such figure for any year, and {f.shown} for {f.period}")
        why = {"close": "the source is not that exact, or it rounds to another figure", "unsaid": "one side does not say the unit"}.get(near[1] if near else "", "the source says something else, but not for sure of the same figure")
        open_ = not near and f.file in known.sure and one_value and all(_held_back(x, t[2], page, deck_words, known) != "hard" for t in at_top)
        return _Found(x, "untraced", should=f.shown, why=f'{why}: {_file_said(f.file)}, {f.place}, "{f.quote[:120]}"', seen=f, doubt=f if open_ else None)
    alike = _alike(x, words, value, page, known)
    return alike or _Found(x, "untraced", why="no source, sum or assumption was found for it")


_LIMIT_SAID = re.compile(r"(?i)(?<!\w)(?:must|may not|must not|cannot|asks? for|requires?|required|covenants?|limits?|minimum|maximum|cap(?:ped)?|ceiling|floor|threshold|target\w*|goal|has to|have to|should|allows?|allowed|wants?|budget\w*|plan\w*|by law|muss|müssen|darf|grenze\w*|höchstens|mindestens|"
                         r"doit|doivent|plafond|seuil|limite|exige|objectif)(?!\w)|الحد|يجب|المستهدف")


def _the_limit_said(f, is_now):
    return f'{f.shown} is a limit or a goal in {_file_said(f.file)} ({f.place})' + (f", and {is_now.shown} is what it is: {is_now.place}" if is_now else ': "' + f.quote[:120] + '"')


_PART_SAID = re.compile(r"(?i)(?<!\w)(?:first|second|third|fourth|last|previous|prior|same|erste\w*|zweite\w*|dritte\w*|vierte\w*|premier|deuxième|troisième|quatrième)\s+(?:quarter|half|month|week|quartal|halbjahr|monat|trimestre|semestre|mois)(?!\w)|الربع|النصف")
_LONGER = re.compile(_PART_SAID.pattern + r"|(?<!\w)(?:quarter|half[\s-]?year|year|season|summer|winter|spring|autumn|quartal|halbjahr|jahr|trimestre|semestre|année|(?:two|three|four|six|nine|twelve|\d+) months)(?!\w)")


_MAY_UP_TO = re.compile(r"(?i)(?<!\w)(?:may|can|could|lets?|permits?|kann|können|dürfen|peut|peuvent)(?!\w).{0,60}(?<!\w)(?:up to|no more than|not more than|at most|bis zu|jusqu'à)\s*$|(?:يمكن|يجوز).{0,60}(?:حتى|ما يصل إلى)\s*$")


def _only_a_limit(x, f):
    """"Leverage stands at 3.0x", where the source has that as what the bank asks for."""
    before, _, behind = _level(f.label).partition(_level(f.shown))
    if not _LIMIT_SAID.search(before) and not _MAY_UP_TO.search(before) and not re.match(r"\s*(?:is|are) (?:the|our|its) (?:limit|minimum|maximum|target|goal|cap)", behind):
        return False
    return not _LIMIT_SAID.search(_level(f"{x.said} {x.label} {x.where}")) and not _BOUND_ANY.search(_level(x.label)) and not "maybe" in _turns(x.said)


def _of_an_older(x, f, new):
    return f"{x.shown} is the figure of {f.period} in {_file_said(f.file)}, and {new.shown} that of {new.period}: name the year, or check which one is meant ({new.place})"


def _older(x, f, fits, known):
    """The newest fact of that name, when "the reject rate fell to 3.4%" has the figure of an older year and names no year; else None."""
    if not f.period or not x.where.startswith(("the title", "the words", "the headline")) or x.end == "was":
        return None
    line = [g for g, _ in known.line_of(f).values()] or [t[2] for t in fits if t[2].file == f.file and t[2].names == f.names]
    new = max((g for g in line if g.period > f.period and len(g.period) == len(f.period) and not _PLANS.search(" ".join(g.words | g.more - f.more))), key=lambda g: g.period, default=None)
    if new is None or _stands(x, x.value, new, new.value) != "other" or any(a.raw == new.raw for a in _amounts_in(_level(x.said))):
        return None
    return new


def _may_accuse(x, f, page, deck_words, known):
    return not _held_back(x, f, page, deck_words, known)


# A series that was worked out from the one in the source: other values under the same name are right
_MADE = re.compile(r"(?i)(?<!\w)(?:index(?:ed)?|indices|indiziert|indexiert|rebased|base\s?(?:year\s?)?100|(?:=|:|is)\s?100(?!\s?%)|cumulat\w+|cumul\w*|so far|to date|thus far|bisher\w*|à ce jour|jusqu'ici|حتى الآن|kumulier\w*|aufgelaufen\w*|running (?:total|sum)|rolling|trailing|ytd|year[\s-]to[\s-]date|"
                   r"since (?:the )?(?:start|beginning) of|depuis le début|seit jahresbeginn|moving average|(?:\d+|two|three|four|six|twelve)[\s-](?:month|quarter|year|week)s? (?:moving |rolling )?average|gleitend\w*|moyenne mobile|"
                   r"(?:in )?real terms|constant (?:prices|currency|currencies)|inflation[\s-]adjusted|(?:at|in) (?:19|20)\d\d prices|deflated|preisbereinigt|inflationsbereinigt|en volume|corrigée? de l'inflation|"
                   r"seasonally adjusted|saisonbereinigt|indice|per capita|pro kopf|par habitant|annualis\w+|annualiz\w+|run[\s-]rate)(?!\w)|تراكمي|المؤشر|سنة الأساس|بالأسعار الثابتة|متوسط متحرك")
_AIMS = re.compile(r"(?i)(?<!\w)(?:want|wants|aims?|aiming|ambitions?|goals?|targets?|objectives?|vision|roadmap|where we (?:go|are going)|(?:reach|be|double|halve|cut|grow|get|raise|become|erreichen|atteindre|doubler)(?!\w)[^.;]{0,60}(?<!\w)(?:by|until|bis|d'ici)\s(?:the end of\s)?20\d\d|wollen|ziele?|objectifs?|voulons|will reach|to reach)(?!\w)|هدف|أهداف|طموح|نريد|بحلول")
_GERMAN = re.compile(r"(?i)(?<!\w)(?:das|der|die|und|mit|im|den|dem|ein|eine|mehr|als|auf|für|wie|zum|zur|wir|ist|sind|mio|mrd)(?!\w)")
_PLANS = re.compile(_NOT_NOW.pattern.replace("(?:after|before)(?! (?:income )?tax)|", ""))


def _made(x, page):
    """Whether the words over a figure say that it was worked out from the figure of that name: its own, or for a table and a chart the title of the page."""
    return _MADE.search(_level(f"{_over_of(x)} {x.label} {x.said if not x.where.startswith(('table', 'chart')) else ''}")) or x.where.startswith(("table", "chart")) and _MADE.search(_level(page.title))


_RISE_OF = re.compile(r"(?i)(?<!\w)(?:(?<!make )(?<!makes )(?<!made )(?<!making )(?<!take )(?<!takes )(?<!took )up|down|plus|minus)\s*(?:by\s*)?(?:about |around |nearly |some )?$")


def _held_back(x, f, page, deck_words, known):
    """Why a fact of the same name may be about another thing: "" when nothing says so, "soft" when only the words over the two differ,
    which the other rows of the same table can settle, or "hard". The last word has _only_the_same_figure."""
    if x.unit == "%" and f.unit in ("%", "") and _RISE_OF.search(_level(x.label).partition(_level(x.shown))[0]) and not (_sense(f.words, 0)[0] & _MOVES or _CHANGE_WORDS & _words_in(_level(f"{f.label} {f.quote}"))):
        return "hard"                                            # "the rate is up 20% on 2024" is not a rate of 20%
    if _AIMS.search(_level(page.title)) and not _periods_in(_level(x.label)) and not (_AIMS.search(f"{f.label} {f.quote}") or x.period and f.period):
        return "hard"                                            # "What we want to reach by 2027" over the page
    own = f"{f.label} {f.quote}"
    if _turns(x.label) - _turns(own):
        return "hard"                                            # "EUR 1.3m more revenue" is not the revenue, "could reach 35%" is not the margin
    of = re.search(re.escape(x.shown) + r"\s*(?:of|von|de)\s+(?:the |our |all )?([a-zß-ÿ]+)", x.label)
    if of and x.unit != "%" and _words_in(_level(of[1])) - _FILL - _sense(f.words, 0)[0] - _words_in(_level(own)):
        return "hard"                                            # "2,100 hectares of wheat", where the source has 3,900 hectares for the farm
    if x.cur and x.value == x.raw and abs(f.value) >= 1e6 * abs(f.raw or 1) * 0.999 and abs(f.value) > 100 * abs(x.value):
        return "hard"                                            # "Scooters are EUR 500" is a price, and not the EUR 9m they bring
    part = known.part(f)
    if part - deck_words:
        known.against.setdefault((f.file, part), set()).add((x.words, x.period, x.value))
    got = "" if not part - deck_words or (f.file, part) in known.proven else "soft"          # it stands under a heading that the deck never speaks of
    if not (made := _made(x, page)) or _MADE.search(_level(f"{f.label} {f.quote} {' '.join(f.more)}")):
        return got
    return "soft" if _in_a_table(x) and made.string == _level(page.title) else "hard"          # "Rolling out the new tills lifted sales": the figures beside it say whether the table is made of sums


def _over_of(x):
    """What stands over a table or a chart: its name in quotes in the place of the figure."""
    head = re.search(r'"(.*)"', x.where) if x.where.startswith(("chart", "table")) else None
    return head[1] if head else ""


_SELF = frozenset(map(_stem, "plant site company firm group we team people person persons organisation organization business unternehmen werk entreprise société شركة".split()))


def _spare(f, own):
    """What a second column says of a row whose name is there in full: "Quay House" alone, where the source has "Quay House, Leeds"."""
    return frozenset().union(*(c for c in f.names[:-1] if not c & own)) if any(c and c <= own for c in f.names[:-1]) else frozenset()


def _persons_word(x, words, value, known):
    """"Please use 8.8 for revenue": the person's own word beats the file. The line has to name the figure, or stand in another script."""
    ours = _letters(words)
    for f, _, _ in known.worth(x, value):
        if known.kinds.get(f.file) == "chat" and _when(x.period, f.period):
            line = _words_in(_level(f.quote))
            if words <= _sense(line, 0)[0] | f.more or words <= line or _digits_that_count(x.raw) > 1 and ours and _letters(line) != ours:
                return f
    return None


_DOES = _VERBS_LONG | frozenset(map(_stem, "run runs works work operates operate reach reaches raised raises lifted lifts gave gives cut cuts doubled halved reduced reduces expanded expands extended received receives took takes".split()))


def _whose(x, words):
    """The words of a figure that say whose it is: in a table all of its names, in a sentence what stands before the verb."""
    if _in_a_table(x) or x.where.startswith("the headline"):
        return words
    text, subject = _level(x.label).partition(_level(x.shown))[0], set()
    text = re.sub(r"(?i)^\s*[a-z]+\s+(?=(?:the|a|an|our|its|their|all)\s)", "", text)          # "Close the store to cut losses of ..": what to do is no name
    if verb := _VERB.search(text):
        text = text[:verb.start()]
    for word in _WORD_IN.findall(text):
        w = _stem(word)
        if w and subject and w in _DOES:
            break
        subject.add(w)
        last = word, w
    if len(subject - {""}) > 1 and last[0].islower() and re.search(r"(?i)" + re.escape(last[0]) + r"\s*(?:" + _CUR_ANY + r"\s?)?$", text) and not verb:
        subject.discard(last[1])                                 # "The fund put EUR 48m ..": the word right before the figure is what was done with it
    return frozenset(subject - {""}) & (words | x.words)


_STAFF = frozenset(map(_stem, "headcount staff employees workforce personnel fte ftes mitarbeiter effectif effectifs beschäftigte".split()))
_ANY_CASE = frozenset(map(_stem, "manage manages managed beat beats better best worse worst se base case end start need needs needed required each per expected current currently today now".split()))


_ENDING = re.compile(r"(?:ings?|ed|es|ly|e|s)$")


def _kin(w, others):
    """"Redesigning" is of one family with "redesign", "consolidating" with "consolidation", "passes" with "passed" and "month" with "monthly"."""
    root = _ENDING.sub("", w)
    if len(root) > 3 and any(_ENDING.sub("", o) == root for o in others):
        return True
    return len(w) > 5 and any(len(o) > 4 and len(os.path.commonprefix((w, o))) >= max(5, min(len(w), len(o)) - 3) for o in others)


_MEANS = [(re.compile(r"(?i)(?<!\w)(?:" + verbs + r")(?!\w)"), frozenset(map(_stem, names.split()))) for verbs, names in (
    (r"sells?|sold|selling|(?:brings?|brought|takes?|took) in|turns? over|turned over|(?:of|in) (?:sales|revenue|turnover)|verkauft\w*|vend\w*|باع\w*|تبيع|يبيع", "sales sale revenue turnover income umsatz ventes مبيعات إيرادات"),
    (r"worth|valued at|wert|vaut|valent|تبلغ قيمة\w*", "valuation value wert valeur قيمة القيمة"), (r"owes?|owed|(?:of|in) debts?|schuldet\w*|doit|مدين\w*", "debt debts borrowings loans schulden dette ديون"),
    (r"spends?|spent|costs?|pays? out|ausgegeben|dépens\w*|coûte\w*|أنفق\w*|تنفق", "cost costs expense expenses spend spending kosten aufwand charges coût coûts dépenses تكاليف التكاليف"))]


def _another_measure(x, f, words, around, known):
    """"The North sells EUR 30m", where the source has sales of 42 and costs of 30 for the North. A row with more than one sum of money
    says which of them a figure is only by the name of its column. None: nothing speaks against it."""
    if f.col < 0 or not (x.cur or f.cur) or x.unit or _in_a_table(x) or not f.row:
        return None
    row = [g for g, *_ in known.in_row(f) if g.unit == f.unit and bool(g.cur) == bool(f.cur) and (g.period == f.period or x.period in ("", g.period))]
    name = frozenset.intersection(*(g.words for g in row)) if row else frozenset()
    if len({g.words - name for g in row}) < 2 or not f.words - name:
        return None
    said = words | around | _words_in(_level(x.said))
    if (f.words - name) & said:
        return None
    meant = next((names for pat, names in _MEANS if pat.search(_level(x.label))), None)
    ours = [g for g in row if meant and g.words & meant]
    if f in ours:
        return None
    where = f"{f.shown} is {f.label} in {_file_said(f.file)} ({f.place})"
    if not meant and any(y.value == x.value and y is not x and y.slide == x.slide and (f.words - name) & (y.words | y.more) for y in known.items):
        return None                                              # the chart beside it says which figure it is
    return _Found(x, "untraced", why=f"{where}: say on the slide which figure it is")


def _alike(x, words, value, page, known):
    """A figure whose name no source has word for word: the same value and unit, and enough that says it is the same thing."""
    digits, around, ours, best = _digits_that_count(x.raw), x.more | page.words, _letters(words), None
    for f, theirs, _ in known.worth(x, value):
        level = _when(x.period, f.period)
        if not level or known.apart and _of_another_table(x, f, page, known):
            continue
        both = words & (theirs | f.more)
        far = bool(ours and (letters := _letters(theirs)) and letters != ours)
        alone = digits > 2 and 10 ** digits > 4 * len(known.values.get(_WORTH.get(f.unit, (f.unit,))[0], ()))          # among ten thousand numbers any three digits are found
        beside = around & theirs - _COMMON_WORDS                 # "Peers: two needed 4 to 5 years"
        if not (far or alone or both or beside and digits > 1 or beside & x.more):
            continue
        rank = (len(both), len(beside), level, f.file in known.sure, abs(f.raw) == abs(x.raw))          # the cell with the 180, and not the plan of 175 that rounds to it
        if best is None or rank > best[0]:
            best = rank, f, theirs, both, far
    if best is None:
        return None
    _, f, theirs, both, far = best
    if not far and (odd := _another_measure(x, f, words, around, known)):
        return odd
    if not far:
        there = theirs | f.more | _words_in(_level(f.quote)) | known.own | (known.told if known.kinds.get(f.file) == "chat" else frozenset())
        if there & _STAFF:
            there |= _STAFF
        if _LIMIT_SAID.search(_level(f.label)):
            there |= _LIMIT_WORDS
        if f.col >= 0 and f.words - {f.period} <= _CHANGE_WORDS:          # a row that is only called "Growth" is that of the rows over it
            over = [g for g, *_ in known.in_sheet(_sheet_of(f)) if g.row < f.row]
            last = max((g.row for g in over if g.words - {g.period} <= _CHANGE_WORDS), default=-1)
            there = there.union(*(g.words for g in over if g.row > last))
        whose = {w for w in _whose(x, words) - there - _FILL - _VERBS_LONG - _RATE_WORDS - _ANY_TABLE - _SELF - _ANY_CASE - {"growth", "fall", "share", "target"} if not _kin(w, there) and not w.isdigit() or w.isdigit() and len(w) < 4}
        if whose:                                                # "Energy costs EUR 24.3m", where the source has that for logistics
            return _Found(x, "untraced", like=(f, frozenset(whose)), why=f'no source has this figure for "{" ".join(sorted(whose))}"; {f.shown} is in {_file_said(f.file)} for another one: {f.place}, "{f.quote[:120]}"')
        spoken = {w for w in words if w in known.by_word} - _FILL - ({"share"} if x.unit == "%" else set())
        if digits < 3 and spoken - both and (not both - _COMMON_WORDS or len(both) == 1 and len(words) > 2):
            return None                                          # "transport costs grew 9%" is not the 9% that sales grew
        for w in sorted(spoken - both):                                  # a fact that fits the name better says something else
            for g, others, v in known.by_word[w][:2000]:
                ahead = words & others
                if ahead > both & others and _when(x.period, g.period) > 1 and (others - _spare(g, words) <= words | x.more | _FILL or digits < 3 and ahead > both) and _stands(x, value, g, v) == "other":
                    return _Found(x, "untraced", should=g.shown, why=f'{_file_said(g.file)} has {f.shown} for another figure, and {g.shown} for this one or one like it: {g.place}, "{g.quote[:120]}"')
    if _only_a_limit(x, f) and not _LIMIT_SAID.search(_level(page.title)):
        is_now = next((g for g, *_ in known.about(words, x.more, x.unit) if g is not f and _stands(x, value, g, g.value) == "other" and not _LIMIT_SAID.search(_level(g.label))), None)
        return _Found(x, "untraced", should=is_now.shown if is_now else "", why=_the_limit_said(f, is_now))
    many = len(known.values.get(_WORTH.get(f.unit, (f.unit,))[0], ()))
    if not both - _COMMON_WORDS and many > 30 and 20 * many > 10 ** digits:
        known.guessed.add(id(x))                                 # no word of it is in the source, and in a long list any figure is found
    return _Found(x, "traced", "chat" if known.kinds.get(f.file) == "chat" else "source", f)


# ---- figures that have to fit each other: a sum that comes with a figure, totals, pies, bridges, what is worked out from two others, stated rules
_OF_WHICH = re.compile(r"(?i)\s*(?:[-–•]\s*)?(?:of (?:which|it|them|this|that|these|those)|there ?of|incl(?:\.|uding)?|included|includes|dont|davon|darunter|منها|منه|من ذلك|من بينها)(?!\w)")
_TOTAL_WORDS = frozenset(map(_stem, "total totals grand overall sum subtotal sub gesamt gesamtsumme summe insgesamt ensemble إجمالي اجمالي مجموع الإجمالي المجموع combined together cumulative".split()))
_MOVES = frozenset(("growth", "fall"))
_CHANGE_WORDS = frozenset(map(_stem, "change delta difference diff variance var growth increase yoy cagr versus versu compound absolute relative points pts pp veränderung abweichung évolution écart variation croissance wachstum التغير الفرق النمو".split())) | _MOVES
_AVERAGE = frozenset(map(_stem, "average averaged averages mean averaging moyenne durchschnitt durchschnittlich متوسط المتوسط".split()))
_UP_DOWN = re.compile(r"(?i)(?<!\w)(?<!make )(?<!makes )(?<!made )(?<!making )(?P<up>up|higher|plus)?(?P<down>down|lower|minus)?\s*(?:by\s*)?$")
_PER_TIME = re.compile(r"(?i)(?:(?<!\w)(?:a|an|per|each|every|pro|par|im|jedes|chaque|في|كل)\s*|/\s?)(?P<p>year|quarter|month|annum|jahr|quartal|monat|an|année|trimestre|mois|(?:ال)?سنة|(?:ال)?عام|(?:ال)?شهر)(?!\w)"
                       r"|(?<!\w)(?:annually|yearly|p\.?\s?a\.?|cagr|compound annual\w*|jährlich\w*|annuel\w*)(?!\w)|سنوي\w*")
_PER_WHAT = {"quarter": 4.0, "quartal": 4.0, "trimestre": 4.0, "month": 12.0, "monat": 12.0, "mois": 12.0, "شهر": 12.0, "الشهر": 12.0}


def _at(period):
    """(the time as a number of years, how many of its kind a year has) of "2026", "2026 Q3" or "2026-03"; None for any other."""
    if m := re.fullmatch(r"(\d{4})", period):
        return float(m[1]), 1.0
    if m := re.fullmatch(r"(\d{4}) ([QH])(\d)", period):
        many = 4.0 if m[2] == "Q" else 2.0
        return int(m[1]) + (int(m[3]) - 1) / many, many
    if m := re.fullmatch(r"(\d{4})-(\d\d)", period):
        return int(m[1]) + (int(m[2]) - 1) / 12, 12.0
    return None


def _ends_of(period):
    m = re.fullmatch(r"(\d{4})-(\d{4})", period)
    return (m[1], m[2]) if m else None


def _open(t):
    """Whether arithmetic may still speak about this figure: it has no source under its own name, and nobody called it an assumption."""
    if t.firm or t.state == "differs" or t.by in ("chat", "assumed"):
        return False
    x, f = t.item, t.fact
    return t.state == "untraced" or f is None or bool(x.words - f.words - f.more) and _letters(x.words) == _letters(f.words)


def _prove(t, by, why, fact=None):
    if t.state != "traced":
        t.state, t.by, t.why, t.fact, t.should = "traced", by, why, fact, ""


def _refute(t, by, why, should="", fact=None):
    t.state, t.by, t.why, t.fact, t.should, t.others = "differs", by, why, fact, should, []


def _num(v, x):
    """A value written the way the figure of the slide is: "17%", "EUR 1.3m", "25.5"."""
    raw = v / (x.value / x.raw) if x.raw and x.value else v
    places = max(0, -round(math.log10(_seen_step(x) / (abs(x.value / x.raw) if x.raw and x.value else 1.0)))) if x.step else 0
    if abs(x.raw) >= 1000 and re.search(r"(?<!\d)\d{1,3}(?:\.\d{3})+(?![\d,])", x.shown):
        places = 0                                               # 13.812 that was read as thousands has no decimals
    said, m = f"{raw:,.{min(places, 6)}f}", re.search(_NUMBER, _level(x.shown))
    while m and places < 4 and said.lstrip("-") == m[0] and abs(abs(raw) - abs(x.raw)) > 1e-9:
        places += 1                                              # "the slide says 11, but it is 11" helps nobody: 10.8
        said = f"{raw:,.{places}f}"
    said = "0" if re.fullmatch(r"-0(?:\.0+)?", said) else said
    if not m:
        return said
    said, whole = _as_the_slide_writes(said, x), _NUMBER_SHOWN.search(x.shown)
    text, (start, end) = (x.shown, whole.span()) if whole else (_level(x.shown), m.span())
    ahead = text[:start].rstrip("-+(−–") if text[:start].strip("-+(−– ") else ""
    if said.startswith("-") and "(" in text[:start]:
        return f"{ahead}({said[1:]}){text[end:].replace(')', '', 1)}"
    return f"{ahead}{said}{text[end:].rstrip(')')}"


_NUMBER_SHOWN = re.compile(r"\d(?:[\d.,'’٬٫\u0020\u00a0\u202f\u2009]*\d)?")


def _as_the_slide_writes(said, x):
    """"13,182.5" as the figure on the slide is written: "13 182,5", "13.182,5" or with Arabic digits."""
    shown = (m := _NUMBER_SHOWN.search(x.shown)) and m[0] or ""
    marks = re.findall(r"\D", shown)
    comma = shown[-3:-2] == "," or shown[-2:-1] == "," or marks[-1:] == [","] and len(shown.rpartition(",")[2]) > 3          # 12,6 and 12,65
    if marks and marks[-1] == "٫" or comma or marks and marks[0] in "\u0020\u00a0\u202f\u2009":
        part = ","
    else:
        part = "." if not (marks and marks[0] == "." and re.fullmatch(r"\d{1,3}(?:\.\d{3})+", shown) and abs(x.raw) >= 1000) else ","
    group = marks[0] if marks and (len(marks) > 1 and marks[0] != marks[-1] or marks[0] != part) and marks[0] not in "٫" else "." if part == "," and marks else ","
    said = said.replace(",", "\0").replace(".", part).replace("\0", group)
    if re.search(r"[٠-٩]", shown):
        said = said.translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")).replace(group, "٬").replace(part, "٫") if group != part else said
    return said


def _seen_step(x):
    """A chart that shows 4.0 is exact to a tenth, though a plain 4 is stored in it."""
    behind = _number(m[0])[1] if (m := re.search(_NUMBER, _level(x.shown))) else 0
    return min(x.step, 10.0 ** -behind * abs(x.value / x.raw if x.raw else 1.0)) if behind and re.search(r"\d[.,]\d", x.shown) else x.step


# ---- a figure worked out from others
@dataclass(slots=True)
class _Part:
    """A figure that another one is worked out from."""
    value: float
    half: float
    shown: str
    place: str
    sure: bool                  # it stands in a source, or is traced to one
    at: tuple = ()              # (the table, the row, the column) it stands in


def _far_apart(a, b):
    """Two cells that are not in one row or one column of one table: the profit of the West and the revenue of all make no margin of anybody."""
    return bool(a.at and b.at) and (a.at[0] != b.at[0] or a.at[1] != b.at[1] and a.at[2] != b.at[2])


def _part_of(t):
    x = t.item
    table, _, col = x.group.rpartition("/")
    step = min(x.step, abs(x.value / x.raw)) if _in_a_table(x) and x.raw else x.step      # 3,300 beside 3,630 is no rounded 3,300
    return _Part(_sense(x.words, x.value)[1], 0.5 * step, x.shown, "", t.state == "traced", (table, x.pos, col) if _in_a_table(x) else ())


def _reach(work, a, b):
    """(what work gives, the least and the most it can give when a and b were rounded)."""
    try:
        got = [work(p, q) for p in (a.value - a.half, a.value, a.value + a.half) for q in (b.value - b.half, b.value, b.value + b.half)]
        return got[4], min(got), max(got)
    except (ZeroDivisionError, ValueError, OverflowError):
        return None


def _weigh(v, step, got):
    """yes: it gives the figure. near: it does when it was rounded the other way. no: it cannot."""
    mid, lo, hi = got
    hair = 1e-9 * max(1.0, abs(v), abs(mid))
    if abs(v - mid) <= 0.5 * step + hair or lo - 0.5 * step - hair <= v <= hi + 0.5 * step + hair:
        return "yes"
    return "near" if lo - step - hair <= v <= hi + step + hair else "no"


def _grew(a, b):
    if a <= 0:
        raise ValueError
    return 100 * (b / a - 1)


def _yearly(years):
    def work(a, b):
        if a <= 0 or b <= 0:
            raise ValueError
        return 100 * ((b / a) ** (1 / years) - 1)
    return work


def _half(f):
    """By how much a fact can be off. A cell of a table is what the slide was worked out from, so 60 there is 60; "about 60" in a sentence was rounded."""
    return 1e-9 * abs(f.value) if f.col >= 0 else 0.5 * f.step


class _Held:
    """The figures that others are worked out from: by their words and their time, in the sources and on the slides."""

    def __init__(self, out, known, pages):
        self.known, self.pages, self.out = known, pages, [t for t in out if t.state != "differs" and not t.item.end]
        self.deck = frozenset().union(*(p.all for p in pages.values())) if pages else frozenset()

    def of(self, words, x, more=frozenset()):
        """{(unit, currency): {period: [_Part]}}: what is held under exactly these words."""
        if not words:
            return {}
        out, more, here = {}, x.more | more, x.words | x.more | self.pages[x.slide].words
        for f, theirs, v in self.known.about(words, more | _VERSIONS, ""):          # a year may stand there twice, first published and restated
            text = f"{f.label} {f.quote}"
            if f.end or theirs & _MOVES and not words & _MOVES or self.known.part(f) - here or _NOT_NOW.search(text) and not _NOT_NOW.search(f"{x.said} {x.label} {x.where}") \
                    or (_turns(f.label) - {"some"} if len(f.label) > 40 else False) or f.words & _PLACES - here:
                continue
            out.setdefault((f.unit, f.cur), {}).setdefault(f.period, []).append(_Part(v, _half(f), f.shown, f"{_file_said(f.file)}, {f.place}", True, (_sheet_of(f), f.row, f.col) if f.col >= 0 else ()))
        for t in self.out:
            y = t.item
            if t.item is x or not y.words & words or y.group.partition("/")[2][:5] == "words" and _turns(y.label):
                continue
            theirs = _sense(y.words, 0)[0]
            if words - theirs - y.more - _FILL or theirs - words - more - _FILL or y.more - words - here - _FILL - _GENERAL - _MOVES - _AVERAGE - _TOTAL_WORDS:
                continue                                         # "Revenue" in a chart called "Offshore revenue" is not the revenue of the group
            out.setdefault((y.unit, y.cur), {}).setdefault(y.period, []).append(_part_of(t))
        return out

    def elsewhere(self, words, x):
        """Whether the slide speaks of a part of the whole ("Private label earns more"), so that the figure of the whole proves nothing."""
        page = self.pages[x.slide]
        around = (x.more | page.words | x.words) - words - _GENERAL - _FILL - _MOVES - _AVERAGE - _TOTAL_WORDS
        return any(words <= theirs | f.more and w in theirs | f.more for w in around for f, theirs, _ in self.known.by_word.get(w, ())[:2000]
                   if not _PER_TIME.search(_level(f.quote)))     # "the plan adds EUR 0.5m of revenue a year" is no other revenue


_SINCE_THEN = r"(?i)(?<!\w)(?:on|vs\.?|versus|against|from|since|over|above|below|under|compared (?:with|to)|than(?: in)?)\s+(?:FY\s?)?"
_BESIDE_THEN = re.compile(r"(?i)\s*(?:(?P<up>above|over|higher than|more than|up on)|(?P<down>below|under|lower than|less than|down on))\s+(?:in\s+)?(?:FY\s?)?(?:19|20)\d\d(?!\w|\s*(?:[-–,]|to|and|until|bis|und|à|et|إلى)\s*(?:FY\s?)?(?:19|20)\d\d)")
_JOINING = frozenset(map(_stem, "since above below under over versus against higher lower more less up down added adds".split()))
_SHARE_OF = r"\s*(?:of|von|der|des|du|de|من)\s+(?:(?:the|our|its|all|total|la|le|les|der|den|dem|unserer?|nos|notre)\s+)*([^,;()]+)"
_OF_ALL = re.compile(r"(?i)(?:of|von|der|des|du|de|من)\s+(?:(?:the|our|its|la|le|les|der|den|dem|unserer?|nos|notre)\s+)?(?:total|all|overall|entire|whole|group|company|gesamt\w*|ensemble|toutes|tous|إجمالي)|(?<!\w)(?:share|accounts? for|mak(?:es?|ing)(?: up)?|brings?(?: in)?|"
                     r"contributes?|generates?|represents?|anteil|représente|حصة)(?!\w)")
_VERSIONS = frozenset(map(_stem, "restated published revised reported preliminary originally unaudited audited".split()))
_SALES = [frozenset(map(_stem, w.split())) for w in ("revenue", "sales", "net sales", "net revenue", "turnover", "total revenue", "total sales", "umsatz", "chiffre affaires", "إيرادات", "مبيعات")]
_MARGIN = frozenset(map(_stem, "margin marge هامش".split()))
_PROFIT = frozenset(map(_stem, "ebitda ebit ebita gross operating net profit result contribution pretax ebitdar brutto netto betrieb rohertrag gewinn ergebnis brute opérationnelle nette résultat الربح ربح التشغيل صافي مجمل".split()))
_PART_YEAR = re.compile(r"(?i)(?<!\w)(?:\d{1,2}\s?M\s?(?:FY)?\s?(?:20)?\d\d|YTD|LTM|NTM|TTM|year to date|(?:three|six|nine|[369])[\s-]months?)(?!\w)")
_RATE_NAMES = frozenset(("cagr", "compound", "change"))
_OTHER_TIME = {"past", "next", "month", "week", "quarter", "day", "maybe", "some", "each", "than"}


def _pairs_of(x, times, clause, per_year):
    """([the periods the words mean], [others they could mean], whether the words leave no doubt)."""
    ends = _ends_of(x.period)
    if ends:
        return ([ends] if ends[0] in times and ends[1] in times else []), [], True
    order = sorted((p for p in times if _at(p)), key=_at)
    if len(order) < 2 or len({_at(p)[1] for p in order}) > 1:
        return [], [], False
    every = [(a, b) for i, a in enumerate(order) for b in order[i + 1:]]
    if x.period:
        if x.period not in order:
            return [], [], False
        at = order.index(x.period)
        if re.search(_SINCE_THEN + re.escape(x.period), clause):
            later = [(x.period, b) for b in order[at + 1:]]
            return later[-1:], later, bool(later)
        before = [(a, x.period) for a in order[:at]]
        close = [b for b in before if abs(_at(x.period)[0] - _at(b[0])[0] - 1 / _at(x.period)[1]) < 1e-6 or abs(_at(x.period)[0] - _at(b[0])[0] - 1) < 1e-6]
        return close, before, bool(close)
    return ([(order[0], order[-1])] if per_year else [(order[-2], order[-1]), (order[0], order[-1])]), every, True


def _said_fits(out, known, pages):
    held = _Held(out, known, pages)
    for t in out:
        x = t.item
        kind = re.sub(r"[\d/]", "", x.group)
        if not _open(t) or kind in ("pie", "stack", "bridge"):
            continue
        if x.end:
            continue
        got = _worked(x, held, kind)
        if got is None:
            continue
        verdict, right, why, sure = got
        if verdict == "yes" and sure:
            _prove(t, "sum", why)
        elif verdict == "no" and not _assumes(x):
            _refute(t, "sum", why, right)


def _worked(x, held, kind):
    """(yes, near or no; the right value; how it is worked out; whether what it is worked out from is traced), or None when nothing is known."""
    clause, words = _level(x.label), _sense(x.words, 0)[0] - _FILL - _JOINING
    at = clause.find(_level(x.shown))
    per = _PER_TIME.search(clause) or _PER_TIME.search(_level(x.where)) or clause and _PER_TIME.search(_level(x.said).partition(clause)[0]) if x.unit == "%" else None
    if per and _PER_WHAT.get((per["p"] or "").lower()):
        return None
    side = _UP_DOWN.search(_ABOUT.sub("", clause[:at])) if at > 0 else None
    if at >= 0 and x.unit in ("%", "pp") and not (side and (side["up"] or side["down"])):
        side = _BESIDE_THEN.match(clause[at + len(_level(x.shown)):])          # "24% above 2024"
    falls = "fall" in x.words and "growth" not in x.words or bool(side and side["down"])
    moved = bool(x.words & _MOVES) or bool(side and (side["up"] or side["down"])) or x.shown.lstrip().startswith("+")
    rest = _PER_TIME.sub(" ", clause)
    clear = not _turns(rest) & _OTHER_TIME and not _NOT_NOW.search(clause) and "forecast" not in x.words and not _PART_YEAR.search(f"{x.said} {x.where}")
    level = at > 0 and re.search(r"(?i)(?<!\w)(?:to|auf|à|إلى|الى)\s*$", _ABOUT.sub("", clause[:at]))          # "grows to EUR 66.5m" says where it ends
    base = words - _MOVES - _RATE_NAMES
    moved = (moved or bool(x.words & _RATE_NAMES)) and not level
    value = -abs(x.value) if falls else x.value

    compared_only = False

    def judge(tries, clear=clear, same_sign=True):
        """tries: [(what it gives, the words for it, traced, whether the slide means this one)]"""
        said = [(_weigh(value, x.step, g), *more) for g, *more in tries if g]
        yes = next((s for s in said if s[0] == "yes" and s[1] and s[3]), None) or next((s for s in said if s[0] == "yes" and s[1] and compared_only), None)
        if yes:
            return "yes", "", yes[1](None), yes[2]
        if not said or any(s[0] != "no" for s in said) or any(_weigh(-value, x.step, g) != "no" for g, *_ in tries if g) or not clear:
            return None
        g, how, _, _ = next((y for y in tries if y[0] and y[3]), (None,) * 4)
        if g is None or held.elsewhere(base, x):
            return None
        right = _num(abs(g[0]) if same_sign and g[0] * value < 0 or falls else g[0], x)
        return "no", right, how(right), True

    def pick(parts):
        """The figure that counts for one time: the sources know it better than the slide. Two that differ prove nothing."""
        best = [p for p in parts if p.place] or parts
        return best if max(p.value - p.half for p in best) <= min(p.value + p.half for p in best) + 1e-9 else None
    if x.unit in ("%", "pp") and not moved:
        m = re.search(re.escape(_level(x.shown)) + _SHARE_OF, clause) if at >= 0 else re.search(r"(?i)(?:%|share|anteil|نسبة)" + _SHARE_OF, clause)
        tops, unders, its_own = [], [], False
        before = _level(x.said).partition(_level(x.shown))[0]
        compared = bool(re.search(r"(?i)(?<!\w)(?:against|versus|vs\.?|from|than|after|following|compared (?:with|to)|gegen|von|contre|de|مقابل|من)\s*$", _ABOUT.sub("", before)))
        if m and x.unit == "%":
            under = m[1]
            for a, b, *_ in reversed(_periods_in(under)):
                under = under[:a] + " " + under[b:]
            under = _sense(_words_in(under) - _FILL, 0)[0]
            tops, unders = list(dict.fromkeys((words - under, words - under - _VERBS_LONG - _TOTAL_WORDS))), [under, under | {"total"}, frozenset(("total",))]
            # "Alps keeps 38% of its sales" is what is left of them, "Alps brings 45% of all sales" is its share of the total
            its_own = not _OF_ALL.search(clause) and any(under & theirs for top in tops for w in sorted(top)[:3] for f, theirs, _ in held.known.by_word.get(w, ())[:500] if top <= theirs)
        elif words & _MARGIN and len(words) > 1 and x.unit == "%":
            name = words - _MARGIN
            if not name & _PROFIT:
                return None                                      # "Group, margin H1": of what, only the rest of the table says
            tops, unders = [name, name | {"result"}], _SALES
        for top in tops:
            up = held.of(top, x, unders[0] if m else frozenset())
            for under in unders if up else ():
                down = held.of(under, x)
                tries = []
                for (unit, cur), amounts in up.items():
                    if unit in ("%", "pp", "x"):
                        continue
                    newest = max((p for p in amounts if any(u == unit and p in d for (u, c), d in down.items())), default="")
                    for p, a in amounts.items():
                        means = not its_own and (bool(x.period) or p == newest and not compared)          # "against 12.3%" is of an earlier year, and nobody says which
                        b = next((d[p] for (u, c), d in down.items() if u == unit and _curs_agree(cur, c) and p in d), None)
                        if b and pick(a) and pick(b) and (not x.period or p == x.period):
                            for m1, m2 in [(pick(a)[0], pick(b)[0]), *([(a[-1], b[-1])] if len(a) > 1 and len(b) > 1 else [])]:
                                if _far_apart(m1, m2):
                                    clear = False
                                if not (x.period or p) and clear and not (m1.sure and m2.sure):
                                    clear = False                # two figures of unknown years
                                tries += [(_reach(lambda i, k, far=far: 100 * far * i / k, m1, m2), None, False, False) for far in (1e-9, 1e-6, 1e-3, 1e3, 1e6, 1e9)]          # one of them said without its "m"
                                tries.append((_reach(lambda i, k: 100 * i / k, m1, m2), lambda right, m1=m1, m2=m2, p=p: f"{m1.shown} of {m2.shown}{f' in {p}' if p else ''}{f' is {right}' if right else ''}{f' ({m1.place})' if m1.place else ''}", m1.sure and m2.sure, means))
                if tries:
                    compared_only = not its_own and not x.period
                    return judge(tries, clear=clear)
        if m:
            return None
    if not moved:
        return None
    if not base and kind != "words":
        base = x.more - _MOVES - _FILL - _RATE_NAMES
    tries = []
    for (unit, cur), times in held.of(base, x).items():
        relative = x.unit == "%"
        if not relative and not (x.unit == "pp" and unit == "%" or x.unit == unit and _curs_agree(x.cur, cur)):
            continue
        meant, others, plain = _pairs_of(x, times, clause, bool(per))
        for a, b in dict.fromkeys([*meant, *others]):
            p, q = pick(times[a]), pick(times[b])
            if not p or not q:
                clear = False
                continue
            if x.unit == unit and any(abs(v.value - x.value) <= 1e-9 * abs(x.value) for v in (p[0], q[0])):
                return None                                      # "Grow" is the name of a row, and the figure the margin of that year
            if p[0].value and not 1 / 300 < abs(q[0].value / p[0].value) < 300:
                clear = False                                    # one of them was said without its "m"
            years = _at(b)[0] - _at(a)[0]
            ways = [(lambda i, k: k - i)] if not relative else [_yearly(years) if per and years > 1 else _grew]
            extra = [_yearly(years)] if relative and not per and years > 1 else [lambda i, k, years=years: _grew(i, k) / years] if per and years > 1 and re.search(r"(?i)averag|mean|moyenne|durchschnitt|متوسط", clause) else []
            extra += [lambda i, k: k - i] if relative and unit == "%" else []
            long = per and years > 1

            def how(right, p=p[0], q=q[0], a=a, b=b, years=years, long=long):
                tail = f"{f' a year over {years:g} years' if long else ''}"
                n = next((k for k in range(1, 31) if long and k != years and (g := _reach(_yearly(k), p, q)) and _weigh(value, x.step, g) == "yes"), None) if right else None
                if not right:
                    return f"worked out from {p.shown} in {a} and {q.shown} in {b}{tail}"
                return f"from {p.shown} in {a} to {q.shown} in {b} is {right}{tail}{f', and {x.shown} would take {n} years' if n else ''}{f' ({q.place})' if q.place else ''}"
            pools = [(p[0], q[0]), (times[a][-1], times[b][-1])]
            for w, own in [*((w, (a, b) in meant) for w in ways), *((w, False) for w in extra)]:
                for i, k in pools:
                    tries.append((_reach(w, i, k), how, i.sure and k.sure, own))
        clear = clear and plain
    return judge(tries, clear=clear) if tries else None


_GAP_NAMES = frozenset(map(_stem, "gap difference spread distance shortfall close écart différence combler lücke abstand differenz schließen فجوة الفجوة فرق الفرق".split()))          # names of no item: the difference of two others


_AS_SHARE = re.compile(r"(?i)(?:,?\s*(?:as |in )?(?:an? )?(?:%|per ?cent(?:age)?|share|proportion|anteil|part|en %|in %|نسبة|حصة)\s*(?:of|on|to|am|an|der|des|von|du|de|من)\s+(?:(?:the|its|their|our|total|all)\s+)*(?P<of>[^,;()\d%]+))|(?P<ratio>(?<!\w)(?:ratio|quota|quote|rate)(?!\w))")


def _of_its_row(out, known):
    """"EBITDA margin", "Rent, % of sales", "Cost ratio" and "Share of revenue" beside the name of a row: one cell of that row of the source over
    another one, or over the total of its column. A cell of another row says nothing about it."""
    for t in out:
        x = t.item
        if t.state != "untraced" or x.unit != "%" or x.end not in ("", "now", "was") or x.words & _MOVES or not x.raw:
            continue
        text = _level(x.label if not _in_a_table(x) else f"{x.label}, {_over_of(x)}")
        said = _AS_SHARE.search(text)
        margin = x.words & _MARGIN
        if not margin and not said:
            continue
        under = _sense(_words_in(said["of"] or ""), 0)[0] - _FILL if said else frozenset()
        all_words = _sense(x.words | x.more, 0)[0]
        fits, others = [], []
        for row in _rows_named(x, known):
            cells = [(g, theirs, v) for g, theirs, v in row if g.unit not in ("%", "pp", "x") and v]
            name = _sense(_row_name(row[0][0], known), 0)[0]
            times = {g.period for g, *_ in cells}
            now = x.period if x.period in times else "" if x.period else max(times, default="")          # a file without years holds the year of the slide
            for g, theirs, v in cells:
                if g.period != now:
                    continue
                measure = theirs - name - {g.period} - _MONTHS_READ - _FILL
                rest = all_words - name - _MARGIN - _RATE_WORDS - under - _FILL
                if margin and not (measure & _PROFIT and measure <= all_words | _GENERAL or not rest & _PROFIT and measure & _PROFIT) or not margin and not (measure and measure <= all_words | _TOTAL_WORDS and (measure & rest or measure <= under | _TOTAL_WORDS)):
                    continue
                own = bool(margin) or bool(measure - under - _TOTAL_WORDS)          # "Share of revenue" names nothing that is held against the revenue of its row
                for h, theirs_too, w in cells if own else ():
                    base = theirs_too - name - {h.period} - _MONTHS_READ - _FILL
                    if h is g or h.period != g.period or not _curs_agree(g.cur, h.cur) or not (base in _SALES if margin or not under else base and base <= under | _TOTAL_WORDS | _SOLD and base & (under | _SOLD)):
                        continue
                    if bool(g.cur) != bool(h.cur):               # "Stores" under "EUR m" is a channel when the row adds up with it, and a count when it does not
                        beside = [one.raw for one, words, _ in cells if one.period == h.period and one is not h and not words & _TOTAL_WORDS]
                        if not h.raw or abs(sum(beside) - h.raw) > 0.5 * len(beside) * h.step / (abs(h.value / h.raw) or 1.0) + 1e-9:
                            continue
                        v, w = g.raw, h.raw
                    fits.append((100 * abs(v / w), g, h))
                if under and measure <= under | _TOTAL_WORDS:    # "Share of revenue": over all rows
                    if whole := _total_over(g, theirs, known):
                        others.append((100 * abs(v / whole[0]), g, whole[1]))
        for share, g, h in (*fits, *others):
            if abs(share - abs(x.value)) <= 0.5000001 * x.step + 0.05 * (x.step >= 0.1) + 1e-9:
                _prove(t, "sum", f"{g.shown} of {h.shown if isinstance(h, _Fact) else h}, {_file_said(g.file)}, {g.place}")
                break


_SOLD = frozenset().union(*_SALES)
_FLOWS = _SOLD | _PROFIT | frozenset(map(_stem, "cost costs expense expenses spend spending investment investments capex wages orders kosten aufwand coûts dépenses تكاليف مصاريف".split()))


def _total_over(g, theirs, known):
    """(the total of the column a cell stands in, how it is said): the row that is called so, or all rows together."""
    column = [(h, words, w) for h, words, w in known.in_sheet(_sheet_of(g)) if h.col == g.col and h.period == g.period and h.unit == g.unit]
    total = [(w, h) for h, words, w in column if words & _TOTAL_WORDS and not theirs & _TOTAL_WORDS]
    if len(total) == 1:
        return total[0] if total[0][0] else None
    parts = [w for h, words, w in column if not words & _TOTAL_WORDS]
    return (sum(parts), f"the {_num_plain(sum(parts))} of all rows") if not total and len(parts) > 1 and sum(parts) else None


def _num_plain(v):
    return f"{v:,.10g}"


def _rows_named(x, known, sales=False):
    """The rows of the sources whose name stands beside the figure, each with all its cells. Two tables with that row are two rows.
    sales: a row that is called "Revenue" counts as well."""
    words = _sense(x.words, 0)[0]
    rows = {}
    for w in sorted(words - _COMMON_WORDS - _FILL - _MARGIN - _RATE_WORDS - _TOTAL_WORDS - (frozenset() if sales else _PROFIT) or words & _TOTAL_WORDS):
        for f, *_ in known.by_word.get(w, ())[:2000]:
            if f.col >= 0 and (key := (_sheet_of(f), f.row)) not in rows:
                name = _sense(_row_name(f, known), 0)[0]
                rows[key] = known.in_row(f) if name and name <= words | x.more and name & words and (sales or not name & _SOLD) else None
        if len(rows) > 4000:
            return []
    best = [(len(_row_name(r[0][0], known)), r) for r in rows.values() if r]
    most = max((n for n, _ in best), default=0)
    got = [r for n, r in best if n == most]
    return got if len(got) < 5 else []


# ---- stated rules
@dataclass
class _Rule:
    by: float                   # what one period adds: 1.5 (points), 8 (per cent) or an amount
    step: float
    unit: str
    cur: str
    many: float                 # how many of its periods a year has
    words: frozenset
    ahead: bool                 # it speaks of what is to come, and not of an average over past years
    span: "tuple | None"
    quote: str
    place: str
    fact: "_Fact | None"
    slide: int = 0


_PAST = re.compile(r"(?i)(?<!\w)(?:grew|rose|risen|fell|fallen|added|gained|lost|increased|decreased|declined|dropped|climbed|was|were|had|has|have|averaged|stieg|sank|wuchs|gestiegen|était|a (?:augmenté|progressé)|نما|ارتفع\w*|انخفض\w*|بلغ\w*|كان\w*|زاد\w*)(?!\w)")
_AHEAD = re.compile(r"(?i)(?<!\w)(?:plan\w*|project\w*|forecast\w*|assum\w*|expect\w*|target\w*|budget\w*|outlook|scenario|case|model\w*|will|would|adds?|grows?|gains?|rises?|falls?|loses?|drops?|declines?|increases?|shrinks?|opens?|cuts?|"
                    r"to (?:add|grow|gain|rise|fall)|pace|speed|prognos\w*|annahme\w*|planung|wächst|steigt|sinkt|prévision\w*|hypothèse\w*|croît|augmente|baisse|خطة|الخطة|توقعات|نفترض|افتراض|ينمو|تنمو|يزيد|تزيد|يضيف|تضيف|سوف)(?!\w)")
_DOWN = re.compile(r"(?i)(?<!\w)(?:falls?|loses?|drops?|declines?|decreas\w*|shrinks?|cuts?|less|down|minus|reduc\w*|sinkt|baisse|ينخفض|تنخفض|يتراجع|تتراجع)(?!\w)")
_OUTSIDE = re.compile(r"(?i)(?<!\w)(?:market|industry|sector|category|gdp|inflation|economy|competitors?|peers?|rivals?|population|costs?|prices?|wages?|markt|marché|السوق|التضخم)(?!\w)")
_RULE_FILL = _GENERAL | _FILL | _MOVES | frozenset(map(_stem, "add adds plan plans project projection projections forecast team base pace speed current currently assume assumed assumption expected expect rule rate growth point points percentage more less gain gains"
                                                    " suppliers supplier will would new model scenario case outlook target".split()))


def _rules_in(text, place, fact=None, slide=0):
    out, parts = [], []
    for s in _SENTENCE.split(_level(text)):                      # "online grows 20% a year, shops lose 3% a year" are two rules
        two = [p for p in re.split(r",\s+|;\s+|\s+(?:and|while|und|et|و)\s+", s) if p]
        parts += [(p, s) for p in two] if len(two) > 1 and all(_PER_TIME.search(p) and re.search(r"\d", p) for p in two) else [(s, s)]
    for s, whole in parts:
        if not (_PER_TIME.search(s) and re.search(r"\d", s)):
            continue
        periods = _periods_in(s)
        plain = _blank(s, [p[:2] for p in periods])
        found, taken = _amounts_in(plain, _comma_locale(s)), -1
        for i, a in enumerate(found):
            nxt = found[i + 1].start if i + 1 < len(found) else len(s)
            after, before = plain[a.end:nxt], plain[found[i - 1].end if i else 0:a.start]
            m = _PER_TIME.search(after)
            if m and (len(after[:m.start()].split()) > 5 or re.search(r"[;:]|,\s", after[:m.start()])):
                m = None
            if m is None:
                since = found[i - 1].end if i else 0             # "2 points a year for shop 7": the year belongs to the points
                m = next((k for k in _PER_TIME.finditer(before) if since + k.start() != taken and len(before[k.end():].split()) < 5 and not re.search(r"[;:]", before[k.end():])), None)
            else:
                taken = a.end + m.start()
            if m is None or a.unit in _SPANS or a.linked or i + 1 < len(found) and found[i + 1].linked or _BOUND_BEFORE.search(_ABOUT.sub(lambda k: k[0], plain[:a.start])):
                continue
            here = max(s.rfind(", ", 0, a.start), s.rfind(" and ", 0, a.start)) if i else -1
            clause = s[here + 1:nxt]
            if _PAST.search(clause) or not a.raw:
                continue
            down = a.raw < 0 or _DOWN.search(clause)
            many = _PER_WHAT.get((m["p"] or "").lower(), 1.0)
            span = next((e for p in periods if (e := _ends_of(p[2]))), None)
            by = abs(a.raw) * (a.scale or 1.0) * (-1 if down else 1)
            out.append(_Rule(by, a.step * (a.scale or 1.0), a.unit, a.cur, many, _words_in(_blank(plain, [(k.start, k.end) for k in found])), bool(_AHEAD.search(whole)) and not (span and not _AHEAD.search(clause)),
                             span, " ".join(text.split())[:200], place, fact, slide))
    return out


def _all_rules(known, pages, said):
    out, seen = [], set()
    for f, _, _ in known.all:
        if f.quote in seen and f.unit not in ("%", "pp"):
            continue
        if f.quote not in seen:
            seen.add(f.quote)
            if _PER_TIME.search(_level(f.quote)):
                got = _rules_in(f.quote, f"{_file_said(f.file)}, {f.place}", f)
                out += got
                if got:
                    continue
        if f.unit in ("%", "pp") and _PER_TIME.search(_level(f.label)) and not _PAST.search(f.label) and not any(r.fact is f for r in out):       # "Share gain a year | 2 points" in a table of assumptions
            over = " ".join(sorted(f.more))
            out.append(_Rule(f.value, f.step, f.unit, f.cur, 1.0, f.words, bool(_AHEAD.search(f"{f.label} {over}")), _ends_of(f.period), f.quote, f"{_file_said(f.file)}, {f.place}", f))
    for n, p in pages.items():
        for text, where in [*((t, "the source line of slide {}") for t in p.sources), *((t, "slide {}") for t in [*p.texts, *(" ".join(c) for g in p.tables for c in g)])]:
            for line in re.split(r"[\n\v]", text):
                out += _rules_in(line, where.format(n), slide=n)
    for c in dict((id(c), c) for c, _, _ in said).values():
        text = f"{c.get('name') or ''}: {c.get('text') or ''}"
        got = _rules_in(str(c.get("text") or ""), "d.figures()") or _rules_in(re.sub(r"[:_]", " ", text), "d.figures()")
        for r in got:
            r.words, r.ahead = _words_in(str(c.get("name") or "")) | r.words, r.ahead or bool(c.get("how") and _ASSUMED.search(str(c["how"])))
        out += got
    return out


def _series_of(out):
    """[[(time, _Found)]]: the figures of one line, one row or one column over time, in order."""
    lines = {}
    for t in out:
        m = re.fullmatch(r"(\d+)/([a-z]+)(\d+)/(\d+)", t.item.group)
        when = _at(t.item.period)
        if not m or not when or m[2] in ("words", "headline", "pie", "bridge", "radar"):
            continue
        keys = [("row", t.item.pos), ("col", m[4])] if m[2] == "table" else [("series", m[4])]
        for k in keys:
            lines.setdefault((m[1], m[2] == "table", m[3], k, t.item.unit, t.item.cur, t.item.words - {"forecast", "plan", "budget"}), {}).setdefault(when, []).append(t)
    out = []
    for got in lines.values():
        if len(got) > 1 and all(len(ts) == 1 for ts in got.values()) and len({w[1] for w in got}) == 1:
            out.append([(w[0], w[1], got[w][0]) for w in sorted(got)])
    return out


def _on_rule(rule, a, k):
    return a * (1 + rule.by / 100) ** k if rule.unit == "%" else a + rule.by * k


def _numbered(text):
    """{("shop", "7")}: names that only their number tells apart."""
    return {(_stem(m[1].lower()), m[2]) for m in re.finditer(r"([^\W\d_]{2,})\s+(?:no\.?\s*)?(\d{1,3})(?![\d%]|[.,]\d)", text)}


def _steps_of(line):
    """What one period can have added from each point to the next two, (least, most) in per cent and in points or an amount: a rule
    that none of them fits has no two neighbours on it."""
    out, half = [], [2.5 * t.item.step + 1e-9 * abs(t.item.value) for *_, t in line]
    for i, (w, _, a) in enumerate(line):
        for j in range(i + 1, min(i + 3, len(line))):
            k = (line[j][0] - w) * line[0][1]
            (lo, hi), (low, high) = ((x.item.value - h, x.item.value + h) for x, h in ((a, half[i]), (line[j][2], half[j])))
            grown = (100 * ((low / hi) ** (1 / k) - 1), 100 * ((high / lo) ** (1 / k) - 1)) if lo > 0 and low > 0 else (-math.inf, math.inf)
            out.append((*grown, (low - hi) / k, (high - lo) / k))
    return out


def _rule_explains(rule, points, spread):
    """Whether one start and one rate within what the rule says give every point as it is shown. points: [(periods from the start, value, half)]."""
    many = 41 if spread else 1
    for i in range(many):
        r = replace(rule, by=rule.by + spread * (2 * i / (many - 1) - 1) if many > 1 else rule.by)
        lo, hi = -math.inf, math.inf
        for k, v, half in points:
            by = (1 + r.by / 100) ** k if r.unit == "%" else 1.0
            if by <= 0:
                return False
            less = 0.0 if r.unit == "%" else r.by * k
            lo, hi = max(lo, (v - half - less) / by), min(hi, (v + half - less) / by)
        if hi - lo > 1e-6 * max(1.0, abs(hi)):
            return True
    return False


def _rules_kept(out, known, pages, said):
    lines = [s for s in _series_of(out) if any(not t.firm for *_, t in s) and len({t.item.value for *_, t in s}) > 1]
    rules = _all_rules(known, pages, said) if lines else []
    shown_names = frozenset(w for t in out if not re.search(r"/(?:words|headline)", t.item.group) for w in t.item.words)
    for line in lines:
        best, steps, mine = None, _steps_of(line), line[-1][2].item.words - _FILL - _MOVES
        tags, places, tried = _numbered(_level(line[-1][2].item.label)), {(t.fact.file, t.fact.place) for *_, t in line if t.fact}, set()
        for r in rules:
            whose = frozenset(n for w, n in _numbered(_level(r.quote)) if any(w == t[0] for t in tags)) if tags else frozenset()
            if whose and not whose & {n for _, n in tags}:
                continue                                         # the rule of shop 7 is not the rule of shop 12
            same = (r.by, r.step, r.unit, r.cur, r.many, r.words, r.ahead, r.span, r.slide, bool(r.fact), whose)
            if same in tried and not (r.fact and (r.fact.file, r.fact.place) in places):
                continue
            tried.add(same)
            lo, hi = r.by - r.step, r.by + r.step
            near = any(lo <= b and a <= hi for p in steps for a, b in ([p[:2]] if r.unit == "%" else [p[2:]])) or r.unit == "%" and line[0][2].item.unit == "%" and any(lo <= p[3] and p[2] <= hi for p in steps)
            if not near and not (mine and mine <= r.words):
                continue                                         # thousands of lines of a source can hold a rule
            got = _follow(r, line, known, pages, rules, shown_names)
            if got and (best is None or got[0] > best[0]):
                best = got
        if best is None:
            continue
        _, rule, start, right, wrong, left = best
        per = {1.0: "year", 2.0: "half", 4.0: "quarter", 12.0: "month"}[rule.many]
        by = f"{abs(rule.by):.6g}%" if rule.unit == "%" else f"{abs(rule.by):.6g} points" if rule.unit == "pp" else _num(abs(rule.by), start.item) if start.item.value else f"{abs(rule.by):.6g}"
        how = f"{start.item.shown} in {start.item.period} {'less' if rule.by < 0 else 'plus'} {by} a {per}"
        for t, _ in right:
            if start.state == "traced":
                _prove(t, "rule", f"{how} ({rule.place})", rule.fact)
        on = [id(t) for t, _ in right] + [id(start)]
        i = next((i for i, (*_, t) in enumerate(line) if wrong and t is wrong[0][0]), 0)
        if not (len(wrong) == 1 and 0 < i < len(line) - 1 and id(line[i - 1][2]) in on and id(line[i + 1][2]) in on):
            wrong, left = [], left + wrong                       # a level that is reached, or a line that turns, is another rule
        for t, value in wrong:
            if _open(t) and not _said_apart(t, value, out, known):
                _refute(t, "rule", f'{how} gives {_num(value, t.item)} ({rule.place}: "{rule.quote[:160]}")', _num(value, t.item), rule.fact)
        for t, value in left:
            if t.state == "untraced":
                t.why, t.should = f"it leaves the stated rule: {how} gives {_num(value, t.item)} ({rule.place})", _num(value, t.item)


def _said_apart(t, value, out, known):
    """"The new plant adds 3 points in 2028": a jump that is written down is no error."""
    x, off = t.item, abs(t.item.value - value)
    near = lambda y: y.unit in ({"%", "pp"} if x.unit == "%" else {x.unit}) and y.period[:4] == x.period[:4] and abs(abs(y.value) - off) <= 0.5 * max(x.step, y.step) + 1e-9
    return any(near(o.item) and o is not t and o.item.unit != "%" or near(o.item) and o.item.words & _MOVES and o is not t for o in out) or any(near(f) and (f.unit != "%" or f.words & _MOVES) for f, _, _ in known.all[:100_000])


def _follow(rule, line, known, pages, rules, shown_names):
    """(how well, rule, the point it starts from, [(right, value)], [(wrong, value)], [(left open, value)]) of a line under a rule, or None
    when nothing says that the rule is about this line. That is said by the same words, or by most of its points following it."""
    x = line[-1][2].item
    fits_unit = rule.unit == "pp" and x.unit == "%" or rule.unit == "%" or rule.unit == x.unit and _curs_agree(rule.cur, x.cur) and rule.unit not in ("pp", "x") and (rule.cur or x.unit or not x.cur)
    if not fits_unit or rule.many != line[0][1] or rule.slide and rule.slide != x.slide and not rule.words & x.words:
        return None
    page = pages[x.slide]
    about, ours = rule.words - _RULE_FILL, x.words | x.more
    text = f"{x.label} {x.where} {page.title}"
    if _OUTSIDE.search(rule.quote) and any(m[0].lower() not in text.lower() for m in _OUTSIDE.finditer(rule.quote)):
        return None                                              # "the market grows 5% a year" is not our revenue
    linked = rule.words & ours - _FILL - _MOVES
    if about and not linked and any(f.quote != rule.quote for w in about for f, _, _ in known.by_word.get(w, ())[:200]):
        return None                                              # its words name another figure of the sources
    own = {id(t.fact) for *_, t in line}
    if any(f.quote != rule.quote and id(f) not in own and f.unit == x.unit and f.words <= about | _GENERAL and not f.words & (x.words - _GENERAL) for w in about & x.more - x.words for f, _, _ in known.by_word.get(w, ())[:200]):
        return None                                              # the chart is called "Capacity and demand", and the rule is about the other line
    for w in sorted(about - ours):                                       # "North adds 2 points a year" says nothing about the line of the south
        if w in shown_names or any(f.quote != rule.quote and f.unit == x.unit and f.words & x.words and f.words - x.words <= about for f, _, _ in known.by_word.get(w, ())[:200]):
            return None
    if rule.span:
        lo, hi = float(rule.span[0]), float(rule.span[1])
        if not rule.ahead:
            return None
        line = [p for p in line if lo <= p[0] <= hi + 1 - 1 / rule.many + 1e-9]
    firm = [i for i, (*_, t) in enumerate(line) if t.firm]
    later = [i for i in firm if any(not t.firm for *_, t in line[i + 1:]) and not any(j > i for j in firm)]
    at = firm[-1] if later else None
    if firm and at is None:
        return None
    if at is not None:
        line = line[at:]
    if len(line) < 2:
        return None
    k = lambda w: round((w - line[0][0]) * rule.many, 6)
    step = min(_seen_step(t.item) for *_, t in line)              # 11 between 10.8 and 12.1 is 11.0
    shown = [(k(w), t.item.value, 0.5 * step + 1e-9 * abs(t.item.value), t) for w, _, t in line]
    spread = 0.5 * rule.step if rule.step < abs(rule.by) else 0.0
    if rule.unit == "%" and x.unit == "%" and _rule_explains(replace(rule, unit="pp"), [s[:3] for s in shown], 0.0):
        rule = replace(rule, unit="pp")
    if at is None and not rule.ahead:
        return None
    if len(shown) > 2 and _rule_explains(rule, [s[:3] for s in shown], spread) or len(shown) == 2 and (linked or rule.slide) and _rule_explains(rule, [s[:3] for s in shown], 0.0):
        return (len(shown), 1, bool(rule.fact)), rule, shown[0][3], [(t, 0.0) for *_, t in shown[1:]], [], []
    # one start: the traced figure, exact as its source has it, or the one most points agree on
    starts = [(shown[0], v, h) for v, h in {(shown[0][1], shown[0][2]), *([(shown[0][3].fact.value, 0.5 * shown[0][3].fact.step)] if at is not None and shown[0][3].fact and abs(shown[0][3].fact.value - shown[0][1]) <= 2 * shown[0][2] else [])}] \
        if at is not None else [(s, s[1], s[2]) for s in shown]

    def judged(start, v, half):
        out, prev = [], (start[0], v, half)
        for s in shown:
            if s is start:
                continue
            here = _on_rule(rule, v, s[0] - start[0])
            grown = (1 + rule.by / 100) ** (s[0] - start[0]) if rule.unit == "%" else 1.0
            chain = _on_rule(rule, prev[1], s[0] - prev[0])
            ok = abs(s[1] - here) <= s[2] + 1e-9 * abs(here) + 0.2 * half * grown or s[0] > prev[0] and abs(s[1] - chain) <= s[2] + 1e-9 * abs(chain)
            if ok:
                prev = s[:3]
            out.append((s, here, ok))
        return out
    got = max((judged(*s) + [s] for s in starts), key=lambda g: sum(ok for _, _, ok in g[:-1]))
    start, got = got[-1][0], got[:-1]
    right, off = [(s[3], v) for s, v, ok in got if ok], [(s, v) for s, v, ok in got if not ok]
    if not off:
        return (len(shown), 1, bool(rule.fact)), rule, start[3], right, [], []
    start_at = start[3].fact
    linked = linked or bool(rule.fact and start_at and (rule.fact.file, rule.fact.place) == (start_at.file, start_at.place))          # "The share was 12% in 2025. The plan adds 2 points a year."
    enough = 2 if linked or rule.slide == x.slide and rule.slide else 3
    enough += at is None
    # steps that go on from the point that left the line: a level that moved, and nobody can tell why
    moved = len(off) > 1 and all(abs(b[1] - _on_rule(rule, a[1], b[0] - a[0])) <= a[2] + b[2] for (a, _), (b, _) in zip(off, off[1:])) and off[-1][0][0] == shown[-1][0]
    other = [r for r in rules if r.unit == rule.unit and abs(r.by - rule.by) > 1e-9 and r.many == rule.many and not _OUTSIDE.search(r.quote)]
    for s, _ in off:                                             # "8% a year to 2027, then 5%"
        before = next((p for p in reversed(shown) if p[0] < s[0]), None)
        if before and any(abs(s[1] - _on_rule(r, before[1], s[0] - before[0])) <= s[2] + before[2] for r in other):
            return None
    if len(right) >= enough and len(right) > len(off):
        ends_well = got[-1][2]
        if not rule.ahead and ends_well and rule.unit == "%":
            return None
        return (len(right), 0, bool(rule.fact)), rule, start[3], right, [] if moved else [(s[3], v) for s, v in off], [(s[3], v) for s, v in off] if moved else []
    # few points or none follow it, but the words name this very figure
    mine = x.words - _FILL - _MOVES
    named = mine and mine <= rule.words and about <= ours and x.more - _GENERAL - _FILL <= rule.words and not _NOT_NOW.search(re.sub(r"(?i)\b(?:plan\w*|forecast\w*|budget\w*)\b", "", f"{x.label} {x.where}"))
    surely = rule.fact is None and rule.slide or rule.fact is not None and rule.fact.file in known.sure
    if named and surely and rule.ahead and at is not None and not moved and not got[-1][2]:
        far = [(s, v) for s, v in off if not _rule_explains(rule, [shown[0][:3], s[:3]], spread)]
        if far and far[-1][0] is shown[-1]:
            return (0, 0, bool(rule.fact)), rule, start[3], right, [(s[3], v) for s, v in far], []
    return ((len(right), -1, bool(rule.fact)), rule, start[3], right if len(right) >= enough else [], [], [(s[3], v) for s, v in off]) if len(right) >= enough or moved and (linked or rule.slide) else None


def _sums_given(out, said):
    """A figure of d.figures() whose own sum gives something else, where the slides show it."""
    for c, a, worth in said:
        how = str(c.get("how") or "")
        got = _safe_sum(how) if how and not c.get("file") and _looks_sum(how) else None
        if got is None or not _sum_differs(c["text"], got):
            continue
        hits = [t for t in out if t.state == "untraced" and t.item.unit == a.unit and _curs_agree(t.item.cur, a.cur) and abs(abs(t.item.value) - abs(worth)) <= 1e-9 * abs(worth) + 1e-9]
        names = _words_in(_level(str(c.get("name") or "")))
        mine = [t for t in hits if names & t.item.words] or (hits if len({t.item.words for t in hits}) == 1 else hits[:1])
        for t in mine:
            _refute(t, "sum", f"{_OWN_SUM}{_sum_said(c['text'], got)} ({how})", _sum_said(c["text"], got))


def _fit_each_other(out, known, pages, said):
    _rules_kept(out, known, pages, said)
    _said_fits(out, known, pages)
    _sums_given(out, said)
    for t in out:                                                # "team projection at 1.5 points a year" in the source line: the rate is said to be assumed
        x = t.item
        if t.state == "untraced" and any(_ASSUMED.search(s) and any(a.unit == x.unit and a.raw * (a.scale or 1.0) == x.value and _curs_agree(a.cur, x.cur) for a in _amounts_in(_level(s))) for s in pages[x.slide].sources):
            _prove(t, "assumed", "the source line says it is assumed")


def _worth_said(f):
    """The value of a fact as the source writes it, with the scale its headings give it: "8,940 (EUR k)"."""
    if f.value == f.raw or not f.raw or not re.fullmatch(r"[\W\d]+", f.shown):
        return f.shown
    scale = {1e3: "k", 1e6: "m", 1e9: "bn", 1e5: "lakh", 1e7: "crore"}.get(float(f"{f.value / f.raw:.6g}"))
    return f"{f.shown} ({' '.join(y for y in (f.cur, scale) if y)})" if scale else f.shown


def _name_said(x):
    return ", ".join(y for y in (x.where, x.label if x.label not in x.where else "", x.period if x.period and x.period not in f"{x.label} {x.where}" else "") if y)


def _differ_said(found):
    """Two sources that disagree are no error of the deck: which one it used, and what the other says."""
    f = found.fact
    rest = " and ".join(f"{_file_said(o.file)} says {_worth_said(o)} ({o.place})" for o in found.others)
    if f is None:                                                # its sum is right or it is assumed, but the source has another value under that name
        return f"{_name_said(found.item)}: {found.item.shown} is {'assumed' if found.by == 'assumed' else f'worked out ({found.why})'}, and {rest} under the same name. If it is another figure, give it a name of its own; if not, take the source's"
    return f"{_name_said(found.item)}: {found.item.shown} is from {f.place if f.place.startswith(f.file) else f'{_file_said(f.file)} ({f.place})'}, and {rest}. Say on the slide which one it is"


_DAY_SAID = re.compile(rf"(?i)(?<!\d)\d{{1,2}}(?:st|nd|rd|th|er|\.)?\s(?:of\s)?(?:{'|'.join(sorted(_MONTH_NO, key=lambda w: (-len(w), w)))})(?!\w)|(?<!\w)(?:{'|'.join(sorted(_MONTH_NO, key=lambda w: (-len(w), w)))})\.?\s\d{{1,2}}(?:st|nd|rd|th)?(?![\d.,%])|"
                       r"(?<!\d)\d{1,4}([./-])\d{1,2}\1\d{1,4}(?!\d)|(?<![\d.,])(?:19|20)\d\d(?![\d.,]\d|\d|%)")


def _passed_over(prs, items):
    """Whether a slide holds a number that is not among the figures, and no year, date or page number either. Then the count says so."""
    for n, slide in enumerate(prs.slides, 1):
        if slide._element.get("show") in ("0", "false"):
            continue
        known = {d for x in items if x.slide == n for d in re.findall(r"\d+", f"{_level(x.shown)} {abs(x.raw):.10g}")}
        for shape, _ in _slide_shapes(slide.shapes):
            if _is_skipped_shape(shape):
                continue
            cells = [_words_of(c) for row in shape.table.rows for c in row.cells if not c.is_spanned] if getattr(shape, "has_table", False) and shape.has_table else []
            for said in (*_text_of(shape).split("\n"), *cells):
                if _SOURCE_LINE.match(said):
                    continue
                s = _level(said)
                s = _blank(_DAY_SAID.sub(lambda m: " " * len(m[0]), s), [p[:2] for p in _periods_in(s)])
                if any(d not in known for d in re.findall(r"(?<![^\W\d_])(?<!\d)\d+", s)):
                    return True
    return False


def _count_said(trace, sources, titles=None):
    """The lines under a saved deck: how many of its figures were traced, and which were not. Never "all": what it did not read as a figure it does not know."""
    if not trace.total:
        return []
    found, slides = len(trace.unnamed), trace.slides
    done = len(trace.traced) - found
    where = f" Look at slide {slides[0]}." if len(slides) == 1 else f" Look at slides {', '.join(map(str, slides[:-1]))} and {slides[-1]}." if slides else ""
    if found:
        out = [(f"{found} of {trace.total} figures found in the files." if not done else f"{done} of {trace.total} figures traced. {found} more found in the files.")
               + (" Their names are in another language there, so check that each stands in the right row." if found > 1 else " Its name is in another language there, so check that it stands in the right row.") + where]
    elif done == trace.total:
        out = [f"{done} figures traced." if done > 1 else "The one figure is traced."]
    else:
        out = [(f"{done} of {trace.total} figures traced." if trace.total > 1 else "The one figure is not traced.") + where]
    out[0] += " Other numbers on the slides were not compared." * trace.passed
    out += [f"{name} {why}." for name, why in trace.unread]
    if trace.untraced:
        out.append("Not traced, which is no fault. " + ("Take it from the files, give its sum in d.figures(), (\"8 points\", \"26 - 18\"), or write \"assumed\" there and say so on the slide."
                                                        if sources else "Name the files the figures come from: d.given(\"accounts.xlsx\")."))
        def after(x):
            """A title is read first and a bridge is a sum: their figures come before the others, and none of them is cut off."""
            title = (titles or {}).get(x.slide)              # an amount that is kept together in its line is read as words
            return 0 if x.where == "the title" or title and x.where.startswith(f'the words "{title[:60]}') else 1 if "/bridge" in x.group else 2
        groups, open_ = {}, sorted(trace.untraced, key=lambda t: after(t.item))
        most = max(8, len({(t.item.slide, t.item.where, t.item.label) for t in open_ if after(t.item) < 2}))
        for t in open_:
            x = t.item
            if t.remark or t.why.startswith((_DIFFER, _ELSE_SAID)):
                continue
            groups.setdefault((x.slide, x.where, x.label if x.label not in x.where else ""), []).append(x.shown + (f" ({x.period})" if x.period and x.period not in x.label else ""))
        out += list(dict.fromkeys(f"slide {t.item.slide}: {_name_said(t.item)}: the slide says {t.item.shown}, and {t.why}" for t in open_ if t.remark or t.why.startswith((_DIFFER, _ELSE_SAID))))[:most]
        for (n, where, label), shown in list(groups.items())[:most]:
            out.append(f"slide {n}: {where}{f', {label}' if label else ''}: {', '.join(shown[:8])}{' ..' if len(shown) > 8 else ''}")
        if len(groups) > most:
            out.append(f"and {len(groups) - most} more places")
    return out


def _file_said(name):
    return re.split(r"[\\/]", str(name))[-1]


def _called(x):
    """What a figure is called in a sentence: "net sales, 2025"."""
    name = x.label or x.where
    return f"{name}, {x.period}" if name and x.period and x.period not in name else name or x.period


def _wrong_said(found):
    """What follows "slide 1": both values and where the other one stands. Whether the two are meant to be one figure nobody here knows, so that is asked (_same_figure)."""
    x, f = found.item, found.fact
    here = f"has {x.shown} for {_called(x)}"
    if found.by != "source" or f is None:
        return f"{here}; {found.why}"
    place = f.place.removeprefix(f.file).lstrip(" ,:")
    return f"{here}; {_file_said(f.file)}{', ' if place else ''}{place} has {_worth_said(f)}"


def _same_figure(many, from_files=(True,)):
    """What the writer is asked about a figure that has another value elsewhere. from_files: whether that value is a file's (True) or worked out (False), or both."""
    other = "the file's value" if all(from_files) else "the file's value, or the one worked out," if any(from_files) else "the value worked out"
    return (f"{'For each of these: are' if many > 1 else 'Are'} they the same figure? If so, take {other} or say why not. "
            "If the slide's is for another month, part or case, keep it and say on the slide which.")
