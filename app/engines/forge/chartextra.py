"""Four more chart kinds, drawn natively (a PowerPoint chart the user can edit, or plain shapes):

- "diverging_bar": a signed measure against a reference (variance to plan, change since last year, premium or
  discount): horizontal bars either side of a zero line, sorted, gains and losses in two colours. A native bar chart.
- "histogram": how a set of numbers is spread. `values` (the raw numbers) and `bins` (default: a sensible count) become
  a native column chart of counts with touching bars; the bin that holds the median is highlighted.
- "dot_plot": where each item sits on one scale. One to three series (dots in their own colours); with two or more a
  line joins the lowest and highest dot of each row (a dumbbell: before and after, low and high, us and peers).
  Drawn shapes on a shared axis, labels on the dots, no axis clutter.
- "box_summary": the spread of each group in five numbers: `stats` [{min, q1, median, q3, max}] per category, or
  `groups` (raw numbers per category, from which they are computed). Whisker, box and median bar on a shared axis.

Colours are theme slots and text uses the theme's fonts, so the same drawing sits on a company template (strict.py).
Every label's number is tracked with the chart's provenance like the rest of the chart grammar (chartforms).
"""
from __future__ import annotations

import math
from statistics import median

from pptx.enum.dml import MSO_THEME_COLOR as TC
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN

from . import chartforms as CF
from . import render as R

EXTRA_KINDS = ("diverging_bar", "histogram", "dot_plot", "box_summary")
NATIVE_EXTRA = ("diverging_bar", "histogram")             # become a native bar or column chart (chartforms.category)
DRAWN_EXTRA = ("dot_plot", "box_summary")                 # drawn shapes on a shared axis


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


# ------------------------------------------------------------------ problems
def problems(c: dict) -> list[str]:
    k = c.get("kind")
    series = [se for se in c.get("series") or [] if isinstance(se, dict)]
    cats = c.get("categories") or []
    out = []
    if k == "diverging_bar":
        vals = [_num(v) for se in series[:1] for v in se.get("values") or []]
        if len(series) != 1:
            out.append(f"a diverging bar shows one signed measure: give exactly one series (got {len(series)})")
        if not any(v is not None and v < 0 for v in vals) or not any(v is not None and v > 0 for v in vals):
            out.append("a diverging bar needs values on both sides of zero; use a bar chart when they are all the same sign")
        if len(cats) < 3:
            out.append("a diverging bar needs three or more categories")
    elif k == "histogram":
        raw = [_num(v) for v in c.get("values") or []]
        if len([v for v in raw if v is not None]) < 8:
            out.append("a histogram needs 'values': eight or more raw numbers (use a column chart for a few)")
    elif k == "dot_plot":
        if not 1 <= len(series) <= 3:
            out.append(f"a dot plot takes one to three series (got {len(series)})")
        if len(cats) < 3:
            out.append("a dot plot needs three or more categories")
    elif k == "box_summary":
        st = c.get("stats")
        gr = c.get("groups")
        if not ((isinstance(st, list) and len(st) == len(cats) and all(isinstance(x, dict) for x in st)) or (
                isinstance(gr, list) and len(gr) == len(cats) and all(len([v for v in g if _num(v) is not None]) >= 4
                                                                       for g in gr if isinstance(g, list)))):
            out.append("a box summary needs 'stats' [{min, q1, median, q3, max}] or 'groups' [[raw numbers]] "
                       "(four or more each), one per category")
    return out


# ------------------------------------------------------------------ native: diverging bar and histogram
def _nice_edges(lo: float, hi: float, bins: int | None) -> list[float]:
    span = max(hi - lo, 1e-9)
    n = bins or max(5, min(12, int(round(1 + math.log2(max(2, 40)) + 1))))
    step = CF.nice_step(span, n)
    start = math.floor(lo / step + 1e-9) * step
    edges = [start]
    while edges[-1] < hi - 1e-9:
        edges.append(round(edges[-1] + step, 10))
    return edges


