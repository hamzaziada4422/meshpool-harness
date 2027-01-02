"""Where a PDF page holds a figure: a picture, or a chart drawn with lines and bars.

A chart that PowerPoint, Excel or LibreOffice exports is no picture: it is a few dozen bars or one bent line. Counting drawing
commands missed all of them and took a table with many rules for one. So the shapes are looked at: bars that stand on one line
and differ in height, a line that goes on to the right and up and down over an axis, slices of one circle, scattered marks, a
drawing with many curves. Rules, boxes, shaded rows, marked words and a letterhead that comes back on every page are no figure.

    figures(doc, most) -> [(0-based page, what it is, the page's text)]
"""
from __future__ import annotations

import ctypes
import math
from dataclasses import dataclass, field

MOST_SHAPES = 4000                    # shapes read on one page, and points of them: a map has a hundred thousand
MOST_POINTS = 30_000
PICTURE = "a picture (a chart, diagram or photo)"
DRAWING = "a drawing (probably a chart or diagram)"


@dataclass
class Shape:
    box: tuple                        # left, bottom, right, top, in points on the page
    points: list = field(default_factory=list)      # where its lines and curves end
    curves: int = 0
    slanted: int = 0                  # lines that are neither level nor upright
    filled: bool = False              # with a colour other than white
    arcs: list = field(default_factory=list)        # start, middle and end of its first curves

    w = property(lambda s: s.box[2] - s.box[0])
    h = property(lambda s: s.box[3] - s.box[1])


@dataclass
class Page:
    w: float
    h: float
    text: str = ""
    lines: list = field(default_factory=list)       # the boxes of its runs of text
    paths: list = field(default_factory=list)
    images: list = field(default_factory=list)      # (box, a key that is the same for the same picture)
    hidden: bool = False              # text that is not drawn: the layer a scanner lays under its picture


def _by(m, n):
    """m, then n: the place of a form's shape on the page."""
    a, b, c, d, e, f = m
    g, h, i, j, k, o = n
    return (a * g + b * i, a * h + b * j, c * g + d * i, c * h + d * j, e * g + f * i + k, e * h + f * j + o)


def _box(points) -> tuple:
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return (min(xs), min(ys), max(xs), max(ys))


def _path(raw, o, m) -> list[Shape]:
    """The shapes of one drawing command, each where the pen is set down: Excel draws all the bars of a series in one go."""
    x, y = ctypes.c_float(), ctypes.c_float()
    parts, pts, bend = [], [], []
    for i in range(min(raw.FPDFPath_CountSegments(o), MOST_POINTS)):
        s = raw.FPDFPath_GetPathSegment(o, i)
        kind = raw.FPDFPathSegment_GetType(s)
        raw.FPDFPathSegment_GetPoint(s, x, y)
        p = (x.value * m[0] + y.value * m[2] + m[4], x.value * m[1] + y.value * m[3] + m[5])
        if kind == raw.FPDF_SEGMENT_BEZIERTO:         # two points that pull the curve, then its end
            bend.append(p)
            if len(bend) < 3:
                continue
            (a, b, _), bend = bend, []
        if kind == raw.FPDF_SEGMENT_MOVETO or not parts:
            pts = [p]
            parts.append([pts, 0, 0, []])
            continue
        if kind == raw.FPDF_SEGMENT_BEZIERTO:
            parts[-1][1] += 1
            if len(parts[-1][3]) < 24:
                parts[-1][3].append((pts[-1], tuple((pts[-1][k] + 3 * a[k] + 3 * b[k] + p[k]) / 8 for k in (0, 1)), p))
        elif abs(p[0] - pts[-1][0]) > 1 and abs(p[1] - pts[-1][1]) > 1:
            parts[-1][2] += 1
        pts.append(p)
    how, stroke = ctypes.c_int(), ctypes.c_int()
    raw.FPDFPath_GetDrawMode(o, how, stroke)
    c = [ctypes.c_uint() for _ in range(4)]
    seen = not raw.FPDFPageObj_GetFillColor(o, *c) or (c[3].value > 20 and min(v.value for v in c[:3]) < 250)
    return [Shape(_box(q), q, curves, slanted, bool(how.value) and seen, arcs) for q, curves, slanted, arcs in parts if len(q) > 1]


