"""Slides in PDF become a deck that can be edited: LibreOffice reads the pages in as shapes and text boxes, the old and the
new pages are drawn and compared, and a page that came out badly is put on its slide as a picture of the original.

    said = to_deck("deck.pdf", "deck.pptx")          # the sentences for the person (said.Said); raises DeckError with one

What LibreOffice does to a page: text keeps its place and size, a chart or a table becomes loose shapes, a title is an
ordinary text box. It puts everything 1 to 6 pixels lower (at 960 wide) and draws a font the computer lacks in another one, so
the pages are compared with room for both (compare). It has one size for all slides, doesn't know a crop box and
forgets some clips; the first two are put right before it reads the file (_one_size), the third is what the comparison is for.
The PDF itself is never written to, and the deck appears under its name only when it is whole."""
from __future__ import annotations

import io
import os
import re
import shutil
import tempfile
import threading
import time
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path

from meshpool_harness.said import Said, join, say

LIMIT_S = 240                                         # for the whole of it; convert_document gives its own
LONG = 960                                            # pixels of the longer side when pages are compared
ROOM = 6                                              # pixels a thing may have moved
SHARP = 2200                                          # pixels of the longer side of a page kept as a picture
_INFILTER = "impress_pdf_import"
_MIN_PT, _MAX_PT = 72.0, 4000.0                       # PowerPoint takes slides from 1 to 56 inches
_MARKS = "%٪$€£¥"
_POINTS = ".,٫٬/:-–"                                  # what holds a figure, a date, a ratio or a range together
_NEAR = 0.6                                           # lines are the same line when their middles are this close, in heights


class DeckError(Exception):
    """str() is one plain sentence for the person; .said keeps its key."""

    def __init__(self, said: str, again: bool = False):
        super().__init__(str(said))
        self.said, self.again = said, again           # again: worth one more try
        self.said_key = next((k for _, k, _ in getattr(said, "bits", ()) if k), "")


# ---------------------------------------------------------------- the pages of the PDF
@dataclass
class Fit:
    """How a page sits on the slide: turned the way it is shown, cut to its crop box, made to fit, in the middle."""
    box: tuple                                        # crop box in the page's own points: left, bottom, right, top
    turn: int                                         # degrees clockwise
    scale: float
    dx: float
    dy: float                                         # from the slide's lower left corner, in points

    def matrix(self) -> tuple:
        a, b, c, d = self.box
        s = self.scale
        return {0: (s, 0, 0, s, self.dx - s * a, self.dy - s * b),
                90: (0, -s, s, 0, self.dx - s * b, self.dy + s * c),
                180: (-s, 0, 0, -s, self.dx + s * c, self.dy + s * d),
                270: (0, s, -s, 0, self.dx + s * d, self.dy - s * a)}[self.turn]

    def put(self, box) -> tuple:
        a, b, c, d, e, f = self.matrix()
        xs = [a * x + c * y + e for x in (box[0], box[2]) for y in (box[1], box[3])]
        ys = [b * x + d * y + f for x in (box[0], box[2]) for y in (box[1], box[3])]
        return min(xs), min(ys), max(xs), max(ys)


def _shown(page) -> tuple:
    """(crop box, turn, width, height) of a page as a reader shows it."""
    box = tuple(map(float, page.get_cropbox()))
    whole = tuple(map(float, page.get_mediabox()))
    box = (max(box[0], whole[0]), max(box[1], whole[1]), min(box[2], whole[2]), min(box[3], whole[3]))
    if box[2] - box[0] < 1 or box[3] - box[1] < 1:
        box = whole
    turn = int(page.get_rotation()) % 360
    w, h = box[2] - box[0], box[3] - box[1]
    return box, turn, *((h, w) if turn in (90, 270) else (w, h))


def _fits(shown: list) -> tuple:
    """(slide size, [Fit]): the slide has the size most pages have, and every page is whole on it."""
    sizes = Counter((round(w), round(h)) for _, _, w, h in shown)
    most = max(sizes, key=lambda s: (sizes[s], s[0] * s[1]))
    W, H = next((w, h) for _, _, w, h in shown if (round(w), round(h)) == most)
    k = min(_MAX_PT / max(W, H), 1.0) if max(W, H) > _MAX_PT else max(_MIN_PT / min(W, H), 1.0)
    if max(W, H) * k > _MAX_PT:                       # a strip so long and thin that it can't be both
        W, H, k = max(W * k, _MIN_PT), max(H * k, _MIN_PT), 1.0
        W, H = min(W, _MAX_PT), min(H, _MAX_PT)
    W, H = W * k, H * k
    fits = []
    for box, turn, w, h in shown:
        s = min(W / w, H / h)
        fits.append(Fit(box, turn, s, (W - w * s) / 2, (H - h * s) / 2))
    return (W, H), fits


def _plain(fit: Fit, box, size) -> bool:
    return fit.turn == 0 and abs(fit.scale - 1) < 1e-4 and all(
        abs(a - b) < 0.5 for a, b in zip((*box, *fit.box), (0, 0, *size, 0, 0, *size)))


def _one_size(pdf: Path, out: Path, size, fits: list) -> Path:
    """The PDF again with all pages in one size, upright and cut to what a reader shows of them: LibreOffice gives every slide
    the size of the first page and cuts the others off."""
    from pypdf import PdfReader, PdfWriter, Transformation
    from pypdf.generic import RectangleObject
    r, w = PdfReader(str(pdf)), PdfWriter()
    if r.is_encrypted:
        r.decrypt("")
    for page, fit in zip(r.pages, fits):
        to = w.add_blank_page(*size)
        page.trimbox = RectangleObject(fit.box)       # what pypdf cuts the page to
        to.merge_transformed_page(page, Transformation(fit.matrix()), over=True, expand=False)
    with open(out, "wb") as fh:
        w.write(fh)
    return out


# ---------------------------------------------------------------- comparing
@dataclass
class Line:
    box: tuple                                        # left, top, right, bottom in pixels of the drawn slide
    text: str

    @property
    def tall(self) -> float:
        return self.box[3] - self.box[1]


@dataclass
class Drawn:
    image: object                                     # RGB, the whole slide
    lines: list = field(default_factory=list)
    only_picture: bool = False
    wordless: bool = False                            # something is drawn on it, and none of it is text
    signs: Counter = field(default_factory=Counter)   # how often each letter, digit, % and currency sign stands on it
    figures: list = field(default_factory=list)       # Line of each figure of two digits or more, as it is seen from left to right