def histogram_chart(c: dict) -> dict:
    """The column chart of counts a histogram is (a new dict: kind column, touching bars, the median bin highlighted)."""
    raw = sorted(v for v in (_num(x) for x in c.get("values") or []) if v is not None)
    edges = _nice_edges(raw[0], raw[-1], c.get("bins") if isinstance(c.get("bins"), int) else None)
    step = edges[1] - edges[0]
    dec = c.get("decimals")
    dec = dec if isinstance(dec, int) else (0 if abs(step - round(step)) < 1e-9 else 1 if abs(step * 10 - round(step * 10)) < 1e-9 else 2)
    unit = str(c.get("unit") or "")
    sfx = {"%": "%", "x": "x", "pp": " pp"}.get(unit.strip().lower(), "")
    counts = [0] * (len(edges) - 1)
    for v in raw:
        j = min(len(counts) - 1, int((v - edges[0]) / step + 1e-9))
        counts[j] += 1
    cats = [f"{edges[i]:,.{dec}f}{sfx} to {edges[i + 1]:,.{dec}f}{sfx}" if len(edges) <= 8 else f"{edges[i]:,.{dec}f}"
            for i in range(len(counts))]
    med = median(raw)
    mj = min(len(counts) - 1, int((med - edges[0]) / step + 1e-9))
    out = {k: v for k, v in c.items() if k not in ("values", "bins")}
    out.update({"kind": "column", "categories": cats, "series": [{"name": c.get("measure") or "Count", "values": counts}],
                "unit": "", "decimals": 0, "gap_width": 8, "_histogram": True})
    if "highlight_categories" not in c:
        out["highlight_categories"] = [cats[mj]]
    if "callout" not in c and c.get("median_callout", True):
        out["callout"] = {"text": f"Median {med:,.{dec}f}{sfx}", "category": cats[mj]}
    return out


def diverging_chart(c: dict) -> dict:
    """The horizontal bar chart a diverging bar is: sorted from the largest gain to the largest loss, two colours."""
    cats = [str(v) for v in c["categories"]]
    se = c["series"][0]
    pairs = list(zip(cats, se["values"]))
    if c.get("sort", True):
        pairs.sort(key=lambda p: -(_num(p[1]) or 0.0))
    out = dict(c)
    out.update({"kind": "bar", "categories": [p[0] for p in pairs],
                "series": [dict(se, values=[p[1] for p in pairs])], "_sign_colors": True})
    return out


def native(c: dict) -> dict:
    return histogram_chart(c) if c.get("kind") == "histogram" else diverging_chart(c)


# ------------------------------------------------------------------ drawn: shared axis
def _scale(lo: float, hi: float, pad: float = 0.06):
    span = (hi - lo) or abs(hi) or 1.0
    step = CF.nice_step(span, 5)
    a = math.floor((lo - span * pad) / step) * step
    if lo >= 0 and a < 0:
        a = 0.0                                             # figures that are never negative do not get a negative axis
    b = math.ceil((hi + span * pad) / step) * step
    return a, b, step


def _ticks(a, b, step):
    t, out = a, []
    while t <= b + 1e-9:
        out.append(round(t, 10))
        t += step
    return out


def _put(ctx, sl, n, x, y, w, h, text, name, prov, size, *, bold=False, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE,
         color=TC.TEXT_1, backed=False):
    tb = R._box(sl, x, y, w, h, name, anchor)
    if backed:                                              # a label on a guide line hides the line behind its text
        tb.fill.solid()
        tb.fill.fore_color.theme_color = TC.BACKGROUND_1
    tb.text_frame.word_wrap = False
    R._write(tb, [{"text": text, "size": size, "bold": bold, "numbers": False, "align": align, "color": color,
                   "line_spacing": 1.0}])
    if prov is not None:
        ctx.track(n, text, prov)
    return tb


def _axis(ctx, sl, n, x0, x1, y, a, b, step, unit_fmt, size, prov, name):
    CF._line(sl, x0, y, x1, y, f"ov_{name}Axis", TC.TEXT_1, 0.75)
    for t in _ticks(a, b, step):
        xx = x0 + (t - a) / (b - a) * (x1 - x0)
        CF._line(sl, xx, y, xx, y + 0.06, f"ov_{name}Tick", TC.TEXT_1, 0.75)
        _put(ctx, sl, n, xx - 0.4, y + 0.07, 0.8, CF._lh(size) + 0.02, unit_fmt(t), f"ov_{name}TickLabel", None, size)


