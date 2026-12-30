"""Page parts for a new PowerPoint deck: the agent writes one short script with them, looks at the drawn pages and fixes
what it sees. Everything is native and editable: a theme, three layouts with real placeholders, charts, tables.

Every part is given a Box, a rectangle in inches. A page has one, `page.body`; cut it up with .cols() and .rows(), and
edges line up by themselves. Text goes down in size only as far as MIN; what still does not fit, overlaps or leaves the
page is printed by save(), so a script never fails without saying so and never hides a fault either.
"""
import ast
import bisect
import copy
import datetime as dt
import decimal
import difflib
import hashlib
import json
import math
import os
import re
import tempfile
from dataclasses import dataclass
from fractions import Fraction

from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_AXIS_CROSSES, XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_TICK_LABEL_POSITION, XL_TICK_MARK
from pptx.enum.dml import MSO_LINE
from pptx.enum.dml import MSO_THEME_COLOR as TC
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.xmlchemy import OxmlElement
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

W, H, EDGE, GAP = 13.333, 7.5, 0.6, 0.35
TITLE, HEAD, HEAD_LOW, BODY, MID, MIN, TABLE, TABLE_MID, TABLE_MIN, LABEL, SOURCE, FIGURE, COVER = 24, 18, 16, 18, 16, 14, 16, 14, 12, 12, 10, 34, 40
AIR, TALL = 24, 1.8           # points between paragraphs at most, and how far the rows of a table may spread, when the page has room
ASKED = 1                     # the step of the type sizes a script's boxes are read at: 16 points for words
# A screen, and a sheet that is printed and read in the hand: a teaser, a fact sheet, a tear sheet.
_SCREEN = dict(W=W, H=H, EDGE=EDGE, GAP=GAP, TITLE=TITLE, HEAD=HEAD, HEAD_LOW=HEAD_LOW, BODY=BODY, MID=MID, MIN=MIN, TABLE=TABLE, TABLE_MID=TABLE_MID, TABLE_MIN=TABLE_MIN, AIR=AIR, TALL=TALL, ASKED=ASKED, LABEL=LABEL, SOURCE=SOURCE, FIGURE=FIGURE, COVER=COVER)
_SHEET = dict(W=8.27, H=11.69, EDGE=0.7, GAP=0.28, TITLE=18, HEAD=12, HEAD_LOW=12, BODY=11, MID=10, MIN=10, TABLE=10, TABLE_MID=10, TABLE_MIN=9, AIR=14, TALL=1.35, ASKED=0, LABEL=9, SOURCE=8, FIGURE=24, COVER=30)
INK, PAPER, DARK, TINT, MAIN, MARK, MUTED, GOOD, BAD = (TC.TEXT_1, TC.BACKGROUND_1, TC.TEXT_2, TC.BACKGROUND_2, TC.ACCENT_1,
                                                       TC.ACCENT_2, TC.ACCENT_3, TC.ACCENT_4, TC.ACCENT_5)
COLORS = {"ink": "22282B", "dark": "183A37", "tint": "EEF2F1", "main": "1F6F68", "mark": "C8553D", "muted": "A3ADB0",
          "good": "4C8C5A", "bad": "B5473C", "soft": "566166"}
_SLOT = {"ink": "dk1", "dark": "dk2", "tint": "lt2", "main": "accent1", "mark": "accent2", "muted": "accent3",
         "good": "accent4", "bad": "accent5", "soft": "accent6"}
# Widths of Calibri's letters in thousandths of the type size: text is measured here, on any computer, fonts or not.
_WIDTH = {c: w for w, cs in {
    220: " 'il", 240: ",j’‘", 260: ".:;I", 300: "()-[]`f", 320: "!J{}", 340: "rt", 380: "/\\", 400: "\"sz", 420: "Lc“”", 440: "x",
    460: "?FSZkvy|", 480: "ETYag", 500: "#$*+0123456789<=>^_e~–•−€£", 520: "KPXbdhnopqu", 540: "BCR", 560: "V", 580: "A", 620: "DH",
    640: "GNU", 660: "O", 680: "&Q", 720: "%w", 800: "m", 860: "M", 880: "W", 900: "@—"}.items() for c in cs}
# Other fonts against Calibri, and how much wider their bold is.
_WIDER = {"arial": (1.12, 1.09), "helvetica": (1.12, 1.09), "segoe ui": (1.1, 1.09), "tahoma": (1.1, 1.15), "aptos": (1.08, 1.06), "georgia": (1.12, 1.13),
          "trebuchet ms": (1.08, 1.07), "verdana": (1.29, 1.14), "century gothic": (1.2, 1.05), "cambria": (1.02, 1.07), "times new roman": (1.02, 1.06)}
_font = {"wider": (1.0, 1.03)}
_ARABIC = re.compile(r"[\u0590-\u08ff\ufb1d-\ufefc]")


def _wide(text, size, bold=False):
    """The width of one line in inches."""
    n = sum(_WIDTH.get(c) or (1000 if ord(c) > 0x2e7f and not _ARABIC.match(c) else 600 if c.isupper() else 510) for c in text)
    wider, thick = _font["wider"]
    return n * size * wider * (thick if bold else 1) * 1.03 / 72000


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


def _held(text):
    """A minus stays with its figure and a figure with its unit or currency, wherever the line breaks: "-4.3%", "EUR 16.2 m"."""
    text = re.sub(r"(?<![\w.,)\-\u2212])-(?=(?:[A-Z]{0,3}[$€£])?\d)", "\u2212", str(text))
    text = re.sub(r"\b([A-Z]{3}) (?=[\u2212(]?\d)", "\\1\u00a0", text)
    return re.sub(r"(?<=\d) (?=(?:m|bn|k|x|bps|million|billion)\b|%)|(?<=\d)(?<!\d{4}) (?=\d{3}(?!\d))", "\u00a0", text)


def _plain(text):
    return re.sub(r"\*\*(.+?)\*\*", r"\1", _held(text))


WORDS = {"PASS": "passes", "FAIL": "fails", "TRUE": "yes", "FALSE": "no", "True": "yes", "False": "no"}      # a table speaks plainly

TIME = re.compile(r"\d|^(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)|^(?:ال)?(?:يناير|فبراير|مارس|[أا]بريل|مايو|يونيو|يوليو|[أا]غسطس|سبتمبر|"
                  r"[أا]كتوبر|نوفمبر|ديسمبر|ربع)", re.I)


@dataclass(frozen=True)
class Box:
    x: float
    y: float
    w: float
    h: float
    rtl: bool = False

    def cols(self, *parts, gap=GAP):
        """Side by side: cols(3, 2) is two boxes, 3 to 2. In a right-to-left deck the first is on the right."""
        total, x, out = sum(parts), self.x, []
        for p in (parts[::-1] if self.rtl else parts):
            w = (self.w - gap * (len(parts) - 1)) * p / total
            out.append(Box(x, self.y, w, self.h, self.rtl))
            x += w + gap
        return out[::-1] if self.rtl else out

    def rows(self, *parts, gap=GAP):
        """One under the other: rows(1, 3)."""
        total, y, out = sum(parts), self.y, []
        for p in parts:
            h = (self.h - gap * (len(parts) - 1)) * p / total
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
                                        near=[str(x.value) for x in row[:c - 1] if isinstance(x.value, str)] + [x for x in [head.get(c)] if x], block=list(block), above=set(above))
                            for ref in wanted[r, c]:
                                out[ref] = here
                            blank += [(sheet, r, c)] * (value is None)
                        if value is None or isinstance(value, str):
                            head[c] = value
                    words = [x.value for x in row if isinstance(x.value, str)]
                    if not words and all(x.value is None for x in row):
                        block = []
                    elif words and len(above) < 200:         # headings, not every row of a long list
                        said = [x for x in map(_scale_said, words) if x]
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


