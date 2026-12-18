"""0.0.34: a segmented ring drawn in native shapes, in the style of the shapes library's sectioned circle (s022):
one block arc per point, a number badge on each, the point's figure inside its section, and a numbered legend beside
the ring with the slide's note under it. Works for 2 to 8 points, where the template has exactly five sections.

A slide of a few headline figures and a note ("30% / 170,000 / 1,693" and "why it matters") read as a row of
numbers with a box under it: the user asked for every slide to use shape diagrams like the ring of the cycle slide.
MH_RING_SLIDES=0 keeps the figures row."""
from __future__ import annotations

import math
import os
import re

from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

from . import render as R
from . import spacing as SP
from pptx.enum.dml import MSO_THEME_COLOR as TC

GAP_DEG = 2.5


def on() -> bool:
    return os.environ.get("MH_RING_SLIDES", "1") != "0"


ICON_WORDS = ((r"ice|glacier|frozen|snow", "snowflake"), (r"ground|aquifer|underground|soil", "layers"),
              (r"surface|lake|river|wetland|fresh", "droplet"), (r"ocean|sea|salt", "waves"),
              (r"plant|forest|tree|crop|leaf", "leaf"), (r"sun|solar|heat", "sun"), (r"rain|cloud", "cloud-rain"),
              (r"people|person|population", "users"), (r"money|cost|eur|usd|\$", "banknote"),
              (r"death|disaster", "triangle-alert"), (r"hunger|famine", "users"), (r"drought|drying", "sun"))


def icon_for(text: str) -> str | None:
    t = (text or "").lower()
    return next((ic for pat, ic in ICON_WORDS if re.search(pat, t)), None)


def _chart_of(p):
    return p.get("chart") if isinstance(p.get("chart"), dict) else p


def as_composed(parts: list) -> list:
    """0.0.34: a slide whose parts say one thing drawn as one composition that fills the body: figures and a note as
    a focus (one share as the picture), a near-total share chart and its note as a focus, a part-of-whole chart and
    the same parts restated on another basis as a breakdown. Else parts unchanged."""
    if not on():
        return parts
    charts = [p for p in parts if p.get("type") == "chart"]
    others = [p for p in parts if p.get("type") != "chart"]
    if len(charts) == 1 and len(others) == 1:
        c = _chart_of(charts[0])
        o = others[0]
        pw = R.part_whole(c)
        if pw and o.get("type") in ("text", "callout"):
            vals = pw["series"][0]["values"]
            if len(vals) == 2 and pw["categories"][-1] == "Rest" and vals[0] >= 80:
                dec = c.get("decimals") if isinstance(c.get("decimals"), int) else 0
                lead = R._txt(o.get("lead"))
                share = {"value": f"{vals[0]:.{dec}f}%", "label": lead or R._txt(pw["series"][0].get("name")),
                         "prov": charts[0].get("prov") or c.get("prov")}
                note = dict(o, lead=None) if lead else o
                return [{"type": "focus", "heading": charts[0].get("heading"), "share": share, "base": [],
                         "note": note, "rest_label": None, "prov": share["prov"]}]
        if pw and o.get("type") in ("label_rows", "text", "callout") and os.environ.get("MH_AREA_STORY", "1") != "0":
            cats0 = list(c.get("categories") or [])
            v0 = list(((c.get("series") or [{}])[0]).get("values") or [])
            if len(cats0) == len(v0) == 2 and max(v0) >= 80 and min(v0) > 0:
                dec = c.get("decimals") if isinstance(c.get("decimals"), int) else 1
                dsc = list(c.get("descriptors") or [])
                fmt = lambda v: f"{float(v):.{dec}f}".rstrip("0").rstrip(".") + "%"   # noqa: E731
                items = [{"value": fmt(v0[j]), "name": str(cats0[j]), "desc": R._txt(dsc[j]) if j < len(dsc) else "",
                          "share": float(v0[j]) / 100} for j in range(2)]
                items.sort(key=lambda it: -it["share"])
                return [{"type": "area", "heading": charts[0].get("heading"), "items": items, "note": o,
                         "prov": charts[0].get("prov") or c.get("prov")}]
        sb = R.share_bars(c) if o.get("type") == "stats" and os.environ.get("MH_TRACK_DUO", "1") != "0" else None
        if sb and 2 <= len(o.get("items") or []) <= 4:
            hi = set(c.get("highlight_categories") or [])
            for it in sb:
                it["hi"] = it["label"] in hi or not hi
            return [{"type": "duo", "heading": charts[0].get("heading"), "rows": sb, "figures": o,
                     "prov": charts[0].get("prov") or c.get("prov")}]
        tiles = o.get("items") if o.get("type") in ("kpi_tiles", "stats") else None
        cats = list(c.get("categories") or [])
        ser = (c.get("series") or [{}])[0]
        if pw and tiles and len(tiles) == len(cats) == len(ser.get("values") or []) and 2 <= len(cats) <= 5:
            dec = c.get("decimals") if isinstance(c.get("decimals"), int) else 1
            rows = []
            for j, (k, v) in enumerate(zip(cats, ser["values"])):
                t_ = tiles[j] if isinstance(tiles[j], dict) else {"value": str(tiles[j])}
                vv = f"{float(v):.{dec}f}".rstrip("0").rstrip(".") + "%"
                rows.append({"name": str(k), "desc": R._txt((c.get("descriptors") or [None] * 9)[j]),
                             "share": float(v) / 100, "value": vv, "other": R._txt(t_.get("value")),
                             "icon": t_.get("icon") or icon_for(str(k)), "prov": c.get("prov") or charts[0].get("prov")})
            unit = str(c.get("unit") or "%")
            return [{"type": "breakdown", "heading": charts[0].get("heading"), "rows": rows,
                     "basis": re.sub(r"^%\s*", "", unit) or "of the total", "other_head": R._txt(o.get("heading")),
                     "prov": c.get("prov")}]
    return as_ring(parts)