def _label_col(c, cats, size, w):
    return min(w * 0.3, max(CF._txt_w(cv, size) for cv in cats) + 0.2)


def _row_font(hl, cv):
    return cv in hl


# ------------------------------------------------------------------ drawn: dot plot
def dot_plot(ctx, sl, n, c, x, y, w, h, name="Chart"):
    cats = [str(v) for v in c["categories"]]
    series = [se for se in c["series"] if isinstance(se, dict)]
    rows = [[_num(v) for v in se["values"]] for se in series]
    allv = [v for r_ in rows for v in r_ if v is not None]
    dec, usfx, unit = CF._dec_usfx(c, allv)
    size = R.T["label"]
    prov = CF._prov(ctx, c)
    hl = {str(v) for v in c.get("highlight_categories") or []}
    order = list(range(len(cats)))
    if c.get("sort", True) and len(series) >= 1:
        order.sort(key=lambda j: -(rows[0][j] if rows[0][j] is not None else -1e18))
    cats2 = [cats[j] for j in order]
    k = len(cats2)
    lw = _label_col(c, cats2, size, w)
    legend_h = 0.34 if len(series) > 1 else 0.0
    axis_h = CF._lh(size) + 0.2
    top = y + 0.05
    px0, px1 = x + lw + 0.6, x + w - 0.55
    ph = h - axis_h - legend_h - 0.1
    rh = ph / k
    a, b, step = _scale(min(allv), max(allv))
    sx = lambda v: px0 + (v - a) / (b - a) * (px1 - px0)  # noqa: E731
    fmt = lambda v: CF.fmt_num(v, dec, usfx)               # noqa: E731
    pal = [TC.ACCENT_1, TC.TEXT_2, TC.ACCENT_6]
    d = 0.2
    for r_, j in enumerate(order):
        cy = top + rh * (r_ + 0.5)
        CF._line(sl, px0, cy, px1, cy, "ov_DotTrack", TC.ACCENT_6, 0.5, "sysDot")
        vals = [(i, rows[i][j]) for i in range(len(series)) if rows[i][j] is not None]
        if not vals:
            continue
        lo_i, hi_i = min(vals, key=lambda t: t[1]), max(vals, key=lambda t: t[1])
        if len(vals) > 1:
            CF._line(sl, sx(lo_i[1]), cy, sx(hi_i[1]), cy, "ov_DotSpan", TC.ACCENT_6, 3.0)
        bold = cats2[r_] in hl
        _put(ctx, sl, n, x, cy - rh / 2, lw, rh, cats2[r_], "ov_DotCategory", None, size, bold=bold, align=PP_ALIGN.RIGHT)
        for i, v in vals:
            col = pal[i % 3] if (not hl or bold or len(series) > 1) else TC.ACCENT_6
            dot = R._fill(sl, sx(v) - d / 2, cy - d / 2, d, d, col, "ov_Dot", MSO_SHAPE.OVAL)
            dot.line.color.theme_color = TC.BACKGROUND_1
            dot.line.width = R.Pt(1.0)
            left = len(vals) > 1 and v == lo_i[1] and lo_i[1] != hi_i[1]
            text = fmt(v)
            tw = CF._txt_w(text, size, bold) + 0.08
            lx = sx(v) - d / 2 - 0.04 - tw if left else sx(v) + d / 2 + 0.04
            _put(ctx, sl, n, lx, cy - CF._lh(size) / 2 - 0.02, tw, CF._lh(size) + 0.04, text, "ov_DotValue", prov, size,
                 bold=bold, align=PP_ALIGN.RIGHT if left else PP_ALIGN.LEFT, backed=True)
    _axis(ctx, sl, n, px0, px1, top + ph + 0.04, a, b, step, lambda t: CF.fmt_num(t, 0 if step >= 1 else dec, usfx), size,
          prov, "Dot")
    if legend_h:
        lx = px0
        for i, se in enumerate(series):
            R._fill(sl, lx, y + h - 0.26, 0.16, 0.16, pal[i % 3], "ov_DotLegendKey", MSO_SHAPE.OVAL)
            nm = str(se.get("name", ""))
            tw = CF._txt_w(nm, size) + 0.1
            _put(ctx, sl, n, lx + 0.2, y + h - 0.32, tw, 0.28, nm, "ov_DotLegend", None, size, align=PP_ALIGN.LEFT)
            lx += 0.2 + tw + 0.25
    _callout_drawn(ctx, sl, n, c, cats2, top, rh, px0, px1, sx, rows, order, size, prov)
    return None


