"""Panel parts: the containers and devices of the reference decks (BCG panels, Beltone sections), as grid parts.

    label_rows        a dark label cell on the left, content on the right, rows split by thin (or dashed) rules
                      (Beltone "Transaction Summary", the BCG barrier / lever / impact matrix)
    kpi_tiles         framed figure tiles: the value with its unit set small ("USD 298 mn"), a caption under it
    chevrons          filled chevrons with phase labels, dates above, bullets under (timeline, roadmap)
    badge_list        a list of points, each on a numbered (or icon) badge in a circle
    insights          a dashed "Key insights" box
    benchmark_cards   one card per peer or case with fixed rows (Model / Impact / figure), the rows aligned across
    impact_flow       an evidence block, a funnel, and an impact block it leads to

Each part takes the height it is given and fills it (a panel never leaves its region half empty); text is fitted by
measurement (R._fit / R._need / _fit_trim) and what cannot fit at the floor size is cut, noted and reported, like
every other part. Every colour is a theme colour: the dark of the header cells and tiles is the master's dk2 ("brand
dark"), the emphasis is accent1, so a client master recolours all of it. The parts register with the diagrams
(they are exhibits: they take the height they are given) and measure through MEASURE.
"""
from __future__ import annotations

import re

from pptx.enum.dml import MSO_THEME_COLOR as TC
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

from . import parts as P
from . import render as R
from .diagrams import register

GUT = 0.12            # between cells of one part
BORDER = TC.ACCENT_5  # a thin border / rule
DARK = TC.TEXT_2      # brand dark (dk2): label cells, tiles, impact blocks
WHITE = TC.BACKGROUND_1
CAP = 6               # most rows / tiles / phases / cards a part takes


def _dicts(v, cap, i, s, what, key="text"):
    raw = [x if isinstance(x, dict) else {key: str(x)} for x in (v or []) if x not in (None, "")]
    if len(raw) > cap:
        P._note(s, f"part {i}: {what} left out: " + "; ".join(P._txt(x) for x in raw[cap:]))
    return raw[:cap]


def _put(ctx, n, s, shp, blocks, w, h, what, anchor=MSO_ANCHOR.MIDDLE, margins=(0.08, 0.04, 0.08, 0.04), grow=0):
    """Fit blocks into a shape (grow up to `grow` type steps first, cut what cannot fit at the floor) and write them
    into it."""
    iw, ih = w - margins[0] - margins[2], h - margins[1] - margins[3]
    bl = R._grow(blocks, iw, ih, grow) if grow else blocks
    bl = P._fit_trim(bl, iw, ih, s, what, ctx, n)
    P._in_shape(shp, bl, ctx, n, margins, anchor)
    return shp


def _tbox(sl, x, y, w, h, name):
    tb = sl.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tb.name = name
    return tb


def _line(sl, x0, y0, x1, y1, color=BORDER, weight=0.75, dash=False, name="ov_Rule"):
    c = sl.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x0), Inches(y0), Inches(x1), Inches(y1))
    c.name = name
    R._strip_style(c)
    c.line.color.theme_color = color
    c.line.width = Pt(weight)
    if dash:
        c.line.dash_style = 4
    return c


def _body_blocks(it, size, color=TC.TEXT_1, lead_bold=True):
    """A cell's words: its text (or lead), then its bullets."""
    bl = []
    t = it.get("text") or it.get("lead")
    if t:
        bl.append({"text": P._txt(t), "size": size, "color": color, "bold": False, "prov": it.get("prov")})
    for b in it.get("bullets") or []:
        b = b if isinstance(b, dict) else {"text": str(b)}
        bl.append({"text": P._txt(b), "size": size, "bullet": True, "space_before": 3 if bl else 0, "color": color,
                   "prov": b.get("prov")})
    return bl


def _spread(need, h, gap=0.0):
    """Row heights: each its need, the spare height shared out equally (the part fills its box); when the needs exceed
    h, they shrink in proportion."""
    k = len(need)
    room = h - gap * (k - 1)
    tot = sum(need)
    if tot <= room:
        extra = (room - tot) / k
        return [x + extra for x in need], 0.0
    return [x * room / tot for x in need], tot - room


# ------------------------------------------------------------------ label rows
def _lr_geom(part, w):
    lw = min(2.7, max(1.25, 0.27 * w))
    return lw, w - lw - GUT


def _lr_need(part, w, z):
    rows = [r for r in (part.get("rows") or []) if isinstance(r, dict)][:CAP]
    lw, cw = _lr_geom(part, w)
    out = []
    for r in rows:
        lab = [{"text": P._txt(r.get("label") or r.get("title")), "size": R.bump(12) + z, "bold": True}]
        cb = _body_blocks(r, R.bump(12) + z)
        out.append(max(R._need(lab, lw - 0.2) + 0.12, R._need(cb, cw - 0.12) + 0.16, 0.5))
    return out


def _lr_check(p, i):
    errs = []
    rows = p.get("rows")
    if not isinstance(rows, list) or not 2 <= len(rows) <= CAP:
        errs.append(f"'rows' needs 2 to {CAP} entries {{label, text or bullets}} (got "
                    f"{len(rows) if isinstance(rows, list) else 0})")
        return errs
    for j, r in enumerate(rows, 1):
        if not isinstance(r, dict) or not P._txt(r.get("label") or r.get("title")):
            errs.append(f"row {j} has no 'label' (the dark cell on the left)")
        elif not (r.get("text") or r.get("bullets") or r.get("lead")):
            errs.append(f"row {j} has no 'text' or 'bullets' (the content on the right)")
        elif len(P._txt(r.get("label")).split()) > 8:
            errs.append(f"row {j} label is {len(P._txt(r.get('label')).split())} words: keep it to 8 or fewer")
    return errs