def as_ring(parts: list) -> list:
    """[focus part] for [stats (2-6 figures, one of them a share)] (+ one text or callout), else parts unchanged."""
    if not on():
        return parts
    stats = [p for p in parts if p.get("type") == "stats"]
    words = [p for p in parts if p.get("type") in ("text", "callout")]
    if len(stats) != 1 or len(stats) + len(words) != len(parts) or len(words) > 1:
        return parts
    items = [it for it in stats[0].get("items") or [] if isinstance(it, dict) and R._txt(it.get("value"))]
    if not 2 <= len(items) <= 6 or len(items) != len(stats[0].get("items") or []):
        return parts
    if stats[0].get("style") in ("ring", "progress"):
        return parts                                       # shares already drawn as gauges
    shares = [it for it in items if _pct(it.get("value")) is not None]
    if len(shares) != 1 or os.environ.get("MH_FOCUS_SHARE", "1") == "0":
        return parts                                       # unrelated figures are never drawn as slices of a whole
    rest = [it for it in items if it is not shares[0]]
    focus = {"type": "focus", "heading": stats[0].get("heading"), "share": shares[0], "base": rest,
             "prov": stats[0].get("prov")}
    if words:
        focus["note"] = words[0]
    return [focus]


def _pct(v):
    m = re.fullmatch(r"\s*(\d{1,3}(?:\.\d+)?)\s*%\s*", R._txt(v) or "")
    return float(m.group(1)) if m and float(m.group(1)) <= 100 else None


def draw_focus(ctx, sl, n, part, box, i=1):
    """One share as the picture (a 100-square waffle, its part filled) with its claim set large beside it; the other
    figures are the base it rests on (how big the study was), each with its icon; the note under them. Equal ring
    sections for 30% / 170,000 / 1,693 told the reader they were parts of one whole (user review)."""
    from .parts import _text_blocks
    x, y, w, h = box
    sh = part["share"]
    pct = _pct(sh.get("value"))
    G = max(1.6, min(h - 0.1, 0.42 * w))
    cell = G / 10
    gap = cell * 0.16
    gy = y + (h - G) / 2
    k = round(pct)
    for j in range(100):
        r_, c_ = divmod(j, 10)
        on_ = j < k
        q = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x + c_ * cell), Inches(gy + r_ * cell),
                                Inches(cell - gap), Inches(cell - gap))
        q.name = f"ov_Focus{i}_Cell{j + 1}"
        R._strip_style(q)
        q.fill.solid()
        q.fill.fore_color.theme_color = TC.ACCENT_1 if on_ else (TC.TEXT_2 if 100 - k <= 5 else TC.ACCENT_5)
        # the rest a quiet tint so the share leads (outlined white squares read as an empty form); a rest of a few
        # squares dark, so the 1% that stays is seen
        q.line.fill.background()
    rx = x + G + 0.55
    rw = x + w - rx
    yy = gy
    head = [{"text": R._txt(sh.get("value")), "size": R.bump(40), "bold": True, "heading": True, "numbers": False,
             "color": TC.ACCENT_1, "line_spacing": 1.0, "prov": sh.get("prov")},
            {"text": R._txt(sh.get("label")), "size": R.bump(16), "bold": True, "numbers": False,
             "color": TC.TEXT_1, "space_before": 2}]
    hh = R._need(head, rw) * 1.08 + 0.1
    _label(sl, ctx, n, rx, yy, rw, hh, head, f"ov_role_numeral_Focus{i}", PP_ALIGN.LEFT, MSO_ANCHOR.TOP)
    yy += hh + 0.2
    base = part.get("base") or []
    if base:
        cap = [{"text": "Based on", "size": R.bump(11), "bold": True, "numbers": False, "color": TC.TEXT_1}]
        _label(sl, ctx, n, rx, yy, rw, 0.25, cap, f"ov_FocusBaseCap{i}", PP_ALIGN.LEFT, MSO_ANCHOR.TOP)
        R._rule(sl, rx, yy + 0.27, rw, TC.ACCENT_5, 0.75, f"ov_FocusBaseRule{i}")
        yy += 0.4
        bw = (rw - 0.3 * (len(base) - 1)) / len(base)
        bh = 0
        for j, it in enumerate(base):
            bx = rx + j * (bw + 0.3)
            ic = str(it.get("icon") or "").strip()
            off = 0
            if ic:
                R._icon(sl, ic, bx - 0.04, yy, 0.42, R._txt(it.get("label")))
                off = 0.5
            bl = [{"text": R._txt(it.get("value")), "size": R.bump(22), "bold": True, "heading": True,
                   "numbers": False, "color": TC.TEXT_1, "line_spacing": 1.0, "prov": it.get("prov")},
                  {"text": R._txt(it.get("label")), "size": R.bump(12), "numbers": False, "space_before": 1}]
            need = R._need(bl, bw - off) * 1.08 + 0.08
            _label(sl, ctx, n, bx + off, yy - 0.04, bw - off, need, bl, f"ov_role_numeral_FocusBase{i}_{j + 1}",
                   PP_ALIGN.LEFT, MSO_ANCHOR.TOP)
            bh = max(bh, need)
        yy += bh + 0.25
    note = part.get("note")
    if note and gy + G - yy > 1.2:                         # the note's points as icon rows, filling the column to
        yy = _icon_rows(ctx, sl, n, note, rx, yy + 0.1, rw, gy + G - yy - 0.1, i)   # the grid's foot (a small panel
        note = None                                        # pinned to the foot left a white band above it)
    if note:
        nb = _text_blocks(note)
        if R._txt(note.get("heading")):
            nb = [{"text": R._txt(note["heading"]), "size": R.bump(13), "bold": True, "numbers": False,
                   "color": TC.TEXT_1}] + [dict(b, space_before=b.get("space_before") or 4) for b in nb]
        avail = gy + G - yy
        nh = R._need(nb, rw - 0.4) * 1.08 + 0.3
        if nh > avail:
            nb, _ok = R._fit(nb, rw - 0.4, max(0.5, avail - 0.3), 10)
            nh = max(0.6, avail)
        ny = max(yy, gy + G - nh)
        shp = R._fill(sl, rx, ny, rw, nh, TC.BACKGROUND_2, f"Callout_Focus{i}")
        R._rule(sl, rx, ny, rw, TC.ACCENT_1, 1.5, f"ov_FocusNoteRule{i}")
        R._shape_text(shp, nb, ctx, n, (rx + 0.2, ny + 0.15, rw - 0.4, nh - 0.2), MSO_ANCHOR.TOP)