def _draw(page, fit: Fit, size) -> Drawn:
    """A page as it sits on the slide, with its lines of text (the caller holds pdfium_lock.LOCK)."""
    from PIL import Image

    from meshpool_harness import pdfium_lock as PL
    k = LONG / max(size)
    full = Image.new("RGB", (round(size[0] * k), round(size[1] * k)), "white")
    full.paste(PL.page_image(page, scale=fit.scale * k), (round(fit.dx * k), round(fit.dy * k)))
    lines, tp = [], page.get_textpage()
    try:
        for i in range(min(tp.count_rects(), 3000)):
            r = tp.get_rect(i)
            text = _letters(tp.get_text_bounded(*_core(r)))
            a, b, c, d = fit.put(r)
            box = (a * k, full.height - d * k, c * k, full.height - b * k)
            if text and box[2] > 0 and box[3] > 0 and box[0] < full.width and box[1] < full.height:
                lines.append(Line(box, text))
        signs, digits = _signs(tp, fit, size)
        figures = [Line((a * k, full.height - d * k, c * k, full.height - b * k), text) for (a, b, c, d), text in _figures(digits)]
        bare = not lines and not _letters(tp.get_text_range() or "")
    finally:
        tp.close()
    only = False
    if bare:
        import pypdfium2.raw as raw
        area = (fit.box[2] - fit.box[0]) * (fit.box[3] - fit.box[1])
        for o in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE], max_depth=3):
            x0, y0, x1, y1 = PL.obj_bounds(o)
            only = only or (x1 - x0) * (y1 - y0) >= 0.6 * area
    drawn = bare and not only and any(lo != hi for lo, hi in full.getextrema())
    return Drawn(full, lines, only, drawn, signs, figures)


def _figures(digits: list) -> list:
    """[(box, "1,350")] of the digits [(box, sign)], in the order they stand in from left to right. In points, up is more."""
    out: list = []
    for box, ch in sorted(digits, key=lambda x: x[0][0]):
        for f in reversed(out[-40:]):
            (a, b, c, d), said = f
            tall = d - b if d - b > box[3] - box[1] else box[3] - box[1]
            if -0.3 * tall < box[0] - c < 0.42 * tall and min(d, box[3]) - max(b, box[1]) > (0.6 * tall if ch.isdigit() and said[-1].isdigit() else -0.2 * tall):
                f[0], f[1] = (a, min(b, box[1]) if ch.isdigit() else b, box[2], max(d, box[3]) if ch.isdigit() else d), said + ch
                break
        else:
            if ch.isdigit():
                out.append([box, ch])
    return [(tuple(box), said.strip(_POINTS)) for box, said in out if sum(ch.isalnum() for ch in said) > 1]


def _signs(tp, fit: Fit, size) -> tuple:
    """(how many of each, [(box, digit, point or comma)]). LibreOffice keeps every letter it can read, so the count is the same on a good
    page whatever font or order it draws them in."""
    import ctypes

    import pypdfium2.raw as raw
    out: Counter = Counter()
    digits: list = []
    latin: list = []
    a, b, c, d = (ctypes.c_double() for _ in range(4))
    for i in range(min(tp.count_chars(), 40_000)):
        for ch in unicodedata.normalize("NFKC", chr(raw.FPDFText_GetUnicode(tp.raw, i) or 32)):
            if ch.isalnum() or ch in _MARKS or ch in _POINTS:
                raw.FPDFText_GetCharBox(tp.raw, i, a, b, c, d)
                box = fit.put((a.value, c.value, b.value, d.value))
                if 0 < box[0] + box[2] < 2 * size[0] and 0 < box[1] + box[3] < 2 * size[1]:      # not beside the slide
                    n = unicodedata.digit(ch, None)
                    if n is not None or ch in _POINTS:
                        digits.append((box, ch if n is None else str(n)))
                    elif ch.isascii():
                        latin.append((box, ch))
                    if ch not in _POINTS:
                        out[ch if n is None else str(n)] += 1
    # in an Arabic line a Latin word can come back turned round as a figure can
    return out, digits + (latin if any("\u0620" <= ch <= "\u064a" for ch in out) else [])


def _core(r) -> tuple:
    """The middle of a line, along its length: asked for the whole box, PDFium gives letters of the lines above and below too."""
    a, b, c, d = r
    if d - b > c - a:                                 # drawn upwards, or a letter or two
        return a + (c - a) * 0.15, b, c - (c - a) * 0.15, d
    return a, b + (d - b) * 0.35, c, d - (d - b) * 0.35


def _letters(text: str) -> str:
    """Letters and digits only, in their ordinary form: an Arabic letter is stored in up to four shapes."""
    return "".join(ch for ch in unicodedata.normalize("NFKC", text) if ch.isalnum())


def _groups(old: list, new: list) -> list:
    """[(old lines, new lines)] that stand in one place: a line can come back in several pieces, or several as one."""
    every = [(0, x) for x in old] + [(1, x) for x in new]
    up = list(range(len(every)))

    def top(i):
        while up[i] != i:
            up[i] = up[up[i]]
            i = up[i]
        return i
    mid = [(x.box[1] + x.box[3]) / 2 for _, x in every]
    far = max(ROOM, _NEAR * max((x.tall for _, x in every), default=0))
    order = sorted(range(len(every)), key=mid.__getitem__)
    for at, i in enumerate(order):
        a = every[i][1]
        for j in order[at + 1:]:
            if mid[j] - mid[i] > far:
                break
            b = every[j][1]
            if every[i][0] != every[j][0] and mid[j] - mid[i] <= max(ROOM, _NEAR * max(a.tall, b.tall)) and (
                    a.box[0] < b.box[2] + ROOM and b.box[0] < a.box[2] + ROOM):
                up[top(j)] = top(i)
    out: dict = {}
    for i, (side, x) in enumerate(every):
        out.setdefault(top(i), ([], []))[side].append(x)
    return list(out.values())


def _reach(a, pick):
    """For each pixel the smallest (or largest) value within ROOM pixels of it."""
    import numpy as np
    for ax in (0, 1):
        done = 0
        while done < ROOM:
            s = min(2 * done + 1, ROOM - done)
            out, (lo, hi) = a.copy(), ((slice(None, -s), slice(s, None)) if ax == 0 else
                                       ((slice(None), slice(None, -s)), (slice(None), slice(s, None))))
            pick(out[lo], a[hi], out=out[lo])
            pick(out[hi], a[lo], out=out[hi])
            a, done = out, done + s
        a = np.ascontiguousarray(a)
    return a


def _unlike(a, b):
    """How far each pixel of a is from every colour b has near it: 0 where b shows the same thing up to ROOM pixels away."""
    import numpy as np
    lo, hi = _reach(b, np.minimum), _reach(b, np.maximum)
    return np.maximum(np.where(a < lo, lo - a, 0), np.where(a > hi, a - hi, 0)).max(2)


def _around(lines: list, shape) -> tuple:
    a, b = min(x.box[0] for x in lines), min(x.box[1] for x in lines)
    c, d = max(x.box[2] for x in lines), max(x.box[3] for x in lines)
    return slice(max(0, int(b) - 2), min(shape[0], int(d) + 3)), slice(max(0, int(a) - 2), min(shape[1], int(c) + 3))


