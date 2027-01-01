"""Every table of a set of files on clean sheets, and the words of a PDF page with their places.

    from engines.research import tables as T
    found = T.extract(["Annual report.pdf", "Leases.docx"])          # tables, what could not be read, questions
    T.to_excel(found, "Tables.xlsx")                                 # a Contents sheet and a sheet for each table
"""
from __future__ import annotations

import re
import statistics
import unicodedata
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from meshpool_harness import numnorm as N

_AR = re.compile("[\u0620-\u065f\u066e-\u06d3\u0750-\u077f\ufb50-\ufdff\ufe70-\ufeff]")           # letters, not digits
_EAST = re.compile("[\u0660-\u0669\u06f0-\u06f9]")


# --------------------------------------------------------------------------- what a point and a comma mean in a file's figures
_EITHER = re.compile(r"[1-9]\d{0,2}\.\d{3}")                      # 1.250: a thousand and more, or one and a quarter
_EU = re.compile(r"\d{1,3}(?:\.\d{3}){2,}(?:,\d+)?|\d{1,3}\.\d{3},\d+")
_US = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?")


def either(t: str) -> bool:
    """Whether a printed figure can be read both ways. The Arabic marks say which is meant."""
    return bool(_EITHER.fullmatch(re.sub(r"[^\d.,\u066b\u066c]", "", t.translate(N._DIGITS)).strip(".,")))


def marks(texts, cells: bool = False) -> str:
    """"eu" (1.234,5) or "us" (1,234.5), as these texts write their figures; "" when nothing tells it. cells: they are the cells of a table, where
    each number is a figure; in running text 4.2 can be a clause, so only thousands, percentages and amounts of two decimals count."""
    votes = {"eu": 0, "us": 0}
    for t in texts:
        votes["us"] += len(re.findall(r"\d[\u066b\u066c]\d", t))
        t = t.translate(N._DIGITS)
        for m in re.finditer(r"(?<![\w.,\u066b\u066c])\d(?:[\d.,]*\d)?(?![\d\u066b\u066c]|[./]\d)", t):
            x, after = m[0], t[m.end():m.end() + 2]
            if _EU.fullmatch(x):
                votes["eu"] += 1
            elif _US.fullmatch(x):
                votes["us"] += 1
            elif d := re.fullmatch(r"\d+([.,])(\d+)", x):
                sure = len(d[2]) != 3 or x[0] == "0" and d[1] == "." or len(x) > 7 and d[1] == "."
                if sure and (cells or "%" in after or len(d[2]) == 2 and re.search(r"(?:[$\u20ac\u00a3]|\b[A-Z]{3}) ?$", t[max(0, m.start() - 5):m.start()])):
                    votes["eu" if d[1] == "," else "us"] += 1
    a, b = votes["eu"], votes["us"]
    return "eu" if a > 3 * b else "us" if b > 3 * a else ""


# ------------------------------------------------------------------------------------------- the words of a PDF page
class Word:
    """One word or number of a page as it is read, with its box (points, y down from the top of the page)."""
    __slots__ = ("text", "x0", "x1", "y0", "y1")

    def __init__(self, text, x0, y0, x1, y1):
        self.text, self.x0, self.y0, self.x1, self.y1 = text, x0, y0, x1, y1

    @property
    def h(self) -> float:
        return max(1.0, self.y1 - self.y0)

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2


# a note mark raised beside a figure is written with the raised digits, so that it is never read as a digit of the figure
_UP = {ord(c): "\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079\u207d\u207e"[i] for x in ("0123456789()", "\u0660\u0661\u0662\u0663\u0664\u0665\u0666\u0667\u0668\u0669") for i, c in enumerate(x)}
_MARKS = rf"(?:[{''.join(sorted(set(_UP.values())))}][,\u060c]?\s?)+"


def _noted(t: str) -> tuple[str, str]:
    """(a printed cell without the note mark beside its figure, the mark): "450\u00b9" is ("450", "1"). 10\u00b3 is a power and stays."""
    m = re.search(rf"(?<=[\d)%\u066a])\s?({_MARKS})$", t) or re.match(rf"({_MARKS})(?=[(\d$\u20ac\u00a3-])", t)
    if not m or re.fullmatch(rf"10{_MARKS}", t):
        return t, ""
    return (t[:m.start()] + t[m.end():]).strip(), unicodedata.normalize("NFKC", m[1]).strip(" ,()")