def _arc(sl, cx, cy, d, t, a0, a1, color, name):
    s = sl.shapes.add_shape(MSO_SHAPE.BLOCK_ARC, Inches(cx - d / 2), Inches(cy - d / 2), Inches(d), Inches(d))
    s.name = name
    R._strip_style(s)
    s.adjustments[0] = (a0 % 360) * 0.6                    # python-pptx scales angle adjustments by 1/100000
    s.adjustments[1] = (a1 % 360) * 0.6                    # of the 60000ths OOXML stores
    s.adjustments[2] = t / d
    s.fill.solid()
    _paint(s.fill.fore_color, color)
    s.line.fill.background()
    return s


def _paint(fc, color, solid_of=None):
    tc, br = color if isinstance(color, tuple) else (color, 0.0)
    fc.theme_color = tc
    if br:
        fc.brightness = br


def _disc(sl, cx, cy, d, fill, line, name):
    s = sl.shapes.add_shape(MSO_SHAPE.OVAL, Inches(cx - d / 2), Inches(cy - d / 2), Inches(d), Inches(d))
    s.name = name
    R._strip_style(s)
    s.fill.solid()
    _paint(s.fill.fore_color, fill)
    if line is None:
        s.line.fill.background()
    else:
        _paint(s.line.color, line)
        s.line.width = Pt(1.25)
    return s


def _label(sl, ctx, n, x, y, w, h, blocks, name, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE):
    tb = R._box(sl, x, y, w, h, name, anchor)
    R._write(tb, blocks, ctx, n)
    for p in tb.text_frame.paragraphs:
        p.alignment = align
    return tb


COLORS = ((TC.ACCENT_1, 0.0), (TC.TEXT_2, 0.0), (TC.ACCENT_1, -0.45))   # blue, navy, deep blue: white text
                                                                         # reads on all three


def _color(j, k):
    return COLORS[j % 2] if k % 2 == 0 else COLORS[j % 3]


