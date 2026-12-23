"""The 3x3 matrix and the risk map (likelihood across, impact up), on the scale the writer scored on: 1-3, 1-5 or words.

The names stand in their cells while they all fit there at one size. When they do not, or when a risk has an owner or a
response, each cell holds numbered dots and the register beside the map says what each number is, who owns it and what is
done about it: no name is cut from the corner that matters most.
"""
from __future__ import annotations

import math
from types import SimpleNamespace

from . import MSO_ANCHOR, MSO_SHAPE, P, PP_ALIGN, R, TC, register, txt
from .. import judgement as J
from ..notes import moved

ITEMS_MAX = 12
WORDS3 = {"low": 1, "l": 1, "medium": 2, "med": 2, "m": 2, "moderate": 2, "high": 3, "h": 3, "منخفض": 1, "منخفضة": 1,
          "متوسط": 2, "متوسطة": 2, "مرتفع": 3, "مرتفعة": 3, "عال": 3, "عالي": 3, "عالية": 3}
WORDS5 = {"very low": 1, "rare": 1, "negligible": 1, "unlikely": 2, "minor": 2, "possible": 3, "likely": 4, "major": 4,
          "very high": 5, "almost certain": 5, "critical": 5, "severe": 5, "catastrophic": 5}
XKEYS = ("x", "likelihood", "probability")
YKEYS = ("y", "impact", "severity", "consequence")
RESPONSE = ("mitigation", "response", "action", "text", "detail")


def _raw(it, keys):
    return next((it[k] for k in keys if it.get(k) not in (None, "")), None)


def owned(part) -> bool:
    """Risks with an owner or a response: the map and its register, which need the width of the page."""
    return any(isinstance(it, dict) and (it.get("owner") or _raw(it, RESPONSE)) for it in part.get("items") or [])


def _of(vals) -> int:
    """The smallest usual scale that holds an axis's figures; 0 when it has none."""
    big = max([n for n, v in ((J._num(v), v) for v in vals) if n is not None and not str(v).strip().endswith("%")] or [0])
    return 0 if not big else 3 if big <= 3 else 5 if big <= 5 else 10 if big <= 10 else 100


def _axis_levels(vals, of) -> list:
    """Each value as (level, out of): figures on a scale to `of`, words on their own."""
    nums = [J._num(v) for v in vals]
    words = [str(v).strip().lower() if v is not None else "" for v in vals]
    five = any(w in WORDS5 for w in words)
    out = []
    for n, w, v in zip(nums, words, vals):
        if n is not None:
            o = 100 if str(v).strip().endswith("%") else of
            out.append((max(n, 1 if o <= 10 else 0.0), o) if 0 <= n <= o and (n >= 1 or o == 100) else None)
        elif w in WORDS5:
            out.append((WORDS5[w], 5))
        elif w in WORDS3:
            out.append((WORDS3[w] + 1, 5) if five else (WORDS3[w], 3))
        else:
            out.append(None)
    return out


def _to(size, lv):
    v, of = lv
    return int(round(v)) if of == size else max(1, min(size, math.ceil(v * size / of - 1e-9))) if of > size else \
        max(1, min(size, int(round(1 + (v - 1) * (size - 1) / (of - 1)))))


def levels(part) -> tuple[int, list]:
    """(cells along a side, [(across, up) of each item, or None])."""
    items = [it if isinstance(it, dict) else {} for it in part.get("items") or []]
    vals = [[_raw(it, ks) for it in items] for ks in (XKEYS, YKEYS)]
    # one scale for likelihood and impact: a register scored 1 to 5 with no likelihood over 3 is still scored 1 to 5
    has = [_of(v) for v in vals]
    five = any(str(v).strip().lower() in WORDS5 for vs in vals for v in vs)
    shared = max([o for o in has if o <= 10] + [5 if five else 0])

    def out_of(k) -> int:
        for keys in ((("x_axis", "y_axis")[k],), ("heading", "scale", "subtitle"), ("x_axis", "y_axis")):
            _lo, top = J.stated_scale(" ".join(txt(part.get(q)) for q in keys))
            if top in (3, 5, 10) and has[k] <= top:
                return int(top)
        return has[k] if has[k] > 10 else shared or 3
    xs, ys = (_axis_levels(vals[k], out_of(k)) for k in (0, 1))
    have = [lv for lv in xs + ys if lv]
    size = 5 if part.get("type") != "matrix3x3" and any(of > 3 for _v, of in have) else 3
    return size, [(_to(size, a), _to(size, b)) if a and b else None for a, b in zip(xs, ys)]