def _callout_drawn(ctx, sl, n, c, cats2, top, rh, px0, px1, sx, rows, order, size, prov):
    """The so-what box on a drawn chart: in the empty part of the plot, beside the row it is about."""
    co = c.get("callout")
    if not (isinstance(co, dict) and R._txt(co.get("text") or "").strip()):
        return
    text = R._txt(co["text"]).strip()
    lines = CF._wrap_words(text, 2.4, size)[:3]
    bw = min(2.7, max(CF._txt_w(ln, size, True) for ln in lines) + 0.3)
    bh = len(lines) * CF._lh(size) + 0.14
    ri = next((i for i, cv in enumerate(cats2) if str(cv) == str(co.get("category"))), None)
    # the empty side of the plot: right of the farthest dot in the rows the box would cover, else left of the nearest
    occupied = []
    for r_, j in enumerate(order):
        xs = [sx(rows[i][j]) for i in range(len(rows)) if rows[i][j] is not None]
        if xs:
            occupied.append((top + rh * r_, top + rh * (r_ + 1), min(xs) - 0.2, max(xs) + 0.75))
    best = None
    cy0 = top + rh * (ri + 0.5) if ri is not None else top
    steps_y = max(1, int(((top + rh * len(cats2)) - top - bh) / 0.1))
    for iy in range(steps_y + 1):
        y0 = top + ((rh * len(cats2)) - bh) * iy / steps_y
        for side in ("right", "left"):
            x0 = px1 - bw if side == "right" else px0
            box = (x0, x0 + bw, y0, y0 + bh)
            if any(o[2] - 0.08 < box[1] and o[3] + 0.08 > box[0] and o[0] - 0.08 < box[3] and o[1] + 0.08 > box[2]
                   for o in occupied):
                continue
            dist = abs((y0 + bh / 2) - cy0)
            if best is None or dist < best[0]:
                best = (dist, x0, y0)
    if best is None:
        return                                              # no clear spot: no box, the takeaway panel carries it
    _, x0, y0 = best
    shp = R._fill(sl, x0, y0, bw, bh, TC.BACKGROUND_1, "ov_Callout", MSO_SHAPE.RECTANGLE)
    shp.line.color.theme_color = TC.ACCENT_1
    shp.line.width = R.Pt(1.0)
    R._shape_text(shp, [{"text": " ".join(lines), "size": size, "bold": True, "numbers": False, "color": TC.TEXT_1,
                         "align": PP_ALIGN.LEFT, "line_spacing": 1.0, "prov": prov}], ctx, n,
                  (x0 + 0.1, y0 + 0.05, bw - 0.2, bh - 0.1), MSO_ANCHOR.MIDDLE)


# ------------------------------------------------------------------ drawn: box summary
def _five(vals: list[float]) -> dict:
    v = sorted(vals)

    def q(p):
        i = (len(v) - 1) * p
        lo, hi = math.floor(i), math.ceil(i)
        return v[lo] + (v[hi] - v[lo]) * (i - lo)
    return {"min": v[0], "q1": q(0.25), "median": q(0.5), "q3": q(0.75), "max": v[-1]}


