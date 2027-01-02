"""A new page in a PDF that is a contract, a report or a form: made to look like the pages beside it, put in, and every other
page left exactly as it was. No page is drawn again and the file the person has is never written over.

    look = look_at(pdf, after=2)            # the size, margins and type of the page it goes behind (agent/doc_pdf.py takes them)
    done = put_in(pdf, page, 2, out)        # Put(pages=[3], signed=.., ...), or PageError with one sentence and no file

Fields keep their values, and links, bookmarks and page labels go to the pages they went to before. What was written is opened
again and compared page by page before it gets its name. Only pypdf and PDFium: nothing here needs LibreOffice.
"""
from __future__ import annotations

import os
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median

from meshpool_harness.said import Said, join, say

PLAIN = 2 / 2.54 * 72                                 # the margin of a page with nothing beside it to go by
_NUMBER = re.compile(r"(?i)^\W*(?:(?:page|p\.|pg\.?|صفحة|seite|página)\s*)?[\divxlc٠-٩]{1,4}(?:\s*(?:/|of|من|de|von|sur)\s*[\d٠-٩]{1,4})?\W*$")
_FITS = {"/XYZ", "/Fit", "/FitH", "/FitV", "/FitR", "/FitB", "/FitBH", "/FitBV"}
_RTL = re.compile(r"[֐-ࣿיִ-﷿ﹰ-﻿]")


class PageError(Exception):
    """One plain sentence: why no page was put in."""


# ---------------------------------------------------------------- how the pages beside it look
@dataclass
class Line:
    text: str
    left: float                                       # in points of the page as it is shown, from its bottom left corner
    right: float
    base: float
    size: float
    font: str
    bold: bool
    ink: str                                          # "#1A2B3C"


@dataclass
class Look:
    size: tuple                                       # of the page as it is shown, in points
    margins: tuple = (PLAIN,) * 4                     # left, top, right, bottom
    body: float = 10.5
    leading: float = 14.5
    heading: float = 14.0
    between: float = 7.0                              # room between two paragraphs
    after_head: float = 5.0                           # and under a heading
    ink: str = ""                                     # of the running text; "" for black
    head_ink: str = ""
    font: str = ""                                    # a typeface doc_pdf.brand_fonts knows, "" for the usual one
    running: list = field(default_factory=list)       # lines that stand on every page: a name at the top, "Confidential" below
    numbered: bool = False                            # page numbers are printed on the pages
    unit: float = 1.0                                 # /UserUnit of the page beside it
    ground: str = ""                                  # the plain light colour of the whole page, "" for white
    bands: list = field(default_factory=list)         # (left, bottom, right, top, "#7A1F3D", a drawn line or not): plain strips and rules that stand at the edge of every page

    def draw_running(self, canv, font: str) -> None:
        from reportlab.lib.colors import HexColor
        from meshpool_harness.agent.doc_pdf import _draws
        for a, b, c, d, ink, drawn in ([(0, 0, *self.size, self.ground, False)] if self.ground else []) + self.bands:
            canv.saveState()
            if drawn:                                 # as a line again: a filled box of its size looks a little thicker on a screen
                canv.setStrokeColor(HexColor(ink))
                canv.setLineWidth(min(c - a, d - b))
                canv.line(*((a, (b + d) / 2, c, (b + d) / 2) if c - a > d - b else ((a + c) / 2, b, (a + c) / 2, d)))
            else:
                canv.setFillColor(HexColor(ink))
                canv.rect(a, b, c - a, d - b, stroke=0, fill=1)
            canv.restoreState()
        for x in self.running:
            use = (font + "-Bold" if x.bold and font == "Helvetica" else "Times-Bold" if x.bold and font == "Times-Roman" else font)
            if not all(_draws(use, ch) for ch in x.text):
                continue
            canv.saveState()
            canv.setFillColor(HexColor(x.ink))
            canv.setFont(use, x.size)
            wide = canv.stringWidth(x.text, use, x.size)
            if wide > x.right - x.left:               # another typeface can be wider: it keeps to the room of the old line
                canv.setFont(use, x.size * (x.right - x.left) / wide)
                wide = x.right - x.left
            mid = abs((x.left + x.right) / 2 - self.size[0] / 2) < 3
            at = (self.size[0] - wide) / 2 if mid else x.right - wide if x.left > self.size[0] / 2 else x.left
            canv.drawString(at, x.base, x.text)
            canv.restoreState()