def draw(ctx, sl, n, part, box, i=1):
    x, y, w, h = box
    items = part["items"]
    k = len(items)
    note = part.get("note")
    D = max(1.6, min(h - 0.1, 0.42 * w))
    t = 0.3 * D
    cx, cy = x + D / 2 + 0.05, y + h / 2
    step = 360.0 / k
    vsize = R.bump(18) if k <= 4 else R.bump(15)
    for j, it in enumerate(items):
        a0 = 270 + j * step + GAP_DEG / 2
        a1 = a0 + step - GAP_DEG
        col = _color(j, k)
        _arc(sl, cx, cy, D, t, a0, a1, col, f"ov_Ring{i}_Seg{j + 1}")
        mid = math.radians(a0 + (step - GAP_DEG) / 2)
        r = D / 2 - t / 2
        val = R._txt(it.get("value"))
        bw = min(t * 1.9, 2 * r * math.sin(math.radians(min(80, (step - GAP_DEG) / 2))) * 1.1)
        size = vsize
        while size > 10 and R._need_w(val, size, True) * 1.15 > bw:
            size -= 1
        if R._need_w(val, size, True) * 1.15 <= bw:
            _label(sl, ctx, n, cx + r * math.cos(mid) - bw / 2, cy + r * math.sin(mid) - 0.25, bw, 0.5,
                   [{"text": val, "size": size, "bold": True, "heading": True, "numbers": False,
                     "color": TC.BACKGROUND_1, "prov": it.get("prov")}], f"ov_role_numeral_Ring{i}_Val{j + 1}")
        bd = 0.34                                          # the number badge on the ring's outer edge
        ro = D / 2
        bx, by = cx + ro * math.cos(mid), cy + ro * math.sin(mid)
        b = _disc(sl, bx, by, bd, TC.BACKGROUND_1, col, f"ov_Ring{i}_Badge{j + 1}")
        b.text_frame.margin_left = b.text_frame.margin_right = b.text_frame.margin_top = b.text_frame.margin_bottom = 0
        R._shape_text(b, [{"text": str(j + 1), "size": R.bump(11), "bold": True, "numbers": False, "color": TC.TEXT_1}],
                      ctx, n, (bx - bd / 2, by - bd / 2, bd, bd), MSO_ANCHOR.MIDDLE)
        for p in b.text_frame.paragraphs:
            p.alignment = PP_ALIGN.CENTER
    hub = D - 2 * t - 0.2                                  # an icon in the hub when the first point has one
    icon = next((str(it["icon"]) for it in items if str(it.get("icon") or "").strip()), None)
    if icon and hub > 0.6:
        R._icon(sl, icon, cx - hub * 0.3, cy - hub * 0.3, hub * 0.6, R._txt(part.get("heading")))
    # the legend: number, figure, what it measures; the note under it
    lx = x + D + 0.55
    lw = x + w - lx
    note_bl = []
    if note:
        from .parts import _text_blocks
        note_bl = _text_blocks(note)
        if R._txt(note.get("heading")):                    # the note's own heading leads it
            note_bl = [{"text": R._txt(note["heading"]), "size": R.bump(13), "bold": True, "numbers": False,
                        "color": TC.TEXT_1}] + [dict(b, space_before=b.get("space_before") or 4) for b in note_bl]
    note_h = (R._need(note_bl, lw - 0.4) * 1.08 + 0.35) if note_bl else 0
    rows_h = h - note_h - (0.25 if note_bl else 0)
    rh = max(0.55, min(0.95, rows_h / k))
    ry = y + max(0, (rows_h - rh * k) / 2) if not note_bl else y
    for j, it in enumerate(items):
        col = _color(j, k)
        yy = ry + j * rh
        b = _disc(sl, lx + 0.17, yy + rh / 2, 0.3, col, None, f"ov_RingKey{i}_{j + 1}")
        R._shape_text(b, [{"text": str(j + 1), "size": R.bump(10), "bold": True, "numbers": False,
                           "color": TC.BACKGROUND_1}], ctx, n, (lx + 0.02, yy + rh / 2 - 0.15, 0.3, 0.3),
                      MSO_ANCHOR.MIDDLE)
        for p in b.text_frame.paragraphs:
            p.alignment = PP_ALIGN.CENTER
        tx = lx + 0.5
        blocks = [{"text": R._txt(it.get("value")), "size": R.bump(16), "bold": True, "heading": True,
                   "numbers": False, "color": TC.ACCENT_1, "prov": it.get("prov")},
                  {"text": R._txt(it.get("label")), "size": R.bump(12), "numbers": False, "space_before": 1}]
        blocks, _ok = R._fit(blocks, lw - 0.5, rh - 0.05, 10)
        _label(sl, ctx, n, tx, yy, lw - 0.5, rh, blocks, f"ov_RingLegend{i}_{j + 1}", PP_ALIGN.LEFT)
        if j < k - 1:
            R._rule(sl, tx, yy + rh, lw - 0.5, TC.ACCENT_5, 0.5, f"ov_RingRule{i}_{j + 1}")
    if note_bl:
        ny = y + h - note_h
        shp = R._fill(sl, lx, ny, lw, note_h, TC.BACKGROUND_2, f"Callout_Ring{i}")
        R._rule(sl, lx, ny, lw, TC.ACCENT_1, 1.5, f"ov_RingNoteRule{i}")
        R._shape_text(shp, note_bl, ctx, n, (lx + 0.2, ny + 0.15, lw - 0.4, note_h - 0.25), MSO_ANCHOR.TOP)


def summary_flow_on() -> bool:
    return os.environ.get("MH_SUMMARY_FLOW", "1") != "0"


def flow_fits(s: dict) -> bool:
    """A summary whose points carry the story: 2 to 5 claims, no decision band, and no figure of its own beyond what
    the points say (sizing figures keep the native panel that sets them large)."""
    if not summary_flow_on() or s.get("decision"):
        return False
    pts = [p for p in s.get("points") or [] if isinstance(p, dict) and R._txt(p.get("lead") or p.get("title"))]
    if not 2 <= len(pts) <= 5:
        return False
    said = " ".join(R._plain(R._txt(v)) for p in pts for v in [p.get("lead") or ""] + list(p.get("bullets") or []))
    return not any(isinstance(m, dict) and R._txt(m.get("value")) and R._plain(R._txt(m["value"])).strip() not in said
                   for m in s.get("metrics") or [])