def _walk(raw, parent, count, get, m, depth, page: Page, left: list) -> None:
    for i in range(count(parent)):
        if left[0] <= 0 or left[1] <= 0:
            return
        left[0] -= 1
        o = get(parent, i)
        kind = raw.FPDFPageObj_GetType(o)
        own = raw.FS_MATRIX()
        raw.FPDFPageObj_GetMatrix(o, own)
        at = _by((own.a, own.b, own.c, own.d, own.e, own.f), m)
        if kind == raw.FPDF_PAGEOBJ_FORM:
            if depth < 4:
                _walk(raw, o, raw.FPDFFormObj_CountObjects, raw.FPDFFormObj_GetObject, at, depth + 1, page, left)
        elif kind == raw.FPDF_PAGEOBJ_PATH:
            got = _path(raw, o, at)
            left[1] -= sum(len(s.points) for s in got)
            page.paths += got
        elif kind == raw.FPDF_PAGEOBJ_IMAGE:
            box = _box([(at[4] + x * at[0] + y * at[2], at[5] + x * at[1] + y * at[3]) for x in (0, 1) for y in (0, 1)])
            w, h = ctypes.c_uint(), ctypes.c_uint()
            raw.FPDFImageObj_GetImagePixelSize(o, w, h)
            if w.value >= 8 and h.value >= 8 and w.value * h.value >= 2000:       # smaller: a shade or a rule kept as a picture
                size = raw.FPDFImageObj_GetImageDataRaw(o, None, 0)
                page.images.append((box, (*(round(v / 3) for v in box), w.value, h.value, size)))
        elif kind == raw.FPDF_PAGEOBJ_TEXT and not page.hidden:
            page.hidden = raw.FPDFTextObj_GetTextRenderMode(o) == raw.FPDF_TEXTRENDERMODE_INVISIBLE


def read(page) -> Page:
    """The shapes of an open PDFium page (the caller holds the lock)."""
    import pypdfium2.raw as raw
    w, h = page.get_size()
    if page.get_rotation() in (90, 270):              # the shapes lie as they were drawn, not as the page is shown
        w, h = h, w
    out = Page(float(w) or 1.0, float(h) or 1.0)
    tp = page.get_textpage()
    try:
        out.text = tp.get_text_range() or ""
        out.lines = [tp.get_rect(i) for i in range(min(tp.count_rects(), 2000))]
    finally:
        tp.close()
    _walk(raw, page.raw, raw.FPDFPage_CountObjects, raw.FPDFPage_GetObject, (1, 0, 0, 1, 0, 0), 0, out, [MOST_SHAPES, MOST_POINTS])
    return out


# ---------- charts -----------------------------------------------------------------------------------------------------
def _groups(items, key, near: float) -> list[list]:
    """The items whose key is the same, give or take."""
    out: list[list] = []
    last = None
    for it in sorted(items, key=key):
        if last is None or key(it) - last > near:
            out.append([])
        out[-1].append(it)
        last = key(it)
    return out


def _kinds(values, near: float = 1.5) -> int:
    return len(_groups(values, lambda v: v, near))


def _columns(boxes: list, across: float) -> bool:
    """Bars of one width beside each other that differ in height: on one line, hanging from one, or going up in steps."""
    for same in _groups(boxes, lambda b: b[2] - b[0], 1.5):
        same = sorted({tuple(round(v, 1) for v in b) for b in same})
        if len(same) < 3:
            continue

        def apart(bars) -> bool:                       # cells of a table touch; so do the bars of a histogram, which are many
            gaps = [b[0] - a[2] for a, b in zip(bars, bars[1:])]
            return min(gaps) >= 1 or (min(gaps) >= -1.5 and len(bars) >= 5 and _kinds([b[3] - b[1] for b in bars]) >= 4)

        for foot, few in ((1, 3), (3, 4)):
            for bars in _groups(same, lambda b, foot=foot: b[foot], 1.0):
                if len(bars) >= few and _kinds([b[3] - b[1] for b in bars]) >= 3 and max(b[3] - b[1] for b in bars) >= 20 \
                        and (foot == 1 or bars[0][2] - bars[0][0] <= 0.1 * across) and apart(sorted(bars)):
                    return True
        steps = [b[0] - a[0] for a, b in zip(same, same[1:])]
        if len(same) >= 4 and min(steps) > 0 and max(steps) <= 1.2 * min(steps) and apart(same) \
                and _kinds([b[1] for b in same]) >= 3 and _kinds([b[3] for b in same]) >= 3:
            return True
    return False


def _on_an_axis(boxes: list, page: Page) -> bool:
    """Two bars or more of different height on a drawn axis; or three such pairs, each a small chart with no axis."""
    level = [s.box for s in page.paths if s.h <= 2 and s.w >= 20]
    pairs = 0
    for same in _groups([b for b in boxes if b[2] - b[0] <= 0.2 * page.w], lambda b: b[2] - b[0], 1.5):
        for bars in _groups({tuple(round(v, 1) for v in b) for b in same}, lambda b: b[1], 1.0):
            bars.sort()
            if len(bars) < 2 or _kinds([b[3] for b in bars]) < 2 or max(b[3] - b[1] for b in bars) < 15 \
                    or min(b[0] - a[2] for a, b in zip(bars, bars[1:])) < 1:
                continue
            pairs += 1
            if any(a[0] <= bars[0][0] + 1 and a[2] >= bars[-1][2] - 1 and abs((a[1] + a[3]) / 2 - bars[0][1]) <= 1.5 for a in level):
                return True
    return pairs >= 3