def _heading_scale(cell, money):
    """What a cell is in by its number format, its row, its column and, for money, by what stands over the table. None: nothing says."""
    shown = _amounts_read(_written(1, cell["fmt"])[0], True)
    if _DIVIDES.search(_bare(cell["fmt"])):
        return 1.0
    if shown and shown[0][1] > 1:
        return shown[0][1]
    near = next((x for x in map(_scale_said, cell["near"]) if x), None)
    if near or not money:
        return near
    return cell["block"][-1] if cell["block"] else next(iter(cell["above"])) if len(cell["above"]) == 1 else None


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
    has = _heading_scale(cell, money) or (1.0 if abs(v) >= 1e6 else None)
    if has is None and abs(v) >= 1000:
        unit = re.search(r"[^0#?.,]*$", unquoted)[0]
        base = form[:len(form) - len(unit)]
        raise ValueError(f"""{where} holds {v:,.10g} and no heading says in what. Write the form as '{base}{"," * max(1, round(math.log(want, 1000)))}{unit}' to divide it, or as '{base}"{unit}"' to write it as it stands.""")
    return _in_form(v * (has or want) / want, form)


def _claims_file(path, temp=None):
    """Where the script leaves word of a deck's figures for the app: in the temp folder, by the place of the deck."""
    folder = temp or tempfile.gettempdir()
    return os.path.join(folder, "meshpool-figures", hashlib.sha256(os.path.normcase(os.path.realpath(str(path))).encode("utf-8", "replace")).hexdigest() + ".json")


PROOFS = ("numbers", "bars", "line", "bridge", "table", "compare", "timeline", "steps", "picture", "text")
_NO_SPACE = re.compile(r"[\u3040-\u30ff\u31f0-\u31ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff66-\uff9f\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff]")


