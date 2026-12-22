"""Adaptation: fit what the registry finds to the slide. Every operator is deterministic and keeps the asset native and
editable; the same plan is applied to the slot geometry (so library_pick.fit measures the words against the shapes
they will get) and to the drawn shapes (component._place), so the two never disagree.

1. subset     keep one part of a slide (a panel, the diagram without its side text, one column) and drop the rest
              cleanly, connectors that pointed at removed shapes included
2. scale/fit  one uniform scale into the target box; when the aspect differs by more than ASPECT_SLACK the units are
              re-spaced along the series axis instead of stretching shapes (text never below the type floor, line
              widths and corner radii stay at deck sizes: component._scale_el)
3. re-count   serve N items from an asset built for M: rows and columns cloned or removed and re-spaced evenly,
              rings re-angled, pyramids and funnels re-sliced to equal heights, grids re-flowed to a balanced grid
4. compose    two or three parts on the deck grid with shared margins and gutters (boxes())
5. restyle    component.py's theme colour mapping, and the highlight on the unit the slide names (highlight())
6. swap       icon and picture anchors filled through icons.py and pictures.py (component._place calls them)

Order of preference (library_pick): whole slide, whole slide re-counted, part scaled, parts composed, native.
"""
from __future__ import annotations

import copy
import math

ASPECT_SLACK = 0.15
MAX_STRETCH = 1.8
CLONE_BASE = 100000                     # clone j of a unit's shape k gets the key k + CLONE_BASE * (j + 1)
EMU = 914400


def _bb(rects):
    x0, y0 = min(r[0] for r in rects), min(r[1] for r in rects)
    return x0, y0, max(r[0] + r[2] for r in rects) - x0, max(r[1] + r[3] for r in rects) - y0


def _c(r):
    return r[0] + r[2] / 2, r[1] + r[3] / 2


# ------------------------------------------------------------------ the plan
def plan(rects: dict, units: list, kind: str, n: int | None = None, box_aspect: float | None = None,
         keep: list | None = None, fill: bool = False) -> dict | None:
    """How to turn an asset into the one the slide needs.

    rects: {k: (x, y, w, h)} of the asset's shapes (EMU); units: [[k, ...], ...] the shapes of each repeat unit in
    order; kind: "row", "col", "grid", "ring", "stack" or "" (no safe re-count); n: the units wanted (None keeps M);
    box_aspect: the target box's width / height (None: no re-spacing); keep: the shape keys of a part (None: all);
    fill: a row that is lower than the box gets taller cards (a client's page that ends half way down).

    Returns {"place": {new_k: (src_k, x, y, w, h, rot)}, "units": [[new_k, ...], ...]} or None when it cannot be done
    safely (a re-count asked of an asset that has no safe kind, a ring whose segments would have to change span)."""
    keys = [k for k in rects if keep is None or k in set(keep)]
    if not keys:
        return None
    units = [[k for k in u if k in keys] for u in units or []]
    units = [u for u in units if u]
    m = len(units)
    n = m if n is None else int(n)
    if n != m and (not kind or m < 2 or n < 1):
        return None
    in_unit = {k for u in units for k in u}
    place: dict = {k: (k, *rects[k], 0.0) for k in keys}
    new_units = [list(u) for u in units]
    if units and n != m:
        got = _recount(rects, units, kind, n, keys, in_unit, fill)
        if got is None:
            return None
        place, new_units = got
    if box_aspect and new_units and kind in ("row", "col", "stack", "grid"):
        place = _respace(place, new_units, kind, box_aspect, fill)
        if fill and kind == "row":
            place = _taller(place, box_aspect)
    return {"place": place, "units": new_units, "fill": fill}


def _unit_rect(rects, u):
    return _bb([rects[k] for k in u])