def p_label_rows(ctx, sl, n, part, box, look, i, s, card):
    x, y, w, h = box
    rows = _dicts(part.get("rows"), CAP, i, s, "rows", "label")
    k = len(rows)
    lw, cw = _lr_geom(part, w)
    room = max(0, P.MAX_BUMP.get(R.DENSITY["mode"], 3) - int(part.get("_bump") or 0))
    z = 0
    for step in range(min(room, 3), -1, -1):                 # the largest type step at which the rows fit the height
        if sum(_lr_need(part, w, step)) <= h:
            z = step
            break
    heights, _ = _spread(_lr_need(part, w, z), h)
    dashed = bool(part.get("dashed"))
    hl = part.get("highlight")
    from .compose import meaning_icon
    from .auto_icons import wanted as AI_on
    taken: list = []
    icos = []
    for r in rows:                                           # an icon for each row's label where the cell has room
        ic = (R.icon_concept(r.get("icon")) if r.get("icon") else None) or meaning_icon(
            P._txt(r.get("label") or r.get("title")), taken)
        icos.append(ic if ic and ic not in taken and R.POINTS["on"] and AI_on() else None)
        taken.append(ic)
    icon_w = 0.5 if (k <= 5 and lw >= 2.1 and min(heights) >= 0.62 and all(icos)) else 0
    lz = R.bump(12) + z                                      # one size for every label cell: the one that fits all
    for r, rh in zip(rows, heights):                         # ("Customer concentration" at 13 pt beside "Workforce"
        b_ = P._words_fit([{"text": P._txt(r.get("label") or r.get("title")), "size": lz, "bold": True}],
                          lw - 0.22 - icon_w, P.FLOOR)                # at 16 read as two different rules)
        lz = min([lz] + [int(x.get("size") or lz) for x in b_])
        while lz > P.FLOOR and R._need([{"text": P._txt(r.get("label") or r.get("title")), "size": lz, "bold": True}],
                                       lw - 0.22 - icon_w) > rh - 0.16:
            lz -= 1
    ry = y
    for j, (r, rh) in enumerate(zip(rows, heights)):
        vg = 0.04
        cell = P._shape(sl, MSO_SHAPE.RECTANGLE, x, ry + vg, lw, rh - 2 * vg, f"ov_LabelCell{i}_{j + 1}",
                        fill=TC.ACCENT_1 if hl == j else DARK)
        lab = [{"text": P._txt(r.get("label") or r.get("title")), "size": lz, "bold": True,
                "numbers": False, "color": WHITE, "align": PP_ALIGN.LEFT}]
        drawn = None
        if icon_w and icos[j]:
            d_ = min(0.34, rh * 0.45)
            drawn = R.draw_icon(sl, icos[j], x + 0.12, ry + rh / 2 - d_ / 2, d_, WHITE,
                                P._txt(r.get("label") or r.get("title")), f"ov_Icon_row{i}_{j + 1}")
        _put(ctx, n, s, cell, lab, lw, rh - 2 * vg, f"the label of row {j + 1} of part {i}",
             margins=(0.12 + (icon_w if drawn is not None else 0), 0.04, 0.1, 0.04))
        body = _tbox(sl, x + lw + GUT, ry, cw, rh, f"ov_RowText{i}_{j + 1}")
        _put(ctx, n, s, body, _body_blocks(r, R.bump(12) + z), cw, rh, f"row {j + 1} of part {i}",
             margins=(0.06, 0.04, 0.06, 0.04))
        if j < k - 1:
            _line(sl, x, ry + rh, x + w, ry + rh, BORDER if not dashed else TC.TEXT_2, 0.75, dashed,
                  f"ov_RowRule{i}_{j + 1}")
        ry += rh


def m_label_rows(part, w, bump=0):
    need = sum(_lr_need(part, w, 0))
    return need * 0.88, need, 99.0


# ------------------------------------------------------------------ KPI tiles
_VALUE_RE = re.compile(r"^\s*(?P<pre>[A-Za-z]{2,4}\b)?\s*(?P<sym>[$€£])?\s*(?P<num>[~<>≈+\-−]?\d[\d,]*(?:\.\d+)?)\s*"
                       r"(?P<suf>[A-Za-z]{1,6}(?:\s?/\s?\w+)?|%|x|×)?\s*$")
KPI_SIZES = (60, 54, 48, 44, 40, 36, 32, 28, 24, 20)


def split_value(it) -> list[tuple[str, float]]:
    """The tile's figure as runs (text, size scale): the number at full size, a word unit or currency code ("USD",
    "mn", "bp", "pts") at 45 %, a symbol or %, x at full size. 'prefix' / 'unit' / 'suffix' keys win over parsing."""
    v = P._plain(str(it.get("value") if it.get("value") is not None else ""))
    pre, suf = it.get("prefix"), it.get("suffix") or it.get("unit")
    if pre is not None or suf is not None:
        out = []
        if pre:
            out.append((str(pre) + " ", 0.45))
        out.append((v, 1.0))
        if suf:
            out.append((" " + str(suf), 0.45))
        return out
    m = _VALUE_RE.match(v)
    if not m:
        return [(v, 1.0)]
    out = []
    if m.group("pre"):
        out.append((m.group("pre") + " ", 0.45))
    if m.group("sym"):
        out.append((m.group("sym"), 1.0))
    out.append((m.group("num"), 1.0))
    sf = m.group("suf")
    if sf:
        small = sf.lower() not in ("%", "x", "×")
        out.append((((" " if small and len(sf) > 1 else "") + sf), 0.45 if small and len(sf) > 1 else 1.0))
    return out


def _runs_w(runs, size):
    return sum(P._head_w(t, size * sc) for t, sc in runs)


def _kpi_items(part, i=0, s=None):
    raw = _dicts(part.get("items"), 6, i, s, "figures", "label")
    out = []
    for it in raw:
        if "value" not in it:
            continue
        out.append(it)
    return out


