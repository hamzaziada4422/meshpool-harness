"""Which words of a page lie under a shape drawn after them.

The box of a shape says little about what it hides: a ring's four segments have boxes that meet in the middle of the page
and each covered less than half of the words it ran through, so a wheel over a SWOT passed the check with "Opportuni" and
"hreats" to read. Here the shape's own outline is laid over each line of words.
"""
from __future__ import annotations

import math
import re

EMU = 914400
CUT = 0.12                      # the share of one line that may lie under a shape
_SOLID = {"rect", "roundRect", "round1Rect", "round2SameRect", "snip1Rect", "flowChartProcess", "ellipse"}


def _bez(ps: list, n: int = 8) -> list:
    out = []
    for i in range(1, n + 1):
        t, q = i / n, list(ps)
        while len(q) > 1:
            q = [((1 - t) * a[0] + t * b[0], (1 - t) * a[1] + t * b[1]) for a, b in zip(q, q[1:])]
        out.append(q[0])
    return out


def outline(el, box: tuple) -> list | None:
    """The rings of points a shape is filled in, on the page (box: x, y, w, h); None for a shape whose outline is not known."""
    from .component import _xfrm, a, local
    x, y, w, h = box
    g = el.find(f".//{a('custGeom')}")
    p = el.find(f".//{a('prstGeom')}")
    rings = []
    if g is not None:
        for path in g.iter(a("path")):
            pw, ph = float(path.get("w") or 0), float(path.get("h") or 0)
            if pw <= 0 or ph <= 0 or path.get("fill") == "none":
                continue
            ring: list = []
            for c in path:
                op = local(c)
                try:
                    pts = [(float(q.get("x")) / pw, float(q.get("y")) / ph) for q in c.iter(a("pt"))]
                except ValueError:                         # a point given by a formula
                    return None
                if op == "moveTo":
                    if len(ring) > 2:
                        rings.append(ring)
                    ring = pts
                elif op == "lnTo":
                    ring = ring + pts
                elif op in ("cubicBezTo", "quadBezTo") and ring:
                    ring = ring + _bez([ring[-1], *pts])
                elif op == "arcTo" and ring:
                    try:
                        rx, ry, st, sw = (float(c.get(k)) for k in ("wR", "hR", "stAng", "swAng"))
                    except (TypeError, ValueError):
                        return None
                    st, sw = math.radians(st / 60000), math.radians(sw / 60000)
                    cx, cy = ring[-1][0] * pw - rx * math.cos(st), ring[-1][1] * ph - ry * math.sin(st)
                    ring = ring + [((cx + rx * math.cos(st + sw * i / 16)) / pw, (cy + ry * math.sin(st + sw * i / 16)) / ph)
                                   for i in range(1, 17)]
            if len(ring) > 2:
                rings.append(ring)
    elif p is not None and p.get("prst") in _SOLID:
        rings = [[(0.5 + 0.5 * math.cos(math.pi * i / 16), 0.5 + 0.5 * math.sin(math.pi * i / 16)) for i in range(32)]
                 if p.get("prst") == "ellipse" else [(0, 0), (1, 0), (1, 1), (0, 1)]]
    if not rings:
        return None
    xf = _xfrm(el)
    fh, fv, rot = (xf is not None and xf.get("flipH") == "1"), (xf is not None and xf.get("flipV") == "1"), \
        math.radians(int((xf.get("rot") if xf is not None else 0) or 0) / 60000)
    co, si = math.cos(rot), math.sin(rot)

    def put(q):
        u, v = ((1 - q[0]) if fh else q[0]) - 0.5, ((1 - q[1]) if fv else q[1]) - 0.5
        u, v = u * w, v * h
        return x + w / 2 + u * co - v * si, y + h / 2 + u * si + v * co
    return [[put(q) for q in r] for r in rings]


def _in(rings: list, x: float, y: float) -> bool:
    hit = False
    for r in rings:
        for (x0, y0), (x1, y1) in zip(r, r[1:] + r[:1]):
            if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
                hit = not hit
    return hit


def lines(sh, faces) -> list[tuple]:
    """(x, y, w, h) of each line of words of a shape, in EMU, where it stands on the page."""
    from .visual_check import _extent, _ink, _text_lines
    ink = _ink(sh, faces)
    got = _text_lines(sh, faces)
    if ink is None or not got or _extent(sh, faces) is None:
        return []
    wide = max(ln[2] for ln in got)
    right, mid = "RIGHT" in got[0][4], "CENTER" in got[0][4]
    if not got[0][4] and re.search(r"[\u0590-\u08FF]", sh.text_frame.text) and sh.text_frame.paragraphs[0]._p.find(
            "{http://schemas.openxmlformats.org/drawingml/2006/main}pPr[@rtl='1']") is not None:
        right = True
    dy = ink[1] - got[0][0]
    out = []
    for top, bot, w, _tx, _al in got:
        x0 = ink[0] + (wide - w) / 2 if mid else ink[2] - w if right else ink[0]
        out.append(tuple(int(v * EMU) for v in (x0, top + dy, w, bot - top)))
    return out


def under(words: list, rings: list) -> bool:
    """Whether the filled outline hides a part of one of the lines."""
    for x, y, w, h in words:
        n = max(8, int(w / (0.08 * EMU)))
        if sum(_in(rings, x + (i + 0.5) * w / n, y + 0.55 * h) for i in range(n)) > CUT * n:
            return True
    return False