def _recount(rects, units, kind, n, keys, in_unit, wider=False):
    m = len(units)
    urs = [_unit_rect(rects, u) for u in units]
    cs = [_c(r) for r in urs]
    ew = sum(r[2] for r in urs) / m
    eh = sum(r[3] for r in urs) / m
    if n < m:                                         # drop from the middle: the first and the last unit keep their look
        src = list(range(n - 1)) + [m - 1] if n >= 2 else [0]
    else:                                             # add copies of a middle unit before the last one
        mid = (m - 1) // 2 if m > 2 else 0
        src = list(range(m - 1)) + [mid] * (n - m) + [m - 1]
    centers, scales, rots = [], [], []
    if kind in ("row", "col", "stack"):
        ax = 0 if kind == "row" else 1
        lo = min(r[ax] for r in urs)
        hi = max(r[ax] + r[2 + ax] for r in urs)
        span = hi - lo
        e = ew if ax == 0 else eh
        s = 1.0 if n * e * 1.08 <= span or n <= m else span / (n * e * 1.08)
        if wider and n < m and kind == "row":         # fewer cards take the room of the ones that went, the gaps stay
            s = min(1.6, max(1.0, (span - (n - 1) * (span - m * e) / (m - 1)) / (n * e)))
        if kind == "stack":                           # pyramid and funnel levels: equal heights over the same span
            s = (span / n) * 0.92 / max(1, e)
        step = (span - e * s) / max(1, n - 1)
        c0, c1 = cs[0][1 - ax], cs[-1][1 - ax]
        for j in range(n):
            a_ = lo + e * s / 2 + j * step
            b_ = c0 + (c1 - c0) * (j / max(1, n - 1))   # a staircase keeps its slope
            centers.append((a_, b_) if ax == 0 else (b_, a_))
            scales.append((s, 1.0) if ax == 0 else (1.0, s))
            rots.append(0.0)
        if kind == "stack" and m >= 2:                # level widths run linearly from the top level to the bottom one
            w_top, w_bot = urs[0][2], urs[-1][2]
            for j in range(n):
                want = w_top + (w_bot - w_top) * (j / max(1, n - 1))
                scales[j] = (want / max(1, urs[src[j]][2]), scales[j][1])
    elif kind == "grid":
        cols = max(1, math.ceil(math.sqrt(n)))
        rows = math.ceil(n / cols)
        x0, y0, W, H = _bb(urs)
        cw, ch = W / cols, H / rows
        s = min(cw / max(1, ew), ch / max(1, eh), 1.2) * 0.95
        for j in range(n):
            r, c = divmod(j, cols)
            left = (cols - (n - r * cols)) * cw / 2 if r == rows - 1 and n % cols else 0.0
            centers.append((x0 + left + (c + 0.5) * cw, y0 + (r + 0.5) * ch))
            scales.append((s, s))
            rots.append(0.0)
    elif kind == "ring":
        cx = sum(c[0] for c in cs) / m
        cy = sum(c[1] for c in cs) / m
        rad = sum(math.hypot(c[0] - cx, c[1] - cy) for c in cs) / m
        if rad <= 0:
            return None
        for u in units:                               # a segment drawn about the ring's centre cannot change its span
            for k in u:
                kc = _c(rects[k])
                if math.hypot(kc[0] - cx, kc[1] - cy) < 0.2 * rad and rects[k][2] > 0.5 * rad:
                    return None
        a0 = math.atan2(cs[0][1] - cy, cs[0][0] - cx)
        a1 = math.atan2(cs[1][1] - cy, cs[1][0] - cx)
        sign = 1 if ((a1 - a0) % (2 * math.pi)) < math.pi else -1
        s = min(1.0, (2 * math.pi * rad / n) / max(1, max(ew, eh) * 1.1)) if n > m else 1.0
        for j in range(n):
            ang = a0 + sign * 2 * math.pi * j / n
            centers.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
            scales.append((s, s))
            rots.append(0.0)
    else:
        return None
    place: dict = {k: (k, *rects[k], 0.0) for k in keys if k not in in_unit}
    new_units = []
    for j in range(n):
        u = units[src[j]]
        ucx, ucy = cs[src[j]]
        sx, sy = scales[j]
        nu = []
        clone = src[j] in src[:j]                     # the first use of a unit moves it, a later one copies it
        for i_, k in enumerate(u):
            nk = k + CLONE_BASE * (j + 1) if clone else k
            x, y, w, h = rects[k]
            kcx, kcy = _c(rects[k])
            ncx = centers[j][0] + (kcx - ucx) * sx
            ncy = centers[j][1] + (kcy - ucy) * sy
            if wider and sx > 1 and abs(w - h) <= 0.1 * h and h < 1.3 * EMU:   # a round badge stays round
                w = w / sx
            place[nk] = (k, ncx - w * sx / 2, ncy - h * sy / 2, w * sx, h * sy, rots[j])
            if wider and kind == "stack" and len({len(q) for q in units}) == 1:   # a band keeps its own taper, the words
                f_ = j / max(1, n - 1)                    # beside it their own column
                ra, rb = rects[units[0][i_]], rects[units[-1][i_]]
                x, w = (ra[a_] + (rb[a_] - ra[a_]) * f_ for a_ in (0, 2))
                place[nk] = (k, x, ncy - h * sy / 2, w, h * sy, rots[j])
            nu.append(nk)
        new_units.append(nu)
    return place, new_units


