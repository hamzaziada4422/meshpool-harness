"""How a table reads on the page: what its shades mean, which rows are sums, the marks and bars inside its cells, and
which way it runs in Arabic.

render._table draws the table; every decision about its look that needs the table's words or figures is here:

- shades follow the values, one hue from light to dark, always with dark figures on them, and a key under the table says
  which end is higher. A sensitivity grid runs two ways from its base: blue above it, grey below it;
- a total, a subtotal, or a line that is the sum of the lines above it (revenue, gross profit) stands under a rule in bold;
- a word that is a status carries a mark in green, amber or red, with a shape of its own, before the word;
- "bars": [column] draws each figure's bar in its cell, as part of the cell, so it moves with the table;
- a gap is a dash, explained once at the foot in the language of the slide;
- on a slide that reads right to left the columns are written from the right.
"""
from __future__ import annotations

import copy
import re

from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_THEME_COLOR as TC
from pptx.enum.text import PP_ALIGN
from pptx.oxml.ns import qn

from .common import is_rtl
from .table_check import _MEASURE_HEAD, _VALUE_HEAD, is_total_label, parse, plain

DASH = "\u2013"
GUTTER = 0.16          # inches more between a column of figures and the words after it
KEY_H, KEY_GAP = 0.24, 0.1    # the key under a shaded table, and the room above it


# ------------------------------------------------------------------------------------------------ figures and words
def num(v) -> float | None:
    p = parse(v)
    return p["v"] if p else None


def _text(r, j) -> str:
    return plain(r[j]) if j < len(r) else ""


def blank_row(r, k: int) -> bool:
    """A heading inside the table ("Assets" over its lines): a name and nothing else."""
    return k > 2 and bool(_text(r, 0)) and not any(_text(r, j) for j in range(1, k))


_TOTAL_AR = re.compile(r"^\s*(?:ال)?(?:إجمالي|اجمالي|مجموع)(?:\s+(?:ال)?(?:كلي|عام|فرعي))?\s*$")


def sum_rows(cols: list, rows: list, total_row: bool = False, italic=()) -> set[int]:
    """The rows that add up the rows above them: labelled so, declared so, or adding up in at least two columns (an
    income statement never writes "subtotal" beside "Gross profit")."""
    out = {i for i, r in enumerate(rows) if r and (is_total_label(r[0]) or _TOTAL_AR.match(plain(r[0])))}
    if total_row and rows:
        out.add(len(rows) - 1)
    start = 0                                              # the line the next sum starts from: the last sum, or the top
    for i, r in enumerate(rows):
        if i in out:
            start = i
            continue
        if i - start < 2 or i in italic:
            continue
        hit = 0
        for j in range(1, len(cols)):
            got = [parse(x[j]) if j < len(x) else None for x in rows[start:i + 1]]
            if None in got:
                if any(_text(x, j) for x in rows[start:i + 1]):
                    hit = 0
                    break
                continue
            if len({p["key"] for p in got}) > 1 or got[-1]["key"][2] in ("%", "x") or not any(p["v"] for p in got[:-1]):
                hit = 0
                break
            dec = max(p["dec"] for p in got)
            if abs(sum(p["v"] for p in got[:-1]) - got[-1]["v"]) > 0.5 * 10 ** -dec * len(got) + 1e-9:
                hit = 0
                break
            hit += 1
        if hit >= 2:
            out.add(i)
            start = i
    return out


def same_names(rows: list, marked=(), sums=()) -> list[tuple[int, int]]:
    """Runs of rows whose first cell says the same thing: (first, last). The name is written once and spans them."""
    out, i = [], 0
    while i < len(rows):
        j = i
        while j + 1 < len(rows) and _text(rows[i], 0) and _text(rows[j + 1], 0) == _text(rows[i], 0) \
                and (i in marked) == (j + 1 in marked) and not {i, j + 1} & set(sums):
            j += 1
        if j > i:
            out.append((i, j))
        i = j + 1
    return out


# ------------------------------------------------------------------------------------------------ status words
MARKS = "●▲■"
_STATUS = {                                                # its colour, its own shape for a print in black and white
    "2E7D4F": ("●", r"green|on[ -]track|on time|on schedule|complete[d]?|done|achieved|met|pass(?:ed)?|healthy|good|"
                    r"أخضر|جيد|جيدة|مكتمل|مكتملة|على المسار"),
    "E69F00": ("▲", r"amber|yellow|at[ -]risk|watch|caution|fair|partly met|partial|أصفر|متوسط|متوسطة|معرض للخطر"),
    "C0392B": ("■", r"red|off[ -]track|late|delayed|overdue|missed|not met|fail(?:ed)?|critical|poor|blocked|"
                    r"أحمر|ضعيف|ضعيفة|متأخر|متأخرة|متعثر")}