def placed(part, at, xa, ya, size) -> tuple[list, object]:
    """Where each item stands on the map, and the band of a cell. On an axis that runs from high to low ("Effort, high ->
    low") the highest level stands at its start, and the shade goes with the level, not with the place."""
    items = part.get("items") or []
    down = [J.runs_down(ax, [_raw(it, ks) for it in items if isinstance(it, dict)]) for ax, ks in ((xa, XKEYS), (ya, YKEYS))]
    turn = lambda a, b: (size + 1 - a if down[0] else a, size + 1 - b if down[1] else b)                   # noqa: E731
    return [turn(*p) if p else None for p in at], lambda a, b: _band(*turn(a, b), size)


def _check(p, i) -> list[str]:
    items = p.get("items") or []
    _size, at = levels(p)
    bad = [j + 1 for j, (it, a) in enumerate(zip(items, at)) if not isinstance(it, dict) or a is None]
    errs = []
    if bad:
        errs.append(f"items {bad}: each needs 'label', 'x' and 'y', each 1-3, 1-5 or low/medium/high")
    if len(items) > ITEMS_MAX:
        errs.append(f"{len(items)} items: at most {ITEMS_MAX} fit a matrix; group or drop the minor ones")
    return errs


def _band(a, b, size) -> int:
    """0 low, 1 medium, 2 high: by how far likelihood and impact go together (3x3: 2-3, 4, 5-6; 5x5: 2-5, 6-7, 8-10)."""
    t = a + b
    return (0 if t <= 3 else 1 if t == 4 else 2) if size == 3 else 0 if t <= 5 else 1 if t <= 7 else 2


def _shade(shp, band):
    """One hue from light to full: the darker the cell, the more the risk matters."""
    J.tinted(shp, TC.BACKGROUND_2 if band == 0 else TC.ACCENT_1, 0.6 if band == 1 else 0.0)


def _zones(part, size):
    c = part.get("cells") or []
    return c if len(c) == size and all(isinstance(r, list) and len(r) == size for r in c) else None


def p_riskmap(ctx, sl, n, part, box, look, i, s, card):
    x, y, w, h = box
    risk = part.get("type") == "risk_matrix" or bool(part.get("risk"))
    items = [it for it in part.get("items") or [] if isinstance(it, dict)][:ITEMS_MAX]
    size, at = levels(dict(part, items=items))
    xa = J.axis(part.get("x_axis"), s, J.say("Likelihood", s) if risk else "")
    ya = J.axis(part.get("y_axis"), s, J.say("Impact", s) if risk else "")
    at, band = placed(dict(part, items=items), at, xa, ya, size)
    risk = risk and band                                 # the band of each cell where the cells are shaded by risk, else False
    zones = _zones(part, size)
    more = owned(part)
    plan = None if more else _names_plan(items, at, size, zones, (x, y, w, h), xa, ya)
    if plan is None and w >= 6.6 and items:
        _with_register(ctx, sl, n, part, items, at, size, zones, box, xa, ya, look, i, s, risk)
        return
    if more:
        moved(s, [f"{txt(it.get('label'))}: {', '.join(t for t in (txt(_raw(it, RESPONSE)), txt(it.get('owner'))) if t)}"
                  for it in items if it.get("owner") or _raw(it, RESPONSE)])
        plan = _names_plan(items, at, size, zones, (x, y, w, h), xa, ya)
    if plan is None and items and size == 5 and part.get("_whole") is None:       # a narrow map: numbers, the names under it
        if _register_under(ctx, sl, n, part, items, at, size, zones, box, xa, ya, i, s, risk):
            return
    cells = _grid(sl, i, size, box, xa, ya, risk, s)
    z, air = plan or (12, 0)
    for (a, b), (cell, _bx, _by, cw, ch) in cells.items():
        bl = _names(items, at, a, b, zones, size, z, risk, air)
        if bl:
            bl = P._fit_trim(bl, cw - 0.18, ch - 0.12, s, f"cell {a},{b} of part {i}", ctx, n)
            P._in_shape(cell, bl, ctx, n, (0.1, 0.07, 0.1, 0.05), MSO_ANCHOR.TOP if zones or len(set(at)) < len(at)
                        else MSO_ANCHOR.MIDDLE)