def _ink(image, lines: list):
    """(ground colour, ink colour, share of ink) where these lines stand."""
    import numpy as np
    part = image[_around(lines, image.shape)].reshape(-1, 3).astype(np.int16)
    if not len(part):
        return None
    ground = np.median(part, axis=0)
    away = np.abs(part - ground).max(1)
    far = away.max()
    if far < 24:
        return ground, ground, 0.0
    inked = away > far / 2
    return ground, part[inked].mean(0), float(inked.mean())


def _other_words(old: Counter, new: Counter) -> bool:
    """A figure may not change at all; of the letters a few may be read another way (two that are drawn as one)."""
    off = (old - new) + (new - old)
    return any(ch.isdigit() or ch in _MARKS for ch in off) or sum(off.values()) > max(2, 0.02 * sum(old.values()))


def _turned(old: list, new: list) -> bool:
    """Whether a figure came back with its digits in another order: 24% as 42%, 2026 as 6202. The count of the digits is the same then.
    Only a figure that stands in the place of the old one says so: figures move a little when their font is a wider one."""
    for f in old:
        a, b, c, d = f.box
        here = [(min(c, g.box[2]) - max(a, g.box[0]), g.text) for g in new if min(d, g.box[3]) - max(b, g.box[1]) > -ROOM and min(c, g.box[2]) - max(a, g.box[0]) > 0.4 * (c - a)]
        if here and f.text not in [t for _, t in here] and sorted(max(here)[1]) == sorted(f.text):
            return True
    return False


def _text_fault(a, b, off, groups: list) -> str:
    """What is wrong with the words of the new page: gone, other, size, place, colour, crowded; "" when nothing is.
    off: how unlike each pixel is, for the whole page, so that what stands beside the words has its room too."""
    import numpy as np
    width = a.shape[1]
    pairs = []
    for was, now in groups:
        if not was:                                   # words that didn't show: under a picture, or drawn as "invisible"
            if any(len(x.text) > 1 for x in now):
                return "other"
            continue
        if not now:
            i = _ink(a, was)
            if i and i[2]:                            # it could be seen
                return "gone"
            continue
        before, after = {ch for x in was for ch in x.text}, {ch for x in now for ch in x.text}
        if len(before & after) < 0.7 * len(before):
            return "other"
        same = []
        for x in was:                                 # the same line on both pages, where it came back in one piece
            twins = [y for y in now if y.text == x.text]
            if twins:
                same.append((x, min(twins, key=lambda y: abs(y.box[0] - x.box[0]) + abs(y.box[1] - x.box[1]))))
        pairs += same
        if len(same) < len(was) and len(was) + len(now) > 1:
            x, y = (Line((min(q.box[0] for q in g), min(q.box[1] for q in g), max(q.box[2] for q in g), max(q.box[3] for q in g)), "")
                    for g in (was, now))
            same.append((x, y))
        for x, y in same:
            w0, w1 = max(1.0, x.box[2] - x.box[0]), y.box[2] - y.box[0]
            h0, h1 = max(1.0, x.tall), y.tall
            if abs(h1 - h0) >= 3 and abs(w1 - w0) > ROOM and (h1 > 1.25 * h0 and w1 > 1.25 * w0 or h1 < 0.8 * h0 and w1 < 0.8 * w0):
                return "size"
            left, right = y.box[0] - x.box[0], y.box[2] - x.box[2]
            if min(abs(left), abs(right), abs(left + right) / 2) > 2 * ROOM or y.box[2] > width + 4 >= x.box[2] + 4:
                return "place"
        where = _around(was + now, a.shape)
        far = float((off[where] > 60).mean()) if off[where].size else 0.0
        if big := [x for x in was if x.tall > 60]:    # a word across the page: how much ink there is where no other words stand
            free = np.zeros(a.shape[:2], bool)
            free[_around(big, a.shape)] = True
            for x in was + now:
                if x.tall <= 60:
                    free[_around([x], a.shape)] = False
            if free.any():
                i, j = (float(np.abs(q[free].astype(np.int16) - np.median(q[free], axis=0)).max(1).mean()) for q in (a, b))
                if abs(i - j) > 8 and max(i, j) > 2.2 * min(i, j):
                    return "colour"
        if far > 0.08 and len(same) == len(was) and all(abs(p - q) <= ROOM for x, y in same for p, q in zip(x.box, y.box)):
            return "colour"                           # the same words in the same place must look the same
        if far > 0.02:                                # a wider font leaves some ink over, a covered line much of it
            i, j = _ink(a, was), _ink(b, now)
            if i and j and i[2] and (j[2] < 0.35 * i[2] or abs(i[0] - j[0]).max() > 60 or abs(i[1] - j[1]).max() > 110):
                return "colour"
            if i and j and not i[2] and j[2] and abs(j[0] - j[1]).max() > 60:
                return "colour"                       # pale words behind the text that came back dark
    return "crowded" if _crowded(pairs) else ""


def _crowded(pairs: list) -> bool:
    """Two lines run into each other that did not before: a font the computer lacks can be much wider."""
    import numpy as np
    if len(pairs) < 2:
        return False
    x, y = (np.array([p[k].box for p in pairs]) for k in (0, 1))

    def over(q):
        """How many pixels of its length each line shares with each other one of its height."""
        w = np.minimum(q[:, None, 2], q[None, :, 2]) - np.maximum(q[:, None, 0], q[None, :, 0])
        h = np.minimum(q[:, None, 3], q[None, :, 3]) - np.maximum(q[:, None, 1], q[None, :, 1])
        tall = np.minimum(q[:, None, 3] - q[:, None, 1], q[None, :, 3] - q[None, :, 1])
        return np.where(h > 0.5 * tall, np.maximum(w, 0), 0)
    was, now = over(x), over(y)
    np.fill_diagonal(now, 0)
    return bool(((now > ROOM) & (was < now / 2)).any())


_CODE = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9.,:/&_-]*[A-Za-z0-9])?")
_BRACKETS = str.maketrans(")]}»›", "([{«‹")


