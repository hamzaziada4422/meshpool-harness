"""Parts library: a slide assembled from versatile parts placed on a grid.

A part is an idea, not a slide: the same KPI tiles, process, timeline or 2x2 can fill a whole slide, a half, a third
or a quarter. The content model picks a layout (full, halves, halves_v, thirds, quarters, main_side, side_main,
main_stack, stack_main) and one part per region; the renderer fits each part to the box it gets.

    {"archetype": "grid", "title": ..., "layout": "main_side", "look": "editorial",
     "parts": [{"type": "chart", "heading": "Revenue, $M", "chart": {...}},
               {"type": "stats", "items": [{"value": "34%", "label": "Gross margin", "delta": "+3 pp"}]}]}

Part types: chart, table, stats, text, callout, process, timeline, matrix2x2, harvey, quote. Everything is a native
shape, chart or table in theme colours (MSO_THEME_COLOR) only; text that belongs to a shape is written into it.
Looks: editorial (hairline headings, no cards), boxed (light card per part, tab headings), minimal (plain headings,
more air), bold (accent tab headings).
"""
from __future__ import annotations

import os

import math
import re
import shutil
from pathlib import Path

from pptx.enum.dml import MSO_THEME_COLOR as TC
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

from meshpool_harness.core.swallowed import swallowed

from . import render as R

from . import spacing as SP  # noqa: E402
from . import auto_icons as AI  # noqa: E402
from . import house as HS  # noqa: E402
from . import page_balance as PB  # noqa: E402

GAP = 0.25                     # between regions
POINTER_GAP = 0.5              # between evidence and the so-what under it: the pointer and its air
FLOOR = 10                     # smallest body size a part may shrink to (the dense-archetype floor)

LAYOUTS = {"full": 1, "halves": 2, "halves_v": 2, "thirds": 3, "quarters": 4, "main_side": 2, "side_main": 2,
           "main_stack": 3, "stack_main": 3}
BY_COUNT = {1: "full", 2: "halves", 3: "thirds", 4: "quarters"}

LOOKS = {
    "editorial": {"heading": "rule", "card": False, "pad": 0.0, "after": 0.12, "inset": 0.0, "tab": None},
    "boxed": {"heading": "tab", "card": True, "pad": 0.15, "after": 0.12, "inset": 0.0, "tab": TC.TEXT_2},
    "minimal": {"heading": "plain", "card": False, "pad": 0.0, "after": 0.22, "inset": 0.15, "tab": None},
    "bold": {"heading": "tab", "card": False, "pad": 0.0, "after": 0.14, "inset": 0.0, "tab": TC.ACCENT_1},
    # the reference look (BCG panels, Beltone sections): a filled brand-dark header band with a white bold label, a
    # light body under it with a thin border, the panels filling the body area edge to edge
    "panel": {"heading": "tab", "card": True, "pad": 0.14, "after": 0.1, "inset": 0.0, "tab": TC.TEXT_2,
              "tab_size": 12, "tab_h": 0.32, "border": TC.ACCENT_5},
}
DEFAULT_LOOK = "panel"
# 0.0.34: cards are drawn open, as white space: no grey fill, no border, and a heading in dark type over a rule in
# place of the filled band. Layout and type sizes are those of the card, so every fit and check is unchanged (the
# user prefers white space to grey boxes; the filled card was a trial). MH_PANEL_BOXES=1 draws the filled cards.
OPEN_CARDS = os.environ.get("MH_PANEL_BOXES", "0") != "1"
FRAMELESS = ("insights", "impact_flow")   # parts that draw their own box and title: no card, no band
NOCARD = ("callout", "stats")             # a callout is its own box; its heading (if any) still sits above it.
# Figures are set as type with hairlines between them, never as tiles in a card: a stack of boxed big numbers
# beside every chart is the look of a generated deck (user review, Dec 2026)

PART_TYPES = ("chart", "table", "stats", "text", "callout", "process", "timeline", "matrix2x2", "harvey", "quote",
              "shift", "evidence", "image")        # panels.py adds label_rows, kpi_tiles, chevrons, badge_list, insights,
                                          # benchmark_cards, impact_flow (registered with the diagrams)


# ------------------------------------------------------------------ grid
def regions(layout: str, top: float | None = None, bottom: float | None = None) -> list[tuple[float, float, float, float]]:
    """(x, y, w, h) in inches for each region of `layout`, inside LEFT..RIGHT and top..bottom, 0.25in apart."""
    top, bottom = R.BODY_Y if top is None else top, R.BODY_B if bottom is None else bottom
    x0, W, H = R.LEFT, R.RIGHT - R.LEFT, bottom - top
    half_w, half_h = (W - GAP) / 2, (H - GAP) / 2
    third = (W - 2 * GAP) / 3
    main, side = (W - GAP) * 2 / 3, (W - GAP) / 3
    xr = x0 + half_w + GAP
    yb = top + half_h + GAP
    if layout == "full":
        return [(x0, top, W, H)]
    if layout == "halves":
        return [(x0, top, half_w, H), (xr, top, half_w, H)]
    if layout == "halves_v":
        return [(x0, top, W, half_h), (x0, yb, W, half_h)]
    if layout == "thirds":
        return [(x0 + i * (third + GAP), top, third, H) for i in range(3)]
    if layout == "quarters":
        return [(x0, top, half_w, half_h), (xr, top, half_w, half_h), (x0, yb, half_w, half_h), (xr, yb, half_w, half_h)]
    if layout == "main_side":
        return [(x0, top, main, H), (x0 + main + GAP, top, side, H)]
    if layout == "side_main":
        return [(x0, top, side, H), (x0 + side + GAP, top, main, H)]
    if layout == "main_stack":
        return [(x0, top, half_w, H), (xr, top, half_w, half_h), (xr, yb, half_w, half_h)]
    if layout == "stack_main":
        return [(x0, top, half_w, half_h), (x0, yb, half_w, half_h), (xr, top, half_w, H)]
    raise ValueError(f"unknown layout '{layout}' (one of {', '.join(LAYOUTS)})")


def _fewer(layout: str, k: int) -> str:
    """The layout with exactly k regions closest to the one asked for (a region is never left empty)."""
    if k <= 1:
        return "full"
    if k == 2:
        return {"main_stack": "main_side", "stack_main": "side_main", "main_side": "main_side",
                "side_main": "side_main", "halves_v": "halves_v"}.get(layout, "halves")
    if k == 3:
        return "main_stack" if layout == "quarters" else "thirds"
    return BY_COUNT.get(k, "quarters")


# ------------------------------------------------------------------ helpers
def _note(s, text):
    from .notes import qa                       # a check remark: in the build's errors, never in the speaker notes
    qa(s, text)


def _plain(t) -> str:
    return re.sub(r"\*\*|\^\w+", "", "" if t is None else str(t))          # a value of 0 still shows


def _txt(v) -> str:
    if isinstance(v, dict):
        return str(v.get("text") or v.get("title") or v.get("label") or v.get("lead") or v.get("value") or "")
    return "" if v is None else str(v)


def _in_shape(shp, blocks, ctx, n, margins=(0.08, 0.05, 0.08, 0.05), anchor=MSO_ANCHOR.TOP):
    """Write blocks into the shape's own text frame (margins l, t, r, b in inches)."""
    tf = shp.text_frame
    tf.word_wrap = True
    bp = tf._txBody.find(qn("a:bodyPr"))
    for c in list(bp):
        bp.remove(c)
    for k in list(bp.attrib):
        del bp.attrib[k]
    tf.margin_left, tf.margin_top, tf.margin_right, tf.margin_bottom = (Inches(max(0.0, m)) for m in margins)
    tf.vertical_anchor = anchor
    for b in blocks:
        b.setdefault("align", PP_ALIGN.LEFT)
    R._write(shp, blocks, ctx, n)
    return shp


def _shape(sl, kind, x, y, w, h, name, fill=None, line=None, weight=0.75):
    s = sl.shapes.add_shape(kind, Inches(x), Inches(y), Inches(w), Inches(h))
    s.name = name
    R._strip_style(s)
    if fill is None:
        s.fill.background()
    else:
        s.fill.solid()
        s.fill.fore_color.theme_color = fill
    if line is None:
        s.line.fill.background()
    else:
        s.line.color.theme_color = line
        s.line.width = Pt(weight)
    return s


def _vline(sl, x, y, h, color=TC.ACCENT_5, weight=0.5, name="Rule", arrow=False):
    c = sl.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x), Inches(y + h), Inches(x), Inches(y))
    c.name = name
    R._strip_style(c)
    c.line.color.theme_color = color
    c.line.width = Pt(weight)
    if arrow:
        _arrow(c)
    return c


def _arrow(c):
    """The connector's end gets BCG's flat chevron as its head (never the default triangle); the line is shortened
    into the chevron's hollow back."""
    E = 914400
    x0, y0, x1, y1 = c.begin_x / E, c.begin_y / E, c.end_x / E, c.end_y / E
    col = c.line.color.theme_color if c.line.color.type is not None else TC.TEXT_1
    ex, ey = R.head_chevron(c.part.slide, x0, y0, x1, y1, col, 0.15, "ov_Head_" + (c.name or "Arrow"))
    c.end_x, c.end_y = int(ex * E), int(ey * E)


def _words_fit(blocks, w, floor=FLOOR) -> list:
    """Each block at a size its longest word fits the column at: a 0.9 in roadmap column broke "validation" into
    "validati / on" and "Resourcing" into "Resourcin / g" at 16 pt (p3 battery timeline). Never under `floor`."""
    out = []
    for b in blocks:
        words = re.findall(r"\S+", _plain(b.get("text") or ""))
        z = b.get("size") or R.T["body"]
        if words:
            longest = max(words, key=lambda t: R._need_w(t, z, bool(b.get("bold"))))
            while z > floor and R._need_w(longest, z, bool(b.get("bold"))) > 0.95 * w:
                z -= 0.5
        out.append(dict(b, size=z) if z != b.get("size") else b)
    return out


def _fit_trim(blocks, w, h, s, what, ctx=None, n=None, floor=FLOOR):
    """Fit at or above `floor`; drop trailing lines that still do not fit and note them."""
    bl, dropped = R._trim_to_fit(_words_fit(blocks, w, floor), w, h, floor)
    if dropped:
        R._cut_note(s if s is not None else {}, dropped)
        if ctx is not None:
            ctx.miss(n, what, max(3, sum(len(d.split()) for d in dropped)))
    return bl


def _head_w(text, size):
    from .common import text_width_in
    return text_width_in(_plain(text), size, R._font("head", True))


def _lines(text, w, size, bold=False, head=False):
    from .common import wrap_lines
    f = R._font("head", True) if head else R._font("body", bold)
    return wrap_lines(_plain(text), w, size, f, 0.97)


def _apart(placed):
    """Panels of one width that stand side by side, each under its own heading rule, keep GAP between them: on the
    slide's fine grid the two rules almost touched and read as one line."""
    xs = sorted({round(b[0], 2) for _j, b, _p in placed})
    ws = [b[2] for _j, b, _p in placed]
    if len(xs) < 2 or max(ws) - min(ws) > 0.02 or not all(p.get("heading") for _j, _b, p in placed) or \
            xs[1] - xs[0] - ws[0] > GAP - 0.01:
        return placed
    w = (xs[-1] + ws[0] - xs[0] - GAP * (len(xs) - 1)) / len(xs)
    return [(j, (xs[0] + xs.index(round(b[0], 2)) * (w + GAP), b[1], w, b[3]), p) for j, b, p in placed]


# ------------------------------------------------------------------ frame: card + heading
def _frame(ctx, sl, n, part, box, look, i, s):
    """Card and heading for one part. Returns (inner box, card shape or None)."""
    x, y, w, h = box
    L = LOOKS[look]
    card = None
    if part.get("type") in FRAMELESS or part.get("_chain"):   # a chain of names is boxes of its own
        return box, None
    if L["card"] and part.get("type") not in NOCARD:
        card = R._fill(sl, x, y, w, h, TC.BACKGROUND_2, f"Card{i}")
        if OPEN_CARDS:                                       # kept as the part's frame, drawn as white space
            card.fill.background()
            card.line.fill.background()
        elif L.get("border") is not None:                    # panel: a thin border round the whole panel
            card.line.color.theme_color = L["border"]
            card.line.width = Pt(0.75)
    if L["inset"]:                                   # vertical air only: a narrower part would end off the grid (P7)
        h = h - L["inset"]
    head = _plain(part.get("heading") or "").strip()
    if head and part.get("_cite"):                       # the exhibit's source, numbered as in the source line
        head += "^" + ",".join(str(k) for k in part["_cite"])
    used = 0.0
    style = "rule" if L["heading"] == "tab" and card is None else L["heading"]   # no card: no band over nothing
    if head:
        if style == "tab":
            tsz, tmin = _head_size(L), L.get("tab_h", 0.36)
            bl = [{"text": head, "size": tsz, "bold": True, "numbers": False,
                   "color": (TC.ACCENT_1 if HS.consulting() else TC.TEXT_1) if OPEN_CARDS else TC.BACKGROUND_1}]
            bl, ok = R._fit(bl, w - 0.24, 0.62, 11)
            th = max(HEAD_ICON_D + 0.11 if part.get("_icon") else 0.0, R._need(bl, w - 0.24) + HEAD_AIR, float(part.get("_head_rule") or 0)) if _one_head() \
                else max(tmin, R._need(bl, w - 0.24) + 0.1, float(part.get("_head_rule") or 0))
            tab = R._fill(sl, x, y, w, th, L["tab"], f"Tab{i}")
            if OPEN_CARDS:                                   # the heading over a rule, on white
                tab.fill.background()
                ins = _head_badge(sl, part, x, y, th, i)
                # on the line of a plain heading beside it, and clear of the rule under it
                _in_shape(tab, bl, ctx, n, (ins, 0.03, 0.0, 0.03) if ins else (0.0, 0.02, 0.0, 0.06 if part.get("_head_rule") else 0.0),
                          MSO_ANCHOR.MIDDLE if ins else MSO_ANCHOR.BOTTOM if part.get("_head_rule") else MSO_ANCHOR.TOP)
                _heading_rule(sl, x, y + th, w, bl, i, ins)
            else:
                _in_shape(tab, bl, ctx, n, (0.12, 0.03, 0.12, 0.03), MSO_ANCHOR.MIDDLE)
            if not ok:
                ctx.miss(n, f"the heading of part {i}", 3)
            used = th
        else:
            hsz = _head_size(L) if HS.consulting() and style == "rule" and OPEN_CARDS else R.bump(14)
            bl = [{"text": head, "size": hsz, "bold": True, "numbers": False,   # 0.0.42: one heading size a slide
                   **({"color": TC.ACCENT_1} if HS.consulting() and style == "rule" else {})}]
            ins = HEAD_ICON_D + 0.1 if part.get("_icon") and HS.consulting() else 0.0
            bl, ok = R._fit(bl, w - ins, 0.62, 12)
            hh = R._need(bl, w - ins) + 0.02
            low = 0.03 if style == "rule" else 0.0       # the words end this far over their rule
            if ins:                                      # 0.0.42: the badge beside the words, the line as tall as it
                hh = max(hh, HEAD_ICON_D + 0.11 - low, float(part.get("_head_rule") or 0) - low)
                ins = _head_badge(sl, part, x, y, hh + low, i)      # in the middle of the heading, as in a carded panel
            hh = max(hh, float(part.get("_head_rule") or 0) - low)
            hb = R._box(sl, x, y, w, hh + (low if ins else 0.0), f"Heading{i}", MSO_ANCHOR.MIDDLE if ins else MSO_ANCHOR.BOTTOM if part.get("_head_rule") else MSO_ANCHOR.TOP)
            hb.text_frame.margin_left = Inches(ins)
            if part.get("_head_rule") and not ins:
                hb.text_frame.margin_bottom = Inches(0.03 if style == "rule" else 0.06)
            R._write(hb, bl)
            if not ok:
                ctx.miss(n, f"the heading of part {i}", 3)
            used = hh
            if style == "rule":
                _heading_rule(sl, x, y + hh + 0.03, w, bl, i, ins)
                used += 0.03
        used += L["after"]
    used = max(used, float(part.get("_head_used") or 0))   # 0.0.41: exhibits in one row start their plots on one
    pad = L["pad"] if card is not None else 0.0            # line, however many lines each heading takes
    px = 0.0 if OPEN_CARDS else pad                  # no visible card: content on the grid (P7), heights as boxed
    if card is not None and head:
        inner = (x + px, y + used, w - 2 * px, h - used - pad)
    else:
        inner = (x + px, y + used + pad, w - 2 * px, h - used - 2 * pad)
    return inner, card


HEAD_PT = 13           # a panel's heading before the deck's density: one size in every look and on every page
HEAD_AIR = 0.05        # a panel's heading to its rule, the same whatever the panel holds


def _one_head() -> bool:
    """Every panel's heading stands the same way over its rule (consulting style, cards drawn open): a chart's rule was
    0.05 in further from its words than a callout's on the same page."""
    return HS.consulting() and OPEN_CARDS


def _head_size(L) -> int:
    return R.bump(HEAD_PT if _one_head() else L.get("tab_size", 13))


def head_need(w, text) -> float:
    """The height panel_head takes for this heading, the rule included."""
    bl, _ok = R._fit([{"text": _plain(text), "size": _head_size({}) if _one_head() else R.bump(14), "bold": True}], w, 0.62, 11)
    return R._need(bl, w) + HEAD_AIR


def panel_head(sl, x, y, w, text, box_name, rule_name, i, h=None) -> float:
    """A panel heading as _frame draws it, for pages with a frame of their own (the exhibit and its argument): the
    words, their rule and the accent line. `h`: the height to its rule when a heading beside it is taller. Returns the
    height used."""
    size = _head_size({}) if _one_head() else R.bump(14)
    bl = [{"text": _plain(text), "size": size, "bold": True, "numbers": False, "color": TC.ACCENT_1 if HS.consulting() else TC.TEXT_1}]
    bl, _ok = R._fit(bl, w, 0.62, 11)
    hh = max(head_need(w, text), h or 0.0)
    hb = R._box(sl, x, y, w, hh, box_name, MSO_ANCHOR.BOTTOM if h else MSO_ANCHOR.TOP)
    if h:
        hb.text_frame.margin_bottom = Inches(0.06)
    R._write(hb, bl)
    _heading_rule(sl, x, y + hh, w, bl, i, rule=rule_name)
    return hh


def _heading_rule(sl, x, y, w, bl, i, inset=0.0, rule=None):
    """The rule under a panel heading. Consulting style (0.0.42): a hairline the panel's width with a short accent
    mark under the heading's words, the way a consulting exhibit marks its panels. Classic: one dark rule."""
    if not HS.consulting():
        R._rule(sl, x, y, w, TC.TEXT_1, 0.75, rule or f"HeadingRule{i}")
        return
    R._rule(sl, x, y, w, TC.TEXT_2, 0.5, rule or f"HeadingRule{i}")
    head = bl[0]["text"] if bl else ""
    mark = min(w, inset + (PB.mark_width(head, bl[0]["size"], w - inset) if head else 0.6))
    R._fill(sl, x, y - 0.03, mark, 0.03, TC.ACCENT_1, f"ov_HeadingMark{i}")   # a bar, not a heavy rule (P9)


# ------------------------------------------------------------------ parts
# ------------------------------------------------------------------ concept visuals (0.0.34)
# Shares of one whole are drawn as the idea they carry, not as one more chart: one share that is nearly all of it as
# a 100-square waffle (the 1% that is left stands out), a whole beside a sliver as two squares sized by area (97% of
# the water against 2.5%), three or more parts as a doughnut. The form follows the data, so slides that hold
# different ideas look different (the user's water deck: three charts in a row read as "the same slide").
def concept_form(c: dict):
    """("waffle" | "area", items) for a share chart the idea of which is a picture, or None. items: [{"value",
    "label", "share", "main"}], the main part first."""
    if not isinstance(c, dict) or os.environ.get("MH_CONCEPT_VISUALS", "1") == "0":
        return None
    pw = R.part_whole(c)
    if not pw:
        return None
    cats, vals = pw["categories"], pw["series"][0]["values"]
    if len(cats) != 2:
        return None
    dec = c.get("decimals") if isinstance(c.get("decimals"), int) else 1
    fmt = lambda v: (f"{v:.{dec}f}".rstrip("0").rstrip(".") if v != int(v) else f"{int(v)}") + "%"   # noqa: E731
    rest = cats[-1] == "Rest"
    order = sorted(range(2), key=lambda j: -vals[j])
    big, small = order
    if min(vals) <= 0 or min(vals) / max(vals) > 0.12:    # 0.0.37: 100% against 0% is a statement, not a picture
        return None                                       # (the Edita deck drew a full 100-square waffle for "100%")
    sname = R._txt((c.get("series") or [{}])[0].get("name")) if c.get("series") else ""
    def lab(j):
        if cats[j] == "Rest":
            return "The rest"
        return sname if rest and sname else re.sub(r"\s*\([^)]*\)", "", str(cats[j])).strip()
    dsc = list(c.get("descriptors") or []) if not rest else []
    items = [{"value": fmt(vals[j]), "label": lab(j), "share": vals[j] / 100, "main": j == big,
              "desc": R._txt(dsc[j]) if j < len(dsc) else ""} for j in (big, small)]
    return ("waffle" if rest else "area"), items


def concept_h(form: str) -> tuple:
    return 2.2, 3.0, 99.0


def _p_concept(ctx, sl, n, form, items, box, i):
    x, y, w, h = box
    lw = min(0.42 * w, 3.4)
    big = R.bump(30)

    def legend(lx, ly, lwid, it, color, ink=None):
        lab = {"text": it["label"], "size": R.bump(12), "numbers": False, "space_before": 2}
        if ink is not None:
            lab["color"] = ink
        blocks = [{"text": it["value"], "size": big, "bold": True, "heading": True, "numbers": False,
                   "color": color}, lab]
        hh = R._need(blocks, lwid) + 0.1
        R._write(R._box(sl, lx, ly, lwid, hh, f"ov_role_numeral_Concept{i}_{it['value']}"), blocks, ctx, n)
        return hh

    if form == "waffle":
        g = max(1.2, min(h, w - lw - 0.4))
        cell = g / 10
        gap = cell * 0.14
        gx, gy = x, y + (h - g) / 2
        k = round(items[0]["share"] * 100)
        for j in range(100):
            r_, c_ = divmod(j, 10)
            _shape(sl, MSO_SHAPE.RECTANGLE, gx + c_ * cell, gy + r_ * cell, cell - gap, cell - gap,
                   f"ov_Waffle{i}_{j + 1}", fill=TC.ACCENT_1 if j < k else TC.TEXT_2)
        lx = gx + g + 0.4
        ly = gy + 0.05
        for it, col in zip(items, (TC.ACCENT_1, TC.TEXT_2)):
            _shape(sl, MSO_SHAPE.RECTANGLE, lx, ly + 0.18, 0.18, 0.18, f"ov_WaffleKey{i}_{it['value']}", fill=col)
            ly += legend(lx + 0.3, ly, x + w - lx - 0.3, it, col) + 0.25
        return
    # area: squares whose areas are the two shares, set on one baseline
    lw2 = min(0.36 * w, 3.0)
    S = max(1.0, min(h, w - lw2 - 0.6))
    s2 = max(0.12, S * (items[1]["share"] / max(1e-9, items[0]["share"])) ** 0.5)
    by = y + (h + S) / 2
    big_sq = _shape(sl, MSO_SHAPE.RECTANGLE, x, by - S, S, S, f"ov_AreaBig{i}", fill=TC.TEXT_2)
    bl0 = [{"text": items[0]["value"], "size": big, "bold": True, "heading": True, "numbers": False,
            "color": TC.BACKGROUND_1}, {"text": items[0]["label"], "size": R.bump(12), "numbers": False,
                                        "space_before": 2, "color": TC.BACKGROUND_1}]
    R._shape_text(big_sq, bl0, ctx, n, (x + 0.2, by - S + 0.15, S - 0.4, S - 0.3), MSO_ANCHOR.TOP)   # in the
    # square itself (P17: a text box laid over a shape does not move with it)
    sx = x + S + 0.3
    _shape(sl, MSO_SHAPE.RECTANGLE, sx, by - s2, s2, s2, f"ov_AreaSmall{i}", fill=TC.ACCENT_1)
    lx = sx + s2 + 0.2
    lh = R._need([{"text": items[1]["value"], "size": big, "bold": True}, {"text": items[1]["label"],
                  "size": R.bump(12)}], x + w - lx) + 0.15
    legend(lx, max(by - S, by - lh), x + w - lx, items[1], TC.ACCENT_1)
    desc = [d for d in (items[1].get("desc"), items[0].get("desc")) if d]
    if desc and by - S + 0.1 < by - lh - 1.0:              # the column above the sliver: what each part is, so the
        dw = x + w - sx                                    # space over the small square says something (P20)
        bl = []
        for it, d in zip((items[1], items[0]), (items[1].get("desc"), items[0].get("desc"))):
            if d:
                bl += [{"text": f"{it['value']} {it['label'].lower()}", "size": R.bump(13), "bold": True,
                        "numbers": False, "space_before": 10 if bl else 0},
                       {"text": d, "size": R.bump(13), "numbers": False, "space_before": 2}]
        bl, _ok = R._fit(bl, dw, by - lh - (by - S) - 0.4, 10)
        R._write(R._box(sl, sx, by - S, dw, by - lh - (by - S) - 0.3, f"ov_AreaNotes{i}"), bl, ctx, n)
    R._rule(sl, x, by + 0.04, S + 0.3 + s2, TC.ACCENT_5, 0.5, f"ov_AreaBase{i}")


def p_chart(ctx, sl, n, part, box, look, i, s, card):
    x, y, w, h = box
    c0 = part.get("chart") if isinstance(part.get("chart"), dict) else part
    cf = None if part.get("_peer") else concept_form(c0)   # 0.0.41: charts side by side keep one form (a dashboard
    if cf:                                                 # with one tile as bars read as a mistake); 0.0.34: the
        return _p_concept(ctx, sl, n, cf[0], cf[1], box, i)   # idea drawn (waffle, areas), not a chart
    c = _chart_of(part)
    if part.get("_peer") and len(c.get("series") or []) > 1 and c.get("kind") in ("stacked_column", "column") \
            and "legend_pos" not in c:
        c = dict(c, legend_pos="top")                      # 0.0.41: peers keep one baseline (chartforms)
    sb = None if part.get("_peer") else R.share_bars(c)
    if sb:                                                 # 0.0.34: shares of different wholes on 0-100% tracks
        return p_stats(ctx, sl, n, {"items": sb, "style": "progress"}, box, look, i, s, card)
    if c.get("kind") not in ("stats", "bubble"):
        probs = R.chart_problems(c)
        if probs:
            st = R.stat_stack(c)
            _note(s, f"part {i}: chart shown as figures ({'; '.join(probs)})")
            if st["items"]:
                return p_stats(ctx, sl, n, {"items": st["items"]}, box, look, i, s, card)
            return p_text(ctx, sl, n, {"bullets": [_txt(v) for v in c.get("categories") or []]}, box, look, i, s, card)
    if part.get("unit"):
        ub = [{"text": part["unit"], "size": R.bump(11), "numbers": False}]
        uh = R._need(ub, w) + 0.02
        R._write(R._box(sl, x, y, w, uh, f"Unit{i}"), ub)
        y, h = y + uh + 0.04, h - uh - 0.04
    if c.get("kind") == "stats":
        return p_stats(ctx, sl, n, {"items": c.get("items") or []}, (x, y, w, h), look, i, s, card)
    k0 = len(sl.shapes)
    gf = R._chart(ctx, sl, n, c, x, y, w, h, name=f"Chart{i}")
    # 0.0.41 (spacing v2, S2 rhythm): a chart drawn shorter than its region (bars keep a set thickness) sits in its
    # middle, its annotations with it, when nothing heads it: at the top it left one loose gap under it (1.9in on
    # the churn page) instead of even air around a framed exhibit
    fh = gf.height / 914400 if getattr(gf, "height", None) else h
    slack = h - fh
    if slack > SP.GAP_MAX and not part.get("heading") and not part.get("unit"):
        for sh in list(sl.shapes)[k0:]:
            sh.top = sh.top + int(slack / 2 * 914400)


def p_table(ctx, sl, n, part, box, look, i, s, card):
    x, y, w, h = box
    t = dict(part.get("table") if isinstance(part.get("table"), dict) else part)
    if part.get("_bump"):                                   # the composition's type step (measure() uses the same)
        t["size"] = R.T["cell"] + int(part["_bump"])
    if part.get("_alone") and not t.get("size") and 4 <= len(t.get("rows") or []) <= 7:
        t["size"], t["_pad"] = R.T["cell"] + 4, TABLE_ROW_AIR    # the page's only part, and short: larger type and open rows
        #                                                    first. At its usual size it hung in the lower half (owner)
    if part.get("_level"):                                  # beside a panel of words its rows open, so both end on one line
        t["_pad"] = TABLE_ROW_AIR
    t["columns"] = [R._txt(c) for c in t.get("columns") or []]
    rows = [[R._cell(c) for c in R._row_list(r, t["columns"])] for r in t.get("rows") or []]
    from .table_check import is_total_label, limits
    t["_max_rows"] = limits()["rows"]                       # P40: a region holds no more rows than a slide
    dropped = []

    def drop_one():
        """The last row goes; in a table with a total the total goes first (a total over rows that are not all
        shown does not add up: P38), and is named in the notes with the rows."""
        if len(rows) > 2 and (t.get("total_row") or is_total_label(rows[-1][0] if rows[-1] else "")):
            t["total_row"] = False
            _note(s, f"part {i}: the total row was left out with the rows that did not fit (it would not add up to "
                     f"the rows shown): {' | '.join(map(str, rows[-1]))}")
            return " | ".join(map(str, rows.pop()))
        return " | ".join(map(str, rows.pop()))
    while True:
        ctx.carry_rows = None
        need = R._table(ctx, sl, n, dict(t, rows=rows), x, y, w, h, dry=True)
        ctx.carry_rows = None
        if (need != float("inf") and need <= h + 0.01) or len(rows) <= 1:
            break
        dropped.insert(0, drop_one())
    if dropped:
        _note(s, f"part {i}: table rows that did not fit and were left out: " + "; ".join(dropped))
        t["highlight_rows"] = [r for r in t.get("highlight_rows") or [] if r < len(rows)]
    gf = R._table(ctx, sl, n, dict(t, rows=rows), x, y, w, h)
    ctx.carry_rows = None
    while gf.height / 914400 > h + 0.02 and len(rows) > 1:   # drawn taller than measured (a wrapped header): never
        gf._element.getparent().remove(gf._element)        # let it run into the next part (P8); drop rows instead
        dropped.insert(0, drop_one())
        _note(s, f"part {i}: table rows that did not fit and were left out: {dropped[0]}")
        gf = R._table(ctx, sl, n, dict(t, rows=rows), x, y, w, h)
        ctx.carry_rows = None
    gf.name = f"Table{i}"