def box_summary(ctx, sl, n, c, x, y, w, h, name="Chart"):
    cats = [str(v) for v in c["categories"]]
    if isinstance(c.get("stats"), list):
        stats = [{k: _num(s.get(k)) for k in ("min", "q1", "median", "q3", "max")} for s in c["stats"]]
    else:
        stats = [_five([v for v in (_num(t) for t in g) if v is not None]) for g in c["groups"]]
    allv = [s[k] for s in stats for k in s if s[k] is not None]
    dec, usfx, unit = CF._dec_usfx(c, allv)
    size = R.T["label"]
    prov = CF._prov(ctx, c)
    hl = {str(v) for v in c.get("highlight_categories") or []}
    k = len(cats)
    lw = _label_col(c, cats, size, w)
    axis_h = CF._lh(size) + 0.2
    top = y + 0.05
    px0, px1 = x + lw + 0.6, x + w - 0.5
    ph = h - axis_h - 0.1
    rh = ph / k
    a, b, step = _scale(min(allv), max(allv))
    sx = lambda v: px0 + (v - a) / (b - a) * (px1 - px0)  # noqa: E731
    fmt = lambda v: CF.fmt_num(v, dec, usfx)               # noqa: E731
    bh = min(0.34, rh * 0.5)
    for r_ in range(k):
        s = stats[r_]
        if any(s[kk] is None for kk in s):
            continue
        cy = top + rh * (r_ + 0.5)
        bold = cats[r_] in hl
        _put(ctx, sl, n, x, cy - rh / 2, lw, rh, cats[r_], "ov_BoxCategory", None, size, bold=bold, align=PP_ALIGN.RIGHT)
        CF._line(sl, sx(s["min"]), cy, sx(s["max"]), cy, "ov_BoxWhisker", TC.TEXT_1, 1.0)
        for e in ("min", "max"):
            CF._line(sl, sx(s[e]), cy - bh / 3, sx(s[e]), cy + bh / 3, "ov_BoxCap", TC.TEXT_1, 1.0)
        strong = bold or not hl
        box = R._fill(sl, sx(s["q1"]), cy - bh / 2, max(0.02, sx(s["q3"]) - sx(s["q1"])), bh,
                      TC.ACCENT_1 if strong else TC.ACCENT_5, "ov_BoxBody", MSO_SHAPE.RECTANGLE)
        box.line.fill.background()
        CF._line(sl, sx(s["median"]), cy - bh / 2, sx(s["median"]), cy + bh / 2, "ov_BoxMedian",
                 TC.BACKGROUND_1 if strong else TC.TEXT_1, 2.25)
        tw = CF._txt_w(fmt(s["median"]), size, True) + 0.08
        _put(ctx, sl, n, sx(s["median"]) - tw / 2, cy - bh / 2 - CF._lh(size) - 0.02, tw, CF._lh(size) + 0.02, fmt(s["median"]),
             "ov_BoxMedianValue", prov, size, bold=True)
        for e, left in (("min", True), ("max", False)):
            t = fmt(s[e])
            tw = CF._txt_w(t, size) + 0.08
            lx = sx(s[e]) - 0.06 - tw if left else sx(s[e]) + 0.06
            _put(ctx, sl, n, lx, cy - CF._lh(size) / 2 - 0.02, tw, CF._lh(size) + 0.04, t, "ov_BoxEnd", prov, size,
                 align=PP_ALIGN.RIGHT if left else PP_ALIGN.LEFT)
    _axis(ctx, sl, n, px0, px1, top + ph + 0.04, a, b, step, lambda t: CF.fmt_num(t, 0 if step >= 1 else dec, usfx), size,
          prov, "Box")
    rows = [[s["min"], s["max"]] for s in stats]
    _callout_drawn(ctx, sl, n, c, cats, top, rh, px0, px1, sx, [[r[0] for r in rows], [r[1] for r in rows]], list(range(k)),
                   size, prov)
    return None


def draw(ctx, sl, n, c, x, y, w, h, name="Chart"):
    """The drawn kinds. Returns a frame object (an empty, outline-free rectangle that carries the alt text) so a caller
    can read its height like a chart's."""
    frame = R._fill(sl, x, y, w, h, TC.BACKGROUND_1, name, MSO_SHAPE.RECTANGLE)
    frame.fill.background()
    frame.line.fill.background()
    R._alt(frame, c.get("alt") or f"{c['kind'].replace('_', ' ')} of " + ", ".join(
        str(se.get("name", "")) for se in c.get("series") or [] if isinstance(se, dict)) or c["kind"])
    (dot_plot if c["kind"] == "dot_plot" else box_summary)(ctx, sl, n, c, x, y, w, h, name)
    frame.drawn_h = h
    return frame