class Deck:
    """Deck(colors={"main": "7A3E2B"}, font="Calibri"): the look, set once in the theme. Right to left when rtl=True.
    paper="A4" or "Letter": upright sheets to print, with type for reading in the hand."""

    def __init__(self, colors=None, font="Calibri", rtl=False, paper=""):
        globals().update({**_SHEET, **({"W": 8.5, "H": 11.0} if str(paper).lower() == "letter" else {})} if paper else _SCREEN)
        self.prs, self.rtl, self.font, self.pages, self.faults, self.notes = Presentation(), rtl, font, [], [], []
        self._figs, self._fig_norms, self._given, self._figures_called = _Figures(), {}, [], False
        self.story, self.hues, self.material = None, {}, []       # outline(), options(), given()
        self.colors = {**COLORS, **{k: str(v).lstrip("#").upper() for k, v in (colors or {}).items() if k in COLORS}}
        self.prs.slide_width, self.prs.slide_height = Inches(W), Inches(H)
        _font["wider"] = _WIDER.get(font.lower(), (1.0, 1.03))
        self._theme()
        self._layouts()

    def figures(self, table):
        """One table of the deck's figures: f = d.figures({"revenue 2026": ("model.xlsx", "Valuation!B21"), "staff": "120", "gap": ("8 points", "26 - 18")}).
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
                val, how = val[0], str(val[1])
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
            word = {"deck": os.path.realpath(str(path)), "given": [os.path.abspath(m) for m in self.material],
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
        """The files the figures come from, relative to the folder the script runs in. text: the lines with a figure that the person wrote in the chat."""
        self.material = [str(f) for f in files]
        self._given_text, self._given_called = str(text or ""), True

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
        proof is one of numbers, bars, line, bridge, table, compare, timeline, steps, picture, text; figures are names from d.figures() and may be left out."""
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
        return (sh.text_frame.text or "") if sh is not None and sh.has_text_frame else ""

    @staticmethod
    def _story_key(text):
        s = _plain(text).replace("\u00a0", " ").replace("\u202f", " ").replace("\u2212", "-")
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
        """What a reader of a screen deck would stumble on. Silent on a sheet, a hidden slide, and when in doubt."""
        if W < H:
            return []
        pages = [p for p in self.pages if not p.cover and p.slide._element.get("show") not in ("0", "false")]
        out, kinds = [], set()

        def say(n, kind, what):
            if (n, kind) not in kinds:
                kinds.add((n, kind))
                out.append((n, what))

        for p in pages:
            if _chart_says_nothing_new(p):
                say(p.n, "chart", "leave the chart out or show what the figures don't: over time, by part, against a limit")
            nwords = _page_words(p)
            if nwords > 110:
                say(p.n, "words", f"this page has {nwords} words: cut to at most about 110")
            told = _figure_told_thrice(p)
            if told:
                say(p.n, "figure", f"{told} is told three times or more on this page: say it once")
            src = p.source or ""
            english = not _ARABIC.search(src + (p.slide.shapes.title.text_frame.text if p.slide.shapes.title else ""))
            if english and _CAVEAT.search(src):
                say(p.n, "caveat", "say the caveat on the page: the source line only names where figures come from")
            if _FILE_SOURCE.fullmatch(src.strip()):
                say(p.n, "file", "name the source in words, with its date")
            losers = _more_than_the_only_loser(p)
            if losers:
                say(p.n, "only", f"the title says one alone loses, and the page shows a loss for {' and '.join(losers)}")
            if p.empty > 0.38:
                say(p.n, "empty", f"the lower {p.empty:.0%} of the page is empty: a table or chart in place of the panels, or join it with another page; more words are no cure")
        for n, what in _same_shape_remarks(pages, [p.n for p in self.pages if p.cover]):
            say(n, "shape", what)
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
                _place(ph, Box(EDGE, 0.45, W - 2 * EDGE, 2 * TITLE * 1.2 / 72))
                body = ph._element.txBody.find(qn("a:bodyPr"))
                for k, v in {"anchor": "t", "lIns": "0", "rIns": "0", "tIns": "0", "bIns": "0"}.items():
                    body.set(k, v)
                for auto in list(body):
                    body.remove(auto)
        styles = master._element.find(qn("p:txStyles"))
        level = styles.find(qn("p:titleStyle")).find(qn("a:lvl1pPr"))
        level.set("algn", side)
        level.set("rtl", "1" if self.rtl else "0")
        run = level.find(qn("a:defRPr"))
        run.set("sz", str(TITLE * 100))
        run.set("b", "1")
        for lay in self.prs.slide_layouts:
            for ph in list(lay.placeholders):
                kind = str(ph.placeholder_format.type)
                if "SLIDE_NUMBER" in kind:
                    _place(ph, Box(EDGE if self.rtl else W - EDGE - 0.6, H - 0.52, 0.6, 0.28))
                    _style(ph, SOURCE, "accent6" if lay.name == "Page" else "bg1", "l" if self.rtl else "r", "ctr")
                elif "DATE" in kind or "FOOTER" in kind:
                    ph._element.getparent().remove(ph._element)
                elif lay.name == "Page":
                    xfrm = ph._element.spPr.find(qn("a:xfrm"))
                    if xfrm is not None:
                        ph._element.spPr.remove(xfrm)
                elif "TITLE" in kind and "SUBTITLE" not in kind:
                    _place(ph, Box(EDGE + 0.3, H * 0.31, W - 2 * EDGE - 1.2, 1.5))
                    _style(ph, COVER, "bg1", side, "b")
                else:
                    _place(ph, Box(EDGE + 0.3, H * 0.31 + 1.65, W - 2 * EDGE - 1.2, 0.9))
                    _style(ph, 18, "bg1", side, "t")
            if lay.name != "Page":
                fill = lay.background.fill
                fill.solid()
                fill.fore_color.theme_color = DARK

    def _add(self, layout, title):
        lay = next(x for x in self.prs.slide_layouts if x.name == layout)
        sl = self.prs.slides.add_slide(lay)
        sl.shapes.title.text_frame.text = _held(title)          # measured held, so written held: no "EGP" / "95m"
        return sl

    # ------------------------------------------------------------------------------------------------ the pages
    def cover(self, title, under="", layout="Cover"):
        title, under = self._said(title), self._said(under)
        sl = self._add(layout, title)
        for ph in list(sl.placeholders):
            if ph.placeholder_format.idx:
                if under:
                    ph.text_frame.text = _held(under)
                else:
                    ph._element.getparent().remove(ph._element)
        page = Page(self, sl, cover=True)
        n = _lines(title, COVER, W - 2 * EDGE - 1.2, True)
        if n > 2:
            page.fault("the title takes more than two lines")
        elif n == 2:
            self._even(sl.shapes.title, title, COVER, Box(EDGE + 0.3, H * 0.31, W - 2 * EDGE - 1.2, 1.5))
        return page

    def _even(self, shape, title, size, box):
        """Two lines of about the same length, not one long line and a stray word."""
        w = box.w
        while w > 0.6 * box.w and _lines(title, size, w - 0.1, True) == 2:
            w -= 0.1
        w = min(box.w, w + 0.02 * box.w)
        _place(shape, Box(box.x + (box.w - w if self.rtl else 0), box.y, w, box.h))

    def section(self, title, under=""):
        return self.cover(title, under, "Section")

    def page(self, title, source="", notes=""):
        """A page with its message as the title. source: where the figures come from, small at the foot."""
        title, source, notes = self._said(title), self._said(source), self._said(notes)
        sl = self._add("Page", title)
        for ph in sl.slide_layout.placeholders:
            if "SLIDE_NUMBER" in str(ph.placeholder_format.type):
                sl.shapes._spTree.append(copy.deepcopy(ph._element))
        if notes:
            sl.notes_slide.notes_text_frame.text = str(notes)
        page = Page(self, sl)
        page.lines, page.source = _lines(title, TITLE, W - 2 * EDGE, True), str(source or "")
        if page.lines > 2:
            page.fault("the title takes more than two lines: shorten it")
        elif page.lines == 2:
            self._even(sl.shapes.title, title, TITLE, Box(EDGE, 0.45, W - 2 * EDGE, 2 * TITLE * 1.2 / 72))
        page.body = self._room(page.lines)
        if source:
            page._text(Box(EDGE + (0.8 if self.rtl else 0), H - 0.55, W - 2 * EDGE - 0.8, 0.34, self.rtl), [str(source)], SOURCE,
                       color=TC.ACCENT_6, name="Source", anchor=MSO_ANCHOR.MIDDLE)
            if _lines(source, SOURCE, W - 2 * EDGE - 0.8) > 2:
                page.fault("the source line is too long: name the files or documents and the date, the rest belongs in the notes")
        return page

    def _room(self, lines):
        top = 0.45 + min(2, lines) * TITLE * 1.2 / 72 + 0.7 * GAP
        return Box(EDGE, top, W - 2 * EDGE, H - 0.75 - top, self.rtl)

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
        pages. All pages start at one height and use one size of type: when one of them needs the smaller size, all take it."""
        pages = [p for p in self.pages if not p.cover]
        room = self._room(max((p.lines for p in pages), default=1))
        pages = [(p, p._slots()) for p in pages]
        small = any(not p._fits(0, room, slots) for p, slots in pages)
        for p, slots in pages:
            p._settle(2 if not p._fits(1, room, slots) else 1 if small else 0, room, slots)
        self.notes = [n for n in self.notes if "d.figures()" not in n[1]]            # said at an earlier save: a page may be hidden since
        self._checked()
        about = self.prs.core_properties                  # File > Info said "Steve Canny, 2013", from the library's own blank file
        about.title = _plain(self.pages[0].slide.shapes.title.text_frame.text)[:250] if self.pages and self.pages[0].slide.shapes.title else ""
        about.author = about.last_modified_by = about.comments = about.keywords = ""
        about.created = about.modified = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
        for sl in self.prs.slides:
            _own_side(sl)
        self.prs.save(str(path))
        print(f"{path}: {len(self.pages)} slides")
        for n, what in sorted(self.faults, key=lambda f: f[0]):
            print(f"slide {n}: {what}")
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
        return self.faults

    def _checked(self):
        """A check that breaks is told, it never stops the deck from being saved."""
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
        for p, amts in open_ones:
            bad = list(dict.fromkeys(amts))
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
                    number, _, percent = _plain_figure(text)
                    value = min((got, got * 100.0), key=lambda v: abs(abs(v) - number)) if percent else got
                    note = (at, f'the figure "{key}" says {text}, its sum gives {value:,.{4 if percent else 10}g}{"%" * percent} ({how})')
                    self.notes += [note] * (note not in self.notes)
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
        lost = [(k, t) for k, t in ask if not _found_in(t, nums)]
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
_TEXT_FILE = {".md", ".txt", ".csv", ".tsv", ".json", ".html", ".htm"}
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
            return a + b if isinstance(n.op, ast.Add) else a - b if isinstance(n.op, ast.Sub) else a * b if isinstance(n.op, ast.Mult) else a / b
        return None
    try:
        value = walk(ast.parse(s, mode="eval"))
        return None if value is None or not math.isfinite(float(value)) else float(value)
    except (SyntaxError, TypeError, ValueError, ArithmeticError, RecursionError):
        return None


_ONE_POINT_THREE = re.compile(r"(?<![\d.,])[1-9]\d{0,2}\.\d{3}(?![\d.,])")         # 1.250 is 1250 to one reader and 1.25 to another


_ALL_IN_BRACKETS = re.compile(r"\s*\([\d.,\s]+\)\s*")                                 # (1250) is a loss in accounts and 1250 in a sum


def _limit_number(value):
    try:
        if isinstance(value, str):
            value = None if _ONE_POINT_THREE.search(value) or _ALL_IN_BRACKETS.fullmatch(value) else _safe_sum(value)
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


def _looked_up(text):
    """A figure with an amount: years, quarters, dates and words without a number are left alone."""
    s = str(text).strip()
    if re.fullmatch(r"(?:19|20)\d{2}", s):
        return False
    masked = _mask_non_amounts(s)
    return any(_extract_refs(t) for t in _readings(masked))


def _blob_nums(blob):
    """Every number of the material without its sign, each once and in order, so that one is found without a walk over all."""
    out = set()
    for t in dict.fromkeys([str(blob), _clean_scan(blob), _joined(blob), _scaled(str(blob)), *(_readings(blob))]):
        for val, mant, mult, is_pct, *_ in _extract_refs(t):
            out |= {abs(val), abs(mant), *([abs(mant) / 100] if is_pct else [])}
        out |= {float(x) for x in re.findall(r"\d+(?:\.\d+)?", _clean_scan(t))}
    out |= {float(re.sub(r"\s", "", x)) for x in re.findall(r"(?<!\d)\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?!\d)", str(blob))}       # "volume,1 230 tonnes"
    return sorted(out)


def _found_in(text, nums):
    """Same digits at the precision shown, whatever the unit, sign, thousands or percent. nums: from _blob_nums()."""
    shown = _plain_figure(text)
    if not shown:
        return True
    signed, step, is_pct = shown
    half = 0.5000001 * min(step, 1.0)
    for by in (k * h for k in (1.0, 1e3, 1e6, 1e9, 1e-3, 1e-6, 1e-9) for h in ((1.0, 100.0, 0.01) if is_pct else (1.0,))):
        i = bisect.bisect_left(nums, (abs(signed) - half) / by)
        if i < len(nums) and nums[i] <= (abs(signed) + half) / by:
            return True
    return False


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
        elif suf == ".xlsx":
            from contextlib import closing
            import openpyxl

            def rows(data_only):
                wb = openpyxl.load_workbook(p, data_only=data_only, read_only=True)
                try:
                    left = 1_500_000
                    for ws in wb.worksheets:
                        ws.reset_dimensions()                   # count the area reached by actual rows
                        width, cells = 1, 0
                        for n, row in enumerate(ws.iter_rows(), 1):
                            width = max(width, len(row))
                            cells = n * width
                            if cells > left:
                                yield None
                                return
                            yield row
                        left -= cells
                finally:
                    wb.close()

            lines, size, blanks = [], 0, bytearray()
            with closing(rows(True)) as stream:
                for row in stream:
                    if row is None:
                        return None, "large"
                    size += bool(lines) + max(0, len(row) - 1)
                    if size > _FILE_MAX:
                        return None, "large"
                    cells = []
                    for c in row:
                        blanks.append(c.value is None and c.data_type == "n")       # an empty text is a stored result
                        s = "" if c.value is None else str(c.value)
                        size += len(s)
                        if size > _FILE_MAX:
                            return None, "large"
                        cells.append(s)
                    lines.append(" ".join(cells))
            text = "\n".join(lines)
            if 1 in blanks:
                at = 0
                with closing(rows(False)) as stream:
                    for row in stream:
                        if row is None:
                            return None, "large"
                        end = at + len(row)
                        if any(was_blank and c.data_type == "f" for c, was_blank in zip(row, blanks[at:end])):
                            return text, "formulas"
                        at = end
        elif suf == ".docx":
            from docx import Document
            doc = Document(str(p))
            bits = [para.text for para in doc.paragraphs]
            bits += [c.text for t in doc.tables for row in t.rows for c in row.cells]
            text = "\n".join(bits)
        elif suf == ".pptx":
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
        self.table = False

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
        gap = GAP + max(0.0, min(GAP, (h - self._sum(each)) / max(1, len(each) - 1)))
        at = y
        for k, e in zip(self.kids, each):
            at += k.put(step, at, e, table_step) + gap
        return at - gap - y

    def sides(self):
        return ([self] if self.way == "side" else []) + [s for k in self.kids for s in k.sides()]


class Page:
    def __init__(self, deck, slide, cover=False):
        self.empty = 0.0                                     # the part of the page under the last thing on it
        self.made = []                                       # (part, box, what it was given), in the order of the script
        self.deck, self.slide, self.cover, self.body, self.parts, self.source, self.lines = deck, slide, cover, None, [], "", 1
        self.air = {}
        deck.pages.append(self)
        self.n = len(deck.pages)

    def fault(self, what):
        if (self.n, what) not in self.deck.faults:
            self.deck.faults.append((self.n, what))

    def _add(self, what, slot, shapes, high, put, most=None, flex=False):
        if slot.x < -0.01 or slot.y < -0.01 or slot.x + slot.w > W + 0.01 or slot.y + slot.h > H - 0.55:
            self.fault(f"{what} leaves the page or runs into the source line")
        put(0, slot.y, slot.h)
        self.parts.append(Part(what, slot, shapes, high, put, most, flex))

    # ----------------------------------------------------------------------------------------------- the layout
    def _slots(self):
        """None, or on a page where the script drew shapes of its own, where nothing is moved: where the parts and those shapes stand,
        by whether a chart asks. A chart gives way only to something to look at, words, a picture or a table, and not to a band of
        colour behind it. Words stop at every shape: they lose no size by it."""
        ours = {x._element for p in self.parts for x in p.shapes}
        own = [x for x in self.slide.shapes if x._element not in ours and not x.is_placeholder and x.name != "Source"]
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
        if not self.parts:
            if not slots:
                self.fault("there is nothing under the title")
            return
        if any(p.what.startswith(("the chart", "the table", "the headline")) for p in self.parts) and not self.source:
            self.fault('the page has figures and no source: d.page("...", source="Management accounts, November 2026")')
        for i, p in enumerate(self.parts):
            for q in self.parts[i + 1:]:
                a, b = p.drawn(), q.drawn()
                if min(a.x + a.w, b.x + b.w) - max(a.x, b.x) > 0.03 and min(a.y + a.h, b.y + b.h) - max(a.y, b.y) > 0.03:
                    self.fault(f"{p.what} and {q.what} overlap: give each a box of its own, from .cols() or .rows()")
        if slots:
            for p in self.parts:
                p.stay(step, slots[p.flex])
                if p.high(step) > p.slot.h + 0.04:
                    self.fault(f"{p.what} is too long for its box: shorten it or give it more room")
            return
        for p in self.parts:
            if p.what.startswith("the panel ") and any(q.slot.y < p.slot.y - 0.05 and q.slot.x < p.slot.x + p.slot.w - 0.05
                                                       and p.slot.x < q.slot.x + q.slot.w - 0.05 for q in self.parts):
                self.fault(f"{p.what} stands under the rest of the page as a summary: say it in the title and leave the panel out, "
                           "or give it a column of its own, with l, r = p.body.cols(3, 2)")
        tree = Tree(self.parts)
        over = tree.high(step) - room.h
        if over > 0.04:
            longest = max(self.parts, key=lambda p: 0 if p.flex else p.high(step))
            self.fault(f"the page holds {over:.1f} inches more than fits: shorten {longest.what} by about {math.ceil(over / (MIN * 1.2 / 72))} lines, "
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
                short += [(k, e / max(ends)) for k, e in zip(side.kids, ends) if max(ends) > 2.6 and e < 0.3 * max(ends)]          # three short points beside a chart are a good page
            if not short:
                break
        self.empty = 1 - used / room.h
        whole = {"timeline", "compare"} & {k for k, _, _ in self.made}                 # three dates or one choice can be all there is to show
        if not whole and used < (0.5 if W > H else 0.72) * room.h:
            self.fault("the lower part of the page is empty: add the chart or table that proves the title, or join this page with another; more words are no cure")
        for k, part in short:
            self.fault(f"{k.parts[0].what} fills only {part:.0%} of the height beside it: say what caused the figures and what follows, "
                       "or give the chart the whole width")

    # ---------------------------------------------------------------------------------------------------- words
    def _text(self, box, paras, size, color=INK, bold=False, bullet=False, align=None, anchor=MSO_ANCHOR.TOP, name="Text", space=8):
        if not isinstance(box, Box):
            raise TypeError("the first thing to give is the box to draw in: p.body, or one from p.body.cols(3, 2) or p.body.rows(1, 2)")
        sh = self.slide.shapes.add_textbox(Inches(box.x), Inches(box.y), Inches(box.w), Inches(box.h))
        sh.name = name
        tf = sh.text_frame
        tf.word_wrap, tf.vertical_anchor = True, anchor
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        for i, p in enumerate(paras):
            par = tf.paragraphs[0] if not i else tf.add_paragraph()
            _fill(par, p, size, color, bold)
            par.space_after = Pt(space if i < len(paras) - 1 else 0)
            self._side(par, align)
            if bullet:
                pr = par._p.get_or_add_pPr()
                pr.set("marL", str(Inches(_indent())))                  # the side the line starts from, right to left too
                pr.set("indent", str(-Inches(_indent())))
                etree.SubElement(pr, qn("a:buFont")).set("typeface", "Arial")
                etree.SubElement(pr, qn("a:buChar")).set("char", "•")
        return sh

    def _side(self, par, align=None):
        par.alignment = align or (PP_ALIGN.RIGHT if self.deck.rtl else PP_ALIGN.LEFT)
        if self.deck.rtl:
            par._p.get_or_add_pPr().set("rtl", "1")

    def _head(self, box, text, name="Heading"):
        """The heading of a part: one look for words, charts and tables, a step smaller where the page is full. Returns its
        shapes, top(step): the height it takes with the gap under it, and set_at(step, y): sizes it and puts it there."""
        if not text:
            return [], lambda step: 0.0, lambda step, y: None
        sizes = [HEAD, HEAD_LOW, HEAD_LOW]
        tall = [_lines(text, s, box.w, True) * s * 1.2 / 72 for s in sizes]
        shape = self._text(Box(box.x, box.y, box.w, tall[0], box.rtl), [str(text)], HEAD, MAIN, True, name=name)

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

    def callout(self, box, *paras, head=""):
        """Words on a tinted panel, as high as they need, beside a chart or table and never under the rest of a page: one
        condition or term, once in a deck. No summary and no decision, which the title says."""
        head, paras = self._said(head), self._said(paras)
        self.made.append(("callout", box, {"head": head, "words": _flat(paras)}))
        self._panels(box, [box], [(head, _flat(paras))], f"the panel {_plain(head or _flat(paras)[0])[:40]!r}")

    def steps(self, box, *items):
        """Dated steps, options or parts side by side on panels: ("By 15 December", "Freight", "Rebook the two invoices")."""
        self.made.append(("steps", box, {"items": [[str(x) for x in it] for it in items]}))
        self._panels(box, box.cols(*[1] * len(items), gap=0.6 * GAP) if len(items) > 1 else [box],
                     [(str(it[0]), [str(x) for x in it[1:]]) for it in items], f"the panels {str(items[0][0])[:40]!r}")

    def compare(self, box, options, rows, title="", pick=None):
        """Options set side by side, for a decision: two to four option names, and rows of (criterion, answer, ...).
        pick: the recommended option, by name or number (0 is the first), brought out with a tinted column and bold header."""
        opts = [str(o) for o in options]
        if not 2 <= len(opts) <= 4:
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
        self.table(box, [["", *map(_Name, opts)], *rows], title=title)
        if not any(_AMOUNT.search(str(c)) for r in rows for c in r[1:]):
            self.parts[-1].what = self.parts[-1].what.replace("the table", "the comparison", 1)      # words need no source
        self.made[-1] = ("compare", box, {"options": opts, "rows": [["" if c is None else str(c) for c in r] for r in rows], "title": title, "pick": picked})
        t = self.parts[-1].shapes[-1].table
        for j, name in enumerate(opts):
            c = j + 1
            hue = self.deck._hue(name)
            color = hue if hue is not None else MAIN if j == picked else INK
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
        """Dated points on one horizontal line: ("June 2027", "Lease ends", "Notice by March"). Add "key" at the end to bring one out in MARK."""
        if not isinstance(box, Box):
            raise TypeError("the first thing to give is the box to draw in: p.body, or one from p.body.cols(3, 2) or p.body.rows(1, 2)")
        if not items:
            raise ValueError('timeline needs dated points, such as p.timeline(box, ("June 2027", "Lease ends", "Notice by March"), ...)')
        self.made.append(("timeline", box, {"items": [[str(x) for x in it] for it in items]}))
        if len(items) > 7:
            self.fault("a timeline holds at most seven points: group the smaller milestones or split them across two slides")
        parsed = []
        for it in items:
            raw = [str(x) for x in it]
            key = len(raw) >= 3 and raw[-1].strip().lower() == "key"
            core = raw[:-1] if key else raw
            parsed.append((core[0] if core else "", core[1] if len(core) > 1 else "", [w for w in core[2:] if w], key))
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
            dot = self._plain_shape(MSO_SHAPE.OVAL, Box(cx - d / 2, box.y, d, d, box.rtl), MARK if key else MAIN, "Timeline marker")
            date_sh = self._text(Box(b.x, box.y, col_w, 0.3, b.rtl), [date], sizes[0], MARK if key else MAIN, True,
                                 align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.BOTTOM, name="Timeline date")
            paras = ([head] if head else []) + words
            below = self._text(Box(b.x, box.y, col_w, 0.4, b.rtl), paras, sizes[0], INK, False,
                               align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.TOP, name="Timeline text", space=4) if paras else None
            if below is not None and head:
                for run in below.text_frame.paragraphs[0].runs:
                    run.font.bold = True
                    run.font.color.theme_color = MARK if key else INK
            drawn.append((dot, d, date_sh, below, date, head, words))

        def _below_h(head, words, s):
            if not head and not words:
                return 0.0
            hh = _lines(head, s, col_w, True) * s * 1.2 / 72 if head else 0.0
            wh = _tall(words, s, col_w, 4) if words else 0.0
            return hh + (4 / 72 if head and words else 0.0) + wh

        def _date_h(s):
            return max((_lines(d, s, col_w, True) for d, _, _, _ in parsed), default=1) * s * 1.2 / 72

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
            heads, top, head_at = self._head(inner, head)
            drawn.append((sh, heads, top, head_at, self._text(inner, paras, BODY, space=5) if paras else None, paras, inner.w))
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
        """Two to four headline figures side by side, or one under the other in a narrow box: ("9.1 million", "EBITDA in November", "budget 10.5")."""
        items = self._said(items)
        self.made.append(("numbers", box, {"items": [[str(x) for x in it] for it in items]}))
        parts = [1] * len(items)
        under = len(items) > 1 and box.cols(*parts)[0].w < 1.3
        boxes = [box] * len(items) if under or len(items) == 1 else box.cols(*parts)
        size = next((s for s in range(FIGURE, MID, -1) if all(_wide(str(it[0]), s, True) <= b.w for b, it in zip(boxes, items))), MID)
        if size == MID:
            self.fault("a headline figure is too long for its place: only the number and its unit, the rest goes under it")
        first, rows = size * 1.2 / 72 + 0.03, []
        for b, it in zip(boxes, items):
            big, *more = [str(x) for x in it]
            shape = self._text(Box(b.x, b.y, b.w, first, b.rtl), [big], size, MAIN, True, name="Figure")
            label = self._text(Box(b.x, b.y + first, b.w, 0.3, b.rtl), more, MIN, name="Figure label", space=1) if more else None
            rows.append((shape, label, first + (_tall(more, MIN, b.w, 1) if more else 0)))

        def high(step):
            return sum(r[2] for r in rows) + 0.2 * (len(rows) - 1) if under else max(r[2] for r in rows)

        def put(step, y, h):
            at = y
            for big, label, e in rows:
                _down([big], at)
                _down([label] if label is not None else [], at + first, e - first)
                at += e + 0.2 if under else 0
            return high(step)
        self._add("the headline figures", box, [s for r in rows for s in r[:2] if s is not None], high, put)

    # --------------------------------------------------------------------------------------------------- tables
    def table(self, box, rows, widths=None, total=False, mark=(), size=None, title=""):
        """rows[0] is the header. Columns of figures are set right by themselves. title: what it shows and its unit, when the
        header's first cell does not say it. total=True: the last row is the total. mark: numbers of the rows (header 0) to
        bring out, or their first words. widths: shares, such as [3, 1, 1]."""
        title, rows = self._said(title), [self._said(list(r)) for r in rows]
        self.made.append(("table", box, {"title": title, "rows": rows}))
        rows = [[("" if c is None else c if isinstance(c, _Name) else WORDS.get(str(c).strip(), str(c))) for c in r] for r in rows]
        nc = max(map(len, rows))
        rows = [r + [""] * (nc - len(r)) for r in rows]
        mark = [mark] if isinstance(mark, (int, str)) else list(mark or ())
        mark = [next((i for i, r in enumerate(rows) if r[0] == m), None) if isinstance(m, str) else m for m in mark]
        figs = [c > 0 and _figures([r[c] for r in rows[1:]]) for c in range(nc)]             # the first column names the rows, also when it holds prices or years
        rows = rows[:1] + [[re.sub(r"^(\*\*)?-(?=[\d€$£])", lambda m: (m[1] or "") + "\u2212", v) if figs[c] else v for c, v in enumerate(r)] for r in rows[1:]]
        strong = {0, *mark, *([len(rows) - 1] if total else [])}
        gap = [0.0 if not c else GAP if figs[c - 1] and not figs[c] else 0.5 * GAP for c in range(nc)]     # words after a column of figures
        given = widths

        def shares(size):
            if given:
                return [box.w * w / sum(given) for w in given]
            widths = [max(0.5, min(4.5, max(_wide(_plain(r[c]), size, i in strong) for i, r in enumerate(rows)) + 0.08)) + gap[c] for c in range(nc)]
            widest = max((w for w, f in zip(widths, figs) if f), default=0)
            if widest < 0.5 * sum(widths):
                widths = [max(w, 0.8 * widest) if f else w for w, f in zip(widths, figs)]       # figures stand in even columns
            while sum(widths) > box.w and max(widths) > 1.2:                         # the longest words wrap, dates and names do not
                widths[widths.index(max(widths))] -= 0.05
            return [box.w * w / sum(widths) for w in widths]
        heads, top, head_at = self._head(box, title)
        sizes = [TABLE, TABLE_MID, TABLE_MIN]
        cols = [shares(s) for s in (TABLE, TABLE_MID, TABLE_MID)]                   # columns fit the size the words have

        def heights(step):
            s, cw = sizes[step], cols[step]
            return [max(_lines(r[c], s, cw[c] - gap[c], i in strong) for c in range(nc)) * s * 1.2 / 72 + s * (0.011 if i else 0.005) for i, r in enumerate(rows)]
        gf = self.slide.shapes.add_table(len(rows), nc, Inches(box.x), Inches(box.y + top(0)), Inches(box.w), Inches(sum(heights(0))))
        gf.name, t = "Table", gf.table
        pr = t._tbl.tblPr
        pr.set("firstRow", "1")
        pr.set("bandRow", "0")
        if self.deck.rtl:
            pr.set("rtl", "1")
        pr.find(qn("a:tableStyleId")).text = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"
        for c in range(nc):
            t.columns[c].width = Inches(cols[0][c])
        for i, r in enumerate(rows):
            last = total and i == len(rows) - 1
            for c, val in enumerate(r):
                cell = t.cell(i, c)
                cell.margin_left, cell.margin_right = Inches(0 if self.deck.rtl else gap[c]), Inches(gap[c] if self.deck.rtl else 0)
                cell.margin_top = cell.margin_bottom = Inches(0.03)
                cell.vertical_anchor = MSO_ANCHOR.BOTTOM if not i else MSO_ANCHOR.MIDDLE
                par = cell.text_frame.paragraphs[0]
                _fill(par, val, sizes[0], MAIN if i in mark else INK, i in strong)
                self._side(par, PP_ALIGN.RIGHT if figs[c] else None)
                _rule(cell, "a:lnB", 12700 if not i else 6350, "tx1" if not i else "accent3") if not last else None
                _rule(cell, "a:lnT", 12700, "tx1") if last else None

        def high(step, table_step=None):
            return top(step) + sum(heights(step if table_step is None else table_step))

        def put(step, y, h, table_step=None):
            table_step = step if table_step is None else table_step
            hs = heights(table_step)
            more = max(1.0, min(TALL, (h - top(step) - hs[0]) / max(0.1, sum(hs[1:]))))
            hs = [x * (more if i else 1) for i, x in enumerate(hs)]
            for c in range(nc):
                t.columns[c].width = Inches(cols[table_step][c])
            for i, x in enumerate(hs):
                t.rows[i].height = Inches(x)
                for c in range(nc):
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
            hs = heights(step if table_step is None else table_step)
            return top(step) + TALL * sum(hs) - (TALL - 1) * hs[0]
        self._add("the table" + f" {(title or rows[0][0])[:40]!r}" * bool(title or rows[0][0]), box, [*heads, gf], high, put, most)
        self.parts[-1].table = True

    # --------------------------------------------------------------------------------------------------- charts
    def bars(self, box, names, series, title="", fmt="", highlight=None, stacked=False, across=False):
        """Columns, or bars lying down with across=True. series: {"Budget": [..], "Actual": [..]}; the last one is the one that
        speaks, the others are grey. A series that never changes is a limit (a covenant, a minimum) and is drawn as a dashed line.
        highlight: the names or numbers of the bars to bring out when there is one series."""
        title, names = self._said(title), self._said(list(names))
        series = self._plotted("bars", names, series, title, fmt)
        self.made.append(("bars", box, {"title": title, "names": list(names), "series": dict(series), "highlight": highlight}))
        T, fmt = XL_CHART_TYPE, fmt or _fits_all(series)
        say = fmt.format if "{" in fmt else lambda v: _say(fmt, v)
        kind = (T.BAR_STACKED if stacked else T.BAR_CLUSTERED) if across else (T.COLUMN_STACKED if stacked else T.COLUMN_CLUSTERED)
        limits = [] if across else _limits(series)
        series = {**{n: v for n, v in series.items() if n not in limits}, **{_limit(n, fmt, series[n][0]): series[n] for n in limits}}
        k = len(series) - len(limits)
        heights = [sum(v or 0 for v in c) for c in zip(*list(series.values())[:k])]
        over = stacked and not across and k > 1 and len({round(h, 6) for h in heights}) > 1 and all((v or 0) >= 0 for vs in series.values() for v in vs)
        if over:                                         # the height of the whole stack, as a figure over it
            series["Total"] = heights
        ch = self._chart(box, kind, names, series, title, fmt)
        plot = ch.plots[0]
        if limits or over:
            _as_lines(ch, len(limits) + over, fmt if over else "")
        _from_zero(ch, series)
        plot.gap_width, plot.overlap = (45 if k == 1 or stacked else 60), (100 if stacked else -5)
        peak = max((abs(v) for vs in list(series.values())[:k] for v in vs if v is not None), default=0)
        if k > 1 and not stacked and not across and any(
                _wide(say(vs[i]), LABEL) + _wide(say(ws[i]), LABEL) > 2.2 * box.w / (len(names) * (k + 0.6)) and abs(vs[i] - ws[i]) < 0.08 * peak
                for vs, ws in zip(list(series.values())[:k], list(series.values())[1:k]) for i in range(len(names)) if None not in (vs[i], ws[i])):
            self.fault("figures over the columns run into each other: give the chart a wider box, fewer groups, or lay it down with across=True")
        ch.value_axis.visible = False
        if across or self.deck.rtl and not all(TIME.search(str(n)) for n in names):       # read from the right; time keeps its way
            ch.category_axis.reverse_order = True
        pick = [highlight] if isinstance(highlight, (str, int)) else list(highlight or [])
        pick = {names.index(p) if p in names else p for p in pick}
        order = [MAIN] if k == 1 else ([MAIN, MUTED, DARK, MARK, TC.ACCENT_6, GOOD][:k] if stacked else ([MUTED, TC.ACCENT_6, DARK][:k - 1] + [MAIN]))
        for i, s in enumerate(plot.series):
            _solid(s.format.fill, order[i % len(order)])
            s.invert_if_negative = False
            hue = self.deck._hue(s.name) if k > 1 else None
            if hue is not None:                          # a series that is an option keeps that colour in the whole deck
                _solid(s.format.fill, hue)
            if k == 1 and pick:
                _solid(s.format.fill, MUTED)
                for j in pick:
                    _solid(s.points[j].format.fill, MAIN)
            if k == 1:
                own = {j: hue for j, hue in enumerate(map(self.deck._hue, names)) if hue is not None}
                if own and not pick:                     # a bar that is no option must not look like one
                    _solid(s.format.fill, MUTED)
                for j, hue in own.items():               # wins over highlight: the option keeps its colour
                    _solid(s.points[j].format.fill, hue)
            _labels(s, fmt, XL_LABEL_POSITION.CENTER if stacked else XL_LABEL_POSITION.OUTSIDE_END,
                    PAPER if stacked and order[i % len(order)] not in (MUTED,) else INK)
            least = 0.24 * max(map(abs, heights), default=0) / max(0.5, box.h - 1.3) if stacked and not across else 0
            for j, v in enumerate(s.values):
                if v is not None and abs(v) < least:         # too thin to hold its figure: the table or the text has it
                    _no_label(s, j)
        return ch

    def line(self, box, names, series, title="", fmt="", low=None):
        """Lines over time; the last series is the one that speaks and the last point of each is labelled. A series that never
        changes is a limit, drawn dashed. low: where the axis starts, when it should not be worked out from the figures."""
        title, names = self._said(title), self._said(list(names))
        series = self._plotted("line", names, series, title, fmt)
        self.made.append(("line", box, {"title": title, "names": list(names), "series": dict(series)}))
        limits, fmt = _limits(series), fmt or _fits_all(series)
        series = {**{_limit(n, fmt, series[n][0]): series[n] for n in limits}, **{n: v for n, v in series.items() if n not in limits}}
        ch = self._chart(box, XL_CHART_TYPE.LINE, names, series, title, fmt)
        va = ch.value_axis
        va.has_major_gridlines = True
        va.major_gridlines.format.line.color.theme_color = TINT
        va.format.line.fill.background()
        va.tick_labels.number_format, va.tick_labels.number_format_is_linked = _minus(fmt), False
        flat = [v for vs in series.values() for v in vs if v is not None]
        if flat:
            va.minimum_scale, va.maximum_scale, va.major_unit = _axis(min(flat), max(flat), fmt, low)
            if all(float(f"{x * (100 if '%' in fmt else 1):.6g}").is_integer() for x in (va.minimum_scale, va.major_unit)):
                va.tick_labels.number_format = _minus(re.sub(r"0\.0+", "0", fmt))          # 8x beside the line, not 8.0x
            va.crosses = XL_AXIS_CROSSES.MINIMUM if va.minimum_scale > 0 else va.crosses
        k = len(series) - len(limits)
        order = [MARK] * len(limits) + [MUTED, TC.ACCENT_6, DARK, GOOD][:k - 1] + [MAIN]
        ends = sorted((next((v for v in reversed(vs) if v is not None), 0), n) for n, vs in list(series.items())[len(limits):])
        near = {n for (a, m), (b, o) in zip(ends, ends[1:]) if b - a < 0.12 * (va.maximum_scale - va.minimum_scale) for n in (m, o)} if flat else set()
        for i, s in enumerate(ch.plots[0].series):
            s.smooth = False
            s.format.line.width = Pt(2.75)
            s.format.line.color.theme_color = order[i % len(order)]
            if i < len(limits):
                _dashed(s)
                continue
            hue = self.deck._hue(s.name)
            if hue is not None:
                s.format.line.color.theme_color = hue
            vals = [v for v in s.values]
            last = max((j for j, v in enumerate(vals) if v is not None), default=0)
            lab = s.points[last].data_label
            falls = last and vals[last] < next((v for v in reversed(vals[:last]) if v is not None), vals[last])
            under = s.name == ends[0][1] if s.name in near else falls                          # clear of the line and of the other label
            gap = [(vs[0] - vals[last]) * (-1 if under else 1) for vs in list(series.values())[:len(limits)]]
            beside = any(0 <= g < 0.12 * (va.maximum_scale - va.minimum_scale) for g in gap) if flat else False  # a limit runs where it would stand
            lab.position = XL_LABEL_POSITION.RIGHT if beside else XL_LABEL_POSITION.BELOW if under else XL_LABEL_POSITION.RIGHT if s.name in near and s.name != ends[-1][1] else XL_LABEL_POSITION.ABOVE
            lab.has_text_frame = False
            dl = lab._get_or_add_dLbl()
            dl.find(qn("c:showVal")).set("val", "1")
            lab.font.size, lab.font.bold = Pt(LABEL), True
            num = etree.Element(qn("c:numFmt"))
            num.set("formatCode", _minus(fmt))
            num.set("sourceLinked", "0")
            dl.insert(1 + (dl.find(qn("c:layout")) is not None), num)
        return ch

    def bridge(self, box, steps, title="", fmt=""):
        """From one total to another: [("Budget", 10.5), ("Price", -1.6), ("Cost", 0.8), ("Actual", 9.7)]. The first and the last
        are totals, what is between them changes; a subtotal is ("Gross profit", 8.2, "total"). A rise is green and a fall
        red; where that is the wrong way round (a cost, a gap) say so: ("Not covered", 106, "bad"). It has to add up."""
        title, steps = self._said(title), [self._said(tuple(st)) for st in steps]
        plotted = self._plotted("bridge", [st[0] for st in steps], {"": [st[1] for st in steps]}, title, fmt)[""]
        steps = [(st[0], v, *st[2:]) for st, v in zip(steps, plotted)]
        self.made.append(("bridge", box, {"title": title, "steps": [tuple(st) for st in steps]}))
        typed = max(len(f"{float(st[1]):.10g}".partition(".")[2]) for st in steps)
        off = max(1.6 * 10 ** -typed if typed < 2 else 0, 0.051 * max(1, 10 ** (len(str(int(max(abs(float(st[1])) for st in steps)))) - 3)))    # figures rounded before
        fmt = fmt or "{:,.%df}" % _places(_fits_all({"": [st[1] for st in steps]}))
        say = fmt.format if "{" in fmt else lambda v: _say(fmt, v)              # "#,##0", as the other charts take it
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
            title = f"{title} ({'المحور يبدأ من' if self.deck.rtl else 'axis starts at'} {say(start)})".strip()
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
                    _solid(s.points[j].format.fill, DARK if sp[4] else GOOD if sp[5] else BAD)
            if s.name == "Label":
                for j, sp in enumerate(spans):
                    lab = s.points[j].data_label
                    lab.position = XL_LABEL_POSITION.INSIDE_BASE                # against the bar at any height of the chart; centred it touched low ones
                    par = lab.text_frame.paragraphs[0]
                    # LibreOffice writes "+18.2" as "18.2+" in an Arabic chart whatever marks it gets: there the green bar says it
                    _fill(par, ("\u200e" if self.deck.rtl else "") + ("" if sp[4] or sp[1] < 0 or self.deck.rtl else "+") + say(sp[1]).replace("-", "\u2212"), LABEL + 1, INK, True)
        self.slide.shapes[-1]._element.nvGraphicFramePr.cNvPr.set("descr", (f"{title or 'Bridge'}. " + ", ".join(
            f"{sp[0]} {'' if sp[4] or sp[1] < 0 else '+'}{say(sp[1])}" for sp in spans))[:900])
        return ch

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

    def _chart(self, box, kind, names, series, title, fmt, legend=True):
        series = series if isinstance(series, dict) else dict(series)
        bad = [n for n, v in series.items() if len(v) != len(names)]
        if bad:
            raise ValueError(f"{bad[0]!r} has {len(series[bad[0]])} values for {len(names)} names")
        heads, top, head_at = self._head(box, title, "Chart title")
        if not title:
            self.fault('nobody can tell what the chart shows: give it title="EBITDA by site, € million"')
        cd = CategoryChartData()
        cd.categories = [str(n) for n in names]
        for n, v in series.items():
            cd.add_series(str(n), [None if x is None else float(f"{x:.12g}") for x in v])     # whole, as 17.448% cut to 17.45% shows as 17.5%
        gf = self.slide.shapes.add_chart(kind, Inches(box.x), Inches(box.y + top(0)), Inches(box.w), Inches(max(1, box.h - top(0))), cd)
        gf.name, ch = "Chart", gf.chart
        gf._element.nvGraphicFramePr.cNvPr.set("descr", f"{title or 'Chart'}. " + "; ".join(     # read out to people who can't see it
            f"{s}: " + ", ".join(f"{n} {round(v, 2):g}" for n, v in zip(names, vs) if v is not None)
            for s, vs in series.items() if s not in ("Below", "Label"))[:900])
        ch.font.size = Pt(LABEL)
        ch.font.color.theme_color = INK
        ch.has_title = False
        ch.has_legend = legend and len(series) > 1
        if ch.has_legend:
            ch.legend.position, ch.legend.include_in_layout = XL_LEGEND_POSITION.TOP, False
            ch.legend.font.size = Pt(LABEL)
            key = 0.75 if kind == XL_CHART_TYPE.LINE else 0.35                 # the sign before each name, and the gap after it
            if not self.deck.rtl and sum(key + _wide(str(n), LABEL) for n in series) < box.w:
                # it starts where the heading and the page start; one of two lines is left where it falls, as only then is
                # room kept for it: it stood on the axis' top figure
                lay = ch.legend._element.find(qn("c:layout"))
                if lay is None:
                    lay = etree.Element(qn("c:layout"))
                    ch.legend._element.find(qn("c:legendPos")).addnext(lay)
                man = etree.SubElement(lay, qn("c:manualLayout"))
                for k, v in (("xMode", "edge"), ("yMode", "edge"), ("x", "0.004"), ("y", "0.012")):
                    etree.SubElement(man, qn("c:" + k)).set("val", v)
        ca = ch.category_axis
        ca.has_major_gridlines = ch.value_axis.has_major_gridlines = False
        ca.format.line.color.theme_color = MUTED
        ca.tick_label_position, ca.major_tick_mark = XL_TICK_LABEL_POSITION.LOW, XL_TICK_MARK.NONE
        least, most = (1.7, max(3.5, 0.8 * box.w)) if W > H else (1.5, max(2.6, 0.62 * box.w))
        if box.w < 2.8:
            self.fault("a chart is too narrow to read: give it a wider box")

        def put(step, y, h):
            head_at(step, y)
            _down([gf], y + top(step), max(least, h - top(step)))
            return top(step) + max(least, h - top(step))
        self._add(f"the chart {str(title)[:40]!r}", box, [*heads, gf], lambda step: top(step) + least, put, lambda step: top(step) + most, flex=True)
        return ch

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


def _indent():
    return 0.25 if W > H else 0.18


def _tall(paras, size, width, space):
    """The height of paragraphs with this space (points) between them."""
    return (sum(_lines(p, size, width) for p in paras) * size * 1.2 + space * (len(paras) - 1)) / 72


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


def _fill(par, text, size, color, bold):
    for i, bit in enumerate(re.split(r"\*\*(.+?)\*\*", _held(text))):
        if bit or not i:
            run = par.add_run()
            run.text = bit
            run.font.size, run.font.bold = Pt(size), bool(bold or i % 2)
            if isinstance(color, RGBColor):
                run.font.color.rgb = color
            else:
                run.font.color.theme_color = color


def _limits(series):
    """The series that hold one figure all along, beside others that move: a covenant, a minimum, a target."""
    flat = [n for n, v in series.items() if len(v) > 2 and None not in v and len(set(v)) == 1]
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


def _say(fmt, v):
    """One figure as the chart's number format writes it, with every place it has: 3.75x, not 3.8x."""
    v, n = v * (100 if "%" in fmt else 1), _places(fmt)
    while n < 3 and abs(round(v, n) - v) > 1e-9:
        n += 1
    before, _, after = re.sub(r"[\"\\\\]", "", fmt.split(";")[0]).partition("0" if "#" not in fmt else "#")
    return before + f"{v:{',' if ',' in fmt else ''}.{n}f}".replace("-", "\u2212") + re.sub(r"^[#0,.]*", "", after)