def _stat_grid(k, w, h, gap):
    """(cols, rows) for k tiles: tiles near a 1.6 aspect, at least 1.1in wide and 0.75in tall when possible."""
    best = None
    for rows in range(1, k + 1):
        cols = -(-k // rows)
        tw, th = (w - gap * (cols - 1)) / cols, (h - gap * (rows - 1)) / rows
        score = abs(math.log(max(tw, 0.01) / max(th, 0.01) / 1.6)) + (3 if tw < 1.1 else 0) + (3 if th < 0.75 else 0)
        score += 2.5 * (cols * rows - k)                  # an empty cell reads as a missing figure (blind review)
        if best is None or score < best[0]:
            best = (score, cols, rows)
    return best[1], best[2]


STAT_VALUE_SIZES = (40, 36, 32, 28, 24, 22, 20)
STAT_GROW = 1.3            # a tile may be this much taller than its content (centred air), never more


def _stat_items(part):
    raw = [it if isinstance(it, dict) else {"value": str(it), "label": ""} for it in part.get("items") or []]
    real = [it for it in raw if _plain(R._GAP_RE.sub("", str(it.get("value") or ""))).strip()]
    return (real or raw)[:6]


def _stat_rest(it, size_label):
    rest = [{"text": it.get("label") or "", "size": size_label, "numbers": False, "space_before": 4}]
    if it.get("delta") and re.search(r"\d", str(it["delta"])):   # a change is a figure ("+1.5 pts", "up from 92"):
        # a word there ("hero", "key") is a writer's note to itself, never shown (blind review found one on a slide)
        rest.append({"text": it["delta"], "size": R.bump(11), "bold": True, "numbers": False, "space_before": 2})
    return [b for b in rest if b["text"]]


STAT_UP_SIZES = (60, 54, 48, 44)   # figure sizes a thin slide's stats may step up to (6 pt per type step)


def stats_plan(items, w, boxed, h=None, up=0, most=None) -> dict:
    """How k figures sit in a w-wide box: (cols, rows), 'stack' tiles (figure over its label) or 'row' tiles (figure
    left, label right, for wide boxes), the figure size, and the natural tile height. With `h`, the arrangement whose
    natural height uses h best without exceeding it; without, the best-proportioned one. `up` is the composition's
    type step: on a thin slide the figures may run larger than 40 pt and the labels a step or two larger."""
    k = max(1, len(items))
    up = max(0, int(up or 0))
    sizes = tuple(z for z in STAT_UP_SIZES if z <= STAT_VALUE_SIZES[0] + 6 * up) + STAT_VALUE_SIZES
    sizes = tuple(z for z in sizes if z <= (most or 999)) or sizes[-1:]      # `most`: one size with the panels beside it
    gap = 0.15 if boxed else 0.2
    pad = 0.12 if boxed else 0.06
    cands = []
    for cols in range(1, k + 1):
        rows = -(-k // cols)
        tw = (w - gap * (cols - 1)) / cols
        for style in ("stack", "row") if tw >= 4.0 else ("stack",):
            vw_max = (tw - 2 * pad) * (0.85 if style == "stack" else 0.38)   # margin: the house face may run wider
            # every figure size that fits the tile width is a candidate, not only the largest: a 2x2 at 32 pt beats
            # a 3x2 at 24 pt with two holes in it (company profile key figures, four of them)
            for vsize in [z for z in sizes if all(_head_w(it.get("value", ""), z) <= vw_max for it in items)]:
                vw = max(_head_w(it.get("value", ""), vsize) for it in items) * 1.15 + 0.3   # a figure never wraps
                lab = R.bump(12) + (2 if style == "row" else 0) + min(up, 3)
                if style == "stack":
                    th = max(R._pitch(vsize, 1.0) / 72 + R._need(_stat_rest(it, lab), tw - 2 * pad) for it in items) + 0.2
                else:
                    th = max(max(R._pitch(vsize, 1.0) / 72, R._need(_stat_rest(it, lab), tw - 2 * pad - vw))
                             for it in items) + 0.22
                total = rows * th + gap * (rows - 1)
                shape = abs(math.log(max(tw, 0.01) / max(th, 0.01) / (1.6 if style == "stack" else 4.0)))
                cands.append({"cols": cols, "rows": rows, "style": style, "vsize": vsize, "vw": vw, "label": lab,
                              "th": th, "tw": tw, "gap": gap, "pad": pad, "total": total,
                              "score": shape + 2.5 * (cols * rows - k) - vsize / 60})   # an empty cell: a hole
    if not cands:                                          # a figure too wide for any tile: the smallest size, one column
        return {"cols": 1, "rows": k, "style": "stack", "vsize": 20, "vw": w, "label": R.bump(12), "th": 0.9, "tw": w,
                "gap": gap, "pad": pad, "total": k * 0.9 + gap * (k - 1), "score": 0}
    if h is None:
        return min(cands, key=lambda c: c["score"])
    fit = [c for c in cands if c["total"] <= h + 0.01]
    if not fit:
        return min(cands, key=lambda c: c["total"])
    if w >= PB.WIDE * (R.RIGHT - R.LEFT) and k > 1 and any(c["cols"] > 1 for c in fit):     # one under another across the
        fit = [c for c in fit if c["cols"] > 1]           # page, a figure and its label left two thirds of every row blank
    full = [c for c in fit if c["cols"] * c["rows"] == k]  # no empty cell when a full arrangement fits: three
    fit = full or fit                                     # figures in a 2x2 left a hole (blind review)
    return max(fit, key=lambda c: (min(h, c["total"] * STAT_GROW) - 0.15 * c["score"], -c["score"]))


def _share(it) -> float | None:
    """The share a KPI ring or progress bar shows: "80%" or a "share" of 0-1 (or 0-100)."""
    v = it.get("share") if isinstance(it, dict) else None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return v / 100 if v > 1 else float(v)
    m = re.fullmatch(r"\s*([0-9]+(?:\.[0-9]+)?)\s*%\s*", _plain(it.get("value", "")) if isinstance(it, dict) else "")
    return float(m.group(1)) / 100 if m and float(m.group(1)) <= 100 else None


def _visual_stats(part) -> str | None:
    """'ring' or 'progress' when the part asks for it and every figure is a share."""
    st = str(part.get("style") or "").lower()
    items = _stat_items(part)
    return st if st in ("ring", "progress") and items and all(_share(it) is not None for it in items) else None


RING_MAX = 1.9             # inches: a KPI ring's largest diameter
PROGRESS_ROW = 0.66        # a progress bar's row: its label line, then the bar
PROGRESS_OPEN = 1.8        # times its height such a row may open to end with the column beside it


def stats_visual_h(part, w) -> float:
    k = len(_stat_items(part))
    if _visual_stats(part) == "progress":
        return k * PROGRESS_ROW
    cols = k if k <= 3 or (w - 0.3 * (k - 1)) / k >= 1.5 else -(-k // 2)
    tw = (w - 0.3 * (cols - 1)) / cols
    return -(-k // cols) * (min(RING_MAX, tw * 0.72) + 0.75)


def _p_stats_visual(ctx, sl, n, part, box, i, s, style):
    """KPI rings (a native doughnut, hole 90, think-cell's progress ring) or progress bars: the share drawn, its
    figure in the ring's middle or at the bar's end, the label under the ring or over the bar."""
    from . import chartforms as CF
    x, y, w, h = box
    items = _stat_items(part)
    k = len(items)
    lab_size = R.bump(12)
    if style == "progress":
        rh = min(PROGRESS_ROW * PROGRESS_OPEN, h / k)
        y0 = y + max(0.0, (h - rh * k) / 2)
        for j, it in enumerate(items):
            ry = y0 + j * rh
            val = _plain(it.get("value", ""))
            vw = _head_w(val, R.bump(16)) + 0.15
            R._write(R._box(sl, x, ry, w - vw, 0.34, f"ov_ProgressLabel{i}_{j + 1}", MSO_ANCHOR.BOTTOM),
                     [{"text": _txt(it.get("label")), "size": lab_size, "numbers": False}], ctx, n)
            tb = R._box(sl, x + w - vw, ry, vw, 0.34, f"ov_role_numeral_Progress{i}_{j + 1}", MSO_ANCHOR.BOTTOM)
            R._write(tb, [{"text": val, "size": R.bump(16), "bold": True, "numbers": False, "color": TC.ACCENT_1,
                           "align": PP_ALIGN.RIGHT, "prov": it.get("prov")}], ctx, n)
            by = ry + 0.4
            _shape(sl, MSO_SHAPE.RECTANGLE, x, by, w, 0.16, f"ov_ProgressTrack{i}_{j + 1}",
                   fill=TC.ACCENT_5)                        # 0.0.34: the light fill vanished on a shaded card
            sh_ = _share(it)
            if sh_ > 0:
                _shape(sl, MSO_SHAPE.RECTANGLE, x, by, w * sh_, 0.16, f"ov_ProgressFill{i}_{j + 1}",
                       fill=TC.ACCENT_1)
        return
    cols = k if k <= 3 or (w - 0.3 * (k - 1)) / k >= 1.5 else -(-k // 2)
    rows = -(-k // cols)
    gap = 0.3
    tw = (w - gap * (cols - 1)) / cols
    th = h / rows
    d = max(0.6, min(RING_MAX, tw * 0.72, th - 0.75))
    for j, it in enumerate(items):
        r_, c_ = divmod(j, cols)
        cx = x + c_ * (tw + gap) + tw / 2
        ty = y + r_ * th + max(0.0, (th - d - 0.7) / 2)
        CF.ring(ctx, sl, n, _share(it), cx, ty + d / 2, d, f"ov_Ring{i}_{j + 1}")
        val = _plain(it.get("value", ""))
        vs = max(10, min(32, int(d * 72 * 0.2)))
        while vs > 10 and R._need_w(val, vs, True) > d * 0.62:     # the figure fits inside the ring's hole
            vs -= 1
        tb = R._box(sl, cx - d * 0.42, ty + d * 0.3, d * 0.84, d * 0.4, f"ov_role_numeral_Ring{i}_{j + 1}",
                    MSO_ANCHOR.MIDDLE)
        R._write(tb, [{"text": val, "size": vs, "bold": True, "heading": True, "numbers": False,
                       "color": TC.ACCENT_1, "align": PP_ALIGN.CENTER, "prov": it.get("prov")}], ctx, n)
        rest = _stat_rest(it, lab_size)
        for b in rest:
            b["align"] = PP_ALIGN.CENTER
        rest, ok = R._fit(rest, tw, 0.66, FLOOR)
        R._write(R._box(sl, cx - tw / 2, ty + d + 0.06, tw, 0.66, f"ov_RingLabel{i}_{j + 1}"), rest, ctx, n)
        if not ok:
            ctx.miss(n, f"figure {j + 1} of part {i}", 3)


def _stat_icons_on() -> bool:
    from . import auto_icons as AI
    return os.environ.get("MH_STAT_ICONS", "1") != "0" and AI.wanted()


def _have_icons(items) -> bool:
    """Every figure names an icon that can be drawn: one that cannot left its figure bare beside the others (0.0.52)."""
    return bool(items) and all(str(it.get("icon") or "").strip() and R.icon_for_meaning(str(it["icon"])) for it in items)


def _stat_icons(items) -> list | None:
    """One icon per figure from its label's words (forge/auto_icons.py), or None."""
    from . import auto_icons as AI
    return AI.pick([(it.get("icon"), it.get("label"), "") for it in items])


ONE_FIGURE = 96        # pt: a figure that is the whole page


def p_stats(ctx, sl, n, part, box, look, i, s, card):
    """Figures as tiles sized to their content (at most STAT_GROW taller), figures aligned across a row; with
    "style": "ring" or "progress" (every figure a share), KPI rings or progress bars."""
    x, y, w, h = box
    words = [it for it in part.get("items") or [] if isinstance(it, dict)]
    if (card is None and R.POINTS["on"] and 2 <= len(words) <= 4 and h >= 2.4
            and not any(re.search(r"\d", str(it.get("value") or "")) for it in words)):
        # "stats" with words for figures ("Recurring base", "Churn drag") drew three phrases in 54 pt as if they were
        # numbers (live deck, Dec 2026): they are points, drawn as points (icon cards when they fit)
        pts = {"type": "text", "heading": part.get("heading"), "prov": part.get("prov"),
               "bullets": [{"text": f"**{_txt(it.get('value'))}**" + (f": {_txt(it.get('label'))}" if it.get("label")
                                                                        else ""), "prov": it.get("prov")} for it in words]}
        return p_text(ctx, sl, n, pts, box, look, i, s, card)
    vis = _visual_stats(part)
    if vis:
        return _p_stats_visual(ctx, sl, n, part, box, i, s, vis)
    raw = [it if isinstance(it, dict) else {"value": str(it), "label": ""} for it in part.get("items") or []]
    gaps = [it for it in raw if not _plain(R._GAP_RE.sub("", str(it.get("value") or ""))).strip()]
    if gaps and len(gaps) < len(raw):                      # a figure the facts do not give is not a tile
        _note(s, f"part {i}: figures without a value left out: " + "; ".join(_txt(it.get("label")) for it in gaps))
        raw = [it for it in raw if it not in gaps]
    if len(raw) > 6:
        _note(s, f"part {i}: {len(raw) - 6} figures left out: " + "; ".join(_txt(v) for v in raw[6:]))
    items = raw[:6]
    if len(items) == 1 and part.get("_alone") and h >= 2.4:   # one figure is the page: it is drawn as large as one
        it = items[0]
        val = _plain(it.get("value", ""))
        rest = [dict(b, size=b.get("size", R.bump(12)) + 16) for b in _stat_rest(it, R.bump(12))]
        if _statement(ctx, sl, n, box, val, rest, f"Stat{i}_1", it.get("prov")):
            return
    boxed = False                                         # figures as type, hairlines between them: no tiles
    P = stats_plan(items, w, boxed, h, up=int(part.get("_bump") or 0), most=part.get("_figure_max"))
    cols, rows, gap, pad = P["cols"], P["rows"], P["gap"], P["pad"]
    th = min(P["th"] * (STAT_GROW if boxed else 3.0), max(P["th"], (h - gap * (rows - 1)) / rows))   # no card: the
                                                                                    # hairlined figures may spread
    tw = P["tw"]
    used = rows * th + gap * (rows - 1)
    y += max(0.0, (h - used) / 2) if card is None else 0.0
    top_pad = (th - P["th"]) / 2 + 0.08                   # every figure in a row starts on the same line
    ICON_D = 0.5                                          # 0.0.34: each figure's icon over it, when all have one
    if _stat_icons_on() and not _have_icons(items):
        from . import auto_icons as AI                    # not all given: each figure's icon from its label's words
        keys = _stat_icons(items)
        if keys and AI.room(sl, s, len(keys)):
            items = [dict(it, icon=k_) for it, k_ in zip(items, keys)]
    any_icon = _stat_icons_on() and _have_icons(items)
    with_icon = P["style"] == "stack" and any_icon and th >= P["th"] + ICON_D + 0.15
    side_icon = P["style"] != "stack" and any_icon and th >= 0.45 and tw - P["vw"] > 2.0
    if side_icon:                                         # figure rows: the icon leads each row
        ICON_D = min(0.5, th - 0.1)
    if with_icon:
        top_pad = max(0.08, (th - P["th"] - ICON_D - 0.1) / 2 + 0.08) + ICON_D + 0.1
    for j, it in enumerate(items):
        r_, c_ = divmod(j, cols)
        tx, ty = x + c_ * (tw + gap), y + r_ * (th + gap)
        lp = pad if boxed or c_ else 0.0                  # no tile drawn: the first figure stands on its heading's edge
        tile = _shape(sl, MSO_SHAPE.RECTANGLE, tx, ty, tw, th, f"ov_role_numeral_Stat{i}_{j + 1}",
                      fill=TC.BACKGROUND_1 if boxed else None)
        if with_icon:
            R._icon(sl, str(it["icon"]), tx + max(0.0, lp - 0.05), ty + top_pad - ICON_D - 0.1, ICON_D, _txt(it.get("label")))
        ip = ICON_D + 0.15 if side_icon else 0.0
        if side_icon:
            R._icon(sl, str(it["icon"]), tx + max(0.0, lp - 0.05), ty + (th - ICON_D) / 2, ICON_D, _txt(it.get("label")))
        val = [{"text": _plain(it.get("value", "")), "size": P["vsize"], "bold": True, "heading": True, "numbers": False,
                "color": TC.ACCENT_1, "line_spacing": 1.0, "prov": it.get("prov")}]
        rest = _stat_rest(it, P["label"])
        if P["style"] == "stack":
            iw = tw - 2 * pad
            rest, ok = R._fit(rest, iw, th - 0.1 - R._pitch(P["vsize"], 1.0) / 72, FLOOR)
            _in_shape(tile, val + rest, ctx, n, (lp, top_pad, pad, 0.04), MSO_ANCHOR.TOP)
        else:                                             # figure left, its label right, both centred on the row
            _in_shape(tile, val, ctx, n, (lp + ip, 0.04, max(0.0, tw - lp - ip - P["vw"]), 0.04), MSO_ANCHOR.MIDDLE)
            iw = tw - 2 * pad - P["vw"] - ip
            rest, ok = R._fit(rest, iw, th - 0.12, FLOOR)
            R._write(R._box(sl, tx + lp + ip + P["vw"], ty + 0.04, iw, th - 0.08, f"ov_StatLabel{i}_{j + 1}",
                            MSO_ANCHOR.MIDDLE), rest, ctx, n)
        if not ok:
            ctx.miss(n, f"figure {j + 1} of part {i}", 3)
        if not boxed:                                    # hairlines between tiles, not boxes around them
            if c_ < cols - 1 and j + 1 < len(items):
                _vline(sl, tx + tw + gap / 2, ty + 0.08, th - 0.16, name=f"ov_StatRuleV{i}_{j + 1}")
            if r_ < rows - 1:
                R._rule(sl, tx, ty + th + gap / 2, tw, TC.ACCENT_5, 0.5, f"ov_StatRuleH{i}_{j + 1}")


def _text_blocks(part, color=TC.TEXT_1, lead_size=None, size=None):
    up = int(part.get("_bump") or 0)                      # the composition's type step for this part
    lead_size, size = (lead_size or R.bump(14)) + up, (size or R.bump(12)) + up
    bl = []
    lead = part.get("lead") or part.get("title")
    if lead:
        bl.append({"text": _txt(lead), "size": lead_size, "bold": True, "numbers": False, "color": color,
                   "prov": part.get("prov")})
    if part.get("text"):
        bl.append({"text": _txt(part["text"]), "size": size, "color": color, "space_before": 4 if bl else 0,
                   "prov": part.get("prov")})
    for b in part.get("bullets") or []:
        b = b if isinstance(b, dict) else {"text": str(b)}
        bl.append({"text": _txt(b), "size": size, "bullet": True, "space_before": 5, "color": color,
                   "level": min(1, int(b.get("level", 0) or 0)), "prov": b.get("prov")})
    return bl


def _bands(ctx, sl, n, part, bullets, box, i) -> bool:
    """Two to five short points beside a tall photo or pie, each on a light band, down to the foot of the picture: as a
    list they ended half way down it."""
    x, y, w, h = box
    lead = _txt(part.get("lead") or part.get("title") or "")
    if part.get("text") or not 2 <= len(bullets) <= 5 or any(int(b.get("level", 0) or 0) for b in bullets):
        return False
    rows = ([(lead, part.get("prov"), True)] if lead else []) + [(_txt(b), b.get("prov"), False) for b in bullets]
    y, h = y + 0.1, h - 0.1
    rh = (h - 0.1 * (len(rows) - 1)) / len(rows)
    z = next((z for z in (20, 18, 16, 15, 14) if all(R._need([{"text": t, "size": z, "bold": b}], w - 0.6) <= rh - 0.2
                                                     for t, _, b in rows)), None)
    if z is None:
        return False
    for j, (t, prov, bold) in enumerate(rows):
        band = R._fill(sl, x, y + j * (rh + 0.1), w, rh, TC.TEXT_2 if bold else TC.BACKGROUND_2, f"ov_TextBand{i}_{j + 1}")
        _in_shape(band, [{"text": t, "size": z, "bold": bold, "color": TC.BACKGROUND_1 if bold else TC.TEXT_1,
                          "numbers": not bold, "prov": prov}], ctx, n, (0.25, 0.05, 0.25, 0.05), MSO_ANCHOR.MIDDLE)
    return True


def p_text(ctx, sl, n, part, box, look, i, s, card):
    x, y, w, h = box
    bl = _text_blocks(part)
    if not bl:
        return
    bullets = [b if isinstance(b, dict) else {"text": str(b)} for b in part.get("bullets") or []]
    if part.get("_bands") and _bands(ctx, sl, n, part, bullets, box, i):
        return
    if HS.consulting() and part.get("heading") and (part.get("_row") or part.get("_rows")) and len(bullets) == 2 and h >= 3.0:
        rows = PB.rows_plan(part, w, h)                  # two points and their opening line down a tall column: three rows of
        if rows:                                         # it, not two marks with a hole over and under them
            return PB.draw_rows(ctx, sl, n, rows, box, i, middle=not part.get("_set"))
    if (card is None and not (part.get("_set") and HS.consulting()) and R.POINTS["on"] and not part.get("text") and 2 <= len(bullets) <= 4 and h >= 2.4
            and not any(int(b.get("level", 0) or 0) for b in bullets)):
        lead = _txt(part.get("lead") or part.get("title") or "")   # a tall column of points: designed points (icon
        pts = [{"text": lead, "bullets": [dict(b, text=_txt(b)) for b in bullets], "prov": part.get("prov")}]
        if R.draw_points(ctx, s, sl, n, x, y, w, h, pts,                        # cards), not a bullet list
                         card=TC.BACKGROUND_1 if part.get("_layout") == "stack" else TC.BACKGROUND_2,
                         layout=part.get("_layout") or "auto", level=HS.consulting() and bool(part.get("heading"))):
            return
    if HS.consulting():
        across = PB.across_plan(part, w, h)
        if across:                                       # few short points in a page-wide row: side by side across it
            return PB.draw_across(ctx, sl, n, across, box, i)
        rows = PB.rows_plan(part, w, h) if part.get("_row") or part.get("_rows") else None
        if rows:                                         # few words beside a taller panel: rows the height of the column
            return PB.draw_rows(ctx, sl, n, rows, box, i, middle=not part.get("_set"))
    room = max(0, MAX_BUMP.get(R.DENSITY["mode"], 3) - int(part.get("_bump") or 0))   # never past the mode's limit
    bl = _fit_trim(R._grow(bl, w, h, min(room, 6 if R.DENSITY["mode"] == "present" else 2)), w, h, s,
                   f"the text of part {i}", ctx, n)     # presenting: short text steps well up the scale
    if part.get("_spread") and len(bl) > 1:              # a side column beside a drawing: spare height goes between
        left = h - R._need(bl, w) - 0.1                  # the points, up to 0.3in each (the argument rhythm)
        if left > 0.4:
            gap = min(left * 0.85 / (len(bl) - 1), 0.3) * 72
            for b in bl[1:]:
                b["space_before"] = (b.get("space_before") or 0) + gap
    if card is not None and not part.get("heading"):
        R._shape_text(card, bl, ctx, n, (x, y, w, h))   # the card is the text's own shape
        return
    mid = card is not None and not (HS.consulting() and part.get("_row"))   # 0.0.42: columns side by side read
    R._write(R._box(sl, x, y, w, h, f"Text{i}", MSO_ANCHOR.MIDDLE if mid else MSO_ANCHOR.TOP),   # from the top
             bl, ctx, n)                                # in a card, the measuring margin is shared above and below


def p_callout(ctx, sl, n, part, box, look, i, s, card):
    x, y, w, h = box
    others = [p_ for p_ in (s or {}).get("parts") or [] if isinstance(p_, dict) and p_ is not part]
    beside = bool(others)
    # 0.0.41 (spacing v2, S5 type): a callout beside an exhibit sets at the argument sizes (13/12 pt, with the
    # density's step) and never grows past them: at 16-17 pt it outweighed the 12 pt table it comments on
    bl = _text_blocks(part, TC.BACKGROUND_1, R.bump(13) if beside else R.bump(16), R.bump(12) if beside else R.bump(13))
    if not bl:
        return
    if part.get("_bar"):                                   # 0.0.41: the so-what of an exhibit set, across the page
        return _so_what_bar(ctx, sl, n, part, box, i, s)
    if HS.consulting() and beside:
        across = PB.across_plan(part, w, h)
        if across:                                         # short points under a page-wide exhibit: cells across the page
            return PB.draw_across(ctx, sl, n, across, box, i)
        if part.get("_row") or part.get("_rows") or part.get("_tinted"):        # beside a taller panel: rows down the tinted column
            foot = float(part.get("_row_foot") or 0)
            rows = PB.rows_plan(part, w - 2 * PB.PANEL_PAD, h - foot, any(p_.get("type") == "table" for p_ in others))
            if rows:
                return PB.draw_rows(ctx, sl, n, rows, box, i, tint=True, foot=foot, middle=not part.get("_set"))
    if part.get("_tinted"):
        return _tinted_words(ctx, sl, n, part, box, i, s)
    if HS.consulting() and beside and w >= R.RIGHT - R.LEFT - 0.05 and h <= 1.2:   # 0.0.42: a takeaway across the
        bb = _text_blocks(part, TC.TEXT_1, R.bump(13), R.bump(13))                 # page under its exhibit: the
        bb = _fit_trim(bb, w - 0.5, h - 0.2, s, f"the callout of part {i}", ctx, n)
        if len(bb) == 1:                                   # one line in the banner is a sentence, not a list of one
            bb = [{k: v for k, v in bb[0].items() if k != "bullet"}]
        return _banner(ctx, sl, n, bb, box, i)
    iw, ih = w - 0.5, h - 0.3
    ruled = bool(part.get("heading")) and look != "minimal"   # the line under its own heading is over it already
    under = part.get("_under")                             # across the page under its table (_level_feet): larger, spread
    bl = _fit_trim(R._grow(bl, iw, 0.8 * ih if under else ih, 4 if under else (0 if any(p_.get("type") == "table" for p_ in others) else 3) if beside else 2), iw, ih, s,
                   f"the callout of part {i}", ctx, n)
    if under and len(bl) > 1:                              # over its height: three small lines stood in the middle of a slab
        gap = min(0.2, max(0.0, 0.8 * (ih - R._need(bl, iw) * 1.05) / (len(bl) - 1))) * 72
        bl = [dict(b, space_before=(b.get("space_before") or 0) + (gap if q else 0)) for q, b in enumerate(bl)]
    # at most two steps up: a so-what set twice the chart labels' size overpowered the exhibit (blind review)
    if h > 1.6 * (R._need(bl, iw) + 0.3) and h > 1.4:     # a box far taller than its words: a light panel with an
        for b_ in bl:                                     # accent bar reads as a designed panel; a tall navy slab
            b_["color"] = TC.TEXT_1                       # around three lines reads as dead space
        shp = R._fill(sl, x, y, w, h, TC.BACKGROUND_2, f"Callout{i}")
        if not ruled:
            R._rule(sl, x, y, w, TC.ACCENT_1, 1.5, f"ov_CalloutRule{i}")   # an accent rule across its top, never a
        R._shape_text(shp, bl, ctx, n, (x + 0.25, y + 0.15, iw, ih), MSO_ANCHOR.TOP)   # bar down its left (it read
        # as a stray small box: user review); from the top, level with
        return                                            # the exhibit's first line (centred, it floated: review)
    if not R.sowhat_dark(ctx):                             # the deck alternates its so-what boxes
        for b_ in bl:
            b_["color"] = TC.TEXT_1
        shp = R._fill(sl, x, y, w, h, TC.BACKGROUND_2, f"Callout{i}")
        if not ruled:
            R._rule(sl, x, y, w, TC.ACCENT_1, 1.5, f"ov_CalloutRule{i}")
        R._shape_text(shp, bl, ctx, n, (x + 0.25, y + 0.15, iw, ih),           # under its accent rule, from the top:
                      MSO_ANCHOR.TOP if beside else MSO_ANCHOR.MIDDLE)        # centred in a tall panel it floated
        return
    shp = R._fill(sl, x, y, w, h, TC.TEXT_2, f"Callout{i}")
    R._shape_text(shp, bl, ctx, n, (x + 0.25, y + 0.15, iw, ih), MSO_ANCHOR.MIDDLE)


def _tinted_words(ctx, sl, n, part, box, i, s):
    """The conclusion beside its evidence: one panel in the page's tint under an accent rule, its words at the size of
    the page and spread over its height."""
    x, y, w, h = box
    iw, ih = w - 0.5, h - 0.4
    bl = _fit_trim(R._grow(_text_blocks(part, TC.TEXT_1, R.bump(13), R.bump(12)), iw, 0.9 * ih, 2), iw, ih, s,
                   f"the callout of part {i}", ctx, n)
    left = ih - R._need(bl, iw) * 1.05
    if len(bl) > 1 and left > 0:
        for b in bl[1:]:
            b["space_before"] = (b.get("space_before") or 0) + min(0.3, 0.8 * left / (len(bl) - 1)) * 72
    shp = R._fill(sl, x, y, w, h, TC.BACKGROUND_2, f"ov_Tint{i}")
    if not part.get("heading"):                            # the line under its own heading is over it already
        R._rule(sl, x, y, w, TC.ACCENT_1, 1.5, f"ov_CalloutRule{i}")
    R._shape_text(shp, bl, ctx, n, (x + 0.25, y + 0.2, iw, ih), MSO_ANCHOR.TOP)


BAR_BADGE = 0.42


def bar_blocks(part, w):
    """The so-what bar's words at the argument size (13 pt with the density's step), and the width they wrap in."""
    bl = _text_blocks(part, TC.TEXT_1, R.bump(13), R.bump(13))
    tw = w - 0.5 - (BAR_BADGE + 0.2 if AI.wanted() else 0)
    return bl, tw


def _so_what_bar(ctx, sl, n, part, box, i, s):
    """One so-what for two or more exhibits: a light panel the width of the page under an accent rule, a badge at its
    left (a lightbulb: the implication) and the takeaway in one or two lines beside it."""
    x, y, w, h = box
    bl, tw = bar_blocks(part, w)
    if not bl:
        return
    bl = _fit_trim(bl, tw, h - 0.24, s, f"the so-what of part {i}", ctx, n)
    if HS.consulting():                                    # 0.0.42: the takeaway banner of a consulting exhibit
        return _banner(ctx, sl, n, bl, box, i)
    shp = R._fill(sl, x, y, w, h, TC.BACKGROUND_2, f"Callout{i}")
    R._rule(sl, x, y, w, TC.ACCENT_1, 1.5, f"ov_CalloutRule{i}")
    tx = x + 0.25
    if AI.wanted():
        R.draw_icon(sl, "lightbulb", x + 0.2, y + (h - BAR_BADGE) / 2, BAR_BADGE, TC.ACCENT_1, "so what",
                    f"ov_Icon_lightbulb_Bar{i}")
        tx += BAR_BADGE + 0.2
    R._shape_text(shp, bl, ctx, n, (tx, y + 0.12, tw, h - 0.24), MSO_ANCHOR.MIDDLE)


def _banner(ctx, sl, n, bl, box, i):
    """One takeaway across the page: an accent outline on white, the words centred, the lead in bold accent type and
    the rest in the text colour (the boxed banner under a consulting exhibit)."""
    x, y, w, h = box
    shp = R._fill(sl, x, y, w, h, TC.BACKGROUND_1, f"Callout{i}")
    shp.fill.background()                                  # no fill: the open-box pass leaves its outline alone
    shp.line.color.theme_color = TC.ACCENT_1
    shp.line.width = Pt(1.25)
    import re as _re
    words = " ".join(_plain(b.get("text") or "") for b in bl)
    d, ins = min(0.34, h - 0.16), 0.0                     # 0.0.42: a badge at the left says what kind of takeaway it
    if AI.wanted() and d >= 0.26:                          # is: a decision to take (flag) or an insight (lightbulb)
        ic = "flag" if _re.search(r"(?i)\b(decision|decide|approve|sign[- ]off|the ask)\b", words) else "lightbulb"
        if R.draw_icon(sl, ic, x + 0.22, y + (h - d) / 2, d, TC.ACCENT_1, words[:60], f"ov_BannerIcon{i}") is not None:
            ins = d + 0.2
    for z in (16, 14):                                     # one line in small type floated in the middle of its box
        larger = [dict(b, size=max(z, b["size"])) for b in bl]
        if R._need(larger, (w - 0.5 - ins) * 0.96) <= h - 0.2:
            bl = larger
            break
    out = []
    for k, b in enumerate(bl):
        b = dict(b, align=PP_ALIGN.LEFT if ins else PP_ALIGN.CENTER)
        b["color"] = TC.ACCENT_1 if (k == 0 and b.get("bold")) or len(bl) == 1 else TC.TEXT_1
        if len(bl) == 1:
            b["bold"] = True
        out.append(b)
    R._shape_text(shp, out, ctx, n, (x + 0.25 + ins, y + 0.1, w - 0.5 - ins, h - 0.2), MSO_ANCHOR.MIDDLE)


PILLAR_ICON = 0.56
OPEN_AIR = 26.0        # points between the points of an open column, at most
PILLAR_LIFT = 0.5      # share of a card's spare room set above its words (centred: P20 read the space under the words as an empty block)                                      # a pillar's badge (larger than a point's: it heads a column)


def pillar_units(parts) -> list[dict] | None:
    """2 to 4 headed blocks of words (text parts; one callout becomes the so-what) as pillars, or None. A pillar is
    {head, bullets, icon, prov}."""
    units = []
    for p in parts:
        if p.get("type") == "callout":
            continue
        if p.get("type") != "text":
            return None
        head = _txt(p.get("heading") or p.get("lead") or p.get("title") or "").replace("**", "").strip()
        bullets = [b if isinstance(b, dict) else {"text": str(b)} for b in p.get("bullets") or []]
        if p.get("text"):
            bullets.insert(0, {"text": _txt(p["text"]), "prov": p.get("prov")})
        if p.get("heading") and p.get("lead") and _txt(p["lead"]).replace("**", "").strip() != head:
            bullets.insert(0, {"text": _txt(p["lead"]), "prov": p.get("prov"), "_lead": len(bullets) > 0})
        if not head or len(bullets) > 6 or any(int(b.get("level", 0) or 0) for b in bullets):
            return None
        from . import compose as CO
        if p.get("lead") and CO.person(f"{head}: {_txt(p['lead']).replace('**', '').strip()}"):
            return None                                  # people (a role over a name): the team layout draws them
        units.append({"head": head, "bullets": bullets, "icon": p.get("icon"), "prov": p.get("prov"),
                      "figure": _figure_of(p.get("figure"))})
    return units if 2 <= len(units) <= 4 else None


def _figure_of(f) -> dict | None:
    """A card's key figure: {value, label} (or "value" alone), else None."""
    if isinstance(f, dict) and str(f.get("value") or "").strip():
        return {"value": str(f["value"]).strip(), "label": _txt(f.get("label") or ""), "prov": f.get("prov")}
    if isinstance(f, (str, int, float)) and str(f).strip():
        return {"value": str(f).strip(), "label": "", "prov": None}
    return None


def step_units(steps) -> list[dict]:
    """Process steps as card units: the title, the step's timing ("when"), its target figure and its words (text, then
    bullets)."""
    out = []
    for j, st in enumerate(steps):
        bl = [{"text": _txt(st["text"]), "prov": st.get("prov")}] if st.get("text") else []
        bl += [b if isinstance(b, dict) else {"text": str(b)} for b in st.get("bullets") or []]
        out.append({"head": _txt(st.get("title")).replace("**", "").strip() or f"Step {j + 1}", "bullets": bl[:4],
                    "icon": st.get("icon"), "prov": st.get("prov"), "when": _txt(st.get("when") or ""),
                    "figure": _figure_of(st.get("figure"))})
    return out


def _pillar_blocks(u, z, step=None):
    bl = []
    if step is not None:
        when = u.get("when")
        bl.append({"text": f"{step:02d}" + (f"  |  {when}" if when else ""), "size": R.bump(12) + z, "bold": True,
                   "numbers": False, "color": TC.ACCENT_1, "_part": "head"})
    bl.append({"text": u["head"], "size": R.bump(15) + z, "bold": True, "numbers": False, "color": TC.TEXT_1,
               "heading": True, "prov": u.get("prov"), "space_before": 2 if step is not None else 0, "_part": "head"})
    fg = u.get("figure")
    if fg:                                               # 0.0.41: what the move is worth, large, under its heading
        bl.append({"text": fg["value"], "size": R.bump(22) + z, "bold": True, "numbers": False,
                   "color": TC.ACCENT_1, "space_before": 8, "prov": fg.get("prov"), "_part": "fig"})
        if fg.get("label"):
            bl.append({"text": fg["label"], "size": R.bump(11) + z, "color": TC.TEXT_2, "space_before": 0,
                       "_part": "fig"})
    for k, b in enumerate(u["bullets"]):
        lead = bool(b.get("_lead"))                      # the block's own claim over its points, never the first of them
        bl.append({"text": _txt(b), "size": R.bump(12) + z, "bullet": len(u["bullets"]) > 1 and not lead, "bold": lead,
                   "space_before": 12 if k == 0 else 8, "color": TC.TEXT_1, "prov": b.get("prov")})
    return bl


def pillar_cols(k: int) -> list[tuple[int, int]]:
    """24-column spans (first, last) of k pillar cards across the body: every edge on the grid (P7)."""
    cuts = [round(24 * j / k) for j in range(k + 1)]
    return [(cuts[j], cuts[j + 1] - 1) for j in range(k)]


def draw_pillars(ctx, sl, n, s, units, box, steps=False, hl=None, name="Pillar"):
    """Two to five columns as full-height light cards (the consulting "pillars" page): an icon badge at the top, the
    step number on a process, a short accent bar over the heading in bold, then the points, written in the card
    itself. Cards sit on the 24-column grid. The type steps up while every
    column fits, so short content reads large; on a process a small arrow over each gap carries the flow and the
    highlighted step's card is ruled heavier in the accent. The cards keep the full height (spacing S1); what their
    words leave over is shared above and below them, the same in every card so the headings stay level, a little
    above the middle: two short points at the top of a full-height card left more than half of it empty."""
    x, y, w, h = box
    k = len(units)
    spans = pillar_cols(k)
    icons = [u.get("icon") for u in units]
    if AI.wanted():
        auto = None if all(icons) else AI.pick([(u.get("icon"), u["head"], " ".join(_txt(b) for b in u["bullets"])) for u in units])
        if auto:
            icons = [a or b for a, b in zip(icons, auto)]
        if any(icons) and not all(i_ and R.icon_for_meaning(i_) for i_ in icons):     # a card whose icon has no picture stood
            icons = R.icons_for_items([(i_, u["head"], " ".join(_txt(b) for b in u["bullets"]))     # bare beside two that had one
                                       for i_, u in zip(icons, units)]) or [None] * k               # (0.0.52): one on every card, or none
    if not AI.wanted():                                # "no icons": the cards keep their headings only
        icons = [None] * k
    has_icon = any(icons) and AI.room(sl, s, sum(1 for c in icons if c))
    pad = 0.28
    top = pad + (PILLAR_ICON + 0.2 if has_icon else 0) + 0.16     # the accent bar sits over the heading
    room = h - top - pad
    tws = [R.span24(a, b)[1] - 2 * pad for a, b in spans]
    from .respace import _scaled                          # judged in the sizes the page is set in: 18 pt went down to 16
    said = lambda q: [_pillar_blocks(u, q, (j + 1) if steps else None) for j, u in enumerate(units)]  # noqa: E731
    unbroken = lambda q: all(PB.whole_blocks(bl, tw * PB.WORD_ROOM, _scaled) for bl, tw in zip(said(q), tws))  # noqa: E731
    z = next((z for z in (9, 6, 4, 3, 2, 1) if max(R._need(  # afterwards, and the lower half of every card stayed empty
        [dict(b_, size=_scaled(b_["size"])) for b_ in bl], tw) for bl, tw in zip(said(z), tws)) <= room * 0.8 and unbroken(z)), 0)
    need = max(R._need(_pillar_blocks(u, z, (j + 1) if steps else None), tws[j]) for j, u in enumerate(units))
    figs = any(u.get("figure") for u in units)
    head_ = PILLAR_ICON + 0.36 if has_icon else 0.1
    least = min(R._need(_pillar_blocks(u, z, (j + 1) if steps else None), tws[j]) for j, u in enumerate(units)) + head_
    cols = step_columns_plan(units, w, h, icons if has_icon and all(icons) else None) if least < SP.HOLLOW * h else None
    if cols:                                           # few words: a head and a field that are as tall as they need
        return draw_step_columns(ctx, sl, n, units, box, cols, hl, name, count=steps, icons=icons if has_icon and all(icons) else None)
    if has_icon and need > room:                       # the words need the room the icons take
        has_icon, top = False, pad + 0.16
        room = h - top - pad
        least = min(R._need(_pillar_blocks(u, z, (j + 1) if steps else None), tws[j]) for j, u in enumerate(units)) + 0.1
        if least < SP.HOLLOW * h and not figs:         # no box: the words start under the end of their rule, at the
            pad, top = 0.0, 0.3                        # largest size that fits the wider column
            room, tws = h - top, [R.span24(a, b)[1] - 0.15 for a, b in spans]
            fits = [q for q in (4, 2, 1, 0) if max(R._need(_pillar_blocks(u, q, (j + 1) if steps else None), tws[j]) for j, u in enumerate(units)) <= room and unbroken(q)]
            z = fits[0] if fits else 0
            need = max(R._need(_pillar_blocks(u, z, (j + 1) if steps else None), tws[j]) for j, u in enumerate(units))
    boxed = least >= SP.HOLLOW * h or bool(figs)       # a column with far fewer words than its neighbours stands open: no
    if figs:                                           # half-empty box round it (spacing S9); band heights: the tallest of each across the cards
        bls = [_pillar_blocks(u, z, (j + 1) if steps else None) for j, u in enumerate(units)]
        hn = max(R._need([b for b in bl if b.get("_part") == "head"], tws[j]) for j, bl in enumerate(bls)) + 0.04
        fn = max(R._need([b for b in bl if b.get("_part") == "fig"], tws[j]) for j, bl in enumerate(bls)) + 0.14
        need = hn + fn + max(R._need([b for b in bl if not b.get("_part")], tws[j]) for j, bl in enumerate(bls))
    one = min([1.0] + [f_["size"] / b_["size"] for j, u in enumerate(units) for bl in [_pillar_blocks(u, z, (j + 1) if steps else None)]
                       for b_, f_ in zip(bl, R._fit(bl, tws[j], room, FLOOR)[0]) if b_.get("size")]) if need > room else 1.0
    airy = max((len(u["bullets"]) for u in units), default=0)
    if boxed:
        off = max(0.0, room - need) * PILLAR_LIFT      # half the spare room above the words
        y, room = y + off, room - off
        airy = min(14.0, 0.8 * max(0.0, room - need) * 72 / airy) if not figs and airy > 1 else 0.0   # and a little of
    elif HS.consulting() and PB.column_rows(ctx, sl, n, units, spans, box, [[b_ for b_ in _pillar_blocks(u, 0, (j + 1) if steps else None) if
            b_.get("_part") == "head"] for j, u in enumerate(units)], icons if has_icon and all(icons) else None, name, hl):
        return None                                    # few points, uneven in number: on rows the columns share
    else:                                              # open columns: their words on the columns' own edges, from the top of
        off, pad = 0.0, 0.0                            # the page, as large as the columns take and spread down them
        top = (PILLAR_ICON + 0.2 if has_icon else 0.0) + 0.2
        room, tws = h - top, [R.span24(a, b)[1] - 0.2 for a, b in spans]
        tall = lambda q: max(R._need(_pillar_blocks(u, q, (j + 1) if steps else None), tws[j] * PB.LINE_ROOM) for j, u in enumerate(units))  # noqa: E731
        z = next((q for q in (9, 6, 4, 3, 2, 1) if tall(q) <= room * 0.8 and unbroken(q)), 0)
        need, one = tall(z), 1.0 if tall(z) <= room else one
        airy = min(OPEN_AIR, max(0.0, 0.92 * room - need) * 72 / airy) if airy else 0.0
    if not z:                                              # a word too long for its column at the smallest step: the set goes
        one = min([one] + [PB.word_scale(bl, tw * PB.WORD_ROOM) for bl, tw in zip(said(0), tws)])                 # down with it, to FLOOR
    for j, u in enumerate(units):                          # the rest between the points, the same in every card
        a, b = spans[j]
        cx, cw = R.span24(a, b)
        tx, tw = cx + pad, tws[j]
        on = hl == j
        card = R._fill(sl, cx, y - off, cw, h, TC.BACKGROUND_2, f"{name}Card{j + 1}")
        if not boxed:
            card.fill.background()
        if on or not HS.consulting():                      # a line under the title's line marks the step that counts, only
            R._rule(sl, cx, y - off, cw, TC.ACCENT_1 if (on or not steps) else TC.TEXT_2, 3.0 if on else 1.5, f"ov_{name}Rule{j + 1}")
        if has_icon and icons[j]:
            R.draw_icon(sl, icons[j], tx, y + pad, PILLAR_ICON, TC.ACCENT_1, u["head"],
                        f"ov_Icon_{icons[j]}_{name}{j + 1}")
        bl = _pillar_blocks(u, z, (j + 1) if steps else None)
        mark = PB.mark_width(bl[0]["text"], max(FLOOR, int(bl[0]["size"] * one)), tw, line=0) if HS.consulting() else min(0.5, tw)
        R._fill(sl, tx, y + top - 0.12, mark, 0.04, TC.ACCENT_1, f"ov_{name}Bar{j + 1}")
        if airy >= 2:
            bl = [dict(b_, space_before=b_["space_before"] + airy) if not b_.get("_part") else b_ for b_ in bl]
        if not figs:
            if one < 1:                                    # the fullest card sets the size of all of them
                bl = [dict(b_, size=max(FLOOR, int(b_["size"] * one))) for b_ in bl]
            bl = _fit_trim(bl, tw, room, s, f"column {j + 1}", ctx, n)
            R._shape_text(card, bl, ctx, n, (tx, y + top, tw, room))  # the words in the card: one object to edit
        else:                                          # a key figure: heading, figure and points in three bands,
            hb = [b for b in bl if b.get("_part") == "head"]          # level across the cards; the figure in its own
            fb = [b for b in bl if b.get("_part") == "fig"]           # box, a numeral (the deck's type scale holds
            pb = [b for b in bl if not b.get("_part")]                # body sizes to a few; a figure is not body)
            R._shape_text(card, hb, ctx, n, (tx, y + top, tw, hn))
            if fb:
                R._write(R._box(sl, cx, y + top + hn, cw, fn, f"ov_role_numeral_{name}Figure{j + 1}", pad=pad), fb,
                         ctx, n)
            if pb:
                py = y + top + hn + fn
                pb = _fit_trim(pb, tw, room - hn - fn, s, f"column {j + 1}", ctx, n)
                R._write(R._box(sl, cx, py, cw, room - hn - fn, f"ov_{name}Points{j + 1}", pad=pad), pb, ctx, n)
        if steps and j < k - 1:                        # the flow: a small arrow over the gap to the next card (no
            aw, ah = 0.3, 0.26                         # chevrons by default: owner review; RTL flips it)
            ay = y + pad + (PILLAR_ICON - ah) / 2 if has_icon else y + pad
            _shape(sl, MSO_SHAPE.RIGHT_ARROW, cx + cw + R.GUT / 2 - aw / 2, ay, aw, ah, f"ov_{name}Arrow{j + 1}",
                   fill=TC.ACCENT_1, line=TC.BACKGROUND_1, weight=1.5)


ROW_GAP = 0.16         # between the rows of a page of steps


def step_rows_plan(units, w, h, foot=True, side=True) -> dict | None:
    """How a few short steps fill a page as rows: {size, head, rh, lw, fw, cols}, or None when their words need columns.
    Each row is a dark block (number, timing, name) and a light band with what happens, so two or three steps of a line
    each use the whole body in large type. They used to stand in a strip across the middle with half a page blank."""
    k = len(units)
    if not 1 < k <= 6:
        return None
    rh = (h - ROW_GAP * (k - 1)) / k
    figs = any(u.get("figure") for u in units)
    feet = foot and any(u.get("foot") for u in units)
    lw = R.span24(0, 7)[1]
    fw = (2.6 if figs else 0.0)
    ow = min(3.4, 0.5 + max(R._need_w(u.get("foot") or "", 16, True) for u in units)) if feet else 0.0
    tw = w - lw - fw - ow - 0.6
    nb = {len(u["bullets"]) for u in units}
    many = max(nb)
    cols = many if side and 2 <= many <= 3 and max(R._need_w(_txt(b), 14) for u in units for b in u["bullets"]) \
        <= 2 * (tw / many - 0.3) else 1                    # points of a line each stand side by side, level down the page
    one = rh < 0.9 and not any(u.get("when") for u in units)       # low rows: the number on the name's own line
    tall = rh >= SP.HOLLOW_MIN and not any(u.get("when") for u in units)     # a tall block: its number in large type
    for z in (22, 20, 18, 16, 14) + ((12,) if k == 6 else ()):
        head = min(z + 4, 24) if z > 14 else z + 2
        if any(R._need([{"text": u["when"] or "0", "size": 28 if tall else max(12, z - 4), "bold": True}] * (not one) +
                       [{"text": ("00   " if one else "") + u["head"], "size": head, "bold": True}], lw - 0.5) > rh - 0.24 + 0.08 * one
               or any(R._need_w(wd, head, True) > lw - 0.55 for wd in u["head"].split()) for u in units):
            continue
        need = max((R._need(_row_points(u, z), tw) if cols == 1 else
                    max(R._need([{"text": _txt(b), "size": z}], tw / cols - 0.3) for b in u["bullets"]) if u["bullets"] else 0)
                   for u in units)
        if need > 0.82 * rh or feet and max(R._need([{"text": u.get("foot") or "", "size": min(z, 16)}], ow - 0.2)
                                            for u in units) > rh - 0.2:
            continue
        if figs and any(R._need_w(u["figure"]["value"], z + 10, True) > fw - 0.2 for u in units if u.get("figure")):
            continue
        if rh >= SP.HOLLOW_MIN and any(u["bullets"] for u in units) and (min(
                (R._need(_row_points(u, z), tw) if cols == 1 else 0.3) for u in units) < SP.HOLLOW * rh):
            low = SP.HOLLOW_MIN - 0.06                     # three rows a little lower, in the middle of the body, hold them
            if k == 3 and rh > low and h - 3 * low - 2 * ROW_GAP <= _loose(h):
                return step_rows_plan(units, w, 3 * low + 2 * ROW_GAP, foot, side)
            return None                                    # two words in the middle of a tall band: columns, not rows
        return {"size": z, "head": head, "rh": rh, "lw": lw, "fw": fw, "ow": ow, "tw": tw, "cols": cols, "one": one,
                "num": 28 if tall else max(12, z - 4)}
    return None


def _row_points(u, z):
    return [{"text": _txt(b), "size": z, "bullet": len(u["bullets"]) > 1, "space_before": 6 if q else 0,
             "color": TC.TEXT_1, "prov": b.get("prov") or u.get("prov")} for q, b in enumerate(u["bullets"])]


def draw_step_rows(ctx, sl, n, units, box, plan, hl=None, name="Step", count=True, icons=None, field=None):
    x, y, w, _h = box
    z, rh, lw, cols = plan["size"], plan["rh"], plan["lw"], plan["cols"]
    y += max(0.0, _h - len(units) * rh - ROW_GAP * (len(units) - 1)) / 2
    if not any(u["bullets"] or u.get("foot") or u.get("figure") for u in units):
        cp = step_columns_plan(units, w, _h, icons) if rh >= SP.HOLLOW_MIN else None
        if cp:
            return draw_step_columns(ctx, sl, n, units, box, cp, hl, name if count or icons else name.replace("Point", "Badge"), count=count, icons=icons)
        return _named_rows(ctx, sl, n, units, box, rh, hl, name, count, icons)
    for j, u in enumerate(units):
        cy = y + j * (rh + ROW_GAP)
        band = R._fill(sl, x + lw, cy, w - lw, rh, TC.BACKGROUND_2, f"{field or f'ov_{name}Band'}{j + 1}")
        block = _shape(sl, MSO_SHAPE.RECTANGLE, x, cy, lw, rh, f"ov_{name}{j + 1}",
                       fill=TC.ACCENT_1 if hl == j else TC.TEXT_2)
        num = "  |  ".join(t for t in (f"{j + 1:02d}" if count else "", u.get("when")) if t)   # an order only for steps
        same = plan.get("one") and num
        _in_shape(block, ([{"text": num, "size": plan.get("num") or max(12, z - 4), "bold": True, "numbers": False, "color": TC.BACKGROUND_1}]
                          if num and not same else []) + [{"text": f"{num}   {u['head']}" if same else u["head"], "size": plan["head"], "bold": True, "numbers": False, "heading": True,
                           "color": TC.BACKGROUND_1, "prov": u.get("prov"), "space_before": 3}], ctx, n,
                  (0.95 if icons else 0.24, 0.08, 0.2, 0.08), MSO_ANCHOR.MIDDLE)
        if icons:
            _icon_on_dark(sl, icons[j], x + 0.2, cy + (rh - 0.55) / 2, 0.55, u["head"])
        tx = x + lw + 0.3
        fg = u.get("figure")
        if fg:
            R._write(R._box(sl, tx, cy, plan["fw"], rh, f"ov_role_numeral_{name}Figure{j + 1}", MSO_ANCHOR.MIDDLE),
                     [{"text": fg["value"], "size": z + 10, "bold": True, "numbers": False, "color": TC.ACCENT_1,
                       "prov": fg.get("prov")}] + ([{"text": fg["label"], "size": 12, "numbers": False}] if fg.get("label") else []),
                     ctx, n)
        tx += plan["fw"]
        if u["bullets"] and cols == 1:                     # the words in the band itself: one object to edit
            _in_shape(band, _row_points(u, z), ctx, n, (tx - x - lw, 0.06, w - (tx - x) - plan["tw"], 0.06), MSO_ANCHOR.MIDDLE)
        for q, b in enumerate(u["bullets"] if cols > 1 else []):
            cw = plan["tw"] / cols
            R._write(R._box(sl, tx + q * cw, cy, cw - 0.3, rh, f"ov_{name}Point{j + 1}_{q + 1}", MSO_ANCHOR.MIDDLE),
                     [{"text": _txt(b), "size": z, "color": TC.TEXT_1, "prov": b.get("prov") or u.get("prov")}], ctx, n)
        if u.get("foot"):
            R._write(R._box(sl, x + w - plan["ow"], cy, plan["ow"] - 0.2, rh, f"When{j + 1}", MSO_ANCHOR.MIDDLE),
                     [{"text": u["foot"], "size": min(z, 16), "bold": True, "numbers": False, "color": TC.TEXT_2}], ctx, n)


SAID_ICON = 0.8        # the icon over a sentence on a dark card
MARK = (0.7, 2.0)      # the least and the largest height of the icon or number in a column's head


NUMBER_PT = 96         # and the largest a figure is set there
COUNT_PT = 32          # "01" says the least on the page: near the title's size, and the words get the room
WORDS = {28: 20, 20: 16, 16: 14}      # the words under a name of each size


def _column_words(u, z, name=True, words=None) -> list:
    many = len(u["bullets"]) > 1
    words = words or WORDS[z]
    bl = [{"text": u["head"], "size": z, "bold": True, "numbers": False, "heading": True, "color": TC.TEXT_1, "prov": u.get("prov")}] if name else []
    bl += [{"text": _txt(b), "size": words, "bullet": many, "space_before": 8 if q else 6 if name else 0, "color": TC.TEXT_1,
            "prov": b.get("prov") or u.get("prov")} for q, b in enumerate(u["bullets"])]
    if u.get("foot"):
        bl.append({"text": u["foot"], "size": min(16, words), "bold": True, "numbers": False, "color": TC.TEXT_2, "space_before": 10})
    return bl


def _column_marks(units, icons, count=True) -> list:
    """What stands large in each column's head: its figure, its timing or its number; None where an icon stands."""
    return [(u.get("figure") or {}).get("value") or (None if icons else u.get("when") or f"{j + 1:02d}") for j, u in enumerate(units)]


def _mark_w(text: str, z: float) -> float:
    """A number in a head is set in the heading face, often wider than the body's: "01" at 120 pt broke into 0 and 1."""
    from .common import text_width_in
    return 1.04 * max(R._need_w(text, z, True), text_width_in(text, z, R._font("head", True)))


def _loose(h: float) -> float:
    """What a group in the middle of a box h tall may leave blank. S1 as the audit measures it (whitespace's body, 1.45 to
    7.02 in); the box may itself end above the body's foot."""
    return max(0.1, 2 * (R.BODY_B - 7.02 + SP.FILL_GAP * 5.57 - 0.03) - max(0.0, R.BODY_B - R.BODY_Y - h))


def _low(h: float) -> float:
    """What a group may leave blank under it in a box h tall that starts at the head of the body (S1, as in _loose)."""
    return max(0.05, SP.FILL_GAP * 5.57 - 0.03 - (7.02 - R.BODY_Y - h))


def columns_top(plan, h: float) -> float:
    """How far under the top of a box h tall its columns start: in the middle, or lower when the page would end too high."""
    free = max(0.0, h - plan["head"] - plan["body"])
    return max(free / 2, free - _low(h))


TWO_AIR = 1.1          # inches two steps may leave over them


def _two_columns(units, w, h) -> dict | None:
    """Two steps or points with no icon and no figure: the number small over the name in large type in the head, the words
    under it. "01" at 96 pt was the largest thing on the page and said the least. Two names alone stand one under the
    other in the same large type."""
    if not any(u["bullets"] or u.get("foot") for u in units):
        for z in (54, 48, 44, 40, 36, 32):
            if all(R._need_w(u["head"], z, True) <= w - 1.2 for u in units):
                rh = min((h - ROW_GAP) / 2, (z + COUNT_PT) * 1.2 / 72 / (SP.HOLLOW + 0.03))
                return {"two": z, "rows": rh, "size": 28, "cw": w, "head": 2 * rh + ROW_GAP, "body": 0.0, "mark": MARK[0], "fz": COUNT_PT}
        return None
    cw = (w - R.GUT) / 2
    tw, best = cw - 0.5, None
    short = not any(u.get("foot") for u in units) and all(R._need(_column_words(u, 28, False, 28), tw) <= 28 * 1.2 / 72 + 0.1 for u in units)
    for wz in (28, 20, 16) if short else (20, 28, 16):     # a few words: in type that holds their field
        for z in (32, 36, 40, 44, 28):
            names = [R._need([{"text": u["head"], "size": z, "bold": True}], tw * 0.96) for u in units]
            if max(names) > 2.3 * z * 1.2 / 72 + 0.05 or any(R._need_w(wd, z, True) > tw - 0.05 for u in units for wd in u["head"].split()):
                continue
            head = max(1.2, (COUNT_PT * 1.2 / 72 + min(names)) / (SP.HOLLOW + 0.03))
            if head < COUNT_PT * 1.2 / 72 + max(names) + 0.2:
                continue
            lo = min(R._need(_column_words(u, 28, False, wz), tw * 1.04) for u in units)
            hi = max(R._need(_column_words(u, 28, False, wz), tw * 0.96) for u in units)
            body = max(hi + 0.4, SP.HOLLOW_MIN - 0.06)
            if head + body > h or body >= SP.HOLLOW_MIN and lo < (SP.HOLLOW + 0.02) * body:
                continue
            over = max(0.0, h - head - body - _low(h) - TWO_AIR)
            if best is None or over < best[0] - 0.01:
                best = (over, {"two": z, "words": wz, "size": 28, "cw": cw, "head": head, "body": body, "mark": MARK[0], "fz": COUNT_PT})
        if best and best[0] <= 0.01:
            break
    return best[1] if best and best[0] <= 0.35 else None


def step_columns_plan(units, w, h, icons=None) -> dict | None:
    """How two to five steps or points of few words each stand as columns: {size, cw, head, body, mark}, or None when
    they say too much or too little for it. A dark head with a large icon, number or figure over a light field with the
    name and the words; both are as tall as what they hold needs (spacing S9), so neither is an empty box with two words
    in it. As full-height cards the words floated in the middle of nothing."""
    k = len(units)
    if not 2 <= k <= 5 or h < 3:
        return None
    cw = (w - R.GUT * (k - 1)) / k
    tw = cw - 0.5
    if cw < 2 or any(R._need_w((u.get("figure") or {}).get("value") or "", 40, True) > tw for u in units):
        return None
    marks = [t for t in _column_marks(units, icons) if t]
    if k == 2 and not icons and not any(u.get("figure") or u.get("when") for u in units):
        two = _two_columns(units, w, h)
        if two:
            return two
    if icons and not any(u["bullets"] or u.get("figure") or u.get("when") or u.get("foot") for u in units):
        for z in (28, 24, 20, 18, 16):                     # a sentence each and nothing else: the icon and the sentence in
            need = [R._need([{"text": u["head"], "size": z, "bold": True}], tw) for u in units]      # one dark card. A dark
            if any(R._need_w(wd, z, True) > tw - 0.05 for u in units for wd in u["head"].split()):   # block with only an
                continue                                   # icon in it stood over the words (0.0.52)
            card = max(need) + SAID_ICON + 0.95
            if card <= h and min(need) >= 0.5 * max(need):
                return {"said": z, "cw": cw, "head": min(h, max(card, h - _loose(h))), "body": 0.0, "mark": SAID_ICON, "size": z, "fz": z}
    counted = bool(marks) and not any((u.get("figure") or {}).get("value") or u.get("when") for u in units)
    fz = next((z for z in range(COUNT_PT if counted else NUMBER_PT, 19, -4) if all(_mark_w(t, z) <= cw - 0.7 for t in marks)), 20)
    said_h = fz * 1.2 / 72 + (0.3 if any((u.get("figure") or {}).get("label") for u in units) else 0) + (0.3 if any(u.get("figure") and u.get("when") for u in units) else 0)
    top = max(1.4, said_h / (SP.HOLLOW + 0.02)) if marks else 1.8 * MARK[1]      # a head of one line of words is low
    loose = _loose(h)
    best = None
    for z in (28, 20, 16):
        if any(sum(len(t.split()) for t in (u["head"], *map(_txt, u["bullets"]))) >= SP.MEASURE_WORDS for u in units) and \
                tw * 72 / (0.48 * WORDS[z]) < SP.MEASURE_MIN:
            continue                                       # a line of two or three words is no line to read (S3)
        if any(R._need([{"text": u["head"], "size": z, "bold": True}], tw) > 2.3 * z * 1.2 / 72 + 0.05
               or any(R._need_w(wd, z, True) > tw - 0.05 for wd in u["head"].split()) for u in units):
            continue
        lo = min(R._need(_column_words(u, z), tw * 1.04) for u in units)
        hi = max(R._need(_column_words(u, z), tw * 0.96) for u in units)
        body = max(hi + 0.4, min(1.65 * lo, (0.58 if top > 2 else 0.75) * h))
        head = h - body
        if head < 1.2:
            continue
        head = min(head, top)
        spare = h - body - head - loose                    # what the page would leave blank under the columns past S1:
        if spare > 0 and body < SP.HOLLOW_MIN - 0.05:      # a low field takes some of it as air under its words
            body = min(SP.HOLLOW_MIN - 0.06, body + spare, lo + 1.0)
        off = (SP.HOLLOW + 0.09) * body - lo if body > SP.HOLLOW_MIN - 0.05 else 0.0              # how far the shortest field is from being half full
        if h - body - head > loose + 0.01:
            off += 1
        if best is None or off < best[0] - 0.01:
            best = (off, {"size": z, "cw": cw, "head": head, "body": body, "mark": min(MARK[1], max(MARK[0], 0.56 * head)),
                          "fz": min(fz, int(max(MARK[0], 0.7 * head) * 60))})
        if off <= 0:
            break
    return best[1] if best and best[0] <= 0.02 else None


def _unit_icons(sl, s, units):
    icons = AI.pick([(u.get("icon"), u["head"], " ".join(_txt(b) for b in u["bullets"])) for u in units]) if AI.wanted() else None
    return icons if icons and all(icons) and AI.room(sl, s, len(icons)) else None


def _icon_on_dark(sl, name, x, y, d, meaning):
    R.draw_icon(sl, name, x, y, d, TC.ACCENT_1 if R.icon_badges() else TC.BACKGROUND_1, meaning.replace("**", "")[:60],
                f"ov_Icon_{name}")


def draw_step_columns(ctx, sl, n, units, box, plan, hl=None, name="Step", count=True, icons=None, field=None):
    x, y, _w, h = box
    cw, hh, bh, m = plan["cw"], plan["head"], plan["body"], plan["mark"]
    y += columns_top(plan, h)
    if plan.get("rows"):
        for j, u in enumerate(units):                      # two names and nothing else: a dark row for each
            row = _shape(sl, MSO_SHAPE.RECTANGLE, x, y + j * (plan["rows"] + ROW_GAP), _w, plan["rows"], f"ov_{name}{j + 1}",
                         fill=TC.ACCENT_1 if hl == j else TC.TEXT_2)
            _in_shape(row, [{"text": f"{j + 1:02d}" if count else str(j + 1), "size": COUNT_PT, "bold": True, "heading": True,
                             "numbers": False, "color": TC.BACKGROUND_1},
                            {"text": u["head"], "size": plan["two"], "bold": True, "heading": True, "numbers": False,
                             "color": TC.BACKGROUND_1, "prov": u.get("prov")}], ctx, n, (0.4, 0.1, 0.4, 0.1), MSO_ANCHOR.MIDDLE)
        return None
    if plan.get("said"):
        for j, u in enumerate(units):
            cx = x + j * (cw + R.GUT)
            card = R._fill(sl, cx, y, cw, hh, TC.ACCENT_1 if hl == j else TC.TEXT_2, f"ov_{name}Said{j + 1}")
            _in_shape(card, [{"text": u["head"], "size": plan["said"], "bold": True, "heading": True, "numbers": False,
                              "color": TC.BACKGROUND_1, "prov": u.get("prov")}], ctx, n, (0.25, 0.3 + m + 0.3, 0.25, 0.2), MSO_ANCHOR.TOP)
            _icon_on_dark(sl, icons[j], cx + 0.25, y + 0.3, m, u["head"])
        return None
    said_, fz = _column_marks(units, icons), plan["fz"]      # one size in every head
    for j, u in enumerate(units):
        cx = x + j * (cw + R.GUT)
        block = R._fill(sl, cx, y, cw, hh, TC.ACCENT_1 if hl == j else TC.TEXT_2, f"ov_{name}Head{j + 1}",
                        MSO_SHAPE.PENTAGON if count else MSO_SHAPE.RECTANGLE)
        if count:                                          # steps follow one another: each head points to the next
            block.adjustments[0] = min(0.5, 0.22 / min(cw, hh))
        fg = u.get("figure")
        said = said_[j]
        top = []
        if said:
            top = [{"text": said, "size": fz, "bold": True, "heading": True, "numbers": False, "color": TC.BACKGROUND_1,
                    "prov": (fg or {}).get("prov") or u.get("prov")}]
            if fg and u.get("when"):                       # its number and its date over the figure
                top.insert(0, {"text": f"{j + 1:02d}  |  {u['when']}" if count else u["when"], "size": 14, "bold": True,
                               "numbers": False, "color": TC.BACKGROUND_1})
            if fg and fg.get("label"):
                top.append({"text": fg["label"], "size": 14, "numbers": False, "color": TC.BACKGROUND_1})
        elif u.get("when"):
            top = [{"text": u["when"], "size": 16, "bold": True, "numbers": False, "color": TC.BACKGROUND_1}]
        if plan.get("two"):                                # the number says which, the name says what
            top.append({"text": u["head"], "size": plan["two"], "bold": True, "heading": True, "numbers": False,
                        "color": TC.BACKGROUND_1, "prov": u.get("prov")})
        if top:
            if said:                                       # a display figure: not one of the deck's text sizes
                block.name = f"ov_role_numeral_{name}{'Figure' if fg else 'Head'}{j + 1}"
            _in_shape(block, top, ctx, n, (0.25, 0.1, 0.25, 0.12), MSO_ANCHOR.MIDDLE if said else MSO_ANCHOR.BOTTOM)
        if icons and not fg:
            _icon_on_dark(sl, icons[j], cx + 0.25, y + (hh - m) / 2 - (0.12 if top else 0), m, u["head"])
        low = R._fill(sl, cx, y + hh, cw, bh, TC.BACKGROUND_2, f"{field or f'ov_{name}Band'}{j + 1}")
        _in_shape(low, _column_words(u, plan["size"], not plan.get("two"), plan.get("words")), ctx, n, (0.25, 0.2, 0.25, 0.15), MSO_ANCHOR.TOP)


def _named_rows(ctx, sl, n, units, box, rh, hl, name, count, icons=None) -> None:
    """Rows that have a name and nothing more: the number (or the date) in the dark block, the name on the field. A dark
    block with the name beside an empty field looked like a page somebody forgot to finish."""
    x, y, w, _h = box
    z = next((z for z in (30, 28, 26, 24, 22, 20, 18) if all(R._need([{"text": u["head"], "size": z, "bold": True}], w - 3.6)
                                                             <= rh - 0.2 for u in units)), 16)
    marks = [u.get("when") or ("" if icons else f"{j + 1:02d}" if count else str(j + 1)) for j, u in enumerate(units)]
    bw = 1.1 if icons else min(3.0, max(R._need_w(m, z, True) + 0.7 for m in marks))
    name = name if count or icons else name.replace("Point", "Badge")     # a number says which point, not an order
    for j, (u, m) in enumerate(zip(units, marks)):
        cy = y + j * (rh + ROW_GAP)
        band = R._fill(sl, x + bw, cy, w - bw, rh, TC.BACKGROUND_2, f"ov_{name}Band{j + 1}")
        block = _shape(sl, MSO_SHAPE.RECTANGLE, x, cy, bw, rh, f"ov_{name}{j + 1}",
                       fill=TC.ACCENT_1 if hl == j else TC.TEXT_2)
        if icons:
            _icon_on_dark(sl, icons[j], x + 0.25, cy + (rh - 0.6) / 2, 0.6, u["head"])
        elif m:
            _in_shape(block, [{"text": m, "size": z, "bold": True, "heading": True, "numbers": False, "color": TC.BACKGROUND_1,
                               "align": PP_ALIGN.CENTER}], ctx, n, (0.05, 0.05, 0.05, 0.05), MSO_ANCHOR.MIDDLE)
        _in_shape(band, [{"text": u["head"], "size": z, "bold": True, "heading": True, "numbers": False, "color": TC.TEXT_1,
                          "prov": u.get("prov")}], ctx, n, (0.4, 0.05, 0.3, 0.05), MSO_ANCHOR.MIDDLE)


def _statement(ctx, sl, n, box, big, words, name, prov=None) -> bool:
    """A page that says one thing: what counts, as large as it goes, and the words under it, on one dark panel the full
    height of the body. False when it does not fit. Beside each other in two tall panels both stood in empty boxes."""
    x, y, w, h = box
    words = [dict(b, color=TC.BACKGROUND_1, size=min(b["size"], 32)) for b in words]
    low = R._need(words, w - 1.6) if words else 0
    z = next((z for z in (200, 180, 160, 145, 130, 115, ONE_FIGURE, 80) if R._need_w(big, z, True) <= w - 1.6 and z * 1.2 / 72 + low <= 0.8 * h), None)
    if z is None or not words:
        return False
    panel = R._fill(sl, x, y, w, h, TC.TEXT_2, f"ov_{name}Field")
    fig = z * 1.2 / 72
    top = y + max((h - fig - low - 0.1) / 2, h - fig - low - 0.1 - 0.05 * h)
    R._write(R._box(sl, x + 0.7, top, w - 1.4, fig, f"ov_role_numeral_{name}", MSO_ANCHOR.MIDDLE),
             [{"text": big, "size": z, "bold": True, "heading": True, "numbers": False, "color": TC.BACKGROUND_1,
               "line_spacing": 1.0, "prov": prov}], ctx, n)
    _in_shape(panel, words, ctx, n, (0.7, top - y + fig + 0.1, 0.7, 0.1), MSO_ANCHOR.TOP)
    return True


PHASE_H = 0.8          # the chevron row of a phases page (at least)


def _phases_h(units, w, h) -> float:
    """The height phases as chevrons over open columns would use at their largest type."""
    tw = w / len(units) - 0.45
    need = max(R._need([{"text": _txt(b), "size": R.bump(12) + 4, "bullet": True, "space_before": 8} for b in u["bullets"]], tw)
               if u["bullets"] else 0 for u in units)
    return PHASE_H * 1.6 + 0.2 + need + (1.4 if any(u.get("figure") for u in units) else 0)


def _long(units) -> bool:
    """A step says a sentence: it reads in a row across the page, not under a large number in a third of it."""
    return any(sum(len(_txt(b).split()) for b in u["bullets"]) >= SP.MEASURE_WORDS and len(u["bullets"]) == 1 for u in units)


def draw_phases(ctx, sl, n, s, units, box, hl=None, name="Phase"):
    """A process as phases (0.0.43): a row of chevrons across the top, each holding its number, timing and name (the
    highlighted one in the accent, the rest dark); under them the steps' key figures in a light band, and the points
    in open columns with hairlines between them. No cards, no icons: the page a process takes after a page of icon
    cards, so the two never read as one template. The type steps up while every column fits."""
    x, y, w, h = box
    k = len(units)
    rows = step_rows_plan(units, w, h) if w >= 0.75 * (R.RIGHT - R.LEFT) else None
    icons = _unit_icons(sl, s, units)
    cols = step_columns_plan(units, w, h, icons) if w >= 0.75 * (R.RIGHT - R.LEFT) and not (rows and _long(units)) else None
    if cols:
        return draw_step_columns(ctx, sl, n, units, box, cols, hl, name, icons=icons)
    if rows and (_phases_h(units, w, h) < (1 - SP.FILL_GAP) * h or _long(units)):
        return draw_step_rows(ctx, sl, n, units, box, rows, hl, name)
    d = 0.22                                           # the chevron's point
    sw = (w + (k - 1) * (d - 0.04)) / k
    cols = []
    for j in range(k):
        sx = x + j * (sw - d + 0.04)
        tx = sx + (0.16 if j == 0 else d + 0.08)
        cols.append((sx, tx, sx + sw - d - 0.08 - tx))

    def chev_bl(j, u, z):
        when = u.get("when")
        return [{"text": f"{j + 1:02d}" + (f"  |  {when}" if when else ""), "size": R.bump(11) + z, "bold": True,
                 "numbers": False, "color": TC.BACKGROUND_1},
                {"text": u["head"], "size": R.bump(14) + (4 if z > 1 else z), "bold": True, "numbers": False, "color": TC.BACKGROUND_1,
                 "prov": u.get("prov"), "space_before": 1}]

    def fig_bl(u, z):
        fg = u.get("figure")
        if not fg:
            return [], []
        lab = ([{"text": fg["label"], "size": R.bump(11) + min(z, 2), "color": TC.TEXT_2, "numbers": False}]
               if fg.get("label") else [])
        return [{"text": fg["value"], "size": R.bump(26) + z, "bold": True, "numbers": False, "color": TC.ACCENT_1,
                 "prov": fg.get("prov")}], lab

    def pts_bl(u, z):
        return [{"text": _txt(b), "size": R.bump(12) + z, "bullet": len(u["bullets"]) > 1,
                 "space_before": 8 if q else 0, "color": TC.TEXT_1, "prov": b.get("prov")}
                for q, b in enumerate(u["bullets"])]
    figs = any(u.get("figure") for u in units)
    cz = 1
    few = not figs and max(R._need(pts_bl(u, 4), cols[j][2]) for j, u in enumerate(units)) <= 0.42 * h
    if few and all(R._need_w(wd, R.bump(14) + 4, True) <= cols[j][2] for j, u in enumerate(units)
                   for wd in u["head"].split()):
        cz = next((q for q in (4, 3, 2) if all(   # a line or two per step: the steps themselves read large
            R._need_w(chev_bl(j, u, q)[0]["text"], R.bump(11) + q, True) <= 0.98 * (cols[j][2] - 2 * d * (j > 0)) for j, u in enumerate(units))), 1)
    ch = max(PHASE_H * (1.6 if cz > 1 else 1), max(R._need(chev_bl(j, u, cz), cols[j][2]) for j, u in enumerate(units)) + 0.2)

    def plan(z):
        fv = max((R._need(fig_bl(u, z)[0], cols[j][2]) + 0.04 for j, u in enumerate(units) if u.get("figure")),
                 default=0.0)
        fl = max((R._need(fig_bl(u, z)[1], cols[j][2]) for j, u in enumerate(units) if fig_bl(u, z)[1]),
                 default=0.0)
        ph = max(R._need(pts_bl(u, z), cols[j][2]) for j, u in enumerate(units))
        return fv, fl, ph
    room = h - ch - 0.2
    z = next((z for z in ((6, 5) if few else ()) + (4, 3, 2, 1) if sum(plan(z)) + (0.5 if figs else 0) <= 0.7 * room), 0)
    fv, fl, ph = plan(z)
    band = fv + fl + 0.4 if figs else 0.0
    spare = max(0.0, room - band - ph - 0.3)
    if figs:                                           # the band takes a share of what the words leave
        band += min(0.5, 0.3 * spare)
    for j, u in enumerate(units):
        kind = MSO_SHAPE.PENTAGON if j == 0 else MSO_SHAPE.CHEVRON
        shp = _shape(sl, kind, cols[j][0], y, sw, ch, f"ov_{name}{j + 1}",
                     fill=TC.ACCENT_1 if hl == j else TC.TEXT_2)
        shp.adjustments[0] = min(1.0, d / min(sw, ch))
        cb = _fit_trim(chev_bl(j, u, cz), cols[j][2], ch - 0.12, s, f"phase {j + 1}", ctx, n)
        _in_shape(shp, cb, ctx, n, (cols[j][1] - cols[j][0], 0.06, d + 0.08, 0.06), MSO_ANCHOR.MIDDLE)
    by = y + ch + 0.2
    if figs:
        R._fill(sl, x, by, w, band, TC.BACKGROUND_2, f"ov_{name}FigureBand")
        fy = by + (band - fv - fl) / 2
        for j, u in enumerate(units):
            val, lab = fig_bl(u, z)
            _sx, tx, tw = cols[j]
            if val:
                R._write(R._box(sl, tx, fy, tw, fv, f"ov_role_numeral_{name}Figure{j + 1}"), val, ctx, n)
            if lab:
                R._write(R._box(sl, tx, fy + fv, tw, fl + 0.04, f"ov_{name}FigureLabel{j + 1}"), lab, ctx, n)
        by += band + 0.22
    rest = y + h - by
    for j, u in enumerate(units):
        _sx, tx, tw = cols[j]
        tb = _fit_trim(pts_bl(u, z), tw, rest, s, f"phase {j + 1}", ctx, n)
        R._write(R._box(sl, tx, by, tw, rest, f"ov_{name}Body{j + 1}"), tb, ctx, n)
        if j:
            _vrule(sl, tx - 0.15, by, rest, name=f"ov_{name}Divider{j}")


def _surface(look):
    return TC.BACKGROUND_1 if LOOKS[look]["card"] else TC.BACKGROUND_2


def steps_as_cards(part, w, h) -> bool:
    """A short process (2 to 5 steps whose words fill under a third of the region) across most of the body width
    and at least 2.6in tall: drawn as numbered step cards the full height (draw_pillars), with no frame around it."""
    steps = [st if isinstance(st, dict) else {"title": str(st)} for st in part.get("steps") or []]
    k = len(steps)
    if not (2 <= k <= 5 and w >= 0.75 * (R.RIGHT - R.LEFT) and h >= 2.6) or os.environ.get("MH_PILLARS") == "0":
        return False
    tw = w / k - 0.7
    if not any(st.get("bullets") or st.get("figure") or st.get("when") for st in steps):
        need = max(R._need([{"text": _txt(st.get("title")), "size": R.bump(12), "bold": True},
                            {"text": _txt(st.get("text")), "size": R.bump(11), "space_before": 4}], tw) for st in steps)
        return need <= 0.35 * h
    # 0.0.41: steps with their timing, target figure and points: cards while the fullest fits the card's text room
    need = max(R._need(_pillar_blocks(u, 0, j + 1), tw) for j, u in enumerate(step_units(steps)))
    return need <= 0.8 * (h - 1.5)


CHAIN_H = 0.7          # inches: a chain of step names across the page
CHAIN_ARROW = 0.3      # and the room of the arrow between two of them


def names_only(part) -> bool:
    """Four or more steps of a name each and nothing said about any: a chain across the page. As a list down half a page it
    read as an index with no meaning beside the chart (the owner's water deck)."""
    st = [x for x in part.get("steps") or [] if x] if isinstance(part, dict) and part.get("type") == "process" else []
    return len(st) >= 4 and all(isinstance(x, str) or isinstance(x, dict) and not any(
        x.get(k) for k in ("text", "bullets", "when", "figure", "sub")) for x in st)


def _chain_size(titles, bw) -> int:
    """The type size of a chain's names in boxes bw wide: no word broken, two lines at most; 0 when 12 pt is too large."""
    return next((z for z in (16, 15, 14, 13, 12) if all(
        all(R._need_w(wd, z, True) * 1.06 <= bw - 0.16 for wd in t.split())
        and R._need([{"text": t, "size": z, "bold": True}], bw - 0.16) <= CHAIN_H - 0.12 for t in titles)), 0)


def chain_h(part) -> float:
    """The height a chain needs: names of one line take less of a small page (a client's frame) than names of two."""
    t = [_txt(st.get("title") if isinstance(st, dict) else st) for st in part.get("steps") or []][:8]
    bw = (R.RIGHT - R.LEFT - CHAIN_ARROW * (len(t) - 1)) / max(1, len(t))
    z = _chain_size(t, bw)
    return 0.46 if z and all(R._need_w(v, z, True) * 1.06 <= bw - 0.16 for v in t) else CHAIN_H


def chain_highlight(part, page: str):
    """The highlighted step of a chain, or None when the page never names it: one coloured step of six that nothing on the
    page speaks of asks a question the slide does not answer (owner)."""
    hl = part.get("highlight")
    st = [_txt(x.get("title") if isinstance(x, dict) else x) for x in part.get("steps") or []]
    if not isinstance(hl, int) or isinstance(hl, bool) or not 0 <= hl < len(st):
        return None
    words = set(re.findall(r"[^\W\d_]{3,}", st[hl].lower()))
    return hl if words and words <= set(re.findall(r"[^\W\d_]{3,}", page.lower())) else None


def draw_chain(ctx, sl, n, part, box, i, s) -> bool:
    """The names in equal boxes across the region, an arrow in each gap. False when they do not fit."""
    x, y, w, h = box
    st = [x_ if isinstance(x_, dict) else {"title": str(x_)} for x_ in part.get("steps") or []][:8]
    k = len(st)
    bw = (w - CHAIN_ARROW * (k - 1)) / k
    titles = [_txt(x_.get("title")) for x_ in st]
    z = _chain_size(titles, bw)
    if not z:
        return False
    hl = part.get("_chain_hl")
    bh = min(h, CHAIN_H)
    for j, t in enumerate(titles):
        bx = x + j * (bw + CHAIN_ARROW)
        on = hl == j
        shp = _shape(sl, MSO_SHAPE.RECTANGLE, bx, y, bw, bh, f"ov_Step{i}_{j + 1}", fill=TC.ACCENT_1 if on else TC.BACKGROUND_2)
        _in_shape(shp, [{"text": t, "size": z, "bold": True, "numbers": False, "align": PP_ALIGN.CENTER,
                         "color": TC.BACKGROUND_1 if on else TC.TEXT_1, "prov": st[j].get("prov")}], ctx, n,
                  (0.08, 0.04, 0.08, 0.04), MSO_ANCHOR.MIDDLE)
        if j < k - 1:
            R.head_chevron(sl, bx + bw + 0.06, y + bh / 2, bx + bw + CHAIN_ARROW - 0.09, y + bh / 2, TC.ACCENT_1, size=0.17,
                           name=f"ov_StepArrow{i}_{j + 1}")
    return True


def p_process(ctx, sl, n, part, box, look, i, s, card):
    x, y, w, h = box
    if part.get("_chain") and draw_chain(ctx, sl, n, part, box, i, s):
        return
    steps = [st if isinstance(st, dict) else {"title": str(st)} for st in part.get("steps") or []]
    if len(steps) > 6:
        _note(s, f"part {i}: process steps left out: " + "; ".join(_txt(v) for v in steps[6:]))
        steps = steps[:6]
    k = max(1, len(steps))
    hl = part.get("highlight")
    surf = _surface(look)
    d, g = 0.2, 0.05
    sw = (w + (k - 1) * (d - g)) / k
    tw = sw - 2 * d - 0.14
    words = [wd for st in steps for wd in re.findall(r"\S+", _txt(st.get("title")) + " " + _txt(st.get("text")))]
    fits = all(R._need_w(wd, R.bump(12), True) * 1.15 <= tw for wd in words)   # else a word breaks mid-word
    need = lambda z: max(R._need([{"text": _txt(st.get("title")), "size": R.bump(12) + z, "bold": True},  # noqa: E731
                                  {"text": _txt(st.get("text")), "size": R.bump(11) + z, "space_before": 4}], tw)
                         for st in steps)
    if k >= 4 and w >= 0.75 * (R.RIGHT - R.LEFT) and h >= 3.5 and not steps_as_cards(part, w, h):     # too many steps, or
        rows = step_rows_plan(step_units(steps), w, h)      # too much said, for columns: strips of text down the page
        if rows:
            return draw_step_rows(ctx, sl, n, step_units(steps), box, rows, hl, f"Step{i}_")
    if steps_as_cards(part, w, h):
        # 0.0.41: a short process in a tall region: numbered step cards the full height, arrows between them. The
        # chevron row took the top quarter of the page and left the rest empty (template matrix, every master).
        units = step_units(steps)
        cards = getattr(ctx, "card_pages", None)
        if cards and os.environ.get("MH_STEP_PHASES") != "0":
            # 0.0.43: after a page of icon cards the deck's process is phases (a chevron per step over open
            # columns), so the two pages never read as one template (owner review: "the slides look the same")
            return draw_phases(ctx, sl, n, s, units, box, hl=hl, name=f"Phase{i}_")
        icons = _unit_icons(sl, s, units)
        cols = None if _long(units) and step_rows_plan(units, w, h) else step_columns_plan(units, w, h, icons)
        if cols:
            return draw_step_columns(ctx, sl, n, units, box, cols, hl, f"Step{i}_", icons=icons)
        rows = step_rows_plan(units, w, h)                  # neither a head and a field nor a card fits what they say:
        if rows:                                           # a row for each, in large type
            return draw_step_rows(ctx, sl, n, units, box, rows, hl, f"Step{i}_")
        if cards is not None:
            cards.append(n)
        return draw_pillars(ctx, sl, n, s, units, box, steps=True, hl=hl, name=f"Step{i}_")
    if k == 1 and part.get("_alone") and w >= 9:           # one step alone is a statement, not a list of one
        one = [{"text": _txt(steps[0].get("title")), "size": R.bump(12) + 20, "bold": True, "numbers": False,
                "heading": True, "color": TC.TEXT_1, "prov": steps[0].get("prov")}]
        if steps[0].get("text"):
            one.append({"text": _txt(steps[0]["text"]), "size": R.bump(11) + 9, "space_before": 10, "prov": steps[0].get("prov")})
        if _statement(ctx, sl, n, box, "1", one, f"Step{i}_1"):
            return
    if k == 1 and part.get("_alone") and need(24) <= 0.6 * h:
        ph = h
        panel = R._fill(sl, x, y, w, ph, TC.BACKGROUND_2, f"ov_Step{i}_1")
        R._fill(sl, x, y, 0.07, ph, TC.ACCENT_1, f"ov_StepRule{i}_1")
        bl = [{"text": _txt(steps[0].get("title")), "size": R.bump(12) + 24, "bold": True, "numbers": False,
               "heading": True, "color": TC.TEXT_1, "prov": steps[0].get("prov")}]
        if steps[0].get("text"):
            bl.append({"text": _txt(steps[0]["text"]), "size": R.bump(11) + 11, "space_before": 10, "prov": steps[0].get("prov")})
        return _in_shape(panel, bl, ctx, n, (0.4, 0.2, 0.4, 0.2), MSO_ANCHOR.MIDDLE)
    bump = next((z for z in (3, 2, 1) if need(z) <= 0.55 * h), 0)     # one type size for every step
    ch = min(h, max(1.1, need(bump) + 0.5))               # chevrons as tall as their text needs
    # chevrons only where they fill the region: in a tall region they left most of it empty (forge-kb eval, P20 on
    # the process parts of 3 dev decks); there the stacked steps below take the height instead
    if not R.tiles() and 3 <= k <= 5 and w >= 5.5 and h >= 3.5 and all(st.get("text") for st in steps) \
            and need(3) < SP.HOLLOW * (h - 0.3):           # a few words each in columns the height of the page: four tall
        rows = step_rows_plan(step_units(steps), w, h)     # empty boxes (owner). A row for each fills the region instead
        if rows:
            return draw_step_rows(ctx, sl, n, step_units(steps), box, rows, hl, f"Step{i}_")
    if not R.tiles():                                     # columns under a rule: the step in bold, its text below
        return _steps_plain(ctx, sl, n, steps, hl, x, y, w, h, i, s, bump)
    if w / k >= 1.25 and w > h * 0.9 and fits and (ch >= 0.6 * h or w >= 1.8 * h):   # wide: chevrons, text inside
        y += (h - ch) * 0.35
        for j, st in enumerate(steps):
            sx = x + j * (sw - d + g)
            on = hl == j
            kind = MSO_SHAPE.PENTAGON if j == 0 else MSO_SHAPE.CHEVRON
            shp = _shape(sl, kind, sx, y, sw, ch, f"ov_Step{i}_{j + 1}", fill=TC.TEXT_2 if on else surf)
            shp.adjustments[0] = min(1.0, d / min(sw, ch))
            fg = TC.BACKGROUND_1 if on else TC.TEXT_1
            bl = [{"text": _txt(st.get("title")), "size": R.bump(12), "bold": True, "numbers": False,
                   "color": TC.BACKGROUND_1 if on else TC.TEXT_2}]
            if st.get("text"):
                bl.append({"text": _txt(st["text"]), "size": R.bump(11), "space_before": 4, "color": fg, "prov": st.get("prov")})
            bl = _fit_trim(R._grow(bl, tw, ch - 0.25, bump), tw, ch - 0.25, s, f"step {j + 1} of part {i}", ctx, n)
            _in_shape(shp, bl, ctx, n, (0.07 if j else 0.12, 0.12, 0.07, 0.1), MSO_ANCHOR.TOP)
        return
    # tall: a stage badge (pentagon) with the step title, its text beside it, hairlines between steps
    g = 0.08
    rh = (h - g * (k - 1)) / k
    bw = min(1.9, max(1.1, 0.36 * w))
    tx, tw = x + bw + 0.12, w - bw - 0.12
    for j, st in enumerate(steps):
        ry = y + j * (rh + g)
        on = hl == j
        badge = _shape(sl, MSO_SHAPE.PENTAGON, x, ry, bw, rh, f"ov_Step{i}_{j + 1}",
                       fill=TC.ACCENT_1 if on else TC.TEXT_2)
        badge.adjustments[0] = min(1.0, 0.18 / min(bw, rh))
        bb = [{"text": _txt(st.get("title")), "size": R.bump(12), "bold": True, "numbers": False, "color": TC.BACKGROUND_1}]
        bb = _fit_trim(bb, bw - 0.3, rh - 0.08, s, f"step {j + 1} of part {i}", ctx, n)
        _in_shape(badge, bb, ctx, n, (0.1, 0.03, 0.06, 0.03), MSO_ANCHOR.MIDDLE)
        if st.get("text"):
            tb = [{"text": _txt(st["text"]), "size": R.bump(12), "prov": st.get("prov")}]
            tb = _fit_trim(tb, tw - 0.04, rh - 0.06, s, f"step {j + 1} of part {i}", ctx, n)
            body = _shape(sl, MSO_SHAPE.RECTANGLE, tx, ry, tw, rh, f"ov_StepText{i}_{j + 1}")
            _in_shape(body, tb, ctx, n, (0.02, 0.02, 0.02, 0.02), MSO_ANCHOR.MIDDLE)
        if j < k - 1:
            R._rule(sl, tx, ry + rh + g / 2, tw, TC.ACCENT_5, 0.5, f"ov_StepRule{i}_{j + 1}")


def _steps_plain(ctx, sl, n, steps, hl, x, y, w, h, i, s, bump):
    """Process steps with no chevrons or badges: side by side when the region is wide enough, each a column with a
    rule over it (accent and heavier on the highlighted step), else stacked rows with hairlines between."""
    k = max(1, len(steps))
    def blocks(st, z, on, more=True):
        bl = [{"text": _txt(st.get("title")), "size": R.bump(12) + z, "bold": True, "numbers": False,
               "color": TC.ACCENT_1 if on else TC.TEXT_1}]
        if st.get("text"):
            bl.append({"text": _txt(st["text"]), "size": R.bump(11) + z, "space_before": 4, "prov": st.get("prov")})
        if more:                                          # 0.0.50: the step's own points, written by the planner,
            for b in (st.get("bullets") or [])[:3]:       # were dropped and left two thirds of the panel empty
                b = b if isinstance(b, dict) else {"text": str(b)}  # (the user's coffee slide 2)
                if _txt(b):
                    bl.append({"text": _txt(b), "size": R.bump(11) + z, "bullet": True, "space_before": 5,
                               "prov": b.get("prov") or st.get("prov")})
        return bl
    g = 0.25
    cw = (w - g * (k - 1)) / k
    words = [wd for st in steps for wd in re.findall(r"\S+", _txt(st.get("title")) + " " + _txt(st.get("text")))]
    icons = _step_icons(sl, s, steps)                     # each step's own icon, when every step has one
    if w >= 1.5 * h and cw >= 1.2 and all(R._need_w(wd, R.bump(12), True) * 1.15 <= cw for wd in words):
        # side by side only in a wide region: in a near-square one short columns left most of it empty (P20)
        top = 0.0
        if icons:                                         # the icon over its step's rule, the text as large as
            top = STEP_ICON + 0.14                        # what is left takes, never cut for the icon
            if max(R._need(blocks(st, 0, False), cw) for st in steps) > h - top - 0.14:
                icons, top = None, 0.0
        hh = h - top
        iw = cw - 0.24                                    # 0.0.50: each step a full-height panel, its words inset
        more = max(R._need(blocks(st, 0, False), iw) for st in steps) <= hh - 0.3
        z = next((z for z in (6, 5, 4, 3, 2, 1) if max(R._need(blocks(st, z, False, more), iw) for st in steps)
                  <= 0.97 * (hh - 0.3)), 0)               # one type size for every step, as large as the region takes
        for j, st in enumerate(steps):
            sx = x + j * (cw + g)
            on = hl == j
            if icons:
                R.draw_icon(sl, icons[j], sx, y, STEP_ICON, TC.ACCENT_1, _txt(st.get("title"))[:60])   # ov_Icon_<key>
            # a panel the full height of the region: columns of a few lines over an empty half page read as space
            # nobody used (the user's coffee slide 2)
            panel = R._fill(sl, sx, y + top, cw, hh, TC.BACKGROUND_2, f"ov_Step{i}_{j + 1}")
            R._rule(sl, sx, y + top, cw, TC.ACCENT_1 if on else TC.TEXT_2, 2.0 if on else 1.0,
                    f"ov_StepRule{i}_{j + 1}")
            bl = _fit_trim(blocks(st, z, on, more), iw, hh - 0.3, s, f"step {j + 1} of part {i}", ctx, n)
            _in_shape(panel, bl, ctx, n, (0.12, 0.16, 0.12, 0.06), MSO_ANCHOR.TOP)   # the words in the panel itself
        return
    gap = STEP_GAP
    rh = (h - gap * (k - 1)) / k
    d = min(STEP_ICON, rh - 0.1)
    lead = d + 0.16                                       # the icon leads each row, the text beside it
    if icons and (d < 0.3 or any(R._need(blocks(st, 0, False), w - lead) > rh - 0.04 for st in steps)):
        icons = None
    tx, tw = (x + lead, w - lead) if icons else (x, w)
    more = max(R._need(blocks(st, 0, False), tw) for st in steps) <= 0.9 * rh
    z = next((z for z in (4, 3, 2, 1) if max(R._need(blocks(st, z, False, more), tw) for st in steps) <= 0.8 * rh), 0)
    for j, st in enumerate(steps):
        ry = y + j * (rh + gap)
        if icons:
            R.draw_icon(sl, icons[j], x, ry + (rh - d) / 2, d, TC.ACCENT_1, _txt(st.get("title"))[:60])
        bl = _fit_trim(blocks(st, z, hl == j, more), tw, rh - 0.04, s, f"step {j + 1} of part {i}", ctx, n)
        R._write(R._box(sl, tx, ry, tw, rh, f"ov_Step{i}_{j + 1}", MSO_ANCHOR.MIDDLE), bl, ctx, n)
        if j < k - 1:
            R._rule(sl, x, ry + rh + gap / 2, w, TC.ACCENT_5, 0.5, f"ov_StepRule{i}_{j + 1}")


STEP_GAP = 0.08                                         # between the rows of a list of steps
STEP_ICON = 0.42                                        # a step's icon (render.POINT_MARK: one icon size per deck)


def _step_icons(sl, s, steps) -> list | None:
    """One icon per process step from its title and text (forge/auto_icons.py), or None: off, under 3 or over 6
    steps, a step with no confident match, or no room under the slide's icon cap."""
    from . import auto_icons as AI
    icons = AI.pick([(st.get("icon"), st.get("title"), st.get("text")) for st in steps])
    return icons if icons and AI.room(sl, s, len(icons)) else None


TL_STEPS = (4, 2, 0)                                    # type steps a horizontal timeline takes, largest first


def _tl_label(m, z, on=False):
    out = [{"text": _txt(m.get("label") or m.get("title")), "size": R.bump(12) + z, "numbers": False,
            "align": PP_ALIGN.CENTER, "bold": bool(m.get("text")) or on, "prov": m.get("prov")}]
    if m.get("text"):
        out.append({"text": _txt(m["text"]), "size": R.bump(11) + z, "align": PP_ALIGN.CENTER, "space_before": 4})
    return out


def _tl_band(ms, cw, z, dot=0.18):
    """(dates blocks, date height, label height, band height) of a horizontal timeline at type step z."""
    dates = [[{"text": _txt(m.get("date")), "size": R.bump(12) + z, "bold": True, "numbers": False,
               "color": TC.ACCENT_1, "align": PP_ALIGN.CENTER}] for m in ms]
    dh = max([R._need(d, cw) for d in dates if d[0]["text"]] or [0.0]) + 0.04
    ln = max([R._need(_tl_label(m, z), cw) for m in ms] or [0.0]) + 0.04
    return dates, dh, ln, dh + 0.16 + dot + 0.12 + ln


def p_timeline(ctx, sl, n, part, box, look, i, s, card):
    x, y, w, h = box
    ms = [m if isinstance(m, dict) else {"label": str(m)} for m in part.get("milestones") or part.get("items") or []]
    if len(ms) > 8:
        _note(s, f"part {i}: milestones left out: " + "; ".join(_txt(v) for v in ms[8:]))
        ms = ms[:8]
    k = max(1, len(ms))
    hl = part.get("highlight")
    dot = 0.18
    if w > h and card is None:                           # a roadmap: dates over a slim band with milestone
        return _roadmap(ctx, sl, n, ms, hl, x, y, w, h, i, s)   # diamonds, a column of words under each
    if w > h:                                            # horizontal: dates above the axis, labels below
        sp = w / k
        cw = sp - 0.12
        lab = lambda j, z: _tl_label(ms[j], z, hl == j)  # noqa: E731
        for z in TL_STEPS:                               # the largest type at which the band fits its box; the band
            dates, dh, ln, band = _tl_band(ms, cw, z)    # sits at the top of the box (the composition gave the box
            if band <= h or z == 0:                      # its height from the band: no white above and below it)
                break
        cards = h - band > 0.9 and card is None           # room under the band: each milestone gets a card that runs
        if not cards:                                      # to the foot of its box (no white block under a roadmap)
            if card is not None and h - band > 0.6:        # inside a card: the band sits in the card's middle
                y += (h - band) / 2
            h = min(h, band + 0.04)
        ly = y + dh + 0.16 + dot / 2
        R._rule(sl, x, ly, w, TC.TEXT_2, 1.5, f"ov_TimelineAxis{i}")
        lh = max(0.2, y + h - (ly + dot / 2 + 0.12))
        tl_cards = {}
        if cards:                                          # each card as tall as the longest label needs, plus air: a
            lh = min(lh, ln + 0.5)                         # thin roadmap stays thin and is flagged (P20) for detail
            for j in range(len(ms)):
                cx = x + sp * (j + 0.5)
                tl_cards[j] = _shape(sl, MSO_SHAPE.RECTANGLE, cx - cw / 2, ly + dot / 2 + 0.12, cw, lh,
                                     f"ov_TLCard{i}_{j + 1}", fill=TC.ACCENT_1 if hl == j else TC.BACKGROUND_2)
            cw, lh = cw - 0.24, lh - 0.24                  # the label is written into its card
        for j, m in enumerate(ms):
            cx = x + sp * (j + 0.5)
            on = hl == j
            dd = dot * (1.4 if on else 1)
            _shape(sl, MSO_SHAPE.OVAL, cx - dd / 2, ly - dd / 2, dd, dd, f"ov_TLDot{i}_{j + 1}",
                   fill=TC.ACCENT_3 if on else TC.ACCENT_1, line=TC.BACKGROUND_1, weight=1.5)
            if dates[j][0]["text"]:
                R._write(R._box(sl, cx - cw / 2, y, cw, dh, f"ov_TLDate{i}_{j + 1}", MSO_ANCHOR.BOTTOM), dates[j])
            lb = _fit_trim(lab(j, z), cw, lh, s, f"milestone {j + 1} of part {i}", ctx, n)
            if cards:
                if on:
                    lb = [dict(b_, color=TC.BACKGROUND_1) for b_ in lb]
                R._shape_text(tl_cards[j], lb, ctx, n, (cx - cw / 2, ly + dot / 2 + 0.24, cw, lh), MSO_ANCHOR.TOP)
                continue
            R._write(R._box(sl, cx - cw / 2, ly + dot / 2 + 0.12, cw, lh, f"ov_TLLabel{i}_{j + 1}"), lb, ctx, n)
        return
    # vertical: axis down the left, each milestone's date and label to its right
    rh = h / k
    ax = x + 0.12
    _vline(sl, ax, y + 0.05, h - 0.1, TC.TEXT_2, 1.5, f"ov_TimelineAxis{i}")
    for j, m in enumerate(ms):
        ry = y + j * rh
        on = hl == j
        dd = dot * (1.4 if on else 1)
        bl = [{"text": _txt(m.get("date")), "size": R.bump(12), "bold": True, "numbers": False, "color": TC.ACCENT_1},
              {"text": _txt(m.get("label") or m.get("title")), "size": R.bump(12), "numbers": False, "bold": on,
               "prov": m.get("prov")}]
        if m.get("text"):
            bl.append({"text": _txt(m["text"]), "size": R.bump(11), "space_before": 2})
        bl = [b for b in bl if b["text"]]
        tx, tw = x + 0.4, w - 0.4
        bl = _fit_trim(bl, tw, rh - 0.08, s, f"milestone {j + 1} of part {i}", ctx, n)
        need = min(rh - 0.04, R._need(bl, tw))
        _shape(sl, MSO_SHAPE.OVAL, ax - dd / 2, ry + 0.02 + R._pitch(R.bump(12)) / 144 - dd / 2 + 0.03, dd, dd,
               f"ov_TLDot{i}_{j + 1}", fill=TC.ACCENT_3 if on else TC.ACCENT_1, line=TC.BACKGROUND_1, weight=1.5)
        R._write(R._box(sl, tx, ry, tw, max(need, rh - 0.04), f"ov_TLLabel{i}_{j + 1}"), bl, ctx, n)


def _road_rows(ctx, sl, n, ms, hl, x, y, w, h, i, s) -> bool:
    """Two to five dated steps with a line each, on a page of their own: the time line runs down the page, the date
    large on its left, the name and what happens on its right. In columns under a level line the same words set 17
    characters to a line and ended half way down. False when the words need more height than their share."""
    k = len(ms)
    rh = h / k
    dw = 2.3 if w >= 9 else 1.3
    ax = x + dw + 0.35                                      # the dates' column, the line
    tx = ax + 0.45
    icons = _step_icons(sl, s, [{"icon": m.get("icon"), "title": m.get("label") or m.get("title"),
                                 "text": m.get("text")} for m in ms])
    ic = 0.5
    if icons:
        tx += ic + 0.25
    tw = x + w - tx

    def blocks(m, z):
        bl = [{"text": _txt(m.get("label") or m.get("title")), "size": R.bump(14) + z, "bold": True, "numbers": False,
               "heading": True, "prov": m.get("prov")}]
        if m.get("text"):
            bl.append({"text": _txt(m["text"]), "size": R.bump(12) + z, "space_before": 4, "prov": m.get("prov")})
        for d in (m.get("bullets") or [])[:3]:
            bl.append({"text": _txt(d), "size": R.bump(12) + z, "bullet": True, "space_before": 3,
                       "prov": (d.get("prov") if isinstance(d, dict) else None) or m.get("prov")})
        return bl
    if any(len(m.get("bullets") or []) > 3 for m in ms):
        return False
    z = next((z for z in (6, 4, 3, 2, 1, 0) if max(R._need(blocks(m, z), tw) for m in ms) <= rh - 0.3
              and all(R._need_w(_txt(m.get("date")), R.bump(14) + z, True) <= dw - 0.1 for m in ms)), None)
    if z is None:
        return False
    _vline(sl, ax, y + rh / 2, h - rh, TC.ACCENT_1, 2.0, f"ov_RoadBand{i}")
    for j, m in enumerate(ms):
        cy, on = y + (j + 0.5) * rh, hl == j
        dd = 0.34 if on else 0.26
        _shape(sl, MSO_SHAPE.DIAMOND, ax - dd / 2, cy - dd / 2, dd, dd, f"ov_RoadMark{i}_{j + 1}",
               fill=TC.TEXT_2 if on else TC.ACCENT_1, line=TC.BACKGROUND_1, weight=1.0)
        R._write(R._box(sl, x, cy - rh / 2, dw, rh, f"ov_RoadDate{i}_{j + 1}", MSO_ANCHOR.MIDDLE),
                 [{"text": _txt(m.get("date")), "size": R.bump(14) + z, "bold": True, "numbers": False,
                   "color": TC.ACCENT_1, "align": PP_ALIGN.RIGHT}])
        if icons:
            R.draw_icon(sl, icons[j], ax + 0.45, cy - ic / 2, ic, TC.ACCENT_1, _txt(m.get("label") or m.get("title"))[:60])
        R._write(R._box(sl, tx, cy - rh / 2, tw, rh, f"ov_RoadText{i}_{j + 1}", MSO_ANCHOR.MIDDLE), blocks(m, z), ctx, n)
        if j:
            R._rule(sl, tx, y + j * rh, x + w - tx, TC.ACCENT_5, 0.5, f"ov_RoadRule{i}_{j}")
    return True


def _roadmap(ctx, sl, n, ms, hl, x, y, w, h, i, s):
    """The roadmap look (BCG, think-cell): each milestone's date left-aligned in the accent colour, a slim accent band
    with a diamond per milestone (the highlighted one dark and larger), and under it a column per milestone with its
    label in bold and what happens then, left-aligned, thin rules between the columns down to the foot. No boxes
    and no centred text."""
    k = max(1, len(ms))
    if k >= 4 and h >= 3.0 and not any(m.get("text") or m.get("bullets") for m in ms):
        return _dates_both_sides(ctx, sl, n, ms, hl, x, y, w, h, i, s)
    if 2 <= k <= 5 and w >= 5 and h >= 3.6 and _road_rows(ctx, sl, n, ms, hl, x, y, w, h, i, s):
        return
    gap = 0.25
    cw = (w - gap * (k - 1)) / k
    dz = R.bump(14)
    dates = [[{"text": _txt(m.get("date")), "size": dz, "bold": True, "numbers": False, "color": TC.ACCENT_1}]
             for m in ms]
    dh = max([R._need(d, cw) for d in dates if d[0]["text"]] or [0.0]) + 0.04
    yb = y + dh + 0.1                                     # the band
    R._fill(sl, x, yb, w, 0.05, TC.ACCENT_1, f"ov_RoadBand{i}")
    top = yb + 0.32
    avail = max(0.4, y + h - top)
    icons = _step_icons(sl, s, [{"icon": m.get("icon"), "title": m.get("label") or m.get("title"),
                                 "text": m.get("text")} for m in ms])   # each milestone's icon over its words,
    if icons and avail - STEP_ICON - 0.14 >= 0.8:                       # when every one has one and they fit
        itop, top = top, top + STEP_ICON + 0.14
        avail -= STEP_ICON + 0.14
    else:
        icons = None
    cols_ = []
    for m in ms:
        bl = [{"text": _txt(m.get("label") or m.get("title")), "size": R.bump(16), "bold": True, "numbers": False,
               "prov": m.get("prov")}]
        if m.get("text"):
            bl.append({"text": _txt(m["text"]), "size": R.bump(14), "space_before": 6, "prov": m.get("prov")})
        for d in m.get("bullets") or []:
            bl.append({"text": _txt(d), "size": R.bump(13), "bullet": True, "space_before": 4})
        cols_.append(bl)
    for bump in (4, 3, 2, 1, 0):                          # the largest step at which every column fits
        grown = [[dict(b_, size=b_["size"] + bump) for b_ in bl] for bl in cols_]
        if all(R._need(bl, cw) <= 0.8 * avail for bl in grown):
            cols_ = grown
            break
    ratio = min([f_["size"] / b_["size"] for bl in cols_ for b_, f_ in zip(bl, _words_fit(bl, cw)) if b_.get("size")]
                + [1.0])
    if ratio < 1:                                         # every column one step down together, the hierarchy kept,
        cols_ = [[dict(b_, size=max(FLOOR, round(b_["size"] * ratio * 2) / 2)) for b_ in bl] for bl in cols_]
    used = max(R._need(bl, cw) for bl in cols_) if cols_ else 0.0   # until the longest word of each fits its column
    rule_h = min(avail, used + 0.5)                       # the rules end a little under the longest column
    for j, m in enumerate(ms):
        cx = x + j * (cw + gap)
        on = hl == j
        dd = 0.3 if on else 0.24
        _shape(sl, MSO_SHAPE.DIAMOND, cx, yb + 0.025 - dd / 2, dd, dd, f"ov_RoadMark{i}_{j + 1}",
               fill=TC.TEXT_2 if on else TC.ACCENT_1, line=TC.BACKGROUND_1, weight=1.0)
        if dates[j][0]["text"]:
            R._write(R._box(sl, cx, y, cw, dh, f"ov_RoadDate{i}_{j + 1}", MSO_ANCHOR.BOTTOM), dates[j])
        if icons:
            R.draw_icon(sl, icons[j], cx, itop, STEP_ICON, TC.ACCENT_1, _txt(m.get("label") or m.get("title"))[:60])
        bl = _fit_trim(cols_[j], cw, avail, s, f"milestone {j + 1} of part {i}", ctx, n)
        R._write(R._box(sl, cx, top, cw, avail, f"ov_RoadText{i}_{j + 1}"), bl, ctx, n)
        if j:                                             # a thin rule between the columns
            _vline(sl, cx - gap / 2, itop if icons else top, rule_h + (top - itop if icons else 0), TC.ACCENT_5,
                   0.5, f"ov_RoadRule{i}_{j}")


def _dates_both_sides(ctx, sl, n, ms, hl, x, y, w, h, i, s):
    """A roadmap of dates and names alone: the milestones stand above and below the band in turn, each with a stem to
    its mark. Every name has room for two columns, so it is set large, and the page is used on both sides of the band
    (all under it, seven names filled a fifth of the page)."""
    k = len(ms)
    pitch = w / (k + 1)                                   # each name starts at its mark and runs over the next one
    cw = 2 * pitch - 0.25

    def blocks(m, z):
        return [{"text": _txt(m.get("date")), "size": R.bump(12) + z, "bold": True, "numbers": False,
                 "color": TC.ACCENT_1},
                {"text": _txt(m.get("label") or m.get("title")), "size": R.bump(14) + z, "bold": True, "numbers": False,
                 "space_before": 2, "prov": m.get("prov")}]
    side = h / 2 - 0.1                                     # the stems carry the names to the top and the foot of the page
    z = next((z for z in (8, 6, 4, 2) if max(R._need(blocks(m, z), cw - 0.15) for m in ms) <= side - 0.75), 0)
    th = max(R._need(blocks(m, z), cw - 0.15) for m in ms) + 0.06
    stem = min(1.5, max(0.75, side - th))
    y += max(0.0, side - th - stem)
    yb = y + stem + th                                    # the band
    R._fill(sl, x, yb, w, 0.05, TC.ACCENT_1, f"ov_RoadBand{i}")
    for j, m in enumerate(ms):
        cx, up, on = x + j * pitch, j % 2 == 0, hl == j
        reach = stem + th
        _vline(sl, cx + 0.12, yb - reach if up else yb + 0.05, reach, TC.ACCENT_5, 0.75, f"ov_RoadStem{i}_{j + 1}")
        dd = 0.3 if on else 0.24
        _shape(sl, MSO_SHAPE.DIAMOND, cx + 0.12 - dd / 2, yb + 0.025 - dd / 2, dd, dd, f"ov_RoadMark{i}_{j + 1}",
               fill=TC.TEXT_2 if on else TC.ACCENT_1, line=TC.BACKGROUND_1, weight=1.0)
        bl = _fit_trim(blocks(m, z), cw - 0.15, th, s, f"milestone {j + 1} of part {i}", ctx, n)
        R._write(R._box(sl, cx + 0.22, yb - reach if up else yb + 0.05 + stem, cw - 0.15, th, f"ov_RoadText{i}_{j + 1}",
                        MSO_ANCHOR.TOP if up else MSO_ANCHOR.BOTTOM), bl, ctx, n)


def _axis(v):
    if isinstance(v, dict):
        return _txt(v.get("label")), _txt(v.get("low") or "Low"), _txt(v.get("high") or "High")
    return _txt(v), "Low", "High"


def p_matrix2x2(ctx, sl, n, part, box, look, i, s, card):
    x, y, w, h = box
    qs = [q if isinstance(q, dict) else {"title": str(q)} for q in (part.get("quadrants") or [])[:4]]
    qs += [{"title": ""}] * (4 - len(qs))
    xl, xlo, xhi = _axis(part.get("x_axis") or part.get("x") or "")
    yl, ylo, yhi = _axis(part.get("y_axis") or part.get("y") or "")
    hl = part.get("highlight")
    az = R.bump(10, 0.5)                                 # 0.0.50: measured at the size drawn, plus the box's
    gw = max(R._need_w(t, az, True) for t in (ylo, yhi)) + 0.5 if yl else 0.0   # insets: "High" broke to "Hig h"
    top_h = 0.28 if yl else 0.0
    bot_h = 0.36 if xl else 0.0
    if yl:
        R._write(R._box(sl, x + gw, y, w - gw, top_h - 0.04, f"ov_MxYLabel{i}", MSO_ANCHOR.BOTTOM),
                 [{"text": yl, "size": R.bump(11, 0.5), "bold": True, "numbers": False}])
    g = 0.08
    qx, qy = x + gw, y + top_h
    qw, qh = (w - gw - g) / 2, (h - top_h - bot_h - g) / 2
    surf = _surface(look)
    for j, q in enumerate(qs):
        r_, c_ = divmod(j, 2)
        on = hl == j or q.get("highlight")
        fg = TC.BACKGROUND_1 if on else TC.TEXT_1
        shp = _shape(sl, MSO_SHAPE.RECTANGLE, qx + c_ * (qw + g), qy + r_ * (qh + g), qw, qh, f"ov_Quadrant{i}_{j + 1}",
                     fill=TC.TEXT_2 if on else surf)
        bl = []
        if q.get("title"):
            bl.append({"text": _txt(q["title"]), "size": R.bump(12, 0.5), "bold": True, "numbers": False,
                       "color": TC.BACKGROUND_1 if on else TC.TEXT_2})
        for it in q.get("items") or []:
            bl.append({"text": _txt(it), "size": R.bump(11, 0.5), "bullet": True, "space_before": 3, "color": fg})
        if bl:
            bl = _fit_trim(R._grow(bl, qw - 0.24, qh - 0.16, 1), qw - 0.24, qh - 0.16, s,
                           f"quadrant {j + 1} of part {i}", ctx, n)
            _in_shape(shp, bl, ctx, n, (0.12, 0.08, 0.12, 0.08), MSO_ANCHOR.TOP)
    if yl:                                               # y axis: High at the top, Low at the bottom, an arrow up
        _vline(sl, x + gw - 0.05, qy, 2 * qh + g, TC.TEXT_1, 0.75, f"ov_MxYAxis{i}", arrow=True)
        R._write(R._box(sl, x, qy, gw - 0.24, 0.24, f"ov_MxYHigh{i}"),
                 [{"text": yhi, "size": R.bump(10, 0.5), "bold": True, "numbers": False, "align": PP_ALIGN.RIGHT}])
        R._write(R._box(sl, x, qy + 2 * qh + g - 0.24, gw - 0.24, 0.24, f"ov_MxYLow{i}", MSO_ANCHOR.BOTTOM),
                 [{"text": ylo, "size": R.bump(10, 0.5), "bold": True, "numbers": False, "align": PP_ALIGN.RIGHT}])
    if xl:                                               # x axis: Low left, the label centred, High right, all clear
        by = qy + 2 * qh + g + 0.05                      # of the arrow's head ("High" was printed over it)
        ax = R._rule(sl, qx, by, w - gw, TC.TEXT_1, 0.75, f"ov_MxXAxis{i}")
        _arrow(ax)
        lw = max(R._need_w(t, az, True) for t in (xlo, xhi)) + 0.3
        R._write(R._box(sl, qx, by + 0.09, lw, 0.22, f"ov_MxXLow{i}"),
                 [{"text": xlo, "size": R.bump(10, 0.5), "bold": True, "numbers": False}])
        R._write(R._box(sl, qx + lw, by + 0.09, w - gw - 2 * lw, 0.22, f"ov_MxXLabel{i}"),
                 [{"text": xl, "size": R.bump(11, 0.5), "bold": True, "numbers": False, "align": PP_ALIGN.CENTER}])
        R._write(R._box(sl, x + w - lw, by + 0.09, lw, 0.22, f"ov_MxXHigh{i}"),
                 [{"text": xhi, "size": R.bump(10, 0.5), "bold": True, "numbers": False, "align": PP_ALIGN.RIGHT}])


def _ball(sl, cx, cy, d, score, name, alt=None):
    """Harvey ball: a ring and, for 25/50/75, a native pie wedge filled from 12 o'clock; 100 is a full disc."""
    full = score >= 100
    ring = _shape(sl, MSO_SHAPE.OVAL, cx - d / 2, cy - d / 2, d, d, f"ov_{name}",
                  fill=TC.TEXT_2 if full else TC.BACKGROUND_1, line=TC.TEXT_2, weight=1.0)
    R._alt(ring, alt or f"Harvey ball {score}%")
    if 0 < score < 100:
        pie = _shape(sl, MSO_SHAPE.PIE, cx - d / 2, cy - d / 2, d, d, f"ov_{name}_fill", fill=TC.TEXT_2)
        start = 270.0
        end = (start + 360.0 * score / 100) % 360
        pie.adjustments[0] = start * 60000 / 100000
        pie.adjustments[1] = end * 60000 / 100000


def _num(v):
    try:
        return float(str(v).strip().rstrip("%"))
    except (TypeError, ValueError):
        return None


def _score(v, quarters):
    f = _num(v)
    if f is None:                                       # blank, n/a: an empty ball
        return 0
    f = f * 25 if quarters and not str(v).strip().endswith("%") else f
    return int(max(0, min(100, round(f / 25) * 25)))


def p_harvey(ctx, sl, n, part, box, look, i, s, card):
    x, y, w, h = box
    if card is not None and OPEN_CARDS:                  # no card is seen: the rows end where the column beside them ends
        h += LOOKS[look]["pad"]
    crit = [_txt(c) for c in part.get("criteria") or part.get("columns") or []][:6]
    rows = [r if isinstance(r, dict) else {"label": str(r[0]), "scores": list(r[1:])} for r in part.get("rows") or []]
    m = max(1, len(crit))
    lw = min(2.4, max(1.2, 0.34 * w))
    cw = (w - lw) / m
    words = [wd for c in crit for wd in c.split()]

    def whole(sz, cw_):                                  # every column-head word on one line: "Certa / inty" never
        return all(R._need_w(wd, sz, True) <= cw_ - 0.12 for wd in words)
    top = R.bump(13, 0.5)
    hz = next((z for z in range(int(top), 11, -1) if whole(z, cw)), None)
    while hz is None and lw > 1.2:                       # the labels give room before the heads go under 12 pt
        lw = max(1.2, lw - 0.1)
        cw = (w - lw) / m
        hz = next((z for z in range(int(top), 11, -1) if whole(z, cw)), None)
    hz = hz or next((z for z in range(int(top), 9, -1) if whole(z, cw)), None)
    while hz is None and lw > 0.95:                      # narrow panel: give the criteria room from the label column
        lw = max(0.95, lw - 0.15)
        cw = (w - lw) / m
        hz = next((z for z in range(int(top), 9, -1) if whole(z, cw)), None)
    hz = hz or 10
    head = [[{"text": c, "size": hz, "bold": True, "numbers": False, "align": PP_ALIGN.CENTER}] for c in crit]
    hh = max([R._need(b, cw - 0.08) for b in head] or [0.3]) + 0.04
    if hh > 0.75 and hz > 10:
        head = [[dict(b[0], size=hz - 1)] for b in head]
        hh = min(0.9, max(R._need(b, cw - 0.08) for b in head) + 0.04)
    for c_, b in enumerate(head):
        R._write(R._box(sl, x + lw + c_ * cw + 0.04, y, cw - 0.08, hh, f"ov_HvHead{i}_{c_ + 1}", MSO_ANCHOR.BOTTOM), b)
    R._rule(sl, x, y + hh + 0.04, w, TC.TEXT_1, 0.75, f"HvRule{i}")
    body_y = y + hh + 0.08
    # room for the scale under the matrix is taken before the rows share the rest: rows that filled the box left the
    # reader to guess what a half ball means
    key_h = 0.38 if HS.consulting() and part.get("legend", True) and (y + h - body_y - 0.38) / max(1, len(rows)) >= 0.42 else 0.0
    rh = min(1.3, (y + h - body_y - key_h) / max(1, len(rows)))
    keep = rows
    while keep and rh < 0.3:
        _note(s, f"part {i}: Harvey-ball row left out: {_txt(keep[-1].get('label'))}")
        keep = keep[:-1]
        rh = (y + h - body_y) / max(1, len(keep))
    # 0-4 scale or percent, judged on the numeric scores only ("3" counts as 3; blanks, n/a and "75%" do not decide)
    nums = [f for v in (v for r in keep for v in r.get("scores") or []) if not str(v).strip().endswith("%")
            for f in [_num(v)] if f is not None]
    quarters = bool(nums) and all(0 <= f <= 4 for f in nums) and any(f != 0 for f in nums)
    d = min(0.34, rh * 0.62, cw * 0.6)
    cells = HS.consulting()                              # 0.0.42: every row a light cell under its label and one
    if cells:                                            # under its scores, white gaps between (a consulting matrix)
        rh = min(rh, 1.0)
        d = min(0.32, rh * 0.5, cw * 0.5)
    for r_, r in enumerate(keep):
        ry = body_y + r_ * rh
        cell = None
        if cells:
            cell = _shape(sl, MSO_SHAPE.RECTANGLE, x, ry + 0.03, lw - 0.06, rh - 0.06, f"ov_HvCell{i}_{r_ + 1}",
                          fill=TC.BACKGROUND_2)
            _shape(sl, MSO_SHAPE.RECTANGLE, x + lw, ry + 0.03, w - lw, rh - 0.06, f"ov_HvScores{i}_{r_ + 1}",
                   fill=TC.BACKGROUND_2)
        elif rh > 0.75 and r_ % 2 == 0 and card is None:    # tall rows: alternate light bands keep the eye on the row
            _shape(sl, MSO_SHAPE.RECTANGLE, x, ry, w, rh, f"ov_HvBand{i}_{r_ + 1}", fill=TC.BACKGROUND_2)
        lb = [{"text": _txt(r.get("label")), "size": R.bump(13 if cells else 14), "numbers": False,
               "bold": bool(r.get("highlight")) or cells}]
        ix = 0.12 if cells else 0.0
        lb = _fit_trim(lb, lw - 0.1 - ix, rh - 0.04, s, f"row {r_ + 1} of part {i}", ctx, n)
        if cell is not None:                             # the label is the cell's own text: it moves and edits with it
            tf = cell.text_frame
            tf.word_wrap = True
            tf.margin_left, tf.margin_right = Inches(ix), Inches(0.04)
            tf.margin_top = tf.margin_bottom = Inches(0.02)
            tf.vertical_anchor = MSO_ANCHOR.MIDDLE
            R._write(cell, [dict(b, align=PP_ALIGN.LEFT) for b in lb])
        else:
            R._write(R._box(sl, x, ry, lw - 0.1, rh, f"ov_HvLabel{i}_{r_ + 1}", MSO_ANCHOR.MIDDLE), lb)
        for c_ in range(m):
            sc = (r.get("scores") or [])[c_] if c_ < len(r.get("scores") or []) else 0
            _ball(sl, x + lw + (c_ + 0.5) * cw, ry + rh / 2, d, _score(sc, quarters), f"Hv{i}_{r_ + 1}_{c_ + 1}")
        if r_ < len(keep) - 1 and not cells:
            R._rule(sl, x, ry + rh, w, TC.ACCENT_5, 0.5, f"ov_HvRowRule{i}_{r_ + 1}")
    if cells and len(keep) and part.get("legend", True):  # the scale under the matrix: what a full ball means
        ly = body_y + len(keep) * rh + 0.08
        if ly + 0.3 <= y + h:
            lx = x + w
            for k_, (sc, lab) in enumerate(reversed([(4, "Strong"), (2, "Partial"), (0, "Weak")])):
                tw_ = R._need_w(lab, R.bump(10)) + 0.1
                lx -= tw_
                R._write(R._box(sl, lx, ly, tw_, 0.26, f"ov_HvKey{i}_{k_ + 1}", MSO_ANCHOR.MIDDLE),
                         [{"text": lab, "size": R.bump(10), "numbers": False, "color": TC.TEXT_2}])
                lx -= 0.24
                _ball(sl, lx + 0.1, ly + 0.13, 0.18, _score(sc, True), f"HvKeyBall{i}_{k_ + 1}",
                      f"Key: {lab} ({_score(sc, True)}%)")
                lx -= 0.2


def p_quote(ctx, sl, n, part, box, look, i, s, card):
    x, y, w, h = box
    mark = 44 if w >= 3 else 32                         # a hanging quote mark beside the text
    mw = 0.5 if w >= 3 else 0.38
    R._write(R._box(sl, x, y, mw, R._pitch(mark, 1.0) / 72 + 0.06, f"ov_QuoteMark{i}"),
             [{"text": "“", "size": mark, "bold": True, "heading": True, "numbers": False, "color": TC.ACCENT_1,
               "line_spacing": 1.0}])
    x, w, ty = x + mw, w - mw, y + 0.12
    bl = [{"text": _txt(part.get("text") or part.get("quote")), "size": 18, "italic": True, "numbers": False,
           "heading": True, "prov": part.get("prov")}]
    if part.get("attribution"):
        bl.append({"text": "— " + _txt(part["attribution"]).lstrip("—– -"), "size": R.bump(12), "bold": True,
                   "numbers": False, "space_before": 10, "color": TC.TEXT_2})
    bh = y + h - ty
    bl = _fit_trim(R._grow(bl, w - 0.1, bh, 4), w - 0.1, bh, s, f"the quote of part {i}", ctx, n, 11)
    R._write(R._box(sl, x, ty, w, bh, f"Quote{i}"), bl, ctx, n)


# ------------------------------------------------------------------ the user's own pictures
PICTURE_EXT = (".jpg", ".jpeg", ".png", ".gif", ".webp")
CROP_MAX = 0.4                                            # the most of a picture a crop may take away


def pictures_in(folder) -> list[str]:
    """The names of the pictures in a deck's working folder: what the user attached (never the engine's own files)."""
    try:
        return sorted(f.name for f in Path(folder).iterdir() if f.suffix.lower() in PICTURE_EXT
                      and f.is_file() and not f.name.startswith((".", "_")))
    except OSError:
        return []


def picture_file(part):
    """The picture file of an image part, looked up by its name in the deck's own folders only, or None."""
    name = Path(_txt(part.get("path") or part.get("image") or part.get("file")).replace("\\", "/")).name
    if name.lower().endswith(PICTURE_EXT):
        for d in R.PICTURES["dirs"]:
            if name in pictures_in(d):
                return Path(d) / name
    return None


def use_pictures(folder, run=None) -> None:
    """The deck's pictures are those in its working folder; a follow-up on a built deck brings along the ones that deck was
    built with (run: its folder), so a slide that is written again keeps its photo."""
    for name in pictures_in(run) if run and Path(run) != Path(folder) else []:
        if not (Path(folder) / name).exists():
            shutil.copy2(Path(run) / name, Path(folder) / name)
    R.PICTURES["dirs"] = [str(folder)]


def picture_help() -> str:
    """The writer's note on the attached pictures, or "" when there are none."""
    names = [n for d in R.PICTURES["dirs"] for n in pictures_in(d)]
    return "" if not names else (
        "\n- Pictures the user attached: " + ", ".join(names) + ". Show each one on the slide about it, as a grid part "
        '{"type": "image", "path": the file name, "alt": what it shows in a few words, "caption": optional} beside a text '
        "part. Never write a file name in any other field.\n")


def p_image(ctx, sl, n, part, box, look, i, s, card):
    """A picture the user attached, cropped to fill its region; the region gets lower when more than CROP_MAX of the
    picture would go."""
    from . import chrome as CH
    f = picture_file(part)
    if f is None:
        raise ValueError("the picture is not among the files given")
    x, y, w, h = box
    cap = _txt(part.get("caption"))
    room = h - (0.32 if cap else 0)
    _, iw, ih = CH._upright(f)
    have = iw / max(1, ih)
    h = min(room, w / (have * (1 - CROP_MAX)))             # a wide photo in a tall column
    w = min(w, h * have / (1 - CROP_MAX))                  # a tall photo in a wide region
    CH._picture(sl, str(f), x, y, w, h, f"ov_Photo{i}", _txt(part.get("alt")) or cap or "Picture", back=False)
    if cap:
        R._write(R._box(sl, x, y + h + 0.06, w, 0.26, f"PhotoCaption{i}"),
                 [{"text": cap, "size": R.bump(10, 0.5), "numbers": False, "italic": True}], ctx, n)


# ------------------------------------------------------------------ shift rows and evidence (the BCG panel grammar)
def _side(v):
    v = v if isinstance(v, dict) else {"text": str(v or "")}
    return _txt(v.get("text") or ""), _txt(v.get("value") or "")


def _shift_plan(part, w, up=0):
    rows = [r for r in part.get("rows") or [] if isinstance(r, dict)][:6]
    lw = min(1.7, max(1.0, w * 0.24))
    cw, g = 0.26, 0.08                                    # the arrow stands in the gutter between its two sides
    fw = max(0.8, (w - lw - R.GUT - cw - 2 * g) / 2)

    def fits(d):                                          # no word broken, every value on one line
        sz_, vz_, lz_ = R.bump(12) + d, R.bump(16) + d, R.bump(13) + d
        for r in rows:
            if any(R._need_w(wd, lz_, True) > lw - 0.2 for wd in _txt(r.get("label") or "").split()):
                return False
            for v in (r.get("from"), r.get("to")):
                tx, val = _side(v)
                if val and R._need_w(val, vz_, True) > fw - 0.04:
                    return False
                if any(R._need_w(wd, sz_, False) > fw - 0.04 for wd in tx.split()):
                    return False
        return True

    up = next((d for d in range(up, -5, -1) if fits(d)), -4)
    sz, vz, lz = R.bump(12) + up, R.bump(16) + up, R.bump(13) + up

    heads = [_txt(part.get("from_head") or ""), _txt(part.get("to_head") or "")]

    def side(v, accent, head=""):
        tx, val = _side(v)
        hw = set(re.findall(r"[a-z]+", head.lower()))
        if val and tx and hw and set(re.findall(r"[a-z]+", tx.lower())) <= hw | {"rate", "in", "the", "sites"}:
            tx = ""                                       # (with no figure it stays: a blank cell says less, owner) "Before automation" under the heading "Before
        bl = []                                           # automation" says it twice (blind review): the figure
        if tx:
            bl.append({"text": tx, "size": sz, "numbers": False, "color": TC.TEXT_2})
        if val:
            bl.append({"text": val, "size": vz, "bold": True, "numbers": False, "space_before": 2,
                       "color": TC.ACCENT_1 if accent else TC.TEXT_1})
        return bl

    out = []
    for r in rows:
        lab = [{"text": _txt(r.get("label") or ""), "size": lz, "bold": True, "numbers": False,
                "color": TC.BACKGROUND_1, "align": PP_ALIGN.CENTER}]
        fb, tb = side(r.get("from"), False, heads[0]), side(r.get("to"), True, heads[1])
        need = max(R._need(lab, lw - 0.16) + 0.16, R._need(fb, fw) * 1.08, R._need(tb, fw) * 1.08) + 0.14
        out.append((r, lab, fb, tb, need))
    hh = (R._need([{"text": max(heads, key=len), "size": R.bump(12), "bold": True}], fw) + 0.08) if any(heads) else 0
    return {"rows": out, "up": up, "lw": lw, "cw": cw, "g": g, "fw": fw, "hh": hh, "heads": heads,
            "need": hh + sum(o[4] for o in out) + 0.04 * max(0, len(out) - 1)}


SHIFT_FILL = 0.62      # the share of its height the words of a from-to page may take when they grow into tall rows


def p_shift(ctx, sl, n, part, box, look, i, s, card):
    """From-to rows (BCG): a label tile, how it is done today and what it costs, a chevron, how it is done in the new
    way and what that costs. The shift and its size read in one line per row."""
    x, y, w, h = box
    up0 = int(part.get("_bump") or 0)
    P = _shift_plan(part, w, up0)
    if not P["rows"]:
        return
    for up_ in range(up0 + 6, up0, -1):                   # tall rows take larger words: a 12 pt line in the middle of
        big = _shift_plan(part, w, up_)                   # a 1.2 in row read as a hole with a caption in it (owner)
        if big["up"] == up_ and big["need"] <= SHIFT_FILL * h:
            P = big
            break
    lw, cw, g, fw = P["lw"], P["cw"], P["g"], P["fw"]
    fx = x + lw + R.GUT
    tx = fx + fw + g + cw + g
    if P["hh"]:
        for k_, (hx, ht) in enumerate(((fx, P["heads"][0]), (tx, P["heads"][1]))):
            if ht:
                R._write(R._box(sl, hx, y, fw, P["hh"], f"ov_ShiftHead{i}_{k_ + 1}", MSO_ANCHOR.BOTTOM),
                         [{"text": ht, "size": R.bump(12), "bold": True, "numbers": False, "color": TC.TEXT_2}])
        y, h = y + P["hh"] + 0.04, h - P["hh"] - 0.04
    k = len(P["rows"])
    gap = 0.08
    extra = max(0.0, (h - sum(o[4] for o in P["rows"]) - gap * (k - 1)) / k)
    ry = y
    for j, (r, lab, fb, tb, need) in enumerate(P["rows"], 1):
        rh = need + min(extra, need * 0.8)
        prov = r.get("prov")
        for b in fb + tb:
            b["prov"] = prov
        tile = R._fill(sl, x, ry, lw, rh, TC.TEXT_2, f"ov_ShiftTile{i}_{j}")
        _in_shape(tile, lab, ctx, n, (0.08, 0.04, 0.08, 0.04), MSO_ANCHOR.MIDDLE)
        R._write(R._box(sl, fx, ry, fw, rh, f"ov_ShiftFrom{i}_{j}", MSO_ANCHOR.MIDDLE), fb, ctx, n)
        R.circled_chevron(sl, fx + fw + g + cw / 2, ry + rh / 2, min(0.32, max(0.22, cw - 0.04)),
                          f"ov_ShiftArrow{i}_{j}")                    # a block arrow, not a thin chevron that read as a typed
                                                          # character (user review)
        R._write(R._box(sl, tx, ry, fw, rh, f"ov_ShiftTo{i}_{j}", MSO_ANCHOR.MIDDLE), tb, ctx, n)
        ry += rh
        if j < k:
            R._rule(sl, fx, ry + gap / 2, w - lw - R.GUT, TC.ACCENT_5, 0.5, f"ov_ShiftRule{i}_{j}")
            ry += gap


def _evidence_plan(part, w, up=0):
    items = [it if isinstance(it, dict) else {"text": str(it)} for it in part.get("items") or []][:6]
    nw = min(1.7, max(1.0, w * 0.3))
    tw = w - nw - 0.15
    sz = R.bump(12) + up
    out = []
    for it in items:
        nm = _txt(it.get("name") or "")
        bl = [{"text": _txt(it.get("text") or ""), "size": sz, "numbers": False, "prov": it.get("prov")}]
        nz = R.bump(13) + up
        while nz > 10 and any(R._need_w(wd, nz, True) > nw - 0.55 for wd in nm.split()):
            nz -= 1                                       # a name is never broken mid-word (a mark may sit before it)
        nb = [{"text": nm, "size": nz, "bold": True, "numbers": False}]
        need = max(R._need(bl, tw) * 1.08, R._need(nb, nw - 0.1) * 1.08, 0.42) + 0.14
        out.append((it, nm, nb, bl, need))
    return {"items": out, "nw": nw, "tw": tw, "need": sum(o[4] for o in out) + 0.06 * max(0, len(out) - 1)}


def p_evidence(ctx, sl, n, part, box, look, i, s, card):
    """Proof points from named companies (BCG): the company's logo (or its name) on the left, one line of what it
    achieved on the right, hairlines between."""
    x, y, w, h = box
    P = _evidence_plan(part, w, int(part.get("_bump") or 0))
    if not P["items"]:
        return
    from .logos import for_names
    logos = part.get("logos") if isinstance(part.get("logos"), dict) else for_names([o[1] for o in P["items"] if o[1]])
    k = len(P["items"])
    gap = 0.06
    extra = max(0.0, (h - P["need"]) / k)
    ry = y
    for j, (it, nm, nb, bl, need) in enumerate(P["items"], 1):
        rh = need + min(extra, need * 0.8)
        lg = logos.get(nm)
        drawn = 0.0
        if lg:
            try:
                from pathlib import Path
                if Path(lg).exists():
                    drawn = R.logo_shape(sl, lg, x, ry + rh / 2 - 0.14, 0.28, 4.5, f"ov_Logo{i}_{j}", f"{nm} logo")
            except Exception:                              # noqa: BLE001 - a logo never breaks the slide
                drawn = 0.0
        if nm:                                             # the name is always said; a mark, when known, before it
            off = min(drawn + 0.08, 0.5) if drawn else 0.0
            if drawn and drawn + 0.08 > 0.5:               # a wide wordmark carries the name itself
                off = None
            if off is not None:
                R._write(R._box(sl, x + off, ry, P["nw"] - off, rh, f"ov_EvName{i}_{j}", MSO_ANCHOR.MIDDLE), nb,
                         ctx, n)
        R._write(R._box(sl, x + P["nw"] + 0.15, ry, P["tw"], rh, f"ov_EvText{i}_{j}", MSO_ANCHOR.MIDDLE), bl, ctx, n)
        ry += rh
        if j < k:
            R._rule(sl, x, ry + gap / 2, w, TC.ACCENT_5, 0.5, f"ov_EvRule{i}_{j}")
            ry += gap


def p_ring(ctx, sl, n, part, box, look, i, s, card):
    from . import ringviz
    ringviz.draw(ctx, sl, n, part, box, i)


def p_focus(ctx, sl, n, part, box, look, i, s, card):
    from . import ringviz
    ringviz.draw_focus(ctx, sl, n, part, box, i)


def p_breakdown(ctx, sl, n, part, box, look, i, s, card):
    from . import ringviz
    ringviz.draw_breakdown(ctx, sl, n, part, box, i)


def p_area(ctx, sl, n, part, box, look, i, s, card):
    from . import ringviz
    ringviz.draw_area(ctx, sl, n, part, box, i)


def p_duo(ctx, sl, n, part, box, look, i, s, card):
    from . import ringviz
    ringviz.draw_duo(ctx, sl, n, part, box, i)


DRAW = {"chart": p_chart, "table": p_table, "stats": p_stats, "text": p_text, "callout": p_callout,
        "process": p_process, "timeline": p_timeline, "matrix2x2": p_matrix2x2, "harvey": p_harvey, "quote": p_quote,
        "shift": p_shift, "evidence": p_evidence, "ring": p_ring, "focus": p_focus, "breakdown": p_breakdown,
        "area": p_area, "duo": p_duo, "image": p_image}


_NOT_WORDS = ("type", "heading", "prov", "kind", "highlight", "values", "scores", "unit", "decimals",
              "style", "icon", "section_icon", "look", "layout", "color", "colour", "tone", "shape", "id", "node",
              "align", "mark", "path", "alt")    # settings, never words: a badge list left without items showed "icon" as its text


def _strings(v, out):
    if isinstance(v, str):
        if v.strip():
            out.append(v.strip())
    elif isinstance(v, dict):
        for k, x in v.items():
            if k not in _NOT_WORDS and k != "alternatives" and not str(k).startswith("_"):   # never the build's notes
                _strings(x, out)
    elif isinstance(v, list):
        for x in v:
            _strings(x, out)
    return out


def _library_part(ctx, sl, n, part, box, s) -> bool:
    """A library shape drawn in this part's box (library_pick.pick_part), in the deck's colours, with the part's own
    words. False, with nothing left on the slide, when none fits or the shape spills out of the box or leaves most of
    it empty: the native part is drawn instead."""
    try:
        from . import component as CP
        from . import library_pick as LP
        got = LP.pick_part(part, box, s)
    except Exception as _swx:                              # noqa: BLE001 - the library never breaks a slide
        swallowed(_swx, "forge.parts.library_part")
        return False
    if not got:
        return False
    item, slots, extra = got
    tree = sl.shapes._spTree
    before = len(tree)
    ids0 = {sh.shape_id for sh in sl.shapes}
    ok = False
    try:
        ok = CP.place(sl, item, box, slots, dict(extra or {}), ctx, n)
        new = [sh for sh in sl.shapes if sh.shape_id not in ids0] if ok else []
        if ok and new:
            emu = 914400
            x0 = min(sh.left for sh in new) / emu
            y0 = min(sh.top for sh in new) / emu
            x1 = max(sh.left + sh.width for sh in new) / emu
            y1 = max(sh.top + sh.height for sh in new) / emu
            bx, by, bw, bh = box
            pad = 0.04
            ok = (x0 >= bx - pad * bw and y0 >= by - pad * bh and x1 <= bx + bw * (1 + pad)
                  and y1 <= by + bh * (1 + pad) and (x1 - x0) * (y1 - y0) >= 0.5 * bw * bh
                  and not _dead_block(new, bw * bh) and not _thin_part(new, box, own=bool((extra or {}).get("own"))))
        else:
            ok = False
    except Exception as _swx:                              # noqa: BLE001
        swallowed(_swx, "forge.parts.library_part.place")
        ok = False
    if not ok:
        for el in list(tree)[before:]:
            if el.tag != qn("p:extLst"):
                tree.remove(el)
        return False
    LP.PART_USED.add(item)
    if isinstance(n, int):
        LP.CHOSEN.setdefault(n, item)                      # the layout guard checks this slide like a library slide
    return True


def _thin_part(shapes, box, own=False) -> bool:
    """A library shape that leaves its part of the page worse than the engine's own drawing: words under 11 pt, a third
    of the height or more with nothing in it, or a row of filled shapes with no words on them (four blank arrows over
    four small captions, 0.0.52). A page of the client's own library may keep its blank shapes: that is their design."""
    emu = 914400
    said, filled, low = [], [], 0.0
    for sh in shapes:
        x, y, w, h = (v / emu for v in (sh.left, sh.top, sh.width, sh.height))
        if sh.has_text_frame and sh.text_frame.text.strip():
            sizes = [r.font.size.pt for p in sh.text_frame.paragraphs for r in p.runs if r.font.size and r.text.strip()]
            if sizes and min(sizes) < 11:
                return True
            tall = min(h, R._need([{"text": p.text, "size": max(sizes or [12])} for p in sh.text_frame.paragraphs if p.text.strip()],
                                  max(0.3, w - 0.1)))
            said.append((x, y, w, h))
            low = max(low, y + (h if _solid(sh) else tall))
        elif _solid(sh) or getattr(sh, "shape_type", None) == 13:       # a picture
            low = max(low, y + h)
            if _solid(sh) and w >= 0.8 and h >= 0.35:
                filled.append((x, y, w, h))
    if low < box[1] + 0.67 * box[3]:
        return True
    blank = [f for f in filled if not any(q[0] < f[0] + f[2] and q[0] + q[2] > f[0] and q[1] < f[1] + f[3] and q[1] + q[3] > f[1]
                                          for q in said)]
    return len(blank) >= 2 and not own


def _solid(sh) -> bool:
    try:
        return sh.fill.type == 1                           # MSO_FILL.SOLID
    except Exception:                                      # noqa: BLE001 - connectors, pictures, groups
        return False


def _dead_block(shapes, area) -> bool:
    """A library shape that is a large filled block with no words on or over it (an empty picture slot): drawn, it
    reads as a dark box with nothing in it (0.0.42, the case-example impact column)."""
    def has_text(sh):
        return sh.has_text_frame and sh.text_frame.text.strip()
    texts = [sh for sh in shapes if has_text(sh)]
    for sh in shapes:
        if not _solid(sh) or has_text(sh) or sh.width * sh.height < 0.2 * area * 914400 ** 2:
            continue
        x0, y0, x1, y1 = sh.left, sh.top, sh.left + sh.width, sh.top + sh.height
        if not any(t.left < x1 and t.left + t.width > x0 and t.top < y1 and t.top + t.height > y0 for t in texts):
            return True
    return False


def render_part(ctx, sl, n, part, box, look="editorial", idx=1, s=None):
    """Draw one part inside box (x, y, w, h): the look's card and heading, then the body. A part that cannot be
    drawn is removed whole and its words are shown as plain text, so a slide is never left half-drawn."""
    _register_diagrams()
    look = look if look in LOOKS else DEFAULT_LOOK
    kind = part.get("type")
    before = len(sl.shapes._spTree)
    cards = kind == "process" and not part.get("heading") and steps_as_cards(part, box[2], box[3])
    if cards:
        inner, card = box, None                          # step cards are their own frame: no card round the cards
    else:
        inner, card = _frame(ctx, sl, n, part, box, look, idx, s)
    if kind in ("process", "timeline", "stats") and not cards and _library_part(ctx, sl, n, part, inner, s):
        return
    fn = DRAW.get(kind)
    try:
        if fn is None:
            raise ValueError(f"unknown part type '{kind}'")
        fn(ctx, sl, n, part, inner, look, idx, s, None if (look == "panel" and kind == "timeline") else card)
    except (KeyError, TypeError, IndexError, ValueError, AttributeError, ZeroDivisionError) as e:
        tree = sl.shapes._spTree
        for el in list(tree)[before:]:
            if el.tag != qn("p:extLst"):
                tree.remove(el)
        ctx.carry_rows = None
        if kind == "image":                                # never its file name as words ("valley.jpg" as a heading)
            _note(s, f"part {idx}: a picture could not be shown ({type(e).__name__}: {e})")
            ctx.overflow.append(f"slide {n}: part {idx} (picture) could not be shown ({type(e).__name__}: {e}); left out")
            return
        if kind == "chart":                                # p3 battery (r2 item 2): a chart whose drawing failed came
            c = _chart_of(part)                            # out as "2025 / 2032 / Provider revenue / arrow": its
            st = R.stat_stack(c) if c.get("categories") else {"items": []}   # spec's strings. Its figures as
            ctx.overflow.append(f"slide {n}: part {idx} (chart) could not be drawn ({type(e).__name__}: {e}); "
                                + ("shown as figures" if st["items"] else "left out"))
            _note(s, f"part {idx}: the chart could not be drawn ({type(e).__name__}: {e})")
            if st["items"]:                                # figures, or nothing, never a list of its keys
                inner, card = _frame(ctx, sl, n, dict(part, type="stats"), box, look, idx, s)
                try:
                    DRAW["stats"](ctx, sl, n, {"type": "stats", "items": st["items"]}, inner, look, idx, s, card)
                    return
                except (KeyError, TypeError, IndexError, ValueError, AttributeError, ZeroDivisionError):
                    tree = sl.shapes._spTree
                    for el in list(tree)[before:]:
                        if el.tag != qn("p:extLst"):
                            tree.remove(el)
            return
        ctx.overflow.append(f"slide {n}: part {idx} ({kind}) could not be drawn ({type(e).__name__}: {e}); "
                            "shown as text")
        words = _strings(part, [])
        if part.get("heading") and words and words[0] == part["heading"]:
            words = words[1:]
        inner, card = _frame(ctx, sl, n, dict(part, type="text"), box, look, idx, s)
        p_text(ctx, sl, n, {"bullets": words[:8]}, inner, look, idx, s, card)


# ------------------------------------------------------------------ the archetype
def _layout_for(s, k):
    lay = s.get("layout")
    if lay not in LAYOUTS:
        if lay:
            _note(s, f"layout '{lay}' is not one of {', '.join(LAYOUTS)}; chose one by the number of parts")
        lay = BY_COUNT.get(min(max(k, 1), 4))
    if k < LAYOUTS[lay]:
        new = _fewer(lay, k)
        _note(s, f"layout '{lay}' has {LAYOUTS[lay]} regions for {k} parts; used '{new}' so no region is empty")
        lay = new
    return lay


# Column model of each layout on the 24-column grid: ((first col, last col), [part slots top to bottom]).
COLUMNS = {
    "full": [((0, 23), [0])],
    "halves": [((0, 11), [0]), ((12, 23), [1])],
    "halves_v": [((0, 23), [0, 1])],
    "thirds": [((0, 7), [0]), ((8, 15), [1]), ((16, 23), [2])],
    "quarters": [((0, 11), [0, 2]), ((12, 23), [1, 3])],
    "main_side": [((0, 15), [0]), ((16, 23), [1])],
    "side_main": [((0, 7), [0]), ((8, 23), [1])],
    "main_stack": [((0, 11), [0]), ((12, 23), [1, 2])],
    "stack_main": [((0, 11), [0, 1]), ((12, 23), [2])],
}
TABLE_ROW_AIR = 0.2                                         # the most a table's row opens to end with its neighbour (P20)
TABLE_AIR = 0.08                                            # row air a table is measured with (its natural height)
FLEX = ("chart", "process", "timeline", "matrix2x2", "ring", "focus", "breakdown", "area", "duo", "image")        # exhibits that take the height they are given
MIN_H = {"chart": 2.0, "process": 1.3, "timeline": 1.4, "matrix2x2": 2.6, "ring": 2.6, "focus": 3.0, "breakdown": 2.6, "area": 3.0, "duo": 2.8, "image": 2.4}
MAX_PARTS = 4
MEASURE = {"label_rows": 1, "kpi_tiles": 1, "chevrons": 1, "badge_list": 1, "insights": 1, "benchmark_cards": 1,
           "impact_flow": 1}                                  # panels.py measures these (panels.MEASURE)
BUMPS = (0, 1, 2, 3)                                         # type steps a text part may take to use its column
MAX_BUMP = {"read": 3, "balanced": 5, "present": 6}          # ... at most, by density: a thin balanced slide's text
                                                             # may reach 18 pt (a presented slide's body size)
RHYTHM_MAX = 0.45         # what a thin column has left after its exhibits and type grew goes into the gaps between its
                          # parts, one equal gap each, up to this much (never into a part: a card fits its content)


def _overhead(part, w, look) -> tuple[float, float]:
    """(height the frame takes above and below the body, horizontal padding per side), as _frame draws it."""
    L = LOOKS[look]
    if part.get("type") in FRAMELESS:
        return 0.0, 0.0
    card = L["card"] and part.get("type") not in NOCARD
    head = _plain(part.get("heading") or "").strip()
    if head and part.get("_cite"):                       # the exhibit's source, numbered as in the source line
        head += "^" + ",".join(str(k) for k in part["_cite"])
    used = 0.0
    ww = w                                           # the minimal look's inset is vertical only (_frame)
    style = "rule" if L["heading"] == "tab" and card is None else L["heading"]   # no card: no band over nothing
    if head:
        if style == "tab":
            bl, _ = R._fit([{"text": head, "size": _head_size(L), "bold": True}], ww - 0.24, 0.62, 11)
            used = max(HEAD_ICON_D + 0.11 if part.get("_icon") else 0.0, R._need(bl, ww - 0.24) + HEAD_AIR) if _one_head() \
                else max(L.get("tab_h", 0.36), R._need(bl, ww - 0.24) + 0.1)
        else:
            bl, _ = R._fit([{"text": head, "size": _head_size(L) if _one_head() and style == "rule" else R.bump(14), "bold": True}], ww, 0.62, 12)
            used = R._need(bl, ww) + 0.02 + (0.03 if L["heading"] == "rule" else 0)
        used += L["after"]
    used = max(used, float(part.get("_head_used") or 0))
    pad = L["pad"] if card else 0.0
    return used + (pad if head else 2 * pad) + (L["inset"] or 0), pad


def heading_used(part, w, look) -> float:
    """The height a part's heading takes above its body (heading, rule and the air after it), as _frame draws it."""
    p = {k: v for k, v in part.items() if k != "_head_used"}
    oh, pad = _overhead(p, w, look)
    head = bool(_plain(p.get("heading") or "").strip())
    return oh - (pad if head else 2 * pad) - (LOOKS[look]["inset"] or 0)


def _chart_of(part):
    c = part.get("chart") if isinstance(part.get("chart"), dict) else {k: v for k, v in part.items()
                                                                      if k not in ("type", "heading")}
    return R.part_whole(c) or c                            # 0.0.34: shares of one whole as a doughnut


def measure(part, w, look, bump=0) -> tuple[float, float, float]:
    """(min, natural, max) height of a part drawn w wide, frame included. Text, callouts, tables and quotes have one
    natural height (they never stretch); figures may grow a little; charts, processes, timelines and 2x2s are
    exhibits that take what they are given."""
    _register_diagrams()
    oh, pad = _overhead(part, w, look)
    iw = w - 2 * pad
    t = part.get("type")
    if t == "chart":
        c = _chart_of(part)
        if not part.get("_peer") and concept_form(part.get("chart") if isinstance(part.get("chart"), dict) else part):
            lo, nat, hi = concept_h("")
            return oh + lo, oh + nat, hi
        if not part.get("_peer") and R.share_bars(c):
            return measure({"type": "stats", "heading": part.get("heading"), "items": R.share_bars(c),
                            "style": "progress"}, w, look)
        if c.get("kind") not in ("stats", "bubble") and R.chart_problems(c):
            st = R.stat_stack(c)
            if st["items"]:
                return measure({"type": "stats", "heading": part.get("heading"), "items": st["items"]}, w, look)
        unit = (R._need([{"text": part["unit"], "size": R.bump(11)}], iw) + 0.06) if part.get("unit") else 0
        nat = R.chart_natural_h(c, iw)
        if nat:
            # 0 keeps horizontal bar charts at the height their bars set instead of letting them fill their column
            grow_ok = os.environ.get("MH_BAR_GROW", "1") != "0"
            # 0.0.34: horizontal bars may take up to 2 in more (wider gaps, bars stay slim), so a short bar chart
            # beside a taller part fills its column instead of leaving an empty block under it (P20)
            grow = 2.0 if grow_ok and c.get("kind", "column") in ("bar", "stacked_bar", "pct_stacked_bar") else 0.0
            if grow:                                 # 0.0.41: never more than the frame the bars will be drawn in
                k_ = c.get("kind", "column")         # (R._chart_box caps it): a region taller than its chart left
                grow = max(0.0, R._chart_box(k_, len(c.get("categories") or []), len(c.get("series") or []),   # a
                                             0, 0, iw, nat + grow)[3] - nat)   # 2.2in hole under a 2-bar chart
            return oh + unit + nat, oh + unit + nat, oh + unit + nat + grow
        if c.get("kind") == "marimekko":             # its totals, names and legend sit inside the frame: at the
            return oh + unit + 3.4, oh + unit + 3.8, 99.0   # chart minimum the plot was 0.8 in tall (p3 battery)
        return oh + unit + MIN_H["chart"], oh + unit + 3.2, 99.0
    if t == "timeline" and iw >= 4.0:                     # horizontal: the band at its largest type is its most
        ms = [m if isinstance(m, dict) else {"label": str(m)} for m in part.get("milestones") or part.get("items") or []][:8]
        cw = iw / max(1, len(ms)) - 0.12
        band = lambda z: _tl_band(ms, cw, z)[3] * 1.08 + 0.04   # noqa: E731  the renderer sets labels looser
        top = band(TL_STEPS[0])
        return oh + min(MIN_H[t], top), oh + min(top, band(TL_STEPS[1])), 99.0   # with room, cards under the
                                                                                    # milestones take the height
    if t in MEASURE:                                      # panel parts: their own plan gives the heights
        from . import panels
        lo, nat, hi = panels.MEASURE[t](part, iw, bump)
        return oh + max(lo, MIN_H[t]), oh + max(nat, MIN_H[t]), hi
    if t in FLEX:
        return oh + MIN_H[t], oh + MIN_H[t] + 0.8, 99.0
    if t == "stats" and _visual_stats(part):
        nat = stats_visual_h(part, iw)
        return oh + nat, oh + nat, oh + nat * (PROGRESS_OPEN if _visual_stats(part) == "progress" else 1.4)
    if t == "stats":
        P = stats_plan(_stat_items(part), iw, LOOKS[look]["card"], up=bump)
        ic = 0.0
        its = [it for it in _stat_items(part) if isinstance(it, dict)]
        if P["style"] == "stack" and _stat_icons_on() and \
                (_have_icons(its) or _stat_icons(its[:6])):
            ic = 0.65                                      # 0.0.34: room for each figure's icon (p_stats)
        tot = P["total"] + ic
        low = min(tot, stats_plan(_stat_items(part), iw, False, h=0.0)["total"])   # as p_stats draws
        return oh + low, oh + tot, oh + tot * (STAT_GROW if LOOKS[look]["card"] else 3.0)
    mw = 0.94 if bump else 1.0                           # grown type is measured a little narrower: the renderer's
                                                         # face sets wider than measured, and large text wraps sooner
    if t == "text":
        across = PB.across_plan(part, iw) if HS.consulting() else None
        if across:
            return tuple(oh + v for v in PB.across_range(across))
        need = R._need(_text_blocks(dict(part, _bump=bump)), iw * mw) * 1.08 + 0.06   # LibreOffice sets the house
        return oh + need, oh + need, oh + need                                    # face a little looser than measured
    if t == "callout" and part.get("_bar"):              # the exhibit set's so-what bar (_so_what_bar)
        bl, tw = bar_blocks(part, iw)
        need = max(BAR_BADGE + 0.3, R._need(bl, tw) * 1.08 + 0.3)
        return need, need, need
    if t == "callout":
        across = PB.across_plan(part, iw) if HS.consulting() else None
        if across:
            return tuple(oh + v for v in PB.across_range(across))
        need = R._need(_text_blocks(dict(part, _bump=bump), TC.BACKGROUND_1, R.bump(16), R.bump(13)),
                       (iw - 0.5) * mw) * 1.08 + 0.34
        return oh + need, oh + need, oh + need
    if t == "table":
        tb = dict(part.get("table") if isinstance(part.get("table"), dict) else part)
        tb["columns"] = [R._txt(c) for c in tb.get("columns") or []]
        tb["rows"] = [[R._cell(c) for c in R._row_list(r, tb["columns"])] for r in tb.get("rows") or []]
        if bump:
            tb["size"] = R.T["cell"] + bump
        from .table_check import limits
        tb["rows"] = tb["rows"][:limits()["rows"]]          # p_table draws no more (P40): measured as drawn
        from types import SimpleNamespace
        ctx = SimpleNamespace(carry_rows=None)
        # measured as it sets in a box its own size: in the 20 in box the "short table in a tall box" step-up and
        # row air made 5 shareholder rows 3.5 in tall, and the text beside them was cut (company profile page)
        need = R._table(ctx, None, 0, dict(tb, _fixed_size=True, _pad=TABLE_AIR), 0, 0, iw, 20.0, dry=True) + 0.06
        # 0.0.40 spacing S1: a short table may take a little more row air when its column has room, so a 5-row grid
        # does not end high with a band of white under it (the renderer adds the air between rows, never type)
        rows_ = len(tb["rows"]) + 1
        more = min(SP.ROW_AIR_MAX * rows_, 0.35 * need) if rows_ <= SP.ROW_AIR_ROWS else 0.0
        return oh + need, oh + need, oh + need + more                              # wrapped cells generously
    if t == "harvey":
        k = len(part.get("rows") or [])
        nat = 0.5 + 0.5 * k
        return oh + 0.4 + 0.32 * k, oh + nat, oh + 0.5 + 1.3 * k     # rows spread (banded) to fill the column
    if t == "shift":
        nat = _shift_plan(part, iw, bump)["need"]
        return oh + nat, oh + nat, oh + nat * 1.8
    if t == "evidence":
        nat = _evidence_plan(part, iw, bump)["need"]
        return oh + nat, oh + nat, oh + nat * 1.8
    if t == "quote":
        bl = [{"text": _txt(part.get("text") or part.get("quote")), "size": 18 + bump, "italic": True}]
        if part.get("attribution"):
            bl.append({"text": _txt(part["attribution"]), "size": R.bump(12), "space_before": 10})
        need = R._need(bl, iw - 0.62) * 1.12 + 0.3            # the quote mark's column and its top offset
        return oh + need, oh + need, oh + need * 1.2
    return oh + 1.0, oh + 1.0, 99.0


ALTERNATIVES = {1: ["full"], 2: ["halves", "main_side", "side_main", "halves_v"],
                3: ["main_stack", "stack_main", "thirds", "main_side", "side_main", "halves", "halves_v"],
                4: ["quarters", "main_stack", "stack_main", "main_side", "side_main"]}
TEXTY = ("text", "callout", "quote")      # tables keep their size: a wrapped header is hard to measure dry
GROWS = TEXTY + ("stats",)                 # parts that step up the type scale on a thin slide
KEEP_EMPTY = 0.10                # the asked-for layout stays when it leaves at most this share of the body empty


def _compose_one(parts, lay, look, top, bottom):
    """One layout's composition: (placements, overflow in inches, empty share of the body)."""
    cols = [[span, list(slots)] for span, slots in COLUMNS[lay]]
    nreg = sum(len(sl_) for _, sl_ in cols)
    H = bottom - top
    widths = [R.span24(*sp)[1] for sp, _ in cols]
    for extra in range(nreg, min(len(parts), MAX_PARTS)):   # an extra part goes where it fits best at that width
        room = [H - sum(measure(parts[j], widths[c], look)[1] + GAP for j in cols[c][1] if j < len(parts))
                - measure(parts[extra], widths[c], look)[1] - GAP for c in range(len(cols))]
        cols[max(range(len(cols)), key=lambda c: room[c])][1].append(extra)
    out, over_all, empty = [], 0.0, 0.0
    abreast = len(cols) > 1 and all(len(sl_) == 1 for _sp, sl_ in cols)      # one part a column: only then does a_grid set
    for (sp, slots), w in zip(cols, widths):                                 # a short list as rows down its column (_row)
        x = R.span24(*sp)[0]
        slots = [j for j in slots if j < len(parts)]
        if not slots:
            empty += H * w
            continue
        gaps = GAP * (len(slots) - 1)
        bumps = {j: 0 for j in slots}
        ms = {j: measure(parts[j], w, look) for j in slots}
        # step text and figures up the type scale while the column has room and no exhibit would take it anyway
        # (a callout and the figures at most two steps: a callout is already large, a figure grows 6 pt a step)
        step = lambda j, b: (min(b, 2) if parts[j].get("type") == "callout" else  # noqa: E731
                             min(b, 3) if parts[j].get("type") == "stats" else b)
        beside_table = any(p_.get("type") == "table" for p_ in parts) and not any(
            parts[j].get("type") == "table" for j in slots)    # words beside a table stay near its type size (a
        cap_ = 1 if beside_table else MAX_BUMP.get(R.DENSITY["mode"], BUMPS[-1])   # 16 pt callout by a 9 pt table)
        if not any(parts[j].get("type") in FLEX and ms[j][2] > 50 for j in slots):   # an exhibit that takes any
                                                                                       # height takes the room first
            for b in range(1, cap_ + 1):
                trial = {j: (measure(parts[j], w, look, step(j, b))
                             if parts[j].get("type") in GROWS else ms[j]) for j in slots}
                if sum(m[1] for m in trial.values()) + gaps > H:
                    break
                ms = trial
                bumps = {j: (step(j, b) if parts[j].get("type") in GROWS else 0) for j in slots}
        hs = {j: ms[j][1] if parts[j].get("type") not in FLEX else ms[j][0] for j in slots}
        slack = H - sum(hs.values()) - gaps
        for _ in range(4):                                 # exhibits take the room first, then figures (capped)
            grow_ = [j for j in slots if ms[j][2] > hs[j] + 0.01]
            grow_ = [j for j in grow_ if parts[j].get("type") in FLEX] or grow_
            if slack <= 0.01 or not grow_:
                break
            share = slack / len(grow_)
            for j in grow_:
                add = min(share, ms[j][2] - hs[j])
                hs[j] += add
                slack -= add
        over = sum(hs.values()) + gaps - H
        if over > 0.01:                                    # too tall: exhibits to their minimum, then the tallest part
            for j in slots:                                # (figures one under another stand side by side instead)
                if parts[j].get("type") in FLEX + ("stats",) and over > 0:
                    take = hs[j] - ms[j][0] if parts[j].get("type") == "stats" else min(over, hs[j] - ms[j][0])
                    hs[j] -= take
                    over -= take
            slack = max(slack, -over)                      # a row of figures is lower than was needed: air between
            if over > 0.01:
                over_all += over
                words_ = [j for j in slots if parts[j].get("type") in ("text", "quote", "callout")]
                flex_ = [j for j in slots if parts[j].get("type") in FLEX]
                if not words_ and len(flex_) > 1:          # 0.0.41: exhibits stacked in a column (a 2x2 dashboard)
                    tot = sum(hs[j] for j in flex_)        # share the shortfall; the first one took all of it and
                    for j in flex_:                        # was drawn as a flat strip over a full-height neighbour
                        hs[j] = max(0.6, hs[j] - over * hs[j] / tot)
                else:
                    last = max(words_ or slots, key=lambda j: hs[j])   # words give way first (their extra lines go
                    hs[last] = max(0.6, hs[last] - over)   # to the notes): a table never loses a row of its comparison
        gap = GAP
        if len(slots) > 1 and slack > 0.01:                # what is left: a larger, equal rhythm between the parts
            gap = GAP + min(slack / (len(slots) - 1), RHYTHM_MAX - GAP)
        left = H - (sum(hs.values()) + gap * (len(slots) - 1))
        push, rows_ = 0.0, False
        lists_ = sum(PB.points(p) is not None for p in parts)      # two lists on a page are set the same way
        as_rows = lambda j: HS.consulting() and len(slots) > 1 and len(cols) > 1 and lists_ == 1 and PB.under_rows(  # noqa: E731
            parts[j], w, hs[j], left, _overhead(parts[j], w, look)[0])
        if len(slots) > 1 and left > 0.3 and parts[slots[-1]].get("type") == "callout" and len(cols) > 1:
            for j in slots[:-1]:                           # a column ending in a callout ends level with the column
                top_ = ms[j][2]                            # beside it: the parts above take what they can use,
                if parts[j].get("type") == "stats" and hs[j] < ms[j][1] - 0.05:
                    top_ = hs[j] * 1.1                     # (figures set side by side to save height stay that low)
                add = min(left, max(0.0, top_ - hs[j]))
                hs[j] += add                               # the callout keeps its own height and sits at the foot
                left -= add                                # (stretched, it became a tall navy box around one line)
            # 0.0.40 spacing S2: never further than SP.GAP_MAX under its evidence. Pushed to the foot under a table
            # or a figure that cannot grow, the so-what floated 1.5-2.5 in below what it explains
            rows_ = as_rows(slots[-1])
            push = 0.0 if rows_ or left <= PB.BOX_TAKES else min(left, max(0.0, SP.GAP_MAX - 0.05 - gap))
            if not rows_ and 0.01 < left - push <= 0.6:                 # the last bit is the box's: its foot on the column's foot
                hs[slots[-1]] += left - push
        elif len(slots) > 1 and left > 0.01 and parts[slots[-1]].get("type") == "callout" and len(cols) > 1:
            up_ = min(0.1, gap - GAP) if len(slots) == 2 else 0.0      # too little to move anything: the box takes it, and
            gap -= up_                                     # starts a little higher, near what it explains
            hs[slots[-1]] += left + up_
        if parts[slots[-1]].get("type") == "text":
            rows_ = as_rows(slots[-1])                     # a list ends with the column beside it, as rows
        if rows_:
            hs[slots[-1]] += left
            empty += PB.ROWS_BLANK * left * w
        room = 0.0                                         # a so-what under its evidence: room for the pointer
        if len(slots) > 1 and parts[slots[-1]].get("type") == "callout" and \
                parts[slots[-2]].get("type") in EVIDENCE_PARTS and gap + push < POINTER_GAP:
            prev = slots[-2]                               # between them, with air (Daniel, round 2: one squeezed
            room = min(POINTER_GAP - gap - push, max(0.0, hs[prev] - ms[prev][0]))   # into 0.25 in read as stray)
            hs[prev] -= room
        y = top
        for j in slots:
            if j == slots[-1]:
                y += push + room
            out.append((j, (x, y, w, hs[j]), dict(parts[j], _bump=bumps[j]) if bumps[j] else parts[j]))
            y += hs[j] + gap
        if rows_:
            out[-1] = (*out[-1][:2], dict(out[-1][2], _rows=True))
        left_ = max(0.0, H - (y - gap - top)) * w
        if abreast and HS.consulting():
            left_ *= PB.rows_blank(parts[slots[0]], w, H - _overhead(parts[slots[0]], w, look)[0])
        empty += left_ + sum(PB.blank(p, b[2], b[3], len(cols) == 1) for j, b, p in out if j in slots)
    if len(cols) == 2 and all(len(s_) == 2 for _sp, s_ in cols) and max((j for _sp, s_ in cols for j in s_), default=9) < len(parts):
        nat = lambda e: measure(parts[e[0]], e[1][2], look, int(e[2].get("_bump") or 0))[1 if e[2].get("type") not in FLEX else 0]  # noqa: E731
        grid = PB.level_grid([[next(e for e in out if e[0] == j) for j in s_] for _sp, s_ in cols], H, top, nat, GAP, RHYTHM_MAX - GAP)
        if grid:                                           # two by two: each row of the dashboard on one line
            out = grid
            empty = min(empty, sum(max(0.0, bottom - max(b[1] + b[3] for _j, b, _p in grid)) * w for w in widths))
    # side-by-side single parts share one height: their tops and feet align (a callout or a text column that stops
    # short of the exhibit beside it leaves a block of white; house style: blocks share the top and bottom edge)
    xs = {}
    for o in out:
        xs[o[1][0]] = xs.get(o[1][0], 0) + 1
    singles = [o for o in out if abs(o[1][1] - top) < 1e-6 and xs[o[1][0]] == 1]
    row = [o for o in singles if o[2].get("type") not in FLEX]
    if len(singles) >= 2 and row:
        tallest = max(o[1][3] for o in singles)
        for k_, (j, (x, y, w, h), p) in enumerate(out):
            if (j, (x, y, w, h), p) in row:
                out[k_] = (j, (x, y, w, tallest), p)
    return out, over_all, empty / (H * (R.RIGHT - R.LEFT))


# Exhibits that read across: a Mekko (its columns carry names, totals and a legend), a waterfall of many steps, a
# Gantt, a timeline of five or more milestones. p3 battery: a Mekko in a half or two-thirds column came out with
# slivers and "Nort/h Africa", a half-width roadmap broke words. The composer gives them the full width when the
# slide fits that way, and otherwise the widest column it can.
WIDE_STEPS = 6
WIDE_OVER = 0.6           # inches of words a wider exhibit may push to the notes rather than sit in a third column


def harvey_min_w(p) -> float:
    """The narrowest column a Harvey grid fits in with every column-head word whole at 12 pt, the smallest a page is
    set in: four criteria in a side column broke "Certainty" into "Certa / inty"."""
    crit = [_txt(c) for c in p.get("criteria") or p.get("columns") or []][:6]
    if not crit:
        return 0.0
    longest = max(R._need_w(wd, 12, True) for c in crit for wd in c.split() or [""])
    return 1.2 + len(crit) * (longest + SP.GUTTER)


def _too_narrow(placed) -> bool:
    return any(p.get("type") == "harvey" and b[2] < harvey_min_w(p) - 0.01 for j, b, p in placed)


def wide_part(p) -> bool:
    if not isinstance(p, dict):
        return False
    t = p.get("type")
    if t == "gantt":
        return True
    if t == "timeline":
        return len(p.get("milestones") or p.get("items") or []) >= 5
    if t == "chevrons":                                # four chevrons in a half column broke their words
        return len(p.get("phases") or p.get("steps") or []) >= 4
    if t == "chart":
        c = _chart_of(p)
        kind = str(c.get("kind") or "").lower()
        if kind in ("marimekko", "mekko"):
            return True
        if kind == "waterfall":
            return len(c.get("categories") or []) >= WIDE_STEPS
    return False


def _round_part(p) -> bool:
    """A pie or a doughnut: as wide as it is high, so it stands beside its words. Over them it came out small, in the
    middle of a wide empty band."""
    return isinstance(p, dict) and p.get("type") == "chart" and str(_chart_of(p).get("kind") or "").lower() in ("pie", "doughnut", "donut")


def _beside_bump(p, b, look) -> int:
    """The type step of a few words beside a tall chart: as large as fills under 70% of its height, 0 when they fill it."""
    have = int(p.get("_bump") or 0)
    return next((z for z in (5, 4, 3, 2, 1) if z > have and measure(dict(p, _bump=z), b[2], look)[1] < 0.7 * b[3]), have)


def _compose_wide(parts, wi, look, top, bottom):
    """The wide exhibit across the full width on top; the other parts side by side in one row under it (each at its
    natural height). None when the exhibit would get less than its minimum height."""
    rest = [j for j in range(len(parts)) if j != wi]
    if not rest or len(rest) > 3:
        return None
    lay2 = {1: "full", 2: "halves", 3: "thirds"}[len(rest)]
    widths = [r[2] for r in regions(lay2, top, bottom)]
    row = max(measure(parts[j], w, look)[1] for j, w in zip(rest, widths))
    H = bottom - top
    h = H - row - GAP
    if h < measure(parts[wi], R.RIGHT - R.LEFT, look)[0] - 0.01:
        return None
    sub, over, empty = _compose_one([parts[j] for j in rest], lay2, look, top + h + GAP, bottom)
    x0 = R.LEFT
    placed = [(wi, (x0, top, R.RIGHT - R.LEFT, h), parts[wi])] + [(rest[j], b, p) for j, b, p in sub]
    return placed, over, empty * (bottom - top - h - GAP) / H


def compose(parts, lay, look, top, bottom, s=None) -> list[tuple[int, tuple, dict]]:
    """The slide's parts as one composition: each column of the layout stacks its parts at one gap; text, tables and
    figures take their natural height (stepping up the type scale while the column has room); exhibits take the
    rest; parts beyond the layout's regions are stacked where they fit best, never dropped. When the asked-for
    layout would overflow or leave much of the body empty, the layout that fits the content best is used instead
    (deterministic, scored on overflow and empty area). Returns [(part index, (x, y, w, h), part with its type
    step)]."""
    _register_diagrams()
    if len(parts) > MAX_PARTS:
        _note(s, "parts left out (at most four on a slide): "
              + "; ".join(str(p.get("heading") or p.get("type")) for p in parts[MAX_PARTS:]))
        parts = parts[:MAX_PARTS]
    k = len(parts)
    ci = next((j for j, p in enumerate(parts) if names_only(p) and not p.get("heading")), None)
    if ci is not None and parts[ci].get("highlight") is not None:      # as a list too: no colour the page does not explain
        page = " ".join([_txt((s or {}).get("title"))] + [" ".join(_strings(p, [])) for j, p in enumerate(parts) if j != ci])
        parts = [dict(p, highlight=chain_highlight(p, page)) if j == ci else p for j, p in enumerate(parts)]
    if ci is not None and 1 < k <= 4 and _chain_size(
            [_txt(st.get("title") if isinstance(st, dict) else st) for st in parts[ci]["steps"]][:8],
            (R.RIGHT - R.LEFT - CHAIN_ARROW * (len(parts[ci]["steps"][:8]) - 1)) / len(parts[ci]["steps"][:8])):
        rest = [j for j in range(k) if j != ci]            # the chain across the page, the rest under it as a page
        sub = [parts[j] for j in rest]                     # of its own: the exhibit wide, what it means beside it
        lay2 = "full" if len(sub) == 1 else "main_side" if len(sub) == 2 and any(p.get("type") in FLEX for p in sub[:1]) \
            else "side_main" if len(sub) == 2 and sub[1].get("type") in FLEX else {2: "halves", 3: "thirds"}[len(sub)]
        if len(sub) == 2 and {p.get("type") for p in sub} & set(FLEX) and any(
                p.get("type") == "callout" and not p.get("bullets") and len(_txt(p.get("text") or p.get("lead")).split()) <= 16 for p in sub):
            sub.sort(key=lambda p: p.get("type") == "callout")   # one line of so-what: a band under the exhibit, never
            rest.sort(key=lambda j: parts[j].get("type") == "callout")   # a tall panel round it
            lay2 = "halves_v"
        y0 = top + chain_h(parts[ci]) + SP.GAP_BLOCK
        placed, over, _e = _compose_one(sub, lay2, look, y0, bottom)
        if over <= 0.01:
            return [(ci, (R.LEFT, top, R.RIGHT - R.LEFT, chain_h(parts[ci])), dict(
                parts[ci], _chain=True, _chain_hl=parts[ci].get("highlight")))] + [(rest[j], b, p) for j, b, p in placed]
    best = None
    tbl_w = lambda pl: min([b[2] for j, b, p in pl if p.get("type") == "table"] or [99.0])   # noqa: E731
    tw0 = None
    wi = next((j for j, p in enumerate(parts) if wide_part(p)), None)
    scored: list = []
    full_w = R.RIGHT - R.LEFT
    wide_w = lambda pl: next((b[2] for j, b, p in pl if j == wi), full_w)   # noqa: E731
    if wi is not None and k > 1 and not any(p.get("type") == "table" for p in parts):
        cands = []
        for cand in ("full", "halves_v"):              # stacked across the full width, or the exhibit on top
            if LAYOUTS[cand] <= k:
                cands.append(_compose_one(parts, cand, look, top, bottom))
        got = _compose_wide(parts, wi, look, top, bottom)
        if got:
            cands.append(got)
        fits = [c for c in cands if c[1] <= 0.01]
        if fits:
            placed = min(fits, key=lambda c: c[2])[0]
            if wide_w(_compose_one(parts, lay, look, top, bottom)[0]) < full_w - 0.01:
                _note(s, f"layout '{lay}' changed: the {parts[wi].get('type')} takes the full width")
            return placed
    if any(p.get("type") == "image" or _round_part(p) for p in parts) and lay != "halves_v" and LAYOUTS[lay] <= k:   # a photo beside its words is the point of
        got = _compose_one(parts, lay, look, top, bottom)   # the page: a few words never stack it into a strip
        if got[1] <= 0.01:
            return [(j, b, dict(p, _spread=True, _bump=5, _bands=True)) if p.get("type") == "text"
                    and measure(dict(p, _bump=5), b[2], look)[1] < 0.7 * b[3] else (j, b, p) for j, b, p in got[0]]
            # few words beside a tall pie or photo: larger, and spread down its height
    if k == 2 and lay in ("main_side", "side_main", "halves") and {p.get("type") for p in parts} == {"chart", "text"} and wi is None:
        got = _compose_one(parts, lay, look, top, bottom)  # a chart asked for beside its words stays beside them: moved
        if got[1] <= 0.01:                                 # under it, three short points left two thirds of a band blank
            return [(j, b, dict(p, _spread=True, _bump=_beside_bump(p, b, look), _bands=True)) if p.get("type") == "text"
                    else (j, b, p) for j, b, p in got[0]]
    for cand in [lay] + [c for c in ALTERNATIVES.get(k, []) if c != lay]:
        if LAYOUTS[cand] > k:
            continue
        placed, over, empty = _compose_one(parts, cand, look, top, bottom)
        if _too_narrow(placed):
            over += 1.0                                    # a Harvey grid whose heads would break mid-word
        if tw0 is None:
            tw0 = tbl_w(placed)
        elif tbl_w(placed) < tw0 - 0.01:
            continue                                       # a table is never moved into a narrower column
        if cand == lay and over <= 0.01 and (s or {}).get("_keep_layout"):
            return placed                                  # a diagram beside its argument stays beside it (a flat,
                                                           # full-width diagram above short text read worse)
        if cand == lay and over <= 0.01 and (any(p.get("type") == "table" for p in parts) or empty <= KEEP_EMPTY) \
                and (wi is None or wide_w(placed) >= full_w * 0.66 - 0.01):
            return placed                                  # the asked-for layout fits (and fills): keep it; a table
                                                           # is never moved into a narrower column for fill alone
                                                           # (but a layout that overflows is never kept: its callout
                                                           # was crushed into the footer, real-path build)
        score = 10 * over + empty + (0 if cand == lay else 0.06)
        if wi is not None:                                 # a wide exhibit: the wider its column, the better
            score += 0.6 * (1 - wide_w(placed) / full_w)
            scored.append((score, cand, placed, over))
        if best is None or score < best[0] - 1e-9:
            best = (score, cand, placed)
    roomy = [c for c in scored if wide_w(c[2]) >= 0.45 * full_w and c[3] <= WIDE_OVER]
    if wi is not None and roomy and wide_w(best[2]) < 0.45 * full_w:
        best = min(roomy, key=lambda c: c[0])[:3]          # never a third-width Mekko when a wider one nearly fits
    if best[1] != lay:
        _note(s, f"layout '{lay}' changed to '{best[1]}': the parts fit it better (no overflow, less empty space)")
    return best[2]


WORD_PARTS = ("text", "callout", "quote")


def words_only_to_argument(s: dict) -> dict | None:
    """A grid of nothing but words (text, callout, quote parts) has no visual: it becomes the composed argument
    layout, which marks every block with figures, process steps or an icon by its meaning (compose.py), the
    callout becoming its so-what band. None when the grid has a visual part."""
    parts = [p for p in s.get("parts") or [] if isinstance(p, dict)]
    if not parts or any(p.get("type") not in WORD_PARTS for p in parts) or s.get("_condensed"):
        return None                                      # a presenting-density matrix keeps its bold row panels
    blocks, band = [], []
    for p in parts:
        if p.get("type") == "callout":
            band += [b if isinstance(b, dict) else {"text": str(b)} for b in p.get("bullets") or []]
            if p.get("text") or p.get("lead"):
                band.insert(0, {"text": _txt(p.get("lead") or p.get("text")), "prov": p.get("prov")})
            continue
        lead = p.get("lead") or p.get("heading") or p.get("title") or ""
        head = _txt(p.get("heading") or "").strip()
        if head and p.get("lead") and head.lower() not in _txt(p["lead"]).lower():
            # the heading is part of what the block says: "CEO" over "Sara" kept only "Sara", and the team slide
            # lost every role (p3 battery)
            lead = f"**{head}: {_txt(p['lead']).replace('**', '').strip()}**"
        bullets = [b if isinstance(b, dict) else {"text": str(b)} for b in p.get("bullets") or []]
        if p.get("text"):
            bullets.insert(0, {"text": _txt(p["text"]), "prov": p.get("prov")})
        if lead or bullets:
            blocks.append({"text": f"**{_txt(lead)}**" if lead and not str(lead).startswith("**") else _txt(lead),
                           "bullets": bullets, "prov": p.get("prov")})
    out = {k: v for k, v in s.items() if k not in ("parts", "layout", "look")}
    out.update(archetype="argument_only", blocks=blocks or [{"text": "", "bullets": band}])
    if band and blocks:
        out["callout"] = {"bullets": band}
    return out


def matrix_as_table(p: dict) -> dict:
    """A challenge matrix written as a part of a grid slide (risks x how they hit x what we watch) has no part
    renderer: it fell back to plain text and showed its column heads as bullets (review, Dec 2026). It is a table."""
    if p.get("type") not in ("challenge_matrix", "text_matrix", "matrix") or not p.get("rows"):
        return p
    cols = [str(c) for c in p.get("columns") or []]
    rows = []
    for r in p.get("rows") or []:
        if not isinstance(r, dict):
            continue
        cells = []
        for c in r.get("cells") or []:
            c = c if isinstance(c, dict) else {"lead": str(c)}
            bits = [str(c.get("lead") or "")] + [str(b.get("text") if isinstance(b, dict) else b)
                                                 for b in (c.get("bullets") or [])[:1]]
            cells.append(": ".join(x.replace("**", "").strip() for x in bits if x and x.strip()))
        rows.append([str(r.get("label") or "").replace("**", "").strip()] + cells)
    width = max([len(cols)] + [len(r) for r in rows])
    cols = (cols + [""] * width)[:width] if cols else [""] * width
    rows = [(r + [""] * width)[:width] for r in rows]
    return {"type": "table", "heading": p.get("heading") or "", "table": {"columns": cols, "rows": rows},
            **({"prov": p["prov"]} if p.get("prov") else {})}


ROW_FILL = 0.75        # of the body's height a row of short columns takes


def _figure_rows(ctx, sl, n, s, parts) -> bool:
    """Two to five headed figures as full rows (heading, figure, label): in a 2x2 each stood alone in a quarter page."""
    if not 2 <= len(parts) <= 5 or s.get("footnotes") or not all(
            p.get("type") == "stats" and p.get("heading") and len(_stat_items(p)) == 1 for p in parts):
        return False
    units = []
    for p in parts:
        it = _stat_items(p)[0]
        rest = [{"text": b["text"], "prov": b.get("prov")} for b in _stat_rest(it, 12) if b.get("text")]
        units.append({"head": _txt(p["heading"]), "when": "", "bullets": rest, "prov": it.get("prov"),
                      "figure": {"value": _plain(it.get("value", "")), "label": "", "prov": it.get("prov")}})
    box = (R.LEFT, R.BODY_Y, R.RIGHT - R.LEFT, R.BODY_B - R.BODY_Y)
    plan = step_rows_plan(units, box[2], box[3])
    if not plan:
        return False
    draw_step_rows(ctx, sl, n, units, box, plan, name="Figure", count=False)
    return True


def _foot_words(parts, lay) -> dict | None:
    """The one part of plain words beside a set of charts that already fills the layout, or None."""
    words = [p for p in parts if p.get("type") == "text" and not p.get("heading")]
    rest = [p for p in parts if p.get("type") == "chart"]
    return words[0] if len(words) == 1 and len(rest) >= 2 and len(rest) == len(parts) - 1 == LAYOUTS[lay] else None


def _one_axis(s, parts):
    """Two charts side by side stand on one line: notes under the category names are drawn under both or, when one of
    them cannot carry them, go to the speaker notes."""
    charts = [p["chart"] for p in parts if isinstance(p.get("chart"), dict)]
    said = [c for c in charts if any(c.get("descriptors") or [])]
    if not said or all(c in said and str(c.get("kind")) == "column" for c in charts):
        return parts
    line = "; ".join(dict.fromkeys(f"{cat}: {_txt(d)}" for c in said
                                   for cat, d in zip(c.get("categories") or [], c.get("descriptors") or []) if d))
    if line not in str(s.get("notes") or ""):                 # a page drawn a second time says it once
        R.NT.moved(s, line)
    return [dict(p, chart={k: v for k, v in p["chart"].items() if k != "descriptors"}) if isinstance(p.get("chart"), dict)
            else p for p in parts]


def drop_echoes(s, parts):
    """A chart's callout that says what the slide's own takeaway says ("Evaporation leads" over "Evaporation leads the upward
    flow") goes: the same words twice, one of them in a box floating over the bars (owner)."""
    said = [_txt(p.get("text") or p.get("lead")) for p in parts if p.get("type") == "callout"]
    said.append(_txt((s.get("takeaway") or {}).get("text") if isinstance(s.get("takeaway"), dict) else ""))
    out = []
    for p in parts:
        c = p.get("chart") if p.get("type") == "chart" and isinstance(p.get("chart"), dict) else p
        co = c.get("callout") if p.get("type") == "chart" else None
        text = _txt(co.get("text") if isinstance(co, dict) else co) if co else ""
        if text and any(len(t_) >= len(text) and R.repeats(text, t_, 0.99) for t_ in said if t_):
            c = {k: v for k, v in c.items() if k != "callout"}
            p = dict(p, chart=c) if c is not p and "chart" in p else c
        out.append(p)
    return out


def _chart_beside(parts) -> tuple | None:
    """(the chart and its points, the so-what under both) for a page that stacks a chart of a few bars, its points and a
    one-line takeaway: beside its points the chart has the height of the page. None for any other page."""
    kinds = [p.get("type") for p in parts]
    if sorted(map(str, kinds)) != ["callout", "chart", "text"]:
        return None
    chart, text, call = (parts[kinds.index(k)] for k in ("chart", "text", "callout"))
    c = _chart_of(chart)
    said = _txt(call.get("text") or call.get("lead"))
    if (wide_part(chart) or call.get("bullets") or not said or len(said.split()) > 30 or len(text.get("bullets") or []) < 2
            or str(c.get("kind") or "").lower() not in ("bar", "column", "pie", "doughnut")
            or len(c.get("categories") or []) > 4):
        return None
    return [chart, text], {"text": call.get("text") or call.get("lead"), "prov": call.get("prov")}


def a_grid(ctx, s, sl, n):
    if _pillars_page(ctx, s, sl, n):
        return
    if _insights_page(ctx, s, sl, n):
        return
    arg = words_only_to_argument(s)
    if arg is not None:                                  # never a words-only slide: compose it with a visual per block
        _note(s, "grid had no visual part; composed as an argument with a visual per block")
        s.update(arg)
        return R.a_argument_only(ctx, s, sl, n)
    R._header(ctx, s, sl, n)
    parts = [matrix_as_table(p) for p in s.get("parts") or [] if isinstance(p, dict)]
    if ctx.variant and _figure_rows(ctx, sl, n, s, parts):
        return
    parts = R.cite_parts(s, parts)                      # each exhibit's source: a numbered mark on its heading
    from . import ringviz
    ring = ringviz.as_composed(parts)                   # 0.0.34: one composition that fills the body
    if ring is not parts:
        parts = ring
        s["layout"] = "full"
    _share_scale(parts)
    parts = drop_echoes(s, parts)
    look = s.get("look") or DEFAULT_LOOK
    if look not in LOOKS:
        _note(s, f"look '{look}' is not one of {', '.join(LOOKS)}; used {DEFAULT_LOOK}")
        look = DEFAULT_LOOK
    lay = _layout_for(s, len(parts))
    foot = _foot_words(parts, lay)
    if foot is not None:                                 # words about a set of charts run under the whole set: stacked
        parts = [p for p in parts if p is not foot]      # in one column they squashed the chart above them
        parts = _one_axis(s, parts)
    if len(parts) > LAYOUTS[lay]:
        _note(s, f"layout '{lay}' has {LAYOUTS[lay]} regions for {len(parts)} parts; the extra parts were stacked")
    notes = s.get("footnotes") or []
    notes_h = R._notes_h(notes) if notes else 0
    bottom = R.FOOT_RULE_Y - 0.08 - notes_h if notes else R.BODY_B
    if notes:
        ctx.notes_top = R.FOOT_RULE_Y - 0.03 - notes_h
    peers = [p for p in parts if p.get("type") == "chart"]
    if len(peers) >= 2:                                  # 0.0.41: an exhibit set (two charts, a 2x2 dashboard)
        parts = [dict(p, _peer=True) if p.get("type") == "chart" else p for p in parts]
    beside = None if foot is not None or s.get("_so_what") or lay != "full" else _chart_beside(parts)
    if beside:                                           # three bars over a list over a box: bars of a third of an inch in
        parts, lay = beside[0], "main_side"                               # an empty band (live deck, 23 Dec 2026)
    bar = beside[1] if beside else s.get("_so_what")     # set for an exhibit set or a lone process (render)
    bar_h = 0.0
    if bar:                                              # one so-what across the page under the exhibits
        bp = {"type": "callout", "text": bar["text"], **({"prov": bar["prov"]} if bar.get("prov") else {}),
              "_bar": True}
        bar_h = measure(bp, R.RIGHT - R.LEFT, look)[1]
        bottom -= bar_h + SP.GAP_BLOCK
    if HS.consulting() and lay == "thirds" and case_columns(parts):
        s["_keep_layout"] = True                         # a case example keeps its three columns, short or not
    foot_h = 0.0
    if foot is not None:
        said = R._grow(_text_blocks(foot), R.RIGHT - R.LEFT, 0.55, 2)
        foot_h = R._need(said, R.RIGHT - R.LEFT) + 0.04
        bottom -= foot_h + SP.GAP_BLOCK
    impacts = impact_items(s)
    if impacts:                                          # 0.0.42: the typical impacts, a strip across the foot
        bottom -= IMPACT_H + SP.GAP_BLOCK
    level = lambda pl: PB.one_figure_size(_level_feet(_share_lines(_apart(_align_heads(pl, look)), look), look, bottom), look)  # noqa: E731
    placed = level(compose(parts, lay, look, R.BODY_Y, bottom, s))
    if _chart_left(placed) and (ctx.last_side == n - 1 or s.get("_form") == "mirror"):
        alt = _mirrored(parts, lay)                       # the slide before (or after) has its chart on the left with
        if alt:                                           # a column beside it: this one puts its chart on the right
            placed2 = level(compose(alt[1], alt[0], look, R.BODY_Y, bottom, s))
            if not _chart_left(placed2):
                parts, placed = alt[1], placed2
    if _chart_left(placed):
        ctx.last_side = n
    tint = conclusion_index(placed) if HS.consulting() else None
    if len({round(b[1], 2) for _j, b, _p in placed}) == 1 and len(placed) >= 2:
        placed = [(j, b, dict(p, _row=True, **({"_set": True} if len(placed) > 2 else {}))) for j, b, p in placed]   # side by side in one row
        tall, body = max(b[3] for _j, b, _p in placed), bottom - R.BODY_Y
        if tall < 0.5 * body and not any(p.get("type") in FLEX + ("table",) for _j, _b, p in placed):   # a few words
            placed = [(j, (b[0], b[1], b[2], ROW_FILL * body), dict(p, _spread=True, _bump=4) if p.get("type") == "text"
                       else p) for j, b, p in placed]    # each:
        # the columns take most of the body, their points spread over it, instead of ending in its upper third
    if HS.consulting():
        placed = head_icons(placed)                      # 0.0.42: columns of an argument marked by meaning
    if LOOKS[look]["card"] and any(p.get("type") in ("process", "text") for _j, _b, p in placed):
        placed = [(j, b, dict(p, _row_foot=LOOKS[look]["pad"]) if p.get("_row") and p.get("type") == "callout" else p)
                  for j, b, p in placed]                 # a panel that is no card keeps the cards' foot: rows on one line
    drawn = len(sl.shapes)
    for j, box, p in placed:
        if j == tint and p.get("type") == "callout":     # the takeaway is the panel: no box inside a box
            p = dict(p, _tinted=True)
        elif j == tint:                                  # 0.0.42: the closing panel of an argument, tinted
            box = _tint(sl, box, j + 1)
        if len(placed) == 1:                             # the page's only part: few words may read larger
            p = dict(p, _alone=True)
            if p.get("type") == "stats" and not bar and not impacts and len(_stat_items(p)) == 1:
                box = (box[0], box[1], box[2], bottom - box[1])
        render_part(ctx, sl, n, p, box, look, j + 1, s)
    PB.first_lines(sl, drawn)
    ends = [b[1] + b[3] for _, b, _p in placed]
    y = (max(ends) if ends else R.BODY_Y) + SP.GAP_BLOCK
    if foot is not None:
        R._write(R._box(sl, R.LEFT, y, R.RIGHT - R.LEFT, foot_h, f"Text{len(placed) + (2 if bar else 1)}"), said, ctx, n)
        y += foot_h + SP.GAP_BLOCK
    if bar:
        render_part(ctx, sl, n, bp, (R.LEFT, y, R.RIGHT - R.LEFT, bar_h), look, len(placed) + 1, s)
        y += bar_h + SP.GAP_BLOCK
    if impacts:
        draw_impacts(ctx, sl, n, s, impacts, (R.LEFT, y, R.RIGHT - R.LEFT, IMPACT_H))
    _flow_pointer(sl, placed)


# ------------------------------------------------------------------ consulting compositions (0.0.42)
TINT_PAD = 0.18        # the words inside a tinted panel sit this far in from its edges (P7 allows 0.3 in a card)
IMPACT_H = 0.78        # the typical-impacts strip under the exhibits
HEAD_ICON_D = 0.3      # the badge beside a column heading
HEAD_ICON_PARTS = ("text", "stats", "process", "callout", "list", "steps", "bullets")
# Column headings consulting exhibits use, and the picture each one means. Checked before the general lexicon, which
# gave "Actions taken" a play button and "Impact" nothing at all.
HEAD_ICONS = ((r"^(context|background)\b", "book-open"),
              (r"^(situation|starting point|where we (are|stand)|today|current state)\b", "map-pin"),
              (r"^(challenges?|problems?|issues?|pain points?|complication)\b", "triangle-alert"),
              (r"^(actions?( taken)?|what we did|initiatives?|levers?|plan)\b", "list-checks"),
              (r"^(approach|method|how)\b", "route"),
              (r"^(solutions?|answer|recommendations?|ideas?|insights?|lessons?)\b", "lightbulb"),
              (r"^(impacts?|results?|outcomes?|value|returns?)\b", "trending-up"),
              (r"^(benefits?|wins?|gains?)\b", "badge-check"),
              (r"^(goals?|objectives?|targets?|aims?|ambition)\b", "target"),
              (r"^(next steps?|the ask|decisions?( needed)?)\b", "flag"),
              (r"^(risks?|watch[- ]?outs?)\b", "triangle-alert"))


def heading_icon(head: str, taken=()) -> str | None:
    """The badge for a short column heading ("Context", "Actions taken", "Impact"), or None: a heading longer than
    four words is a sentence, not a label, and gets no picture."""
    import re as _re
    t = _plain(head or "").strip().lower().rstrip(":")
    if not t or len(t.split()) > 4 or _re.search(r"\d", t):
        return None
    for pat, ic in HEAD_ICONS:
        if _re.search(pat, t) and ic not in taken:
            return ic
    ic = R.icon_concept(t)
    return ic if ic and ic not in taken and ":" not in ic else None


def head_icons(placed):
    """0.0.42: two to four columns side by side, each headed by a short label with a meaning, carry one badge each
    beside their headings (the way a consulting exhibit marks Context, Actions taken, Impact). All columns or none:
    one column with a picture and one without read as a mistake."""
    if not AI.wanted() or not 2 <= len(placed) <= 4 or not all(p.get("_row") for _j, _b, p in placed):
        return placed
    if any(p.get("type") not in HEAD_ICON_PARTS or p.get("icons") is False for _j, _b, p in placed):
        return placed
    out = []
    for _j, _b, p in placed:
        ic = heading_icon(p.get("heading"), out)
        if not ic:
            return placed
        out.append(ic)
    return [(j, b, dict(p, _icon=ic)) for (j, b, p), ic in zip(placed, out)]


def _head_badge(sl, part, x, y, h, i) -> float:
    """Draw the heading's badge at the left of its line, centred on a line `h` tall; the inset the words start at."""
    ic = part.get("_icon")
    if not ic or not HS.consulting():
        return 0.0
    d = HEAD_ICON_D
    shp = R.draw_icon(sl, ic, x, y + max(0.0, (h - d) / 2), d, TC.ACCENT_1, _plain(part.get("heading") or ""),
                      f"ov_HeadIcon{i}")
    return d + 0.1 if shp is not None else 0.0


def conclusion_index(placed) -> int | None:
    """The part drawn as the argument's conclusion on a tint: one marked "conclusion": true, else the last of three or
    four parts side by side when it carries the figures (stats) or the takeaway (callout) and the others are words:
    the impact column of a case example (context, actions taken, impact)."""
    if not placed:
        return None
    full = R.RIGHT - R.LEFT - 0.05
    marked = [j for j, b, p in placed if p.get("conclusion") and b[2] < full]   # across the page: the banner
    if marked:
        return marked[-1]
    if len(placed) < 3:
        return None
    ys = {round(b[1], 2) for _j, b, _p in placed}
    if len(ys) != 1:                                     # one row only
        return None
    row = sorted(placed, key=lambda e: e[1][0])
    last = row[-1][2]
    if last.get("type") not in ("stats", "callout") or last.get("_bar"):
        return None
    if not all(p.get("type") in ("text", "process") for _j, _b, p in row[:-1]):
        return None
    return row[-1][0]


def case_columns(parts) -> bool:
    """Context, actions, impact: two or more columns of words followed by the figures (or the takeaway) they led to."""
    return (len(parts) == 3 and parts[-1].get("type") in ("stats", "callout")
            and all(p.get("type") in ("text", "process") for p in parts[:-1]))


def _tint(sl, box, i):
    """A light panel behind a part, on the grid (its edges are the part's), the part's content inset inside it."""
    x, y, w, h = box
    R._fill(sl, x, y - 0.1, w, h + 0.2, TC.BACKGROUND_2, f"ov_Tint{i}")
    return (x + TINT_PAD, y, w - 2 * TINT_PAD, h)


def impact_items(s) -> list[dict] | None:
    """The slide's typical impacts: 2 to 4 {figure, text}, or None."""
    raw = s.get("impacts") if isinstance(s, dict) else None
    if not isinstance(raw, list):
        return None
    out = []
    for it in raw:
        if isinstance(it, dict) and str(it.get("figure") or "").strip() and str(it.get("text") or "").strip():
            out.append({"figure": _txt(it["figure"]).strip(), "text": _txt(it["text"]).strip(), "prov": it.get("prov")})
    return out[:4] if len(out) >= 2 else None


def draw_impacts(ctx, sl, n, s, items, box):
    """The typical impacts: a light strip the width of the page, a label at its left ("Typical impacts", or the
    slide's impacts_label), then each impact as a figure in the accent colour with its words beside it."""
    x, y, w, h = box
    R._fill(sl, x, y, w, h, TC.BACKGROUND_2, "ov_ImpactStrip")
    label = _txt(s.get("impacts_label") or "Typical impacts").strip()
    lw = 1.25
    R._write(R._box(sl, x + TINT_PAD, y, 0.85, h, "ov_ImpactLabel", MSO_ANCHOR.MIDDLE),
             [{"text": label, "size": R.bump(11), "bold": True, "numbers": False, "color": TC.TEXT_2}])
    k = len(items)
    cx0, cw = x + lw, (w - lw - TINT_PAD) / k
    fz = R.bump(20)
    fw = max(R._need_w(it["figure"], fz, bold=True) for it in items) + 0.12
    while fw > cw * 0.45 and fz > 14:
        fz -= 2
        fw = max(R._need_w(it["figure"], fz, bold=True) for it in items) + 0.12
    for j, it in enumerate(items):
        cx = cx0 + j * cw
        R._write(R._box(sl, cx, y, fw, h, f"ov_role_numeral_ImpactFigure{j + 1}", MSO_ANCHOR.MIDDLE),
                 [{"text": it["figure"], "size": fz, "bold": True, "numbers": False, "color": TC.ACCENT_1,
                   "prov": it.get("prov")}], ctx, n)
        tw = cw - fw - 0.2
        bl = _fit_trim([{"text": it["text"], "size": R.bump(11), "numbers": False, "prov": it.get("prov")}],
                       tw, h - 0.1, s, f"impact {j + 1}", ctx, n)
        R._write(R._box(sl, cx + fw + 0.05, y, tw, h, f"ov_ImpactText{j + 1}", MSO_ANCHOR.MIDDLE), bl, ctx, n)


def insight_items(s) -> list[dict] | None:
    """The slide's "insights": 2 to 4 {lead, text} (or plain sentences), else None."""
    raw = s.get("insights")
    if not isinstance(raw, list):
        return None
    out = []
    for it in raw:
        if isinstance(it, str) and it.strip():
            it = {"lead": it}
        if isinstance(it, dict) and _txt(it.get("lead") or it.get("text") or "").strip():
            out.append({"lead": _txt(it.get("lead") or ""), "text": _txt(it.get("text") or ""), "prov": it.get("prov"),
                        **({"icon": it["icon"]} if isinstance(it.get("icon"), str) and it["icon"].strip() else {})})
    return out if 2 <= len(out) <= 4 else None


def _insights_page(ctx, s, sl, n) -> bool:
    """One to four charts with the slide's insights (0.0.41, owner review): the charts condensed on the left, one in a
    little over half the width, two or three stacked in a column a little over a third of the page wide, four as a 2x2
    in the left half, and on the right
    a panel that explains them: the key figures (the slide's "metrics"), the takeaway as its headline and the numbered
    insights, each a bold lead and the number behind it. Charts drawn across the whole page left the insight to one
    line under them."""
    if s.get("_condensed") or os.environ.get("MH_INSIGHT_PANEL") == "0" or impact_items(s):
        return False
    items = insight_items(s)
    parts = [p for p in s.get("parts") or [] if isinstance(p, dict)]
    stats = [p for p in parts if p.get("type") == "stats"]
    if len(stats) == 1 and not s.get("metrics") and 1 <= len(stats[0].get("items") or []) <= 3:
        s = dict(s, metrics=[{"value": it.get("value"), "label": it.get("label"), "prov": it.get("prov")}
                             for it in stats[0]["items"] if isinstance(it, dict)])   # a stats column beside a chart
        parts = [p for p in parts if p is not stats[0]]                            # becomes the panel's figures
    calls = [p for p in parts if p.get("type") == "callout"]
    if len(calls) == 1 and _txt(calls[0].get("text") or calls[0].get("lead") or ""):
        s = dict(s, _so_what=calls[0])                     # the takeaway as a callout part: the panel's headline
        parts = [p for p in parts if p is not calls[0]]
    if not items or not 1 <= len(parts) <= 4 or any(p.get("type") != "chart" for p in parts):
        return False
    R._header(ctx, s, sl, n)
    parts = R.cite_parts(s, parts)
    if len(parts) > 1:
        _share_scale(parts)
        parts = [dict(p, _peer=True) for p in parts]
    look = s.get("look") if s.get("look") in LOOKS else DEFAULT_LOOK
    notes = s.get("footnotes") or []
    bottom = R.BODY_B
    if notes:
        notes_h = R._notes_h(notes)
        bottom = R.FOOT_RULE_Y - 0.08 - notes_h
        ctx.notes_top = R.FOOT_RULE_Y - 0.03 - notes_h
    top = R.BODY_Y
    take = s.get("_so_what") or (s.get("takeaway") if isinstance(s.get("takeaway"), dict) else None)
    head = _txt(take.get("text") or take.get("lead") or "") if isinstance(take, dict) else _txt(take or "")
    used = getattr(ctx, "insight_forms", None)
    if used is None:                                   # a context made outside render.Ctx
        used = ctx.insight_forms = []
    order = insight_forms(s, used)
    for form in order:                                 # the panel is tried first only when its words fit at full
        if form == "band" and _band_page(ctx, sl, n, s, parts, items, head, look, top, bottom):   # size; it is
            break                                      # the last resort whatever they need
        if form == "notes" and _notes_page(ctx, sl, n, s, parts, items, head, look, top, bottom):
            break
        if form == "panel" and _panel_page(ctx, sl, n, s, parts, items, head, look, top, bottom,
                                           mirror=used.count("panel") % 2 == 1, strict=len(order) > 1):
            break
    else:
        form = "panel"
        _panel_page(ctx, sl, n, s, parts, items, head, look, top, bottom, mirror=used.count("panel") % 2 == 1)
    used.append(form)
    return True


INSIGHT_FORMS = ("panel", "band", "notes")


def insight_forms(s, used) -> list[str]:
    """The order in which to try the compositions for a page of charts with insights (0.0.43, owner review: "too much
    overfit, the slides look the same"). Every such page was the same template (charts left, a tinted panel of figures
    and icon insights right); the reference decks vary it page to page. The deck's first such page takes the panel;
    the next ones take the composition used least so far, never the one the previous such page took: the band (a
    strip of key figures, the charts across the page, the takeaways in columns under them) and the notes (an open
    commentary column of figures and ruled insights, the charts on its right). The writer's "insight_layout" picks one;
    MH_INSIGHT_VARY=0 keeps the panel on every page."""
    want = str(s.get("insight_layout") or os.environ.get("MH_INSIGHT_FORM") or "").strip().lower()
    if want in INSIGHT_FORMS:
        return [want] + [f for f in INSIGHT_FORMS if f != want]
    if os.environ.get("MH_INSIGHT_VARY") == "0":
        return ["panel"]
    last = used[-1] if used else None
    order = sorted((f for f in INSIGHT_FORMS if f != last), key=lambda f: (used.count(f), INSIGHT_FORMS.index(f)))
    return order + ([last] if last else [])


def _panel_page(ctx, sl, n, s, parts, items, head, look, top, bottom, mirror=False, strict=False) -> bool:
    """The charts condensed on one side, the insight panel on the other. A second panel page in the deck swaps the
    sides, so the two never read as one slide repeated."""
    k = len(parts)
    a = 12 if k in (3, 4) else 14 if k == 1 else 10   # the panel's first column (charts left)
    if mirror:                                         # charts right: the panel takes the columns the charts left
        pa, pb = (0, 11) if k in (3, 4) else (0, 9) if k == 1 else (0, 13)
        cols = (((12, 17), (18, 23)) if k == 4 else ((12, 23),) if k == 3 else ((11, 23),) if k == 1
                else ((15, 23),))
    else:
        pa, pb = a, 23
        cols = ((0, 5), (6, 11)) if k == 4 else ((0, 11),) if k == 3 else ((0, 13),) if k == 1 else ((0, 9),)
    px, pw = R.span24(pa, pb)
    tight = False
    if not strict and k <= 2:                          # the last resort: the words keep 12 pt. A wider panel first, then
        dry = lambda box_, t_: _insight_panel(ctx, sl, n, s, items, head, box_, pa, dry=True, tight=t_)  # noqa: E731
        for more, t_ in ((0, False), (0, True), (1, True), (2, True), (3, True)):   # leads that run into their text
            pa_, pb_ = (pa, pb + more) if mirror else (pa - more, pb)
            bx, bw = R.span24(pa_, pb_)
            if dry((bx, top, bw, bottom - top), t_) or (more == 3 and t_):
                pa, pb, px, pw, tight = pa_, pb_, bx, bw, t_
                cols = ((pb + 2, 23),) if mirror else ((0, pa - 1),)
                break
    if strict and not _insight_panel(ctx, sl, n, s, items, head, (px, top, pw, bottom - top), pa, dry=True):
        return False                                   # the words would shrink: another composition takes the page
    rows = 2 if k in (3, 4) else k                     # three charts: two side by side over one (three stacked
    rh = (bottom - top - GAP * (rows - 1)) / rows      # left each 1.5in, too short to plot: 0.0.43 review)
    placed = []
    for j, p in enumerate(parts):
        if k == 3:
            r = 0 if j < 2 else 1
            cx, cw = grid_split(*cols[0], 2)[j] if j < 2 else R.span24(*cols[0])
        else:
            r, c = (j // 2, j % 2) if k == 4 else (j, 0)
            cx, cw = R.span24(*cols[c])
        placed.append((j, (cx, top + r * (rh + GAP), cw, rh), p))
    placed = _align_heads(placed, look)
    for j, box, p in placed:
        render_part(ctx, sl, n, p, box, look, j + 1, s)
    _insight_panel(ctx, sl, n, s, items, head, (px, top, pw, bottom - top), pa, tight=tight)
    return True


def grid_split(a: int, b: int, k: int) -> list[tuple[float, float]]:
    """(x, width) of k regions sharing 24-grid columns a..b, every edge on the grid (P7)."""
    cuts = [a + round((b - a + 1) * j / k) for j in range(k + 1)]
    return [R.span24(cuts[j], cuts[j + 1] - 1) for j in range(k)]


def _metrics(s, most=3) -> list[dict]:
    return [m for m in s.get("metrics") or [] if isinstance(m, dict) and str(m.get("value") or "").strip()][:most]


def _vrule(sl, x, y, h, color=TC.ACCENT_5, weight=0.75, name="ov_VRule"):
    c = sl.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x), Inches(y), Inches(x), Inches(y + h))
    c.name = name
    R._strip_style(c)
    c.line.color.theme_color = color
    c.line.width = Pt(weight)
    return c


def _figure_strip(ctx, sl, n, mets, box, dry=False) -> float:
    """The key figures in one open row across the page: each figure large in the accent with its label beside it,
    hairlines between the cells and under the row. Returns the height used."""
    x, y, w, _h = box
    cells = grid_split(0, 23, len(mets))
    cw = min(c[1] for c in cells)

    def fw_(m, z):                                     # the figure's own width, with room for the font's
        return R._need_w(str(m["value"]), z, bold=True) * 1.12 + 0.12   # wider glyphs than the estimate
    fz = next((z for z in (R.bump(28), R.bump(26), R.bump(24), R.bump(22), R.bump(20))
               if max(fw_(m, z) for m in mets) <= 0.45 * cw), R.bump(18))

    def lab(m):
        return [{"text": _txt(m.get("label") or ""), "size": R.bump(12), "color": TC.TEXT_2, "numbers": False}]
    fh = fz / 72 * 1.3 + 0.08
    rh = max([fh] + [R._need(lab(m), cw - fw_(m, fz) - 0.1) + 0.06 for m in mets])
    if dry:
        return rh + 0.16
    for j, m in enumerate(mets):
        (cx, cw), fw = cells[j], fw_(m, fz)
        R._write(R._box(sl, cx, y, fw, rh, f"ov_role_numeral_StripFigure{j + 1}", MSO_ANCHOR.MIDDLE),
                 [{"text": str(m["value"]), "size": fz, "bold": True, "numbers": False, "color": TC.ACCENT_1,
                   "prov": m.get("prov")}], ctx, n)
        R._write(R._box(sl, cx + fw + 0.04, y, cw - fw - 0.1, rh, f"ov_StripLabel{j + 1}", MSO_ANCHOR.MIDDLE),
                 lab(m), ctx, n)
        if j:
            _vrule(sl, cx - R.GUT / 2, y + 0.04, rh - 0.08, name=f"ov_StripDivider{j}")
    R._rule(sl, x, y + rh + 0.08, w, TC.ACCENT_5, 0.75, "ov_StripRule")
    return rh + 0.16


def _band_page(ctx, sl, n, s, parts, items, head, look, top, bottom) -> bool:
    """The band: the key figures in an open strip at the top, the charts side by side across the page, and under an
    accent rule the takeaway and the numbered insights in columns. No panel, no icons. False, with nothing drawn,
    when the words leave the charts too little height."""
    x, w = R.LEFT, R.RIGHT - R.LEFT
    mets = _metrics(s)
    strip = _figure_strip(ctx, sl, n, mets, (x, top, w, 0), dry=True) if mets else 0.0
    cols = grid_split(0, 23, len(items) + (1 if head else 0))
    cw = min(c[1] for c in cols)

    def head_bl(z):
        return [{"text": head, "size": R.bump(14) + z, "bold": True, "color": TC.TEXT_1, "numbers": False}]

    def item_bl(j, it, z):
        bl = [{"text": f"{j + 1:02d}", "size": R.bump(12) + z, "bold": True, "numbers": False, "color": TC.ACCENT_1}]
        if it["lead"]:
            bl.append({"text": it["lead"], "size": R.bump(13) + z, "bold": True, "color": TC.TEXT_1,
                       "space_before": 3, "prov": it.get("prov")})
        if it["text"]:
            bl.append({"text": it["text"], "size": R.bump(12) + z, "color": TC.TEXT_1, "space_before": 3,
                       "prov": it.get("prov")})
        return bl

    def row_h(z):
        safe = 0.95 * cw                                   # a line that only just fits breaks in the program that shows it
        hs = [R._need(item_bl(j, it, z), safe) for j, it in enumerate(items)]
        if head:
            hs.append(R._need(head_bl(z), safe))
        return max(hs) + 0.06
    min_chart = 2.3 if len(parts) <= 2 else 2.1
    z = next((z for z in (2, 1, 0) if bottom - top - strip - GAP - 0.2 - row_h(z) >= min_chart + (0.4 if z else 0)),
             None)
    if z is None:
        return False
    rh = row_h(z)
    ry = bottom - rh
    y = top
    if mets:
        y += _figure_strip(ctx, sl, n, mets, (x, top, w, 0)) + 0.12
    ch = ry - 0.2 - GAP - y
    placed = [(j, (cx, y, cw_, ch), p) for j, (p, (cx, cw_)) in enumerate(zip(parts, grid_split(0, 23, len(parts))))]
    placed = _align_heads(placed, look)
    for j, box, p in placed:
        render_part(ctx, sl, n, p, box, look, j + 1, s)
    R._rule(sl, x, ry - 0.2, w, TC.ACCENT_1, 1.5, "ov_InsightBandRule")
    c = 0
    if head:
        R._write(R._box(sl, x, ry, cols[0][1], rh, "ov_InsightBandHead"), head_bl(z), ctx, n)
        c = 1
    for j, it in enumerate(items):
        cx, cw = cols[c + j]
        if c + j:
            _vrule(sl, cx - R.GUT / 2, ry + 0.04, rh - 0.08, name=f"ov_InsightBandDivider{c + j}")
        R._write(R._box(sl, cx, ry, cw, rh, f"ov_InsightBandItem{j + 1}"), item_bl(j, it, z), ctx, n)
    return True


NOTE_ROW = 0.08       # between the key-figure rows of the notes column
NOTE_GAP = 0.26       # below each insight of the notes column (its hairline sits at the top of the next)
NOTE_TIGHT = 0.2      # and the least of it, when the column would not hold its words otherwise


def _notes_page(ctx, sl, n, s, parts, items, head, look, top, bottom) -> bool:
    """The notes: an open commentary column on the left (the takeaway as its heading, the key figures in rows, each
    insight under a hairline with its lead in the accent), a thin divider, and the charts on the right: one alone,
    two or three side by side, four as a 2x2. False, with nothing drawn, when the column does not hold its words."""
    k = len(parts)
    tx, tw = R.span24(0, 9)
    rx, rw = R.span24(11, 23)
    room = bottom - top
    mets = _metrics(s)

    def head_bl(z):
        return [{"text": head, "size": R.bump(15) + z, "bold": True, "color": TC.TEXT_1, "numbers": False}]

    def fig_rows(z):
        if not mets:
            return 0.0, 0.0, []
        fz = R.bump(20) + z
        fw = max(R._need_w(str(m["value"]), fz, bold=True) for m in mets) * 1.12 + 0.12
        if fw > 0.5 * tw:
            fz = R.bump(16)
            fw = max(R._need_w(str(m["value"]), fz, bold=True) for m in mets) * 1.12 + 0.12
        lw = tw - fw - 0.12
        hs = [max(fz / 72 * 1.3 + 0.04, R._need([{"text": _txt(m.get("label") or ""), "size": R.bump(12) + z}], lw)
                  + 0.04) for m in mets]
        return fz, fw, hs

    def item_bl(it, z):
        bl = []
        if it["lead"]:
            bl.append({"text": it["lead"], "size": R.bump(13) + z, "bold": True, "color": TC.ACCENT_1,
                       "prov": it.get("prov")})
        if it["text"]:
            bl.append({"text": it["text"], "size": R.bump(12) + z, "color": TC.TEXT_1, "space_before": 3,
                       "prov": it.get("prov")})
        return bl

    def plan(z, gap=NOTE_GAP):
        hh = R._need(head_bl(z), tw) + 0.18 if head else 0.0
        fz, fw, fhs = fig_rows(z)
        fig_h = sum(fhs) + NOTE_ROW * len(fhs) + (0.1 if fhs else 0)
        ihs = [R._need(item_bl(it, z), tw) for it in items]
        return hh, (fz, fw, fhs), fig_h, ihs, hh + fig_h + sum(ihs) + gap * len(ihs)
    z = next((z for z in (3, 2, 1, 0) if plan(z)[4] <= (0.9 if z else 1.0) * room), None)
    gap = NOTE_GAP
    if z is None and plan(0, NOTE_TIGHT)[4] <= room:       # four insights under three figures miss by a line: they stand a
        z, gap = 0, NOTE_TIGHT                             # little closer, the words keep their size
    if z is None:
        return False
    hh, (fz, fw, fhs), fig_h, ihs, total = plan(z, gap)
    y = top + max(0.0, room - total) * 0.25 if total < 0.7 * room else top
    if head:
        R._write(R._box(sl, tx, y, tw, hh, "ov_InsightNotesHead"), head_bl(z), ctx, n)
        y += hh
    for j, (m, fh) in enumerate(zip(mets, fhs)):
        R._write(R._box(sl, tx, y, fw, fh, f"ov_role_numeral_NotesFigure{j + 1}", MSO_ANCHOR.MIDDLE),
                 [{"text": str(m["value"]), "size": fz, "bold": True, "numbers": False, "color": TC.ACCENT_1,
                   "prov": m.get("prov")}], ctx, n)
        R._write(R._box(sl, tx + fw + 0.12, y, tw - fw - 0.12, fh, f"ov_NotesLabel{j + 1}", MSO_ANCHOR.MIDDLE),
                 [{"text": _txt(m.get("label") or ""), "size": R.bump(12) + z, "color": TC.TEXT_2,
                   "numbers": False}], ctx, n)
        y += fh + NOTE_ROW
    if fhs:
        y += 0.1
    for j, (it, ih) in enumerate(zip(items, ihs)):
        R._rule(sl, tx, y, tw, TC.ACCENT_1 if j == 0 else TC.ACCENT_5, 1.5 if j == 0 else 0.75,
                f"ov_InsightNotesRule{j + 1}")
        R._write(R._box(sl, tx, y + 0.1, tw, ih + 0.06, f"ov_InsightNotesItem{j + 1}"), item_bl(it, z), ctx, n)
        y += ih + gap
    _vrule(sl, R.colx24(10) + R.span24(10, 10)[1] / 2, top, room, name="ov_InsightNotesDivider")
    cats = max(len(((p.get("chart") or {}).get("categories") or [])) for p in parts)
    if k == 4:
        chh = (room - GAP) / 2
        boxes = [(*grid_split(11, 23, 2)[j % 2][:1], top + (j // 2) * (chh + GAP), grid_split(11, 23, 2)[j % 2][1],
                  chh) for j in range(4)]
    elif k == 1 or (k == 2 and cats > 5):
        chh = (room - GAP * (k - 1)) / k
        boxes = [(rx, top + j * (chh + GAP), rw, chh) for j in range(k)]
    else:
        boxes = [(cx, top, cw_, room) for cx, cw_ in grid_split(11, 23, k)]
    placed = _align_heads([(j, boxes[j], p) for j, p in enumerate(parts)], look)
    for j, box, p in placed:
        render_part(ctx, sl, n, p, box, look, j + 1, s)
    return True


def _insight_panel(ctx, sl, n, s, items, head, box, a, dry=False, tight=False):
    """The explanation beside condensed charts: a light panel under an accent rule; the key figures in a row at its
    top (each on the 24-column grid), a hairline, the headline, then the numbered insights. dry: draw nothing, say
    whether the insights fit at full size (with their icons, or numbered). tight: each lead runs into its text."""
    x, y, w, h = box
    card = None if dry else R._fill(sl, x, y, w, h, TC.BACKGROUND_2, "InsightPanel")
    if not dry:
        R._rule(sl, x, y, w, TC.ACCENT_1, 1.5, "ov_InsightRule")
    pad = 0.24 if tight else 0.3
    ty = y + pad
    mets = [m for m in s.get("metrics") or [] if isinstance(m, dict) and str(m.get("value") or "").strip()][:3]
    if mets:                                           # equal cells inside the panel's padding; the figures take
        gap = 0.2                                      # one size, the largest at which the widest sits on one line
        fw = (w - 2 * pad - gap * (len(mets) - 1)) / len(mets)
        fz = next((z for z in (R.bump(24), R.bump(22), R.bump(20), R.bump(18))
                   if max(R._need_w(str(m["value"]), z, bold=True) for m in mets) <= fw - 0.04), R.bump(16))

        def fig(m):
            return [{"text": str(m["value"]), "size": fz, "bold": True, "numbers": False, "color": TC.ACCENT_1,
                     "prov": m.get("prov")},
                    {"text": _txt(m.get("label") or ""), "size": R.bump(10), "color": TC.TEXT_2, "space_before": 2}]
        fh = max(R._need(fig(m), fw) for m in mets) + 0.04
        for j, m in enumerate(mets if not dry else []):
            tb = R._box(sl, x + pad + j * (fw + gap), ty, fw, fh, f"ov_role_numeral_InsightFigure{j + 1}", pad=0)
            R._write(tb, fig(m), ctx, n)
        ty += fh + 0.18
        if not dry:
            R._rule(sl, x + pad, ty, w - 2 * pad, TC.ACCENT_5, 0.75, "ov_InsightHair")
        ty += 0.16
    room, tw = y + h - pad - ty, w - 2 * pad

    def blocks(z):
        bl = []
        if head:
            bl.append({"text": head, "size": R.bump(13 if tight else 14) + z, "color": TC.TEXT_1, "numbers": False})
        if tight:                                          # "**Lead:** text", never under 12 pt
            for it in items:
                lead = _plain(it["lead"] or "").strip().rstrip(".:")
                bl.append({"text": f"**{lead}:** {it['text']}" if lead and it["text"] else f"**{lead}**" if lead else it["text"],
                           "size": max(12, R.bump(12) + z), "color": TC.TEXT_1, "bullet": True, "space_before": 7,
                           "prov": it.get("prov")})
            return bl
        for j, it in enumerate(items):
            bl.append({"text": f"{j + 1:02d}", "size": R.bump(11) + z, "bold": True, "numbers": False,
                       "color": TC.ACCENT_1, "space_before": 14 if (bl or j) else 0})
            if it["lead"]:
                bl.append({"text": it["lead"], "size": R.bump(13) + z, "bold": True, "color": TC.TEXT_1,
                           "space_before": 2, "prov": it.get("prov")})
            if it["text"]:
                bl.append({"text": it["text"], "size": R.bump(12) + z, "color": TC.TEXT_1, "space_before": 2,
                           "prov": it.get("prov")})
        return bl
    if dry:
        return (not tight and _insight_icons(ctx, sl, n, s, items, head, card, (x + pad, ty, tw, room), dry=True)
                or R._need(blocks(0), tw) <= room)
    if tight:
        z = next((z for z in (2, 1) if R._need(blocks(z), tw) <= 0.9 * room), 0)
        bl = _fit_trim(blocks(z), tw, room, s, "the insights panel", ctx, n, floor=12)
        left = room - R._need(bl, tw) * 1.05
        for b in bl[1:] if left > 0 else []:              # what is left goes between the points
            b["space_before"] += min(0.2, 0.8 * left / max(1, len(bl) - 1)) * 72
        R._shape_text(card, bl, ctx, n, (x + pad, ty, tw, room))
        return
    if _insight_icons(ctx, sl, n, s, items, head, card, (x + pad, ty, tw, room)):
        return
    z = next((z for z in (3, 2, 1) if R._need(blocks(z), tw) <= 0.85 * room), 0)
    bl = _fit_trim(blocks(z), tw, room, s, "the insights panel", ctx, n)
    R._shape_text(card, bl, ctx, n, (x + pad, ty, tw, room))


INSIGHT_ICON = 0.36                                    # the badge beside each insight
INSIGHT_GAP = 0.2                                      # between insights


def _insight_icons(ctx, sl, n, s, items, head, card, box, dry=False) -> bool:
    """The insights each beside an icon badge (0.0.41, owner review: "a bit better use of icons"): one distinct icon
    per insight from its words (or the writer's "icon"), the lead and its number indented beside it, the badges in
    one column. False (the numbered list instead) when icons are off, a match is missing, the slide is at its icon cap
    or the text does not fit."""
    x, y, w, h = box
    if not AI.on() or os.environ.get("MH_INSIGHT_ICONS") == "0" or not AI.room(sl, s, len(items)):
        return False
    units = [(it.get("icon"), it["lead"], it["text"]) for it in items]
    icons = AI.pick(units)
    if icons is None and len(items) < AI.MIN_UNITS and all(it.get("icon") for it in items):
        icons = [R.icon_concept(it["icon"]) for it in items]           # two insights: the writer's icons only
        if not all(icons) or len(set(icons)) < len(icons) or not all(AI._drawable(i) for i in icons):
            icons = None
    if not icons:
        return False
    ind = INSIGHT_ICON + 0.16
    iw = w - ind

    def head_bl(z):
        return [{"text": head, "size": R.bump(14) + z, "color": TC.TEXT_1, "numbers": False}] if head else []

    def item_bl(it, z):
        bl = []
        if it["lead"]:
            bl.append({"text": it["lead"], "size": R.bump(13) + z, "bold": True, "color": TC.TEXT_1,
                       "prov": it.get("prov")})
        if it["text"]:
            bl.append({"text": it["text"], "size": R.bump(12) + z, "color": TC.TEXT_1, "space_before": 2,
                       "prov": it.get("prov")})
        return bl

    def plan(z):
        hh = R._need(head_bl(z), w) + (0.3 if head else 0)
        ihs = [max(INSIGHT_ICON, R._need(item_bl(it, z), iw) + 0.05) for it in items]   # 0.05: the estimate
        # ran a line short on a fourth insight (P5 overflow, 0.0.43 review)
        return hh, ihs, hh + sum(ihs) + INSIGHT_GAP * (len(items) - 1)
    z = next((z for z in (3, 2, 1, 0) if plan(z)[2] <= (0.85 if z else 1.0) * h), None)
    if z is None:
        return False
    if dry:
        return True
    hh, ihs, _ = plan(z)
    if head:
        R._shape_text(card, head_bl(z), ctx, n, (x, y, w, hh))
    yy, slot = y + hh, (h - hh) / len(items)
    rows = len(items) > 1 and max(ihs) + 0.2 <= slot and sum(ihs) + INSIGHT_GAP * (len(items) - 1) < 0.7 * (h - hh)
    for j, (it, ih) in enumerate(zip(items, ihs)):
        if rows:                                           # few words in a tall panel: a row each, down to its foot
            yy = y + hh + j * slot + (slot - ih) / 2
            if j:
                R._rule(sl, x, y + hh + j * slot, w, TC.ACCENT_5, 0.75, f"ov_InsightRowRule{j}")
        R.draw_icon(sl, icons[j], x, yy, INSIGHT_ICON, TC.ACCENT_1, it["lead"][:60])
        tb = R._box(sl, x + ind, yy + 0.02, iw, ih, f"ov_InsightItem{j + 1}")
        R._write(tb, item_bl(it, z), ctx, n)
        yy += ih + INSIGHT_GAP
    return True


def _pillars_page(ctx, s, sl, n) -> bool:
    """A grid of two to four headed blocks of words and nothing else (a callout aside): the pillars page, the blocks
    side by side as full-height cards, the callout as its so-what bar across the page under them (0.0.41). The stacked
    argument rows it was drawn as before left the right half of the page empty when the points were short."""
    parts = [p for p in s.get("parts") or [] if isinstance(p, dict)]
    if s.get("_condensed") or os.environ.get("MH_PILLARS") == "0" or impact_items(s):
        return False
    units = pillar_units(parts)
    if not units:
        return False
    calls = [p for p in parts if p.get("type") == "callout"]
    if len(calls) > 1:
        return False
    R._header(ctx, s, sl, n)
    bottom = R.BODY_B
    bar = None
    take = (calls[0] if calls else None) or (s.get("takeaway") if isinstance(s.get("takeaway"), dict) else None)
    if take and _txt(take.get("text") or take.get("lead") or ""):
        bar = {"type": "callout", "text": _txt(take.get("text") or take.get("lead")), "_bar": True,
               **({"prov": take["prov"]} if take.get("prov") else {})}
        bar_h = measure(bar, R.RIGHT - R.LEFT, DEFAULT_LOOK)[1]
        bottom -= bar_h + SP.GAP_BLOCK
    h = bottom - R.BODY_Y
    draw_pillars(ctx, sl, n, s, units, (R.LEFT, R.BODY_Y, R.RIGHT - R.LEFT, h))
    if isinstance(getattr(ctx, "card_pages", None), list):
        ctx.card_pages.append(n)
    if bar:
        render_part(ctx, sl, n, bar, (R.LEFT, bottom + SP.GAP_BLOCK, R.RIGHT - R.LEFT, bar_h), DEFAULT_LOOK,
                    len(units) + 1, s)
    return True


def _level_feet(placed, look, bottom):
    """A table beside one panel of words ends on one foot with it (_level_at). When the pair is too short for the page (an
    empty band stood over it), the table takes the width and the words go under it, if that uses the page better."""
    best = _level_at(placed, look, bottom)
    if best is placed or abs(best[0][1][1] - best[1][1][1]) > 0.02:
        return best
    top = min(b[1] for _j, b, _p in best)
    tall = max(b[1] + b[3] for _j, b, _p in best) - top
    if bottom - top - tall <= BAND_MAX:
        return best
    if any(p["type"] == "callout" and p.get("variant") != "conclusion" and len(p.get("bullets") or []) < 2 for _j, _b, p in best):
        return best                                       # one remark is no band across the page
    under = _level_at(placed, look, bottom, stack=True)
    foot = max(b[1] + b[3] for _j, b, _p in under)
    return under if under is not placed and foot <= bottom + 0.01 and foot - top > tall + 0.2 else best


BAND_MAX = 0.6         # inches a table and its panel may leave of the body before the words go under the table


def _level_at(placed, look, bottom, stack=False):
    """A table beside one panel of words: its rows open as far as rows may, and the panel ends where the table does."""
    if len(placed) != 2 or {p.get("type") for _j, _b, p in placed} != {"table", "callout"} or \
            abs(placed[0][1][1] - placed[1][1][1]) > 0.02 or placed[0][1][0] == placed[1][1][0]:
        return placed
    (jt, bt, tb), (jc, bc, ca) = sorted(placed, key=lambda e: e[2]["type"] != "table")
    from types import SimpleNamespace
    t = dict(tb["table"] if isinstance(tb.get("table"), dict) else tb, _pad=TABLE_ROW_AIR)
    t["columns"] = [R._txt(c) for c in t.get("columns") or []]
    t["rows"] = [[R._cell(c) for c in R._row_list(r, t["columns"])] for r in t.get("rows") or []]
    head, foot = heading_used(tb, bt[2], look), LOOKS[look]["pad"] + (LOOKS[look]["inset"] or 0)
    room = bottom - bt[1] - head - foot                   # the table in the largest type it takes here, its rows as open as they
    dry = lambda: R._table(SimpleNamespace(carry_rows=None), None, 0, t, 0, 0, bt[2], room, dry=True)  # noqa: E731    go
    drawn = dry()
    if t.get("size") == 13:                               # the deck's type scale sets 13 pt as 12 later: measured as 12
        t.update(size=12, _fixed_size=True)
        drawn = dry()
    least = R._need(_text_blocks(ca, TC.TEXT_1, R.bump(13), R.bump(12)), bc[2] - 0.5) + 0.4
    h = head + drawn
    if stack or h < least:                                         # more words than the table is tall: the table takes the width
        x, w = min(bt[0], bc[0]), max(bt[0] + bt[2], bc[0] + bc[2]) - min(bt[0], bc[0])     # and the words go under it
        under = R._need(_text_blocks(ca, TC.TEXT_1, R.bump(13), R.bump(12)), w - 0.5) + 0.4
        t.pop("size", None), t.pop("_fixed_size", None)
        room = bottom - bt[1] - head - foot - under - 0.2
        drawn = R._table(SimpleNamespace(carry_rows=None), None, 0, t, 0, 0, w, max(0.1, room), dry=True)
        if drawn > room + 0.01:
            return placed
        top = bt[1] + head + drawn + foot + 0.02
        big = _text_blocks(ca, TC.TEXT_1, R.bump(13) + 2, R.bump(12) + 2)      # the panel takes the room its words fill at a
        full = R._need(big, w - 0.5) * 1.05 + 0.4 + 0.3 * (len(big) - 1)        # larger size, spread: a panel stretched round
        under = max(under, min(full, bottom - top - 0.2 + foot))               # three small lines stood two thirds empty
        cells = PB.across_plan(dict(ca, _under=True), w) if HS.consulting() else None
        if cells:                                          # side by side across the page: cells of their own height
            under = max(under, min(_overhead(ca, w, look)[0] + PB.across_range(cells)[2], bottom - top - 0.2 + foot))
        return [(jt, (x, bt[1], w, top - bt[1]), dict(tb, _level=True)), (jc, (x, top + 0.2 - foot, w, under), dict(ca, _under=True))]
    if h > head + room + 0.01:
        return placed
    size = {"size": t["size"], "_fixed_size": True} if t.get("size") else {}
    tb = dict(tb, table=dict(tb["table"], **size)) if isinstance(tb.get("table"), dict) else dict(tb, **size)
    return [(jt, (*bt[:3], h + foot + 0.02), dict(tb, _level=True)), (jc, (*bc[:3], h), ca)]


def _share_lines(placed, look):
    """Figures one under another beside a list of more steps, with the so-what under the figures: each figure stands on
    a step's row and the so-what takes the rows that are left, so every line runs across both columns."""
    col: dict = {}
    for k, (_j, b, _p) in enumerate(placed):
        col.setdefault(round(b[0], 2), []).append(k)
    if len(col) != 2 or len(placed) != 3:
        return placed
    left, right = sorted(col.values(), key=len, reverse=True)
    (js, bs, st), (jc, bc, ca), (_, bp, pr) = placed[left[0]], placed[left[1]], placed[right[0]]
    steps, figs = len(pr.get("steps") or []), len(_stat_items(st))
    if (st.get("type"), ca.get("type"), pr.get("type")) != ("stats", "callout", "process") or _visual_stats(st) or \
            not figs < steps <= 6 or abs(bs[1] - bp[1]) > 0.05 or bp[2] >= 1.5 * bp[3]:
        return placed
    pad = LOOKS[look]["pad"]
    y0 = bp[1] + heading_used(pr, bp[2], look)
    pitch = (bp[1] + bp[3] - pad - y0 + STEP_GAP) / steps    # as p_process sets its rows
    foot = y0 + figs * pitch - STEP_GAP / 2
    rest = bp[1] + bp[3] - pad - foot
    room = pitch - 0.2                                        # p_stats keeps 0.2 between its tiles
    P = stats_plan(_stat_items(st), bs[2], False, h=figs * room + 0.2 * (figs - 1))
    if P["cols"] != 1 or P["th"] > room + 0.01 or rest < measure(ca, bc[2], look)[1] - 0.02:
        return placed
    top = y0 + 0.06 - heading_used(st, bs[2], look)
    out = list(placed)
    out[left[0]] = (js, (bs[0], bs[1], bs[2], figs * pitch - 0.2 + heading_used(st, bs[2], look) + top - bs[1]),
                    dict(st, _head_used=round(heading_used(st, bs[2], look) + top - bs[1], 3)))
    out[left[1]] = (jc, (bc[0], foot, bc[2], rest), ca)
    return out


def _align_heads(placed, look):
    """Exhibits side by side (an exhibit set) take one heading height, the tallest in their row, so their plots
    start on one line: a heading that wrapped to two lines dropped its chart 0.2in below its neighbour's."""
    rows: dict = {}
    for k, (j, b, p) in enumerate(placed):
        if p.get("heading") and p.get("type") not in FRAMELESS:
            rows.setdefault(round(b[1], 1), []).append(k)
    out = list(placed)
    for ks in rows.values():
        if len(ks) < 2:
            continue
        took = [heading_used(out[k][2], out[k][1][2], look) for k in ks]
        hh, uneven = max(took), max(took) - min(took) > 0.1      # a line more in one of them: every rule on one height,
        for k in ks:                                             # the shorter heading on its last line
            j, b, p = out[k]
            if uneven:
                out[k] = (j, b, dict(p, _head_used=hh, _head_rule=round(hh - LOOKS[look]["after"], 3)))
            elif p.get("type") == "chart":
                out[k] = (j, b, dict(p, _head_used=hh))
    return out


EVIDENCE_PARTS = ("chart", "table", "stats", "process", "timeline", "matrix2x2", "harvey", "shift", "evidence")


def _flow_pointer(sl, placed) -> None:
    """BCG's flat chevron from the evidence to its so-what: in the gutter, pointing right, when the callout sits
    beside an exhibit; in the gap, pointing down, when it sits under one. Off by default: on every slide it read as
    the mark of a generated deck (user review, Dec 2026). MH_FLOW_POINTER=1 brings it back."""
    if os.environ.get("MH_FLOW_POINTER", "0") != "1":
        return
    calls = [(j, b) for j, b, p in placed if p.get("type") == "callout"]
    ev = [b for j, b, p in placed if p.get("type") in EVIDENCE_PARTS]
    if len(calls) != 1 or not ev:
        return
    _, (x, y, w, h) = calls[0]
    left = [b for b in ev if b[0] + b[2] <= x + 0.01 and b[1] < y + h and b[1] + b[3] > y]
    above = [b for b in ev if b[1] + b[3] <= y + 0.01 and b[0] < x + w and b[0] + b[2] > x]
    gx = max([b[0] + b[2] for b in left] or [x])
    air = 0.12                                           # the pointer keeps this much white on each side: one
    # squeezed into a 0.26 in gap between the stats and "So what" read as a stray mark over the panel (Daniel, round 2)
    if left and x - gx - 2 * air >= 0.18:                # a gutter wide enough: pointing right, at mid-height
        R.circled_chevron(sl, gx + (x - gx) / 2, y + h / 2, min(0.3, x - gx - 2 * air), "ov_FlowPointer")
    elif above:
        gy = max(b[1] + b[3] for b in above)
        ex = [b for b in above if b[1] + b[3] >= gy - 0.01][0]
        cx_ = max(x, ex[0]) + (min(x + w, ex[0] + ex[2]) - max(x, ex[0])) / 2   # centred on the shared span
        E = 914400                                       # from what is drawn there (a table ends above its slot)
        span_ = min(x + w, ex[0] + ex[2]) - max(x, ex[0])
        length = min(1.1, max(0.6, span_ * 0.18))
        drawn = [(sh.top + sh.height) / E for sh in sl.shapes        # anything under the pointer's whole width
                 if sh.left / E < cx_ + length / 2 + air and cx_ - length / 2 - air < (sh.left + sh.width) / E
                 and gy - 3 < (sh.top + sh.height) / E <= y - 0.02
                 and sh.top / E >= ex[1] - 0.01 and not (sh.name or "").startswith("Heading")]
        gy = max(drawn) if drawn else gy
        if 0.12 <= y - gy - 2 * air and y - gy <= 0.75:  # BCG's flat chevron in the gap, pointing down at the so-what;
            # in a gap taller than that it sat alone in empty space and marked the hole, not the flow (live bank deck)
            R.chevron_arrow(sl, cx_, gy + (y - gy) / 2, length, min(0.2, y - gy - 2 * air), "down", "ov_FlowPointer")


_STOP = {"a", "an", "the", "of", "per", "in", "by", "and", "to", "for", "on", "at", "vs", "year", "%", "share", "rate"}


def _same_words(names) -> bool:
    """Series names that name one measure (same categories alone do not: growth and concentration by country are two
    measures that share their categories and their unit)."""
    import re as _re
    sets = [{w for n in ns for w in _re.findall(r"[a-z]+", n) if w not in _STOP} for ns in names]
    if not all(sets):
        return False
    return all(len(x & sets[0]) / len(x | sets[0]) >= 0.5 for x in sets[1:])


def _share_scale(parts) -> None:
    """Two or more bar or column charts of one unit on a slide (small multiples) share one value scale, so their
    bars compare at a glance; without it each chart fills its own frame and a small number looks large."""
    charts = [p for p in parts if p.get("type") == "chart"]
    cs = [_chart_of(p) for p in charts]
    if len(cs) < 2 or len({c.get("kind") for c in cs}) != 1 or cs[0].get("kind") not in ("bar", "column") \
            or len({str(c.get("unit") or "") for c in cs}) != 1:
        return
    names = [tuple(sorted(str(se.get("name", "")).lower() for se in c.get("series") or [] if isinstance(se, dict)))
             for c in cs]
    same_measure = len(set(names)) == 1 or (
        len({tuple(str(x) for x in c.get("categories") or []) for c in cs}) == 1 and _same_words(names))
    if not same_measure:                                   # two different measures that happen to share a unit (a
        return                                             # price rise and a renewal rate, both %): own scales
    vals = [v for c in cs for se in c.get("series") or [] if isinstance(se, dict)
            for v in se.get("values") or [] if isinstance(v, (int, float))]
    if not vals or min(vals) < 0:
        return
    for p, c in zip(charts, cs):
        if isinstance(p.get("chart"), dict):
            p["chart"] = dict(c, _shared_max=max(vals))
        else:
            p["_shared_max"] = max(vals)


def _chart_left(placed) -> bool:
    """A chart in the left part of the body with another part beside it (the chart-and-column look)."""
    charts = [b for _, b, p in placed if p.get("type") == "chart" and b[0] < R.LEFT + 0.3 and 4.0 < b[2] < 9.5]
    return bool(charts) and any(b[0] >= charts[0][0] + charts[0][2] - 0.1 for _, b, p in placed)


def _mirrored(parts, lay):
    """(layout, parts) with the chart on the right: main_side -> side_main, main_stack -> stack_main, halves with
    its two parts swapped. None when the layout has no mirror."""
    ci = next((k for k, p in enumerate(parts) if p.get("type") == "chart"), None)
    if ci is None:
        return None
    rest = [p for k, p in enumerate(parts) if k != ci]
    if lay == "main_side" and len(parts) == 2:
        return "side_main", rest + [parts[ci]]
    if lay == "main_stack" and len(parts) == 3:
        return "stack_main", rest + [parts[ci]]
    if lay == "halves" and len(parts) == 2:
        return "halves", rest + [parts[ci]]
    return None


# ------------------------------------------------------------------ schema gate
_NEEDS = {"chart": ("chart", "categories"), "table": ("table", "rows"), "stats": ("items",), "text": ("lead", "text", "bullets"),
          "callout": ("text", "bullets", "lead"), "process": ("steps",), "timeline": ("milestones", "items"),
          "matrix2x2": ("quadrants",), "harvey": ("rows",), "quote": ("text", "quote"), "shift": ("rows",),
          "evidence": ("items",), "ring": ("items",), "focus": ("share",), "breakdown": ("rows",), "area": ("items",),
          "duo": ("rows",), "image": ("path", "image", "file")}


def part_errors(p, i) -> list[str]:
    _register_diagrams()
    if not isinstance(p, dict):
        return [f"part {i}: must be an object with a 'type'"]
    t = p.get("type")
    if t not in DRAW:
        return [f"part {i}: type '{t}' is not one of {', '.join(PART_TYPES)}"]
    if not any(p.get(k) for k in _NEEDS[t]):
        return [f"part {i} ({t}): needs one of {', '.join(repr(k) for k in _NEEDS[t])}"]
    errs = []
    if t == "image" and picture_file(p) is None:
        errs.append(f"part {i} (image): 'path' must be the name of a picture the user attached")
    if t == "chart":
        c = p.get("chart") if isinstance(p.get("chart"), dict) else p
        c = R.part_whole(c) or c                           # 0.0.34: drawn as a doughnut (_chart_of), checked so
        if c.get("kind") not in ("stats", "bubble") and (not c.get("categories") or not c.get("series")):
            errs.append(f"part {i} (chart): needs 'categories' and 'series' [{{name, values}}]")
        elif c.get("kind") not in ("stats", "bubble"):
            errs += [f"part {i} (chart): {e}" for e in R.chart_problems(c)]
    if t == "table":
        tb = p.get("table") if isinstance(p.get("table"), dict) else p
        w = len(tb.get("columns") or [])
        if not w or any(len(r) != w for r in tb.get("rows") or [] if isinstance(r, list)):
            errs.append(f"part {i} (table): every row needs {w} cells (one per column)")
    if t == "matrix2x2" and len(p.get("quadrants") or []) != 4:
        errs.append(f"part {i} (matrix2x2): needs exactly 4 quadrants (top-left, top-right, bottom-left, bottom-right)")
    if t == "harvey" and not p.get("criteria"):
        errs.append(f"part {i} (harvey): needs 'criteria' (the columns) and rows [{{label, scores}}]")
    if t == "shift" and not all(isinstance(r, dict) and r.get("label") and r.get("from") and r.get("to")
                                for r in p.get("rows") or []):
        errs.append(f"part {i} (shift): every row needs 'label', 'from' {{text, value}} and 'to' {{text, value}}")
    if t == "evidence" and not all(isinstance(it, dict) and it.get("name") and it.get("text")
                                   for it in p.get("items") or []):
        errs.append(f"part {i} (evidence): every item needs 'name' (the company) and 'text' (what it achieved)")
    from . import diagrams as D
    if t in D.CHECKS:
        errs += [f"part {i} ({t}): {e}" for e in D.CHECKS[t](p, i)]
    return errs


def grid_errors(s: dict) -> list[str]:
    errs = []
    parts = s.get("parts") or []
    if not isinstance(parts, list):
        return ["'parts' must be a list of parts"]
    for i, p in enumerate(parts, 1):
        errs += part_errors(p, i)
    if s.get("layout") and s["layout"] not in LAYOUTS:
        errs.append(f"layout '{s['layout']}' is not one of {', '.join(LAYOUTS)}")
    if s.get("look") and s["look"] not in LOOKS:
        errs.append(f"look '{s['look']}' is not one of {', '.join(LOOKS)}")
    return errs


def grid_fallback(s: dict) -> dict:
    """Keep every part that can be drawn faithfully (a misleading chart becomes figures, a broken part becomes text);
    with nothing left, the slide becomes a plain argument."""
    s = dict(s)
    keep = []
    for i, p in enumerate(s.get("parts") or [], 1):
        if not isinstance(p, dict):
            continue
        p = matrix_as_table(p)                             # a risk matrix is a table, never its keys as bullets
        if not part_errors(p, i):
            keep.append(p)
            continue
        if p.get("type") == "chart":
            c = p.get("chart") if isinstance(p.get("chart"), dict) else p
            st = R.stat_stack(c) if c.get("categories") else {"items": []}
            if st["items"]:
                keep.append({"type": "stats", "heading": p.get("heading"), "items": st["items"]})
                continue
            _note(s, f"part {i}: a chart that could not be drawn was left out ({'; '.join(part_errors(p, i))})")
            continue                                       # its strings as bullets read "2025 / 2032 / Provider
                                                           # revenue / arrow" (p3 battery): never a list of its keys
        if p.get("type") == "image":
            _note(s, f"part {i}: a picture that was not among the files given was left out")
            continue
        words = _strings(p, [])
        if p.get("heading") and words and words[0] == p["heading"]:
            words = words[1:]
        if words:
            keep.append({"type": "text", "heading": p.get("heading"), "bullets": words[:8]})
    if keep:
        s["parts"] = keep
        if s.get("layout") not in LAYOUTS:
            s.pop("layout", None)
        if s.get("look") not in LOOKS:
            s.pop("look", None)
        return s
    s["archetype"] = "argument_only"
    s["blocks"] = [{"text": "", "bullets": [{"text": t} for t in _strings(s.get("parts") or [], [])[:8]]}]
    return s


# ------------------------------------------------------------------ diagram parts (engines/forge/diagrams)
_DIAGRAMS = {"on": False}


def _register_diagrams():
    """Diagrams (3x3 and risk matrix, trees, Gantt, cycle, hub and spoke, pyramid, funnel) are parts too: they take
    the height they are given, like the other exhibits. Registered on first use (diagrams imports this module)."""
    if _DIAGRAMS["on"]:
        return
    _DIAGRAMS["on"] = True
    from . import diagrams as D
    from . import panels                      # noqa: F401  registers label_rows, kpi_tiles, chevrons, ... with D
    global PART_TYPES, FLEX
    DRAW.update(D.DRAW)
    for t, need in D.NEEDS.items():
        _NEEDS[t] = need
        MIN_H[t] = D.MIN_H[t]
    PART_TYPES = tuple(dict.fromkeys(PART_TYPES + tuple(D.DRAW)))
    FLEX = tuple(dict.fromkeys(FLEX + tuple(D.DRAW)))