def _bars(page: Page) -> bool:
    boxes = []
    for s in page.paths:
        x0, y0, x1, y1 = s.box
        near = 0.5 * min(s.w, s.h) + 0.5               # a bar may have round ends; its outline may start in the middle of a side
        if s.filled and s.w >= 4 and s.h >= 4 and s.w < 0.8 * page.w and s.h < 0.8 * page.h and len(s.points) >= 4 \
                and all(max(a := min(x - x0, x1 - x), b := min(y - y0, y1 - y)) <= near or min(a, b) <= 1 for x, y in s.points):
            boxes.append(s.box)
    if len(boxes) < 2:
        return False
    if _columns(boxes, page.w) or _on_an_axis(boxes, page):
        return True

    def marked(b) -> bool:                             # colour laid behind words, as a marker pen does
        own = sum(max(0.0, min(b[2], t[2]) - max(b[0], t[0])) for t in page.lines if b[1] - 2 < (t[1] + t[3]) / 2 < b[3] + 2)
        return own >= 0.75 * (b[2] - b[0])
    lying = [(b[1], b[0], b[3], b[2]) for b in boxes if not marked(b)]
    return _columns(lying, page.h)


def _runs(points: list) -> list[list]:
    """The parts of a line that go on to one side only."""
    out, run, way = [], [], 0
    for p in points:
        step = (p[0] > run[-1][0] + 0.5) - (p[0] < run[-1][0] - 0.5) if run else 0
        if step and way and step != way:
            out.append(run)
            run, way = [run[-1]], 0
        if step:
            way = step
        run.append(p)
    return [*out, run]


def _line_chart(page: Page) -> bool:
    """A line of four points or more that goes on to the right, up and down, with an axis or grid lines around it."""
    level = [s.box for s in page.paths if min(s.w, s.h) <= 2 and max(s.w, s.h) >= 4]
    chains: list[list] = []
    for s in page.paths:                               # one line in several pieces: each starts where the last one ended
        if s.filled or len(s.points) != 2:
            continue
        if chains and max(abs(chains[-1][-1][0] - s.points[0][0]), abs(chains[-1][-1][1] - s.points[0][1])) <= 0.7:
            chains[-1].append(s.points[1])
        else:
            chains.append(list(s.points))
    lines = [(c, False) for c in chains if len(c) >= 4] + [(s.points, s.filled) for s in page.paths if len(s.points) >= 4]
    for pts, filled in lines:
        x0, y0, x1, y1 = _box(pts)
        if x1 - x0 < max(60.0, 0.1 * page.w) or y1 - y0 < 6 or len(pts) > 5000:
            continue
        run = max(_runs(pts), key=len)
        if _kinds([p[0] for p in run], 0.5) < (5 if filled else 4) or _kinds([p[1] for p in run]) < 3 or len(run) < (0.4 if filled else 0.8) * len(pts):
            continue
        more = 0.15 * max(x1 - x0, y1 - y0)
        around = sum(b[0] < x1 + more and b[2] > x0 - more and b[1] < y1 + more and b[3] > y0 - more for b in level)
        if around >= 2 + filled:
            return True
    return False


def _circle(a, b, c) -> tuple | None:
    """(x, y, radius) of the circle through three points; None for a line."""
    ax, ay, bx, by = b[0] - a[0], b[1] - a[1], c[0] - a[0], c[1] - a[1]
    d = 2 * (ax * by - ay * bx)
    if abs(d) < 1:
        return None
    p, q = ax * ax + ay * ay, bx * bx + by * by
    x, y = (by * p - ay * q) / d, (ax * q - bx * p) / d
    return a[0] + x, a[1] + y, math.hypot(x, y)