def _right_words(slide, page) -> tuple:
    """(whether anything was written, whether something is still wrong). LibreOffice gives the letters of an Arabic line as the shapes they are
    drawn with, which no search finds, and takes a figure or a Latin word in it from the right when the file was printed by a browser: 24% was 42%
    on the slide, EBITDA was ADTIBE. Every line is written again as pdf_arabic reads it on the page itself. The caller holds pdfium_lock.LOCK."""
    from meshpool_harness import pdf_arabic as A
    from pptx.oxml.ns import qn
    paras = [p for p in slide._element.iter(qn("a:p")) if A.ARABIC.search("".join(t.text or "" for t in p.iter(qn("a:t"))))]
    lines = [x.strip() for row in A.page_text(page).splitlines() for x in row.split(A.WIDE) if x.strip()] if paras else []
    if not lines:
        return False, False
    there = {w for x in lines for w in _CODE.findall(x)}
    words = {"".join(sorted(w)) for x in lines for w in x.split()}       # two joined letters may be read the other way round on the page
    wrong, loose = False, []
    for p in paras:
        ts = [t for t in p.iter(qn("a:t")) if t.text]
        parts = [_ordinary(t.text) for t in ts]
        found = _as_read(parts, lines)
        whole = "".join(found or parts)
        if found is None or any("".join(sorted(w)) not in words for w in whole.split()):      # a part of a line, cut in the middle of a word, or with a letter missing
            loose.append(p)
        elif len(found) == 1 and len(ts) > 1:         # its pieces stand in another order
            looks = {_dress(t.getparent()) for t in ts}
            wrong = wrong or len(looks) > 1
            parts = found + [""] * (len(ts) - 1) if len(looks) == 1 else parts
        else:
            parts = found
        for t, x in zip(ts, parts):
            t.text = x
        p.get_or_add_pPr().set("rtl", "1")            # else a Latin word cuts the line in two, and the halves change places
    left = _mended(slide, loose, lines) if loose else []
    for p in paras:
        for r in [r for r in p.findall(qn("a:r")) if not r.findtext(qn("a:t"))][:max(0, len(p.findall(qn("a:r"))) - 1)]:
            p.remove(r)
    said = ["".join(t.text or "" for t in p.iter(qn("a:t"))) for p in left]
    # what is still loose may have a letter read another way, but each figure and each Latin word has to be one of the page
    return True, wrong or any(w not in there for x in said for w in _CODE.findall(x)) or any(_cut(x, words, lines) for x in said)


def _cut(text: str, words: set, lines: list) -> bool:
    """Whether this is a piece of a word that stands alone: the start of one, its marks."""
    return any("".join(sorted(w)) not in words and any(w in x for x in lines) for w in text.split())


def _mended(slide, loose: list, lines: list) -> list:
    """A line that came in several boxes, cut in the middle of a word, or that lost a letter, is one line in one box again, in the words of the
    page. What is left over."""
    from pptx.oxml.ns import qn
    boxes = [(sh, sh._element.findall(f".//{qn('a:p')}")) for sh in slide.shapes if sh.has_text_frame]
    boxes = [(sh, ps[0]) for sh, ps in boxes if len(ps) == 1 and "".join(t.text or "" for t in ps[0].iter(qn("a:t"))).strip()]
    gone: list = []

    def text(p) -> str:
        return "".join(t.text or "" for t in p.iter(qn("a:t")))
    for sh, p in sorted(boxes, key=lambda x: -len(text(x[1]))):
        if not any(p is q for q in loose) or any(p is q for q in gone):
            continue
        row = [(o, q) for o, q in boxes if not any(q is g for g in gone) and
               min(sh.top + sh.height, o.top + o.height) - max(sh.top, o.top) > 0.5 * min(sh.height, o.height)]
        others = [x for x in row if x[1] is not p]
        some = [list(c) for k in range(len(others), -1, -1) for c in combinations(others, k)] if len(others) < 6 else [[]]
        for exact, take in [(True, c) for c in some] + [(False, c) for c in some]:      # with as many of the boxes as belong to it
            have = _signs_of(text(p) + "".join(text(q) for _, q in take))
            fit = [x for x in lines if (have == _signs_of(x) if exact else _nearly(have, _signs_of(x)))]
            runs = [t for q in (p, *(q for _, q in take)) for t in q.iter(qn("a:t")) if (t.text or "").strip()]
            if len(set(fit)) != 1 or len({_dress(t.getparent()) for t in runs}) > 1:
                continue
            for t in list(p.iter(qn("a:t"))):
                t.text = ""
            runs[0].text = fit[0]
            a, b = min(o.left for o, _ in ((sh, p), *take)), max(o.left + o.width for o, _ in ((sh, p), *take))
            sh.left, sh.width = a, b - a
            for o, q in take:
                o._element.getparent().remove(o._element)
                gone.append(q)
            gone.append(p)
            break
    return [p for p in loose if not any(p is g for g in gone)]


def _signs_of(text: str) -> Counter:
    return Counter(ch for ch in text.translate(_BRACKETS) if not ch.isspace() and not unicodedata.combining(ch))


def _nearly(have: Counter, line: Counter) -> bool:
    """All of a line but a letter or two that the file has no name for; its figures and Latin letters are all there."""
    lost = line - have
    return bool(have) and not have - line and sum(lost.values()) <= min(2, 0.1 * sum(line.values())) and not any(ch.isascii() for ch in lost)


def _dress(run) -> str:
    """How a run looks, without its typefaces: those go by the letter."""
    from lxml import etree
    from pptx.oxml.ns import qn
    r = run.find(qn("a:rPr"))
    return "" if r is None else str(sorted((k, v) for k, v in r.attrib.items() if k in ("sz", "b", "i", "u", "strike", "baseline"))) + "".join(
        etree.tostring(x, encoding="unicode") for x in r if x.tag not in (qn("a:latin"), qn("a:ea"), qn("a:cs"), qn("a:sym")))


def _ordinary(text: str) -> str:
    """Arabic letters as they are typed, not as they are drawn. Everything else stays what it is."""
    return "".join(unicodedata.normalize("NFKC", ch).strip() if "\ufb50" <= ch <= "\ufdfb" or "\ufe70" <= ch <= "\ufefc" else ch for ch in text)


def _as_read(parts: list, lines: list) -> list | None:
    """The words of these runs in the order they are read on the page: a text for each run, or one text when the runs stand in another order.
    None when no line has just these letters, or two have them in another order."""
    def signs(text: str) -> list:
        return [(i, ch) for i, ch in enumerate(text.translate(_BRACKETS)) if not ch.isspace() and not unicodedata.combining(ch)]
    want = [Counter(ch for _, ch in signs(x)) for x in parts]
    whole = sum(want, Counter())
    n = sum(whole.values())
    if not n:
        return None
    found: dict = {}
    for line in lines:
        at = signs(line)
        for k in range(len(at) - n + 1):
            if Counter(ch for _, ch in at[k:k + n]) == whole:
                ends = [i for i, _ in at[k:k + n]] + [at[k + n][0] if k + n < len(at) else len(line)]
                found.setdefault(line[ends[0]:ends[-1]].strip(), (n == len(at), line, ends))
    if any(full for full, *_ in found.values()):
        found = {text: x for text, x in found.items() if x[0]}
    if len(found) != 1:
        return None
    (text, (_, line, ends)), = found.items()
    out, k = [], 0
    for x in want:
        m = sum(x.values())
        piece = line[ends[k]:ends[k + m]]
        if Counter(ch for _, ch in signs(piece)) != x:
            return [text]
        own = "" if _CODE.search(piece) else parts[len(out)].strip()      # Arabic letters came in their order
        out.append(piece.replace(piece.strip(), own) if own else piece)
        k += m
    out[-1] = out[-1].rstrip()
    return out