def _taller(place: dict, box_aspect: float) -> dict:
    """A row of parts as tall as the box: its tall shapes (the cards) grow by up to 80%, what stands under them moves down,
    everything else keeps its size and place. A row with no tall shapes stays as it is."""
    x0, y0, W, H = _bb([v[1:5] for v in place.values()])
    more = min(0.97 * W / box_aspect, 1.8 * H) - H
    tall = [v for v in place.values() if v[4] >= 0.4 * H]
    if more <= 0.03 * H or not tall:
        return place
    foot = min(v[2] + v[4] for v in tall)
    return {nk: (k, x, y + more if y >= foot - 0.02 * H else y, w, h + more if h >= 0.4 * H else h, rot)
            for nk, (k, x, y, w, h, rot) in place.items()}


def _respace(place: dict, units: list, kind: str, box_aspect: float, wider: bool = False) -> dict:
    """Spread the units along the series axis when the box is wider (row) or taller (column) than the asset by more
    than ASPECT_SLACK: centres move, shape sizes stay; a shape spanning the series (a rail, an arrow) is lengthened."""
    rects = [(v[1], v[2], v[3], v[4]) for v in place.values()]
    x0, y0, W, H = _bb(rects)
    asp = W / max(1, H)
    if kind in ("row", "grid"):
        f = box_aspect / asp
        ax = 0
    else:
        f = asp / box_aspect
        ax = 1
    if f <= 1 + ASPECT_SLACK:
        return place
    f = min(f, MAX_STRETCH)
    lo = x0 if ax == 0 else y0
    span = W if ax == 0 else H
    out = {}
    for nk, (k, x, y, w, h, rot) in place.items():
        c = (x + w / 2) if ax == 0 else (y + h / 2)
        size = w if ax == 0 else h
        nc = lo + (c - lo) * f
        card = wider and ax == 0 and not (abs(w - h) <= 0.1 * h and h < 1.3 * EMU)   # wider cards, not wider gaps
        nsize = size * f if card or size >= 0.6 * span else size
        if ax == 0:
            out[nk] = (k, nc - nsize / 2, y, nsize, h, rot)
        else:
            out[nk] = (k, x, nc - nsize / 2, w, nsize, rot)
    return out


# ------------------------------------------------------------------ applying a plan
_RECTS: dict = {}


def rects_of(item: str) -> dict:
    """{k: (x, y, w, h)} of an item's prepared shapes, the keys component._place uses. Cached per file."""
    from .. import component as CP
    p = CP._path(item)
    if p is None:
        return {}
    key = (str(p), p.stat().st_mtime_ns)
    if key not in _RECTS:
        if len(_RECTS) > 256:
            _RECTS.clear()
        try:
            _, _, kept = CP._prepare(item)
            _RECTS[key] = {k: CP._rect(el) for k, el in kept if CP._rect(el) is not None}
        except Exception:                              # noqa: BLE001 - unreadable: nothing to adapt
            _RECTS[key] = {}
    return _RECTS[key]