def _names(items, at, a, b, zones, size, z, risk, air=3) -> list:
    hot = risk and risk(a, b) == 2
    many = len(set(at)) < len(at)                         # a cell of several names: each a point, in every cell
    bl = []
    if zones and txt(zones[size - b][a - 1]):
        bl.append({"text": txt(zones[size - b][a - 1]), "size": z, "bold": True, "numbers": False,
                   "color": TC.BACKGROUND_1 if hot else TC.TEXT_2})
    for it, p in zip(items, at):
        if p == (a, b):
            bl.append({"text": txt(it.get("label")), "size": z, "bullet": many, "numbers": False, "bold": False,
                       "color": TC.BACKGROUND_1 if hot else TC.TEXT_1, "space_before": air if bl else 0, "prov": it.get("prov")})
    return bl


def _names_plan(items, at, size, zones, box, xa, ya) -> tuple[int, int] | None:
    """The one type size (and the air between names) at which every name stands whole in its cell, or None."""
    _x, _y, iw, ih = J.Axes(box, xa, ya).inner
    cw, ch = (iw - 0.05 * (size - 1)) / size, (ih - 0.05 * (size - 1)) / size
    for z, air in [(z, 3) for z in range(16, 11, -1)] + [(12, 0)]:
        ok = True
        for a in range(1, size + 1):
            for b in range(1, size + 1):
                bl = _names(items, at, a, b, zones, size, z, False, air)
                if bl and (R._need(bl, cw - 0.18) > ch - 0.12 or any(R._need_w(wd, z, True) > cw - 0.38
                                                                     for t in bl for wd in t["text"].split())):
                    ok = False
        if ok:
            return z, air
    return None


def _grid(sl, i, size, box, xa, ya, risk, s, square=False) -> dict:
    """The axes, the shaded cells and the key. {(across, up): (shape, x, y, width, height)}."""
    ax = J.Axes(box, xa, ya)
    qx, qy, iw, ih = ax.inner
    g = 0.05
    cw, ch = (iw - g * (size - 1)) / size, (ih - g * (size - 1)) / size
    ax.draw(sl, i, "M3")
    out = {}
    for a in range(1, size + 1):
        for b in range(1, size + 1):
            bx, by = qx + (a - 1) * (cw + g), qy + (size - b) * (ch + g)
            cell = P._shape(sl, MSO_SHAPE.RECTANGLE, bx, by, cw, ch, f"ov_M3Cell{i}_{a}{b}", fill=TC.BACKGROUND_2)
            _shade(cell, risk(a, b) if risk else 0)
            out[(a, b)] = (cell, bx, by, cw, ch)
    if risk:
        _key(sl, i, qx, box[1], iw, ya[0], ax, s)
    return out


def _key(sl, i, x, y, w, yname, ax, s):
    """What the three shades mean, on the line of the upright axis's name."""
    words = [J.say("Low", s), J.say("Medium", s), J.say("High", s)]
    head = J.say("Risk level", s)
    z = 12
    lens = [J.word_w(t, z) + 0.08 for t in words]
    hw = J.word_w(head, z) + 0.18
    need = sum(lens) + 3 * 0.22 + 2 * 0.14
    room = w - (J.word_w(yname, ax.name, True) + 0.3 if yname else 0)
    gap, step = 0.14, 0.22
    if need > room:                                        # a narrow map: the three shades closer together
        gap, step = 0.1, 0.2
        need = sum(lens) + 3 * step + 2 * gap
    if need > room:
        return
    show = need + hw <= room
    cx = x + w - need - (hw if show else 0)
    if show:
        R._write(R._box(sl, cx, y, hw, 0.26, f"ov_M3Key{i}_head", MSO_ANCHOR.MIDDLE),
                 [{"text": head, "size": z, "numbers": False, "color": TC.TEXT_2}])
        cx += hw
    for k, (t, tw) in enumerate(zip(words, lens)):
        sw = P._shape(sl, MSO_SHAPE.RECTANGLE, cx, y + 0.05, 0.16, 0.16, f"ov_M3Key{i}_{k + 1}", fill=TC.BACKGROUND_2,
                      line=TC.ACCENT_5, weight=0.5)
        _shade(sw, k)
        R._alt(sw, f"Key: {t}")
        R._write(R._box(sl, cx + step, y, tw, 0.26, f"ov_M3Key{i}_{k + 1}_word", MSO_ANCHOR.MIDDLE),
                 [{"text": t, "size": z, "numbers": False, "color": TC.TEXT_2}])
        cx += step + tw + gap