def _kpi_check(p, i):
    items = p.get("items")
    if not isinstance(items, list) or not 2 <= len(items) <= 6:
        return [f"'items' needs 2 to 6 tiles {{value, label}} (got {len(items) if isinstance(items, list) else 0}); "
                "one figure alone is not a slide: add its context (peers, trend, drivers)"]
    errs = []
    for j, it in enumerate(items, 1):
        if not isinstance(it, dict) or it.get("value") in (None, ""):
            errs.append(f"tile {j} has no 'value'")
        elif not it.get("label"):
            errs.append(f"tile {j} has no 'label' (the caption under the figure)")
    return errs


def _kpi_para(tf, runs, size, color, first=True):
    p = tf.paragraphs[0] if first else tf.add_paragraph()
    p.alignment = PP_ALIGN.CENTER
    p.line_spacing = Pt(R._pitch(size, 1.0))
    for t, sc in runs:
        r = p.add_run()
        r.text = t
        R._set_font(r, max(8, round(size * sc)), color, True, False, True)
    return p


def p_kpi_tiles(ctx, sl, n, part, box, look, i, s, card):
    x, y, w, h = box
    items = _kpi_items(part, i, s)
    k = len(items)
    cols, rows = P._stat_grid(k, w, h, GUT)
    if rows == 1 and 2 <= k <= 4 and h / k >= 0.9 and (h > 2.2 or w / k < 1.6):     # tall narrow boxes with a figure in the middle: one
        cols, rows = 1, k                                  # under another, the figure larger (0.0.52)
    gap, side = 0.14, R.GUT                                # side by side a gutter apart, like every other pair of cards
    tw, th = (w - side * (cols - 1)) / cols, (h - gap * (rows - 1)) / rows
    cap_sz = R.bump(12)
    iw = tw - 0.3
    figures = [split_value(it) for it in items]
    small = [any(sc < 1 for _t, sc in rs) for rs in figures]
    if any(small) and not all(small):                      # "1.5 days" beside "50%": one size in every tile
        figures = [[(t, 1.0) for t, _sc in rs] for rs in figures]

    def caption(it):
        out = [{"text": P._txt(it.get("label")), "size": cap_sz, "numbers": False, "align": PP_ALIGN.CENTER,
                "space_before": 4}]
        if it.get("delta") and re.search(r"\d", str(it["delta"])):
            out.append({"text": str(it["delta"]), "size": R.bump(11), "bold": True, "numbers": False,
                        "color": TC.ACCENT_1, "align": PP_ALIGN.CENTER, "space_before": 2})
        return out
    size = next((z for z in KPI_SIZES if all(             # the largest figure that fits every tile and leaves room
        _runs_w(rs, z) <= iw * 0.9 and R._pitch(z, 1.0) / 72 + R._need(caption(it), iw) <= th - 0.14
        for rs, it in zip(figures, items))), KPI_SIZES[-1])
    for j, it in enumerate(items):
        r_, c_ = divmod(j, cols)
        tx, ty = x + c_ * (tw + side), y + r_ * (th + gap)
        tile = P._shape(sl, MSO_SHAPE.RECTANGLE, tx, ty, tw, th, f"ov_role_numeral_Kpi{i}_{j + 1}", fill=WHITE,
                        line=DARK, weight=1.25)
        runs = figures[j]
        cap, ok = R._fit(caption(it), iw, max(0.2, th - 0.14 - R._pitch(size, 1.0) / 72), P.FLOOR)
        tf = tile.text_frame
        tf.word_wrap = True
        bp = tf._txBody.find("{http://schemas.openxmlformats.org/drawingml/2006/main}bodyPr")
        for c in list(bp):
            bp.remove(c)
        for a in list(bp.attrib):
            del bp.attrib[a]
        tf.margin_left = tf.margin_right = Inches(0.15)
        tf.margin_top = tf.margin_bottom = Inches(0.07)
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        _kpi_para(tf, runs, size, DARK)
        ctx.track(n, "".join(t for t, _ in runs), it.get("prov"))
        for b in cap:
            p = tf.add_paragraph()
            p.alignment = PP_ALIGN.CENTER
            if b.get("space_before"):
                p.space_before = Pt(b["space_before"])
            p.line_spacing = Pt(R._pitch(b["size"]))
            R._rich(p, b["text"], b["size"], b.get("color", TC.TEXT_1), b.get("bold", False), False)
            ctx.track(n, b["text"], it.get("prov"))
        if not ok:
            ctx.miss(n, f"figure {j + 1} of part {i}", 3)