_NO_VIEW = re.compile(r"(?i)^(?:|[-–—]|n/?a|grey|gray|not started|not yet started|planned|pending|in progress|on hold|open|"
                      r"لم يبدأ|قيد التنفيذ)$")
_PAINT = re.compile(r"(?i)\b(?:colou?rs?|paint|wines?|grape|varnish|finish)\b|لون|ألوان")


def _status(v) -> tuple[str, str] | None:
    t = re.sub(rf"^[{MARKS}]\s*", "", plain(v))
    head = re.split(r"\s*[:;,(]|\s+[-–]\s+", t, maxsplit=1)[0].strip()
    return next(((c, m) for c, (m, rx) in _STATUS.items() if re.fullmatch(rx, head, re.I)), None)


def status_marks(cols: list, rows: list) -> tuple[list, dict]:
    """(the rows with a mark before each status word, {(row, column): its colour}). A column is a status only when every
    cell of it is one or has no view yet, and two of them at least speak: "Red" among wines is a wine."""
    marks: dict = {}
    for j in range(1, len(cols)):
        cells = {i: r[j] for i, r in enumerate(rows) if j < len(r)}
        got = {i: _status(v) for i, v in cells.items()}
        said = [i for i, g in got.items() if g]
        if len(said) < 2 or _PAINT.search(plain(cols[j])) or \
                any(not got[i] and not _NO_VIEW.match(plain(v)) for i, v in cells.items()):
            continue
        marks.update({(i, j): got[i] for i in said})
    if not marks:
        return rows, {}
    rows = [list(r) for r in rows]
    for (i, j), (_c, m) in marks.items():
        rows[i][j] = f"{m} " + re.sub(rf"^[{MARKS}]\s*", "", str(rows[i][j]).strip())
    return rows, {k: c for k, (c, _m) in marks.items()}


def paint_mark(cell, hexv: str) -> None:
    """The mark before a status word in its own colour; the word keeps the colour of text, which reads on any fill."""
    run = next((r for p in cell.text_frame.paragraphs for r in p.runs if r.text.strip()), None)
    if run is None or run.text[:1] not in MARKS:
        return
    new = copy.deepcopy(run._r)
    run._r.addprevious(new)
    new.find(qn("a:t")).text = run.text[:1] + " "
    run.text = run.text[1:].lstrip()
    first = next(r for r in cell.text_frame.paragraphs[0].runs)
    first.font.color.rgb = RGBColor.from_string(hexv)