def _lines(page, more: int = 0) -> list[Line]:
    """The upright lines of a page, as it is shown: turned by its own mark, cut to its crop box. more: turned that much further, for
    text that runs up the page or stands on its head."""
    import ctypes

    import pypdfium2.raw as raw
    cl, cb, cr, ct = page.get_cropbox()
    turn = (page.get_rotation() + more) % 360

    def at(x, y):
        return {90: (y - cb, cr - x), 180: (cr - x, ct - y), 270: (ct - y, x - cl)}.get(turn, (x - cl, y - cb))

    def way(a, b):
        return {90: (b, -a), 180: (-a, -b), 270: (-b, a)}.get(turn, (a, b))
    tp = page.get_textpage()
    out, cur, last = [], [], None
    m, x, y = raw.FS_MATRIX(), ctypes.c_double(), ctypes.c_double()
    flags, rgba = ctypes.c_int(), [ctypes.c_uint() for _ in range(4)]

    def close():
        text = "".join(c[0] for c in cur).strip()
        real = [c for c in cur if c[0].strip()]
        if text and real:
            out.append(Line(text, min(c[1] for c in real), max(c[2] for c in real), median(c[3] for c in real), *real[len(real) // 2][4]))
        cur.clear()
    try:
        look: dict = {}
        for i in range(min(tp.count_chars(), 12_000)):
            ch = chr(raw.FPDFText_GetUnicode(tp.raw, i) or 32)
            if raw.FPDFText_IsGenerated(tp.raw, i) == 1:
                if ch in "\r\n":
                    close()
                elif cur:
                    cur.append((" ", 0, 0, 0, None))
                continue
            if not raw.FPDFText_GetMatrix(tp.raw, i, m) or not raw.FPDFText_GetCharOrigin(tp.raw, i, x, y) \
                    or not raw.FPDFText_GetLooseCharBox(tp.raw, i, r := raw.FS_RECTF()):
                continue
            a, b = way(m.a, m.b)
            if a <= 0 or abs(b) > 0.05 * a:           # drawn sideways or upside down
                continue
            size = raw.FPDFText_GetFontSize(tp.raw, i) * (m.c ** 2 + m.d ** 2) ** 0.5
            n = raw.FPDFText_GetFontInfo(tp.raw, i, None, 0, flags)
            buf = ctypes.create_string_buffer(n + 1)
            raw.FPDFText_GetFontInfo(tp.raw, i, buf, n, flags)
            raw.FPDFText_GetFillColor(tp.raw, i, *rgba)
            key = (round(size * 4) / 4, buf.value, flags.value, *(v.value for v in rgba[:3]))
            if key not in look:
                name = re.sub(r"^[A-Z]{6}\+", "", buf.value.decode("utf-8", "replace"))
                look[key] = (key[0], name, bool(re.search(r"(?i)bold|black|heavy|semibold", name)) or raw.FPDFText_GetFontWeight(tp.raw, i) >= 600,
                             "#%02X%02X%02X" % key[3:6])
            px, base = at(x.value, y.value)
            qx = at(r.right, r.top)[0], at(r.left, r.bottom)[0]
            if last is not None and cur and (abs(base - last[0]) > 0.45 * size or px - last[1] > 2.5 * size or px < last[1] - 3 * size):
                close()
            cur.append((ch, min(qx), max(qx), base, look[key]))
            last = (base, max(qx))
        close()
    finally:
        tp.close()
    return [x for x in out if x.size >= 3]


def _family(name: str) -> str:
    """The typeface doc_pdf.brand_fonts is asked for: the pages' own where this computer has it, else one of its kind."""
    low = name.lower()
    for known in ("georgia", "verdana", "calibri", "cambria", "tahoma"):
        if known in low:
            return known
    if "trebuc" in low:
        return "trebuchet ms"
    if "segoe" in low:
        return "segoe ui"
    return "Times" if re.search(r"times|serif(?!.*sans)|roman|garamond|palatino|book|minion|cmr|century|baskerville|tinos|charter|caslon|didot|bodoni", low) \
        and not re.search(r"sans|gothic", low) else ""


def _common(values, default):
    got = Counter(values).most_common(1)
    return got[0][0] if got else default


def look_at(pdf, after: int) -> Look:
    """How the page that a new one goes behind looks (the first page for after=0). Its size is that page's; the type and the
    margins are taken from it and from pages near it of the same size, since one page can be nearly empty."""
    from meshpool_harness import pdfium_lock as PL
    with PL.document(pdf) as doc:
        n = len(doc)
        beside = min(max(after - 1, 0), n - 1)
        near = sorted(range(n), key=lambda i: (abs(i - beside), i))[:12]
        pages, size, aside, strips, grounds = {}, (595.0, 842.0), (0, []), {}, {}
        for i in near:
            page = doc[i]
            try:
                w, h = map(float, page.get_size())
                if i == beside:
                    size = (w, h)
                if abs(w - size[0]) > 2 or abs(h - size[1]) > 2 or len(pages) >= 5:
                    continue
                lines = _lines(page)
                if lines or i == beside:
                    pages[i] = lines
                    whole: list = []
                    strips[i] = _strips(page, whole)
                    grounds[i] = whole[-1] if whole else ""
                if i == beside and not lines:         # its text lies on its side: the type is taken from it all the same
                    for more in (90, 180, 270):
                        if len(found := _lines(page, more)) > len(aside[1]):
                            aside = more, found
            finally:
                page.close()
    got = Look(size)
    try:
        if aside[1]:
            got.size = size[::-1] if aside[0] != 180 else size
            _measure(got, {beside: aside[1]}, beside)
            got.size, got.running = size, []
        else:
            _measure(got, pages, beside, {i: [x for x in o if x[2] - x[0] > 0.3 * size[0] and x[3] - x[1] > 6] for i, o in strips.items()})
    except Exception as e:  # noqa: BLE001 - a page can still go in, in the usual type
        _note(e, "pdf_page.look_at")
        got = Look(size)
    got.bands = [x for x in strips.get(beside, []) if len(strips) > 1 and sum(any(_one(x, y) for y in o) for o in strips.values()) >= max(2, 0.6 * len(strips))][:12]
    if len(grounds) > 1 and sum(g == grounds.get(beside) for g in grounds.values()) >= max(2, 0.6 * len(grounds)):
        got.ground = grounds[beside]
    w, h = size
    left, top, right, bottom = got.margins
    left, right = (min(max(x, 18.0), w * 0.24) for x in (left, right))
    top, bottom = (min(max(x, 18.0), h * 0.24) for x in (top, bottom))
    got.margins = (left, top, right, bottom)
    return got


def _strips(page, whole: list) -> list:
    """The plain one-coloured rectangles at the edges of an upright page, clear of its text: a band at the top, a rule over the foot. The colours
    that lie over the whole page go to `whole`, those that black words can be read on."""
    import ctypes

    import pypdfium2.raw as raw

    from meshpool_harness import pdfium_lock as PL
    if page.get_rotation():
        return []
    cl, cb, cr, ct = page.get_cropbox()
    w, h, out = cr - cl, ct - cb, []
    for at, o in enumerate(page.get_objects(filter=[raw.FPDF_PAGEOBJ_PATH], max_depth=1)):
        if at > 2000 or len(out) > 40:
            break
        fill, stroke, rgba = ctypes.c_int(), ctypes.c_int(), [ctypes.c_uint() for _ in range(4)]
        n = raw.FPDFPath_CountSegments(o.raw)
        if not raw.FPDFPath_GetDrawMode(o.raw, fill, stroke) or not 2 <= n <= 6 or any(
                raw.FPDFPathSegment_GetType(raw.FPDFPath_GetPathSegment(o.raw, k)) == raw.FPDF_SEGMENT_BEZIERTO for k in range(n)):
            continue
        a, b, c, d = PL.obj_bounds(o)
        if not fill.value:                            # the box of a drawn line is its width wider on every side
            if raw.FPDFPageObj_GetDashCount(o.raw) > 0:
                continue
            half = min(c - a, d - b) / 2
            a, b, c, d = (a + half, b + half / 2, c - half, d - half / 2) if c - a > d - b else (a + half / 2, b + half, c - half / 2, d - half)
        a, b, c, d = max(a - cl, 0), max(b - cb, 0), min(c - cl, w), min(d - cb, h)
        thin = min(c - a, d - b)
        if not (raw.FPDFPageObj_GetFillColor if fill.value else raw.FPDFPageObj_GetStrokeColor)(o.raw, *rgba) or rgba[3].value < 250 or not fill.value and (not stroke.value or thin > 6):
            continue
        ink = tuple(v.value for v in rgba[:3])
        if fill.value and n >= 4 and a <= 1 and b <= 1 and c >= w - 1 and d >= h - 1:
            whole.append("#%02X%02X%02X" % ink if min(ink) < 253 and 0.3 * ink[0] + 0.59 * ink[1] + 0.11 * ink[2] > 190 else "")
            continue
        if n < 4 and thin > 6 or thin <= 0 or not (b > 0.86 * h or d < 0.14 * h or c < 0.08 * w or a > 0.92 * w):       # a triangle, or something among the text
            continue
        out.append((a, b, c, d, "#%02X%02X%02X" % ink, not fill.value))
    return out


def _one(x: tuple, y: tuple) -> bool:
    return x[4:] == y[4:] and all(abs(p - q) < 1.5 for p, q in zip(x[:4], y[:4]))


def lacks(pdf, out, page: int) -> str:
    """What all the old pages near it have and the new page (its number, from 1) has not: "edge" for a logo or a drawn band at the edge, "ground" for
    the colour of the page. Lines of text are compared by look_at."""
    import numpy as np

    from meshpool_harness import pdfium_lock as PL
    try:
        with PL.document(out) as doc:
            size = doc[page - 1].get_size()
            new = PL.page_array(doc[page - 1], scale=0.5).copy()
        old, words = [], np.zeros(new.shape[:2], bool)
        with PL.document(pdf) as doc:
            for i in sorted(range(len(doc)), key=lambda i: (abs(i - page + 1.5), i))[:12]:
                p = doc[i]
                if len(old) < 4 and all(abs(a - b) < 2 for a, b in zip(p.get_size(), size)):
                    old.append(PL.page_array(p, scale=0.5).copy())
                    for x in _lines(p):
                        words[max(0, int((size[1] - x.base - 1.1 * x.size) / 2) - 1):int((size[1] - x.base + 0.4 * x.size) / 2) + 2, max(0, int(x.left / 2) - 1):int(x.right / 2) + 2] = True
                p.close()
        if len(old) < 2 or any(o.shape != new.shape for o in old):
            return ""
        old = [o.reshape(*o.shape[:2], -1).astype("int16") for o in old]
        new = new.reshape(*new.shape[:2], -1).astype("int16")
        same = np.all([np.abs(o - old[0]).max(axis=2) < 8 for o in old[1:]], axis=0) & ~words
        ground = np.median(old[0].reshape(-1, old[0].shape[2]), axis=0)
        grounds = [np.median(x.reshape(-1, x.shape[2]), axis=0) for x in (*old, new)]
        if all(np.abs(g - ground).max() < 4 for g in grounds[:-1]) and np.abs(grounds[-1] - ground).max() > 5:
            return "ground"
        same &= np.abs(old[0] - ground).max(axis=2) > 24                                   # where the old pages are bare, the new one may have its text
        gone = np.where(same, np.abs(new - old[0]).max(axis=2), 0)
        h, w = gone.shape
        gone[int(0.14 * h):int(0.86 * h), int(0.08 * w):int(0.92 * w)] = 0                 # its own text stands there
        h, w = h // 4 * 4, w // 4 * 4
        return "edge" if int((gone[:h, :w].reshape(h // 4, 4, w // 4, 4).mean(axis=(1, 3)) > 24).sum()) >= 3 else ""
    except Exception as e:  # noqa: BLE001 - only a remark
        _note(e, "pdf_page.lacks")
        return ""


def _edges(lines: list, h: float) -> tuple[list, list]:
    """The lines near the top of the page and near its foot, from the edge inwards, each with the first line that is further in."""
    down = sorted(lines, key=lambda x: -x.base)
    out = []
    for order, inside in ((down, lambda x: x.base > 0.86 * h), (down[::-1], lambda x: x.base < 0.14 * h)):
        near = [x for x in order if inside(x)]
        out.append((near[:6], order[len(near[:6])] if len(order) > len(near[:6]) else None))
    return out[0], out[1]


def _measure(got: Look, pages: dict, beside: int, bands: dict | None = None) -> None:
    """bands: {page: the wide strips at its top and foot}. What is written in one, the name of the chapter, is not the text of the page."""
    w, h = got.size
    weight = Counter()
    for lines in pages.values():
        for x in lines:
            weight[x.size] += len(x.text)
    if not weight:
        return
    got.body = min(max(weight.most_common(1)[0][0], 7.5), 14.0)

    def same(a: Line, b: Line) -> bool:
        return abs(a.base - b.base) < 3 and (abs(a.left - b.left) < 4 or abs(a.right - b.right) < 4 or abs(a.left + a.right - b.left - b.right) < 6)

    def shape(text: str) -> str:
        return re.sub(r"[\d٠-٩]+", "#", text)
    ends, running = {i: _edges(lines, h) for i, lines in pages.items()}, set()
    for i, blocks in ends.items():
        for side, (block, further) in enumerate(blocks):
            seen = []                                 # a page's own heading ("Clause 2") is no running line, a name with its page number is
            for x in block:
                if seen and abs(x.base - seen[-1][0].base) >= 1.9 * max(x.size, seen[-1][0].size):
                    break
                twins = [y for j, other in ends.items() if j != i for y in other[side][0] if same(x, y) and shape(x.text) == shape(y.text)]
                whole = all(y.text == x.text for y in twins)
                number = bool(_NUMBER.match(x.text)) and x.size <= got.body + 1
                if x.right - x.left > 0.6 * w and x.size > got.body - 0.6:      # a line of the text itself
                    break
                if number or twins and (whole or x.size <= got.body + 0.3 and not x.bold):
                    seen.append((x, number or not whole, len(twins)))
                else:
                    break
            then = next((x for x in [*block[len(seen):], further] if x is not None), None)
            if seen and then is not None and abs(then.base - seen[-1][0].base) < 1.9 * then.size and abs(then.size - seen[-1][0].size) < 0.4:
                continue                              # goes on into the text: the head of a table that runs over pages
            for x, number, times in seen:
                running.add(id(x))
                got.numbered = got.numbered or number
                if i == beside and not number and times >= max(1, len(pages) / 2 - 0.5) and not _RTL.search(x.text):
                    got.running.append(x)
    inside = [(x, b) for i, lines in pages.items() for x in lines for b in (bands or {}).get(i, []) if b[1] <= x.base <= b[3]]
    running |= {id(x) for x, _ in inside}
    rest = {i: [x for x in lines if id(x) not in running] for i, lines in pages.items()}
    text = [x for lines in rest.values() for x in lines]
    if not text:
        return
    body = [x for x in text if abs(x.size - got.body) < 0.6] or text
    is_body = {id(x) for x in body}
    got.ink = _ink(_common((x.ink for x in body for _ in x.text), ""))
    got.font = _family(_common((x.font for x in body for _ in x.text), ""))
    steps = [a.base - b.base for lines in rest.values() for a, b in zip(lines, lines[1:])
             if id(a) in is_body and id(b) in is_body and 0.9 * got.body < a.base - b.base < 4 * got.body]
    close = [x for x in steps if x < 2.1 * got.body]
    got.leading = min(max(_common((round(x * 2) / 2 for x in close), 0) if len(close) > 2 else 1.38 * got.body, 1.15 * got.body), 1.8 * got.body)
    apart = [x - got.leading for x in steps if x > 1.2 * got.leading]
    got.between = min(max(median(apart), 3.0), 1.5 * got.leading) if len(apart) > 1 else 0.48 * got.leading
    heads = [(i, x, y) for i, lines in rest.items() for x, y in zip(lines, [*lines[1:], None]) if len(x.text) < 90 and x.size >= got.body
             and (x.size >= 1.12 * got.body or x.bold) and x.size <= 30]
    heads = [x for x in heads if x[0] != 0] or heads  # the first page has the title of the whole
    big = [x for x in heads if x[1].size >= 1.12 * got.body]
    got.heading = min(_common((x.size for _, x, _ in big), 0), 24.0) or (got.body if heads else got.body * 1.3)
    heads = [x for x in big or heads if abs(x[1].size - got.heading) < 0.3]
    got.head_ink = _ink(_common((x.ink for _, x, _ in heads), ""))
    under = [x.base - y.base for _, x, y in heads if y is not None and got.body < x.base - y.base < 5 * got.body]
    if under:
        got.after_head = min(max(median(under) - got.heading * 0.25 - got.body, 3.0), 2 * got.leading)
    left = min(x.left for x in text)
    right = w - max(x.right for x in text)
    rtl = sum(len(_RTL.findall(x.text)) for x in text) > sum(len(re.findall(r"[A-Za-z]", x.text)) for x in text)
    left, right = (min(left, right), right) if rtl else (left, min(left, right))    # the side where lines end is uneven
    top = min(h - max(x.base + x.size for x in lines) for lines in rest.values() if lines)
    low = min(min(x.base - 0.25 * x.size for x in lines) for lines in rest.values() if lines)
    foot = [x.base + x.size + 8 for lines in pages.values() for x in lines if id(x) in running and x.base < h / 2] + [b[3] + 8 for x, b in inside if x.base < h / 2]
    over = [h - x.base + 0.3 * x.size + 6 for lines in pages.values() for x in lines if id(x) in running and x.base > h / 2] + [h - b[1] + 6 for x, b in inside if x.base > h / 2]
    got.margins = (left, max([top, *over]), right, max([low if low < 0.2 * h else min(max(top, 36), PLAIN), *foot]))


def _ink(colour: str) -> str:
    """A colour that can be read on white paper; "" for black and for what stands on a dark ground."""
    if len(colour) != 7:
        return ""
    r, g, b = (int(colour[k:k + 2], 16) for k in (1, 3, 5))
    return "" if max(r, g, b) < 24 or 0.3 * r + 0.59 * g + 0.11 * b > 150 else colour


# ---------------------------------------------------------------- putting it in
@dataclass
class Put:
    path: Path
    pages: list                                       # the numbers of the new pages, from 1
    signed: bool = False


def _note(e, where: str) -> None:
    from meshpool_harness.docread import swallowed
    swallowed(e, where)


def refuses(pdf) -> str:
    """Why nothing can be put into this PDF, in one sentence; "" when it can."""
    from meshpool_harness import convert_notes
    from meshpool_harness import docread_more as MORE
    pdf = Path(pdf)
    if locked := convert_notes.locked(pdf):
        return locked
    if MORE.cut_short(pdf):
        return MORE.damaged(pdf)
    try:
        r = _open(pdf)
        if not len(r.pages):
            return MORE.damaged(pdf)
        root = r.trailer["/Root"].get_object()
        if root.get("/NeedsRendering") or "/XFA" in (form := (root.get("/AcroForm") or {})) and not form.get_object().get("/Fields"):
            return say("newpage.xfa", f"No page was put in: {pdf.name} is a form that its own program draws, so a page put into it would not be shown. "
                                      "Print it to a new PDF first and send that one.", name=pdf.name)
        if r.is_encrypted and not _may_change(r):
            return say("newpage.sealed", f"No page was put in: whoever made {pdf.name} has protected it against changes. Ask them for a copy that can be "
                                         "changed, or have the new page as a PDF of its own.", name=pdf.name)
    except Exception as e:  # noqa: BLE001 - damaged in a way that only shows when it is opened
        _note(e, "pdf_page.refuses")
        return MORE.damaged(pdf)
    return ""


def _may_change(r) -> bool:
    from pypdf.constants import UserAccessPermissions as U
    try:
        may = r.user_access_permissions
    except Exception:  # noqa: BLE001
        return False
    return may is None or bool(may & U.MODIFY) or bool(may & U.ASSEMBLE_DOC)


def _open(pdf):
    from pypdf import PdfReader
    r = PdfReader(str(pdf))
    if r.is_encrypted:
        r.decrypt("")
    return r


def _bytes(page) -> list:
    """What draws a page, and what stands on it, to compare it with itself later."""
    got = page.get("/Contents")
    got = got.get_object() if got is not None else None
    streams = [] if got is None else [x.get_object() for x in got] if isinstance(got, list) else [got]
    return [[s.get_data() for s in streams if s is not None], [round(float(v), 2) for v in (*page.mediabox, *page.cropbox)], page.rotation % 360,
            len(page.get("/Annots") or [])]


def put_in(pdf, page_pdf, after: int, out, stopped=lambda: False) -> Put:
    """A copy of `pdf` at `out` with the pages of `page_pdf` behind page `after` (0: in front of the first)."""
    from pypdf import PdfWriter
    from pypdf.generic import NameObject, NumberObject, RectangleObject
    pdf, out = Path(pdf), Path(out)
    r, new = _open(pdf), _open(page_pdf)
    n, k = len(r.pages), len(new.pages)
    before = [_bytes(p) for p in r.pages]
    unit = r.pages[min(max(after - 1, 0), n - 1)].get("/UserUnit")
    info = dict(r.metadata or {})

    def go_on():
        if stopped():
            raise PageError(say("newpage.stopped", "Stopped, so no page was put in."))
    go_on()
    w = PdfWriter(clone_from=r)
    _shift(w, after, k)
    _labels(w, r, after, k, n)
    for at, page in enumerate(new.pages):
        p = w.insert_page(page, after + at)
        box = RectangleObject([float(x) for x in page.mediabox])
        for key in ("/MediaBox", "/CropBox"):         # its own, not what the pages around it hand down: a turn, a cut
            p[NameObject(key)] = box
        p[NameObject("/Rotate")] = NumberObject(0)
        if unit is not None:
            p[NameObject("/UserUnit")] = unit
    w._root_object.pop(NameObject("/Perms"), None)    # the seal of a certified file speaks of the old file only
    if info:
        w.metadata = info
    part = out.with_name(f".{out.stem}.part.pdf")
    try:
        go_on()
        with open(part, "wb") as fh:
            w.write(fh)
        _same(part, before, after, k, pdf)
        go_on()
        os.replace(part, out)
    except OSError as e:
        _note(e, "pdf_page.put_in")
        raise PageError(say("newpage.no_room", f"No page was put in: {out.name} could not be written. Check that the disk is not full, that the folder can be "
                                               "written to and that the file is not open in another program.", name=out.name)) from e
    finally:
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass
    from meshpool_harness import convert_notes
    return Put(out, list(range(after + 1, after + k + 1)), convert_notes._pdf_parts(pdf)[0])


def _pictures(pdf: Path, pages: list) -> list:
    from meshpool_harness import pdfium_lock as PL
    out = []
    with PL.document(pdf) as doc:
        for i in pages:
            page = doc[i]
            out.append(PL.page_array(page, scale=0.5).copy())
            page.close()
    return out


def _far(a, b) -> bool:
    """Whether two pictures of a page differ by more than the edges of their letters: a line or a figure that is gone, moved or added."""
    if a.shape != b.shape:
        return True
    d = abs(a.astype("int16") - b.astype("int16")).reshape(*a.shape[:2], -1).max(axis=2)
    h, w = d.shape[0] // 6 * 6, d.shape[1] // 6 * 6
    return bool((d[:h, :w].reshape(h // 6, 6, w // 6, 6).mean(axis=(1, 3)) > 60).any())


def _same(part: Path, before: list, after: int, k: int, pdf: Path) -> None:
    """Every page that was there is there as it was; else nothing is saved."""
    from meshpool_harness import pdfium_lock as PL
    r = _open(part)
    kept = [p for i, p in enumerate(r.pages) if not after <= i < after + k]
    bad = len(kept) != len(before) or any(_bytes(p) != b for p, b in zip(kept, before))
    if not bad:
        try:                                          # and the ones beside it look as they did
            look = sorted({max(after - 1, 0), min(after, len(before) - 1), 0, len(before) - 1})
            old, now = _pictures(pdf, look), _pictures(part, [i if i < after else i + k for i in look])
            if any(a.shape != b.shape or (a != b).any() for a, b in zip(old, now)):
                PL.release(pdf)                       # a font that isn't in the file is drawn a little otherwise each time it is opened
                again = _pictures(pdf, look)
                noisy = any((a != b).any() for a, b in zip(old, again))
                bad = not noisy or any(_far(a, b) for a, b in zip(old, now))
        except Exception as e:  # noqa: BLE001 - can't be opened again
            _note(e, "pdf_page._same")
            bad = True
        finally:
            PL.release(part)
    if bad:
        raise PageError(say("newpage.not_same", f"No page was put in: another page of {pdf.name} would not have stayed as it is. Print it to a new PDF and send that "
                                                "one, or have the new page as a PDF of its own.", name=pdf.name))


def _shift(w, after: int, k: int) -> None:
    """Links and bookmarks that name a page by its number, not by the page itself, count on past the new ones."""
    from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject, NumberObject

    def walk(x, deep=0):
        if deep > 60 or isinstance(x, IndirectObject):
            return
        if isinstance(x, DictionaryObject):
            if x.get("/S") in ("/GoToR", "/GoToE"):   # a page of another file
                return
            for v in dict.values(x):
                walk(v, deep + 1)
        elif isinstance(x, ArrayObject):
            if len(x) > 1 and type(x[0]) is NumberObject and isinstance(x[1], str) and x[1] in _FITS:
                if x[0] >= after:
                    x[0] = NumberObject(x[0] + k)
                return
            for v in list.__iter__(x):
                walk(v, deep + 1)
    for x in list(w._objects):
        walk(x)


def _labels(w, r, after: int, k: int, n: int) -> None:
    """The page numbers a reader shows beside the pages ("iv", "A-3"): the old ones keep theirs, the new page is "2-1"."""
    from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NumberObject, TextStringObject
    if "/PageLabels" not in w._root_object:
        return
    try:
        ranges, waiting = {}, [w._root_object["/PageLabels"].get_object()]
        while waiting:
            node = waiting.pop()
            nums = node.get("/Nums") or []
            ranges.update({int(nums[i]): nums[i + 1].get_object() for i in range(0, len(nums) - 1, 2)})
            waiting += [x.get_object() for x in node.get("/Kids") or []]
        out = {s if s < after else s + k: d for s, d in ranges.items()}
        inside = max((s for s in ranges if s < after), default=None)
        if after < n and after not in ranges and inside is not None:      # one run of numbers is cut in two
            rest = DictionaryObject(ranges[inside])
            rest[NameObject("/St")] = NumberObject(int(rest.get("/St", 1)) + after - inside)
            out[after + k] = rest
        name = f"{r.page_labels[after - 1]}-" if after else "0-"
        out[after] = DictionaryObject({NameObject("/P"): TextStringObject(name), NameObject("/S"): NameObject("/D")})
        nums = ArrayObject()
        for s in sorted(out):
            nums += [NumberObject(s), out[s]]
        w._root_object[NameObject("/PageLabels")] = DictionaryObject({NameObject("/Nums"): nums})
    except Exception as e:  # noqa: BLE001 - a damaged list of labels: none is better than one that is off by a page
        _note(e, "pdf_page._labels")
        w._root_object.pop(NameObject("/PageLabels"), None)


# ---------------------------------------------------------------- what the person hears
def words(got: Put, src: str, unclear: str = "", numbered: bool = False, without: str = "") -> Said:
    """What was done and what no longer holds, in plain sentences."""
    first = got.pages[0]
    out = [say("newpage.one", f"The new page is page {first} of {got.path.name}. All other pages are as they were, and {src} itself was not changed.",
               page=first, name=got.path.name, source=src) if len(got.pages) == 1 else
           say("newpage.more", f"The new pages are {first} to {got.pages[-1]} of {got.path.name}. All other pages are as they were, and {src} itself was "
                               "not changed.", first=first, last=got.pages[-1], name=got.path.name, source=src)]
    if got.signed:
        out.append(say("newpage.signed", f"{src} is signed: the signature no longer holds in the copy, so the copy has to be signed again. The original "
                                         "keeps its signature.", name=src))
    if unclear:
        out.append(say("newpage.unclear", f"It isn't clear whether {src} is slides or a report, so a page was put in and nothing else was touched. {unclear}",
                       name=src, why=unclear))
    if numbered:
        out.append(say("newpage.numbers", "The page numbers printed on the other pages did not change, so the new page has none."))
    if without == "ground":
        out.append(say("newpage.ground", "The other pages have a colour behind them, and the new page is white."))
    elif without:
        out.append(say("newpage.without", "The logo or strip at the edge of the other pages is not on the new page."))
    return join(" ", out)