def _raised(chars: list) -> list:
    """The letters of a page, with a small raised mark on the line of the letter it stands beside: its digits as raised digits."""
    if len({round(c[4], 1) for c in chars}) < 2:
        return chars
    size, right, left, out, runs = 6.0, {}, {}, list(chars), []
    for i, c in enumerate(chars):
        right.setdefault((int(c[1] // size), int(c[2] // size)), []).append(i)
        left.setdefault((int(c[0] // size), int(c[2] // size)), []).append(i)
    most = max(c[4] for c in chars)

    def beside(c, there: dict, own: int, its: int):
        reach = 0.3 * min(most, 2.6 * c[4])
        near = [chars[k] for x in range(int((c[own] - reach) // size), int((c[own] + reach) // size) + 1) for y in range(int(c[2] // size), int((c[2] + 2 * c[4]) // size) + 1) for k in there.get((x, y), ())]
        fit = [o for o in near if c[4] <= 0.8 * o[4] and c[4] >= 0.35 * o[4] and 0.12 * o[4] < o[2] - c[2] < 0.75 * o[4] and -0.15 * o[4] <= (c[own] - o[its]) * (1 if own == 0 else -1) <= 0.3 * o[4]]
        return min(fit, key=lambda o: abs(c[own] - o[its]), default=None)
    for i in sorted((i for i, c in enumerate(chars) if c[4] <= 0.8 * most), key=lambda i: (round(chars[i][2], 1), chars[i][0])):
        c, last = chars[i], chars[runs[-1][-1]] if runs else None
        if last and abs(last[2] - c[2]) < 0.1 * c[4] and abs(last[4] - c[4]) < 0.1 and -0.1 * c[4] <= c[0] - last[1] <= 0.25 * c[4]:
            runs[-1].append(i)
        else:
            runs.append([i])
    for run in runs:                                             # a mark is short: a small figure of its own is none
        if len(run) > 4 or sum(chars[i][3].isdigit() for i in run) > 3:
            continue
        host = beside(chars[run[0]], right, 0, 1) or (beside(chars[run[-1]], left, 1, 0) if any(chars[i][3].isdigit() for i in run) else None)
        for i in run if host else ():
            c = chars[i]
            out[i] = (*c[:2], host[2], c[3].translate(_UP), host[4], c[5])
    return out


def page_lines(page) -> list[list[Word]]:
    """The lines of a PDFium page, top to bottom, each a list of words from left to right. The order of the letters comes from where they stand: the
    readers give Arabic words, or the digits inside them, back to front, each in its own way (31 December 2026)."""
    chars = _raised(_chars(page))
    if not chars:
        return []
    tall = statistics.quantiles([c[4] for c in chars], n=4)[2] if len(chars) > 1 else chars[0][4]
    lines: list[list] = []
    for ch in sorted(chars, key=lambda c: c[2]):
        if lines and ch[2] - lines[-1][-1][2] <= 0.25 * tall and ch[2] - lines[-1][0][2] <= 0.5 * tall:
            lines[-1].append(ch)
        else:
            lines.append([ch])
    out = []
    for ln in lines:
        ln = _signs(sorted(ln))                                 # lam-alef is one shape for two letters: equal places sort alef first, and are read back
        words, end, h = [[]], ln[0][1], max(c[4] for c in ln)
        for ch in ln:
            a = words[-1][-1] if words[-1] else ch               # Arabic says by the gap where a word ends, Latin by its spaces
            by_gap = any(_AR.search(c[3]) or _EAST.search(c[3]) for c in (a, ch))
            if words[-1] and (ch[0] - end > (0.14 if by_gap else 0.3) * h or a[5] and not by_gap and ch[0] - end > 0.05 * h):
                words.append([])
            words[-1].append(ch)
            end = max(end, ch[1])
        base = statistics.median(c[2] for c in ln)
        out.append([Word(_read(w), min(c[0] for c in w), base - 0.8 * h, max(c[1] for c in w), base + 0.2 * h) for w in words])
    return out


def _chars(page) -> list[tuple]:
    """(left, right, base line, letter, height, a space follows) of the letters of the page, y down from the top. A page printed on its side is turned; the few
    letters that run another way than the rest (a stamp up the margin) are left out."""
    import ctypes
    import math

    import pypdfium2.raw as raw
    wide, high, tp, ways, last = page.get_width(), page.get_height(), page.get_textpage(), {}, None
    ox, oy, m = ctypes.c_double(), ctypes.c_double(), raw.FS_MATRIX()
    try:
        for i in range(tp.count_chars()):
            c = chr(raw.FPDFText_GetUnicode(tp.raw, i))
            if c.isspace() and last:                            # a space ends the word before it
                last[-1] = (*last[-1][:5], True)
                last = None
            if raw.FPDFText_IsGenerated(tp.raw, i) == 1 or not c.isprintable() or c.isspace() or c in "\u200e\u200f\ufffe\uffff":
                continue
            left, b, r, t = tp.get_charbox(i, loose=True)
            raw.FPDFText_GetCharOrigin(tp.raw, i, ox, oy)
            way = round(raw.FPDFText_GetCharAngle(tp.raw, i) / (math.pi / 2)) % 4
            x0, x1, base, h = {0: (left, r, high - oy.value, t - b), 1: (high - t, high - b, wide - ox.value, r - left),
                               2: (wide - r, wide - left, oy.value, t - b), 3: (b, t, ox.value, r - left)}[way]
            if raw.FPDFText_GetMatrix(tp.raw, i, m):              # the size it is printed in: the boxes of some fonts are twice as high
                h = 1.2 * raw.FPDFText_GetFontSize(tp.raw, i) * math.hypot(m.c, m.d) or h
            last = ways.setdefault(way, [])
            last += [(x0, x1, base, k, abs(h), False) for k in (c if unicodedata.category(c) == "No" else unicodedata.normalize("NFKC", c))]          # 3½ is not 31⁄2
    finally:
        tp.close()
    return _apart(max(ways.values(), key=len, default=[]))


def _apart(chars: list) -> list:
    """Latin letters drawn as one shape (ti, ff) have one place between them: each gets its share of it. Arabic ones are sorted in page_lines."""
    out, a = [], 0
    while a < len(chars):
        b = a + 1
        while b < len(chars) and chars[b][:3] == chars[a][:3] and chars[b - 1][3].isalpha() and chars[b][3].isalpha() and not _AR.search(chars[b][3] + chars[a][3]):
            b += 1
        x0, wide = chars[a][0], (chars[a][1] - chars[a][0]) / (b - a)
        out += [(x0 + k * wide, x0 + (k + 1) * wide, *c[2:]) for k, c in enumerate(chars[a:b])] if b - a > 1 else chars[a:b]
        a = b
    return out


def _read(chars: list) -> str:
    """The characters of one word, given from left to right, in the order they are read."""
    if not any(_AR.search(c[3]) or _EAST.search(c[3]) for c in chars):
        return _brackets("".join(c[3] for c in chars))
    one = rf"(?:{_EAST.pattern}|[^\W_\u0600-\u06ff\u0750-\u077f\ufb50-\ufdff\ufe70-\ufeff])"                      # digits and Latin letters run from the left
    s = re.sub(rf"{one}(?:{one}|[.,:/٬٫](?={one}))*", lambda m: m[0][::-1], "".join(c[3] for c in chars[::-1]))
    s = re.sub(rf"([٪%])((?:{_EAST.pattern}|[0-9])(?:{_EAST.pattern}|[0-9٬٫.,])*)(?![٪%])", r"\2\1", s)
    return _brackets(s)


def _brackets(s: str) -> str:
    """Brackets are mirrored where a line runs from the right: ")750(" is (750)."""
    return s.translate({40: ")", 41: "("}) if 0 <= s.find(")") < s.find("(") else s


def _phrases(words: list[str]) -> str:
    """The words of a line that runs from the right, with the brackets round several of them turned as well: ")after the discount("."""
    single = [bool(re.search(r"\([^()]*\)", w)) for w in words]
    rest = "".join(re.sub(r"[^()]", "", w) for w, done in zip(words, single) if not done)
    if rest.startswith(")") and rest.endswith("("):
        words = [w if done else w.translate({40: ")", 41: "("}) for w, done in zip(words, single)]
    return " ".join(words)


def _signs(line: list) -> list:
    """The letters of a line with their vowel signs on them, and a letter drawn twice in one place (heavy type) once."""
    out: list = []
    for c in line:
        twin = next((o for o in out[-3:] if o[3] == c[3] and min(o[1], c[1]) - max(o[0], c[0]) > 0.6 * min(o[1] - o[0], c[1] - c[0])), None)
        if not unicodedata.combining(c[3]) and twin is None:
            out.append(c)
    for m in line if out else ():
        if unicodedata.combining(m[3]):
            i = min(range(len(out)), key=lambda i: abs(out[i][0] + out[i][1] - m[0] - m[1]))
            left, right, base, letter, h, ends = out[i]
            if m[3] not in letter:
                out[i] = (min(left, max(m[0], left - 0.1 * h)), max(right, min(m[1], right + 0.1 * h)), base, letter + m[3], h, ends)
    return out or line


def in_order(words: list[Word]) -> str:
    """Words of one line, given from left to right, as the line is read: from the right when it is Arabic, with the Latin parts inside it from the left."""
    ar = sum(bool(_AR.search(w.text)) for w in words)
    if ar <= sum(bool(re.search("[A-Za-z]", w.text)) for w in words) and not (ar == 0 and any(_EAST.search(w.text) for w in words)):
        return " ".join(w.text for w in words)
    out, run = [], []
    for t in [*(w.text for w in reversed(words)), None]:
        if t is not None and re.search("[A-Za-z0-9]", t) and not _AR.search(t):
            run.append(t)
            continue
        out += run[::-1] if any(re.search("[A-Za-z]", x) for x in run) else run
        run = []
        if t is not None:
            out.append(t)
    return _phrases(out)


def page_text(page) -> str:
    return "\n".join(in_order(ln) for ln in page_lines(page))


_PAGE = re.compile(r"(?m)^(## Page (\d+))$\n")


def _ordered(body: str, new: str) -> bool:
    """Whether this text of a page is in the order it is read in, going by the same page read from the places of its letters: the same figures, the same
    words, and words that follow each other the same way."""
    a, b = (unicodedata.normalize("NFKC", x) for x in (body, new))
    figure = re.compile(rf"(?:{_EAST.pattern}|\d)(?:[-/.,:\u066b\u066c]?(?:{_EAST.pattern}|\d))*")
    if sorted(figure.findall(a)) != sorted(figure.findall(b)):
        return False
    here, there = (["".join(re.findall(r"\w", w)) for w in x.split()] for x in (a, b))
    words, pairs, ours = set(here), set(zip(here, here[1:])), [w for w in there if len(w) > 1 and _AR.search(w)]
    if sum(w in words for w in ours) < 0.9 * len(ours):
        return False
    return sum((x, y) in pairs for x, y in zip(there, there[1:]) if x != y) >= sum((y, x) in pairs for x, y in zip(there, there[1:]) if x != y)


def in_reading_order(path, text: str) -> str:
    """docread's text of a PDF, with every page of Arabic text or digits read again from where its letters stand. A page that is in order stays
    as it is, letter for letter, and one is changed only when both readings hold the same digits. A scanned page (its heading says so) stays."""
    from meshpool_harness import pdfium_lock as PL
    bits = _PAGE.split(text)
    todo = [k for k in range(1, len(bits), 3) if _AR.search(bits[k + 2]) or _EAST.search(bits[k + 2])]
    if not todo:
        return text
    with PL.document(path) as doc:
        for k in todo:
            body, sep, rest = bits[k + 2].partition("\n\n[")                          # what was read in a picture of the page comes after the text
            page = doc[int(bits[k + 1]) - 1]
            try:
                new = page_text(page)
            finally:
                page.close()
            if not _ordered(body, new) and sorted(re.findall(r"\d", new)) == sorted(re.findall(r"\d", body)) and len(re.sub(r"\W", "", new)) >= 0.9 * len(re.sub(r"\W", "", body)):
                bits[k + 2] = new + ("" if sep else "\n") + sep + rest
    return bits[0] + "".join(f"{bits[k]}\n{bits[k + 2]}" for k in range(1, len(bits), 3))


# ----------------------------------------------------------------------------------------------------------- the tables
@dataclass
class Table:
    """One table as it is printed: rows of text, the label first."""
    file: Path
    title: str
    rows: list[list[str]]                       # the heading rows first
    heads: int                                  # how many of them
    page: int | None = None
    last: int | None = None                     # the page it ends on
    place: str = ""                             # where, when the file has no pages
    unit: str = ""
    said: str = ""                              # the lines above it: title, unit, dates
    stray: list[str] = field(default_factory=list)          # figures printed in its area that belong to no column
    unsure: list[str] = field(default_factory=list)         # cells a scan did not show clearly
    edges: list[float] = field(default_factory=list)        # where its columns stand, to know it again on the next page
    notes: dict[tuple[int, int], str] = field(default_factory=dict)          # the note mark printed beside a figure, by its place in rows
    marks: str = ""                             # how the file's tables write thousands: "us", "eu", or "" when they do not show it
    merged: list[tuple[str, str, list[str]]] = field(default_factory=list)          # (row, amount, columns) of an amount that stands in one cell over several columns
    first: bool = False                         # nothing but a running head stands above it on its page
    open: bool = False                          # nothing stands below it on its page

    @property
    def head(self) -> list[str]:
        return [" ".join(x for x in col if x) for col in zip(*self.rows[:self.heads])] if self.heads else []

    @property
    def periods(self) -> list[str]:
        return list(dict.fromkeys(h for h in self.head[1:] if N.year_of(h) or re.search(r"(?i)\b(?:[qh][1-4]|fy ?\d\d)\b", h)))


@dataclass
class Found:
    tables: list[Table]
    left: list[str]                             # files and pages that were not read, and why
    asked: list[str] = field(default_factory=list)          # sums that do not add up


_LEADER = re.compile(r"(?:\.\s?){4,}|\u2026\s?\u2026|\u00b7{4,}")                        # a contents list: ".......... 24"
_SIGN = re.compile(r"[$\u20ac\u00a3\u00a5%()\u066a-]+")


class _Bit(Word):
    """Words that stand together: one cell of a line."""
    __slots__ = ("words",)

    def __init__(self, words: list[Word]):
        self.words = words
        super().__init__(in_order(words), min(w.x0 for w in words), min(w.y0 for w in words), max(w.x1 for w in words), max(w.y1 for w in words))


def _is_figure(t: str) -> bool:
    t = _noted(t)[0]
    n = N.parse(t)
    return bool(n and re.search(r"\d", t) and not (len(N.digits(t).strip()) == 4 and N.year_of(t)))


def _bits(line: list[Word]) -> list[_Bit]:
    """The cells of a line: words with a wide gap between them. A currency sign or a bracket goes with its figure."""
    out = [[line[0]]]
    for a, b in zip(line, line[1:]):
        gap = b.x0 - a.x1
        two = _is_figure(a.text) and _is_figure(b.text) and not (gap < 0.45 * a.h and re.fullmatch(r"[(-]?\d{1,3}", a.text) and re.match(r"\d{3}\b", b.text))      # 1 250 is one
        if (two or gap > 0.7 * a.h) and not (_SIGN.fullmatch(a.text) and a.text not in "-)" and gap < 4 * a.h and re.search(r"\d", b.text) and len(out[-1]) == 1):
            out.append([])
        out[-1].append(b)
    return [_Bit(w) for w in out]


def _columns(rows: list[list[_Bit]]) -> list[list[float]]:
    """[left, right] of each column, from left to right: figures first, for a long label may run on under them."""
    def spans(bits):
        got: list[list[float]] = []
        for b in sorted(bits, key=lambda b: b.x0):
            if got and b.x0 <= got[-1][1] + 1:
                got[-1][1] = max(got[-1][1], b.x1)
            else:
                got.append([b.x0, b.x1])
        return got
    figures = spans([b for r in rows for b in r if _is_figure(b.text)])
    rest = [b for r in rows if len(r) > 1 for b in r if not any(b.x0 < x1 and b.x1 > x0 for x0, x1 in figures)]
    return sorted(figures + spans(rest))


def _split(line: list[_Bit], cols: list[list[float]]) -> list[_Bit]:
    """Headings printed close to each other, each over its own column ("QoQ YoY FY 24 FY 25"), are one cell each. A heading over several columns stays
    whole: the gaps between its words are all alike."""
    out = []
    for b in line:
        under = [min((i for i, (x0, x1) in enumerate(cols) if w.x0 < x1 and w.x1 > x0), default=None) for w in b.words]
        parts = [[b.words[0]]]
        for (a, u), (w, v) in zip(zip(b.words, under), zip(b.words[1:], under[1:])):
            if u is not None and v is not None and u != v:
                parts.append([])
            parts[-1].append(w)
        inner = [y.x0 - x.x1 for p in parts for x, y in zip(p, p[1:])]
        outer = [q[0].x0 - p[-1].x1 for p, q in zip(parts, parts[1:])]
        out += [_Bit(p) for p in parts] if len(parts) > 1 and None not in under and min(outer) > max(inner, default=0) + 0.5 else [b]
    return out


def _at(b: _Bit, cols: list[list[float]]) -> int:
    """The column a cell belongs to: the one it covers most, else the nearest."""
    over = [min(b.x1, x1) - max(b.x0, x0) for x0, x1 in cols]
    return max(range(len(cols)), key=lambda i: over[i])


def _blocks(lines: list[list[_Bit]]) -> list[tuple[int, int]]:
    """(first, last + 1) of the runs of lines that stand in columns. A line of one cell stays in when rows go on under it."""
    out, start, last, body, figures = [], None, 0, False, False

    def close():
        nonlocal start, body, figures
        if start is not None and last > start:
            out.append((start, last + 1))
        start, body, figures = None, False, False
    for i, ln in enumerate(lines):
        if start is not None and ln[0].y0 - lines[i - 1][0].y0 > 3.2 * ln[0].h:
            close()
        if len(ln) < 2 or any(_LEADER.search(b.text) for b in ln):
            if start is not None and (i - last > 2 or any(_LEADER.search(b.text) or len(b.text) > 90 for b in ln)):
                close()
            continue
        has = any(_is_figure(b.text) for b in ln)
        named = [b.text for b in ln[1:]]
        if start is not None and figures and not has and all(re.search(r"[^\W\d_]", t) or N.year_of(t) for t in named) and len(set(named)) == len(named) and \
                (i - last > 1 or sum(bool(re.search(r"\d", N.digits(t))) for t in named) > 1):
            close()                                              # a new line of headings: the next table
        if start is None:
            start = i
        last, figures = i, figures or has
    close()
    return out


def _ruled(page, high: float) -> list[tuple]:
    """(height, left, right) of the lines drawn across the page."""
    import pypdfium2.raw as raw

    from meshpool_harness import pdfium_lock as PL
    out = set()
    for obj in page.get_objects(filter=[raw.FPDF_PAGEOBJ_PATH], max_depth=3):
        try:
            x0, y0, x1, y1 = PL.obj_bounds(obj)
        except Exception:                                        # noqa: BLE001 - a shape without a place rules nothing
            continue
        if x1 - x0 > 60:
            out |= {(round(high - y), round(x0), round(x1)) for y in ((y0, y1) if y1 - y0 > 3 else ((y0 + y1) / 2,))}
    return sorted(out)


def _page_tables(path: Path, page, number: int, pages: int) -> list[Table]:
    lines = [_bits(ln) for ln in page_lines(page)]
    rules = _ruled(page, page.get_height()) if lines else []
    out, floor = [], 0
    for a, b in _blocks(lines):
        for body in _side_by_side(lines[a:b]):
            t = _one(path, body, rules, number, pages)
            if t is None:
                continue
            _told(t, _above(lines, lines.index(next(ln for ln in lines if body[0][0] in ln)), floor, body))
            t.first = not t.said and all(_running(ln, pages) for ln in lines[:a])
            t.open = all(_running(ln, pages) for ln in lines[b:])
            out.append(t)
        floor = b
    return out


def _side_by_side(body: list[list[_Bit]]) -> list[list[list[_Bit]]]:
    """Two tables (or a table and a text) next to each other: their lines stand at different heights, so few lines reach over the gap between them."""
    cols = _columns(body)
    for k in sorted(range(1, len(cols)), key=lambda k: cols[k - 1][1] - cols[k][0]):
        cut = (cols[k - 1][1] + cols[k][0]) / 2
        if cols[k][0] - cols[k - 1][1] < body[0][0].h or any(b.x0 < cut < b.x1 for r in body for b in r):
            continue
        halves = [[r for r in ([b for b in ln if (b.x1 < cut) == first] for ln in body) if r] for first in (True, False)]
        told = [sum(any(_is_figure(b.text) for b in r) for r in half) for half in halves]
        both = sum(all(any(_is_figure(b.text) for b in ln if (b.x1 < cut) == first) for first in (True, False)) for ln in body)
        if min(map(len, halves)) > 1 and min(told) > 1 and both < 0.5 * min(told) or min(told) == 0 < max(told) and _prose(halves[told.index(0)]) and \
                len(halves[0]) + len(halves[1]) - len(body) < 0.5 * min(map(len, halves)):
            return [x for half in halves for x in _side_by_side(half)]
    return [body]


def _prose(lines: list[list[_Bit]]) -> bool:
    return statistics.median(len(in_order([w for b in ln for w in b.words])) for ln in lines) > 50


def _one(path: Path, body: list[list[_Bit]], rules: list, number: int, pages: int) -> Table | None:
    stray, cols = [], _columns(body)
    body = [_split(r, cols) for r in body]
    for c in range(len(cols)):                                   # one figure alone in a column without a heading belongs to none
        there = [(x, r) for r in body if len(r) > 1 for x in r if _at(x, cols) == c]
        if len(there) == 1 and _is_figure(there[0][0].text) and len(body) > 3:
            pitch = statistics.median(q[0].y0 - p[0].y0 for p, q in zip(body, body[1:]))
            if there[0][1] is body[-1] and body[-1][0].y0 - body[-2][0].y0 > 1.5 * pitch:
                body = body[:-1]                                 # the foot of the page with its number
                while len(body[-1]) == 1:
                    body = body[:-1]
            else:
                stray.append(there[0][0])
    body = [r for r in ([x for x in r if x not in stray] for r in body) if r]
    cols = _columns(body)
    rows = [r for r in body if len(r) > 1]
    if len(cols) < 2 or len(rows) < 2 or _is_contents(rows, cols, pages):
        return None
    left, right = cols[0][0], cols[-1][1]
    inside = sorted({y for y, x0, x1 in rules if body[0][0].y0 - 12 <= y <= body[-1][0].y1 + 12 and min(x1, right) - max(x0, left) > 0.8 * (right - left)})
    between = sum(any(p[0].cy < y < q[0].cy for y in inside) for p, q in zip(rows, rows[1:]))
    if not _is_table(rows, cols, len(inside) >= 3 and between >= 0.5 * (len(rows) - 1)):
        return None
    rtl = sum(bool(_AR.search(x.text)) for r in rows for x in r) * 2 > sum(bool(re.search(r"[^\W\d_]", x.text)) for r in rows for x in r)
    grid = (_merged(body, cols, inside) if len(inside) >= 3 else None) or [_cells(r, cols) for r in body]
    if rtl:
        grid = [r[::-1] for r in grid]
    return Table(path, "", grid, _heads(grid), page=number, last=number, stray=[x.text for x in stray], edges=[x for c in cols for x in c])


def _is_table(rows: list, cols: list, ruled: bool) -> bool:
    """Lines in columns are a table when most of their cells are filled, and they hold a column of figures, or are ruled, or are short words in three
    columns or more. Two columns of running text, a chart's labels or a justified paragraph are none."""
    at = [{_at(x, cols): x for x in r} for r in rows]
    long = [max(len(x.text) for x in r) for r in rows]
    prose = statistics.median(long) > 70 or any(n > 90 and not any(_is_figure(x.text) for x in r) for n, r in zip(long, rows))
    if sum(map(len, at)) < 0.5 * len(rows) * len(cols) or prose and not ruled:
        return False
    figures = max(sum(c in r and _is_figure(r[c].text) for r in at) for c in range(len(cols)))
    full = sum(len(r) == len(cols) for r in at) >= 0.8 * len(rows) and statistics.median(len(x.text) for r in rows for x in r) <= 25
    return figures >= 2 or ruled or len(cols) >= 3 and full and (len(rows) >= 3 or any(sum(_is_figure(x.text) for x in r) > 1 for r in rows))


def _cells(line: list[_Bit], cols: list) -> list[str]:
    row: list[list[_Bit]] = [[] for _ in cols]
    for b in line:
        row[_at(b, cols)].append(b)
    return [in_order([w for b in cell for w in b.words]) if cell else "" for cell in row]


def _merged(body: list, cols: list, rules: list[float]) -> list[list[str]] | None:
    """The rows between the lines drawn: words on several lines of one cell are one cell. None when a cell would then hold two figures."""
    out: dict[int, list[list[str]]] = {}
    for ln in body:
        out.setdefault(sum(y <= ln[0].cy for y in rules), []).append(_cells(ln, cols))
    rows = []
    for group in out.values():
        cells = [[x for x in col if x] for col in zip(*group)]
        if any(sum(map(_is_figure, c)) > 1 or len(c) > 1 and any(map(_is_figure, c)) for c in cells):
            return None
        rows.append([" ".join(c) for c in cells])
    return rows if len(rows) > 1 else None


def _is_contents(rows: list, cols: list, pages: int) -> bool:
    """A list of titles and page numbers: whole numbers that never fall, none beyond the last page."""
    last = [r[-1].text for r in rows] if len(cols) == 2 else []
    if len(last) < 3 or not all(re.fullmatch(r"\d{1,4}", N.digits(t)) for t in last):
        return False
    nums = [int(N.digits(t)) for t in last]
    return nums == sorted(nums) and nums[-1] <= pages and nums[-1] > nums[0]


def _running(line: list, pages: int) -> bool:
    """A page number, or a line that says it: "Page 2 of 40", "24"."""
    t = N.digits(" ".join(b.text for b in line))
    nums = re.findall(r"\d+", t)
    return len(t) < 60 and 0 < len(nums) <= 2 and all(len(n) < 5 for n in nums) and len(re.sub(r"[\d\W]", "", t)) <= 12


def _above(lines: list, a: int, floor: int, body: list) -> list[str]:
    """The lines right above a table that name it: at most three, short, and close to each other."""
    out: list[str] = []
    left, right = min(b.x0 for r in body for b in r), max(b.x1 for r in body for b in r)
    y = lines[a][0].y0
    for ln in reversed(lines[floor:a]):
        ln = [b for b in ln if b.x0 < right and b.x1 > left]
        if not ln:
            continue
        t = in_order([w for b in ln for w in b.words])
        if len(out) == 3 or y - ln[0].y0 > 3 * ln[0].h or len(t) > 110 or t.rstrip().endswith((".", ";", ",")) and len(t) > 50 or _running(ln, 0):
            break
        out.insert(0, t)
        y = ln[0].y0
    return out


def _heads(rows: list[list[str]]) -> int:
    """How many rows at the top are headings: the first when it holds no figure, and those under it that complete it (it leaves columns without a
    heading, or the next row has no name of its own, or gives the periods)."""
    first = next((i for i, r in enumerate(rows) if any(map(_is_figure, r))), len(rows))
    if not first:
        return 0
    n = 1
    while n < min(first, 4) and (not all(any(c) for c in list(zip(*rows[:n]))[1:]) and sum(map(bool, rows[n])) > 1 or not rows[n][0] or sum(bool(N.year_of(x)) for x in rows[n][1:]) > 1):
        n += 1
    return n


_CODES = "egp|sar|aed|usd|eur|gbp|kwd|qar|omr|bhd|jod|chf|jpy|cny|inr|try|aud|cad|nzd|sgd|hkd|zar|sek|nok|dkk|pln|brl|mxn"
_MONEY = re.compile(rf"\b(?:{_CODES.upper()})\b|[$\u20ac\u00a3\u00a5]|\u062c\u0646\u064a\u0647|\u0631\u064a\u0627\u0644|\u062f\u0631\u0647\u0645|\u062f\u064a\u0646\u0627\u0631")
_SCALE = r"(?i:'?000s?|millions?|thousands?|billions?|mn|bn|m|k)"
_IN_WORDS = re.compile(rf"(?i:\b(?:{_CODES})\s?{_SCALE})(?!\w)")                 # a code in small letters is one beside a scale: "egp m", and not "to try"


def _told(t: Table, above: list[str]) -> Table:
    """Title, and the unit in the words of the page: "EGP thousand"."""
    from engines.sheets import words as W
    from engines.sheets.statement_checks import detect_units
    t.said = "\n".join(above)
    for r, row in enumerate(t.rows):
        for c, x in enumerate(row):
            text, mark = _noted(x)
            if mark and (_is_figure(text) or N.year_of(text)):
                row[c], t.notes[r, c] = text, mark
    t.title = re.sub(r"\s+", " ", next((x for x in above if not x.rstrip().endswith(".")), "")).strip(" :")           # a sentence of the text is no title
    for text in [*t.head[:1], *reversed(above), *t.head[1:]]:
        said = [x for x in re.findall(r"\(([^()]*)\)", text) if len(x) <= 45 and (_MONEY.search(x) or _IN_WORDS.search(x) or re.fullmatch(rf"(?i){_CODES}", x) or detect_units(x)[1]) and
                not re.search(r"\d{2}(?!0?')", x)]
        near = re.search(rf"(?:{_MONEY.pattern})(?!\s?\d)\s?{_SCALE}?(?!\w)", text) or _IN_WORDS.search(text)
        if said or near:
            t.unit = (said or [near[0]])[0].strip()
            own, whole = W.money_unit(t.unit), W.money_unit(text)
            if own and own[1] == 1 and not detect_units(t.unit)[1] and whole and whole[1] != 1 and whole[0] in ("", own[0]):        # "in Tausend EUR", "in thousands of EUR": the scale stands before the money
                t.unit = f"{t.unit} {({1e3: 'thousand', 1e6: 'million', 1e9: 'billion'}.get(whole[1]) or f'x {whole[1]:,.0f}')}"
            return t
    for text in reversed(above):                                 # a line that is nothing but the unit: "Dollars in thousands"
        if len(text.split()) <= 5 and not re.search(r"\d", text) and (u := W.money_unit(text)) and (u[1] != 1 or detect_units(text)[1]):
            t.unit = text.strip(" :.")
            return t
    return t


def _joined(tables: list[Table]) -> list[Table]:
    """A table that goes on over the page is one: its headings repeat, or it has none and its columns stand in the same places."""
    out: list[Table] = []
    for t in tables:
        a = out[-1] if out else None
        if a and a.file == t.file and a.page and t.page == a.last + 1 and a.open and t.first and len(a.rows[0]) == len(t.rows[0]):
            again = t.heads and a.rows[:a.heads] == t.rows[:t.heads]
            level = not t.heads and all(abs(x - y) < 15 or abs(x2 - y2) < 15 for x, x2, y, y2 in zip(a.edges[::2], a.edges[1::2], t.edges[::2], t.edges[1::2]))
            if again or level:
                a.notes |= {(r - t.heads + len(a.rows), c): x for (r, c), x in t.notes.items() if r >= t.heads}
                a.rows += t.rows[t.heads:]
                a.last, a.open = t.last, t.open
                a.stray += t.stray
                continue
        out.append(t)
    return out


def _pdf(path: Path, left: list[str]) -> list[Table]:
    from meshpool_harness import pdfium_lock as PL
    from meshpool_harness import pdfpages as PP
    from meshpool_harness import scanread as SR
    out: list[Table] = []
    infos = PP.classify(path)
    scans = [i.index for i in infos if i.needs_reading]
    read = SR.read_pdf(path, pages=scans, explicit_pages=True) if scans else None
    for info in infos:
        n = info.index + 1
        if info.needs_reading:
            got = [p for p in read.all_pages() if p.index == info.index]
            if not any(p.rows or p.text for p in got):
                left.append(f"{path.name}, page {n}: a scan, and it could not be read here")
            for p in got:
                if p.rows and len(p.rows) > 1:
                    noted = any(r.note for r in p.rows)
                    name = "إيضاح" if sum(bool(_AR.search(r.label)) for r in p.rows) * 2 > len(p.rows) else "Note"
                    t = Table(path, "", [["", *[name] * noted, *p.columns], *([r.label, *[r.note] * noted, *(c.pick for c in r.cells)] for r in p.rows)], 1, page=n, last=n)
                    t.unsure = [f"{r.label or 'a row without a name'}: {c.pick or 'blank'}" for r in p.rows for c in r.cells if c.status in ("unsure", "single")]
                    _told(t, [x for x in (p.title, p.units) if x])
                    out.append(t)
            continue
        with PL.document(path) as doc:
            page = doc[info.index]
            try:
                out += _page_tables(path, page, n, len(infos))
            finally:
                page.close()
    if seen := [str(i.index + 1) for i in infos if i.has_pictures]:
        left.append(f"{path.name}: pictures on page{'s' * (len(seen) > 1)} {', '.join(seen)} were not searched for tables")
    return _joined(out)


def _word(path: Path) -> list[Table]:
    from docx import Document
    from docx.oxml.ns import qn
    d, out, above = Document(str(path)), [], []
    up = {s.style_id for s in d.styles if getattr(getattr(s, "font", None), "superscript", None)}
    for r in d.element.body.iter(qn("w:r")):                     # a raised note mark is no digit of the figure before it
        look = r.find(qn("w:rPr"))
        how, style = (look.find(qn(k)) if look is not None else None for k in ("w:vertAlign", "w:rStyle"))
        if how is not None and how.get(qn("w:val")) == "superscript" or how is None and style is not None and style.get(qn("w:val")) in up:
            for t in r.iter(qn("w:t")):
                t.text = (t.text or "").translate(_UP)
    for el in d.element.body.iter(qn("w:p"), qn("w:tbl")):
        if el.tag == qn("w:p"):
            if not any(a.tag == qn("w:tbl") for a in el.iterancestors()):
                above = [*above, _word_text(el)][-3:]
            continue
        rows = []
        for tr in _within(el, qn, "w:tr"):
            beside = [int(x.get(qn("w:val")) or 0) if (x := tr.find(f"{qn('w:trPr')}/{qn(k)}")) is not None else 0 for k in ("w:gridBefore", "w:gridAfter")]
            cells = [(" ".join(t for t in (_word_text(p) for p in _within(tc, qn, "w:p")) if t), _span(tc, qn)) for tc in _within(tr, qn, "w:tc")]
            rows.append([("", 1)] * beside[0] + cells + [("", 1)] * beside[1])
        if len(out) or rows:
            near = []
            for t in reversed(above):
                if not t or len(t) > 110 or t.endswith(".") and len(t) > 50:
                    if t or near:
                        break
                    continue
                near.insert(0, t)
            _add(out, path, rows, near[-2:], f"table {len(out) + 1}")
            above = []
    return out


def _within(el, qn, tag: str):
    """The parts of a table, those inside a form's content controls among them."""
    for c in el.iterchildren():
        if c.tag == qn(tag):
            yield c
        elif c.tag in (qn("w:sdt"), qn("w:sdtContent"), qn("w:customXml")):
            yield from _within(c, qn, tag)


def _span(tc, qn) -> int:
    s = tc.find(f"{qn('w:tcPr')}/{qn('w:gridSpan')}")
    return int(s.get(qn("w:val"))) if s is not None else 1


def _word_text(el) -> str:
    from meshpool_harness.docread import _w_text
    return re.sub(r"\s+", " ", _w_text(el)).strip()


def _slides(path: Path) -> list[Table]:
    from pptx import Presentation
    out: list[Table] = []
    for n, slide in enumerate(Presentation(str(path)).slides, start=1):
        title = slide.shapes.title.text_frame.text if slide.shapes.title is not None else ""
        for sh in slide.shapes:
            if getattr(sh, "has_table", False):
                _add(out, path, [_slide_row(r) for r in sh.table.rows], [title] if title else [], f"slide {n}")
    return out


def _slide_row(row) -> list[tuple[str, int]]:
    out, skip = [], 0
    for c in row.cells:
        for r in (r for p in c.text_frame.paragraphs for r in p.runs):
            if int((r._r.rPr.get("baseline") if r._r.rPr is not None else None) or 0) > 0:
                r.text = r.text.translate(_UP)
        if not skip:
            out.append((c.text, c.span_width if c.is_merge_origin else 1))
            skip = out[-1][1]
        skip -= 1
    return out


def _add(out: list, path: Path, rows: list[list[tuple[str, int]]], above: list[str], place: str) -> None:
    """A table of a Word file or a slide, when it is one: two rows and two columns or more with something in them. rows: (words, columns the cell covers).
    A heading stands over each of its columns; under the headings a merged cell is written once, and an amount in one is asked about."""
    rows = [r for r in rows if any(x for x, _ in r)]
    flat = [[x for x, n in r for x in [x] * n] for r in rows]
    wide, heads = max(map(len, flat), default=0), _heads(flat) if flat else 0
    grid = [[y for x, n in r for y in ([x] * n if k < heads else [x] + [""] * (n - 1))] for k, r in enumerate(rows)]
    grid = [r + [""] * (wide - len(r)) for r in grid]
    if len(grid) > 1 and sum(any(c) for c in zip(*grid)) > 1:
        t = _told(Table(path, "", grid, heads, place=place), above)
        for k, r in enumerate(rows):
            at = 0
            for x, n in r:
                if n > 1 and _is_figure(x):
                    over = [t.head[c] if t.heads and t.head[c] else f"column {c + 1}" for c in range(at, at + n)]
                    t.merged.append((grid[k][0] if at else "", x, over))
                at += n
        out.append(t)


def extract(files: list, go_on=lambda: None) -> Found:
    """Every table of these files. A page or a file that could not be read is named. go_on(): raises when the person stopped it."""
    from meshpool_harness import docread, scanread as SR
    found = Found([], [])
    for k, f in enumerate(map(Path, files), start=1):
        go_on()
        SR.say(f"reading {f.name} ({k} of {len(files)})")
        read = {".pdf": lambda p: _pdf(p, found.left), ".docx": _word, ".docm": _word, ".dotx": _word, ".pptx": _slides, ".pptm": _slides}.get(f.suffix.lower())
        if read is None:
            why = ("it is protected with a password, so it can't be read" if docread.ole_kind(f) == "encrypted" else "it is damaged and could not be read") if f.suffix.lower() in (".xlsx", ".xlsm") and not zipfile.is_zipfile(f) else "a workbook has its tables on sheets already" if f.suffix.lower() in (".xlsx", ".xlsm", ".xls", ".csv", ".ods") else \
                f"tables are read from PDF, Word and PowerPoint, not from {f.suffix or 'a file without an ending'}"
            found.left.append(f"{f.name}: {why}")
            continue
        try:
            new = read(f)
            way = marks([x for t in new for r in t.rows[t.heads:] for x in r], cells=True)
            for t in new:
                t.marks = way
            found.tables += new
        except Exception as e:                                   # noqa: BLE001 - one damaged file does not stop the others
            found.left.append(f"{f.name}: it could not be read ({e})")
    for t in found.tables:
        found.asked += [f"{t.file.name}, {_place(t)}, {x}" for x in _asks(t)]
    return found


def _place(t: Table, ar: bool = False) -> str:
    said = f"pages {t.page} to {t.last}" if t.page and t.last != t.page else f"page {t.page}" if t.page else t.place
    return re.sub(r"[a-z]+", lambda m: _arabic().get(m[0], m[0]), said) if ar else said


def _arabic() -> dict[str, str]:
    from engines.research.grid import _ARABIC
    return _ARABIC


def _styles(t: Table) -> list[str]:
    """What a point means in each column, from the whole table, else the column, else the other tables of the file. "" when nothing shows it."""
    body = t.rows[t.heads:]
    whole = marks([x for r in body for x in r], cells=True)
    return [whole or marks([r[c] for r in body], cells=True) or t.marks for c in range(len(t.rows[0]))]


def _asks(t: Table, ar: bool = False) -> list[str]:
    """What a person has to look at in this table: amounts over several columns, figures that can be read two ways, sums that do not add up."""
    said = [f"{name or ('صف بلا اسم' if ar else 'a row without a name')}: " + (f"{x} في خلية واحدة تغطي {' و'.join(over)}. هل المبلغ لها مجتمعة أم لواحد منها؟" if ar else
            f"{x} stands in one cell over {' and '.join(over)}. Is it for all of them together, or for one?") for name, x, over in t.merged]
    styles = _styles(t)
    if both := [x for r in t.rows[t.heads:] for x, s in zip(r, styles) if not s and either(x)]:
        x = re.search(r"\d+\.\d+", N.digits(both[0]))[0]
        ways = x.replace(".", ""), x.rstrip("0")
        said.append(f"قد يعني {both[0]} {ways[0]} أو {ways[1]}، ولا شيء في الملف يوضح معنى النقطة. عدد الأرقام التي بقيت كما طبعت لهذا السبب: {len(both)}" if ar else
                    f"{both[0]} can be {ways[0]} or {ways[1]}, and nothing in the file shows what the point means. Figures left as printed for this: {len(both)}")
    for c in _note_columns(t)[1]:
        held = [r[c] for r in t.rows[t.heads:] if r[c].strip()]
        said.append(f"العمود {c + 1}: قد تكون {held[0]} إلى {held[-1]} أرقام إيضاحات أو مبالغ سالبة، ولا شيء في الجدول يحسم ذلك. بقيت كما طبعت. أيهما المقصود؟" if ar else
                    f"Column {c + 1}: {held[0]} to {held[-1]} can be note numbers or negative figures, and nothing in the table settles it. They were left as printed. Which are they?")
    return said + _sums(t, ar)


_REFS = re.compile(r"\(\d{1,2}[a-z]?\)(?:[\s,;&\u060c]*\(\d{1,2}[a-z]?\))*", re.I)          # "(4)", "(4), (12a)"


def _made_of(rows: list, i: int, k: int) -> list:
    """The lines above that give this figure: two or more, to the rounding of each."""
    from engines.sheets import statement_checks as SC
    js = [j for j in SC.foot_members(rows, i, k) or () if rows[j].vals[k]] if rows[i].vals[k] else []
    return js if len(js) > 1 and abs(sum(rows[j].vals[k] for j in js) - rows[i].vals[k]) <= (len(js) + 1) / 2 else []


def _note_columns(t: Table) -> tuple[list[int], list[int]]:
    """(the columns that hold note numbers in brackets, those of which it can't be told): (4), (5), (8) beside the lines. What such a column holds
    says it: whole numbers of one or two digits, all in brackets, that never go down, under no heading of a period. The proof is a line that adds up
    in the other columns and is empty in this one: a column of losses has its total there. Without it, three numbers that rise from line to line
    with figures beside them are a question, and so are numbers in no order that leave the total empty."""
    body, style = t.rows[t.heads:], _styles(t)
    head = t.head or [""] * len(t.rows[0])
    sure, open_ = [], []
    for c in range(1, len(t.rows[0])):
        at = [i for i, r in enumerate(body) if r[c].strip()]
        said = [N.digits(body[i][c]).strip() for i in at]
        if len(at) < 2 or head[c] in t.periods or not all(_REFS.fullmatch(x) for x in said):
            continue
        nums = [int(re.search(r"\d+", x)[0]) for x in said]
        others = [k for k in range(1, len(t.rows[0])) if k != c and sum(_is_figure(r[k]) for r in body) > 1]
        if not others or 0 in nums or nums[-1] == sum(nums[:-1]):
            continue
        rising = nums == sorted(nums)
        rows, _ = _lines_of(body, others, style)
        adds = [i for i in range(len(body)) if any(_made_of(rows, i, k) for k in range(len(others)))]
        if any(i not in at for i in adds) and not any(i in at for i in adds):
            (sure if rising else open_).append(c)
        elif rising and len(nums) > 2 and len(set(nums)) == len(nums) and max(others) > c and c == 1:
            open_.append(c)
    return sure, open_


def _lines_of(body: list, cols: list, style: list) -> tuple:
    """(the lines with the figures of these columns as whole numbers, the figures as they were read)."""
    from engines.sheets import statement_checks as SC
    cell = {(i, c): n for c in cols for i, r in enumerate(body) if (n := N.parse(r[c], style[c] or "us")) and n.clean}
    deep = max((len(str(n.value).split(".")[1]) for n in cell.values() if "." in str(n.value)), default=0)
    return [SC.Row(re.sub(_MARKS, "", r[0]), [None] * len(cols), vals=[round(cell[(i, c)].value * 10 ** deep) if (i, c) in cell else None for c in cols]) for i, r in enumerate(body)], deep


def _sums(t: Table, ar: bool = False) -> list[str]:
    """A question for each printed total that is not the sum of the lines above it, when the same line adds up in another column or there is only one:
    that proves it is a sum. An average or a rate is none, so a difference of the size of the sum itself is not asked about, and neither is a figure that
    the lines below it add up with ("Profit for the year" in a statement of changes in equity)."""
    from engines.sheets import statement_checks as SC
    body, style = t.rows[t.heads:], _styles(t)
    refs = sum(_note_columns(t), [])
    cols = [c for c in range(1, len(t.rows[0])) if c not in refs and sum(_is_figure(r[c]) for r in body) > 1 and not any("%" in N.digits(r[c]).replace("\u066a", "%") or not style[c] and either(r[c]) for r in body)]
    rows, deep = _lines_of(body, cols, style)
    out = []
    for i, r in enumerate(rows):
        if SC.row_kind(r) != "total":
            continue
        have = [k for k in range(len(cols)) if r.vals[k] is not None and sum(x.vals[k] is not None for x in rows[:i]) > 1]
        by = {k: SC.foots(rows, i, k) for k in have}
        good = [k for k in have if by[k][0] and _made_of(rows, i, k)]
        for k in have:
            if by[k][0] or not good and len(have) > 1 or any(i in _made_of(rows, j, k) for j in range(i + 1, min(len(rows), i + 61))):
                continue
            members = _made_of(rows, i, good[0]) if good else [j for j in by[k][1] if SC.row_kind(rows[j]) != "total"] or by[k][1]
            total = sum(rows[j].vals[k] or 0 for j in members or ())
            if total and abs(total - r.vals[k]) < 0.4 * abs(total):
                name, add = t.head[cols[k]] if t.heads else f"{'العمود' if ar else 'column'} {cols[k] + 1}", f"{total / 10 ** deep:,.{deep}f}"
                out.append(f"{r.label}، {name}: المطبوع {body[i][cols[k]]} ومجموع السطور فوقه {add}. هل سقط سطر أم أن رقما خطأ؟" if ar else
                           f"{r.label}, {name}: {body[i][cols[k]]} is printed, and the lines above it add up to {add}. Is a line missing, or is a figure wrong?")
    return out


def as_text(found: Found) -> str:
    """What was found, for a chat: a line for each table, then what is open."""
    lines = [f"{len(found.tables)} table{'s' * (len(found.tables) != 1)}:"]
    for t in found.tables:
        lines.append("- " + ", ".join(x for x in (t.title or "a table without a title", t.file.name, _place(t), t.unit, " to ".join(dict.fromkeys(N.digits(p) for p in (t.periods[:1] + t.periods[-1:]))),
                                                  f"{len(t.rows) - t.heads} row{'s' * (len(t.rows) - t.heads != 1)}") if x))
    points = [*found.asked, *(f"{t.file.name}, {_place(t)}: {f} is printed in the table and belongs to no column" for t in found.tables for f in t.stray),
              *(f"{t.file.name}, {_place(t)}: {len(t.unsure)} figures are not clear on the scan" for t in found.tables if t.unsure), *found.left]
    return "\n".join(lines + (["", "Say these to the person:", *(f"- {x}" for x in points)] if points else []))


# --------------------------------------------------------------------------------------------------------- the workbook
def to_excel(found: Found, path: str) -> str:
    """Contents: a line for each table, with its file, page, unit, periods and a link to its sheet. Then a sheet for each table, and "Not on a sheet"
    for what did not get there."""
    from openpyxl.comments import Comment
    from openpyxl.styles import Alignment, Font
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.hyperlink import Hyperlink

    from engines.research.grid import link_to
    from engines.sheets import builder as B
    from engines.sheets.look import fit_widths
    from engines.sheets.look import is_arabic
    ar = sum(sum(map(is_arabic, x)) * 2 > len(x) for t in found.tables if (x := [c for r in t.rows for c in r if re.search(r"[^\W\d_]", c)])) * 2 > len(found.tables)

    def say(text: str) -> str:
        return _arabic().get(text, text) if ar else text
    wb = B.table_workbook("Contents")
    wb.properties.category = "meshpool document tables"
    C, link = wb.active, Font(name=B.FONT, color="0563C1", underline="single")
    side = dict(horizontal="right", readingOrder=2) if ar else {}                 # LibreOffice draws a link of two directions over itself without it
    plain, wrap = Font(name=B.FONT), Alignment(wrap_text=True, vertical="top", **side)
    B.header(C, 1, [say(x) for x in ("Table", "File", "Page", "Unit", "Periods", "Rows", "To check")])
    C.cell(1, 7).alignment = Alignment(horizontal="left", indent=1)
    B.freeze(C, "A2")

    def put(ws, r, c, v, font=plain):
        x = ws.cell(r, c, v)
        x.font = font
        if isinstance(v, str) and v.startswith("="):
            x.data_type, x.quotePrefix = "s", True                       # what a page prints is never a formula
        return x
    lost = []
    for k, t in enumerate(found.tables, start=1):
        name = re.sub(r"[\[\]:*?/\\']", " ", f"{k} {t.title or t.file.stem}")
        ws = wb.create_sheet(re.sub(r"\s+", " ", name)[:31].strip())
        put(ws, 1, 1, t.title or t.file.stem, B.TITLE_FONT)
        src = put(ws, 2, 1, ", ".join(x for x in (t.file.name, _place(t, ar), t.unit) if x), link)
        src.hyperlink, src.alignment = Hyperlink(ref=src.coordinate, target=link_to(str(t.file), path)), Alignment(**side)
        put(ws, 3, 1, say("Back to contents"), link).hyperlink = Hyperlink(ref="A3", location="Contents!A1")
        B.header(ws, 5, [_year(x) for x in t.head] if t.heads == 1 else t.rows[0] if t.heads else [f"{say('Column')} {c + 1}" for c in range(len(t.rows[0]))])
        for h in range(1, t.heads):
            B.header(ws, 5 + h, [_year(x) for x in t.rows[h]])
        top = 5 + max(1, t.heads)
        styles, refs = _styles(t), sum(_note_columns(t), [])
        for c in range(len(t.rows[0])):
            style = styles[c]
            for i, r in enumerate(t.rows[t.heads:]):
                v, fmt = _value(r[c], style) if c not in refs else (r[c], "")
                x = put(ws, top + i, c + 1, v)
                if note := t.notes.get((t.heads + i, c)):
                    x.comment = Comment(f"Printed with the note mark {note}", "meshpool")
                if fmt:
                    x.number_format = fmt
                elif c and v:
                    x.alignment = Alignment(horizontal="right") if re.search(r"\d", str(v)) and len(str(v)) < 20 else Alignment(wrap_text=True, vertical="top")
        B.freeze(ws, f"B{top}")
        for col, w in fit_widths(ws).items():
            ws.column_dimensions[col].width = w if col != "A" else max(16, min(60, max(len(r[0]) for r in t.rows) + 2))
        check = _asks(t, ar)
        check += [f"{say('Not clear on the scan')}: {'; '.join(t.unsure[:10])}"] if t.unsure else []
        check += [f"{say('Belongs to no column')}: {', '.join(t.stray)}"] if t.stray else []
        for c, v in enumerate([t.title or f"{say('Table')} {k}", t.file.name, _place(t, ar), t.unit or say("not stated"), ", ".join(map(N.digits, t.periods)), len(t.rows) - t.heads, "\n".join(check)], start=1):
            put(C, k + 1, c, v).alignment = wrap if c < 7 else Alignment(wrap_text=True, vertical="top", indent=1, **side)
        C.cell(k + 1, 1).font = C.cell(k + 1, 2).font = link
        C.cell(k + 1, 1).hyperlink = Hyperlink(ref=f"A{k + 1}", location=f"'{ws.title}'!A1")
        C.cell(k + 1, 2).hyperlink = Hyperlink(ref=f"B{k + 1}", target=link_to(str(t.file), path))
        lost += [(t.file.name, _place(t, ar), f"{say('Belongs to no column')}: {f}") for f in t.stray]
    lost += [("", "", x) for x in found.left]
    if lost:
        ws = wb.create_sheet("Not on a sheet")
        B.header(ws, 1, [say(x) for x in ("File", "Page", "What")])
        for r, line in enumerate(lost, start=2):
            for c, v in enumerate(line, start=1):
                put(ws, r, c, v).alignment = wrap
        for col, w in zip("ABC", (34, 14, 90)):
            ws.column_dimensions[col].width = w
    from engines.sheets.look import LINE_H, _lines
    for n, w in enumerate((44, 34, 16, 20, 24, 8, 60), start=1):
        C.column_dimensions[get_column_letter(n)].width = w
    for r in range(2, len(found.tables) + 2):
        C.row_dimensions[r].height = LINE_H * max(_lines(str(C.cell(r, c).value or ""), w) for c, w in enumerate((44, 34, 16, 20, 24, 8, 60), start=1))
    wb.save(path)
    return path


def _year(t: str):
    s = N.digits(t).strip()
    return int(s) if re.fullmatch(r"(?:19|20)\d\d", s) else t


def _value(t: str, style: str) -> tuple:
    """(the figure, its number format) of a printed cell, or (the text as printed, ""). Without a style 1.250 stays text."""
    if not style and either(t):
        return t, ""
    style = style or "us"
    s = N.digits(t).replace("\u066a", "%").strip()
    n = N.parse(t, style) if re.search(r"\d", s) else None
    if n is None or not n.clean or re.match(r"[(+-]?0\d", s) or len(re.sub(r"\D", "", s)) > 15 or \
            re.search(r"\d\s\d", s) and not re.search(r"(?<!\d)\d{1,3}(?:\s\d{3})+(?!\d)", s):          # 4000 1200 is an account, no figure
        return t, ""
    point = "," if style == "eu" else "."
    tail = re.search(re.escape(point) + r"(\d+)\D*$", s)
    dec = "." + "0" * len(tail[1]) if tail and isinstance(n.value, float) or tail and len(tail[1]) != 3 else ""
    if n.percent:
        return n.value / 100, f"0{dec}%"
    body = ("#,##0" if re.search(r"\d[,.\u00a0 ]\d{3}(?!\d)", s) or abs(n.value) >= 10000 and not re.fullmatch(r"\d+", s) else "0") + dec
    return n.value, f"{body};({body})" if n.negative and "(" in s else body