# ------------------------------------------------------------------------------------------------ shades
def _lum(hexv: str) -> float:
    v = [int(hexv[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    r, g, b = (x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in v)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _tint(hexv: str, bright: float) -> str:
    import colorsys
    r, g, b = (int(hexv[i:i + 2], 16) / 255 for i in (0, 2, 4))
    h, li, s = colorsys.rgb_to_hls(r, g, b)
    li = li * (1 - bright) + bright if bright >= 0 else li * (1 + bright)
    return "".join(f"{round(x * 255):02X}" for x in colorsys.hls_to_rgb(h, li, s))


def _reads(ink: str, on: str) -> float:
    a, b = sorted((_lum(ink), _lum(on)), reverse=True)
    return (a + 0.05) / (b + 0.05)


class Shades:
    """The shades of one deck's theme: light() for more of one thing, below() for the other side of a base. The darkest
    is the darkest the deck's text still reads on (4.5 to 1), so a figure never changes colour halfway down a column."""

    def __init__(self, theme: dict):
        ink, hue, page = theme.get("dk1", "000000"), theme.get("accent1", "1E5BD8"), theme.get("lt1", "FFFFFF")
        self.ink = TC.TEXT_1
        self.top = next((b / 100 for b in range(32, 86, 4) if _reads(ink, _tint(hue, b / 100)) >= 4.6), 0.85)
        self.low = next((-b / 100 for b in range(36, 0, -4) if _reads(ink, _tint(page, -b / 100)) >= 4.6), -0.04)

    def paint(self, fill, k: float, below: bool = False) -> None:
        k = min(1.0, max(0.0, k))
        fill.solid()
        fill.fore_color.theme_color = TC.BACKGROUND_1 if below else TC.ACCENT_1
        fill.fore_color.brightness = round(-0.05 + (self.low + 0.05) * k if below else 0.9 + (self.top - 0.9) * k, 3)


def shaded(t: dict) -> bool:
    return bool(t.get("heat") or t.get("heat_grid"))


def heat_spans(t: dict) -> dict:
    """{column: (lowest, highest)} of each shaded column, its total and average rows left out. Read from the whole
    table, so a table that goes on overleaf keeps one scale (kept in "_heat_span")."""
    if t.get("_heat_span") is not None:
        return {int(k): tuple(v) for k, v in t["_heat_span"].items()}
    rows, out = t.get("rows") or [], {}
    skip = sum_rows(t.get("columns") or [], rows, bool(t.get("total_row"))) | set(t.get("italic_rows") or [])
    for k in t.get("heat") or {}:
        try:
            j = int(k)
        except (TypeError, ValueError):
            continue
        vals = [v for i, r in enumerate(rows) if i not in skip and isinstance(r, list) and 0 < j < len(r)
                for v in [num(r[j])] if v is not None]
        if vals:
            out[j] = (min(vals), max(vals))
    return out


_KEY = {"en": ("Lower", "Higher", "Higher, within each column", "Below the base case", "Above the base case"),
        "ar": ("أقل", "أعلى", "أعلى، داخل كل عمود", "أقل من الحالة الأساسية", "أعلى من الحالة الأساسية")}
_SAYS_SHADES = re.compile(r"(?i)\b(?:shad(?:ed?|es|ing)|darker|lighter|heat map|colou?r)|تظليل|أغمق|أفتح|اللون")


def key_wanted(t: dict, s: dict | None = None) -> bool:
    """A shaded table needs a key, unless the writer's own legend or a footnote already explains the shades."""
    said = " ".join(str(f.get("text") if isinstance(f, dict) else f) for f in (s or {}).get("footnotes") or [])
    return shaded(t) and not (s or {}).get("legend") and not _SAYS_SHADES.search(said)


def draw_key(x: float, y: float, w: float, t: dict, shades: Shades, size: float, write, patch, width_of) -> None:
    """The key, against the table's right edge: a word, the steps of the shade, a word."""
    words = _KEY["ar" if is_rtl(" ".join(map(str, t.get("columns") or []))) else "en"]
    two = bool(t.get("heat_grid"))
    lo, hi = words[3:] if two else (words[0], words[2] if len(t.get("heat") or {}) > 1 else words[1])
    steps = [(1.0, True), (0.55, True), (0.1, True), (0.1, False), (0.55, False), (1.0, False)] if two \
        else [(k / 4, False) for k in range(5)]
    sw, h = 0.3, 0.13
    right = width_of(hi, size) + 0.06
    left = width_of(lo, size) + 0.06
    x1 = x + w - right - 0.08
    x0 = x1 - sw * len(steps)
    write(x0 - 0.08 - left, y, left, KEY_H, lo, PP_ALIGN.RIGHT, "ov_TableKeyLow")
    for i, (k, below) in enumerate(steps):
        shades.paint(patch(x0 + i * sw, y + (KEY_H - h) / 2, sw, h, f"ov_TableKey{i + 1}").fill, k, below)
    write(x1 + 0.08, y, right, KEY_H, hi, PP_ALIGN.LEFT, "ov_TableKeyHigh")


# ------------------------------------------------------------------------------------------------ bars in cells
_NO_BAR_HEAD = re.compile(r"(?i)\b(?:year|date|rank|age|founded|since|no|number|code|id|phone)\b|سنة|تاريخ|رقم")


def bar_columns(cols: list, rows: list, t: dict) -> list[int]:
    """The columns that carry bars: the ones the writer names, and the figures of a table that has nothing beside its
    names but one measure, where the bar joins a figure to a name five inches away."""
    k = len(cols)
    asked = t.get("bars")
    if asked or asked is False or asked == []:
        got = [int(j) for j in (asked if isinstance(asked, (list, tuple)) else []) if str(j).isdigit()]
        return [j for j in got if 0 < j < k and sum(num(_text(r, j)) is not None for r in rows) >= 2]
    if k != 2 or shaded(t) or len(rows) < 4 or _MEASURE_HEAD.match(plain(cols[0])) or _VALUE_HEAD.match(plain(cols[1])) \
            or _NO_BAR_HEAD.search(plain(cols[1])):
        return []
    got = [parse(_text(r, 1)) for r in rows]
    if None in got or len({p["key"] for p in got}) > 1 or any(p["v"] < 0 for p in got) or len({p["v"] for p in got}) < 3:
        return []
    return [1]


def bar_spans(cols: list, rows: list, t: dict, sums=()) -> dict:
    """{column: (lowest or 0, highest)} of each column with bars, its sums left out: read from the whole table, as the
    shades are."""
    if t.get("_bar_span") is not None:
        return {int(k): tuple(v) for k, v in t["_bar_span"].items()}
    out = {}
    for j in bar_columns(cols, rows, t):
        vals = [0.0] + [v for i, r in enumerate(rows) if i not in sums for v in [num(_text(r, j))] if v is not None]
        if max(vals) > min(vals):
            out[j] = (min(vals), max(vals))
    return out


def scales(t: dict) -> dict:
    """The table with the scale of its shades and bars written down, so the rows that go on overleaf keep it."""
    cols, rows = t.get("columns") or [], [r for r in t.get("rows") or [] if isinstance(r, list)]
    if t.get("heat_grid"):
        return t
    sums = sum_rows(cols, rows, bool(t.get("total_row")), set(t.get("italic_rows") or []))
    return dict(t, _heat_span=heat_spans(t), _bar_span=bar_spans(cols, rows, t, sums))


def bar_fill(cell, share: float, base, on: bool, background: bool) -> None:
    """The cell's own fill with a hard stop: `share` of its width in the bar's colour, the rest the page (or the tint of
    the marked row). base: (start, end) when the column holds falls too, both as shares of the width."""
    pr = cell._tc.get_or_add_tcPr()
    for tag in ("noFill", "solidFill", "gradFill"):
        for el in pr.findall(qn(f"a:{tag}")):
            pr.remove(el)
    g = pr.makeelement(qn("a:gradFill"), {"rotWithShape": "1"})
    ls = g.makeelement(qn("a:gsLst"), {})
    g.append(ls)
    a, b = base if base else (0.0, share)
    rest = ("bg2", None) if background else ("bg1", None)
    bar = ("accent1", None) if on else ("accent1", 45)
    a, b = round(a * 100000), round(b * 100000)
    stops = ([(0, rest), (a, rest)] if a else []) + [(a, bar), (b, bar)] + ([(b, rest), (100000, rest)] if b < 100000 else [])
    for pos, (slot, mod) in stops:
        gs = ls.makeelement(qn("a:gs"), {"pos": str(pos)})
        clr = gs.makeelement(qn("a:schemeClr"), {"val": slot})
        if mod:
            clr.append(clr.makeelement(qn("a:lumMod"), {"val": str(mod * 1000)}))
            clr.append(clr.makeelement(qn("a:lumOff"), {"val": str((100 - mod) * 1000)}))
        gs.append(clr)
        ls.append(gs)
    g.append(g.makeelement(qn("a:lin"), {"ang": "0", "scaled": "0"}))
    lines = [el for el in pr if el.tag in {qn(f"a:{x}") for x in ("lnL", "lnR", "lnT", "lnB")}]
    if lines:
        lines[-1].addnext(g)
    else:
        pr.insert(0, g)


# ------------------------------------------------------------------------------------------------ gaps
_WHY = {"en": {"source": "not reported in the source", "blank": "not reported", "total": "does not apply", "or": " or "},
        "ar": {"source": "غير مذكور في المصدر", "blank": "غير مسجل", "total": "لا ينطبق", "or": " أو "}}


def dash_note(s: dict, kinds: set, words: str) -> None:
    """What the dashes of a slide's tables stand for, once, in the language of the slide."""
    kinds = set(s.get("_dashes") or ()) | kinds
    if not kinds:
        return
    s["_dashes"] = sorted(kinds)
    if "source" in kinds:
        kinds.discard("blank")
    w = _WHY["ar" if is_rtl(words) else "en"]
    line = f"{DASH} " + w["or"].join(w[k] for k in ("source", "blank", "total") if k in kinds)
    every = {f"{DASH} " + v for x in _WHY.values() for v in x.values()}
    feet = [f for f in s.get("footnotes") or [] if not (isinstance(f, str) and (f in every or f.startswith(f"{DASH} ") and any(
        v in f for x in _WHY.values() for k, v in x.items() if k != "or")))]
    s["footnotes"] = feet + [line]


def fill_blanks(cols: list, rows: list, total_row: bool) -> tuple[list, set]:
    """Every empty value as a dash, and what those dashes stand for: "blank" in a data row, "total" where a total has
    nothing to add up. A row with a name and nothing else is a heading, and stays."""
    kinds: set = set()
    out = []
    sums = {i for i, r in enumerate(rows) if r and (is_total_label(r[0]) or _TOTAL_AR.match(plain(r[0])))}
    if total_row and rows:
        sums.add(len(rows) - 1)
    for i, r in enumerate(rows):
        r = list(r) + [""] * (len(cols) - len(r))
        if not blank_row(r, len(cols)) and any(_text(r, j) for j in range(1, len(cols))):
            for j in range(1, len(cols)):
                if not _text(r, j):
                    r[j] = DASH
                    kinds.add("total" if i in sums else "blank")
        out.append(r)
    return out, kinds


# ------------------------------------------------------------------------------------------------ column widths
def share_width(mins: list, extra: list, room: float, figures, bars) -> list[float]:
    """What is left of the width once every column holds its content: most of it to bars, then to words; columns of
    figures take little, so they stand close enough to read across, and are equally wide where their content allows."""
    k = len(mins)
    base = [m + e for m, e in zip(mins, extra)]
    spare = room - sum(extra)
    weight = [4.0 if j in bars else 0.7 if j in figures else 1.0 for j in range(k)]
    out = [b + spare * wt / sum(weight) for b, wt in zip(base, weight)]
    figs = [j for j in range(1, k) if j in figures and j not in bars]
    if len(figs) > 1:
        even = sum(out[j] for j in figs) / len(figs)
        if all(even >= base[j] for j in figs):
            for j in figs:
                out[j] = even
    return out


# ------------------------------------------------------------------------------------------------ right to left
def turned(table) -> bool:
    """The columns are written from the right (the names stand in the last one)."""
    pr = table._tbl.tblPr
    return pr is not None and pr.get("lastCol") in ("1", "true") and pr.get("firstCol") not in ("1", "true")


def grid(table) -> list[list]:
    """The cells row by row in reading order: the names first, whichever side they stand on, a name that spans several
    rows on each of them."""
    rows = [list(r.cells) for r in table.rows]
    rows = [r[::-1] for r in rows] if turned(table) else rows
    for above, r in zip(rows, rows[1:]):
        if r and r[0]._tc.get("vMerge") in ("1", "true"):
            r[0] = above[0]
    return rows


def turn(table) -> None:
    """The columns of a table in reverse, for a slide that reads right to left. PowerPoint would turn a table marked
    rtl="1" by itself; LibreOffice, which draws our pictures and PDFs, does not, so the columns are written turned. The
    table says so in the file's own terms: its names are its last column."""
    tbl = table._tbl
    pr = tbl.tblPr
    if turned(table) or pr.get("rtl") in ("1", "true"):
        return
    grid_ = tbl.tblGrid
    for g in list(grid_)[::-1]:
        grid_.append(g)
    for tr in tbl.tr_lst:
        cells = list(tr.tc_lst)
        groups, i = [], 0
        while i < len(cells):                              # a heading over several columns stays in front of them
            n = max(1, int(cells[i].get("gridSpan") or 1))
            groups.append(cells[i:i + n])
            i += n
        anchor = cells[0].getprevious()
        for tc in cells:
            tr.remove(tc)
        at = 0 if anchor is None else list(tr).index(anchor) + 1
        for tc in [c for g in groups[::-1] for c in g]:
            tr.insert(at, tc)
            at += 1
        for tc in tr.tc_lst:
            for para in tc.iter(qn("a:p")):                # a dash or a Latin name has no direction of its own: it goes to
                pp = para.find(qn("a:pPr"))                # the side its column is read from
                if pp is None or pp.get("rtl") not in ("1", "true") and pp.get("algn", "l") == "l":
                    para.get_or_add_pPr().set("algn", "r")
            p = tc.tcPr
            if p is None:
                continue
            a, b = p.get("marL"), p.get("marR")
            for key, v in (("marL", b), ("marR", a)):
                if v is None:
                    p.attrib.pop(key, None)
                else:
                    p.set(key, v)
            left, right = p.find(qn("a:lnL")), p.find(qn("a:lnR"))
            if left is not None and right is not None:
                left.tag, right.tag = qn("a:lnR"), qn("a:lnL")
                p.remove(right)
                p.insert(0, right)
    pr.attrib.pop("firstCol", None)
    pr.set("lastCol", "1")