def _dots(ctx, sl, n, i, items, at, cells, zones, size, risk):
    """A numbered dot per item in its cell, all dots one size."""
    _c, _x, _y, cw, ch = next(iter(cells.values()))
    most = max([sum(p == k for p in at) for k in cells] or [1])
    d = 0.34
    top = 0.24 if zones else 0.0

    def across(d_):
        return max(1, int((cw - 0.1 + 0.05) / (d_ + 0.05)))
    while d > 0.26 and -(-most // across(d)) * (d + 0.05) > ch - top - 0.08:
        d -= 0.01
    for key, (cell, bx, by, _w, _h) in cells.items():
        mine = [k for k, p in enumerate(at) if p == key]
        if zones and txt(zones[size - key[1]][key[0] - 1]):
            bl = _names([], [], *key, zones, size, 12, risk)
            P._in_shape(cell, bl, ctx, n, (0.08, 0.04, 0.05, 0.03), MSO_ANCHOR.TOP)
        cols = min(across(d), max(1, len(mine)))
        cols = 2 if len(mine) == 4 and cols == 3 else cols
        rows = -(-len(mine) // cols)
        gx = min(0.08, (cw - 0.06 - cols * d) / max(1, cols - 1)) if cols > 1 else 0
        gy = min(0.08, (ch - top - 0.04 - rows * d) / max(1, rows - 1)) if rows > 1 else 0
        y0 = by + top + (ch - top - rows * d - (rows - 1) * gy) / 2
        for q, k in enumerate(mine):
            r_, c_ = divmod(q, cols)
            here = min(cols, len(mine) - r_ * cols)
            x0 = bx + (cw - here * d - (here - 1) * gx) / 2
            dot = P._shape(sl, MSO_SHAPE.OVAL, x0 + c_ * (d + gx), y0 + r_ * (d + gy), d, d, f"ov_M3Dot{i}_{k + 1}",
                           fill=TC.BACKGROUND_1, line=TC.TEXT_2, weight=1.0)
            R._alt(dot, f"{k + 1}: {txt(items[k].get('label'))}")
            P._in_shape(dot, [{"text": str(k + 1), "size": 12, "bold": True, "numbers": False, "color": TC.TEXT_1,
                               "align": PP_ALIGN.CENTER}], ctx, n, (0, 0, 0, 0), MSO_ANCHOR.MIDDLE)


def _register(items, s, risk, answers=True) -> dict:
    cols = ["#", J.say("Risk", s) if risk else ""]
    resp, own = answers and any(_raw(it, RESPONSE) for it in items), any(it.get("owner") for it in items)
    if resp:
        cols.append(J.say("Response", s))
    if own:
        cols.append(J.say("Owner", s))
    rows = []
    for k, it in enumerate(items):
        rows.append([str(k + 1), {"text": txt(it.get("label")), "prov": it.get("prov")} if it.get("prov") else txt(it.get("label"))]
                    + ([txt(_raw(it, RESPONSE)) or "–"] if resp else []) + ([txt(it.get("owner")) or "–"] if own else []))
    return {"columns": cols, "rows": rows}


def _widths(reg, rw) -> list[list[float]]:
    """Ways to share the register's width, as shares of it: the number as narrow as it can be, every whole word on one line,
    and the rest by what each column asks for, or to the shortest wishes first (names on one line before the responses)."""
    first = 0.5
    rest = rw - first
    cols = list(zip(reg["columns"], *reg["rows"]))[1:]
    line = [max(R._need_w(txt(c), 14, True) for c in col) + 0.3 for col in cols]           # every cell on one line
    word = [max([R._need_w(wd, 14, True) for c in col for wd in txt(c).split()] or [0.5]) + 0.3 for col in cols]
    if sum(line) <= rest:
        ways = [line]
    else:
        spare, ask = max(0.0, rest - sum(word)), [max(0.01, v - m) for v, m in zip(line, word)]
        by_ask = [m + spare * a / sum(ask) for m, a in zip(word, ask)]
        short, order = list(word), sorted(range(len(word)), key=lambda k: ask[k])
        for q, k in enumerate(order):
            more = min(ask[k], spare / (len(order) - q))
            short[k], spare = short[k] + more, spare - more
        ways = [by_ask, short]
    return [[first / rw] + [v * rest / sum(w) / rw for v in w] for w in ways]


def _reg_table(reg, rw, h) -> tuple[dict, bool]:
    """The register as a table in the largest type up to 15 pt that lets every row stand, and whether they all do."""
    best = None
    rows = [[R._cell(c) for c in r] for r in reg["rows"]]
    for w in _widths(reg, rw):
        t = {"columns": reg["columns"], "rows": reg["rows"], "col_widths": w, "size": 15, "_fixed_size": True}
        dry = dict(t, rows=rows, _pad=P.TABLE_ROW_AIR)
        need = R._table(SimpleNamespace(carry_rows=None), None, 0, dry, 0, 0, rw, h, dry=True)
        rank = (need <= h + 0.01, dry["size"], -need if need < 99 else -99)
        if best is None or rank > best[0]:
            best = (rank, t)
    return best[1], best[0][0]


def _with_register(ctx, sl, n, part, items, at, size, zones, box, xa, ya, look, i, s, risk):
    x, y, w, h = box
    reg = _register(items, s, risk)
    wide = len(reg["columns"])
    share = {2: 0.58, 3: 0.48, 4: 0.46}[wide]
    mw = min(max(share * w, 3.4), 1.45 * h + 0.6)
    gap = 0.35
    rw = w - mw - gap
    table, whole = _reg_table(reg, rw, h)
    if not whole and any(_raw(it, RESPONSE) for it in items):      # no risk is left out for want of room: the responses go
        short, whole = _reg_table(_register(items, s, risk, False), rw, h)                                   # to the notes
        if whole:
            table = short
            moved(s, [f"{txt(it.get('label'))}: {txt(_raw(it, RESPONSE))}" for it in items if _raw(it, RESPONSE)])
    cells = _grid(sl, i, size, (x, y, mw, h), xa, ya, risk, s)
    _dots(ctx, sl, n, i, items, at, cells, zones, size, risk)
    P.p_table(ctx, sl, n, {"type": "table", "table": table, "_level": True}, (x + mw + gap, y, rw, h), look, i, s, None)


def _register_under(ctx, sl, n, part, items, at, size, zones, box, xa, ya, i, s, risk) -> bool:
    """In a narrow column: the map with its numbers, and the names under it in one or two lists."""
    x, y, w, h = box
    line = lambda k: {"text": f"**{k + 1}** {txt(items[k].get('label'))}", "size": 12, "numbers": False, "space_before": 2, "accent": False,    # noqa: E731
                      "prov": items[k].get("prov")}
    for cols in (1, 2):
        per = -(-len(items) // cols)
        cw = (w - 0.2 * (cols - 1)) / cols
        need = max(R._need([line(k) for k in range(c * per, min(len(items), (c + 1) * per))], cw) for c in range(cols))
        if h - need - 0.15 >= 3.0:
            cells = _grid(sl, i, size, (x, y, w, h - need - 0.15), xa, ya, risk, s)
            _dots(ctx, sl, n, i, items, at, cells, zones, size, risk)
            for c in range(cols):
                R._write(R._box(sl, x + c * (cw + 0.2), y + h - need, cw, need, f"ov_M3List{i}_{c + 1}"),
                         [line(k) for k in range(c * per, min(len(items), (c + 1) * per))], ctx, n)
            return True
    return False


register("risk_matrix", p_riskmap, ("items",), _check, min_h=3.0, archetypes=("risk_matrix",))
register("matrix3x3", p_riskmap, ("items", "cells"), _check, min_h=3.0, archetypes=("matrix_3x3",))