def m_kpi_tiles(part, w, bump=0):
    items = _kpi_items(part)
    k = max(1, len(items))
    cols = min(k, 4) if w >= 6.5 else 2
    rows = -(-k // cols)
    return rows * 1.15, rows * 1.5, 99.0


# ------------------------------------------------------------------ chevron process
def _ch_phases(part, i=0, s=None):
    src = part.get("phases") or part.get("steps") or part.get("milestones") or []
    return _dicts(src, CAP, i, s, "phases", "label")


def _ch_check(p, i):
    ph = p.get("phases")
    if not isinstance(ph, list) or not 2 <= len(ph) <= CAP:
        return [f"'phases' needs 2 to {CAP} entries {{label, date, bullets}} (got {len(ph) if isinstance(ph, list) else 0})"]
    errs = []
    for j, st in enumerate(ph, 1):
        if not isinstance(st, dict) or not P._txt(st.get("label") or st.get("title")):
            errs.append(f"phase {j} has no 'label' (the word in the chevron)")
        elif len(P._txt(st.get("label") or st.get("title")).split()) > 5:
            errs.append(f"phase {j} label is longer than 5 words: the chevron holds a short name; put the rest in 'bullets'")
    return errs


def _ch_geom(k, w):
    d, g = 0.22, 0.05
    pitch = (w + 0.12) / k
    return d, g, pitch, pitch - 0.12


def _ch_plan(part, w, z, i=0, s=None):
    ph = _ch_phases(part, i, s)
    k = len(ph)
    d, g, pitch, colw = _ch_geom(k, w)
    tw = pitch + d - g - 2 * d - 0.04
    dates = [[{"text": P._txt(p_.get("date")), "size": R.bump(12) + z, "bold": True, "numbers": False,
               "color": TC.ACCENT_1, "align": PP_ALIGN.LEFT}] for p_ in ph]
    dh = (max(R._need(dt, colw) for dt in dates if dt[0]["text"]) + 0.02) if any(dt[0]["text"] for dt in dates) else 0.0
    labs = [[{"text": P._txt(p_.get("label") or p_.get("title")), "size": R.bump(12) + z, "bold": True,
              "numbers": False, "color": WHITE}] for p_ in ph]
    ch = min(0.95, max(0.5, max(R._need(lb, tw) for lb in labs) + 0.18))
    bul = [([{"text": P._txt(p_["value"]), "size": R.bump(14) + z, "bold": True, "numbers": False, "color": TC.ACCENT_1}]
            if P._txt(p_.get("value")) else []) + _body_blocks(p_, R.bump(11) + z) for p_ in ph]
    bh = max([R._need(b, colw - 0.2) for b in bul if b] or [0.0]) + 0.2
    return ph, dates, dh, labs, ch, bul, bh, (d, g, pitch, colw, tw)


def _valued(part) -> bool:
    """Phases that carry a figure and no date are the steps of a value chain (the figure was drawn nowhere)."""
    from .diagrams import chain
    ph = _ch_phases(part)
    return len(ph) >= 2 and not any(P._txt(p_.get("date")) for p_ in ph) and sum(bool(chain.figure(p_)) for p_ in ph) >= len(ph) / 2


def p_chevrons(ctx, sl, n, part, box, look, i, s, card):
    if _valued(part):
        from .diagrams import chain
        return chain.p_value_chain(ctx, sl, n, part, box, look, i, s, card)
    x, y, w, h = box
    few = _ch_phases(part, i, s) if part.get("_alone") else []
    if 2 <= len(few) <= 5 and m_chevrons(part, w)[1] < 0.5 * h:   # phases of a few words on a page of their own:
        units = P.step_units([dict(p_, title=p_.get("label") or p_.get("title"), when=p_.get("date")) for p_ in few])
        return P.draw_phases(ctx, sl, n, s, units, box, hl=part.get("highlight"), name=f"Phase{i}_")   # they read large
    room = max(0, P.MAX_BUMP.get(R.DENSITY["mode"], 3) - int(part.get("_bump") or 0))
    z = 0
    for step in range(min(room, 3), -1, -1):
        pl = _ch_plan(part, w, step, i, s)
        if pl[2] + pl[4] + 0.1 + pl[6] <= h:
            z = step
            break
    ph, dates, dh, labs, ch, bul, bh, (d, g, pitch, colw, tw) = _ch_plan(part, w, z, i, s)
    k = len(ph)
    hl = part.get("highlight")
    body_h = h - dh - ch - 0.1
    for j, st in enumerate(ph):
        sx = x + j * pitch
        sw = pitch + d - g if j < k - 1 else w - j * pitch
        if dh:
            dtb = _tbox(sl, sx, y, colw, dh, f"ov_ChevDate{i}_{j + 1}")
            _put(ctx, n, s, dtb, dates[j], colw, dh, f"the date of phase {j + 1} of part {i}", MSO_ANCHOR.BOTTOM,
                 (0.0, 0.0, 0.0, 0.02))
        if R.tiles():
            kind = MSO_SHAPE.PENTAGON if j == 0 else MSO_SHAPE.CHEVRON
            shp = P._shape(sl, kind, sx, y + dh, sw, ch, f"ov_Chev{i}_{j + 1}", fill=TC.ACCENT_1 if hl == j else DARK)
            shp.adjustments[0] = min(1.0, d / min(sw, ch))
            _put(ctx, n, s, shp, labs[j], sw, ch, f"the label of phase {j + 1} of part {i}",
                 margins=(0.1 if j == 0 else d + 0.04, 0.03, d + 0.02, 0.03))
            body = P._shape(sl, MSO_SHAPE.RECTANGLE, sx, y + dh + ch + 0.1, colw, body_h, f"ov_ChevBody{i}_{j + 1}",
                            fill=WHITE, line=BORDER, weight=0.75)
        else:                                      # a rule over each phase, its name in bold under it, no boxes
            on = hl == j
            _line(sl, sx, y + dh, sx + colw, y + dh, TC.ACCENT_1 if on else DARK, 2.0 if on else 1.0,
                  name=f"ov_ChevRule{i}_{j + 1}")
            lab = [dict(b, color=TC.ACCENT_1 if on else TC.TEXT_1) for b in labs[j]]
            _put(ctx, n, s, _tbox(sl, sx, y + dh + 0.06, colw, ch, f"ov_Chev{i}_{j + 1}"), lab, colw, ch,
                 f"the label of phase {j + 1} of part {i}", MSO_ANCHOR.TOP, (0.0, 0.03, 0.0, 0.03))
            body = _tbox(sl, sx, y + dh + ch + 0.1, colw, body_h, f"ov_ChevBody{i}_{j + 1}")
        if bul[j]:
            blk = R._grow(bul[j], colw - 0.2, body_h - 0.2, 2) if body_h > 0 else bul[j]
            _put(ctx, n, s, body, blk, colw, body_h, f"phase {j + 1} of part {i}", MSO_ANCHOR.TOP,
                 (0.1, 0.08, 0.1, 0.06))


def m_chevrons(part, w, bump=0):
    if _valued(part):
        return 2.4, 3.2, 99.0
    pl = _ch_plan(part, w, 0)
    nat = pl[2] + pl[4] + 0.1 + pl[6]
    return nat * 0.9, nat, 99.0


# ------------------------------------------------------------------ badge list
def _bd_items(part, i=0, s=None):
    return _dicts(part.get("items"), 8, i, s, "points", "title")


def _bd_check(p, i):
    it = p.get("items")
    if not isinstance(it, list) or not 2 <= len(it) <= 8:
        return [f"'items' needs 2 to 8 points {{title, text}} (got {len(it) if isinstance(it, list) else 0})"]
    return [f"point {j} has no 'title'" for j, x in enumerate(it, 1)
            if not (isinstance(x, dict) and P._txt(x.get("title") or x.get("lead") or x.get("text")))]


def _bd_blocks(it, z):
    t = P._txt(it.get("title") or it.get("lead"))
    body = it.get("text") if it.get("title") or it.get("lead") else None
    bl = []
    if t:
        bl.append({"text": t, "size": R.bump(12) + z, "bold": True, "numbers": False, "prov": it.get("prov")})
    if body:
        bl.append({"text": P._txt(body), "size": R.bump(12) + z, "space_before": 2})
    elif not (it.get("title") or it.get("lead")) and it.get("text"):
        bl = [{"text": P._txt(it["text"]), "size": R.bump(12) + z, "prov": it.get("prov")}]
    for b in it.get("bullets") or []:
        bl.append({"text": P._txt(b), "size": R.bump(11) + z, "bullet": True, "space_before": 2})
    return bl


def _bd_cols(k, w, h):
    return 2 if (k >= 4 and w >= 7.5) else 1


def p_badge_list(ctx, sl, n, part, box, look, i, s, card):
    x, y, w, h = box
    items = _bd_items(part, i, s)
    k = len(items)
    if part.get("_alone") and 2 <= k <= 5 and w >= 9 and all(P._txt(it.get("text")) for it in items):
        units = P.step_units(items)                          # a few points on a page of their own: full rows
        plan = P.step_rows_plan(units, w, h)
        if plan:
            return P.draw_step_rows(ctx, sl, n, units, box, plan, name=f"Point{i}_")
        icons = P._unit_icons(sl, s, units)
        plan = P.step_columns_plan(units, w, h, icons)
        if plan:
            return P.draw_step_columns(ctx, sl, n, units, box, plan, name=f"Point{i}_", count=False, icons=icons)
    cols = _bd_cols(k, w, h)
    rows = -(-k // cols)
    cgap = 0.3
    cw = (w - cgap * (cols - 1)) / cols
    room = max(0, P.MAX_BUMP.get(R.DENSITY["mode"], 3) - int(part.get("_bump") or 0))
    rh = h / rows
    d = min(0.5, max(0.3, rh - 0.18))
    tw = cw - d - 0.2
    z = 0
    for step in range(min(room, 2), -1, -1):
        if max(R._need(_bd_blocks(it, step), tw) for it in items) + 0.1 <= rh:
            z = step
            break
    icons = part.get("style") == "icon"
    for j, it in enumerate(items):
        c_, r_ = divmod(j, rows)                  # fill column by column: 1-4 down the left, 5-8 down the right
        cx, ry = x + c_ * (cw + cgap), y + r_ * rh
        cy = ry + rh / 2
        badge = (P._shape(sl, MSO_SHAPE.OVAL, cx, cy - d / 2, d, d, f"ov_Badge{i}_{j + 1}", fill=DARK) if R.tiles()
                 else _tbox(sl, cx, cy - d / 2, d, d, f"ov_Badge{i}_{j + 1}"))
        drawn = None
        if icons and it.get("icon"):
            drawn = R.draw_icon(sl, str(it["icon"]), cx + d * 0.2, cy - d * 0.3, d * 0.6,
                                WHITE if R.tiles() else TC.ACCENT_1, P._txt(it.get("title")), f"ov_BadgeIcon{i}_{j + 1}")
        if drawn is None:
            P._in_shape(badge, [{"text": str(j + 1), "size": max(10, round(d * 72 * 0.42)), "bold": True,
                                 "numbers": False, "heading": True, "color": WHITE if R.tiles() else TC.ACCENT_1,
                                 "align": PP_ALIGN.CENTER}],
                        ctx, n, (0, 0, 0, 0), MSO_ANCHOR.MIDDLE)
        tb = _tbox(sl, cx + d + 0.2, ry + 0.04, tw, rh - 0.08, f"ov_BadgeText{i}_{j + 1}")
        _put(ctx, n, s, tb, _bd_blocks(it, z), tw, rh - 0.08, f"point {j + 1} of part {i}", MSO_ANCHOR.MIDDLE,
             (0.0, 0.02, 0.0, 0.02))
        if r_ < rows - 1:
            _line(sl, cx, ry + rh, cx + cw, ry + rh, BORDER, 0.5, False, f"ov_BadgeRule{i}_{j + 1}")


def m_badge_list(part, w, bump=0):
    items = _bd_items(part)
    k = max(1, len(items))
    cols = _bd_cols(k, w, 99)
    rows = -(-k // cols)
    cw = (w - 0.3 * (cols - 1)) / cols
    need = max(R._need(_bd_blocks(it, 0), cw - 0.7) for it in items) + 0.16 if items else 0.6
    return rows * need * 0.85, rows * max(need, 0.7), 99.0


# ------------------------------------------------------------------ dashed insights box
def _in_check(p, i):
    b = p.get("bullets")
    if not isinstance(b, list) or not b:
        return ["'bullets' needs 1 to 5 takeaways, each one line with its figure"]
    return []


def _in_blocks(part, z=0):
    title = P._txt(part.get("heading") or part.get("title") or part.get("lead") or "Key insights")
    bl = [{"text": title, "size": R.bump(12) + z, "bold": True, "numbers": False, "color": DARK}]
    for b in (part.get("bullets") or [])[:5]:
        b = b if isinstance(b, dict) else {"text": str(b)}
        bl.append({"text": P._txt(b), "size": R.bump(12) + z, "bullet": True, "space_before": 4, "prov": b.get("prov")})
    return bl


def p_insights(ctx, sl, n, part, box, look, i, s, card):
    x, y, w, h = box
    shp = P._shape(sl, MSO_SHAPE.RECTANGLE, x, y, w, h, f"Insights{i}", fill=WHITE, line=DARK, weight=1.25)
    shp.line.dash_style = 4
    room = max(0, P.MAX_BUMP.get(R.DENSITY["mode"], 3) - int(part.get("_bump") or 0))
    z = 0
    for step in range(min(room, 2), -1, -1):
        if R._need(_in_blocks(part, step), w - 0.4) <= h - 0.2:
            z = step
            break
    _put(ctx, n, s, shp, _in_blocks(part, z), w, h, f"the insights of part {i}", MSO_ANCHOR.MIDDLE,
         (0.2, 0.1, 0.2, 0.1))


def m_insights(part, w, bump=0):
    need = R._need(_in_blocks(part), w - 0.4) + 0.3
    return need, need, need * 1.5


# ------------------------------------------------------------------ benchmark cards
def _bm_check(p, i):
    cards, rows = p.get("cards"), p.get("rows")
    errs = []
    if not isinstance(cards, list) or not 2 <= len(cards) <= 4:
        return [f"'cards' needs 2 to 4 entries {{name, cells}} (one per peer or case; got "
                f"{len(cards) if isinstance(cards, list) else 0})"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 4:
        return ["'rows' needs 1 to 4 row names (e.g. Model, Impact, Result): the same rows on every card"]
    for j, c in enumerate(cards, 1):
        if not isinstance(c, dict) or not c.get("name"):
            errs.append(f"card {j} has no 'name'")
        elif not isinstance(c.get("cells"), list) or len(c["cells"]) != len(rows):
            errs.append(f"card {j} needs {len(rows)} 'cells' (one per row name)")
    return errs


def _bm_cell(c, size):
    """A cell is a sentence, or {value, caption}: a figure (large) over its caption."""
    if isinstance(c, dict) and c.get("value") not in (None, ""):
        out = [{"text": P._plain(str(c["value"])), "size": size + 14, "bold": True, "heading": True, "numbers": False,
                "color": TC.ACCENT_1, "align": PP_ALIGN.CENTER, "prov": c.get("prov")}]
        if c.get("caption") or c.get("label"):
            out.append({"text": P._txt(c.get("caption") or c.get("label")), "size": size - 1, "numbers": False,
                        "align": PP_ALIGN.CENTER, "space_before": 2})
        return out
    return [{"text": P._txt(c), "size": size, "prov": c.get("prov") if isinstance(c, dict) else None}]


def _bm_geom(part, w):
    rows = [str(r) for r in (part.get("rows") or [])][:4]
    lw = min(1.4, max(0.8, 0.12 * w)) if any(rows) else 0.0
    cards = (part.get("cards") or [])[:4]
    k = max(1, len(cards))
    cg = 0.14
    return rows, lw, cards, k, cg, (w - lw - (0.1 if lw else 0) - cg * (k - 1)) / k


def _bm_need(part, w, z):
    rows, lw, cards, k, cg, cw = _bm_geom(part, w)
    return [max([R._need(_bm_cell((c.get("cells") or [None] * len(rows))[r], R.bump(12) + z), cw - 0.2)
                 for c in cards if isinstance(c, dict)] + [0.0]) + 0.16 for r in range(len(rows))]


def p_benchmark_cards(ctx, sl, n, part, box, look, i, s, card):
    x, y, w, h = box
    rows, lw, cards, k, cg, cw = _bm_geom(part, w)
    hdr = 0.42
    room = max(0, P.MAX_BUMP.get(R.DENSITY["mode"], 3) - int(part.get("_bump") or 0))
    z = 0
    for step in range(min(room, 2) + 5, -1, -1):              # few words in tall rows: larger type
        if sum(_bm_need(part, w, step)) <= (h - hdr - 0.08) * (0.6 if step > 2 else 1):
            z = step
            break
    heights, _ = _spread(_bm_need(part, w, z), h - hdr - 0.08)
    x0 = x + (lw + 0.1 if lw else 0)
    for c_i, c in enumerate(cards):
        cx = x0 + c_i * (cw + cg)
        P._shape(sl, MSO_SHAPE.RECTANGLE, cx, y, cw, h, f"ov_BenchCard{i}_{c_i + 1}", fill=WHITE, line=BORDER, weight=0.75)
        head = P._shape(sl, MSO_SHAPE.RECTANGLE, cx, y, cw, hdr, f"ov_BenchHead{i}_{c_i + 1}", fill=DARK)
        _put(ctx, n, s, head, [{"text": P._txt(c.get("name")), "size": R.bump(12), "bold": True, "numbers": False,
                                "color": WHITE, "align": PP_ALIGN.CENTER}], cw, hdr, f"the name of card {c_i + 1} of part {i}")
    ry = y + hdr + 0.08
    if sum(heights) < h - hdr - 0.1:                        # the rows share the page to its foot
        heights = [v + (h - hdr - 0.08 - sum(heights)) / len(heights) for v in heights]
    if heights and max(_bm_need(part, w, z)) <= sum(heights) / len(heights):    # rows of one set are one height (S8)
        heights = [sum(heights) / len(heights)] * len(heights)
    mid = any(isinstance(c_, dict) and c_.get("value") for c in cards for c_ in c.get("cells") or [])
    for r_i, (rn, rh) in enumerate(zip(rows, heights)):
        if lw:
            lab = P._shape(sl, MSO_SHAPE.RECTANGLE, x, ry + 0.03, lw, rh - 0.06, f"ov_BenchRow{i}_{r_i + 1}", fill=DARK)   # the rows'
            # names in the same dark cells as the cards' names: the table's frame reaches the foot of the page
            _put(ctx, n, s, lab, [{"text": rn, "size": R.bump(12), "bold": True, "numbers": False, "color": WHITE,
                                   "align": PP_ALIGN.CENTER}], lw, rh - 0.06, f"the row name {r_i + 1} of part {i}")
        for c_i, c in enumerate(cards):
            cx = x0 + c_i * (cw + cg)
            cells = c.get("cells") or []
            cell = cells[r_i] if r_i < len(cells) else ""
            tb = P._shape(sl, MSO_SHAPE.RECTANGLE, cx, ry + 0.03, cw, rh - 0.06, f"ov_BenchCell{i}_{c_i + 1}_{r_i + 1}",
                          fill=TC.BACKGROUND_2)             # a light field for every answer, so a tall row is not a blank
            words = _bm_cell(cell, R.bump(12) + z)
            if mid:                                         # figures are centred: the words of the other rows line up
                words = [dict(b, align=PP_ALIGN.CENTER) for b in words]
            _put(ctx, n, s, tb, words, cw, rh - 0.06, f"card {c_i + 1} row {r_i + 1} of part {i}",
                 MSO_ANCHOR.MIDDLE, (0.1, 0.04, 0.1, 0.04))
        ry += rh


def m_benchmark_cards(part, w, bump=0):
    need = 0.5 + sum(_bm_need(part, w, 0))
    return need * 0.9, need, 99.0


# ------------------------------------------------------------------ impact flow: evidence -> funnel -> impact
def _fl_check(p, i):
    ev, im = p.get("evidence"), p.get("impact")
    errs = []
    if not isinstance(ev, dict) or not (ev.get("bullets") or ev.get("items") or ev.get("text")):
        errs.append("'evidence' needs {heading, bullets}: the proof the impact rests on")
    if not isinstance(im, dict) or not (im.get("value") or im.get("items")):
        errs.append("'impact' needs {heading, value, text} (or 'items' [{value, label}]): the result the evidence leads to")
    return errs


def _fl_impacts(im):
    if im.get("items"):
        return [it for it in im["items"] if isinstance(it, dict)][:3]
    return [{"value": im.get("value"), "label": im.get("text") or im.get("label"), "prov": im.get("prov")}]


def _fl_ev_blocks(ev, z):
    bl = []
    for b in (ev.get("bullets") or ev.get("items") or ([ev["text"]] if ev.get("text") else []))[:6]:
        b = b if isinstance(b, dict) else {"text": str(b)}
        if b.get("label") and b.get("text"):
            bl.append({"text": f"**{P._txt(b['label'])}** {P._txt(b['text'])}", "size": R.bump(12) + z, "bullet": True,
                       "space_before": 5 if bl else 0, "prov": b.get("prov")})
        else:
            bl.append({"text": P._txt(b), "size": R.bump(12) + z, "bullet": True, "space_before": 5 if bl else 0,
                       "prov": b.get("prov")})
    return bl


def _fl_band(sl, ctx, n, s, x, y, w, text, name, fill):
    th = 0.32
    b = P._shape(sl, MSO_SHAPE.RECTANGLE, x, y, w, th, name, fill=fill)
    _put(ctx, n, s, b, [{"text": text, "size": R.bump(12), "bold": True, "numbers": False, "color": WHITE}], w, th,
         f"the heading {name}", margins=(0.12, 0.03, 0.12, 0.03))
    return th


def p_impact_flow(ctx, sl, n, part, box, look, i, s, card):
    x, y, w, h = box
    ev, im = part.get("evidence") or {}, part.get("impact") or {}
    horizontal = w >= 1.5 * h or w >= 8.0
    fw = 0.9 if horizontal else 0.0                    # the funnel's span along the flow
    fh = 0.7 if not horizontal else 0.0
    if horizontal:
        ew = (w - fw) * 0.56
        iw = w - fw - ew
        ex, ix = x, x + ew + fw
        ey = iy = y
        eh = ih = h
    else:
        said = R._need(_fl_ev_blocks(ev, 2), w - 0.3)
        eh = min((h - fh) * 0.6, max(0.32 + said / 0.6, (h - fh) * 0.4))      # as tall as its words need (spacing S9)
        ih = h - fh - eh
        ex = ix = x
        ew = iw = w
        ey, iy = y, y + eh + fh
    # evidence: a panel with its band
    P._shape(sl, MSO_SHAPE.RECTANGLE, ex, ey, ew, eh, f"ov_Evidence{i}", fill=TC.BACKGROUND_2, line=BORDER, weight=0.75)
    th = _fl_band(sl, ctx, n, s, ex, ey, ew, P._txt(ev.get("heading") or "Evidence"), f"ov_Evidence{i}Head", DARK)
    room = max(0, P.MAX_BUMP.get(R.DENSITY["mode"], 3) - int(part.get("_bump") or 0))
    z = 0
    for step in range(min(room + 2, 4 if horizontal else 2), -1, -1):          # short evidence steps up the scale to use its panel
        if R._need(_fl_ev_blocks(ev, step), ew - 0.3) <= 0.8 * (eh - th - 0.2):
            z = step
            break
    if horizontal is False:                                # the evidence stands on a field down to the arrow
        R._fill(sl, ex, ey + th, ew, eh - th, TC.BACKGROUND_2, f"ov_ImpactField{i}")
    tb = _tbox(sl, ex, ey + th, ew, eh - th, f"ov_EvidenceText{i}")
    _put(ctx, n, s, tb, _fl_ev_blocks(ev, z), ew, eh - th, f"the evidence of part {i}", MSO_ANCHOR.MIDDLE,
         (0.15, 0.08, 0.15, 0.08))
    # the funnel: a polygon narrowing from the evidence to the impact
    pad = 0.12
    if horizontal:
        fx0, fx1 = ex + ew + 0.08, ix - 0.08
        pts = [(fx0, ey + pad), (fx1, iy + h * 0.3), (fx1, iy + h * 0.7), (fx0, ey + h - pad)]
    else:
        fy0, fy1 = ey + eh + 0.06, iy - 0.06
        pts = [(x + pad, fy0), (x + w - pad, fy0), (x + w * 0.7, fy1), (x + w * 0.3, fy1)]
    fb = sl.shapes.build_freeform(Inches(pts[0][0]), Inches(pts[0][1]))
    fb.add_line_segments([(Inches(a), Inches(b)) for a, b in pts[1:]], close=True)
    fun = fb.convert_to_shape()
    fun.name = f"ov_Funnel{i}"
    R._strip_style(fun)
    fun.fill.solid()
    fun.fill.fore_color.theme_color = TC.ACCENT_5
    fun.line.fill.background()
    # the impact: a dark block, its figure large
    impacts = _fl_impacts(im)
    blk = P._shape(sl, MSO_SHAPE.RECTANGLE, ix, iy, iw, ih, f"ov_Impact{i}", fill=DARK)
    ith = _fl_band(sl, ctx, n, s, ix, iy, iw, P._txt(im.get("heading") or "Impact"), f"ov_Impact{i}Head", TC.ACCENT_1)
    k = len(impacts)
    horiz_i = k > 1 and iw >= 3.0 * k
    area_w, area_h = iw - 0.2, ih - ith - 0.1
    cell_w, cell_h = (area_w / k, area_h) if horiz_i else (area_w, area_h / k)
    for j, it in enumerate(impacts):
        cx = ix + 0.1 + (j * cell_w if horiz_i else 0)
        cy = iy + ith + 0.05 + (0 if horiz_i else j * cell_h)
        runs = split_value(it)
        cap = [{"text": P._txt(it.get("label")), "size": R.bump(12), "numbers": False, "color": WHITE,
                "align": PP_ALIGN.CENTER, "space_before": 4}]
        size = KPI_SIZES[-1]
        for sz in KPI_SIZES:
            if _runs_w(runs, sz) <= cell_w * 0.8 and R._pitch(sz, 1.0) / 72 + R._need(cap, cell_w) <= cell_h - 0.1:
                size = sz
                break
        cap, ok = R._fit(cap, cell_w - 0.1, max(0.2, cell_h - 0.1 - R._pitch(size, 1.0) / 72), P.FLOOR)
        t = _tbox(sl, cx, cy, cell_w, cell_h, f"ov_role_numeral_Impact{i}_{j + 1}")
        tf = t.text_frame
        tf.word_wrap = True
        tf.margin_left = tf.margin_right = Inches(0.05)
        tf.margin_top = tf.margin_bottom = Inches(0.03)
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        _kpi_para(tf, runs, size, WHITE)
        ctx.track(n, "".join(tx for tx, _ in runs), it.get("prov"))
        for b in cap:
            p = tf.add_paragraph()
            p.alignment = PP_ALIGN.CENTER
            if b.get("space_before"):
                p.space_before = Pt(b["space_before"])
            p.line_spacing = Pt(R._pitch(b["size"]))
            R._rich(p, b["text"], b["size"], WHITE, False, False)
            ctx.track(n, b["text"], it.get("prov"))
        if not ok:
            ctx.miss(n, f"the impact of part {i}", 3)
    del blk


def m_impact_flow(part, w, bump=0):
    return 2.4, 3.0, 99.0


# ------------------------------------------------------------------ registration
MEASURE = {"label_rows": m_label_rows, "kpi_tiles": m_kpi_tiles, "chevrons": m_chevrons, "badge_list": m_badge_list,
           "insights": m_insights, "benchmark_cards": m_benchmark_cards, "impact_flow": m_impact_flow}

register("label_rows", p_label_rows, ("rows",), _lr_check, min_h=1.6)
register("kpi_tiles", p_kpi_tiles, ("items",), _kpi_check, min_h=1.2)
register("chevrons", p_chevrons, ("phases", "steps", "milestones"), _ch_check, min_h=1.8)
register("badge_list", p_badge_list, ("items",), _bd_check, min_h=1.6)
register("insights", p_insights, ("bullets",), _in_check, min_h=0.9)
register("benchmark_cards", p_benchmark_cards, ("cards",), _bm_check, min_h=2.4)
register("impact_flow", p_impact_flow, ("evidence", "impact"), _fl_check, min_h=2.2)

# For the planner prompt (build.py _ARCH, owned elsewhere): splice PROMPT_DOC after the evidence part's description.
PROMPT_DOC = '''  Panel parts (they fill their region; prefer them to bare text or a lone big number):
  label_rows {"rows": 2-6 x {"label": <= 8 words (dark cell), "text" or "bullets"}, "dashed": bool} - a summary or
  matrix of parameters (transaction terms, barriers / levers / impact); kpi_tiles {"items": 2-6 x {"value": "USD 298
  mn" (the unit is styled small), "label": caption, "delta"}} - framed figures, with context beside them, never alone
  on a slide; chevrons {"phases": 2-6 x {"label": <= 5 words, "date", "bullets"}, "highlight": index} - a timeline or
  roadmap; badge_list {"items": 2-8 x {"title", "text"}, "style": "number"|"icon" (then "icon": one word)} -
  numbered points; insights {"heading": "Key insights", "bullets": 1-5 one-line takeaways} - a dashed box under an
  exhibit; benchmark_cards {"rows": 1-4 row names (Model, Impact, Result), "cards": 2-4 x {"name": peer or case,
  "cells": one per row: a sentence or {"value", "caption"}}} - peers side by side; impact_flow {"evidence":
  {"heading", "bullets"}, "impact": {"heading", "value", "text"} or "items" [{"value", "label"}]} - proof funnelled
  into the result it leads to. "look": "panel" is the default; leave "look" out.'''