def draw_summary_flow(ctx, s, sl, n) -> bool:
    """An executive summary as a row of chevrons, each point's claim written on its chevron with its icon, the
    support under it, the figures that add something new in a strip at the foot. The library's chevron template put
    a bare number on each shape and the claims in cards beside it, with the same figures again in a side column
    (user review: "the title written on the visual", space left unused)."""
    pts = [p for p in s.get("points") or [] if isinstance(p, dict) and R._txt(p.get("lead") or p.get("title"))]
    if not 2 <= len(pts) <= 5:
        return False
    R._header(ctx, s, sl, n)
    x, y, w, bottom = R.LEFT, R.BODY_Y + 0.15, R.RIGHT - R.LEFT, R.BODY_B
    said = " ".join(R._plain(R._txt(v)) for p in pts for v in [p.get("lead") or ""] + list(p.get("bullets") or []))
    mets = [m for m in s.get("metrics") or [] if isinstance(m, dict) and R._txt(m.get("value"))
            and R._plain(R._txt(m["value"])).strip() not in said][:4]
    strip_h = 1.05 if len(mets) >= 2 else 0
    k = len(pts)
    ch = max(1.45, min(2.3, 0.4 * (bottom - (1.05 if len(mets) >= 2 else 0) - y)))   # the row scales with the body
    NOTCH = 0.3                                           # the chevron's point and notch, a share of its height
    tsize = R.bump(15)
    # 0.0.41 (spacing v2): the chevrons are as tall as their claims need, not 40% of the body. A 2in chevron around a
    # two-line claim left half of every arrow empty and pushed the support text into a narrow strip at the foot.
    for _ in range(2):                                    # the chevron's depth sets the text width, which sets the need
        depth_ = NOTCH * ch
        cw_ = (w + (depth_ - 0.1) * (k - 1)) / k
        tw_ = cw_ - 2 * depth_ - 0.25 - (0.52 if any(str(p.get("icon") or "").strip() for p in pts) else 0)
        need_ = max(R._need([{"text": R._txt(p.get("lead") or p.get("title")), "size": tsize, "bold": True,
                              "line_spacing": 1.0}], max(0.5, tw_)) for p in pts)
        ch = max(SP.CHEVRON_MIN, min(ch, need_ + 2 * SP.CHEVRON_PAD))
    depth = NOTCH * ch
    ov = depth - 0.1                                      # each point sits in the next notch, a white gap between
    cw = (w + ov * (k - 1)) / k
    sw0 = cw - ov - 0.25                                  # one support size for every column: the largest that
    room = bottom - strip_h - y                           # fits, then the block sits in the middle of the body
    sups = [[R._txt(b) for b in p.get("bullets") or [] if R._txt(b)] or [R._txt(p.get("text"))] for p in pts]

    def need_at(z):
        return max(R._need([{"text": t_, "size": z, "space_before": 6} for t_ in sup if t_], sw0)
                   if any(sup) else 0 for sup in sups)
    # one size for every column, measured as drawn (a column shrunk on its own set 13 pt beside three at 15), no
    # larger than the body size, and no larger than keeps SP.MEASURE_MIN characters a line in the column's width
    top_ = min(max(R.T["body"], 14), R.bump(15))      # 13-14 pt in the executive summary (house style)
    ssize = next((z for z in range(top_, 11, -1) if need_at(z) <= room - ch - 0.75 and sw0 >= SP.text_w(z)), 12)
    block = ch + 0.65 + need_at(ssize)
    every = [m for m in s.get("metrics") or [] if isinstance(m, dict) and R._txt(m.get("value"))][:4]
    if not strip_h and len(every) >= 2 and room - block > 1.25:   # short claims: the summary's key figures at the
        mets, strip_h = every, 1.05                             # foot, never a white band (P20 thin)
        room = bottom - strip_h - y
    if block < room:
        y += (room - block) * 0.5
    for j, p in enumerate(pts):
        cx = x + j * (cw - ov)
        col = COLORS[j % 2] if k % 2 == 0 else COLORS[j % 3]
        shp = sl.shapes.add_shape(MSO_SHAPE.PENTAGON if j == 0 else MSO_SHAPE.CHEVRON, Inches(cx), Inches(y),
                                  Inches(cw), Inches(ch))
        shp.name = f"ov_Flow_Chevron{j + 1}"
        shp.adjustments[0] = NOTCH
        R._strip_style(shp)
        shp.fill.solid()
        _paint(shp.fill.fore_color, col)
        shp.line.fill.background()
        lead = R._txt(p.get("lead") or p.get("title"))
        ic = str(p.get("icon") or "").strip()
        tx = cx + (0.25 if j == 0 else depth + 0.15)
        tw = cw - (tx - cx) - depth - 0.1
        if ic:
            R.draw_icon(sl, ic, tx, y + (ch - 0.42) / 2, 0.42, TC.BACKGROUND_1, lead, f"ov_Icon_Flow{j + 1}")
            tx += 0.52
            tw -= 0.52
        bl = [{"text": lead, "size": tsize, "bold": True, "numbers": False, "color": TC.BACKGROUND_1,
               "line_spacing": 1.0, "prov": p.get("prov")}]
        bl, _ok = R._fit(bl, tw, ch - 0.16, 10)
        R._shape_text(shp, bl, ctx, n, (tx, y + 0.08, tw, ch - 0.16), MSO_ANCHOR.MIDDLE)   # in the chevron itself
        d_ = NOTCH * min(cw, ch)                          # the insets count from the preset's own text rectangle:
        rl = cx + (0 if j == 0 else d_)                   # a pentagon's runs to half its point, a chevron's sits
        rr = cx + cw - (d_ / 2 if j == 0 else d_)         # between its notch and its point
        shp.text_frame.margin_left = Inches(max(0.0, tx - rl))
        shp.text_frame.margin_right = Inches(max(0.0, rr - tx - tw))
        sup = [b for b in p.get("bullets") or [] if R._txt(b)] or ([p["text"]] if R._txt(p.get("text")) else [])
        sx = cx + (0.05 if j == 0 else depth)
        sw = cw - ov - 0.25
        num = [{"text": f"{j + 1:02d}", "size": R.bump(12), "bold": True, "numbers": False, "color": TC.ACCENT_1}]
        _label(sl, ctx, n, sx, y + ch + 0.2, sw, 0.3, num, f"ov_Flow_Num{j + 1}", PP_ALIGN.LEFT, MSO_ANCHOR.TOP)
        R._rule(sl, sx, y + ch + 0.52, sw, TC.ACCENT_5, 0.75, f"ov_Flow_Rule{j + 1}")
        sb = [{"text": R._txt(b), "size": ssize, "numbers": False, "color": TC.TEXT_1,
               "space_before": 6 if q else 0, "prov": (b.get("prov") if isinstance(b, dict) else None) or p.get("prov")}
              for q, b in enumerate(sup)]
        sh_ = bottom - strip_h - (y + ch + 0.65) - 0.1
        if sb:
            sb, _ok = R._fit(sb, sw, sh_, ssize if R._need(sb, sw) <= sh_ else 10)
            _label(sl, ctx, n, sx, y + ch + 0.65, sw, sh_, sb, f"ov_Flow_Support{j + 1}", PP_ALIGN.LEFT,
                   MSO_ANCHOR.TOP)
    if strip_h:
        sy = bottom - strip_h
        R._fill(sl, x, sy, w, strip_h, TC.BACKGROUND_2, "ov_Flow_Strip")
        mw = w / len(mets)
        for j, m in enumerate(mets):
            bl = [{"text": R._txt(m.get("value")), "size": R.bump(24), "bold": True, "heading": True,
                   "numbers": False, "color": TC.ACCENT_1, "line_spacing": 1.0, "prov": m.get("prov")},
                  {"text": R._txt(m.get("label")), "size": R.bump(12), "numbers": False}]
            bl, _ok = R._fit(bl, mw - 0.5, strip_h - 0.15, 10)
            _label(sl, ctx, n, x + j * mw + 0.25, sy + 0.08, mw - 0.5, strip_h - 0.16, bl,
                   f"ov_role_numeral_Flow_Metric{j + 1}", PP_ALIGN.LEFT)
    return True