def _pie(page: Page) -> bool:
    """Two slices or more whose rims lie on one circle."""
    rims = []                                         # (its place in the drawing, circle, the middle of the arc)
    for i, s in enumerate(page.paths):
        for arc in s.arcs if s.filled and max(s.w, s.h) >= 15 else ():
            c = _circle(*arc)
            if c and c[2] >= 25 and min(s.w, s.h) < 1.95 * c[2]:          # not the whole circle
                rims.append((i, c, arc[1]))
    for k, (i, (x, y, r), mid) in enumerate(rims[:400]):
        for j, (u, v, t), other in rims[k + 1:k + 200]:
            if j != i and max(abs(u - x), abs(v - y), abs(t - r)) < 0.04 * r and math.dist(mid, other) > 0.2 * r:
                mine = [m for n, _, m in rims if n == i]
                if all(math.dist(m, other) > 0.05 * r for m in mine):       # not the same slice drawn twice
                    return True
    return False


def _marks(page: Page) -> bool:
    """Many small marks of one size, spread out both ways."""
    small = [s.box for s in page.paths if s.filled and 2 <= s.w <= 14 and 2 <= s.h <= 14]
    for same in _groups(small, lambda b: b[2] - b[0], 0.3):
        at = {(round(b[0]), round(b[1])) for b in same}
        if len(at) >= 8 and _kinds([p[0] for p in at]) >= 0.7 * len(at) and _kinds([p[1] for p in at]) >= 0.5 * len(at):
            return True
    return False


def _bent(page: Page) -> list[tuple]:
    """The shapes a table or a frame does not have: (a mark that tells it again on another page, its lines and curves, its box)."""
    return [(hash((*(round(v / 3) for v in s.box), len(s.points))), s.curves + s.slanted, s.box) for s in page.paths
            if s.curves + s.slanted and max(s.w, s.h) >= 2]


def _whole(boxes) -> tuple:
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


def _of_all_sizes(page: Page) -> bool:
    """A tree map, a plan of tasks: many filled boxes, few of them alike."""
    boxes = [(round(s.w / 2), round(s.h / 2)) for s in page.paths if s.filled and s.w >= 4 and s.h >= 4 and not s.curves + s.slanted]
    return len(boxes) >= 60 and len(set(boxes)) >= 0.4 * len(boxes)


def _drawn(bent: list, often: set) -> bool:
    """A map, a plan, a drawing: many curves over a good part of the page."""
    own = [b for b in bent if b[0] not in often]
    if sum(n for _, n, _ in own) < 150:
        return False
    x0, y0, x1, y1 = _whole([box for _, _, box in own])
    return x1 - x0 >= 120 and y1 - y0 >= 80


def _picture(page: Page, often: set, scans: bool = True) -> bool:
    bare = len(page.text.split()) < 8
    if bare and scans:
        return False                                   # a scanned page: the reader reads it, it is no figure on a text page
    area = page.w * page.h
    boxes = [(max(0.0, b[0]), max(0.0, b[1]), min(page.w, b[2]), min(page.h, b[3])) for b, key in page.images if key not in often]
    boxes = [b for b in boxes if b[2] - b[0] > 4 and b[3] - b[1] > 4]
    if not boxes:
        return False
    cover = sum((b[2] - b[0]) * (b[3] - b[1]) for b in boxes) / area
    x0, y0, x1, y1 = _whole(boxes)
    if bare:
        return cover >= 0.04
    if cover >= 0.85 and (x1 - x0) * (y1 - y0) >= 0.85 * area or cover >= 0.6 and page.hidden:
        return False                                   # a searchable scan, or a picture behind the whole page
    return cover >= 0.04 and x1 - x0 >= 72 and y1 - y0 >= 48


def figures(doc, most: int, scans: bool = True) -> list[tuple[int, str, str]]:
    """(page from 0, what it shows, its words) of each page with a figure. scans: a page that is only a picture is a scan, not a
    figure; not so in a file made in Word."""
    pages, count = [], {}
    for i in range(min(len(doc), most)):
        try:
            page = doc[i]
            try:
                p = read(page)
            finally:
                page.close()
            few = len(p.text.split()) < 400
            chart = _bars(p) or _line_chart(p) or _pie(p) or _marks(p) or (few and _of_all_sizes(p))
            bent = _bent(p)
            for key in {k for _, k in p.images} | {b[0] for b in bent}:
                count[key] = count.get(key, 0) + 1
            p.paths = []                               # a map has a hundred thousand points: only what is still asked is kept
            pages.append((i, p, chart, bent if few and not chart else []))
        except Exception as e:  # noqa: BLE001 - one odd page never stops the rest
            from meshpool_harness.docfigures import swallowed
            swallowed(e, "drawn_charts.figures")
    often = {k for k, n in count.items() if n >= 3 and n >= 0.3 * len(pages)}       # a logo, a letterhead, a page's own pattern
    out = []
    for i, p, chart, bent in pages:
        if _picture(p, often, scans):
            out.append((i, PICTURE, p.text))
        elif chart or _drawn(bent, often):
            out.append((i, DRAWING, p.text))
    return out