def to_structure(st: dict, pl: dict, pictures: list | None = None) -> dict:
    """library_pick.structure() of the adapted asset: slots moved and cloned, series read again, bbox and visible
    shapes recomputed. Inked shapes outside a part are dropped."""
    from .. import library_pick as LP
    by_k = {s_["k"]: s_ for s_ in st["slots"]}
    slots = []
    for nk, (k, x, y, w, h, _r) in pl["place"].items():
        if k in by_k:
            s0 = by_k[k]
            sc = 1.0 if pl.get("fill") else min(w / max(1, s0["w"]), h / max(1, s0["h"]))   # (drawn at its own size)
            slots.append(dict(s0, k=nk, x=x, y=y, w=w, h=h, size=s0["size"] * (sc if sc < 0.98 else 1.0)))
    rects = [(v[1], v[2], v[3], v[4]) for v in pl["place"].values()]
    if not slots or not rects:
        return {}
    bb = _bb(rects)
    inked = [r for r in st.get("inked") or [] if bb[0] - EMU * 0.05 <= r[0] + r[2] / 2 <= bb[0] + bb[2] + EMU * 0.05
             and bb[1] - EMU * 0.05 <= r[1] + r[3] / 2 <= bb[1] + bb[3] + EMU * 0.05]
    inked += [(v[1], v[2], v[3], v[4]) for nk, v in pl["place"].items() if nk not in {s_["k"] for s_ in slots}]
    ser = LP._series(slots)
    pics = sum(1 for p in pictures or [] if bb[0] <= p[0] + p[2] / 2 <= bb[0] + bb[2]
               and bb[1] <= p[1] + p[3] / 2 <= bb[1] + bb[3])
    return {"W": st["W"], "H": st["H"], "slots": slots, "series": ser + LP._grids(ser), "bbox": bb, "inked": inked,
            "pictures": pics}


def to_elements(kept: list, pl: dict, CP) -> list:
    """The drawn shapes of the adapted asset: [(new_k, element)]: kept ones moved, units cloned (deep copies with
    fresh ids, set later by component._finalize_names), the rest removed; connectors whose ends were removed go too."""
    by_k = dict(kept)
    out = []
    for nk, (k, x, y, w, h, rot) in pl["place"].items():
        el = by_k.get(k)
        if el is None:
            continue
        if nk != k:
            el = copy.deepcopy(el)
        if CP._xfrm(el) is None:
            continue
        CP._set_rect(el, x, y, w, h)
        if rot:
            CP._xfrm(el).set("rot", str(int(rot * 60000)))
        out.append((nk, el))
    gone = set()
    keep_ids = set()
    for k, el in kept:
        ids = {c.get("id") for c in el.iter(CP.pn("cNvPr"))}
        (keep_ids if any(v[0] == k for v in pl["place"].values()) else gone).update(ids)
    gone -= keep_ids
    res = []
    for nk, el in out:
        ends = [g.get("id") for t in ("stCxn", "endCxn") for g in el.iter(CP.a(t))]
        if CP.local(el) == "cxnSp" and any(e in gone for e in ends):
            continue
        res.append((nk, el))
    return res


# ------------------------------------------------------------------ compose and restyle
def boxes(n_parts: int, aspects: list[float], top: float, bottom: float) -> list[tuple]:
    """Boxes on the deck grid for two or three parts, with the grid's margins and gutters: a wide first part over a
    band, side by side otherwise (the wider part gets two thirds)."""
    from .. import parts as P
    if n_parts == 2:
        if aspects and aspects[0] > 2.4:
            return P.regions("halves_v", top, bottom)
        if aspects and aspects[0] >= 1.6 * max(aspects[1], 0.1):
            return P.regions("main_side", top, bottom)
        if aspects and aspects[1] >= 1.6 * max(aspects[0], 0.1):
            return P.regions("side_main", top, bottom)
        return P.regions("halves", top, bottom)
    if n_parts == 3:
        return P.regions("thirds", top, bottom)
    return P.regions("full", top, bottom)


def highlight(placed: list, units: list, idx: int, CP) -> None:
    """Put the highlight on unit idx: its main filled shape takes accent1 (tx2 when every unit is already accent1);
    the other units keep their shared fill."""
    if not units or not 0 <= idx < len(units):
        return
    by_k = dict(placed)

    def main(u):
        best = None
        for k in u:
            el = by_k.get(k)
            if el is None or CP._own_fill_role(el) is None:
                continue
            r = CP._rect(el)
            if r and (best is None or r[2] * r[3] > best[0]):
                best = (r[2] * r[3], el)
        return best[1] if best else None
    mains = [main(u) for u in units]
    roles = [CP._own_fill_role(e) for e in mains if e is not None]
    if not roles or mains[idx] is None:
        return
    common = max(set(roles), key=roles.count)
    CP._set_fill_role(mains[idx], "tx2" if common == "accent1" else "accent1")