def _icon_rows(ctx, sl, n, note, x, y, w, h, i):
    """A note's heading and points as rows, each with an icon (the point's own, else one its words name, else the
    note's), hairlines between: the column fills the height it is given."""
    pts = [b if isinstance(b, dict) else {"text": str(b)} for b in note.get("bullets") or [] if R._txt(b)]
    if R._txt(note.get("text")):
        pts.insert(0, {"text": R._txt(note["text"])})
    head = R._txt(note.get("heading"))
    if head:
        R._rule(sl, x, y, w, TC.ACCENT_1, 1.5, f"ov_FocusRowsRule{i}")
        hb = [{"text": head, "size": R.bump(14), "bold": True, "numbers": False, "color": TC.TEXT_1}]
        _label(sl, ctx, n, x, y + 0.08, w, 0.4, hb, f"ov_FocusRowsHead{i}", PP_ALIGN.LEFT, MSO_ANCHOR.TOP)
        y += 0.55
        h -= 0.55
    if not pts:
        return y
    rh = h / len(pts)
    for j, b in enumerate(pts):
        ic = b.get("icon") or icon_for(R._txt(b)) or note.get("icon")
        yy = y + j * rh
        off = 0.0
        if ic:
            R._icon(sl, str(ic), x, yy + (rh - 0.5) / 2, 0.5, R._txt(b))
            off = 0.65
        bl = [{"text": R._txt(b), "size": R.bump(15), "numbers": False, "color": TC.TEXT_1, "prov": b.get("prov")}]
        bl, _ok = R._fit(bl, w - off, rh - 0.1, 11)
        _label(sl, ctx, n, x + off, yy, w - off, rh, bl, f"ov_FocusRow{i}_{j + 1}", PP_ALIGN.LEFT)
        if j < len(pts) - 1:
            R._rule(sl, x + off, yy + rh, w - off, TC.ACCENT_5, 0.5, f"ov_FocusRowRule{i}_{j + 1}")
    return y + h


def draw_breakdown(ctx, sl, n, part, box, i=1):
    """Parts of one whole as rows: icon, name and what it is, a 0-100% track filled to its share with the share
    written at its end, and the same part on a second basis in its own column. One table-like picture replaces a
    doughnut beside outlined tiles (which printed rounded shares of the plotted total and explained nothing)."""
    x, y, w, h = box
    rows = part["rows"]
    k = len(rows)
    other = any(r_.get("other") for r_ in rows)
    ow = 2.2 if other else 0
    nw = min(3.6, 0.3 * w)
    tx = x + nw + 0.3
    tw = x + w - ow - tx - 0.3
    hh = 0.4
    hdr = [(x + 0.7, nw - 0.7, "Store"), (tx, tw, part.get("basis") or "Share"),
           ((x + w - ow), ow, part.get("other_head") or "")]
    for hx, hw_, ht in hdr:
        if ht and hw_ > 0:
            _label(sl, ctx, n, hx, y, hw_, hh, [{"text": ht[0].upper() + ht[1:], "size": R.bump(11), "bold": True,
                                                  "numbers": False, "color": TC.TEXT_1}],
                   f"ov_BreakHead{i}_{int(hx * 10)}", PP_ALIGN.LEFT, MSO_ANCHOR.BOTTOM)
    R._rule(sl, x, y + hh + 0.05, w, TC.TEXT_1, 1.0, f"ov_BreakHeadRule{i}")
    y0 = y + hh + 0.15
    rh = (y + h - y0) / k
    for j, r_ in enumerate(rows):
        yy = y0 + j * rh
        if r_.get("icon"):
            R._icon(sl, str(r_["icon"]), x, yy + (rh - 0.6) / 2, 0.6, r_["name"])
        nb = [{"text": r_["name"], "size": R.bump(17), "bold": True, "numbers": False, "color": TC.TEXT_1}]
        if r_.get("desc"):
            nb.append({"text": r_["desc"], "size": R.bump(13), "numbers": False, "space_before": 2})
        nb, _ok = R._fit(nb, nw - 0.7, rh - 0.1, 10)
        _label(sl, ctx, n, x + 0.7, yy, nw - 0.7, rh, nb, f"ov_BreakName{i}_{j + 1}", PP_ALIGN.LEFT)
        bh = min(0.5, rh * 0.36)
        by = yy + (rh - bh) / 2
        vw = 1.3
        track = tw - vw - 0.15
        R._fill(sl, tx, by, track, bh, TC.BACKGROUND_1, f"ov_BreakTrack{i}_{j + 1}")   # white: shows on the card
        fw = track * min(1.0, r_["share"])
        if fw >= 0.2:
            R._fill(sl, tx, by, fw, bh, TC.ACCENT_1, f"ov_BreakBar{i}_{j + 1}")
        else:                                              # a share too thin for a bar: a dot at the track's start
            _disc(sl, tx + 0.11, by + bh / 2, 0.2, TC.ACCENT_1, None, f"ov_BreakDot{i}_{j + 1}")
        vb = [{"text": r_["value"], "size": R.bump(28), "bold": True, "heading": True, "numbers": False,
               "color": TC.ACCENT_1, "prov": r_.get("prov")}]
        _label(sl, ctx, n, tx + track + 0.15, yy, vw, rh, vb, f"ov_role_numeral_BreakVal{i}_{j + 1}",
               PP_ALIGN.LEFT)                              # its own column: never under the track (text sits below
                                                           # fills after the z-order pass), and the values align
        if other and r_.get("other"):
            ob = [{"text": r_["other"], "size": R.bump(26), "bold": True, "heading": True, "numbers": False,
                   "color": TC.TEXT_1}]
            _label(sl, ctx, n, x + w - ow, yy, ow, rh, ob, f"ov_role_numeral_BreakOther{i}_{j + 1}", PP_ALIGN.LEFT)
        if j < k - 1:
            R._rule(sl, x, yy + rh, w, TC.ACCENT_5, 0.5, f"ov_BreakRule{i}_{j + 1}")