def _limit(name, fmt, v):
    """The name of a limit with its figure, unless the name says it: "Hurdle 20%" and not "Hurdle 20% 20.0"."""
    own = [float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", str(name))]
    return str(name) if any(abs(x - y) < 1e-6 for x in own for y in (v, v * 100)) else f"{name} {_say(fmt, v)}"


def _axis(lo, hi, fmt, low=None):
    """(where the axis starts, where it ends, its step): about four steps, each a figure the format can write. It starts at
    zero unless every figure lies far from it, when the lines would be one flat band at the top."""
    start = low if low is not None else 0 if 0 <= lo < 0.5 * hi else lo - 0.3 * (hi - lo) if lo != hi else lo * (0.8 if lo > 0 else 1.2)
    least = 10.0 ** -(_places(fmt) + (2 if "%" in fmt else 0))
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
    s.format.line.color.theme_color = MARK


def _no_label(s, j):
    dl = s.points[j].data_label._get_or_add_dLbl()
    for old in list(dl)[1:]:
        dl.remove(old)
    etree.SubElement(dl, qn("c:delete")).set("val", "1")


def _as_lines(ch, n, total=""):
    """The last n series of a column chart become lines on the same axes. total: the last one is only figures, in this format."""
    bars = ch._chartSpace.find(".//" + qn("c:barChart"))
    new = OxmlElement("c:lineChart")
    etree.SubElement(new, qn("c:grouping")).set("val", "standard")
    etree.SubElement(new, qn("c:varyColors")).set("val", "0")
    for ser in bars.findall(qn("c:ser"))[-n:]:
        for old in ser.findall(qn("c:invertIfNegative")):
            ser.remove(old)
        mark = OxmlElement("c:marker")
        etree.SubElement(mark, qn("c:symbol")).set("val", "none")
        ser.insert([etree.QName(x).localname for x in ser].index("tx") + 1, mark)
        new.append(ser)
    etree.SubElement(new, qn("c:marker")).set("val", "1")
    for ax in bars.findall(qn("c:axId")):
        new.append(copy.deepcopy(ax))
    bars.addnext(new)
    line = next(x for x in ch.plots if x._element.tag == qn("c:lineChart"))
    for s in line.series:
        _dashed(s)
    if total:
        s.format.line.fill.background()
        _labels(s, total, XL_LABEL_POSITION.ABOVE, INK)
        s.data_labels.font.bold = True
        gone = etree.Element(qn("c:legendEntry"))
        etree.SubElement(gone, qn("c:idx")).set("val", s._element.find(qn("c:idx")).get("val"))
        etree.SubElement(gone, qn("c:delete")).set("val", "1")
        ch._chartSpace.find(".//" + qn("c:legendPos")).addnext(gone)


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


def _figures(cells):
    """A column of figures: most cells that hold something start or end as one."""
    full = [_plain(c).strip() for c in cells if _plain(c).strip() not in ("", "-", "–", "n/a")]
    return bool(full) and sum(bool(re.fullmatch(r"[^\w]{0,3}(?:[A-Z]{2,3}\s?)?[\d.,\s'\u202f]*\d[\d.,]*\s?[^\w\s]{0,2}\s?(?:x|m|mn|bn|k|pp|bps|%|pts)?\)?(?:, .*\d.*)?", c))
                              for c in full) >= 0.7 * len(full)


def _rule(cell, tag, width, color):
    pr = cell._tc.get_or_add_tcPr()
    ln = etree.Element(qn(tag))
    ln.set("w", str(width))
    etree.SubElement(etree.SubElement(ln, qn("a:solidFill")), qn("a:schemeClr")).set("val", color)
    order = ["lnL", "lnR", "lnT", "lnB"]
    at = sum(1 for el in pr if etree.QName(el).localname in order and order.index(etree.QName(el).localname) < order.index(tag[2:]))
    pr.insert(at, ln)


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
    if sh.name == "Source":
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
                t = re.sub(r"\s*\((?:axis starts at|المحور يبدأ من)\s+[^)]+\)", "", t)
            if sh.name == "Figure" and i + 1 < len(shapes) and shapes[i + 1].name == "Figure label" and shapes[i + 1].has_text_frame:
                t = f"{t} {shapes[i + 1].text_frame.text or ''}"
                i += 1
            if t.strip():
                out.append(t)
        i += 1
    return out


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
            t_rows = [[c.text for c in r.cells] for r in sh.table.rows]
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
    """A bars chart of one or two bars, or whose every value already stands in a table or the headline figures."""
    charts = [given for kind, _, given in page.made if kind == "bars"]
    if not charts:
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
        if len(series) == 1 and len(names) <= 2:
            return True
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
    title = page.slide.shapes.title.text_frame.text if page.slide.shapes.title else ""
    if not (_ALONE.search(title) and _LOSES.search(title)):
        return []
    for kind, _, given in page.made:
        pairs = []
        if kind == "bars":
            for name, vals in (given.get("series") or {}).items():
                if _RESULT.search(f"{given.get('title') or ''} {name}") and _same_year(title, name):
                    pairs.append([(str(n), v is not None and v < 0) for n, v in zip(given["names"], vals)])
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


def _told(page, *kinds):
    """The words of these parts of a page, piece by piece, as the script gave them."""
    out = []
    for kind, _, given in page.made:
        if kind in kinds:
            out += [given["head"] or "", *given["words"]] if "words" in given else [x for it in given.get("items") or [] for x in it]
    return [str(t) for t in out if t]


def _page_words(page):
    return sum(len(_plain(t).split()) for t in _told(page, "text", "bullets", "callout", "steps", "timeline"))


def _figure_told_thrice(page):
    """The first figure that the words of the page tell three times. Years, dates and counts below 10 stay out."""
    following = re.compile(r"[ \t]+([^\W\d_]{2,})\b")
    bits = [page.slide.shapes.title.text_frame.text or ""] if page.slide.shapes.title else []
    bits += _told(page, "text", "bullets", "callout", "steps", "timeline")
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


_ALIKE = {k: "chart or table" for k in ("table", "compare", "bars", "line", "bridge", "picture")} | {"text": "words", "bullets": "words"}


def _page_shape(page):
    """The parts and their rough place, as a reader sees them: a table beside three points and a chart beside three points are
    one page. A lone full-width table or chart does not count."""
    if not page.made or page.body is None:
        return None
    if len(page.made) == 1 and _ALIKE.get(page.made[0][0]) == "chart or table" and page.made[0][1].w >= 0.9 * page.body.w:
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
                                        "message asks and unlike the pages beside it: a wide chart over its reasons in a row, words left and chart right, two charts side by side"))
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
    if any(says(t) or _ADVICE.search(t) for p in early for t in [sh.text_frame.text for sh in p.slide.shapes if sh.has_text_frame] + _told(p, "numbers", "text", "bullets", "callout")):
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
        bits += _told(p, "text", "bullets", "callout", "steps", "timeline")
        for kind, _, given in p.made:
            if kind in ("bars", "line", "bridge"):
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
        bits = [deck._story_title(p)] + _told(p, "text", "bullets", "callout", "numbers", "steps", "timeline")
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