def compare(old: Drawn, new: Drawn) -> str:
    """Why the new page is not the old one, in a word, or "" when a person would call them the same. Room is given for what
    LibreOffice always does: everything a little lower, a missing font drawn in another one, thinner or wider."""
    import numpy as np
    a, b = np.asarray(old.image), np.asarray(new.image)
    if a.shape != b.shape:
        new = Drawn(new.image.resize(old.image.size), new.lines, signs=new.signs, figures=new.figures)
        b = np.asarray(new.image)
    groups = _groups(old.lines, new.lines)
    off = np.maximum(_unlike(a, b), _unlike(b, a))
    if fault := _text_fault(a, b, off, groups) or ("other" if _other_words(old.signs, new.signs) or _turned(old.figures, new.figures) else ""):
        return fault
    for was, now in groups:                           # letters are judged above, by what they say, their size and colour
        off[_around(was + now, off.shape)] = 0
    k = 24
    h, w = (off.shape[0] // k) * k, (off.shape[1] // k) * k
    tiles = off[:h, :w].reshape(h // k, k, w // k, k)
    strong = (tiles > 60).sum((1, 3))
    if strong.max(initial=0) >= 60 or (off > 40).sum() > 0.008 * off.size:
        return "look"                                 # a hole, a black box, a corner that was round, seams across the page
    return "look" if ((tiles > 8).sum((1, 3)) > k * k / 2).sum() >= 3 else ""      # a pale panel that is gone


# ---------------------------------------------------------------- see-through things
def _sheer_of(doc, page, fit: Fit) -> list:
    """[(kind, box on the slide in points from its lower left, how much of the fill shows, of the line, colour, letters)] of what is
    see-through on a page: by itself, or by the group it stands in."""
    import ctypes

    import numpy as np
    import pypdfium2.raw as raw

    from meshpool_harness import pdfium_lock as PL
    from meshpool_harness.deck_add import _said

    def shows(o, line=False) -> tuple:
        c = [ctypes.c_uint() for _ in range(4)]
        ok = (raw.FPDFPageObj_GetStrokeColor if line else raw.FPDFPageObj_GetFillColor)(o.raw, *c)
        return (c[3].value / 255, "".join(f"{x.value:02X}" for x in c[:3])) if ok else (1.0, "")

    def picture(o) -> float:
        """PDFium doesn't tell this for a picture: drawn as it is, against drawn in full. The change stays in this one reading of the page."""
        def top() -> int:
            made = raw.FPDFImageObj_GetRenderedBitmap(doc.raw, page.raw, o.raw)
            if not made:
                return 0
            try:                                      # not by pypdfium2's PdfBitmap: that frees it once more, whenever Python tidies up
                if raw.FPDFBitmap_GetFormat(made) != raw.FPDFBitmap_BGRA:
                    return 255
                size = raw.FPDFBitmap_GetStride(made) * raw.FPDFBitmap_GetHeight(made)
                data = ctypes.cast(raw.FPDFBitmap_GetBuffer(made), ctypes.POINTER(ctypes.c_uint8))
                return int(np.ctypeslib.as_array(data, (size,))[3::4].max(initial=0))
            finally:
                raw.FPDFBitmap_Destroy(made)
        now = top()
        raw.FPDFPageObj_SetFillColor(o.raw, 0, 0, 0, 255)
        full = top()
        return now / full if full else 1.0
    kinds = {raw.FPDF_PAGEOBJ_PATH: "path", raw.FPDF_PAGEOBJ_IMAGE: "pic", raw.FPDF_PAGEOBJ_TEXT: "text"}
    out, groups, tp = [], {}, None
    try:
        for at, o in enumerate(page.get_objects(max_depth=6)):
            if at > 5000:
                break
            up = getattr(o, "container", None)
            group = groups.get(ctypes.cast(up.raw, ctypes.c_void_p).value, 1.0) if up is not None else 1.0
            own = bool(raw.FPDFPageObj_HasTransparency(o.raw))
            if o.type == raw.FPDF_PAGEOBJ_FORM:
                groups[ctypes.cast(o.raw, ctypes.c_void_p).value] = group * (shows(o)[0] if own else 1.0)
            elif o.type in kinds and (own or group < 1):
                fill, colour = shows(o) if o.type != raw.FPDF_PAGEOBJ_IMAGE else (picture(o) if own else 1.0, "")
                line = shows(o, True)[0] if o.type == raw.FPDF_PAGEOBJ_PATH else 1.0
                if abs(fill - group) > 0.01:          # else it only has what it stands in: a form that is no group hands its own down
                    fill, line = fill * group, line * group
                if min(fill, line) < 0.995:
                    if o.type == raw.FPDF_PAGEOBJ_TEXT and tp is None:
                        tp = page.get_textpage()
                    out.append((kinds[o.type], fit.put(PL.obj_bounds(o)), fill, line, colour, _letters(_said(o, tp)) if o.type == raw.FPDF_PAGEOBJ_TEXT else ""))
    finally:
        if tp is not None:
            tp.close()
    return out


def _sheer(slide, things: list, high: float) -> bool:
    """LibreOffice draws a see-through picture, word or group in full: a pale mark behind the text comes back as a solid one, a soft
    shadow as a black bar. Say on the shape how much of it shows, as the PDF does. Whether it was the right shape is seen when the
    pages are compared."""
    from lxml import etree
    from pptx.oxml.ns import qn

    def say_it(fill, share: float) -> None:
        for c in fill.iter(qn("a:srgbClr")) if fill is not None else ():
            for old in c.findall(qn("a:alpha")):
                c.remove(old)
            etree.SubElement(c, qn("a:alpha")).set("val", str(round(share * 100_000)))
    left, done = [], False
    for sh in slide.shapes:
        el = sh._element
        if None in (sh.left, sh.top, sh.width, sh.height):
            continue
        a, b, c, d = (v / 12700 for v in (sh.left, sh.top, sh.left + sh.width, sh.top + sh.height))
        kind = "pic" if el.tag == qn("p:pic") else "text" if sh.has_text_frame and sh.text_frame.text.strip() else "path"
        left.append((el, kind, (a, high - d, c, high - b)))
    for kind, box, fill, line, colour, letters in things:
        if kind == "text":
            continue
        fits = []
        for k, (el, what, at) in enumerate(left):
            far = max(abs(p - q) for p, q in zip(at, box))
            pr = el.find(qn("p:spPr"))
            own = pr.find(f"{qn('a:solidFill')}/{qn('a:srgbClr')}") if pr is not None else None
            if what == kind and far <= 4 and (kind == "pic" or own is None or not colour or own.get("val", "").upper() == colour):
                fits.append((far, k))
        if not fits:
            continue
        el = left.pop(min(fits)[1])[0]
        done = True
        if kind == "pic":
            blip = el.find(f"{qn('p:blipFill')}/{qn('a:blip')}")
            for old in blip.findall(qn("a:alphaModFix")):
                blip.remove(old)
            blip.insert(0, blip.makeelement(qn("a:alphaModFix"), {"amt": str(round(fill * 100_000))}))
            continue
        pr = el.find(qn("p:spPr"))
        for tag in ("a:solidFill", "a:gradFill"):
            say_it(pr.find(qn(tag)), fill)
        say_it(pr.find(qn("a:ln")), line)
    words: dict = {}
    for kind, box, fill, _, colour, letters in things:
        if kind == "text" and letters:
            words.setdefault((colour, round(fill, 3)), []).append((box, letters))
    for (colour, fill), said in words.items():
        whole = "".join(x for _, x in said)
        for el, what, at in left:
            if what != "text" or not any(at[0] < b[2] and b[0] < at[2] and at[1] < b[3] and b[1] < at[3] for b, _ in said):
                continue
            for r in el.iter(qn("a:r")):
                mine, pr = _letters(r.find(qn("a:t")).text or ""), r.find(qn("a:rPr"))
                own = pr.find(f"{qn('a:solidFill')}/{qn('a:srgbClr')}") if pr is not None else None
                if mine and mine in whole and own is not None and own.get("val", "").upper() == colour:
                    say_it(pr.find(qn("a:solidFill")), fill)
                    done = True
    return done


# ---------------------------------------------------------------- letters nobody can name
def _font_blind(font) -> bool:
    """A font whose letters are only numbers in this file: copied out, "Revenue" is "5HYHQXH" or nothing, and that is
    what LibreOffice would write on the slide."""
    kind, code = font.get("/Subtype"), font.get("/Encoding")
    if "/ToUnicode" in font:
        return False
    return kind == "/Type0" and str(code) in ("/Identity-H", "/Identity-V") or (
        kind == "/TrueType" and code is None and int(font.get("/FirstChar", 32)) < 32)      # letters numbered 1, 2, 3 ...


def _blind(thing, deep: int = 0) -> bool:
    """Whether a page (or a drawing inside it) writes with such a font."""
    try:
        have = thing["/Resources"].get_object() if "/Resources" in thing else {}
        fonts = have["/Font"].get_object() if "/Font" in have else {}
        bad = {name for name, f in fonts.items() if _font_blind(f.get_object())} if fonts else set()
        if bad:
            body = thing.get_contents().get_data() if hasattr(thing, "get_contents") else thing.get_data()
            if bad & {"/" + n.decode("latin-1") for n in re.findall(rb"/([^\s/<>\[\]()]+)\s+[-\d.]+\s+Tf", body)}:
                return True
        inner = have["/XObject"].get_object() if deep < 3 and "/XObject" in have else {}
        return any(x.get("/Subtype") == "/Form" and _blind(x, deep + 1) for x in (v.get_object() for v in inner.values()))
    except Exception as e:  # noqa: BLE001 - a page pypdf can't take apart is judged by its picture alone
        _note(e, "pdf_deck._blind")
        return False


# ---------------------------------------------------------------- LibreOffice
def _note(e, where: str) -> None:
    from meshpool_harness.docread import swallowed
    swallowed(e, where)


def _waiting(work, go_on):
    """work() in a thread of its own, so that a Stop ends the wait at once: 200 slides keep LibreOffice busy for a quarter of a
    minute. What it was doing then ends by itself, in a folder that is gone."""
    got: dict = {}

    def run():
        try:
            got["made"] = work()
        except BaseException as e:  # noqa: BLE001 - raised again below, on the caller's thread
            got["error"] = e
    t = threading.Thread(target=run, daemon=True, name="pdf-deck-office")
    t.start()
    while t.is_alive():
        t.join(0.2)
        go_on()
    if "error" in got:
        raise got["error"]
    return got["made"]


def _office(src: Path, to: str, infilter: str = "", ends: float | None = None, exe: str | None = None) -> Path:
    """One conversion beside src: in the LibreOffice that is kept running, else in a run of its own."""
    import subprocess

    from meshpool_harness import lo_run, lo_session, office_runtime
    exe = exe or office_runtime.find_soffice()
    if not exe:
        raise DeckError(say("convert.no_office", "The PDF was not turned into slides: that needs LibreOffice, which this copy of meshpool can't find. "
                            "Reinstall meshpool, or open the PDF in PowerPoint."))
    ends = ends or time.monotonic() + LIMIT_S
    out = src.parent / to
    out.mkdir(exist_ok=True)
    slow = say("convert.slow", "The PDF was not turned into slides, because it took too long and was stopped. Try once more, or split a long PDF.")
    if ends - time.monotonic() < 5:
        raise DeckError(slow, again=True)
    made = lo_session.convert(exe, str(src), to, str(out), ends - time.monotonic(), infilter=infilter)
    if made is not None:
        return Path(made)
    if ends - time.monotonic() < 15:
        raise DeckError(slow, again=True)
    with tempfile.TemporaryDirectory(prefix="meshpool-lo-convert-") as profile:
        try:
            r = lo_run.run_soffice([exe, f"-env:UserInstallation={Path(profile).as_uri()}", "--headless",
                                    *([f"--infilter={infilter}"] if infilter else []), "--convert-to", to, "--outdir", str(out), str(src)],
                                   ends - time.monotonic())
        except subprocess.TimeoutExpired:
            raise DeckError(slow, again=True) from None
    made = out / f"{src.stem}.{to}"
    if r.returncode or not made.is_file():
        why = lo_run.failure_reason(r.returncode, r.stderr or r.stdout or "", exe).replace(str(src), "the PDF")
        _note(RuntimeError(why), "pdf_deck._office")
        raise DeckError(say("convert.failed", "The PDF was not turned into slides: LibreOffice could not read its pages."), again=True)
    return made


def _import(pdf: Path, out: Path, ends: float | None = None, exe: str | None = None) -> Path:
    """The pages as slides, straight from LibreOffice."""
    made = _office(Path(pdf), "pptx", _INFILTER, ends, exe)
    if Path(made) != Path(out):
        os.replace(made, out)
    return Path(out)


def _drawn(deck: Path, ends: float | None = None, exe: str | None = None) -> Path:
    """The slides as a PDF, to be compared with the first one."""
    return _office(deck, "pdf", "", ends, exe)


# ---------------------------------------------------------------- the whole way
@dataclass
class Made:
    path: Path
    pages: int
    pictures: list                                    # pages (from 1) that are a picture of the original, because they came out badly
    scans: list                                       # pages that hold only a picture in the PDF
    wordless: list                                    # pages without text: their words, if any, are drawn as curves
    unsure: list                                      # pages nobody compared: no time left, or the new deck could not be drawn
    said: Said
    faults: dict = field(default_factory=dict)        # page -> why, for the log and the tests
    loose: bytes = b""                                # when some slides are pictures: the deck before, its pages still in pieces (deck_add.put)


def _pages(numbers: list) -> str:
    """2, 5 and 7 to 12, written so that it reads in any language: 2, 5, 7-12."""
    runs: list = []
    for n in numbers:
        if runs and runs[-1][1] == n - 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    return ", ".join(str(a) if a == b else f"{a}, {b}" if b == a + 1 else f"{a}-{b}" for a, b in runs)


def _words(n: int, pictures: list, scans: list, wordless: list, unsure: list) -> Said:
    out = []
    if len(pictures) + len(set(scans) - set(pictures)) < n:
        out.append(say("convert.pdf_deck", "Any charts and tables are now plain shapes, and titles are ordinary text boxes, not title placeholders."))
    if pictures and len(pictures) == n and n > 1:
        out.append(say("convert.pdf_all_bad", "No page came out well, so every slide is a picture of the original page and can't be edited."))
    elif len(pictures) == 1:
        out.append(say("convert.pdf_bad_one", f"Page {pictures[0]} did not come out well, so its slide is a picture of the original page and can't "
                       "be edited.", page=pictures[0]))
    elif pictures:
        out.append(say("convert.pdf_bad", "These pages did not come out well, so their slides are pictures of the original pages and can't be edited: "
                       f"{_pages(pictures)}.", pages=_pages(pictures)))
    if scans and len(scans) == n:
        out.append(say("convert.pdf_scans_all", "Every page of the PDF is only a picture, so the slides are pictures too and their text can't be edited."))
    elif scans:
        out.append(say("convert.pdf_scans", f"These pages are only a picture in the PDF, and stay one: {_pages(scans)}.", pages=_pages(scans)))
    if wordless:
        out.append(say("convert.pdf_wordless", f"No text was found on these pages, so any words on them are shapes and can't be edited as text: {_pages(wordless)}.",
                       pages=_pages(wordless)))
    if unsure and len(unsure) == n:
        out.append(say("convert.pdf_unsure_all", "The slides could not be compared with the PDF, so look through them before you use them."))
    elif unsure:
        out.append(say("convert.pdf_unsure", f"There was no time to compare these pages with the PDF, so look at them before you use them: {_pages(unsure)}.",
                       pages=_pages(unsure)))
    return join(" ", out)


def _picture_of(page, fit: Fit, size):
    """(file, left, bottom, width, height in points): the page as a reader shows it, sharp enough for a big screen."""
    from meshpool_harness import pdfium_lock as PL
    w, h = page.get_width(), page.get_height()
    im = PL.page_image(page, scale=SHARP / max(w, h))
    png, jpg = io.BytesIO(), io.BytesIO()
    im.save(png, "PNG")
    if png.tell() > 1_500_000:                        # a photo: a JPEG shows the same in a tenth of the size
        im.save(jpg, "JPEG", quality=92, subsampling=0)
    best = jpg if 0 < jpg.tell() < png.tell() else png
    best.seek(0)
    return best, fit.dx, fit.dy, w * fit.scale, h * fit.scale


def _as_picture(slide, prs, picture, name: str) -> None:
    from pptx.dml.color import RGBColor
    from pptx.oxml.ns import qn
    data, x, y, w, h = picture
    for shape in list(slide.shapes):
        shape._element.getparent().remove(shape._element)
    used = {v for e in slide._element.iter() for v in e.attrib.values() if v.startswith("rId")}
    for rid, rel in list(slide.part.rels.items()):    # the pictures of the page that came out badly go too
        if rel.reltype.endswith("/image") and rid not in used:
            slide.part.rels.pop(rid)
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = RGBColor(255, 255, 255)
    W, H = prs.slide_width, prs.slide_height
    k = 12700
    shape = slide.shapes.add_picture(data, max(0, round(x * k)), max(0, round(H - (y + h) * k)), min(W, round(w * k)), min(H, round(h * k)))
    shape._element.find(".//" + qn("p:cNvPr")).set("descr", name)


def make(pdf, out, exe: str | None = None, ends: float | None = None, stopped=lambda: False) -> Made:
    """The PDF as a deck at `out`. Raises DeckError with one plain sentence; then there is no file at `out` that was not there
    before. stopped() is asked between the steps."""
    pdf, out = Path(pdf), Path(out)
    ends = ends or time.monotonic() + LIMIT_S

    def go_on():
        if stopped():
            raise DeckError(say("convert.stopped", "Stopped, so no deck was made from the PDF."))
    from meshpool_harness.docread import MORE
    try:
        with open(pdf, "rb") as fh:
            fh.read(1)
        trouble = MORE._pdf_trouble(pdf)
    except OSError as e:
        _note(e, "pdf_deck.make")
        trouble = say("convert.unreadable", f"{pdf.name} could not be read. Check that it is still there and that you are allowed to open it.", name=pdf.name)
    if trouble:
        raise DeckError(trouble)
    part = out.with_name(f".{out.stem[:80]}.{os.getpid()}.{threading.get_ident()}.part{out.suffix}")
    try:
        with tempfile.TemporaryDirectory(prefix="meshpool-pdf-deck-", ignore_cleanup_errors=True) as tmp:
            made = _make(pdf, Path(tmp), exe, ends, go_on)
            go_on()
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(made.path, part)
            os.replace(part, out)                     # whole, or not there
            made.path = out
            return made
    except OSError as e:
        _note(e, "pdf_deck.make")
        raise DeckError(say("convert.no_room", f"The deck was not saved: {out.name} could not be written. Check that the disk is not full, that the folder can "
                            "be written to and that the file is not open in another program.", name=out.name)) from None
    finally:
        part.unlink(missing_ok=True)


def _upright(src: Path) -> None:
    """The copy with the pages turned that show their words upside down or on their side: the slides were made that way too."""
    from pypdf import PdfReader, PdfWriter

    from meshpool_harness import pdfium_lock as PL
    from meshpool_harness.docfigures import _turn
    turns = {}
    with PL.document(src) as doc:
        for i in range(len(doc)):
            page = doc[i]
            try:
                turns[i] = _turn(page)
            finally:
                page.close()
    PL.release(src)
    if any(turns.values()):
        w = PdfWriter(clone_from=PdfReader(str(src)))
        for i, turn in turns.items():
            if turn:
                w.pages[i].rotate(turn)
        with open(src, "wb") as fh:
            w.write(fh)


def _make(pdf: Path, tmp: Path, exe, ends: float, go_on) -> Made:
    from pptx import Presentation

    from meshpool_harness import pdfium_lock as PL
    src = tmp / "slides.pdf"                          # a copy: the file may change, and the PDF of the person is only read
    shutil.copyfile(pdf, src)
    try:
        _upright(src)
    except Exception as e:  # noqa: BLE001 - then the slides lie as the pages do
        _note(e, "pdf_deck._upright")
    try:
        doc = PL.checkout(src)
    except Exception as e:  # noqa: BLE001 - pypdf can open it and PDFium can't: nothing to compare with
        _note(e, "pdf_deck._make")
        from meshpool_harness.docread import MORE
        raise DeckError(MORE.damaged(pdf)) from None
    try:
        with PL.LOCK:
            shown, boxes = [], []
            for i in range(len(doc)):
                page = doc[i]
                try:
                    shown.append(_shown(page))
                    boxes.append(tuple(map(float, page.get_mediabox())))
                finally:
                    page.close()
        size, fits = _fits(shown)
        feed = src
        if not all(_plain(f, b, size) for f, b in zip(fits, boxes)) or _sealed(src):
            try:
                feed = _one_size(src, tmp / "even.pdf", size, fits)
            except Exception as e:  # noqa: BLE001 - LibreOffice takes the pages as they are, and the comparison says what came of it
                _note(e, "pdf_deck._one_size")
        go_on()
        deck = _waiting(lambda: _import(feed, tmp / "deck.pptx", ends, exe), go_on)
        go_on()
        prs = Presentation(str(deck))
        n = len(shown)
        if len(prs.slides) != n:
            raise DeckError(say("convert.failed", "The PDF was not turned into slides: LibreOffice could not read its pages."), again=True)
        see, turned = False, set()
        for i, slide in enumerate(prs.slides):
            go_on()
            try:
                with PL.LOCK:
                    page = doc[i]
                    try:
                        try:
                            written, wrong = _right_words(slide, page)
                            see = written or see
                            turned |= {i + 1} if wrong else set()
                        except Exception as e:  # noqa: BLE001 - then compare() finds what is turned
                            _note(e, "pdf_deck._right_words")
                        things = _sheer_of(doc, page, fits[i])
                    finally:
                        page.close()
                see = things and _sheer(slide, things, size[1]) or see
            except Exception as e:  # noqa: BLE001 - then the page is compared as it came
                _note(e, "pdf_deck._sheer")
        if see:
            prs.save(str(deck))
        drawn = None
        try:
            drawn = _waiting(lambda: _drawn(deck, ends, exe), go_on)
        except DeckError as e:
            if e.said_key == "convert.stopped":
                raise
            _note(e, "pdf_deck.draw")
        faults, scans, wordless, unsure = _look(src, doc, drawn, fits, size, ends, go_on, list(prs.slides), turned)
        loose = io.BytesIO()
        if faults:
            prs.save(loose)
        for i, slide in enumerate(prs.slides):
            if i + 1 in faults:
                go_on()
                with PL.LOCK:
                    page = doc[i]
                    try:
                        picture = _picture_of(page, fits[i], size)
                    finally:
                        page.close()
                _as_picture(slide, prs, picture, f"Page {i + 1} of {pdf.name}")
        prs.save(str(deck))
        from meshpool_harness.deck_add import tidy
        tidy(deck)                                       # nothing past the edge, one number for each shape: else the end of the turn finds faults in it
        bad = sorted(faults)
        return Made(deck, n, bad, scans, wordless, unsure, _words(n, bad, scans, wordless, unsure), faults, loose.getvalue())
    finally:
        PL.checkin(doc)
        for x in tmp.glob("**/*.pdf"):
            PL.release(x)


def _sealed(pdf: Path) -> bool:
    """Protected against changes, though it opens without a password: LibreOffice asks for one."""
    from meshpool_harness import pdfium_lock as PL
    try:
        with PL.reader(pdf) as r:
            return bool(r.is_encrypted)
    except Exception as e:  # noqa: BLE001
        _note(e, "pdf_deck._sealed")
        return False


UNREAD = "letters"                                    # p:cSld name of a slide whose words nobody can read


def _only_good(slide, old: Drawn, now: Drawn) -> None:
    """Take off a slide that came out badly the pictures and shapes that don't look as on the page. A new slide takes the rest for its look."""
    import numpy as np
    a, b = np.asarray(old.image), np.asarray(now.image)
    if a.shape != b.shape:
        b = np.asarray(now.image.resize(old.image.size))
    off = np.maximum(_unlike(a, b), _unlike(b, a)) > 24
    words = np.zeros(off.shape, bool)
    for x in [*old.lines, *now.lines]:
        words[_around([x], off.shape)] = True
    k = off.shape[1] / slide.part.package.presentation_part.presentation.slide_width
    for sh in list(slide.shapes):
        if sh.has_text_frame and sh.text_frame.text.strip() or None in (sh.left, sh.top, sh.width, sh.height):
            continue
        at = (slice(max(0, int(sh.top * k) - 1), int((sh.top + sh.height) * k) + 2), slice(max(0, int(sh.left * k) - 1), int((sh.left + sh.width) * k) + 2))
        if (free := ~words[at]).any() and off[at][free].mean() > 0.1:
            sh._element.getparent().remove(sh._element)


def _look(src: Path, doc, drawn: Path | None, fits: list, size, ends: float, go_on, slides=(), turned=frozenset()) -> tuple:
    """({page: why it is bad}, [pages that are only a picture], [pages without text], [pages not compared]). turned: the pages whose words are known
    to be wrong."""
    from meshpool_harness import pdfium_lock as PL
    n = len(fits)
    faults, scans, wordless, blind = {}, [], [], set()
    try:
        with PL.reader(src) as r:
            blind = {i + 1 for i, page in enumerate(r.pages) if _blind(page)}
    except Exception as e:  # noqa: BLE001 - the pictures are compared all the same
        _note(e, "pdf_deck._look")
    new = None
    if drawn is not None:
        try:
            new = PL.checkout(drawn)
        except Exception as e:  # noqa: BLE001
            _note(e, "pdf_deck._look")
    unsure = []
    try:
        with PL.LOCK:
            there = new is not None and len(new) == n
        for i in range(n):
            go_on()
            if not there or time.monotonic() > ends:
                unsure.append(i + 1)
                if i + 1 in blind:
                    faults[i + 1] = "letters"
                elif i + 1 in turned:
                    faults[i + 1] = "other"
                continue
            with PL.LOCK:
                pages = doc[i], new[i]
                try:
                    now_size, now_fit = _fits([_shown(pages[1])])
                    old, now = _draw(pages[0], fits[i], size), _draw(pages[1], now_fit[0], now_size)
                finally:
                    for p in pages:
                        p.close()
            if old.only_picture:
                scans.append(i + 1)
            if old.wordless:
                wordless.append(i + 1)
            if why := "letters" if i + 1 in blind else "other" if i + 1 in turned else compare(old, now):
                faults[i + 1] = why
                if i < len(slides):
                    if why == "letters":
                        slides[i]._element.cSld.set("name", UNREAD)
                    _only_good(slides[i], old, now)
    finally:
        if new is not None:
            PL.checkin(new)
    return faults, *([p for p in pages if p not in faults] for pages in (scans, wordless, unsure))


def to_deck(pdf, out, **how) -> Said:
    return make(pdf, out, **how).said