def _rows(ctx, sl, n, rows, x, y, w, h, i, head=None):
    """Rows of (icon, bold label, text) with hairlines, filling the height given; a heading over them."""
    if head:
        R._rule(sl, x, y, w, TC.ACCENT_1, 1.5, f"ov_RowsRule{i}")
        _label(sl, ctx, n, x, y + 0.08, w, 0.4, [{"text": head, "size": R.bump(14), "bold": True, "numbers": False,
                                                  "color": TC.TEXT_1}], f"ov_RowsHead{i}", PP_ALIGN.LEFT, MSO_ANCHOR.TOP)
        y += 0.55
        h -= 0.55
    if not rows:
        return
    rh = h / len(rows)
    for j, r_ in enumerate(rows):
        yy = y + j * rh
        ic = r_.get("icon") or icon_for((r_.get("label") or "") + " " + (r_.get("text") or ""))
        off = 0.0
        if ic:
            R._icon(sl, str(ic), x, yy + (rh - 0.55) / 2, 0.55, r_.get("label") or r_.get("text") or "")
            off = 0.75
        bl = []
        if r_.get("label"):
            bl.append({"text": r_["label"], "size": R.bump(16), "bold": True, "numbers": False, "color": TC.TEXT_1})
        if r_.get("text"):
            bl.append({"text": r_["text"], "size": R.bump(14), "numbers": False, "color": TC.TEXT_1,
                       "space_before": 2, "prov": r_.get("prov")})
        bl, _ok = R._fit(bl, w - off, rh - 0.12, 10)
        _label(sl, ctx, n, x + off, yy, w - off, rh, bl, f"ov_Row{i}_{j + 1}", PP_ALIGN.LEFT)
        if j < len(rows) - 1:
            R._rule(sl, x + off, yy + rh, w - off, TC.ACCENT_5, 0.5, f"ov_RowRule{i}_{j + 1}")


def _note_rows(note):
    if note.get("type") == "label_rows":
        return [{"label": R._txt(r_.get("label")), "text": R._txt(r_.get("text")), "icon": r_.get("icon"),
                 "prov": r_.get("prov")} for r_ in note.get("rows") or [] if isinstance(r_, dict)]
    pts = [b if isinstance(b, dict) else {"text": str(b)} for b in note.get("bullets") or [] if R._txt(b)]
    if R._txt(note.get("text")):
        pts.insert(0, {"text": R._txt(note["text"])})
    return [{"label": "", "text": R._txt(b), "icon": b.get("icon"), "prov": b.get("prov")} for b in pts]


def draw_area(ctx, sl, n, part, box, i=1):
    """A whole and its sliver as two squares sized by area, the sliver set against the big square's corner, a key
    beside them (colour chip, figure, name, what it is) and the note's points as icon rows under the key. Replaces
    a big square with its labels floating over an empty middle and a column of dark label tiles (user review)."""
    x, y, w, h = box
    big, small = part["items"]
    S = max(1.8, min(h - 0.1, 0.36 * w))
    s_ = max(0.3, S * math.sqrt(small["share"] / big["share"]))
    by = y + (h - S) / 2
    sq = R._fill(sl, x, by, S, S, TC.TEXT_2, f"ov_AreaWhole{i}")
    R._shape_text(sq, [{"text": big["value"], "size": R.bump(40), "bold": True, "heading": True, "numbers": False,
                        "color": TC.BACKGROUND_1, "prov": part.get("prov")},
                       {"text": big["name"], "size": R.bump(14), "numbers": False, "color": TC.BACKGROUND_1}],
                  ctx, n, (x + 0.25, by + 0.2, S - 0.5, S - 0.4), MSO_ANCHOR.TOP)
    R._fill(sl, x + S + 0.08, by + S - s_, s_, s_, TC.ACCENT_1, f"ov_AreaSliver{i}")
    rx = x + S + 0.08 + s_ + 0.45
    rw = x + w - rx
    kw = (rw - 0.3) / 2
    kh = 0
    for j, (it, col) in enumerate(((big, TC.TEXT_2), (small, TC.ACCENT_1))):
        kx = rx + j * (kw + 0.3)
        R._fill(sl, kx, by + 0.08, 0.28, 0.28, col, f"ov_AreaChip{i}_{j + 1}")
        kb = [{"text": it["value"], "size": R.bump(26), "bold": True, "heading": True, "numbers": False,
               "color": TC.ACCENT_1 if j else TC.TEXT_1, "line_spacing": 1.0},
              {"text": it["name"], "size": R.bump(14), "bold": True, "numbers": False, "color": TC.TEXT_1,
               "space_before": 2}]
        if it.get("desc"):
            kb.append({"text": it["desc"], "size": R.bump(12), "numbers": False, "space_before": 2})
        need = R._need(kb, kw - 0.45) * 1.08 + 0.1
        _label(sl, ctx, n, kx + 0.42, by, kw - 0.42, need, kb, f"ov_role_numeral_AreaKey{i}_{j + 1}",
               PP_ALIGN.LEFT, MSO_ANCHOR.TOP)
        kh = max(kh, need)
    ry = by + kh + 0.3
    note = part.get("note") or {}
    _rows(ctx, sl, n, _note_rows(note), rx, ry, rw, by + S - ry, i, R._txt(note.get("heading")))


def draw_duo(ctx, sl, n, part, box, i=1):
    """Shares of different wholes as tracks on a 0-100% scale (label over the track, figure in its own column) on
    the left; the figures that say what it costs stacked on the right, each with its icon. One composition in place
    of a bar block over a strip of figures with an empty band between (user review)."""
    x, y, w, h = box
    rows = part["rows"]
    lw = 0.58 * w
    vw = 1.2
    tw = lw - vw - 0.15
    rh = h / len(rows)
    for j, r_ in enumerate(rows):
        yy = y + j * rh
        lab = [{"text": r_["label"], "size": R.bump(14), "numbers": False, "color": TC.TEXT_1,
                "bold": bool(r_.get("hi"))}]
        lab, _ok = R._fit(lab, tw, rh * 0.45, 10)
        _label(sl, ctx, n, x, yy + rh * 0.08, tw, rh * 0.42, lab, f"ov_DuoLab{i}_{j + 1}", PP_ALIGN.LEFT,
               MSO_ANCHOR.BOTTOM)
        bh = min(0.36, rh * 0.26)
        ty = yy + rh * 0.55
        R._fill(sl, x, ty, tw, bh, TC.BACKGROUND_1, f"ov_DuoTrack{i}_{j + 1}")
        R._fill(sl, x, ty, max(0.2, tw * r_["share"]), bh, TC.ACCENT_1 if r_.get("hi") else TC.TEXT_2,
                f"ov_DuoBar{i}_{j + 1}")
        _label(sl, ctx, n, x + tw + 0.15, ty - 0.2, vw, bh + 0.4,
               [{"text": r_["value"], "size": R.bump(24), "bold": True, "heading": True, "numbers": False,
                 "color": TC.ACCENT_1 if r_.get("hi") else TC.TEXT_1}], f"ov_role_numeral_DuoVal{i}_{j + 1}",
               PP_ALIGN.LEFT)
    fx = x + lw + 0.5
    R._fill(sl, fx - 0.25, y, 0.012, h, TC.ACCENT_5, f"ov_DuoSplit{i}")
    fw = x + w - fx
    fig = part["figures"]
    items = [it for it in fig.get("items") or [] if isinstance(it, dict)]
    head = R._txt(fig.get("heading"))
    fy, fh = y, h
    if head:
        R._rule(sl, fx, fy, fw, TC.ACCENT_1, 1.5, f"ov_DuoFigRule{i}")
        _label(sl, ctx, n, fx, fy + 0.08, fw, 0.4, [{"text": head, "size": R.bump(14), "bold": True,
                                                    "numbers": False, "color": TC.TEXT_1}],
               f"ov_DuoFigHead{i}", PP_ALIGN.LEFT, MSO_ANCHOR.TOP)
        fy += 0.55
        fh -= 0.55
    eh = fh / max(1, len(items))
    for j, it in enumerate(items):
        ey = fy + j * eh
        ic = it.get("icon") or icon_for(R._txt(it.get("value")) + " " + R._txt(it.get("label")))
        off = 0.0
        if ic:
            R._icon(sl, str(ic), fx, ey + (eh - 0.55) / 2, 0.55, R._txt(it.get("label")))
            off = 0.75
        bl = [{"text": R._txt(it.get("value")), "size": R.bump(28), "bold": True, "heading": True, "numbers": False,
               "color": TC.ACCENT_1, "line_spacing": 1.0, "prov": it.get("prov")},
              {"text": R._txt(it.get("label")), "size": R.bump(13), "numbers": False, "space_before": 2}]
        bl, _ok = R._fit(bl, fw - off, eh - 0.1, 10)
        _label(sl, ctx, n, fx + off, ey, fw - off, eh, bl, f"ov_role_numeral_DuoFig{i}_{j + 1}", PP_ALIGN.LEFT)
        if j < len(items) - 1:
            R._rule(sl, fx + off, ey + eh, fw - off, TC.ACCENT_5, 0.5, f"ov_DuoFigRule{i}_{j + 1}")
