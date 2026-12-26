"""Forge renderer v2: slide JSON -> native .pptx in the reference consulting grammar. Deterministic.

The grammar (measured on McKinsey reference pages; docs/deck-engine/design-grammar.md) lives here, so no model
output can fall back to a card-template look:
- structure from white space and hairline rules (under the title, under column headers, between rows, above the
  source), never from tinted cards;
- emphasis is typographic: number phrases in body text are bold accent blue, **marked phrases** are bold, blocks
  open with a bold lead line, bullets are small accent squares;
- one highlight per exhibit: a coral table row, a cyan focus point, a navy "so what" box with an arrow;
- heavy bold serif title in the text colour with a full-width rule; exhibit subtitle in regular sans under it;
- footer system: footnotes, rule, source line, firm label and page number.
Theme colours and theme fonts only; native charts and tables. Writes <out>.pptx and <out>.provenance.json.
"""
from __future__ import annotations

import copy
import json
import os
import math
import re
import tempfile
import threading
from functools import lru_cache, wraps
from pathlib import Path

from pptx import Presentation
from pptx.chart.data import BubbleChartData, CategoryChartData, XyChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_TICK_LABEL_POSITION
from pptx.enum.dml import MSO_THEME_COLOR as TC
from pptx.enum.dml import MSO_FILL
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

from .chart_auto import growth_years
from .common import numbers as number_tokens, open_pptx, positive_axis_ids, replace_file
from . import client_frame as CLF
from .density import condense
from .shape import settle_in_place
from . import house as HS
from . import notes as NT
from . import meaning as MG
from .label_decimals import asked, counted, whole_format
from .sourced import cites_of
from .template import default_template, layout
from meshpool_harness.core.swallowed import swallowed


def ink_for(fill):
    """Label colour for text on a theme-colour fill: white on the dark slots, the text colour on the pale ones."""
    from .chartforms import ink
    return ink(fill)

ICON_CACHE = None        # None: a private per-user folder (engines.icons.forge_cache); tests may point it elsewhere


def _icon_cache() -> Path:
    from engines.icons import forge_cache, private_dir
    return private_dir(ICON_CACHE, "meshpool_forge_") if ICON_CACHE else private_dir(forge_cache() / "icons",
                                                                                      "meshpool_forge_")


LEFT, RIGHT = 0.6, 12.733
COLS, GUT = 24, 0.21             # 24-column grid; two blocks side by side stand a gutter apart (spacing S15), so it is
                                 # as wide as that. span()/colx() take 12-column units
CW = (RIGHT - LEFT - GUT * (COLS - 1)) / COLS
TITLE_RULE_Y, SUB_Y, BODY_Y, BODY_B = 1.42, 1.06, 1.55, 6.62
FOOTNOTE_Y, FOOT_RULE_Y, SRC_Y = 6.62, 7.02, 7.06
# type scale measured on the reference pages (pt): one title size everywhere, body size set by density
T = {"title": 25, "sub": 18, "note": 9, "src": 9, "tag": 9, "label": 12, "body": 12, "lead": 12, "cell": 12,
     "head": 14, "num": 20}
DENSE = {"cell": 10, "lead": 10, "head": 14, "num": 20, "label": 10}            # challenge matrix (page 8)
ARGUMENT = {"intro": 14, "bullet": 12, "callout": 12, "exhibit": 16, "unit": 12}  # exhibit + argument (page 3)
FIRM = ""                   # a user's deck never carries the product name: the footer is empty unless a brand sets one
BRAND = {"firm": None, "footer": None, "logo": None, "footer_left": None, "head_reserve": None, "footer_right": None, "footer_every": None,
         "confidential": False, "draft": False, "tracker": False, "cover_style": None, "cover_image": None,
         "client_logo": None, "advisor_logo": None, "client": None, "advisor": None, "dividers": None}   # the company look for this render (engines/forge/brand.py); the chrome keys: engines/forge/chrome.py
BRAND_OFF = {"firm": None, "footer": None, "logo": None, "footer_left": None, "head_reserve": None, "footer_right": None, "footer_every": None,
             "confidential": False, "draft": False, "tracker": False, "cover_style": None, "cover_image": None,
             "client_logo": None, "advisor_logo": None, "client": None, "advisor": None, "dividers": None}
_BASE = {"T": dict(T), "DENSE": dict(DENSE), "ARGUMENT": dict(ARGUMENT)}
DENSITY = {"mode": "balanced", "bump": 1}       # deck density (engines/forge/density.py); set by render()


def set_density(mode: str | None) -> str:
    """Apply a density mode's type scale to T, DENSE and ARGUMENT in place (they are read at draw time, like FACE)."""
    from .density import DEFAULT, SCALES, normalize as _norm
    mode = _norm(mode) or DEFAULT
    sc = SCALES[mode]
    for name, table in (("T", T), ("DENSE", DENSE), ("ARGUMENT", ARGUMENT)):
        table.clear()
        table.update(_BASE[name])
        table.update(sc[name])
    DENSITY.update(mode=mode, bump=sc["bump"])
    return mode


def bump(size: float, k: float = 1.0) -> float:
    """A part's base size in the current density mode (read 12 -> balanced 13 -> present 16); k < 1 for labels in
    tight places (matrix axes, harvey column heads)."""
    return max(SP.TEXT_MIN if size >= 8 else 0, size + int(round(DENSITY["bump"] * k)))     # words never under 12 pt
LEADING = 1.08                   # exact line pitch as a multiple of size (12 pt text on 13 pt, as in the reference);
                                 # exact points render identically in PowerPoint and LibreOffice, proportional does not


def _pitch(size, factor=LEADING):
    return round(size * factor * 2) / 2
_B = r"(?<![\w\-'/.])"                       # not glued to a word, a range or a date
_E = r"(?![\w\-%/])"
NUM_RE = re.compile(
    _B + r"~?[-+]?\d+(?:\.\d+)?%" + r"(?![\w\-/])"                                   # 34%, ~2%
    + r"|" + _B + r"~?[$€£]\d[\d,]*(?:\.\d+)?(?:\s?(?:K|M|B|bn|million|billion)\b)?(?:/year|/day)?"  # $1.5 billion
    + r"|" + _B + r"\d[\d,]*(?:\.\d+)?\s?(?:million|billion|thousand)\b\+?"                 # 1 million+
    + r"|" + _B + r"\d+(?:st|nd|rd|th)\b"                                                      # 3rd
    + r"|" + _B + r"\d{1,3}(?:,\d{3})+" + _E                                                  # 10,000
    + r"|" + _B + r"\d+\.\d+" + _E                                                           # 4.3, 33.7
    + r"|[¼½¾⅓⅔]")
ORD_RE = re.compile(r"^(\d+)(st|nd|rd|th)$")


def colx24(k: int) -> float:
    return LEFT + k * (CW + GUT)


def span24(a: int, b: int) -> tuple[float, float]:
    return colx24(a), colx24(b) + CW - colx24(a)


def colx(k: int) -> float:
    """Left edge of 12-column unit k."""
    return colx24(2 * k)


def span(a: int, b: int) -> tuple[float, float]:
    """(x, width) covering 12-column units a..b inclusive."""
    return span24(2 * a, 2 * b + 1)


# ------------------------------------------------------------------ rich text
def _set_font(run, size, color=TC.TEXT_1, bold=False, italic=False, heading=False, sup=False):
    f = run.font
    f.size = Pt(size)
    f.bold = bold
    f.italic = italic
    f.color.theme_color = color
    rpr = run._r.get_or_add_rPr()
    if sup:
        rpr.set("baseline", "30000")
    old = rpr.find(qn("a:latin"))
    if old is not None:
        rpr.remove(old)
    rpr.append(rpr.makeelement(qn("a:latin"), {"typeface": "+mj-lt" if heading else "+mn-lt"}))


def _segments(text: str, numbers: bool, base: str = "plain"):
    """(str, style): **x** bold (num if x is a number phrase), ^x superscript, bare number phrases num."""
    out = []
    for part in re.split(r"(\*\*[^*]+\*\*)", text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            inner = part[2:-2]
            whole = numbers and re.search(r"\d|[¼½¾]", inner)    # a bold phrase carrying a number is an emphasis
            if whole and len(inner.split()) > 4:
                # 0.0.50: a whole sentence in bold with a figure in it ("**64-70F is the optimal range**") went all
                # accent colour, and a slide of such leads read as one block of blue (the user's coffee slide 5):
                # the sentence is bold, only its figures take the accent
                out += _segments(inner, numbers, "bold")
                continue
            out += _segments(inner, False, "num" if whole else "bold")
            continue
        for chunk in re.split(r"(\^\d{1,2}(?:,\d{1,2})*\b|\^[a-z]\b)", part):   # footnote marks only (^1, ^1,2,
            # ^a), not ^TNX
            if not chunk:
                continue
            if chunk.startswith("^"):
                out.append((chunk[1:], "sup_" + base))
                continue
            if not numbers:
                out.append((chunk, base))
                continue
            last = 0
            for m in NUM_RE.finditer(chunk):
                if m.start() > last:
                    out.append((chunk[last:m.start()], base))
                om = ORD_RE.match(m.group(0))
                if om:
                    out += [(om.group(1), "num"), (om.group(2), "sup_num")]
                else:
                    out.append((m.group(0), "num"))
                last = m.end()
            if last < len(chunk):
                out.append((chunk[last:], base))
    return out


MINUS = re.compile(r"(?<![\w.\-/])-(?=\$?\d)")             # "-38%" is a minus, not a hyphen (typeset as U+2212)
ACCENTS_MAX = 2                                         # marked phrases per paragraph: more is a highlighter, not emphasis


def _rich(p, text, size, color=TC.TEXT_1, bold=False, numbers=True, heading=False, italic=False, accent=True):
    text = MINUS.sub("\u2212", str(text)).replace(" -> ", " to ").replace("->", " to ")   # "18% -> 11%" reads "18% to 11%" (an arrow glyph falls back to
    # another face in the house font and overlaps)
    marked = 0
    for seg, st in _segments(text, numbers):
        if st.endswith("bold") and not heading and color in (TC.TEXT_1, None):
            marked += 1
            if marked > ACCENTS_MAX:
                st = "sup_" if st.startswith("sup_") else "plain"
        r = p.add_run()
        r.text = seg
        sup = st.startswith("sup_")
        st = st[4:] if sup else st
        if st == "num":       # numbers are plain text: a deck where every figure is blue or bold reads as machine-made;
            if NUMBER_ACCENT:  # emphasis is the one **phrase** the writer marks
                _set_font(r, size, TC.ACCENT_1, True, italic, heading, sup)
            else:
                _set_font(r, size, color, bold, italic, heading, sup)
        elif st == "bold":
            if not heading and color in (TC.TEXT_1, None) and accent:   # a marked phrase is set in
                _set_font(r, size, TC.ACCENT_1, bold, italic, heading, sup)   # the accent colour, as bold as the rest
            else:
                _set_font(r, size, color, True, italic, heading, sup)
        else:
            _set_font(r, size, color, bold, italic, heading, sup)


def _bullet(p, level=0, color="accent1"):
    pPr = p._p.get_or_add_pPr()
    pPr.set("marL", str(int(Inches(0.2 + 0.2 * level))))
    pPr.set("indent", str(int(-Inches(0.2))))
    clr = pPr.makeelement(qn("a:buClr"), {})
    clr.append(clr.makeelement(qn("a:schemeClr"), {"val": color}))
    pPr.append(clr)
    pPr.append(pPr.makeelement(qn("a:buSzPct"), {"val": "90000"}))
    pPr.append(pPr.makeelement(qn("a:buFont"), {"typeface": FACE["body"]}))
    pPr.append(pPr.makeelement(qn("a:buChar"), {"char": "•"}))   # a small round accent dot


def _box(sl, x, y, w, h, name, anchor=MSO_ANCHOR.TOP, pad=0.0):
    tb = sl.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tb.name = name
    tf = tb.text_frame
    tf.word_wrap = True
    bp = tf._txBody.find(qn("a:bodyPr"))
    for c in list(bp):
        bp.remove(c)
    tf.margin_left = tf.margin_right = Inches(pad)
    tf.margin_top = tf.margin_bottom = Inches(0.02)
    tf.vertical_anchor = anchor
    return tb


def _shape_text(shp, blocks, ctx, n, area, anchor=MSO_ANCHOR.TOP):
    """Write the body into the shape itself (its own text frame, insets set so the text sits in `area`), so a person
    editing the deck edits one object, not a text box floating on a box."""
    sx, sy = shp.left / 914400, shp.top / 914400
    sw, sh = shp.width / 914400, shp.height / 914400
    x, y, w, h = area
    tf = shp.text_frame
    tf.word_wrap = True
    bp = tf._txBody.find(qn("a:bodyPr"))
    for c in list(bp):
        bp.remove(c)
    for k in list(bp.attrib):
        del bp.attrib[k]
    tf.margin_left, tf.margin_top = Inches(max(0.0, x - sx)), Inches(max(0.0, y - sy))
    tf.margin_right, tf.margin_bottom = Inches(max(0.0, sx + sw - x - w)), Inches(max(0.0, sy + sh - y - h))
    tf.vertical_anchor = anchor
    for b in blocks:
        b.setdefault("align", PP_ALIGN.LEFT)
    _write(shp, blocks, ctx, n)
    return shp


def _write(tb, blocks, ctx=None, n=None):
    """blocks: dicts {text, size, color, bold, bullet, level, space_before, align, italic, numbers, heading, prov}."""
    tf = tb.text_frame
    for i, b in enumerate(blocks):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        if b.get("bullet"):
            _bullet(p, b.get("level", 0), "bg1" if b.get("color") == TC.BACKGROUND_1 else "accent1")   # light words: a light dot
        if b.get("align") is not None:
            p.alignment = b["align"]
        if b.get("space_before"):
            p.space_before = Pt(b["space_before"])
        p.line_spacing = Pt(_pitch(b.get("size", T["body"]), b.get("line_spacing", LEADING)))
        _rich(p, b["text"], b.get("size", T["body"]), b.get("color", TC.TEXT_1), b.get("bold", False),
              b.get("numbers", True), b.get("heading", False), b.get("italic", False), b.get("accent", True))
        if ctx is not None and n is not None:
            ctx.track(n, b["text"], b.get("prov"))
    return tb


LINE_PRST = ("line", "straightConnector1", "bentConnector2", "bentConnector3", "bentConnector4", "bentConnector5",
             "curvedConnector2", "curvedConnector3", "curvedConnector4", "curvedConnector5", "arc")


def _no_line_shadow_el(el) -> None:
    """One connector, line or arrow shape: no effect list, no 3-D, and a theme style that names no effect."""
    sppr = el.find(qn("p:spPr"))
    if sppr is not None:
        for tag in ("a:effectLst", "a:effectDag", "a:scene3d", "a:sp3d"):
            for e in sppr.findall(qn(tag)):
                sppr.remove(e)
    for er in el.iter(qn("a:effectRef")):
        er.set("idx", "0")


# 0.0.34: the page is white space, not grey boxes (the user's call; the boxed look was a trial). Background boxes keep
# their place and size, so every fit and check is unchanged, but draw no fill. Grey that carries meaning (a timeline's
# cards, gantt bars, a heat map, sized squares) is not a background box and keeps its fill. MH_PANEL_BOXES=1: boxes.
OPEN_LOOK = os.environ.get("MH_PANEL_BOXES", "0") != "1"
OPEN_BOX = re.compile(r"^(?:Card\d|Callout\d|ov_RowBand|ov_Panel|ov_StatementPanel|ov_MetricsPanel|ov_Current\d|"
                      r"ov_Evidence\d|ov_HvBand|ov_BenchLabel|ov_BenchCard|ov_PointCard|ov_Flow_Strip|ov_ArgumentPanel)")


def _open_boxes(prs) -> None:
    """Every background box filled with the light theme grey (bg2) loses its fill and border."""
    for sl in prs.slides:
        _open_page(sl)


def _open_page(sl) -> None:
    """_open_boxes for one page: also done as soon as it is drawn, so its space is judged as a reader sees it."""
    for el in sl.shapes._spTree.iter(qn("p:sp")):
        nv = el.find(".//" + qn("p:cNvPr"))
        if nv is None or not OPEN_BOX.match(nv.get("name") or ""):
            continue
        sppr = el.find(qn("p:spPr"))
        sf = sppr.find(qn("a:solidFill")) if sppr is not None else None
        clr = sf.find(qn("a:schemeClr")) if sf is not None else None
        if clr is None or clr.get("val") not in ("bg2", "lt2", "bg1", "lt1"):
            continue                                    # a light box (grey, or white with a border)
        sppr.replace(sf, sppr.makeelement(qn("a:noFill"), {}))
        bp = el.find(".//" + qn("a:bodyPr"))            # 0.0.40 spacing S5: with no box drawn, the box's inner
        if bp is not None and not (nv.get("name") or "").startswith("ov_PointCard"):   # padding only pushed
            for k_ in ("lIns", "rIns"):                 # its text off the column edge the table and the chart
                v_ = int(bp.get(k_) or 91440)           # beside it align to (the takeaway under a table sat
                if 0 < v_ <= int(0.3 * 914400):         # 0.18 in in from the table's left rule)
                    bp.set(k_, "0")
            if (nv.get("name") or "").startswith("ov_PanelCol"):       # columns side by side keep a gap between their words
                bp.set("rIns", str(int(0.27 * 914400)))
        ln = sppr.find(qn("a:ln"))
        if ln is not None:
            for c in list(ln):
                if c.tag in (qn("a:solidFill"), qn("a:gradFill"), qn("a:pattFill")):
                    ln.remove(c)
            if ln.find(qn("a:noFill")) is None:
                ln.insert(0, ln.makeelement(qn("a:noFill"), {}))
    # a column of point cards keeps its footprint as white space closed by a hairline under each point, so the
    # column still runs to the foot of the body the way the grey cards did
    cards = [sh for sh in sl.shapes if re.match(r"^ov_PointCard\d", sh.name or "")
             and sh.fill.type == MSO_FILL.BACKGROUND]
    row = len({sh.top for sh in cards}) < len(cards)    # cards side by side: the rule heads each one, so it
    drawn = [(Emu(r.left).inches, Emu(r.top).inches) for r in sl.shapes if re.match(r"^(?:ov_)?PointRule\d", r.name or "")]
    for sh in cards:                                    # parts the points from the exhibit above them
        y = sh.top if row else sh.top + sh.height
        yi, xi = Emu(y).inches, Emu(sh.left).inches
        if any(abs(rx_ - xi) < 0.05 and (0 <= yi - ry_ <= 0.5 if row else 0 <= ry_ - yi <= 0.5)
               for rx_, ry_ in drawn):                  # the layout already parts these points: one line, not two
            continue
        _rule(sl, Emu(sh.left).inches, Emu(y).inches, Emu(sh.width).inches,
              name=f"PointRule{sh.name[len('ov_PointCard'):]}")


def _no_line_shadows(prs) -> None:
    """Arrows and lines never have shadows (the user's rule): every connector, every line-shaped preset and every
    arrow preset on every slide, groups included, loses its effects, whatever drew it (a library item, a chart form,
    a diagram)."""
    for sl in prs.slides:
        root = sl.shapes._spTree
        for el in root.iter(qn("p:cxnSp")):
            _no_line_shadow_el(el)
        for el in root.iter(qn("p:sp")):
            pg = el.find(".//" + qn("a:prstGeom"))
            prst = pg.get("prst") if pg is not None else ""
            if prst in LINE_PRST or "Arrow" in prst or "arrow" in prst.lower():
                _no_line_shadow_el(el)


GREY_TEXT = os.environ.get("MH_GREY_TEXT", "0") == "1"
AXIS_TICKS = os.environ.get("MH_AXIS_TICKS", "0") == "1"
_FILLS = tuple(qn(f"a:{t}") for t in ("noFill", "solidFill", "gradFill", "blipFill", "pattFill", "grpFill"))


def _grey_clr(c) -> bool:
    """A grey text colour: the theme's grey slots, black or white tinted to grey, or an RGB grey of middle tone
    (a light grey is left alone: it is text on a dark fill)."""
    if c.tag == qn("a:schemeClr"):
        v = c.get("val")
        if v in ("accent5", "accent6"):
            return True
        mods = {m.tag.split("}")[1]: int(m.get("val", "100000")) for m in c}
        if v in ("tx1", "dk1", "tx2", "dk2") and (mods.get("lumOff") or mods.get("lumMod", 100000) < 100000
                                                  or mods.get("tint", 100000) < 100000):
            return True
        return v in ("bg1", "lt1") and mods.get("lumMod", 100000) <= 75000
    if c.tag == qn("a:srgbClr"):
        v = c.get("val") or ""
        if len(v) != 6:
            return False
        r, g, b = (int(v[i:i + 2], 16) for i in (0, 2, 4))
        return max(r, g, b) - min(r, g, b) <= 24 and 0x30 <= (r + g + b) / 3 <= 0xA8
    return False


def _black_text(root, fill_missing=False) -> None:
    """Every run whose colour is grey becomes the text colour; with fill_missing (charts) a run with no colour gets
    it too, so no reader falls back to its own grey default."""
    for rp in list(root.iter(qn("a:rPr"))) + list(root.iter(qn("a:defRPr"))) + list(root.iter(qn("a:endParaRPr"))):
        f = next((c for c in rp if c.tag in _FILLS), None)
        if f is None:
            if not fill_missing:
                continue
            f = rp.makeelement(qn("a:solidFill"), {})
            ln = rp.find(qn("a:ln"))
            rp.insert(list(rp).index(ln) + 1 if ln is not None else 0, f)
        elif f.tag != qn("a:solidFill") or not len(f) or not _grey_clr(f[0]):
            continue
        for c in list(f):
            f.remove(c)
        f.append(f.makeelement(qn("a:schemeClr"), {"val": "tx1"}))


def _chart_rules(prs) -> None:
    """Text is black, never grey (the user's rule), and a chart's axes are a line only: no tick marks. Applied to every
    slide, table, group and chart, whatever drew it."""
    for sl in prs.slides:
        if not GREY_TEXT:
            _black_text(sl.shapes._spTree)
        for gf in sl.shapes._spTree.iter(qn("p:graphicFrame")):
            ch = gf.find(".//" + qn("c:chart"))
            if ch is None:
                continue
            try:
                cs = sl.part.related_part(ch.get(qn("r:id")))._element
            except (KeyError, AttributeError):
                continue
            if not AXIS_TICKS:
                for ax in [e for t in ("catAx", "valAx", "dateAx", "serAx") for e in cs.iter(qn(f"c:{t}"))]:
                    for t in ("majorTickMark", "minorTickMark"):
                        tm = ax.find(qn(f"c:{t}"))
                        if tm is None:
                            nxt = ax.find(qn("c:minorTickMark")) if t == "majorTickMark" else None
                            nxt = nxt if nxt is not None else ax.find(qn("c:tickLblPos"))
                            if nxt is None:
                                continue
                            tm = ax.makeelement(qn(f"c:{t}"), {})
                            nxt.addprevious(tm)
                        tm.set("val", "none")
            # every category is named: a renderer that thinks the labels are crowded skips every second one
            # (the stress chart of a DCF deck showed "Base case", blank, "Bull scenario", blank, ...)
            for ax in cs.iter(qn("c:catAx")):
                for old in ax.findall(qn("c:tickLblSkip")) + ax.findall(qn("c:tickMarkSkip")):
                    ax.remove(old)
                skip = ax.makeelement(qn("c:tickLblSkip"), {"val": "1"})
                nol = ax.find(qn("c:noMultiLvlLbl"))
                if nol is not None:
                    nol.addprevious(skip)
                else:
                    ax.append(skip)
            if not GREY_TEXT:
                _black_text(cs, fill_missing=True)


def _strip_style(shape):
    st = shape._element.find(qn("p:style"))
    if st is not None:
        shape._element.remove(st)


def tiles() -> bool:
    """Number tiles (filled discs and squares with a number in them) and chevron bands: off unless MH_TILES=1. The
    owner's review of app decks: they read as a generated template, not a deck a person made."""
    return os.environ.get("MH_TILES", "0") == "1"


def chevron_arrow(sl, cx, cy, length, depth, direction="down", name="ov_Chevron", color=TC.ACCENT_1, angle=None):
    """BCG's pointer: a wide, flat chevron with a hollow back ("V"), centred on (cx, cy). length runs across the
    direction it points, depth along it. A shape, never a typed character (user review, with the BCG deck as the
    model)."""
    shp = _fill(sl, cx - depth / 2, cy - length / 2, depth, length, color, name, MSO_SHAPE.CHEVRON)
    try:
        shp.adjustments[0] = 0.62                          # a thin band: the notch nearly as deep as the point
    except Exception:  # noqa: BLE001, S110 - the default chevron stands
        pass
    if angle is not None:
        shp.rotation = angle % 360
    elif direction == "down":
        shp.rotation = 90
    elif direction == "up":
        shp.rotation = 270
    elif direction == "left":
        shp.rotation = 180
    return shp


def head_chevron(sl, x0, y0, x1, y1, color=TC.ACCENT_1, size=0.17, name="ov_Head"):
    """The head of a line that runs from (x0, y0) to (x1, y1): a small flat chevron with its point at (x1, y1),
    never PowerPoint's default triangle head (user review, with BCG's chevron as the model). Returns where the line
    should now end, inside the chevron's hollow back."""
    import math
    dx, dy = x1 - x0, y1 - y0
    ln_ = math.hypot(dx, dy) or 1.0
    ux, uy = dx / ln_, dy / ln_
    depth = size * 0.6
    chevron_arrow(sl, x1 - ux * depth / 2, y1 - uy * depth / 2, size, depth, name=name, color=color,
                  angle=math.degrees(math.atan2(dy, dx)))
    return x1 - ux * depth * 0.55, y1 - uy * depth * 0.55


def circled_chevron(sl, cx, cy, d, name="ov_Chevron", color=TC.ACCENT_1):
    """BCG's sideways pointer: a filled disc with a white chevron in it, centred on (cx, cy) (a bare thin chevron
    read as a typed character: user review). With tiles off: a plain arrow in the accent colour, no disc."""
    if not tiles():
        tb = _box(sl, cx - d / 2 - 0.05, cy - d / 2, d + 0.1, d, name, MSO_ANCHOR.MIDDLE)
        _write(tb, [{"text": "\u2192", "size": max(12, round(d * 72 * 0.8)), "numbers": False, "color": color,
                     "align": PP_ALIGN.CENTER}])
        return tb
    disc = _fill(sl, cx - d / 2, cy - d / 2, d, d, color, name, MSO_SHAPE.OVAL)
    chevron_arrow(sl, cx + d * 0.04, cy, d * 0.5, d * 0.3, "right", "ov_PointerMark", TC.BACKGROUND_1)
    return disc


def _rule(sl, x, y, w, color=TC.ACCENT_5, weight=0.75, name="Rule"):
    c = sl.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x), Inches(y), Inches(x + w), Inches(y))
    c.name = name
    _strip_style(c)
    c.line.color.theme_color = color
    c.line.width = Pt(weight)
    return c


def _fill(sl, x, y, w, h, color, name, shape=MSO_SHAPE.RECTANGLE):
    s = sl.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    s.name = name
    _strip_style(s)
    MG.fill(s.fill, color)
    s.line.fill.background()
    return s


def _alt(shape, text):
    shape._element.find(".//" + qn("p:cNvPr")).set("descr", text[:250])


ICON_MEANINGS = {"safety": "shield-check", "congestion": "traffic-cone", "traffic": "traffic-cone", "equity": "scale",
                 "access": "accessibility", "curbside": "store", "curb": "store", "parking": "square-parking",
                 "ridership": "bus", "transit": "train-front", "health": "heart-pulse", "money": "circle-dollar-sign",
                 "funding": "circle-dollar-sign", "cost": "circle-dollar-sign", "people": "users", "workforce": "users",
                 "growth": "trending-up", "decline": "trending-down", "risk": "triangle-alert", "time": "clock",
                 "ai": "cpu", "technology": "cpu", "deal": "handshake", "deals": "handshake", "scale": "maximize",
                 "scope": "layers", "capital": "landmark", "valuation": "gauge", "diligence": "search-check",
                 "integration": "puzzle", "region": "globe", "regions": "globe", "industry": "factory"}


ICON_ALIASES = {"money": "banknote", "revenue": "banknote", "cost": "receipt", "growth": "trending-up",
                "decline": "trending-down", "customer": "users", "customers": "users", "people": "users",
                "team": "users", "risk": "shield-alert", "time": "clock", "calendar": "calendar", "market": "store",
                "retail": "shopping-cart", "data": "database", "analysis": "chart-column", "chart": "chart-column",
                "target": "target", "goal": "target", "idea": "lightbulb", "strategy": "compass",
                "partner": "handshake", "partners": "handshake", "law": "scale", "legal": "scale",
                "location": "map-pin", "map": "map", "country": "globe", "global": "globe", "process": "workflow",
                "build": "hammer", "factory": "factory", "product": "package", "delivery": "truck",
                "logistics": "truck", "service": "headset", "support": "headset", "energy": "zap",
                "heat": "thermometer-sun", "price": "tag", "check": "circle-check", "question": "circle-help",
                "warning": "triangle-alert", "security": "shield-check", "search": "search",
                "digital": "monitor-smartphone", "phone": "smartphone", "governance": "landmark",
                "finance": "landmark", "investment": "piggy-bank", "phase": "milestone", "launch": "rocket",
                "plan": "list-checks", "rival": "swords", "rivals": "swords", "competitor": "swords",
                "competitors": "swords", "competition": "swords", "competitive": "swords", "recommend": "lightbulb",
                "recommendation": "lightbulb", "recommendations": "lightbulb", "next": "arrow-right",
                "opportunity": "sparkles", "opportunities": "sparkles", "summary": "file-text", "overview": "file-text",
                "operations": "settings", "operating": "settings", "action": "list-checks", "actions": "list-checks",
                "stand": "map-pin", "today": "map-pin", "situation": "map-pin", "current": "map-pin",
                "future": "telescope", "outlook": "telescope", "forecast": "telescope", "roadmap": "map",
                "implementation": "rocket", "execution": "rocket", "sales": "chart-column", "performance": "gauge",
                "financial": "landmark", "financials": "landmark", "budget": "wallet", "win": "trophy",
                "position": "compass", "options": "git-fork", "option": "git-fork", "case": "briefcase",
                "approach": "route", "method": "route", "methodology": "route", "findings": "search-check",
                "insights": "lightbulb", "context": "book-open", "background": "book-open"}


# 0.0.33: subject words for science, nature and public-policy decks. The water cycle deck drew "circle-dot" for
# Evaporation and Condensation and an ampersand for "Runoff and infiltration" (live run, 12 Dec 2026).
ICON_MEANINGS.update({
    "evaporation": "sun", "evaporate": "sun", "evaporates": "sun", "heat": "thermometer-sun", "sun": "sun",
    "condensation": "cloud", "condense": "cloud", "clouds": "cloud", "cloud": "cloud", "vapor": "cloud-fog",
    "vapour": "cloud-fog", "precipitation": "cloud-rain", "rain": "cloud-rain", "rainfall": "cloud-rain",
    "snow": "cloud-snow", "storm": "cloud-lightning", "runoff": "waves", "river": "waves", "rivers": "waves",
    "stream": "waves", "streams": "waves", "flood": "waves", "flooding": "waves", "ocean": "waves", "oceans": "waves",
    "sea": "waves", "seas": "waves", "infiltration": "arrow-down-to-line", "groundwater": "layers",
    "aquifer": "layers", "aquifers": "layers", "raindrop": "cloud-rain", "raindrops": "cloud-rain", "reservoir": "waves",
    "reservoirs": "waves", "collection": "droplets", "storage": "droplets", "water": "droplet",
    "fresh": "droplet", "drinking": "glass-water", "transpiration": "leaf", "plants": "leaf", "plant": "leaf",
    "leaves": "leaf", "forest": "trees", "forests": "trees", "deforestation": "axe", "trees": "trees",
    "ice": "snowflake", "glacier": "mountain-snow", "glaciers": "mountain-snow", "snowpack": "mountain-snow",
    "climate": "thermometer", "warming": "thermometer-sun", "temperature": "thermometer", "drought": "sun-dim",
    "soil": "sprout", "crops": "wheat", "farming": "tractor", "agriculture": "wheat", "irrigation": "sprout",
    "urban": "building-2", "urbanisation": "building-2", "urbanization": "building-2", "city": "building-2",
    "cities": "building-2", "paving": "construction", "pollution": "factory", "industry": "factory",
    "wastewater": "recycle", "reuse": "recycle", "recycling": "recycle", "efficiency": "gauge",
    "monitoring": "activity", "community": "users", "communities": "users", "ecosystem": "trees",
    "ecosystems": "trees", "wildlife": "bird", "energy": "zap", "electricity": "zap", "solar": "sun",
    "wind": "wind", "carbon": "factory", "emissions": "factory", "gravity": "arrow-down", "atmosphere": "cloud", "atmospheric": "cloud",
    "air": "wind", "earth": "globe", "planet": "globe", "global": "globe", "education": "graduation-cap",
    "students": "graduation-cap", "school": "school", "research": "microscope", "science": "flask-conical",
})
ICON_STOP = {"and", "the", "for", "with", "from", "into", "onto", "its", "their", "our", "your", "of", "to", "in",
             "on", "at", "by", "or", "a", "an", "is", "are", "be", "then", "each", "one", "all", "more", "less"}


def _has_lucide(name: str) -> bool:
    from engines import icons as IC
    return IC.has(name, "lucide")


@lru_cache(maxsize=1)
def _icon_names() -> tuple:
    from engines import icons as IC
    return IC.names("lucide")


EXTRA_SET = "tabler"            # the second source: 4,855 outline icons drawn like Lucide (2px stroke, rounded ends)


@lru_cache(maxsize=1)
def _extra_names() -> frozenset:
    try:
        from engines import icons as IC
        return frozenset(IC.names(EXTRA_SET))
    except Exception:                                      # noqa: BLE001 - Lucide alone still works
        return frozenset()


def split_icon(key) -> tuple[str | None, str]:
    """("tabler", "stethoscope") for "tabler:stethoscope"; (None, key) for a plain Lucide name or meaning."""
    k = str(key or "")
    if ":" in k:
        st, nm = k.split(":", 1)
        if st in (EXTRA_SET, "lucide"):                   # "lucide:scale": that exact icon, not the meaning "scale"
            return st, nm
    return None, k


# words that name an icon but not a business idea: an exact name match on these is no picture of the point
_NAME_NOISE = set("point points line lines mark marks shape shapes form forms number numbers letter list file files "
                  "folder home world view views option options item items layer layers note float filter section "
                  "sections page pages frame frames container box border focus status label label tag tags table "
                  "chart charts graph square circle triangle hexagon pentagon octagon star stars heart number "
                  "minus plus check cross arrow arrows bell point".split())


def _extra_icon(word: str) -> str | None:
    """A Tabler icon whose whole name is this word (stethoscope, tractor, pill), when Lucide has none: the library
    is used beyond Lucide's 1,539 icons in the same drawing style."""
    w = (word or "").strip().lower()
    if len(w) < 4 or w in _NAME_NOISE or w in _ICON_STOP or _UI_ICON.match(w):
        return None
    if w in _extra_names():
        return f"{EXTRA_SET}:{w}"
    if w.endswith("s") and w[:-1] in _extra_names() and w[:-1] not in _NAME_NOISE:
        return f"{EXTRA_SET}:{w[:-1]}"
    return None


@lru_cache(maxsize=1)
def _concepts() -> dict:
    """Business concepts -> Lucide icon names (engines/forge/data/icon_concepts.json): the words decks use for their
    points ("margin", "churn", "doctors", "guidance") mapped to an icon that shows the idea. Keyword search over the
    set's tags alone gave "notes" a music note and "board" dice (blind review, Dec 2026)."""
    try:
        return json.loads((Path(__file__).resolve().parent / "data" / "icon_concepts.json").read_text("utf-8"))
    except Exception:                                      # noqa: BLE001 - no lexicon: the other routes still work
        return {}


# Icons about type, layout and the computer itself: never the picture of a business idea ("heading" for "head of
# sales", "terminal" for "terminal value", "log-in" for "in 15 minutes")
_UI_ICON = re.compile(r"^(?:heading|text|a-|align|bold|italic|underline|strikethrough|subscript|superscript|pilcrow|"
                      r"type|case-|letter|whole-word|spell|wrap|list-(?!check|todo)|indent|terminal|code|braces|"
                      r"brackets|parentheses|regex|log-|zoom-|at-sign|hash|equal|tally|music|chevron|corner|mouse|"
                      r"pointer|cursor|panel|columns|rows|grid|app-window|picture-in|toggle|ellipsis|separator|"
                      r"copy|save|undo|redo|power|star-half|shield-half|dice|dices|square-|rectangle|circle-dot|"
                      r"move|maximize|minimize|fullscreen|scan|crop|flip|fold|rotate|grip|ampersand|asterisk|"
                      # the buttons of a window or a player: "Close" the deal drew an x, "Volume" a loudspeaker
                      r"x$|pin$|pin-|external-|volume|delete$|monitor-|send-to-|bring-to-|bookmark-|file-(?:minus|x)|"
                      r"list-restart|route-off|book-up|book-down|door-)")


# What a step does, for the names no thing in the picture tables answers ("Close", "Find out", "Go live"). Read after the
# words for things, and only as the first word: a "freight train" teaches nobody.
_ACTION_ICONS = {"volume": "chart-column", "volumes": "chart-column", "close": "circle-check-big", "closing": "circle-check-big",
                 "complete": "circle-check-big", "finish": "circle-check-big", "fix": "wrench", "repair": "wrench",
                 "exit": "log-out", "open": "store", "delete": "trash-2", "stop": "octagon-x", "pause": "octagon-pause",
                 "setup": "settings", "set up": "settings", "configure": "settings", "go live": "rocket", "live": "rocket",
                 "start": "play", "begin": "play", "find": "search", "discover": "search", "diagnose": "search",
                 "reset": "refresh-cw", "greet": "hand", "welcome": "hand", "agree": "handshake", "negotiate": "handshake",
                 "migrate": "arrow-right-left", "switch": "arrow-right-left", "train": "graduation-cap",
                 "teach": "graduation-cap", "build": "hammer", "win": "trophy", "return": "trending-up"}


def _action(k: str, words=()) -> str | None:
    hit = next((_ACTION_ICONS[w] for w in (k, *words[:1]) if w in _ACTION_ICONS), None)
    return hit if hit in _icon_names() else None


def _concept_word(w: str) -> str | None:
    lex = _concepts()
    for v in (w, w[:-1] if w.endswith("s") else None, w[:-2] if w.endswith("es") else None,
              w[:-3] if w.endswith("ing") else None, w[:-3] + "e" if w.endswith("ing") else None):
        if v and v in lex:
            return lex[v]
    return None


_SHARES = re.compile(r"\b(?:shares?|shareholders?|equit(?:y|ies)|price[ds]?|market|exchange|trad(?:e|es|ed|ing)|invest\w*|bonds?|"
                     r"listed|own|buy|sell|dividends?|options?|ipo|nasdaq|nyse)\b")


def icon_concept(key: str | None) -> str | None:
    """The icon for one concept word or short phrase ("stethoscope", "churn", "supply chain"), or None when nothing
    in the library shows it: no fallback dot. The writer names the concept; this finds its picture."""
    k = re.sub(r"[_\s]+", " ", (key or "").strip().lower())
    if not k:
        return None
    names = _icon_names()
    slug = k.replace(" ", "-")
    if slug in names and not _UI_ICON.match(slug):
        return slug
    lex = _concepts()
    if k in lex or _action(k):
        return lex.get(k) or _action(k)
    words = [w for w in re.split(r"[^a-z0-9&]+", k) if len(w) > 1]
    if len(words) > 1 and not _SHARES.search(k):         # "9.1% of the stock [of water]" is not a share price
        words = [w for w in words if w not in ("stock", "stocks")] or words
    for w in words:
        hit = _concept_word(w) or (ICON_MEANINGS.get(w) if ICON_MEANINGS.get(w) in names else None) or \
            (ICON_ALIASES.get(w) if ICON_ALIASES.get(w) in names else None)
        if hit:
            return hit
    for w in words:
        if w in names and not _UI_ICON.match(w):
            return w
    if _action(k, words):
        return _action(k, words)
    if slug in _extra_names() and not _UI_ICON.match(slug):
        return f"{EXTRA_SET}:{slug}"
    for w in words:
        hit = _extra_icon(w)
        if hit:
            return hit
    got = _searched_icon(slug)
    return got if got and not _UI_ICON.match(got) else None


_ICON_STOP = set("a an the of to in on for by with and or but is are was were be been being as at from into than then "
            "this that these those it its our we you they their his her not no yes only just still even also very "
            "more most less least much many few all any each every some own same other half rest now new one two "
            "three four five can will would could should must may might has have had do does did get gets got "
            "make makes made why how what when where who which while so because if after before over under about "
            "up down out off again once per vs versus".split())


_GREEN_PLANT = re.compile(r"transpir|photosynth|\bleaf|\bleaves|forest|\btrees?\b|crops?\b|vegetation|soil|"
                          r"roots?\b|\bseeds?\b|flower|garden|botan|grow(?:s|ing)? (?:in|from)|wild plants?")


def text_icon(text: str, words_max: int = 8) -> str | None:
    """The icon for a point from its own words, when one of its first words is a known concept: "Doctors spend two
    hours a day on notes" -> stethoscope. None when no early word is one (the point then keeps its number)."""
    t = re.sub(r"\*\*|\^\w+", "", str(text or "")).lower()
    words = [w for w in re.findall(r"[a-z][a-z&-]+", t) if w not in _ICON_STOP][:words_max]
    green = bool(_GREEN_PLANT.search(t))
    for i, w in enumerate(words):                        # the first word that pictures the point wins
        if green and w in ("plant", "plants"):           # 0.0.33: "Plants supply the other 10% through
            return "leaf"                                # transpiration" drew a factory
        hit = _concept_word(w)
        if hit:
            return hit
        if i < 4 and len(w) >= 5 and w not in _NAME_NOISE and not _UI_ICON.match(w):
            if w in _icon_names():                       # a concrete object named early: "Tractors ..." -> tractor
                return w
            hit = _extra_icon(w)
            if hit:
                return hit
    return None


def icon_name(key: str | None) -> str:
    """The Lucide icon for a meaning or name: deck meanings first, then aliases, then the closest icon name. A name
    from the second set ("tabler:stethoscope") is kept as it is."""
    if split_icon(key)[0]:
        return str(key)
    k = (key or "").strip().lower().replace("_", "-").replace(" ", "-")
    for w in re.split(r"[-\s]+", k):
        if w in ICON_MEANINGS and _has_lucide(ICON_MEANINGS[w]):
            return ICON_MEANINGS[w]
    names = _icon_names()
    if k in names:
        return k
    if k in ICON_ALIASES:
        return ICON_ALIASES[k]
    words = [w for w in re.split(r"[^a-z0-9]+", k) if len(w) > 2 and w not in ICON_STOP]
    for w in words:                                           # a meaning word anywhere in a phrase ("how rivals respond")
        for v in (w, w[:-1] if w.endswith("s") else w):
            if v in ICON_MEANINGS and _has_lucide(ICON_MEANINGS[v]):
                return ICON_MEANINGS[v]
            if v in ICON_ALIASES:
                return ICON_ALIASES[v]
    for w in words:
        hits = [n for n in names if n == w or n.startswith(w + "-")]
        if hits:
            return min(hits, key=len)
    return _searched_icon("-".join(words) or k) or "circle-dot"


def icon_for_meaning(*texts) -> str | None:
    """A Lucide icon that fits the meaning, or None: the first text (an icon key, a step title, then its text) whose
    words name a subject the meaning tables or the icon search know. Never the "circle-dot" fallback and never a name
    that merely starts with a stray word, so a list of steps either gets icons that mean something or none."""
    for t in texts:
        k = str(t or "").strip().lower()
        if not k:
            continue
        if split_icon(k)[0]:
            return str(t)
        slug = k.replace("_", "-").replace(" ", "-")
        if slug in _icon_names() and not _UI_ICON.match(slug):
            return slug
        if slug in ICON_ALIASES:
            return ICON_ALIASES[slug]
        words = [w for w in re.split(r"[^a-z0-9]+", k) if len(w) > 2 and w not in ICON_STOP]
        for w in words:
            for v in dict.fromkeys((w, w[:-1] if w.endswith("s") else w)):
                if v in ICON_MEANINGS and _has_lucide(ICON_MEANINGS[v]):
                    return ICON_MEANINGS[v]
                if v in ICON_ALIASES and _has_lucide(ICON_ALIASES[v]):
                    return ICON_ALIASES[v]
        hit = _action(k, words) or (_searched_icon("-".join(words)) if words else None)
        if hit and hit != "circle-dot":
            return hit
    return None


# concrete stand-ins for an item no icon names literally: one each, in order, never repeated on a slide (0.0.33:
# icons are required on every parallel item, so a step with an abstract name gets the nearest object, not a blank)
NEAREST_FALLBACK = ("target", "lightbulb", "flag", "compass", "layers", "puzzle", "rocket", "key", "map", "gem")


@lru_cache(maxsize=512)
def _loose_icon(k: str) -> str | None:
    """The best icon search hit for a meaning at a looser score than _searched_icon (any real match)."""
    if not k:
        return None
    try:
        from engines import icons as IC
        names = set(_icon_names())
        for r in IC.search(k.replace("-", " "), set="lucide", limit=5):
            if r["score"] >= 1.0 and r["name"] in names and r["name"] != "circle-dot" and not _UI_ICON.match(r["name"]):
                return r["name"]
    except Exception:                                      # noqa: BLE001, S110
        pass
    return None


def nearest_icon(*texts, taken=()) -> str | None:
    """The nearest concrete icon for a meaning: its own word's loose search hit, else the first stand-in not taken.
    Never None while a stand-in is free, so a list of steps always gets an icon on every item."""
    for t in texts:
        words = [w for w in re.split(r"[^a-z0-9]+", str(t or "").lower()) if len(w) > 2 and w not in ICON_STOP]
        for w in words:
            hit = _action(w) or _loose_icon(w)
            if hit and hit not in taken:
                return hit
    for f in NEAREST_FALLBACK:
        if f not in taken and _has_lucide(f):
            return f
    return None


# shapes with no meaning of their own: a "Step 1" heading drew a lone dot on its chevron (0.0.35)
BLANK_ICONS = frozenset({"dot", "circle", "square", "circle-dot", "square-dot", "circle-small", "minus"})


def icons_for_items(items) -> list | None:
    """One distinct, meaningful icon per item ((key, title, text) each), or None when any item has none: a group of
    steps or cards is drawn with an icon on every item or on none (a half-iconed list reads as broken)."""
    out = []
    for parts in items:
        parts = list(parts)
        pick = None
        for j in range(len(parts)):                    # the planned key first, then the title, then the text
            cand = icon_for_meaning(parts[j])
            if cand and cand not in out:
                pick = cand
                break
        if not pick and os.environ.get("MH_ICONS_REQUIRED", "1") != "0":
            pick = nearest_icon(*parts, taken=tuple(out))     # 0.0.33: required, so the nearest object
        if not pick or pick.rsplit(":", 1)[-1] in BLANK_ICONS:
            return None                                # a bare shape says nothing: icons on every item or on none
        out.append(pick)
    # a found icon whose name is also a meaning of another icon ("scale", the balance, is the meaning "maximize") is
    # passed on as that exact icon, so drawing it does not read the name as a meaning a second time
    return [f"lucide:{k}" if ":" not in k and icon_name(k) != k else k for k in out]


@lru_cache(maxsize=512)
def _searched_icon(k: str) -> str | None:
    """The Lucide icon the icon search finds for a meaning (its synonyms and phrases: "bank" gives landmark), when
    the match is a real one (a name word or a synonym of it, not a stray category hit) and the icon is bundled."""
    if not k:
        return None
    try:
        from engines import icons as IC
        names = set(_icon_names())
        for r in IC.search(k.replace("-", " "), set="lucide", limit=5):
            if r["score"] >= 3.0 and r["name"] in names and not _UI_ICON.match(r["name"]):
                return r["name"]
    except Exception:                                      # noqa: BLE001, S110 - no search: the plain fallback icon
        pass
    return None


@lru_cache(maxsize=256)
def _icon_png(name: str, hexcolor: str) -> str | None:
    """The icon as a PNG in the colour asked for, drawn on first use from the bundled Lucide SVG with Pillow
    (engines/icons/raster.py) into the forge's private cache folder. The Cairo library cairosvg needs is not on Mac
    or Windows, and decks there came out with no icons at all."""
    xs, xn = split_icon(name)
    nm = xn if xs else icon_name(name)
    out = _icon_cache() / f"{xs + '-' if xs else ''}{nm}-{hexcolor}.png"
    if out.exists():
        return str(out)
    svg = _icon_svg(nm, hexcolor, xs or "lucide")
    if not svg:
        return None
    from engines.icons.raster import png_bytes
    import threading
    tmp = out.with_name(f"{out.stem}.{os.getpid()}.{threading.get_ident()}.tmp")        # unique per writer
    tmp.write_bytes(png_bytes(svg.decode("utf-8"), hexcolor, 192))
    replace_file(tmp, out)
    return str(out)


ICON_SET = {"name": None}       # the deck's icon set (render(icon_set=...) or theme["icon_set"]); None: Lucide, PNG
SVG_BLIP_URI = "{96DAC541-7B7A-43D3-8B79-37D633B846F1}"
ASVG = "http://schemas.microsoft.com/office/drawing/2016/SVG/main"


def _set_icons(icon_set: str | None) -> str | None:
    """Check and apply the deck's icon set (any set of engines/icons); None keeps the Lucide PNG default."""
    s = (str(icon_set).strip().lower() or None) if icon_set else None
    if s:
        from engines.icons import SETS
        if s not in SETS:
            raise ValueError(f"Unknown icon set {icon_set!r}. Sets: {', '.join(SETS)}")
    ICON_SET["name"] = s
    return s


# a state of the thing, not the thing: "phone" is a phone, never a missed call or a phone switched off
ICON_STATES = {"missed", "off", "disabled", "cancel", "cancelled", "error", "paused", "forwarded", "locked", "alert",
               "remove", "delete", "minus", "slash", "x", "warning", "question", "broken", "unavailable"}


# the everyday objects other sets name differently, where the search would land on a variant (a missed call, a copy
# icon): Lucide name -> that object's names in other sets, tried in order
ICON_TWINS = {"phone": ("call", "phone"), "clipboard": ("content-paste", "assignment", "clipboard"),
              "landmark": ("account-balance", "building-bank", "bank"), "gauge": ("speed", "gauge"),
              "truck": ("local-shipping", "truck"), "users": ("group", "users"), "scale": ("balance", "scale"),
              "shopping-cart": ("shopping-cart",), "factory": ("factory",), "warehouse": ("warehouse",),
              # 0.0.52: "building" was drawn as a wrench (build), "sun" as a badge with an A (brightness-auto), rain as a dry
              # cloud, a tractor as a tram: in the family nearest a client's own icons, on every slide of their deck
              "building-2": ("apartment", "building", "building-office"), "building": ("apartment", "building", "building-office"),
              "sun": ("sunny", "sun", "sun-light"), "sun-dim": ("sunny", "sun", "sun-light"),
              "cloud-rain": ("rainy", "cloud-rain", "rain"), "cloud-lightning": ("thunderstorm", "cloud-lightning", "cloud-storm"),
              "bird": ("raven", "bird"), "tractor": ("agriculture", "tractor", "farm"), "recycle": ("recycling", "recycle"),
              "axe": ("carpenter", "axe"), "bus": ("directions-bus", "bus", "bus-front"), "clock": ("schedule", "clock", "time"),
              "droplets": ("water-drop", "drop", "droplet"), "flask-conical": ("science", "flask", "beaker", "chemistry"),
              "glass-water": ("local-drink", "glass-full", "pint-glass", "cup"), "mountain-snow": ("landscape", "mountains", "mountain"),
              "puzzle": ("extension", "puzzle", "puzzle-piece"), "shield-check": ("verified-user", "shield-check", "security"),
              "traffic-cone": ("traffic", "traffic-cone", "cone"), "activity": ("monitoring", "activity", "pulse"),
              "land-plot": ("landscape", "map"), "sprout": ("potted-plant", "plant", "sprout"), "wind": ("air", "wind"),
              "arrow-down-to-line": ("download",), "triangle-alert": ("warning", "warning-triangle", "alert-triangle"),
              "circle-alert": ("error", "warning-circle", "alert-circle"), "briefcase": ("work", "briefcase"),
              "briefcase-business": ("work", "briefcase"), "user": ("person", "user"), "user-round": ("person", "user"),
              "users-round": ("group", "users"), "user-plus": ("person-add", "user-plus"), "trash-2": ("delete", "trash"),
              "zap": ("bolt", "lightning"), "cog": ("settings", "gear"), "server": ("dns", "server", "hard-drives"),
              "calculator": ("calculate", "calculator"), "clipboard-list": ("assignment", "clipboard-list", "clipboard-text"),
              "chart-line": ("show-chart", "chart-line"), "coins": ("payments", "coins"), "banknote": ("payments", "money", "cash"),
              "hand-coins": ("payments", "hand-coins"), "workflow": ("account-tree", "tree-structure", "hierarchy"),
              "megaphone": ("campaign", "megaphone", "speakerphone"), "plane": ("flight", "airplane", "plane"),
              "plane-takeoff": ("flight-takeoff", "airplane-takeoff"), "eye": ("visibility", "eye"),
              "flame": ("local-fire-department", "fire", "flame"), "gem": ("diamond", "gem"), "hard-hat": ("engineering", "hard-hat"),
              "hospital": ("local-hospital", "hospital"), "graduation-cap": ("school", "graduation-cap", "academic-cap"),
              "heart-pulse": ("monitor-heart", "heartbeat"), "cpu": ("memory", "cpu", "cpu-chip"), "droplet": ("water-drop", "drop"),
              "trees": ("forest", "park", "trees"), "train-front": ("train", "train-front"), "ruler": ("straighten", "ruler"),
              "wrench": ("build", "wrench", "tool"), "stamp": ("approval", "stamp"), "utensils": ("restaurant", "fork-knife"),
              "presentation": ("co-present", "presentation"), "plug": ("power", "plug"), "piggy-bank": ("savings", "piggy-bank"),
              "scissors": ("content-cut", "scissors"), "message-square": ("chat-bubble", "chat", "message"),
              "microscope": ("biotech", "microscope"), "bot": ("smart-toy", "robot"), "cloud-fog": ("foggy", "mist", "cloud-fog"),
              "milestone": ("signpost",), "award": ("military-tech", "medal", "award"),
              "car": ("directions-car", "car"), "heart": ("favorite", "heart"), "circle-dollar-sign": ("money", "paid", "currency-dollar"),
              "circle-check": ("check-circle", "circle-check"), "list-checks": ("checklist", "list-checks", "list-check"),
              "clipboard-check": ("assignment-turned-in", "clipboard-check"), "sparkles": ("auto-awesome", "sparkle", "sparkles")}


# what is added to a picture, not what it shows: a heart with a plus is not a person with one
_ICON_EXTRAS = {"plu", "plus", "minu", "minus", "check", "arrow", "up", "down", "left", "right", "circle", "square", "line", "to", "off",
                "on", "and", "in", "out", "of", "the", "for", "round", "front", "open", "new"}


def _same_object(key, icon_set: str) -> bool:
    """Whether the icon a set gives for a meaning shows that thing: its Lucide icon's name or twin there, or a name sharing a
    whole word with the meaning ("building" is not "build")."""
    nm = icon_ref(key, icon_set)[1]
    xs, xn = split_icon(key)
    lucide = xn if xs == "lucide" else icon_name(key)
    if lucide == "circle-dot" or nm == lucide or nm in ICON_TWINS.get(lucide, ()):   # the dot shows no thing in any set
        return True
    said = {w.rstrip("s") for w in re.findall(r"[a-z]{2,}", f"{xn or key} {lucide}".lower())} - _ICON_EXTRAS
    return bool(said & {w.rstrip("s") for w in re.findall(r"[a-z]{2,}", nm)})


@lru_cache(maxsize=512)
def icon_ref(key: str | None, icon_set: str | None = None) -> tuple[str, str]:
    """(set, icon name) for a meaning in one set. Lucide: icon_name() (deck meanings, aliases, closest name). Other
    sets: the name itself when the set has it (for a deck meaning, when the Lucide icon is tagged with it too, so
    "scale" keeps meaning "maximize"); otherwise the library's search for the
    meaning together with the Lucide icon it maps to and that icon's tags, so "risk" finds each set's warning sign
    and "congestion" its traffic cone."""
    s = icon_set or "lucide"
    xs, xn = split_icon(key)
    if xs and s in ("lucide", xs):                         # a Tabler icon in a Lucide deck: same drawing style
        return xs, xn
    if xs:
        key = xn                                           # another set asked for: find the meaning there
    lucide = xn if xs == "lucide" else icon_name(key)     # a named Lucide icon is that icon, never re-read as a meaning
    if s == "lucide":
        return "lucide", lucide
    from engines import icons as IC
    k = (key or "").strip().lower().replace("_", "-").replace(" ", "-")
    for twin in ICON_TWINS.get(lucide, ()):               # the same object under the other set's own name
        hit = IC._lookup(twin, s)
        if hit:
            return s, hit
    own = IC._lookup(k, s) if k else None
    tags = next((r["tags"] for r in IC.index("lucide") if r["name"] == lucide), [])
    remapped = xs != "lucide" and any(w in ICON_MEANINGS or w in ICON_ALIASES for w in k.split("-"))
    if own and (not remapped or k == lucide or k in tags):     # "money" -> the set's own "money" icon
        return s, own
    query = " ".join([k.replace("-", " "), lucide.replace("-", " ")] + list(tags[:6]))
    words = set(IC._words(query))
    subject = set(IC._words(" ".join([lucide.replace("-", " ")] + list(tags[:6])))) if remapped else words

    def fit(r):                                    # the icon's subject (first name word) should be in the query
        nw = IC._words(r["name"].replace("-", " "))
        return (r["score"] + (4 if nw and nw[0] in subject else 0) + (5 if r["name"] == lucide else 0)
                - 2 * sum(1 for w in nw if w not in words) - 6 * sum(1 for w in nw if w in ICON_STATES))
    hits = IC.search(query, set=s, limit=10) or IC.search("circle dot", set=s, limit=1)
    return s, (max(hits, key=fit)["name"] if hits else (own or ""))


@lru_cache(maxsize=256)
def _set_png(name: str, hexcolor: str, icon_set: str) -> str | None:
    """PNG fallback for an icon of another set, drawn with Pillow (engines/icons/raster.py: no Cairo, so it works on
    Mac and Windows too)."""
    from engines.icons.raster import png_bytes
    svg = _icon_svg(name, hexcolor, icon_set)
    if not svg:
        return None
    out = _icon_cache() / f"{icon_set}-{name}-{hexcolor}.png"
    if not out.exists():
        fd, tmp_name = tempfile.mkstemp(prefix=out.stem + ".", suffix=".tmp", dir=str(out.parent))   # own file per call
        tmp = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(png_bytes(svg.decode("utf-8"), hexcolor, 192))
            replace_file(tmp, out)
        finally:
            tmp.unlink(missing_ok=True)
    return str(out)


@lru_cache(maxsize=256)
def _icon_svg(name: str, hexcolor: str, icon_set: str) -> bytes | None:
    """The icon's SVG in `hexcolor` (PowerPoint does not resolve currentColor), 2px strokes thinned to 1.25px like
    the Lucide PNGs."""
    from engines import icons as IC
    txt = IC.svg(name, icon_set)
    if not txt:
        return None
    txt = txt.replace("currentColor", f"#{hexcolor}").replace('stroke-width="2"', 'stroke-width="1.25"')
    if "<?xml" not in txt[:10]:
        txt = '<?xml version="1.0" encoding="UTF-8"?>' + txt
    return txt.encode("utf-8")


def _embed_svg(pic, blob: bytes) -> None:
    """Add the SVG beside the PNG (a:blip/a:extLst/asvg:svgBlip, how PowerPoint stores an SVG picture): PowerPoint
    2016+ draws the crisp, recolourable SVG; older readers and LibreOffice draw the PNG. One part per distinct SVG."""
    from lxml import etree
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from pptx.opc.package import Part
    slide_part = pic.part
    pkg = slide_part.package
    seen = pkg.__dict__.setdefault("_forge_svg_parts", {})
    part = seen.get(blob)
    if part is None:
        part = Part(pkg.next_partname("/ppt/media/image%d.svg"), "image/svg+xml", pkg, blob)
        seen[blob] = part
    rid = slide_part.relate_to(part, RT.IMAGE)
    blip = pic._element.find(".//" + qn("a:blip"))
    ext_lst = blip.find(qn("a:extLst"))
    if ext_lst is None:
        ext_lst = etree.SubElement(blip, qn("a:extLst"))
    ext = etree.SubElement(ext_lst, qn("a:ext"), uri=SVG_BLIP_URI)
    el = etree.SubElement(ext, f"{{{ASVG}}}svgBlip", nsmap={"asvg": ASVG})
    el.set(qn("r:embed"), rid)


SLOT_TC = {"dk1": TC.TEXT_1, "lt1": TC.BACKGROUND_1, "dk2": TC.TEXT_2, "lt2": TC.BACKGROUND_2, "accent1": TC.ACCENT_1,
           "accent2": TC.ACCENT_2, "accent3": TC.ACCENT_3, "accent4": TC.ACCENT_4, "accent5": TC.ACCENT_5,
           "accent6": TC.ACCENT_6}


def icon_svg_text(name: str, iset: str) -> str | None:
    """The icon's SVG source (any set of engines/icons, Lucide included, from its bundle)."""
    from engines import icons as IC
    return IC.svg(name, iset)


def _own_icons() -> bool:
    """The user has a slide library of their own (its icons are the firm's; the built-in library is not counted)."""
    try:
        from . import library as LIB
        return LIB.exists()
    except Exception:                                     # noqa: BLE001 - no library: the bundled icons
        return False


def _library_icon(key) -> str | None:
    """The SVG of the user's library icon for a meaning (its own words, and the Lucide icon and tags it maps to), or
    None. Only the meaning goes into the deck (alt text icon:library:<meaning>), never the icon's file or name."""
    try:
        from . import library as LIB
        if not LIB.has_icons():                           # the user's library or the built-in one
            return None
        lucide = icon_name(key)
        from engines import icons as IC
        tags = next((r["tags"] for r in IC.index("lucide") if r["name"] == lucide), [])
        extra = [lucide.replace("-", " ")] + list(tags[:4])
        row = LIB.icon_search(str(key or ""), extra)
        if not row:
            return None
        said = {LIB._stem(w) for w in LIB._words(f"{key or ''} {lucide.replace('-', ' ')}")}
        name_w = {LIB._stem(w) for w in str(row.get("words") or "").split()}
        if name_w and not (name_w & said) and not re.fullmatch(r"(icon|shape|image)?\s*\d*", str(row.get("words") or "")):
            return None                                   # 0.0.33: in a deck, a library icon named for something else
        return LIB.icon_svg(str(key or ""), extra)        # ("globe" a building, "tree" a person) loses to the built-in
    except Exception:                                     # noqa: BLE001 - the built-in icons always work
        return None


def _one_icon_source(sl) -> int:
    """One look per slide: when a slide drew icons from the user's library and from the built-in set, the library
    ones are redrawn from the built-in set in the same place, size and colour. Returns how many were redrawn."""
    shapes = [(sh, sh._element.find(".//" + qn("p:cNvPr")).get("descr") or "") for sh in sl.shapes]
    lib = [(sh, d) for sh, d in shapes if d.startswith("icon:library:")]
    if not lib or not any(d.startswith("icon:") and not d.startswith("icon:library:") for _, d in shapes):
        return 0
    slot = {"accent1": TC.ACCENT_1, "accent2": TC.ACCENT_2, "accent3": TC.ACCENT_3, "accent4": TC.ACCENT_4,
            "accent5": TC.ACCENT_5, "accent6": TC.ACCENT_6, "tx1": TC.TEXT_1, "tx2": TC.TEXT_2,
            "bg1": TC.BACKGROUND_1, "bg2": TC.BACKGROUND_2}
    for sh, d in lib:
        el = sh._element
        c = el.find(".//" + qn("a:schemeClr"))
        key = sh.name[len("ov_Icon_"):] if sh.name.startswith("ov_Icon_") else d.split(":", 2)[2]
        new = draw_icon(sl, key, Emu(sh.left).inches, Emu(sh.top).inches, Emu(max(sh.width, sh.height)).inches,
                        slot.get(c.get("val") if c is not None else "", TC.ACCENT_1), d.split(":", 2)[2], sh.name,
                        icon_set="lucide")
        if new is not None:
            new._element.find(".//" + qn("p:cNvPr")).set("descr", f"icon:lucide:{key}:{d.split(':', 2)[2]}")  # as a default deck
            el.addprevious(new._element)
            el.getparent().remove(el)
    return len(lib)


def _one_icon_family(prs) -> int:
    """One look per deck. _one_icon_source keeps a slide to one source; this keeps the deck to one: when some slides
    drew library icons and others drew a bundled set, every icon is redrawn in the bundled set closest in stroke
    style to the library (forge/icon_style.py). Returns how many icons were redrawn."""
    marks = []
    for sl in prs.slides:
        for sh in sl.shapes:
            d = sh._element.find(".//" + qn("p:cNvPr")).get("descr") or ""
            if d.startswith("icon:"):
                marks.append((sl, sh, d))
    srcs = {d.split(":", 2)[1] for _, _, d in marks}
    if "library" not in srcs or len(srcs) < 2:
        return 0
    try:
        from .icon_style import closest_set
        target = closest_set()
    except Exception:                                     # noqa: BLE001 - Lucide is always there
        target = "lucide"
    slot = {"accent1": TC.ACCENT_1, "accent2": TC.ACCENT_2, "accent3": TC.ACCENT_3, "accent4": TC.ACCENT_4,
            "accent5": TC.ACCENT_5, "accent6": TC.ACCENT_6, "tx1": TC.TEXT_1, "tx2": TC.TEXT_2,
            "bg1": TC.BACKGROUND_1, "bg2": TC.BACKGROUND_2}
    n, keyed = 0, []
    for sl, sh, d in marks:
        parts = d.split(":", 3)
        meaning = parts[2] if parts[1] == "library" else (parts[3] if len(parts) > 3 else parts[2])
        key = sh.name[len("ov_Icon_"):] if sh.name.startswith("ov_Icon_") else (parts[2] if parts[1] != "library" else meaning)
        keyed.append((sl, sh, parts, meaning, key))
    if target != "lucide" and not all(_same_object(k, target) for *_, k in keyed):
        target = "lucide"                                 # the nearest family has no picture of one of these things: the
    for sl, sh, parts, meaning, key in keyed:             # family every meaning is matched to by hand is used for all of them
        if parts[1] == target:
            continue
        el = sh._element
        c = el.find(".//" + qn("a:schemeClr"))
        new = draw_icon(sl, key, Emu(sh.left).inches, Emu(sh.top).inches, Emu(max(sh.width, sh.height)).inches,
                        slot.get(c.get("val") if c is not None else "", TC.ACCENT_1), meaning, sh.name,
                        icon_set=target)
        if new is not None:
            el.addprevious(new._element)
            el.getparent().remove(el)
            n += 1
    return n


def icon_badges() -> bool:
    """0.0.41: an icon in the accent colour is drawn as a consulting badge, a filled accent disc with the line glyph in
    white inside it (the user: "McKinsey style slides with icons"); a thin glyph alone read as clip art beside bold
    type. MH_ICON_STYLE=line draws the plain line glyphs."""
    return os.environ.get("MH_ICON_STYLE", "badge").strip().lower() != "line"


def draw_icon(sl, key, x, y, d, color, meaning="", shape_name=None, icon_set=None, badge=None):
    """A line icon as one native vector shape (engines/forge/vector.py) in a theme colour: no picture, editable, and
    it recolours with the theme. Alt text icon:<set>:<name>:<meaning> (P9 counts icons by it). None when the set has
    no such icon. An accent-coloured icon is drawn as a badge (icon_badges): the disc in the accent, the glyph white;
    badge=False keeps the plain glyph."""
    from .vector import add_svg
    disc = None
    if badge is None:
        badge = color == TC.ACCENT_1 and icon_badges()
    if badge:
        disc, color = (color if color not in (TC.BACKGROUND_1, None) else TC.ACCENT_1), TC.BACKGROUND_1
    chosen = icon_set if icon_set is not None else ICON_SET.get("name")
    if chosen is None and (not icon_badges() or _own_icons()):   # no set asked for: an icon from the slide library
        lib = _library_icon(key)                          # for this meaning when it has one, recoloured to the theme;
                                                          # with badges on (0.0.41) only the user's OWN library: the
                                                          # built-in library's solid glyphs cannot sit in a disc, and
                                                          # one of them turned the whole deck to a solid set
        if lib:
            shp = add_svg(sl, lib, x, y, d, d, shape_name or f"ov_Icon_{key}", color,
                          alt=f"icon:library:{meaning or key}", tight=True, badge=disc)
            if shp is not None:
                return shp
    iset, nm = icon_ref(key, chosen)
    if nm == "circle-dot" and str(key or "").strip().lower() not in ("circle-dot", "lucide:circle-dot"):
        con = icon_concept(key)                           # 0.0.41: "margin" is a concept with a picture (chart-pie),
        if not con and icon_badges():                     # not the catch-all dot: a badge that means nothing is
            return None                                   # left out (the summary chevrons drew four dots)
        if con:
            key = con
            iset, nm = icon_ref(con, chosen)
    text = icon_svg_text(nm, iset) if nm else None
    if not text:
        return None
    label = (f"icon:lucide:{split_icon(key)[1]}:{meaning or key}" if chosen is None and iset == "lucide"
             else f"icon:{iset}:{nm}:{meaning or key}")
    return add_svg(sl, text, x, y, d, d, shape_name or f"ov_Icon_{key}", color, alt=label, stroke_scale=0.625,
                   badge=disc)


def _icon(sl, name, x, y, d, meaning="", muted=False):
    """Line icon (Lucide, ISC; or the deck's icon set) in the accent colour, drawn as a native vector shape, with no
    ring around it (a ring per icon reads as a template); muted draws it in the rule grey (an agenda's other
    sections)."""
    pad = 0.0 if (icon_badges() and not muted) else d * 0.1   # a badge takes its whole box: the glyph sits inside
    draw_icon(sl, name, x + pad, y + pad, d - 2 * pad, TC.ACCENT_5 if muted else TC.ACCENT_1, meaning,
              f"ov_Icon_{name}")


FACE = {"head": "Segoe UI", "body": "Segoe UI"}
METRIC = (("Segoe UI", "Selawik"), ("Segoe UI Semibold", "Selawik"), ("Georgia", "Gelasio"), ("Arial", "Liberation Sans"), ("Calibri", "Carlito"), ("Cambria", "Caladea"),
          ("Times New Roman", "Liberation Serif"), ("Helvetica", "Liberation Sans"))


def _font(role: str, bold: bool = False):
    from .common import font_file
    return font_file(FACE[role], bold, False, METRIC)[0]


def _need(blocks, w, safety: float = 0.98) -> float:
    """Height the blocks need at their set sizes (Arial metrics via Liberation Sans). Rows ruled underneath measure
    with safety 0.94: the renderer can set a line about 5% wider than measured, and a wrap there crosses the rule."""
    from .common import wrap_lines
    reg, bold = _font("body"), _font("body", True)
    h = 0.05
    for b in blocks:
        size = b.get("size", T["body"])
        ind = 0.2 + 0.2 * b.get("level", 0) if b.get("bullet") else 0
        plain = re.sub(r"\*\*|\^\w+", "", b["text"])
        lines = wrap_lines(plain, w - ind, size, bold if b.get("bold") else reg, safety)
        h += lines * _pitch(size, b.get("line_spacing", LEADING)) / 72 + (b.get("space_before") or 0) / 72
    return h


@lru_cache(maxsize=16)
def _line_factor(path) -> float:
    """A table row's height per point of type for this face: 1.15 measured for Arial (natural line 1.118 em), scaled
    by the face's own ascent + descent, so a taller face such as Segoe UI gets taller rows instead of overflowing."""
    try:
        from PIL import ImageFont
        a, d = ImageFont.truetype(str(path).split("|")[0], 1000).getmetrics()
        return max(1.15, round(1.15 * (a + d) / 1000 / 1.118, 3))
    except Exception:  # noqa: BLE001
        return 1.15


def _cont_title(t: str) -> str:
    head = t.split(":")[0] if ":" in t and len(t.split(":")[0]) < 60 else " ".join(t.split()[:8])
    return head.rstrip(" .…") + " (continued)"


def _wrap_last(text: str, width: float, size: float, f) -> str:
    """The last line of text wrapped at width (greedy, by the same metrics wrap_lines uses)."""
    from .common import wrap_lines
    words = text.split()
    for k in range(len(words) - 1, -1, -1):
        if wrap_lines(" ".join(words[k:]), width, size, f, 0.97) > 1 or \
                wrap_lines(" ".join(words[:k]), width, size, f, 0.97) + 1 != wrap_lines(text, width, size, f, 0.97):
            return " ".join(words[k + 1:])
    return text


def _balanced(text: str, width: float, size: float) -> tuple[str, str]:
    """(line 1, line 2) for a title that wraps to two lines with one or two words left on the second: broken where the
    two lines are closest in width. ("text", "") when it fits one line or already wraps evenly."""
    from .common import wrap_lines
    f = _font("head", True)
    words = text.split()
    sure = 0.82 if _arabic(text) else 0.92               # joined letters come out up to a fifth wider than their measure
    lines = wrap_lines(text, width, size, f, 0.97 if sure > 0.9 else sure)
    close = lines == 1 and len(words) >= 6 and _need_w(text, size, True) > 0.95 * width   # one line by the metrics,
    if len(words) < 4 or (lines != 2 and not close):     # but near the edge: the renderer's own face may wrap it
        return text, ""                                  # and leave one word under it ("cite it"): break it evenly
    best, cl = None, None
    for k in range(2, len(words) - 1):
        a, b = " ".join(words[:k]), " ".join(words[k:])
        if wrap_lines(a, width, size, f, sure) > 1 or wrap_lines(b, width, size, f, sure) > 1:
            continue                                     # room for a wider face: a full second line wrapped again, and the
        wa, wb = _need_w(a, size, True), _need_w(b, size, True)   # title ran off the top of the slide on three (0.0.52)
        if re.search(r"[:;,]$|\s[–—]$", a) and k >= 3 and len(b.split()) >= 3 and (cl is None or abs(wa - wb) < cl[0]):
            cl = (abs(wa - wb), a, b)
        d = abs(wa - wb) + (0.15 * (wb - wa) if wb > wa else 0)   # a top-heavy pair reads better than a bottom-heavy
        if re.search(r"[:;,]$|\s[–—]$", a) and len(b.split()) >= 3:   # a clause break reads as one thought per line
            d -= 0.25 * width
        if best is None or d < best[0]:
            best = (d, a, b)
    if best is None:
        return text, ""
    natural_tail = len(words) - next((k for k in range(len(words), 0, -1)
                                      if wrap_lines(" ".join(words[:k]), width, size, f, 0.97) == 1), len(words))
    # 0.0.41: a two-line title breaks at its clause when it has one ("..., so / growth did not ..."); left to wrap,
    # it split a figure at its hyphen ("0.7- / point") or left "so" at the end of the first line
    if cl:
        return cl[1], cl[2]
    return (best[1], best[2]) if close or natural_tail <= 3 else (text, "")    # three as measured: the viewer's face may fit one more


def _title_size(text: str, width: float, lines_max: int = 2):
    """25 pt, then 22, then 20: the largest size at which the title fits in two lines (Georgia Bold metrics)."""
    from .common import wrap_lines
    f = _font("head", True)
    arabic = _arabic(text)                                 # joined letters set wider than their measure: "NR-06" stood alone on a
    for size in (T["title"], 22, 20):                      # third line, at the very top of the slide (24 Dec 2026)
        if wrap_lines(text, width - 0.2, size, f, 0.82 if arabic else 0.97) <= lines_max:
            return size
    return None


def _arabic(text: str) -> bool:
    from .common import is_rtl
    return is_rtl(re.sub(r"[A-Za-z]{1,4}-?\d+", "", text))


_TITLE_CUTS = (r"[:;]\s", r"\s[–—]\s", r",\s(?:so|and so|which|leaving|but|while|and)\s", r",\s")
# 0.0.41: the clause a consulting title exists for is its implication ("..., so growth did not cost margin", "..., and the
# gap comes from one depot in Lyon"). A title that fits two lines loses only an aside that names the causes ("..., driven
# by pricing, mix and lower input costs"), and only when it runs past MH_TITLE_WORDS words.
_ASIDE = re.compile(r"^,\s+(?:driven|led|helped|supported|boosted|thanks|mainly|mostly|largely|including|with)\b", re.I)
_LIST_TAIL = re.compile(r"^,\s+(the\s|an?\s|our\s|its\s)?(?:[\w'-]+\s+){1,5}?(?:and|or)\s(the\s|an?\s|our\s|its\s)?", re.I)       # "the contract" | ", the hedge and the depot"


# 0.0.52: "a loop through evaporation" | ", condensation, precipitation, and collection": the rest of a list of three or more
_LIST_REST = re.compile(r"^(?:,\s+(?!(?:and|or|but|so|which|while|leaving)\b)[^,;:]{2,48}){1,8},?\s+(?:and|or)\s", re.I)
_NOT_ASIDE = re.compile(r",\s+(?:not|rather than|instead of)\s[^,;:]+$", re.I)     # ", not from a global shortage"


def _figure(t: str) -> bool:
    """A real figure in the text: a number that is not a period label (Q3, H1, FY26, 2026)."""
    return bool(re.search(r"\d", re.sub(r"(?i)\b(?:Q|H|FY)\d+\b|\b(?:19|20)\d\d\b", "", t)))


def _short_title(text: str, width: float) -> str:
    """0.0.34: a title that does not fit two lines at full size is cut to its lead clause, so long as the clause still
    states a takeaway (a verb, six words or more, its topic label not counted) and keeps the title's figure. "" when
    there is no such cut. A title that fits keeps every clause: cut at sixteen words, a list of three became "Four dated
    steps settle the contract"."""
    from .common import wrap_lines
    from engines.forge.validate_pptx import _has_verb
    f = _font("head", True)
    fits = lambda t: wrap_lines(t, width - 0.2, T["title"], f, 0.92) <= 2   # noqa: E731 - 8% narrower than
    # _title_size measures: where the theme face is not installed (PowerPoint for Mac has no Segoe UI) its stand-in
    # sets wider, and a measured two-liner showed on three
    most = int(os.environ.get("MH_TITLE_WORDS", "16") or 16)
    if fits(text) and len(text.split()) <= most:
        return ""
    best, whole, lead = "", fits(text), len(text) - len(HS.split_topic(text)[2])    # where the message starts, after "Topic | "
    bare = _NOT_ASIDE.sub("", text)
    if bare != text and re.search(r",\s(?:so|and so|but)\s", bare):   # what the title is for stands after its "but": the
        if fits(bare):                                    # aside goes first, and the rest is set smaller before it is cut
            return bare
        if _title_size(bare, width) and _figure(bare) >= _figure(text):
            return bare
    if _arabic(text):                                      # no verb list for Arabic: whole clauses go, a list is never cut in two
        for m in re.finditer(r"[،؛]\s", text):
            head, gone = text[:m.start()], re.split(r"[،؛]", text[m.end():])[0].split()
            if not whole and len(head[lead:].split()) >= 5 and len(gone) >= 4 and _figure(head) >= _figure(text) and fits(head) and len(head) > len(best):
                best = head
        return best
    for pat in _TITLE_CUTS:
        for m in re.finditer(pat, text):
            head = text[:m.start()].rstrip(" ,;:")
            if whole and not _ASIDE.match(text[m.start():]):
                continue
            if _figure(text[m.start():]) and not _figure(head):
                continue                              # "..., led by a 0.7-point fall": the cut would drop the figure
            if head.count("(") != head.count(")") or len(head[lead:].split()) < 6 or not _has_verb(head[lead:]):
                continue
            if _LIST_REST.match(text[m.start():]) and not _has_verb(re.split(r",?\s+(?:and|or)\s", text[m.start():])[0]):
                continue                              # a list named by its first item alone says something else
            lt = _LIST_TAIL.match(text[m.start():])
            if lt and (lt.group(1) and lt.group(2) or not _has_verb(lt.group(0))):
                continue
            if ", " in head and len(head.rsplit(", ", 1)[1].split()) <= 3:
                continue                              # "driven by pricing" | ", mix and costs": a list cut in two
            if re.search(r"\d", text) and not re.search(r"\d", head):
                continue
            if fits(head) and len(head.split()) <= max(most, 6) + 2 and len(head) > len(best):
                best = head
        if best:
            return best
    return best


def _whole_words(blocks, w, least=9.0):
    """No block at a size where one of its words is wider than the box: "Sustainability" was written "Sustainabilit" over
    "y" in a circle (24 December 2026). The size goes down for that block, never under `least`."""
    for b in blocks:
        if isinstance(b.get("text"), str):
            word = max((_need_w(x, 10, bool(b.get("bold"))) for x in re.split(r"[\s\-\u2010-\u2015/]+", b["text"]) if x), default=0) / 10
            size = b.get("size", T["body"])
            room = w * 0.9 - 0.02                          # a computer without the font draws letters up to 8% wider
            if word * size > room:
                fits = max(least, int(room / word * 2) / 2)
                b["size"] = min(size, 10 if fits < 10 and (word * 10 <= w * 0.98 or word * least > room) else fits)   # under 10 pt only when that keeps the word whole
    return blocks


def _fit(blocks, w, h, floor):
    """Shrink every block by 0.5 pt steps (keeping relative sizes) until it fits or reaches `floor`.
    Returns (blocks, fits). The renderer never lets text run past its box silently: a miss is reported."""
    import copy
    for step in range(0, 5):
        bl = copy.deepcopy(blocks)
        for b in bl:
            b["size"] = max(floor, b.get("size", T["body"]) - step)
        if _need(_whole_words(bl, w), w) <= h:
            return bl, True
    return bl, False


# ------------------------------------------------------------------ frame
class Ctx:
    def __init__(self, prov):
        self.prov = prov
        self.overflow = []
        self.last_side = -9          # last slide whose chart had its text in a side panel (composition variety)
        self.last_arg = (-9, "")      # last text-led slide and its form (columns or rows): neighbours never share one
        self.insight_forms = []       # the compositions of the deck's chart-and-insights pages so far (0.0.43 variety)
        self.variant = 0              # 1 while a page that broke a spacing rule is drawn another way (respace.best_page)
        self.card_pages = []          # slides drawn as full-height icon cards (pillars): a process after one is phases
        self.drawn = {}              # slide number -> the chart kinds really drawn (the visualization graph learns from it)
        self.pages = []               # (page, section) of every page drawn: the agenda's page ranges (chrome.py)
        self.agenda_slots = []        # agenda rows waiting for their page range
        self.cites = {}               # slide number -> what its plan says and cites (sourced.cites_of)
        self.plan = {}                # slide number -> the cells its plan fills (plan_cells), for the check after

    def miss(self, n, where, words):
        self.overflow.append(f"slide {n}: {where} does not fit at the minimum size; cut about {words} words")

    def track(self, n, text, prov):
        ids = [p for p in (prov or []) if p]
        if not text or not ids:
            return
        for raw, _, _ in number_tokens(re.sub(r"\*\*|\^\w+", "", text)):     # the extractor P13 reads with
            for i in dict.fromkeys(ids):                    # every cited id: the trace looks for the figure in each
                self.prov.setdefault(str(n), []).append({"text": raw, "prov": i})


def _track_cited(ctx, s, sl, n) -> None:
    """Every figure on the drawn page whose own text cites a source is on record, whichever block drew it. Table cells
    and the takeaway in a panel were not: sourced figures came back as "could not be traced" (0.0.52, live deck)."""
    on_page = set()
    for sh in _walk_shapes(sl.shapes):
        cells = [c.text for r in sh.table.rows for c in r.cells] if getattr(sh, "has_table", False) and sh.has_table else \
            [sh.text_frame.text] if getattr(sh, "has_text_frame", False) and sh.has_text_frame else []
        on_page |= {raw for t in cells for raw, _, _ in number_tokens(t)}
    have = {(e.get("text"), e.get("prov")) for e in ctx.prov.get(str(n), [])}

    def walk(node, prov):
        if isinstance(node, dict):
            prov = node.get("prov") or prov
            for k, v in node.items():
                if k not in ("prov", "title_prov", "subtitle_prov", "calcs", "options", "notes", "source", "footnotes", "chart"):   # a chart's words name its series
                    walk(v, prov)
        elif isinstance(node, list):
            for v in node:
                walk(v, prov)
        elif isinstance(node, str) and isinstance(prov, list):
            for raw, _, _ in number_tokens(re.sub(r"\*\*|\^\w+", "", node)):
                for i in dict.fromkeys(p for p in prov if p):
                    if raw in on_page and (raw, i) not in have:
                        have.add((raw, i))
                        ctx.prov.setdefault(str(n), []).append({"text": raw, "prov": i})
    walk(s, None)


def _walk_shapes(shapes):
    for sh in shapes:
        yield sh
        if getattr(sh, "shape_type", None) == 6:
            yield from _walk_shapes(sh.shapes)


def CH_logo_reserve() -> float:
    from .chrome import logo_reserve
    return logo_reserve()


SUB_SIZES = (16, 15, 14)      # the one-line subtitle steps down through these from T["sub"]


def _sub_fits(text: str, size: float, w: float) -> bool:
    """The subtitle on one line of a title `w` wide, with a margin: the renderer's face can set wider than measured."""
    return _need([{"text": text, "size": size}], w * 0.86) <= size * 1.2 / 72 + 0.1


def _subtitle_whole(text: str) -> bool:
    """The subtitle is shown whole on a page with a section number (the narrowest title), so the answer is the same
    while the deck is planned, before the sections are numbered, and when the slide is drawn."""
    if CLF.frame():
        return _need([{"text": text, "size": 12}], (RIGHT - LEFT) * 0.95) <= 12 * 1.2 / 72 + 0.1
    w = min(span24(0, 21)[1], RIGHT - LEFT - max(CH_logo_reserve(), float(BRAND.get("head_reserve") or 0)))
    return _sub_fits(text, SUB_SIZES[-1], w)


def _header(ctx, s, sl, n, title_w=None):
    if CLF.frame():                                     # a client's template: its own title placeholder, type and place
        return CLF.header(ctx, s, sl, n, title_w)
    t = sl.shapes.title
    sub = bool(s.get("subtitle"))
    band = FRAME["band"]
    tracker = str(s.get("tracker") or "").strip()[:3] if band else ""
    secno = s["_section"].split(" | ")[0] if (not band and s.get("_section") and title_w is None) else ""
    if (tracker or secno) and title_w is None:         # the section number sits in the top right corner
        title_w = span24(0, 21)[1]                     # ends on a column edge (P7)
    lres = 0.0 if band else CH_logo_reserve()          # client and advisor logos at the top right (chrome.py)
    if not band and BRAND.get("head_reserve"):         # a firm master's own tag or artwork up there
        lres = max(lres, float(BRAND["head_reserve"]))
    if lres:                                           # the title keeps clear of them; the rule stays full width
        title_w = min(title_w or (RIGHT - LEFT), RIGHT - LEFT - lres)
        title_w = max([colx24(i) + CW for i in range(COLS) if colx24(i) + CW <= LEFT + title_w + 1e-6]
                      or [LEFT + 6]) - LEFT                  # ends on a column edge (P7)
        lres_rule = True
    else:
        lres_rule = False
    # always write the full geometry: setting one dimension on an inherited placeholder resets the others
    t.left, t.width = Inches(LEFT), Inches(title_w or (RIGHT - LEFT))
    if band:
        from .template import BAND_H
        t.top, t.height = Inches(0.12), Inches(BAND_H - 0.2)
    else:
        # 0.0.41: one title position on every content slide. The title is bottom-anchored on a fixed foot
        # (SP.TITLE_FOOT), so one- and two-line titles share a baseline, and a slide without a subtitle no longer
        # drops its title 0.28in lower than its neighbours (the jump read as a different template).
        t.top, t.height = Inches(SP.TITLE_TOP), Inches(SP.TITLE_FOOT - SP.TITLE_TOP)
    tf = t.text_frame
    tf.text = ""
    if not band:                                       # the title starts on the body's left edge, not inset from it
        tf.margin_left = 0                             # (the right inset stays: a wide face sets past it)
    title = re.sub(r"\*\*", "", str(s.get("title") or ""))
    if not band and s.get("topic"):                    # 0.0.42: the topic only where the message still fits whole:
        tp_, _sep, msg_ = HS.split_topic(title)        # a title cut to its lead clause to make room for its topic
                                                       # loses the point to keep a label
        if tp_ and tp_.lower() == str(s["topic"]).strip().lower():
            tw_ = title_w or (RIGHT - LEFT)
            if _title_size(title, tw_ * 0.96) is None or _short_title(title, tw_ * 0.96):
                title = msg_
    # 0 keeps a title that does not fit two lines at full size whole (shrunk) instead of cutting it to its lead clause
    short = "" if band or s.get("archetype") == "decision" or os.environ.get("MH_TITLE_CUT", "1") == "0" else _short_title(title, title_w or (RIGHT - LEFT))
    if short:                                          # the cut keeps the takeaway; the full sentence is noted
        NT.qa(s, "title shortened to fit two lines; in full: " + title)
        title = short
    tsize = _title_size(title, title_w or (RIGHT - LEFT))
    if tsize is None:
        ctx.miss(n, "the title", max(3, len(title.split()) // 4))
        tsize = 20
    if band:                                           # white on the band; "Section | message" in two tones
        head, sep, rest = title.partition(" | ")
        if sep and 1 <= len(head.split()) <= 4:
            _rich(tf.paragraphs[0], head + " | ", tsize, TC.ACCENT_3, True, numbers=False, heading=True)
            title = rest
        _rich(tf.paragraphs[0], title, tsize, TC.BACKGROUND_1, True, numbers=False, heading=True)
        if tracker:
            _write(_box(sl, RIGHT - 0.6, 0.12, 0.6, 0.5, "ov_Tracker", MSO_ANCHOR.TOP),
                   [{"text": tracker, "size": 28, "bold": True, "numbers": False, "color": TC.ACCENT_3,
                     "align": PP_ALIGN.RIGHT}])
    else:
        topic, tsep, _msg = HS.split_topic(title) if HS.consulting() else ("", "", title)
        first, second = _balanced(title, (title_w or (RIGHT - LEFT)) * (0.96 if topic else 1) - 0.2, tsize)
        lead_ = f"{topic} {tsep} " if tsep == "|" else f"{topic}{tsep} "
        if topic and first.startswith(lead_):          # 0.0.42: "Topic | message", the topic in the accent colour
            _rich(tf.paragraphs[0], lead_, tsize, TC.ACCENT_1, True, numbers=False, heading=True)
            first = first[len(lead_):]
        _rich(tf.paragraphs[0], first + (" " if second else ""), tsize, TC.TEXT_1, True, numbers=False, heading=True)
        if second:                                     # two balanced lines, never one word left on the second
            tf.paragraphs[0].add_line_break()
            _rich(tf.paragraphs[0], second, tsize, TC.TEXT_1, True, numbers=False, heading=True)
        # never an eyebrow (a small label over the title): the user's standing rule. The section shows as its
        # number in the top right corner only.
        if secno:                                       # the section number, large, on the title's line, right
            ty_ = (t.top + t.height) / 914400            # the title's foot (it sits on its rule)
            _write(_box(sl, RIGHT - 0.9, ty_ - 0.62, 0.9, 0.6, "ov_SectionNo", MSO_ANCHOR.BOTTOM),
                   [{"text": secno, "size": 26, "bold": True, "numbers": False, "color": TC.ACCENT_1,
                     "align": PP_ALIGN.RIGHT, "heading": True}])
    ctx.track(n, s["title"], s.get("title_prov"))
    w = title_w or (RIGHT - LEFT)
    if s.get("subtitle"):                             # one line: 18 pt, stepping down to 14 pt
        sub_t = s["subtitle"]
        one = lambda t, z: _sub_fits(t, z, w)          # noqa: E731
        ssz = next((z for z in (T["sub"], *SUB_SIZES) if one(sub_t, z)), 14)
        if not one(sub_t, ssz):                       # two lines would run up into the title: keep the head of the
            head = None                               # label (the unit): at a colon or dash first, then a comma
            for pat in (r"\.\s", r"\s*(?::|;|\s[–—-]\s)", r"\s*(?:(?<!\d),|,(?!\d)|\s\()"):   # sentence first;
                # never inside a number ($7,500)
                for c in reversed([m.start() for m in re.finditer(pat, sub_t)]):
                    h_ = sub_t[:c].rstrip(" ,;:")
                    if h_.count("(") == h_.count(")") and one(h_, 14):
                        head = h_
                        break
                if head:
                    break
            if head and len(head.split()) >= 2:
                NT.qa(s, "subtitle shortened to one line; in full: " + sub_t)
                sub_t = head
                ssz = next((z for z in (T["sub"], *SUB_SIZES) if one(sub_t, z)), 14)
        shown = sub_t
        if not band and "**" not in sub_t:          # the unit line names its measure in bold: "**Revenue**, EGP
            shown = re.sub(r"^([A-Za-z][^,(:*\d]{2,40}?)(,\s)", r"**\1**\2", sub_t, count=1)
            if shown != sub_t and len(shown.split("**")[1].split()) > 7:
                shown = sub_t   # billion, 2021-2025" (0.0.39)
        _write(_box(sl, LEFT, 1.24 if band else SUB_Y, w, 0.3 if band else 0.33, "role_subtitle_Subtitle",
                    MSO_ANCHOR.BOTTOM), [{"text": shown, "size": min(ssz, 16) if band else ssz, "numbers": False,
                                         "bold": band, "accent": shown == sub_t}])   # the measure: bold, not blue
        if ssz == 14 and _need([{"text": sub_t, "size": 14}], w) > 0.35:
            ctx.miss(n, "the subtitle", max(3, len(sub_t.split()) // 3))
    if not band:                         # the white frame: an accent rule under the title (or its subtitle)
        _rule(sl, LEFT, TITLE_RULE_Y, (RIGHT - LEFT) if title_w is None or secno or lres_rule else w, TC.ACCENT_1, 1.5,
              "TitleRule")
    x = RIGHT - (1.0 if secno else 0.0)                 # tags sit left of the section number
    for k, tag in enumerate(reversed((s.get("tags") or [])[:2] if not sub else [])):
        tw = 0.1 + 0.083 * len(tag)
        x -= tw
        _write(_box(sl, x, 0.06, tw, 0.24, f"ov_Tag{k}"),
               [{"text": tag, "size": T["tag"], "bold": True, "numbers": False, "align": PP_ALIGN.RIGHT}])
        _rule(sl, x, 0.31, tw, TC.TEXT_1, 0.75, f"ov_TagRule{k}")
        x -= 0.3


def _clauses(t: str) -> list[str]:
    """A source line split at "; " and at commas outside parentheses: the places it may be cut whole."""
    out, depth, start = [], 0, 0
    for i, ch in enumerate(t):
        depth += (ch in "([") - (ch in ")]")
        if depth == 0 and ch in ";," and (i + 1 >= len(t) or t[i + 1] == " "):
            out.append(t[start:i + 1])
            start = i + 1
    out.append(t[start:])
    return [c for c in out if c.strip()]


_WORK_WORDS = re.compile(r"(?i),?\s*\b(?:(?:taken |drawn )?(?:from|in|per|according to|see|via)\s+)?(?:the\s+)?"
                         r"(?:project\s+|internal\s+|our\s+|deck\s+)?(?:fact ?base|facts? (?:list|sheet|file|ids?)|"
                         r"dossier|story ?line|story ?board|research notes|provenance(?: map)?)\b")
_WORK_IDS = re.compile(r"\s*[(\[]?\b(?:[FCWO]\d{1,3}|S\d{1,3}[CO]\d{1,3})\b(?:\s*(?:,|;|/|and)\s*"
                       r"(?:[FCWO]\d{1,3}|S\d{1,3}[CO]\d{1,3}))*[)\]]?")


def main_source(slides, brief: str = "") -> str:
    """The deck's own source, named as the report names itself: the clause the slides' source lines use most (with a
    name and a year), else the attached files' names."""
    from collections import Counter
    seen = Counter()
    for s in slides or []:
        src = s.get("source") if isinstance(s, dict) else None
        t = src.get("text") if isinstance(src, dict) else src if isinstance(src, str) else ""
        for c in re.split(r";", re.sub(r"(?i)^\s*sources?\s*:\s*", "", str(t or ""))):
            c = re.sub(r"\s*\(.*$", "", c).strip(" .,'\"")
            if c and not _WORK_WORDS.search(c) and not _WORK_IDS.search(c) and re.search(r"\b(?:19|20)\d\d\b", c) \
                    and re.search(r"\b[A-Z][a-z]+\b.*\b[A-Z][a-z]+", c):
                seen[c] += 1
    if seen:
        return max(seen.items(), key=lambda kv: (kv[1], len(re.findall(r"\b[A-Z][a-z]+", kv[0]))))[0]
    files = re.findall(r"(?m)^--- (.+?) ---$", str(brief or ""))
    return ", ".join(dict.fromkeys(files)) if files else ""


_FILE_EXT = r"(?:pdf|docx?|pptx?|xlsx?|xlsm|csv|tsv|txt|md|json)"
_FILE_TOKEN = re.compile(r"[\w][\w.\-]*\." + _FILE_EXT + r"\b", re.I)
_PAREN_FILE = re.compile(r"\s*\([^()]*" + _FILE_TOKEN.pattern + r"[^()]*\)", re.I)


def _unfile(m) -> str:
    """A bracket that holds a file name: the name goes; any other words in the bracket stay ("(survey of 412 plants;
    report.pdf)" keeps the survey), and an empty bracket goes."""
    rest = _FILE_TOKEN.sub("", m.group(0)[m.group(0).index("(") + 1:-1])
    rest = re.sub(r"^[\s,;:]+|[\s,;:]+$", "", re.sub(r"\s*[,;:]\s*(?=[,;:]|$)", "", rest))
    return f" ({rest})" if re.search(r"[A-Za-z0-9]", rest) else ""
_BARE_FILE = re.compile(r"^\s*[\w][\w.\- ]*\." + _FILE_EXT + r"\s*$", re.I)


def _names_a_report(t: str) -> bool:
    """A source clause that names a report: two or more capitalised words, apart from any file name."""
    return len(re.findall(r"\b[A-Z][a-z]+\b", _PAREN_FILE.sub("", t))) >= 2


def drop_filenames(t: str, main: str = "") -> str:
    """The report's title is known: "Northfield Research, Industry Benchmark Report 2025 (Northfield_PdM_Benchmark_2025.pdf)"
    reads "Northfield Research, Industry Benchmark Report 2025" (Daniel, round 3). A clause that is only a file name
    becomes the deck's main source when there is one. A file name is kept when it is all the source there is."""
    out, hit = [], False
    for c in re.split(r";(?![^()]*\))", str(t or "")):          # at ";" outside brackets
        if _PAREN_FILE.search(c) and _names_a_report(c):
            c, hit = _PAREN_FILE.sub(_unfile, c), True
        elif _BARE_FILE.match(c.strip(" .")) and main and not _BARE_FILE.match(main.strip(" .")):
            c, hit = main, True
        if c.strip():
            out.append(c.strip())
    return "; ".join(out) if hit else str(t or "")


def plain_sources(slides, brief: str = "") -> int:
    """Source lines name the real source, never the working files: "success rates from the project fact base"
    (Daniel, round 2) reads "success rates from <the report>". Fact and calc ids go too. A file name in brackets after
    the report's title goes (round 3). Returns lines changed."""
    main = main_source(slides, brief)
    changed = 0
    for s in slides or []:
        src = s.get("source") if isinstance(s, dict) else None
        if not isinstance(src, dict) or not isinstance(src.get("text"), str):
            continue
        t = src["text"]
        t2 = drop_filenames(t, main)
        if t2 != t:
            src["text"] = t = t2
            changed += 1
        if not (_WORK_WORDS.search(t) or _WORK_IDS.search(t)):
            continue
        out = []
        for c in t.split(";"):
            if _WORK_WORDS.search(c) or _WORK_IDS.search(c):
                c2 = _WORK_IDS.sub("", _WORK_WORDS.sub("", c)).strip(" ,.:")
                if not c2 and len(t.split(";")) > 1:          # a clause that only pointed at the working files
                    continue
                c = (f"{c2} from {main}" if c2 else main) if main else c2
            if c.strip():
                out.append(c.strip())
        src["text"] = "; ".join(dict.fromkeys(out))
        changed += 1
    return changed


def source_blocks(t: str, sw: float) -> list[dict]:
    """The source line as it is drawn: one line (BCG); else one line a point smaller; else two lines; else as many
    whole clauses as fit in two lines, never cut inside a name or a parenthesis and never ending "and others" (a
    truncated "(412 plant managers and others" line: Daniel, 0.0.19)."""
    fits = lambda b, lim: _need(b, sw) <= lim          # noqa: E731
    for size, lim in ((T["src"], 0.2), (T["src"] - 1, 0.19), (T["src"] - 1, 0.33)):
        b = [{"text": t, "size": size, "numbers": False}]
        if fits(b, lim):
            return b
    keep = ""
    for c_ in _clauses(t):
        cand = keep + c_
        if keep and not fits([{"text": cand.rstrip(" ;,"), "size": T["src"] - 1, "numbers": False}], 0.33):
            break
        keep = cand
    return [{"text": keep.rstrip(" ;,"), "size": T["src"] - 1, "numbers": False}]


# a marker the writer typed: "1. ", "1) ", "^1 ", "¹ ", or a lone digit before a capital ("1 Five plants"); never the
# number a note starts with ("19 months is the survey median" lost its "19": Daniel, 0.0.19)
_NOTE_MARK = re.compile(r"^\s*(?:\^\d{1,2}[.):]?|\d{1,2}[.):]|[¹²³⁴⁵⁶⁷⁸⁹]+|\d(?=\s+[A-Z]))\s+(?=\S)")
_NOTE_TAIL = re.compile(r"\s*(?:\^\d{1,2}|[¹²³⁴⁵⁶⁷⁸⁹]+)\s*$")


_META_NOTE = re.compile(r"(?i)not (?:stated|given|provided|available|disclosed|in the (?:sources|facts|evidence))|"
                        r"(?:sources?|facts|evidence) (?:do(?:es)? not|did not|don't) (?:state|say|give|show)|"
                        r"\bis excluded\b|not a stated fact|no (?:external )?source|"
                        # a remark about the slide's own design, not about the subject: the owner's Copilot slide,
                        # 15 Dec 2026, carried "No company logos, colours or brand marks are used on this slide."
                        r"\b(?:logos?|brand(?:ing| marks?| colou?rs?)?|trademarks?)\b[^.]{0,80}\b(?:used|shown|appear)\b"
                        r"[^.]{0,40}\b(?:this|the) (?:slide|page|deck)\b|\b(?:this|the) (?:slide|page) (?:uses|shows) no\b")


def footnote_text(t) -> str:
    """A footnote without the marker the writer typed ("1. ", "^1 ", "¹ ") or a stray one at its end: the footer
    numbers the notes itself."""
    return _NOTE_TAIL.sub("", _NOTE_MARK.sub("", str(t or ""))).strip()


def _notes_h(notes) -> float:
    """Height the footnotes take above the source rule, measured at their size and width (a character count put a
    two-line note at one line, and it ran into the captions under the chart: blind review, three decks)."""
    if not notes:
        return 0.0
    paras = _note_paras([footnote_text(t) or str(t) for t in notes[:NOTE_MAX]], True)
    est = sum(0.155 * max(1, (len(p_["text"]) // 170) + 1) for p_ in paras) + 0.05
    try:
        return max(est, _need(paras, RIGHT - LEFT) + 0.08)
    except Exception:  # noqa: BLE001 - the estimate stands
        return est


NOTE_MAX = 3                     # a third note is kept: a marker on the page never points at a note that was cut


def _note_paras(notes, marked) -> list[dict]:
    """The footnotes as paragraphs, one note per line (run together on one line, two notes read as one statement,
    and a wrapped note as part of the next: blind reviews, real-path decks)."""
    lab = [(f"{i + 1}\u00a0\u00a0{t}" if marked else t) for i, t in enumerate(notes)]   # the number stays with its note
    return [{"text": t, "size": T["note"], "numbers": False, "space_before": 1 if i else 0} for i, t in enumerate(lab)]


def _src_text(v) -> str:
    return str((v.get("text") if isinstance(v, dict) else v) or "").strip().strip(" .;")


def _src_key(t: str) -> str:
    return re.sub(r"\W+", " ", t).strip().lower()


def cite_parts(s: dict, parts: list) -> list:
    """Per-exhibit sources, as Hebbia and the banks set them: a part may carry its own `source`; when the slide draws
    on more than one source, each such part's heading gets a superscript number and the source line lists the
    sources in that order, "Sources: (1) Form 10-K; (2) market data", any source no exhibit names last and unnumbered.
    One source in all: no marks, the plain line. Returns the parts without their source key."""
    s.pop("_cited_source", None)
    out, order = [], []
    for p in parts:
        p = dict(p)
        raw = p.pop("source", None)
        if isinstance(p.get("chart"), dict):
            p["chart"] = {k: v for k, v in p["chart"].items() if k != "source"}
            raw = raw or (parts[len(out)].get("chart") or {}).get("source")
        names = [t for t in ([_src_text(r) for r in raw] if isinstance(raw, list) else [_src_text(raw)]) if t]
        marks = []
        for t in names:
            k = next((i for i, o in enumerate(order) if _src_key(o) == _src_key(t)), None)
            if k is None:
                order.append(t)
                k = len(order) - 1
            marks.append(k + 1)
        if marks:
            p["_cite"] = sorted(set(marks))
        out.append(p)
    whole = re.sub(r"(?i)^\s*sources?\s*:\s*", "", _src_text(s.get("source")))
    rest = [c.strip() for c in re.split(r";(?![^()]*\))", whole) if c.strip()]
    named = {_src_key(c) for o in order for c in [o] + re.split(r";(?![^()]*\))", o)}   # a cited source of two clauses
    rest = [c for c in rest if _src_key(c) not in named]                                # covers both
    if not order or len(order) + len(rest) < 2:            # one source for the page: nothing to tell apart
        for p in out:
            p.pop("_cite", None)
        if order and not whole:
            s["_cited_source"] = order[0]
        return out
    s["_cited_source"] = "Sources: " + "; ".join([f"({i + 1}) {t}" for i, t in enumerate(order)] + rest)
    return out


def _footer(ctx, s, sl, n):
    if CLF.frame():
        return CLF.footer(ctx, s, sl, n)
    _notes_and_source(ctx, s, sl, n)
    _page_marks(ctx, s, sl, n)


def _notes_and_source(ctx, s, sl, n):
    notes = [footnote_text(t) for t in s.get("footnotes") or [] if footnote_text(t)]
    meta = [x for x in notes if _META_NOTE.search(x)]     # notes about what the sources lack are for the presenter
    notes = [x for x in notes if x not in meta][:NOTE_MAX]   # at most three short notes on the page
    if meta:                                          # remarks about the sources: for the checks, not the presenter
        NT.qa(s, "Note about the sources left off the slide: " + " | ".join(meta))
    lc = getattr(ctx, "label_col_notes", None)
    ctx.label_col_notes = None
    if notes and lc:                                  # dense matrix: footnotes in the bottom of the label column
        paras = [{"text": f"{i + 1}.  {t}", "size": T["note"], "numbers": False} for i, t in enumerate(notes)]
        nh = max(0.14 * len(notes), _need(paras, lc[1])) + 0.05
        _write(_box(sl, lc[0], FOOT_RULE_Y - 0.06 - nh, lc[1], nh, "Footnotes", MSO_ANCHOR.BOTTOM), paras)
    elif notes:
        top = getattr(ctx, "notes_top", None) or FOOTNOTE_Y
        ctx.notes_top = None
        marked = re.search(r"\^\d", json.dumps({k: v for k, v in s.items() if k not in ("footnotes", "notes")},
                                                 ensure_ascii=False))   # a numbered note needs its marker on the
        avail = FOOT_RULE_Y - top - 0.03
        paras = _note_paras(notes, bool(marked))      # unmarked notes read as plain notes, never a "1" pointing nowhere
        while len(paras) > 1 and _need(paras, RIGHT - LEFT) > avail + 0.02:   # a layout that kept two lines for
            joined = [dict(paras[0], text="    ".join(p_["text"] for p_ in paras))]   # its notes: side by side
            if _need(joined, RIGHT - LEFT) <= avail + 0.02:                    # when they fit so; else the last
                paras = joined                                                 # note goes to the speaker notes
                break
            NT.moved(s, re.sub(r"^\d+  ", "", paras[-1]["text"]))
            paras = paras[:-1]
        _write(_box(sl, LEFT, top, RIGHT - LEFT, avail, "Footnotes", MSO_ANCHOR.BOTTOM), paras)
    src = s.get("source") or {}
    if s.get("_cited_source"):                        # exhibits that carry their own source: the line numbers them
        src = {"text": s["_cited_source"]}
    if src.get("text"):
        _rule(sl, LEFT, FOOT_RULE_Y, RIGHT - LEFT, TC.TEXT_1, 0.5, "SourceRule")
        from . import amount as AM
        from .common import is_rtl as _rtl
        src = dict(src, text="; ".join(dict.fromkeys(x for x in re.split(r"\s*;\s*", src["text"].strip()) if x)))   # each source once
        t = (src["text"] if re.match(r"(?i)^(sources?|notes?|المصدر|المصادر|ملاحظة|ملاحظات)\s*[:：]", src["text"].strip()) else
             ("المصدر: " if _rtl(src["text"]) else AM.word("source", s.get("lang") or "en")) + src["text"])
        sx, sw = span(0, 9)
        if BRAND.get("footer_left") and BRAND["footer_left"] > sx:   # a firm master's logo in the corner: the
            fl = min([colx24(i) for i in range(COLS) if colx24(i) >= BRAND["footer_left"] - 1e-6] or [sx])
            sw, sx = sw - (fl - sx), fl                               # line starts on the next column (P7)
        if BRAND.get("footer_every") and BRAND.get("footer"):   # a long footer the request spells out: the source
            lx_ = _label_x(BRAND["footer"] + "      00", RIGHT)    # ends a column before it, on the grid
            sw = min(sw, max([colx24(i) + CW for i in range(COLS) if colx24(i) + CW <= lx_ - GUT + 1e-6]
                             or [sx + 2.0]) - sx)
        sb = source_blocks(t, sw)
        if BRAND.get("tracker"):                      # tracker tabs sit under the source line: one line only
            from .chrome import one_line_source
            sb = one_line_source(sb, t, sw)
        if sb[0]["text"] != t:                        # whole clauses kept; what was left out is for the checks
            NT.qa(s, "Source line shortened; the rest: " + t[len(sb[0]["text"]):].strip(" ;,"))
        _write(_box(sl, sx, SRC_Y, sw, 0.17 if BRAND.get("tracker") else 0.34, "Source"), sb)


def _page_marks(ctx, s, sl, n):
    edges = [colx24(i) + CW for i in range(COLS)]
    snap = lambda x: max([e for e in edges if e <= x + 1e-6] or [colx(10)])  # noqa: E731 - box edges on the grid
    right = snap(BRAND["footer_right"] - 0.1) if BRAND.get("footer_right") else RIGHT   # master artwork there
    lw = _logo(sl, right, SRC_Y + 0.01, 0.24, 1.5, "ov_Logo")
    if lw:                                               # the logo carries the name; the page number sits before it
        right = snap(right - lw - 0.1)
        label = f"{n}"
    else:
        firm = "" if BRAND.get("footer_right") else _firm_label(s)
        label = f"{firm}      {n}" if firm else f"{n}"
    from . import chrome as CH                           # the running chrome: marks, header logos, tracker tabs
    x = CH.top_row(ctx, s, sl)
    CH.head_logos(ctx, s, sl)
    CH.tracker(ctx, s, sl)
    for k, tag in enumerate(reversed(getattr(ctx, "stamps", None) or [])):   # the deck's stamp, on every content
        tw = 0.12 + _need_w(tag, T["tag"], True)                               # slide, above the title glyphs
        x -= tw
        _write(_box(sl, x, 0.02, tw, 0.2 if FRAME_TOP else 0.18, f"ov_Tag{k}", MSO_ANCHOR.MIDDLE if FRAME_TOP
                    else MSO_ANCHOR.BOTTOM),
               [{"text": tag, "size": T["tag"], "bold": True, "numbers": False, "align": PP_ALIGN.RIGHT}])
        if not FRAME_TOP:
            _rule(sl, x, 0.21, tw, TC.TEXT_1, 0.75, f"ov_TagRule{k}")
        x -= 0.3 if not FRAME_TOP else 0.12
    if FRAME_TOP and not FRAME["band"]:                 # the deck's frame: a hairline across the top of every content
        _rule(sl, LEFT, 0.12, snap(x - LEFT) if x < RIGHT else RIGHT - LEFT, TC.TEXT_1, 0.75, "FrameTop")
    lx = _label_x(label, right) if BRAND.get("footer_every") else colx(10)   # the whole footer on one line
    if right - lx >= 0.3:
        _write(_box(sl, lx, SRC_Y, right - lx, 0.17 if BRAND.get("tracker") else 0.25, "Firm"),
               [{"text": label, "size": T["src"] + 1, "numbers": False, "align": PP_ALIGN.RIGHT}])
        page_field(sl.shapes[-1])


def page_field(shp) -> None:
    """The number that ends a footer becomes PowerPoint's own slide number, so it stays right when the user moves, adds
    or deletes a slide. It was typed text: a deck reordered by hand kept its old numbers."""
    r = next((r for p in reversed(shp.text_frame.paragraphs) for r in reversed(p.runs) if r.text.strip()), None)
    m = re.fullmatch(r"(.*?)(\d+)\s*", r.text, re.S) if r is not None else None
    if not m:
        return
    el = r._r
    fld = el.makeelement(qn("a:fld"), {"id": "{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}", "type": "slidenum"})
    rpr = el.find(qn("a:rPr"))
    if rpr is not None:
        fld.append(copy.deepcopy(rpr))
    t = fld.makeelement(qn("a:t"), {})
    t.text = m.group(2)
    fld.append(t)
    el.addnext(fld)
    if m.group(1):
        r.text = m.group(1)
    else:
        el.getparent().remove(el)


def _one_line_size(text: str, size: float, width: float, floor: float = 16) -> float:
    """The largest size up to `size` at which a big figure ("19 months", "EUR 3.1m") stays on one line in the heading
    face: a wide face (Georgia) broke "19 months" over its label (Daniel, 0.0.19)."""
    from .common import text_width_in
    f = _font("head", True)
    plain = re.sub(r"\*\*|\^\w+", "", text)
    while size > floor and text_width_in(plain, size, f) > width * 0.95:
        size -= 2
    return size


def _label_x(label: str, right: float) -> float:
    """Left edge of the footer label box: wide enough for the label on one line, on a column edge (P7)."""
    want = right - _need_w(label, T["src"] + 1) - 0.15
    return min(colx(10), max([colx24(i) for i in range(COLS) if colx24(i) <= want] or [LEFT]))


# ------------------------------------------------------------------ charts
def _bubble_drawn(ctx, sl, n, c, x, y, w, h):
    """Native bubble chart (editable data, axes crossing at reference values) with think-cell style labels: a
    collision-free solver picks each label's spot (never over another label, a bubble or the tick labels), and the
    label is the chart's own data label moved there, so it stays attached to its point when the data is edited."""
    pts = c["points"]
    (x0, x1), (y0, y1) = c["x_range"], c["y_range"]
    tick = T["label"]
    title_h = 0.3 if c.get("x_title") else 0.0
    pl, pb = x + 0.55, y + h - 0.32 - title_h             # plot left (after y tick labels), plot bottom (above x ticks)
    pw, ph = x + w - pl - 0.05, pb - y - 0.05
    to = lambda xv, yv: (pl + (xv - x0) / (x1 - x0) * pw, pb - (yv - y0) / (y1 - y0) * ph)
    xc = c.get("x_cross", x0)
    yc = c.get("y_cross", y0)
    ax_x, _ = to(xc, y0)
    _, ax_y = to(x0, yc)
    # one native bubble chart (a scatter: an XY chart with small round markers); its plot area is pinned to the
    # geometry the label solver works in
    scatter = bool(c.get("_scatter"))
    cd = XyChartData() if scatter else BubbleChartData()
    se_ = cd.add_series(c.get("series_name", "items"))
    for p in pts:
        if scatter:
            se_.add_data_point(p["x"], p["y"])
        else:
            se_.add_data_point(p["x"], p["y"], p.get("size", 1))
    h_frame = h - title_h
    gf = sl.shapes.add_chart(XL_CHART_TYPE.XY_SCATTER if scatter else XL_CHART_TYPE.BUBBLE, Inches(x), Inches(y),
                             Inches(w), Inches(h_frame), cd)
    positive_axis_ids(gf.chart)
    gf.name = "Chart"
    ch = gf.chart
    ch.has_legend = False
    ch.has_title = False
    ch.font.size = Pt(tick)
    ch.font.color.theme_color = TC.TEXT_1
    plot = ch.plots[0]
    smax = max(p.get("size", 1) for p in pts)
    dmax = c.get("max_diameter", 0.95)
    if not scatter:
        plot.bubble_scale = int(max(10, min(300, round(dmax / (0.25 * min(pw, ph)) * 100))))
    ser = plot.series[0]
    if scatter:
        from pptx.enum.chart import XL_MARKER_STYLE
        ser.format.line.fill.background()
        ser.marker.style = XL_MARKER_STYLE.CIRCLE
        ser.marker.size = max(4, int(round(dmax * 72)))
        ser.marker.format.fill.solid()                       # the series' marker colour (LibreOffice reads it,
        ser.marker.format.fill.fore_color.theme_color = TC.TEXT_2   # not the points' own)
        ser.marker.format.line.color.theme_color = TC.BACKGROUND_1
    for i, p in enumerate(pts):
        pt = ser.points[i]
        col = TC.ACCENT_1 if p.get("focus") else (TC.ACCENT_5 if p.get("muted") else TC.TEXT_2)
        fmt_ = pt.marker.format if scatter else pt.format
        fmt_.fill.solid()
        fmt_.fill.fore_color.theme_color = col
        fmt_.line.color.theme_color = TC.BACKGROUND_1
        fmt_.line.width = Pt(0.75)
    from .chartforms import nice_step, step_format, _horizontal_ticks
    xm, ym = c.get("x_major") or nice_step(x1 - x0, 6), c.get("y_major") or nice_step(y1 - y0, 6)
    for ax, (lo, hi), major in ((ch.category_axis, (x0, x1), xm), (ch.value_axis, (y0, y1), ym)):
        ax.has_major_gridlines = False
        ax.tick_labels.font.size = Pt(tick)
        ax.tick_labels.number_format = step_format(major)       # 2.5, never 16.4285714285714
        ax.tick_labels.number_format_is_linked = False
        _horizontal_ticks(ax)
        ax.format.line.color.theme_color = TC.TEXT_1
        ax.format.line.width = Pt(0.75)
        ax.tick_label_position = XL_TICK_LABEL_POSITION.LOW
        ax.minimum_scale, ax.maximum_scale, ax.major_unit = lo, hi, major
    # python-pptx's crosses_at is "the value on THIS axis where the other axis crosses" (written on the other axis)
    ch.value_axis.crosses_at = yc                            # the x axis crosses the y axis at y = y_cross
    ch.category_axis.crosses_at = xc
    pa = ch._chartSpace.find(".//" + qn("c:plotArea"))
    lay = pa.find(qn("c:layout"))
    if lay is None:
        lay = pa.makeelement(qn("c:layout"), {})
        pa.insert(0, lay)
    for k_ in list(lay):
        lay.remove(k_)
    ml = lay.makeelement(qn("c:manualLayout"), {})
    for tag, val in (("c:layoutTarget", "inner"), ("c:xMode", "edge"), ("c:yMode", "edge"), ("c:x", (pl - x) / w),
                     ("c:y", (pb - ph - y) / h_frame), ("c:w", pw / w), ("c:h", ph / h_frame)):
        ml.append(ml.makeelement(qn(tag), {"val": f"{val:.5f}" if isinstance(val, float) else val}))
    lay.append(ml)
    occupied = [(pl - 0.1, pb, pw + 0.2, 0.3), (x, y, 0.53, h)]     # tick-label bands
    leaders = []
    circles = []
    for i, p in enumerate(pts):
        cx, cy = to(p["x"], p["y"])
        d = max(0.07, dmax * (p.get("size", 1) / smax) ** 0.5)
        circles.append((cx, cy, d / 2))
    for a in c.get("annotations") or []:
        ax_, ay_ = to(a["x"], a["y"])
        _write(_box(sl, ax_ + 0.06, ay_ - 0.12, 1.0, 0.24, "ov_Annot"),
               [{"text": a["text"], "size": tick, "numbers": False, "line_spacing": 1.1}])
        occupied.append((ax_ + 0.06, ay_ - 0.12, 0.7, 0.24))

    def cost(rect, own, own_ok=False):
        bx, by, bw_, bh_ = rect
        c_ = 0.0
        if bx < x or by < y - 0.05 or bx + bw_ > x + w + 0.1 or by + bh_ > pb:
            c_ += 100
        for k_, (ox, oy, ow, oh) in enumerate(occupied):
            ix = min(bx + bw_, ox + ow) - max(bx, ox)
            iy = min(by + bh_, oy + oh) - max(by, oy)
            if ix > 0 and iy > 0:
                c_ += 150 + ix * iy * 100                         # overlapping text or tick labels: never
        for (sx_, sy_, ex_, ey_) in leaders:                      # never sit on an earlier leader line
            for t in (0.2, 0.4, 0.6, 0.8):
                px_, py_ = sx_ + t * (ex_ - sx_), sy_ + t * (ey_ - sy_)
                if bx < px_ < bx + bw_ and by < py_ < by + bh_:
                    c_ += 20
                    break
        for j, (cx_, cy_, r_) in enumerate(circles):
            if j == own and own_ok:
                continue
            nx, ny = min(max(cx_, bx), bx + bw_), min(max(cy_, by), by + bh_)
            dd = ((nx - cx_) ** 2 + (ny - cy_) ** 2) ** 0.5
            if dd < r_ + 0.03:
                c_ += 60 + (r_ + 0.03 - dd) * 80                   # covering a bubble: very bad
        # crossing an axis line is tolerable but discouraged
        if bx < ax_x < bx + bw_:
            c_ += 3
        if by < ax_y < by + bh_:
            c_ += 3
        return c_
    pts = [dict(p) for p in pts]
    for i in range(len(pts)):                                # coincident points share one label
        for j in range(i + 1, len(pts)):
            if pts[i].get("label") and pts[j].get("label") and abs(circles[i][0] - circles[j][0]) < 0.05 \
                    and abs(circles[i][1] - circles[j][1]) < 0.05:
                keep_, drop_ = (i, j) if circles[i][2] >= circles[j][2] else (j, i)
                short = lambda t: t.split(" and ")[0].split(",")[0] if len(t) > 16 else t
                pts[keep_]["label"] = f"{short(pts[keep_]['label'])} / {short(pts[drop_]['label'])}"
                pts[drop_]["label"] = None
    order = sorted(range(len(pts)), key=lambda i: (not pts[i].get("focus"), -pts[i].get("size", 1)))
    size = tick
    for i in order:
        p = pts[i]
        if not p.get("label"):
            continue
        cx, cy, r = circles[i]
        focus = bool(p.get("focus"))
        best, best_score = None, 1e9
        for size in (tick, tick - 1):
            cand, score = _place(p, i, size, focus, cx, cy, r, circles, occupied, leaders, cost)
            if score < best_score - 0.5:
                best, best_score, used = cand, score, size
            if best_score < 4:
                break
        size = used
        pos, bx, by, lw, lh = best
        if __import__("os").environ.get("FORGE_LABEL_DEBUG"):
            print("LABEL", p["label"][:26], pos, size, round(bx, 2), round(by, 2), "score", round(best_score, 1))
        inside = pos == "c"
        color = TC.ACCENT_1 if focus else (TC.BACKGROUND_1 if inside else TC.TEXT_1)
        lsize = size - (2 if inside else 0)
        words, lines_, cur = p["label"].split(), [], ""
        for wd in words:                                   # the solver's line breaks, kept in the native label
            trial = (cur + " " + wd).strip()
            if cur and _need_w(trial, lsize, focus) > lw - 0.16 + 1e-6:
                lines_.append(cur)
                cur = wd
            else:
                cur = trial
        lines_.append(cur)
        dl = ser.points[i].data_label
        dl.has_text_frame = True
        tf_ = dl.text_frame
        for li, line in enumerate(lines_):
            para = tf_.paragraphs[0] if li == 0 else tf_.add_paragraph()
            para.alignment = PP_ALIGN.CENTER
            _rich(para, line, lsize, color, focus, numbers=False)
        bp_ = tf_._txBody.find(qn("a:bodyPr"))
        if bp_ is not None:
            bp_.set("wrap", "none")                         # the solver's line breaks are final: no re-wrapping
        dl.position = XL_LABEL_POSITION.CENTER
        dLbl = dl._dLbl
        lay_ = dLbl.find(qn("c:layout"))
        if lay_ is None:
            lay_ = dLbl.makeelement(qn("c:layout"), {})
            dLbl.insert(1, lay_)
        for k_ in list(lay_):
            lay_.remove(k_)
        mlx = lay_.makeelement(qn("c:manualLayout"), {})
        mlx.append(mlx.makeelement(qn("c:x"), {"val": f"{(bx + lw / 2 - cx) / w:.5f}"}))
        mlx.append(mlx.makeelement(qn("c:y"), {"val": f"{(by + lh / 2 - cy) / h_frame:.5f}"}))
        lay_.append(mlx)
        occupied.append((bx, by, lw, lh))
    if c.get("x_title"):                                   # below the chart frame, not laid over it
        xl_ = max([colx24(i) for i in range(COLS) if colx24(i) <= x + w - 3.2] or [x])    # on the grid (P7)
        _write(_box(sl, xl_, y + h_frame + 0.02, x + w - xl_, 0.26, "XTitle"),
               [{"text": c["x_title"], "size": tick, "numbers": False, "align": PP_ALIGN.RIGHT}])
    data = "; ".join(f"{p.get('label') or 'point'}: x={p['x']}, y={p['y']}, size={p.get('size', 1)}" for p in pts)
    _alt(gf, f"Bubble chart. {data}"[:900])
    return gf


def _place(p, i, size, focus, cx, cy, r, circles, occupied, leaders, cost):
    """Best label rectangle for point i at `size`: returns ((pos, x, y, w, h), score)."""
    one = _need_w(p["label"], size, focus) + 0.16
    words = p["label"].split()
    longest = max(_need_w(wd, size, focus) for wd in words) + 0.16
    cands = []
    inner = _need_w(p["label"], size - 2, focus)              # inside label, two points smaller, white
    if inner < 2 * r * 0.95 and (size - 2) * 1.3 / 72 < r:
        cands.append(("c", cx - r, cy - (size - 1) * 0.65 / 72 - 0.03, 2 * r, (size - 1) * 1.3 / 72 + 0.06))
    for lw in sorted({min(one, 2.4), max(longest, min(one / 2 + 0.35, 2.4)), max(longest, min(one / 3 + 0.4, 2.4))}):
        lines = 1 if lw >= one - 0.01 else (2 if lw >= one / 2 + 0.2 else 3)
        lh = lines * _pitch(size, 1.1) / 72 + 0.06
        for k in range(-30, 21):                      # grid search around the bubble: nearest free spot wins
            for m in range(-16, 17):
                bx_, by_ = cx + k * 0.1, cy + m * 0.08 - lh / 2
                if bx_ < cx < bx_ + lw and by_ < cy < by_ + lh:
                    continue
                pos = "r" if bx_ >= cx else ("l" if bx_ + lw <= cx else ("a" if by_ < cy else "b"))
                cands.append((pos, bx_, by_, lw, lh))

    def dist(cd):
        _, bx_, by_, lw_, lh_ = cd
        nx, ny = min(max(cx, bx_), bx_ + lw_), min(max(cy, by_), by_ + lh_)
        return max(0.0, ((nx - cx) ** 2 + (ny - cy) ** 2) ** 0.5 - r)
    def crossing(cd):
        """Leader from the bubble to the label: penalise passing through other bubbles or labels."""
        _, bx_, by_, lw_, lh_ = cd
        if dist(cd) <= 0.15:
            return 0.0
        ex, ey = min(max(cx, bx_), bx_ + lw_), min(max(cy, by_), by_ + lh_)
        pen = 0.0
        vx, vy = ex - cx, ey - cy
        L = vx * vx + vy * vy or 1
        for j, (qx, qy, qr) in enumerate(circles):
            if j == i:
                continue
            t = max(0.0, min(1.0, ((qx - cx) * vx + (qy - cy) * vy) / L))
            if ((cx + t * vx - qx) ** 2 + (cy + t * vy - qy) ** 2) ** 0.5 < qr:
                pen += 8
        for (ax_, ay_, bx_, by_) in leaders:                  # leaders never cross each other
            d1 = (bx_ - ax_) * (cy - ay_) - (by_ - ay_) * (cx - ax_)
            d2 = (bx_ - ax_) * (ey - ay_) - (by_ - ay_) * (ex - ax_)
            d3 = (ex - cx) * (ay_ - cy) - (ey - cy) * (ax_ - cx)
            d4 = (ex - cx) * (by_ - cy) - (ey - cy) * (bx_ - cx)
            if d1 * d2 < 0 and d3 * d4 < 0:
                pen += 25
        for (ox, oy, ow, oh) in occupied[2:]:                # other labels
            for t in (0.25, 0.5, 0.75):
                px_, py_ = cx + t * vx, cy + t * vy
                if ox < px_ < ox + ow and oy < py_ < oy + oh:
                    pen += 8
                    break
        return pen
    def ambiguous(cd):
        _, bx_, by_, lw_, lh_ = cd
        if cd[0] == "c":
            return 0.0
        mine = dist(cd)
        for j, (qx, qy, qr) in enumerate(circles):
            if j == i or (abs(qx - cx) < 0.05 and abs(qy - cy) < 0.05):
                continue
            nx, ny = min(max(qx, bx_), bx_ + lw_), min(max(qy, by_), by_ + lh_)
            if max(0.0, ((nx - qx) ** 2 + (ny - qy) ** 2) ** 0.5 - qr) < mine + 0.1:
                return 25.0
        return 0.0
    best = min(cands, key=lambda cd: cost(cd[1:], i, cd[0] == "c") + 6 * dist(cd) + crossing(cd) + ambiguous(cd)
               + (0.0 if cd[0] == "c" else 0.05))
    score = cost(best[1:], i, best[0] == "c") + 6 * dist(best) + crossing(best) + ambiguous(best)
    return best, score


def _need_w(text, size, bold=False) -> float:
    from .common import text_width_in
    f = _font("body", bold)
    return text_width_in(re.sub(r"\*\*|\^\w+", "", text), size, f)


_KIND = {"bar": XL_CHART_TYPE.BAR_CLUSTERED, "column": XL_CHART_TYPE.COLUMN_CLUSTERED,
         "stacked_column": XL_CHART_TYPE.COLUMN_STACKED, "stacked_bar": XL_CHART_TYPE.BAR_STACKED,
         "line": XL_CHART_TYPE.LINE_MARKERS, "waterfall": XL_CHART_TYPE.COLUMN_STACKED}


BAR_SLOT_MAX = 0.62        # in per category for horizontal bars: bars stay about 0.4in thick, never slabs
BAR_SLOT_FEW = 0.85        # up to five bars on a page of their own: the chart ended at 60% of the body


def _bar_slot(ncat, h) -> float:
    return BAR_SLOT_FEW if ncat <= 5 and h > 4 else BAR_SLOT_MAX


def _chart_box(kind, ncat, nser, x, y, w, h):
    """Size the chart frame to its data: a 3-bar chart is not stretched into slabs across the slide."""
    per = 1 + 0.45 * (max(1, nser) - 1)
    legend = 0.35 if nser > 1 else 0
    if kind in ("bar", "stacked_bar", "pct_stacked_bar"):
        h = min(h, ncat * _bar_slot(ncat, h) * (per if kind == "bar" else 1) + 0.45 + legend)
    return x, y, w, h


def _cats_fit(cats, w: float) -> bool:
    """Do the category names of a column chart fit under their columns, wrapped in at most three lines, each word whole?
    When they do not, the axis tilts them to 45 degrees (Daniel, round 3: slides 6 and 8)."""
    n = max(1, len(cats))
    per_line = max(3.0, (w / n - 0.08) / (T["label"] * 0.52 / 72))      # characters across one slot
    for cat in cats:
        t = str(cat)
        if max((len(wd) for wd in t.split()), default=0) > per_line or len(t) > 3 * per_line:
            return False
    return True


def _bar_label_size(cats, w: float, h: float) -> int:
    """Category label size for a horizontal bar chart: the largest (12 down to 9 pt) at which every label, wrapped
    to the label column (about a fifth of the chart's width in LibreOffice and PowerPoint alike), fits its row. A
    label taller than its row is hidden by the renderer, every second one on the Harbor stress chart (0.0.40)."""
    import math
    n = max(1, len(cats))
    pitch = h * 0.85 * 72 / n                             # pt per category row
    longest = max((len(str(c)) for c in cats), default=0)
    for s in range(int(T["label"]), 8, -1):
        lines = max(1, math.ceil(longest * s * 0.5 / (0.2 * w * 72)))
        if pitch >= (1.2 * lines + 0.3) * s:
            return s
    return 9


def _flat_labels(axis) -> None:
    """The category labels are set horizontal: PowerPoint and LibreOffice wrap them instead of tilting them."""
    try:
        tx = axis._element.find(qn("c:txPr"))
        bp = tx.find(qn("a:bodyPr")) if tx is not None else None
        if bp is not None:
            bp.set("rot", "0")
            bp.set("vert", "horz")
    except Exception:  # noqa: BLE001, S110 - styling only
        pass


def _stands_up(kind, cats) -> bool:
    """A few bars read better as columns standing up, full height (labels wrap under them)."""
    return kind == "bar" and (len(cats) <= 5 and max((len(str(v)) for v in cats), default=0) <= 22
                              or len(cats) <= 4 and max((len(str(v)) for v in cats), default=0) <= 34)


def chart_natural_h(c: dict, w: float) -> float | None:
    """The height a chart's data sets (horizontal bars: one slot per category; a football field: one row per
    method), or None for charts that take the height they are given (columns, lines, waterfalls)."""
    kind = c.get("kind", "column")
    cats = c.get("categories") or []
    nser = len(c.get("series") or [])
    if kind == "range":
        return 0.42 + 0.34 + 0.7 * max(1, len(cats))
    if kind in ("bar", "stacked_bar", "pct_stacked_bar") and not _stands_up(kind, cats):
        return _chart_box(kind, len(cats), nser, 0, 0, w, 99.0)[3]
    if kind == "tornado":
        return 0.45 + BAR_SLOT_MAX * max(1, len(cats))
    return None


def _gap_for(kind, ncat, nser, w, h):
    """Gap width (% of a bar) that keeps columns at most ~0.95in and bars ~0.45in thick inside a full frame."""
    clustered = kind in ("bar", "column")
    dim = (h if kind in ("bar", "stacked_bar", "pct_stacked_bar") else w) * 0.85
    slot = dim / max(1, ncat)
    cap = 0.38 if kind in ("bar", "stacked_bar", "pct_stacked_bar") else 0.7   # slim bars, as in a hand-made exhibit
    group = cap * (max(1, nser) if clustered else 1)
    return int(max(50, min(400, (slot / group - 1) * 100)))


RANGE_PLOT = (0.30, 0.10, 0.66, 0.84)                 # football field: room for method names on the left
OVERLAY = "ov_"                                        # rules.yaml layout.overlap_declare_prefix: placed by the data


def fmt_value(v: float, unit: str = "", decimals: int | None = None) -> str:
    """Banker number style: $24.37, 12.5x, 38.0%, (4.2) for negatives; NM for None."""
    if v is None:
        return "NM"
    u = (unit or "").strip()
    d = decimals if decimals is not None else (2 if u in ("$", "$/sh") else 1)
    body = f"{abs(v):,.{d}f}"
    if u in ("$", "$/sh", "$m", "$mm", "$bn"):
        body = "$" + body + {"$m": "m", "$mm": "mm", "$bn": "bn"}.get(u, "")
    elif re.fullmatch(r"[$€£]\s?(?:M|B|K|bn|k)", u):          # "$M" reads "$1,180M", never "1,180 $M"
        body = u[0] + body + u[1:].strip()
    elif u in ("x", "%"):
        body += u
    elif u:
        body += " " + u
    return f"({body})" if v < 0 else body


def _nice_bounds(lo: float, hi: float) -> tuple[float, float]:
    import math
    span_ = max(hi - lo, abs(hi) * 0.05, 1e-9)
    step = 10 ** math.floor(math.log10(span_ / 4))
    for m in (1, 2, 2.5, 5, 10):
        if span_ / (step * m) <= 6:
            step *= m
            break
    a = math.floor((lo - 0.12 * span_) / step) * step
    b = math.ceil((hi + 0.12 * span_) / step) * step
    return (max(0.0, a) if lo >= 0 else a), b


def _range_chart(ctx, sl, n, c, x, y, w, h, name="FootballField"):
    """Football field, drawn the banker's way: one floating bar per method (low to high) as a native stacked bar
    chart (editable), methods sorted by their midpoint (highest first), the low and high written at the bar ends, a
    value axis with ticks under the bars, and every reference price (offer, current price) as a labelled vertical
    line. The axis spans every value, markers included. Returns the frame; its drawn height is `gf.drawn_h`."""
    refs = [j for j, cat in enumerate(c["categories"]) if REF_ROW.search(str(cat))]
    # market references (52-week range, analyst targets) sit on top in the order given, in grey, apart from the
    # valuation methods under them: a banker's football field, not one list sorted through both
    order = refs + sorted((j for j in range(len(c["categories"])) if j not in refs),
                          key=lambda j: -(float(c["series"][0]["values"][j]) + float(c["series"][1]["values"][j])))
    cats = [str(c["categories"][j]) for j in order]
    lows = [float(c["series"][0]["values"][j]) for j in order]
    highs = [float(c["series"][1]["values"][j]) for j in order]
    unit, dec = c.get("unit", "$"), c.get("decimals")
    marks = range_markers(c)
    pts = lows + highs + [m["value"] for m in marks]
    amin, amax = _nice_bounds(min(pts), max(pts))
    head = 0.42 if marks else 0.1                              # marker labels above the bars
    axis = 0.34                                                # tick labels under them
    slot = max(0.5, min(0.85, (h - head - axis) / max(1, len(cats))))
    ph = slot * len(cats)
    h = head + ph + axis
    lab_w = max(_need_w(t, T["label"]) for t in cats) + 0.25   # method names on the left
    px0 = max(0.18, min(0.42, lab_w / w))
    plot = (px0, head / h, 0.97 - px0 - 0.03, ph / h)
    cd = CategoryChartData()
    cd.categories = cats
    minw = 0.012 * (amax - amin)                               # a point estimate is a thin bar, never an empty one
    cd.add_series("Low", [lo - minw / 2 if hi - lo < minw else lo for lo, hi in zip(lows, highs)])
    cd.add_series("Range", [max(hi - lo, minw) for lo, hi in zip(lows, highs)])
    gf = sl.shapes.add_chart(XL_CHART_TYPE.BAR_STACKED, Inches(x), Inches(y), Inches(w), Inches(h), cd)
    positive_axis_ids(gf.chart)
    gf.name = name
    ch = gf.chart
    ch.has_title = False
    ch.has_legend = False
    ch.font.size = Pt(T["label"])
    ch.font.color.theme_color = TC.TEXT_1
    pa = ch._chartSpace.find(".//" + qn("c:plotArea"))
    lay = pa.find(qn("c:layout"))
    if lay is None:
        lay = pa.makeelement(qn("c:layout"), {})
        pa.insert(0, lay)
    for e in list(lay):
        lay.remove(e)
    ml = lay.makeelement(qn("c:manualLayout"), {})
    for tag, val in (("c:layoutTarget", "inner"), ("c:xMode", "edge"), ("c:yMode", "edge"), ("c:x", round(plot[0], 4)),
                     ("c:y", round(plot[1], 4)), ("c:w", round(plot[2], 4)), ("c:h", round(plot[3], 4))):
        ml.append(ml.makeelement(qn(tag), {"val": str(val)}))
    lay.append(ml)
    pl = ch.plots[0]
    pl.gap_width = 60
    pl.overlap = 100
    va, ca = ch.value_axis, ch.category_axis
    va.minimum_scale, va.maximum_scale = amin, amax
    va.has_major_gridlines = True                              # faint verticals: values read against the axis
    grey = c.get("_context_color") or TC.ACCENT_5             # a company template names its own neutral slot
    va.major_gridlines.format.line.color.theme_color = grey
    va.major_gridlines.format.line.width = Pt(0.5)
    va.visible = True
    va.tick_labels.number_format = ('"$"#,##0' if str(unit).startswith("$") else "#,##0") + \
        {"x": '"x"', "%": '"%"'}.get(str(unit), "")
    va.tick_labels.number_format_is_linked = False
    va.tick_label_position = XL_TICK_LABEL_POSITION.NONE    # the bars carry their values; ticks would meet the
    va.format.line.fill.background()                        # marker labels above the plot
    ca.reverse_order = True
    ca.tick_labels.font.size = Pt(T["label"])
    ca.format.line.color.theme_color = TC.TEXT_1
    base, rng = pl.series
    base.format.fill.background()
    base.format.line.fill.background()
    rng.format.fill.solid()
    rng.format.fill.fore_color.theme_color = TC.ACCENT_4
    hl = {str(v) for v in c.get("highlight_categories") or []}
    for j, cat in enumerate(cats):
        if cat in hl or REF_ROW.search(cat):
            f = rng.points[j].format
            f.fill.solid()
            f.fill.fore_color.theme_color = TC.ACCENT_3 if cat in hl else grey
    px = lambda v: x + w * (plot[0] + plot[2] * (v - amin) / (amax - amin))  # noqa: E731
    top = y + head
    band = ph / len(cats)
    pre = OVERLAY                                              # data-placed labels: exempt from the grid snap
    placed = []                                                # marker labels, staggered when they would touch
    mxs = []                                                   # marker x positions: bar labels keep clear of them
    for k, mk in enumerate(sorted(marks, key=lambda m: m["value"])):
        mx = px(mk["value"])
        mxs.append(mx)
        val = fmt_value(mk["value"], unit, dec)
        shown = re.sub(r"[^\d.]", "", val).rstrip(".")
        name_ = mk["label"] or "Reference"
        lab = name_ if (shown and shown in re.sub(r"[^\d.]", "", name_)) or re.search(r"[$€£]\s?\d|\d\s?(?:x|%|bp|[MBK])\b", name_) \
            else f"{name_}: {val}"     # never "$48: $48", nor "Guide $1.1B to $1.3B: $1,200M" (the label has its figure)
        tw = _need_w(lab, T["label"], True) + 0.12
        row = 0 if not placed or all(abs(mx - p_) > (tw + w_) / 2 + 0.05 for p_, w_, r_ in placed if r_ == 0) else 1
        placed.append((mx, tw, row))
        ly = y + (0.0 if row else 0.2) if head > 0.3 else y
        lx = min(max(mx - tw / 2, x), x + w - tw)
        lab_h = max(0.2, _need([{"text": lab, "size": T["label"], "bold": True}], max(tw - 0.1, 0.3)) - 0.05)
        _write(_box(sl, lx, ly + 0.2 - lab_h, tw, lab_h, f"{pre}MarkerLabel{k + 1}", MSO_ANCHOR.BOTTOM),
               [{"text": lab, "size": T["label"], "bold": True, "align": PP_ALIGN.CENTER, "numbers": False,
                 "color": TC.ACCENT_1 if k == len(marks) - 1 else TC.TEXT_1}], ctx, n)
        ctx.track(n, lab, mk.get("prov") or c.get("prov"))
        ln = sl.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(mx), Inches(ly + 0.21), Inches(mx),
                                     Inches(top + ph + 0.02))
        ln.name = f"{pre}Marker{k + 1}"
        ln.line.color.theme_color = TC.ACCENT_1 if k == len(marks) - 1 else TC.TEXT_1
        ln.line.width = Pt(1.5)
        ln.line.dash_style = 4                                 # dash

    def label(xx, cy, txt, name, right):
        tw = _need_w(txt, T["label"]) + 0.1                    # as wide as its text, opaque: the marker runs behind
        lx = xx - tw if right else xx
        for _ in mxs:                                          # a reference line through the figure: step the
            hit = [m_ for m_ in mxs if lx - 0.1 < m_ < lx + tw + 0.1]     # label past it, away from its bar (a line
            # just beside the figure reads as touching it: blind MD review, $309 against an analyst mean of $308)
            if not hit:
                break
            lx = (min(hit) - 0.09 - tw) if right else (max(hit) + 0.09)
        bx = _box(sl, lx, cy - 0.12, tw, 0.24, name, MSO_ANCHOR.MIDDLE)
        bx.fill.solid()
        bx.fill.fore_color.theme_color = TC.BACKGROUND_1
        _write(bx, [{"text": txt, "size": T["label"], "align": PP_ALIGN.RIGHT if right else PP_ALIGN.LEFT,
                     "numbers": False}], ctx, n)
        ctx.track(n, txt, c.get("prov"))                       # the bar ends keep the chart's sources (P13)
    for j, (lo, hi) in enumerate(zip(lows, highs)):
        cy = top + band * (j + 0.5)
        if abs(hi - lo) < 1e-12:                               # one figure, once, beside the bar
            label(px(hi) + 0.04, cy, fmt_value(hi, unit, dec), f"{pre}RangeHigh{j + 1}", False)
            continue
        label(px(lo) - 0.04, cy, fmt_value(lo, unit, dec), f"{pre}RangeLow{j + 1}", True)
        label(px(hi) + 0.04, cy, fmt_value(hi, unit, dec), f"{pre}RangeHigh{j + 1}", False)
    _alt(gf, c.get("alt") or "Valuation ranges by method (football field)"
         + (f"; {', '.join(m['label'] for m in marks)} marked" if marks else ""))
    gf.drawn_h = h
    return gf


def _decimals(vals) -> int:
    """Decimals the data needs (0, 1 or 2): 12 -> 0, 12.5 -> 1, 0.25 -> 2."""
    for d in (0, 1):
        if all(abs(v - round(v, d)) < 1e-9 for v in vals):
            return d
    return 2


def _wf_totals(vals: list) -> tuple[set, float]:
    """Which bars of a bridge are totals: the start, the end, and any middle value equal to the running total there
    (a subtotal such as free cash flow between operating cash flow and its uses). Returns (indices, running total
    before the end bar)."""
    tot, run = {0, len(vals) - 1}, float(vals[0]) if vals else 0.0
    for i in range(1, len(vals) - 1):
        v = float(vals[i])
        if abs(v - run) <= max(0.015 * abs(run), 0.05) and abs(v) > 1e-9:
            tot.add(i)                                      # a subtotal: drawn from zero, not added again
        else:
            run += v
    return tot, run


def _wf_connectors(ch, sl, vals, spans, x, y, w, h, room: float = 0.0) -> dict | None:
    """think-cell's bridge: a thin line at the running total from each bar to the next, so a step reads as the
    move between two totals (a floating step with no connector read as unfinished: blind review). The plot area is
    fixed so each bar's place is known; only for bridges that stay above zero. room: inches kept free above the
    highest bar (a difference bracket over the bridge). Returns the plot geometry, or None."""
    ends = [e for sp in spans for e in sp]
    if not ends or min(ends) < 0 or len(vals) < 2:
        return None
    va = ch.value_axis
    M = max(ends) * 1.1 or 1.0
    if room and max(ends) > 0:
        M = max(M, max(ends) / max(0.35, 1 - room / (h * PLOT_FR[3])))
    L = _bridge_floor(vals, spans)
    if L:                                                 # 0.0.41: small steps between large totals: the axis starts
        M = L + (M - L) * 1.05                            # near the lowest level, the totals carry a break mark
    va.minimum_scale, va.maximum_scale = L, M
    pa = ch._chartSpace.find(".//" + qn("c:plotArea"))
    lay = pa.find(qn("c:layout"))
    if lay is None:
        lay = pa.makeelement(qn("c:layout"), {})
        pa.insert(0, lay)
    for e in list(lay):
        lay.remove(e)
    ml = lay.makeelement(qn("c:manualLayout"), {})
    for tag, val in (("c:layoutTarget", "inner"), ("c:xMode", "edge"), ("c:yMode", "edge"), ("c:x", PLOT_FR[0]),
                     ("c:y", PLOT_FR[1]), ("c:w", PLOT_FR[2]), ("c:h", PLOT_FR[3])):
        ml.append(ml.makeelement(qn(tag), {"val": str(val)}))
    lay.append(ml)
    px, py, pw, ph = x + w * PLOT_FR[0], y + h * PLOT_FR[1], w * PLOT_FR[2], h * PLOT_FR[3]
    k = len(vals)
    band = pw / k
    gap = (ch.plots[0].gap_width or 60) / 100
    half = band / (1 + gap) / 2
    totals, _ = _wf_totals(vals)
    run = []
    r = 0.0
    for j, v in enumerate(vals):
        r = v if j in totals else r + v
        run.append(r)
    D = M - L
    for j in range(k - 1):
        yy = py + ph * (1 - (run[j] - L) / D)
        x0, x1 = px + band * (j + 0.5) + half, px + band * (j + 1.5) - half
        ln = sl.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x0), Inches(yy), Inches(x1), Inches(yy))
        ln.name = f"ov_BridgeLine{j + 1}"
        ln.line.color.theme_color = TC.TEXT_1
        ln.line.width = Pt(1.0)                           # visible: faint connectors read as unfinished
    if L:                                                 # the break: two white strokes across each total's foot
        for j in totals:
            if vals[j] > L:
                bx, by_ = px + band * (j + 0.5), py + ph * 0.9
                for q, dy in enumerate((0.0, 0.07)):
                    br = sl.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(bx - half - 0.04),
                                                 Inches(by_ + dy + 0.04), Inches(bx + half + 0.04),
                                                 Inches(by_ + dy - 0.04))
                    br.name = f"ov_BridgeBreak{j + 1}_{q + 1}"
                    br.line.color.theme_color = TC.BACKGROUND_1
                    br.line.width = Pt(2.25)
    return {"px": px, "py": py, "pw": pw, "ph": ph, "M": D, "band": band, "half": half, "run": run, "floor": L,
            "y": lambda v: py + ph * (1 - (v - L) / D), "cx": lambda j: px + band * (j + 0.5)}


def _bridge_floor(vals, spans) -> float:
    """Where a bridge's axis starts: 0, or, when every level is positive and the steps span under a third of the
    largest total, a round number (a whole multiple of its power of ten) under the lowest level, so a +0.4 step between totals of 43 and 48 is a bar and not
    a hairline. MH_BRIDGE_ZOOM=0 keeps zero."""
    import math
    if os.environ.get("MH_BRIDGE_ZOOM", "1") == "0":
        return 0.0
    totals, _ = _wf_totals(vals)
    steps = [sp for j, sp in enumerate(spans) if j not in totals]
    if not totals or not steps or min(e for sp in spans for e in sp) < 0:
        return 0.0
    top = max(e for sp in spans for e in sp)
    low = min(lo for lo, hi in steps)
    reach = top - low
    if top <= 0 or reach <= 0 or reach > top / 3 or low <= 0:
        return 0.0
    want = low - max(1.5 * reach, 0.1 * top)
    if want <= 0:
        return 0.0
    mag = 10 ** math.floor(math.log10(want))
    return float(math.floor(want / mag) * mag)


WF_GAP_MAX = 80       # widest gap (% of a bar) on a bridge: bars wide enough to carry their value inside
WF_LABEL_MIN = 0.27   # a bar shorter than this (inches) carries its label outside it: "-6" inside a 0.1 in bar
                      # crossed both its edges (p3 battery waterfall)


def wf_label(v, num, total, money=False) -> str:
    """A bridge bar's label: a total as its value, a step signed (+4 / \u22128). On a money bridge a fall is in
    parentheses, the banker's way: (310), and a rise carries no plus sign."""
    if money:
        return f"({num})" if v < 0 else num
    return ("\u2212" + num if v < 0 else num) if total else ("+" if v >= 0 else "\u2212") + num


def _step_sfx(usfx: str, total: bool) -> str:
    """A bridge of a rate moves in points: 58% to 61% is a step of +3 pp, not +3% (0.0.40, a margin bridge)."""
    return " pp" if usfx == "%" and not total else usfx


def _wf_outside_labels(ctx, sl, n, plot, G, vals, spans, dec, usfx, prov, money=False) -> list:
    """Steps (and totals) too short or too narrow for their label inside: the label sits just above a rise and just below a fall, in text
    colour, and the bar's own label is removed. Returns the (x0, y0, x1, y1) of the labels placed."""
    from .chartforms import _txt_w
    totals, _ = _wf_totals(vals)
    _, above, below = plot.series
    placed = []
    for j, v in enumerate(vals):
        lo, hi = spans[j]
        num = f"{abs(v):,.{dec}f}{_step_sfx(usfx, j in totals)}"
        txt = wf_label(v, num, j in totals, money)
        short = (hi - lo) / G["M"] * G["ph"] < WF_LABEL_MIN
        narrow = _txt_w(txt, T["label"]) + 0.08 > 2 * G["half"]   # wider than its bar: cut at both edges
        if not (short or narrow):
            continue
        for se in (above, below):
            dl = se.points[j].data_label._get_or_add_dLbl()
            for e in [e for e in dl if not e.tag.endswith("}idx")]:
                dl.remove(e)                               # <c:dLbl><c:idx/><c:delete val="1"/>: no label here
            dl.append(dl.makeelement(qn("c:delete"), {"val": "1"}))
        tw = max(2 * G["half"], _txt_w(txt, T["label"]) + 0.12)
        yy = G["y"](hi) - 0.27 if v >= 0 else G["y"](lo) + 0.03
        tb = _box(sl, G["cx"](j) - tw / 2, yy, tw, 0.24, f"ov_BridgeLabel{j + 1}",
                  MSO_ANCHOR.BOTTOM if v >= 0 else MSO_ANCHOR.TOP)
        tb.text_frame.word_wrap = False
        _write(tb, [{"text": txt, "size": T["label"], "numbers": False, "color": TC.TEXT_1,
                     "align": PP_ALIGN.CENTER, "line_spacing": 1.0}])
        ctx.track(n, txt, prov)
        placed.append((G["cx"](j) - tw / 2, yy, G["cx"](j) + tw / 2, yy + 0.24))
    return placed


def _words_of(o) -> str:
    """Every string in a slide spec (title, points, so-whats, part texts), for checks on what the slide says."""
    if isinstance(o, str):
        return o
    if isinstance(o, dict):
        return " ".join(_words_of(v) for k, v in o.items() if k not in ("prov", "id", "node", "archetype"))
    if isinstance(o, list):
        return " ".join(_words_of(v) for v in o)
    return ""


def _wf_delta(ctx, sl, n, c, G, vals, dec, usfx, labels, prov) -> None:
    """The total change over the bridge, think-cell's difference arrow: a leg up from the start total, a run over
    every bar and label between, a leg down with its head onto the end total, and the change in a white pill on the
    run ("+25%", or the label given). Without it the reply said "a bracket now spans the two revenue bars" over a
    slide that had none (p3 battery)."""
    from . import chartforms as CF
    ds = [d for d in ([c["delta"]] if isinstance(c.get("delta"), dict) else []) + CF._as_list(c.get("deltas"))
          if isinstance(d, dict)]
    brs = [b for b in CF._as_list(c.get("brackets")) if isinstance(b, dict)]
    if not ds and not brs:
        return
    # a bracket on a bridge is its change between two bars ("add a percentage bracket for the total change" came
    # back as brackets, which a waterfall did not draw, and the reply said it was there: p3 battery)
    d, arrow = (ds[0], True) if ds else (brs[0], False)
    cats = [str(v) for v in c["categories"]]
    j0 = CF._cat_index(cats, d.get("from", 0))
    j1 = CF._cat_index(cats, d.get("to", len(cats) - 1))
    if j0 is None or j1 is None or j0 == j1:
        c.setdefault("_notes", []).append("the bridge's difference arrow needs two different bars")
        return
    j0, j1 = min(j0, j1), max(j0, j1)
    a, b = G["run"][j0], G["run"][j1]
    fmt = str(d.get("format") or "pct").lower()
    if str(c.get("unit") or "").strip() == "%" and fmt in ("pct", "multiple"):
        fmt = "abs"                                       # a change of a rate is in points, not a % of a %
    lab = _txt(d.get("label") or "") or CF.delta_label(a, b, fmt, dec, usfx, str(c.get("unit") or ""),
                                                                 getattr(ctx, "slide_words", None) or "")
    tops = [G["y"](max(G["run"][j], G["run"][j - 1] if j else 0)) for j in range(j0, j1 + 1)]
    tops += [y0 for x0, y0, x1, y1 in labels if G["cx"](j0) - G["half"] <= (x0 + x1) / 2 <= G["cx"](j1) + G["half"]]
    yr = min(tops) - 0.32
    x0, x1 = G["cx"](j0), G["cx"](j1)
    ya, yb = G["y"](a) - 0.06, G["y"](b) - 0.06
    tag = "Delta" if arrow else "Bracket"
    stem = "ov_DeltaArrow" if arrow else "ov_Bracket"
    CF._line(sl, x0, ya, x0, yr, f"{stem}1", TC.TEXT_1, CF.DIFF_PT)
    CF._line(sl, x0, yr, x1, yr, f"{stem}2", TC.TEXT_1, CF.DIFF_PT)
    if arrow:
        ex, ey = head_chevron(sl, x1, yr, x1, yb, TC.TEXT_1, size=0.15, name="ov_Head_Delta")
    else:
        ex, ey = x1, yb
    CF._line(sl, x1, yr, ex, ey, f"{stem}3", TC.TEXT_1, CF.DIFF_PT)
    CF._pill(ctx, sl, n, (x0 + x1) / 2, yr, lab, f"ov_{tag}Label", prov, T["label"])


def _waterfall_style(plot, vals, spans, dec, usfx, hl=(), money=False, bad=False):
    """Totals grey, increases and decreases in their own colours; each bar labelled once with its signed value.
    `bad`: the falls are bad news (what pulled a profit down), so they are red."""
    from .chartforms import THEME
    rise = MG.calm([TC.ACCENT_4, TC.ACCENT_1, TC.TEXT_2], THEME.get()) if bad else TC.ACCENT_4
    fall = MG.RED if bad else TC.ACCENT_6
    base, above, below = plot.series
    base.format.fill.background()
    base.format.line.fill.background()
    totals, _ = _wf_totals(vals)
    for j, v in enumerate(vals):
        total = j in totals
        colr = (TC.ACCENT_1 if j in hl else TC.TEXT_2) if total else (rise if v >= 0 else fall)
        # a decrease in a mid grey-blue with a dark label, never the palest tint (low contrast: blind review)
        lo, hi = spans[j]
        for se in (above, below):
            f = se.points[j].format
            MG.fill(f.fill, colr)
        num = f"{abs(v):,.{dec}f}{_step_sfx(usfx, total)}"
        txt = wf_label(v, num, total, money)
        lab_se = above if hi > 0 or lo == hi else below
        dl = lab_se.points[j].data_label
        dl.has_text_frame = True
        dl.text_frame.text = txt
        dl.position = XL_LABEL_POSITION.CENTER
        for f in (dl.font, dl.text_frame.paragraphs[0].runs[0].font):   # the rich text run carries its own font
            f.size = Pt(T["label"])
            f.color.theme_color = ink_for(colr)   # dark on light


def _line_events(s, k, series, cats, c, size) -> None:
    """Events on a line chart (`annotations` [{category, text, series?}]: "Investor day", "Q3 results"): the event's
    name as the label of its point on the line it names (the first line when it names none), above the point, in
    the accent. A native data label, so it moves with the point; the schema's annotations were dropped before."""
    names = [str(se.get("name", "")) for se in series]
    for a in c.get("annotations") or []:
        if not isinstance(a, dict) or not str(a.get("text") or "").strip() or a.get("category") is None:
            continue
        who = str(a.get("series") or names[0])
        if (names.index(who) if who in names else 0) != k:
            continue
        j = next((i for i, cv in enumerate(cats) if str(cv) == str(a["category"])), None)
        if j is None:
            continue
        dl = s.points[j].data_label
        for e in dl._get_or_add_dLbl().findall(qn("c:delete")):   # a label the crowding pass took off comes back
            e.getparent().remove(e)
        dl.has_text_frame = True
        dl.text_frame.text = str(a["text"]).strip()[:40]
        dl.position = XL_LABEL_POSITION.BELOW if _lowest_at(series, k, j) else XL_LABEL_POSITION.ABOVE
        for f in (dl.font, dl.text_frame.paragraphs[0].runs[0].font):
            f.size = Pt(size)
            f.bold = True
            f.color.theme_color = TC.ACCENT_1
        _no_wrap(dl)


def _lowest_at(series, k, j) -> bool:
    """True when line k sits below every other line at point j, so an event label under it lands in clear space
    instead of across the lines above."""
    def val(se):
        try:
            v = (se.get("values") or [])[j]
            return float(v) if v is not None else None
        except (IndexError, TypeError, ValueError):
            return None
    mine = val(series[k])
    others = [v for i, se in enumerate(series) if i != k for v in [val(se)] if v is not None]
    return mine is not None and bool(others) and mine < min(others)


def _no_wrap(dl) -> None:
    """A data label stays on one line: LibreOffice wraps "22.20%" to "22.20 / %" unless the label's body says no."""
    try:
        bp = dl._element.get_or_add_txPr().find(qn("a:bodyPr"))
        if bp is not None:
            bp.set("wrap", "none")
    except Exception:  # noqa: BLE001, S110 - styling only
        pass


def head_of(ctx, spec: dict) -> tuple[str, str]:
    """(what the page says its chart or table measures: the part's own heading and the subtitle, a line each; its title).
    Apart, since a title is a sentence about many things: "water use fell while sales grew" measures no sales."""
    return "\n".join(str(t) for t in (spec.get("_head"), getattr(ctx, "slide_head", None)) if t), getattr(ctx, "slide_title", None) or ""


def _chart(ctx, sl, n, c, x, y, w, h, name="Chart"):
    c = scale_order(_clean_chart(c))
    if _small_multiples(c):                               # one chart per measure, each on its own scale
        cats, series = [str(v) for v in c["categories"]], c["series"]
        gap = 0.35
        sw = (w - gap * (len(cats) - 1)) / len(cats)
        gf = None
        for j, cat in enumerate(cats):
            sx = x + j * (sw + gap)
            _write(_box(sl, sx, y, sw, 0.3, f"ov_MultipleTitle{j + 1}"),
                   [{"text": cat, "size": T["label"], "bold": True, "numbers": False}])
            vals = [se["values"][j] if j < len(se.get("values") or []) else None for se in series]
            sub = {"kind": "column", "categories": [se.get("name", "") for se in series],
                   "series": [{"name": cat, "values": vals}], "highlight_categories": [series[-1].get("name", "")],
                   "unit": "%" if re.search(r"%|rate|share|accuracy|percent", cat, re.I) and
                   all(isinstance(v, (int, float)) and 0 <= v <= 100 for v in vals) else "",
                   "prov": c.get("prov")}
            if all(isinstance(v, (int, float)) for v in vals) and len(vals) == 2 and vals[0]:
                sub["delta"] = {"from": sub["categories"][0], "to": sub["categories"][1]}
            gf = _chart(ctx, sl, n, sub, sx, y + 0.32, sw, h - 0.32, name=f"{name}_{j + 1}")
        return gf
    if c.get("kind") in ("range", "stats", "bubble"):
        ctx.drawn.setdefault(str(n), []).append(c["kind"])
    if c.get("kind") == "range":
        return _range_chart(ctx, sl, n, c, x, y, w, h)
    if c.get("kind") == "stats":
        return _stats(ctx, sl, n, c, x, y, w, h)
    if c.get("kind") == "bubble":
        return _bubble_drawn(ctx, sl, n, c, x, y, w, h)
    from . import chartforms as CF
    if CF.kind_problems(c):                               # never a clustered column in place of the kind asked for
        raise ValueError("; ".join(CF.kind_problems(c)))
    if CF.handles(c):                                     # 100% stacked, stacked with totals, area, pie, doughnut,
        ctx.drawn.setdefault(str(n), []).append(c.get("kind") or "column")
        return CF.draw(ctx, sl, n, c, x, y, w, h, name)   # tornado, combo, marimekko, scatter, the full grammar
    kind = c.get("kind", "column")
    cats = [str(v) for v in c["categories"]]
    series = c["series"]
    if _stands_up(kind, cats):
        kind = "column"                                   # a few short bars read better standing up, full height
    if kind == "column" and len(series) == 1 and not _cats_fit(cats, w) \
            and not any(c.get(k) for k in ("delta", "target", "cagr")):
        kind = "bar"                                      # names too long to sit under their columns lie flat as bars:
                                                          # never tilted to 45 degrees
    ctx.drawn.setdefault(str(n), []).append(kind)         # the kind that really goes on the slide
    x, y, w, h = _chart_box(kind, len(cats), len(series), x, y, w, h)
    cd = CategoryChartData()
    cd.categories = cats
    allv = [float(v) for se in series for v in se["values"] if isinstance(v, (int, float))]
    dec = asked(c, series, _decimals(allv))
    fmt = "#,##0" + ("." + "0" * dec if dec else "")
    whole = counted(series, str(c.get("unit") or ""), "stacked" in kind)
    u = str(c.get("unit", "")).strip()
    usfx = {"%": "%", "x": "x", "pp": " pp"}.get(u.lower(), "")
    look = MG.read(dict(c, kind=kind), *head_of(ctx, c), theme=CF.THEME.get())   # status words, losses, actual and plan
    if look.mark:                                              # a status mark beside each figure, where the bar holds it
        slot = w / len(cats) / (len(series) + 0.6) if kind == "column" else 9.0
        if kind == "line" or max([CF._txt_w(f"{v:,.{dec}f}{usfx} ●", T["label"]) for v in allv] or [0]) > slot:
            look.mark = {}
    if usfx:                                                   # the unit rides on the label: 38%
        fmt = f'{fmt}"{usfx}";-{fmt}"{usfx}"'
    if kind == "waterfall":
        # stacked columns: an invisible base, then the visible part above zero and the part below zero. Each bar
        # spans the running total before and after its step (start and end totals span from zero), so steps that
        # take the running total below zero draw where they belong; labels are the signed step values.
        vals = [float(v or 0) for v in series[0]["values"]]
        spans, run = [], 0.0
        totals, _ = _wf_totals(vals)
        for i, v in enumerate(vals):
            if i in totals:                                # start, subtotals and end stand on zero
                spans.append((min(0.0, v), max(0.0, v)))
                run = v if i < len(vals) - 1 else run
            else:
                spans.append((min(run, run + v), max(run, run + v)))
                run += v
        base, above, below = [], [], []
        for lo, hi in spans:
            if lo >= 0:
                base.append(lo), above.append(hi - lo), below.append(None)
            elif hi <= 0:
                base.append(hi), above.append(None), below.append(lo - hi)
            else:                                              # crosses zero: one piece each side
                base.append(None), above.append(hi), below.append(lo)
        cd.add_series("base", base)
        cd.add_series(series[0]["name"], above, fmt)
        cd.add_series(series[0]["name"] + " (below zero)", below, fmt)
    else:
        for i, se in enumerate(series):
            cd.add_series(look.name(i, se["name"]), [None if v is None else float(v) for v in se["values"]], fmt)
    gf = sl.shapes.add_chart(_KIND[kind], Inches(x), Inches(y), Inches(w), Inches(h), cd)
    positive_axis_ids(gf.chart)
    gf.name = name
    ch = gf.chart
    ch.has_title = False
    ch.font.size = Pt(T["label"])
    ch.font.color.theme_color = TC.TEXT_1
    plot = ch.plots[0]
    multi = len(series) > 1 and kind != "waterfall"
    ch.has_legend = multi
    if multi:
        ch.legend.position = XL_LEGEND_POSITION.TOP
        ch.legend.include_in_layout = False
    try:
        plot.gap_width = _gap_for(kind, len(cats), len(series), w, h)
        if kind == "waterfall" and not c.get("_no_preset"):
            try:                                          # a library stacked column style lends its gap only
                from .library import style_chart
                style_chart(sl, gf, "waterfall", 1)
            except Exception as _swx:                     # noqa: BLE001 - a preset never breaks the chart
                swallowed(_swx, "forge.render._chart")
        if kind == "waterfall":                           # a preset's 200% gap left 0.3in bars that cut their own
            plot.gap_width = min(plot.gap_width, WF_GAP_MAX)  # labels ("5,20" for 5,204): banker bridges are wide
        c["_gap"] = plot.gap_width / 100                  # the annotations need each bar's real width
        va = ch.value_axis
        va.has_major_gridlines = False
        va.visible = False
        ca = ch.category_axis
        ca.tick_labels.font.size = Pt(_bar_label_size(cats, w, h) if kind in ("bar", "stacked_bar") else T["label"])
        if kind in ("column", "stacked_column", "line", "waterfall") and not _cats_fit(cats, w):
            _flat_labels(ca)                                    # long names on an annotated chart wrap, never tilt
        ca.format.line.color.theme_color = TC.TEXT_1
        if kind in ("bar", "stacked_bar"):
            ca.reverse_order = True
        ca.tick_label_position = XL_TICK_LABEL_POSITION.LOW     # labels stay clear of negative bars
        ends = [e for sp in spans for e in sp] if kind == "waterfall" else allv
        if kind == "line" and allv and min(allv) > 0 and (max(allv) - min(allv)) < 0.6 * max(allv):
            lo_, hi_ = _nice_bounds(min(allv) - 0.15 * (max(allv) - min(allv)), max(allv))
            va.minimum_scale = max(0.0, lo_)                   # a line needs no zero baseline: from zero it
            # filled half its panel with empty axis (blind review); bars always start at zero
        if kind in ("bar", "column", "stacked_bar", "stacked_column", "waterfall") and ends:
            if min(ends) >= 0:                                 # the axis is hidden: bars must start at zero, or
                va.minimum_scale = 0                           # auto-scaling exaggerates the differences
                top_ = max(c.get("_shared_max") or 0, max(ends))   # small multiples on a slide share one scale
                if kind in ("bar", "column") and top_ > 0:        # room past the longest bar for its outside label:
                    lab = max(len(f"{v:,.{dec}f}{usfx}") for v in allv)   # without it the label wraps ("22.20 / %")
                    va.maximum_scale = top_ * (1 + (0.04 + 0.022 * lab if kind == "bar" else 0.12))
            elif max(ends) <= 0:
                va.maximum_scale = 0
    except Exception as _swx:
        swallowed(_swx, "forge.render._chart")
    hl = {str(v) for v in c.get("highlight_categories") or []}
    palette = [TC.TEXT_2, TC.ACCENT_1, TC.ACCENT_5, TC.ACCENT_6]   # navy, the accent, light and dark grey: never
    # three blues (accent 4 is a mid blue in the stock palette: a fourth line in it read as the accent's twin)
    if kind == "waterfall":
        money = bool(re.match(r"\s*[$\u20ac\u00a3]", u))       # a cash or value bridge: falls in parentheses
        _waterfall_style(plot, vals, spans, dec, usfx, [j for j, cv in enumerate(cats) if str(cv) in hl], money,
                         MG.bridge_falls(c, head_of(ctx, c)[0]))
        want_delta = isinstance(c.get("delta"), dict) or bool(c.get("deltas")) or bool(c.get("brackets"))
        G = _wf_connectors(ch, sl, vals, spans, x, y, w, h, room=0.85 if want_delta else 0.3)
        if G is not None:
            prov = c.get("prov") or getattr(ctx, "slide_prov", None) or ["calc"]
            placed = _wf_outside_labels(ctx, sl, n, plot, G, vals, spans, dec, usfx, prov, money)
            if want_delta:
                _wf_delta(ctx, sl, n, c, G, vals, dec, usfx, placed, prov)
        _alt(gf, c.get("alt") or f"waterfall chart of {series[0]['name']} ({c.get('unit', '')})")
        return gf
    for i, s in enumerate(plot.series):
        k = i
        col = look.fill.get(k) or look.positive or palette[k % 4]
        if kind == "line":
            MG.ink(s.format.line.color, col)
            s.format.line.width = Pt(2)
            s.smooth = False
        else:
            MG.fill(s.format.fill, col)
            if not multi and hl:                          # one accent bar, the context in light grey
                s.format.fill.fore_color.theme_color = TC.ACCENT_5
            if not multi:
                for j, cat in enumerate(cats):
                    if cat in hl:                         # the focus point in the accent; every other bar keeps the
                        f = s.points[j].format            # series colour, a fall included (a pale amber bar beside
                        f.fill.solid()                    # navy and grey ones read as random: Daniel, 0.0.19)
                        f.fill.fore_color.theme_color = look.positive or TC.ACCENT_1
        look.paint(s, k)
        s.data_labels.show_value = True
        own = whole_format(fmt) if whole[k] else fmt      # 214 managers, beside a span of 3.8
        s.data_labels.number_format = f'{own}" {look.mark[k]}"' if k in look.mark else own
        s.data_labels.number_format_is_linked = False
        s.data_labels.font.size = Pt(_bar_label_size(cats, w, h) if kind == "bar" else T["label"])   # as its names: values
        _no_wrap(s.data_labels)                                                   # taller than their row ran into each other
        lp = _LABEL_POS.get(str(c.get("label_pos") or ""))   # a re-layout may move the labels (relayout.py)
        if kind in ("column", "bar"):                     # clustered too: labels outside, in text colour
            s.data_labels.position = lp or XL_LABEL_POSITION.OUTSIDE_END
            inside = lp in (XL_LABEL_POSITION.INSIDE_END, XL_LABEL_POSITION.INSIDE_BASE, XL_LABEL_POSITION.CENTER)
            s.data_labels.font.color.theme_color = TC.TEXT_1 if not inside else ink_for(col)
        elif kind == "line":
            s.data_labels.position = lp if lp in (XL_LABEL_POSITION.ABOVE, XL_LABEL_POSITION.BELOW,
                                                   XL_LABEL_POSITION.RIGHT, XL_LABEL_POSITION.LEFT) else XL_LABEL_POSITION.ABOVE
            s.data_labels.font.color.theme_color = TC.TEXT_1
            vals = [v for v in series[k]["values"]]
            if lp is None and len(vals) <= 12 and not multi:     # a trough: the lines meet above it, so the label
                for j, v in enumerate(vals):                      # goes under the point, clear of both of them
                    nb = [vals[q] for q in (j - 1, j + 1) if 0 <= q < len(vals)]
                    # 0.0.41: an end point whose one neighbour is higher too ("2.4%" at the foot of a falling line
                    # sat on the segment coming down into it)
                    if (nb and isinstance(v, (int, float)) and all(isinstance(q, (int, float)) for q in nb)
                            and all(q > v for q in nb)):
                        _point_label(s, j, XL_LABEL_POSITION.BELOW, own, T["label"])
            gap, ends = None, len(vals) > 12
            if multi and allv:                            # lines too close to carry every value: "24,388" printed over
                from .chartforms import _crowded_line_label as _cl, line_label_gap   # "25,736" month after month. Each
                gap = line_label_gap(allv, h, T["label"], ch.value_axis.minimum_scale)   # line then shows its latest
                at = [_cl(series, a, b, gap) for a in range(len(series)) for b in range(len(cats))]   # value only
                ends = ends or len(series) > 2 and len(cats) > 5 and sum(v is not None for v in at) > 0.2 * len(at)
            if ends:                                      # long series: label the points the story needs, not all
                nums = [(j, v) for j, v in enumerate(vals) if isinstance(v, (int, float))]
                keep = {nums[0][0], nums[-1][0], max(nums, key=lambda t: t[1])[0], min(nums, key=lambda t: t[1])[0]}
                if multi:                                 # several long lines (a share price page): each line's
                    keep = {nums[-1][0]}                  # latest value only, as a banker labels them
                keep |= {j for j, cat in enumerate(cats) if cat in hl}
                s.data_labels.show_value = False
                if multi:                                 # several lines: each one's end value beside its end, in
                    keep = {nums[-1][0]}                  # its own colour (blind MD review: end labels stacked above
                for j in sorted(keep):                    # close ends overlapped and did not say which line)
                    dl = s.points[j].data_label
                    dl.show_value = True
                    dl.position = XL_LABEL_POSITION.RIGHT if multi else XL_LABEL_POSITION.ABOVE
                    dl.font.size = Pt(T["label"])
                    dl.font.bold = j == nums[-1][0]
                    if multi:                             # (an amber or a pale grey line's figure stays dark)
                        MG.ink(dl.font.color, col if MG.reads(col, CF.THEME.get()) else TC.TEXT_1)
            if multi:                                     # lines that meet: one label above, one below, none between
                from .chartforms import _crowded_line_label, _delete_label, _point_label_pos
                for j in sorted(keep) if ends else range(len(vals)):
                    pos = _crowded_line_label(series, k, j, None if ends and len(series) == 2 else gap)
                    if pos == "drop":
                        _delete_label(s.points[j])
                    elif pos:
                        _point_label_pos(s.points[j], own, T["label"], XL_LABEL_POSITION.ABOVE if pos == "above"
                                         else XL_LABEL_POSITION.BELOW)
            _line_events(s, k, series, cats, c, T["label"])   # after the crowding pass: an event's label stays
        else:                                             # inside a stacked segment: the colour that reads on its fill
            s.data_labels.font.color.theme_color = ink_for(col)
    try:                                                  # the user's slide library: a chart preset of this kind
        from .library import style_chart                  # styles it (colours as theme slots, gap); the numbers,
        if style_chart(sl, gf, kind, len(series), "gap" if look else None):   # format and labels stay the deck's own
            c["_gap"] = plot.gap_width / 100
    except Exception as _swx:                                     # noqa: BLE001 - a preset never breaks the chart
        swallowed(_swx, "forge.render._chart")
    if kind == "column" and not multi and allv and min(allv) >= 0 and 2 <= len(cats) <= 12:
        try:
            _annotate_columns(ctx, sl, n, gf, c, cats, series[0], x, y, w, h, dec, u)
        except Exception as _swx:                                 # noqa: BLE001 - an annotation never breaks the chart
            swallowed(_swx, "forge.render._chart")
    elif kind == "stacked_column" and multi and allv and min(allv) >= 0 and 2 <= len(cats) <= 12:
        try:                                              # the consulting stacked grammar: totals over the stacks, the
            tot = [sum(float(se["values"][j]) for se in series if j < len(se["values"])   # CAGR of the totals
                       and isinstance(se["values"][j], (int, float))) for j in range(len(cats))]
            _annotate_columns(ctx, sl, n, gf, c, cats, {"values": tot}, x, y, w, h, dec, u, stack=series)
        except Exception as _swx:                                 # noqa: BLE001
            swallowed(_swx, "forge.render._chart")
    _alt(gf, c.get("alt") or f"{kind} chart of {', '.join(se['name'] for se in series)} ({c.get('unit', '')})")
    return gf


def _point_label(series, j, pos, fmt, size):
    """One point's own label (position moved), written as the series labels are: value, number format, size, colour."""
    dl = series.points[j].data_label
    dl.position = pos
    dl.font.size = Pt(size)
    dl.font.color.theme_color = TC.TEXT_1
    d = dl._dLbl
    from lxml import etree
    ns = "http://schemas.openxmlformats.org/drawingml/2006/chart"
    for tag in ("showLegendKey", "showVal", "showCatName", "showSerName", "showPercent", "showBubbleSize"):
        for e in d.findall(f"{{{ns}}}{tag}"):
            e.set("val", "1" if tag == "showVal" else "0")
    if d.find(f"{{{ns}}}numFmt") is None:
        nf = etree.SubElement(d, f"{{{ns}}}numFmt")
        nf.set("formatCode", fmt)
        nf.set("sourceLinked", "0")
        anchor = d.find(f"{{{ns}}}spPr") if d.find(f"{{{ns}}}spPr") is not None else d.find(f"{{{ns}}}txPr")
        if anchor is not None:
            anchor.addprevious(nf)
        else:
            d.find(f"{{{ns}}}dLblPos").addprevious(nf)


_PERIOD = re.compile(r"(?i)^\s*(?:(?:19|20)\d{2}[aefpb]?|fy\s?\d{2,4}[aefpb]?|q[1-4]|h[12])\b")
_TARGET_CAT = re.compile(r"(?i)\b(target|goal)\b")      # a budget or a plan is a figure, drawn solid (a dashed
# three-year budget beside spend to date read as a confusing hollow bar: blind review, two rounds)
PLOT_FR = (0.02, 0.03, 0.96, 0.85)                       # x, y, w, h of an annotated column chart's plot area


def _delta_pair(d, cats, vals):
    """chart "delta": {"from": category, "to": category, "label"?}: the two bars a difference arrow joins."""
    if not isinstance(d, dict):
        return None
    idx = lambda v: (int(v) if isinstance(v, int) and 0 <= v < len(cats)       # noqa: E731
                     else next((j for j, cv in enumerate(cats) if str(cv).strip().lower() == str(v).strip().lower()),
                           None))
    j0, j1 = idx(d.get("from")), idx(d.get("to"))
    if j0 is None or j1 is None or j0 == j1 or not vals[j0] or vals[j0] <= 0:
        return None
    return j0, j1, _txt(d.get("label") or "")


def _delta_label(a: float, b: float, unit: str, dec) -> str:
    """The difference the way a consultant says it: a multiple from 2x, else the change in points or units."""
    r = b / a
    mult = lambda q: f"{q:.0f}x" if q >= 10 else re.sub(r"\.0x$", "x", f"{q:.1f}x")   # noqa: E731
    if r >= 2:
        return mult(r)
    if 0 < r <= 0.5:
        return mult(1 / r) + " lower"
    dv = b - a
    sign = "+" if dv >= 0 else "\u2212"
    if (unit or "").strip() == "%":
        return f"{sign}{abs(dv):.{dec or 0}f} pts"
    return sign + fmt_value(abs(dv), unit, dec)


def _annotate_columns(ctx, sl, n, gf, c, cats, se, x, y, w, h, dec, unit, stack=None):
    """think-cell's grammar on a single-series column chart, drawn as native shapes over it: a CAGR arrow over a run of
    periods, a dashed target line (chart "target"), and a target category drawn as a dashed outline, not a solid bar.
    The plot area is fixed so each bar's place is known. `stack`: the series of a stacked column chart, whose totals
    are `se`: each total is written over its stack, the series are named beside the last stack (no legend), and the
    CAGR runs over the totals."""
    vals = [float(v) if isinstance(v, (int, float)) else None for v in se["values"]]
    if any(v is None for v in vals):
        return
    k = len(vals)
    if stack:
        c = dict(c, target=None, delta=None, descriptors=None)
        tcat_none = True
    else:
        tcat_none = False
    n_years = growth_years(c, None if stack else 0) if c.get("cagr", True) is not False else None
    periods = bool(n_years)
    target = c.get("target") if isinstance(c.get("target"), (int, float)) else None
    tcat = [] if tcat_none else [j for j, cv in enumerate(cats) if _TARGET_CAT.search(cv)]
    if tcat and target is not None:                       # a target bar already shows the goal: no second, dashed
        target = None                                     # line through the labels
    delta = _delta_pair(c.get("delta"), cats, vals)
    desc = [_txt(d) for d in (c.get("descriptors") or [])][:k] if isinstance(c.get("descriptors"), list) else []
    if desc and all(_echoes(d, cats[j] if j < len(cats) else "", vals[j] if j < len(vals) else None)
                    for j, d in enumerate(desc) if d):
        desc = []                                         # "2021: $41B" under the 2021 bar says the axis twice
    if delta and periods:
        periods = False                                   # one arrow per chart: the asked-for difference wins
    marks = {} if stack else {j: m for j, m in (getattr(ctx, "chart_marks", None) or {}).items()
                              if 0 <= j < k and vals[j] > 0}
    if not (periods or target is not None or tcat or delta or any(desc) or marks or stack):
        return
    top = max([c.get("_shared_max") or 0, max(vals)] + ([target] if target is not None else []))
    M = top * (1.42 if periods else 1.3 if delta else 1.18)   # headroom: an arrow and its pill ride above the
                                                              # tallest label, clear of the chart's heading
    ch = gf.chart
    va = ch.value_axis
    va.minimum_scale, va.maximum_scale = 0, M
    pa = ch._chartSpace.find(".//" + qn("c:plotArea"))
    lay = pa.find(qn("c:layout"))
    if lay is None:
        lay = pa.makeelement(qn("c:layout"), {})
        pa.insert(0, lay)
    for e in list(lay):
        lay.remove(e)
    ml = lay.makeelement(qn("c:manualLayout"), {})
    for tag, val in (("c:layoutTarget", "inner"), ("c:xMode", "edge"), ("c:yMode", "edge"), ("c:x", PLOT_FR[0]),
                     ("c:y", PLOT_FR[1]), ("c:w", PLOT_FR[2]), ("c:h", PLOT_FR[3])):
        ml.append(ml.makeelement(qn(tag), {"val": str(val)}))
    lay.append(ml)
    px, py, pw, ph = x + w * PLOT_FR[0], y + h * PLOT_FR[1], w * PLOT_FR[2], h * PLOT_FR[3]
    names_w = 0.0
    if stack:                                             # series names beside the last stack: the plot leaves room
        ch.has_legend = False
        names_w = min(0.3 * w, max(_need_w(str(s_.get("name", "")), T["label"], False) for s_ in stack) + 0.2)
        pw -= names_w
        ml.find(qn("c:w")).set("val", str(round(pw / w, 4)))
    dh = 0.0
    cat_h = 0.0
    if any(desc):                                         # what each category is, in a line or three under its name
        dz = max(12, T["label"] - 2)
        dh = max(_need([{"text": d_, "size": dz}], min(w / k - 0.12, pw / k - 0.08)) for d_ in desc if d_) + 0.06
        # measured at the width it is drawn at (the plot's band, narrower than the frame by the axis names)
        cat_h = max(_need([{"text": str(cv), "size": T["label"]}], w / k * 0.78) for cv in cats) + 0.06
        # measured narrower than the band: the chart engine wraps a category name sooner, and "Germany, downside
        # case" ran into its caption (blind review); the descriptor starts under the name, however many lines it takes
        dh += cat_h + 0.04
        dh = min(dh, h * 0.34)
        cat_h = min(cat_h, dh * 0.5)
        ph -= dh
        ml.find(qn("c:h")).set("val", str(round(ph / h, 4)))
    lift = T["label"] * 1.2 / 72 + 0.03 + 0.15            # an arrow ends this far above a bar: over its value label
    # with air between (Daniel, round 2: the "12 months faster" bracket's head sat 0.08 in over the "31" and touched it)
    if delta and ph > 0.5:                                # a short plot needs room in inches above the tallest
        M = max(M, top / (1 - min(0.6, (lift + 0.6 if ph >= 1.8 else lift + 0.45) / ph)))   # label for the arrow
        va.maximum_scale = M                              # and its pill (a scale was not enough on a 2 in chart)
    band = pw / k
    cx = lambda j: px + band * (j + 0.5)                  # noqa: E731
    yv = lambda v: py + ph * (1 - v / M)                  # noqa: E731
    prov = c.get("prov") or getattr(ctx, "slide_prov", None) or ["calc"]   # derived from the chart's sourced data
    for j, m in (sorted(marks.items()) if tiles() else ()):   # the number of the point that explains this bar, at
        d_ = min(0.3, band * 0.45)                        # the bar's foot, inside it: the reader goes from the
        if yv(0) - yv(vals[j]) >= d_ + 0.16 and j not in tcat:   # point "01" to the bar marked 1 (consulting
            ov = _fill(sl, cx(j) - d_ / 2, yv(0) - d_ - 0.08, d_, d_, TC.BACKGROUND_1, f"ov_BarMark{j + 1}",
                       MSO_SHAPE.OVAL)                    # call-out markers; blind reviews asked for things that
            _shape_text(ov, [{"text": str(m), "size": max(9, T["label"] - 2), "bold": True, "numbers": False,
                              "color": TC.TEXT_1, "align": PP_ALIGN.CENTER}], ctx, n,
                        (cx(j) - d_ / 2, yv(0) - d_ - 0.08, d_, d_), MSO_ANCHOR.MIDDLE)   # point the way)
    for j in tcat:                                        # a target is a dashed outline, not a bar of fact
        f = ch.plots[0].series[0].points[j].format
        f.fill.background()
        f.line.color.theme_color = TC.ACCENT_1
        f.line.width = Pt(1.25)
        f.line.dash_style = 4                             # MSO_LINE.DASH
    if stack:                                             # each stack's total over it, and the series' names
        tz = T["label"]
        for j, v in enumerate(vals):
            lab = f"{v:,.{dec or 0}f}" + {"%": "%", "x": "x"}.get(str(unit or "").lower(), "")   # as the segments
            tw = max(0.5, _need_w(lab, tz, True) + 0.1)
            _write(_box(sl, cx(j) - tw / 2, yv(v) - 0.3, tw, 0.27, f"ov_Total{j + 1}", MSO_ANCHOR.BOTTOM),
                   [{"text": lab, "size": tz, "bold": True, "numbers": False, "align": PP_ALIGN.CENTER}], ctx, n)
            ctx.track(n, lab, prov)
        run, last = 0.0, k - 1
        bw_half = band / (1 + (c.get("_gap") if c.get("_gap") is not None else 0.6)) / 2
        for s_ in stack:
            v = s_["values"][last] if last < len(s_["values"]) else None
            if not isinstance(v, (int, float)) or v <= 0:
                continue
            mid = run + v / 2
            run += v
            _write(_box(sl, cx(last) + bw_half + 0.08, yv(mid) - 0.14, names_w - 0.08, 0.28,
                        f"ov_SeriesName{stack.index(s_) + 1}", MSO_ANCHOR.MIDDLE),
                   [{"text": str(s_.get("name", "")), "size": T["label"], "numbers": False, "color": TC.TEXT_2}],
                   ctx, n)
    if periods:
        g = (vals[-1] / vals[0]) ** (1 / n_years) - 1
        lab = f"CAGR {'+' if g >= 0 else ''}{g * 100:.1f}%"
        ya = yv(top) - max(0.5, lift + 0.2)
        x0, x1 = cx(0), cx(k - 1)
        for i_, (a_, b_) in enumerate((((x0, yv(vals[0]) - lift), (x0, ya)), ((x0, ya), (x1, ya)),
                                       ((x1, ya), (x1, yv(vals[-1]) - lift)))):     # stops above the value label
            if i_ == 2:                                   # a flat chevron for its head, not a default triangle
                b_ = head_chevron(sl, a_[0], a_[1], b_[0], b_[1], TC.TEXT_2, name="ov_Head_Cagr")
            ln = sl.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(a_[0]), Inches(a_[1]), Inches(b_[0]),
                                         Inches(b_[1]))
            ln.name = f"ov_CagrArrow{i_ + 1}"
            ln.line.color.theme_color = TC.TEXT_2
            ln.line.width = Pt(1)
        bw = _need_w(lab, T["label"], True) + 0.24
        box = _fill(sl, (x0 + x1) / 2 - bw / 2, ya - 0.17, bw, 0.3, TC.BACKGROUND_1, "ov_CagrLabel",
                    MSO_SHAPE.ROUNDED_RECTANGLE)
        box.line.color.theme_color = TC.TEXT_2
        box.line.width = Pt(0.75)
        _shape_text(box, [{"text": lab, "size": T["label"], "bold": True, "numbers": False, "color": TC.TEXT_2,
                           "align": PP_ALIGN.CENTER}], ctx, n, ((x0 + x1) / 2 - bw / 2, ya - 0.15, bw, 0.3),
                    MSO_ANCHOR.MIDDLE)
        ctx.track(n, lab, prov)
    if delta:                                             # think-cell's difference arrow: from one bar's top to the
        j0, j1, lab = delta                               # other's, the multiple or the gap in a pill on the line
        lab = lab or _delta_label(vals[j0], vals[j1], unit, dec)
        bwid = band / (1 + (c.get("_gap") if c.get("_gap") is not None else 0.6)) / 2   # half a bar
        lo, hi = (j0, j1) if vals[j1] >= vals[j0] else (j1, j0)
        side = -1 if j1 > j0 else 1                       # corner to corner: from the first bar's far top corner to
        a_ = (cx(j0) - side * bwid, yv(vals[j0]) - 0.06)  # the other bar's near one, clear of both value labels
        b_ = (cx(j1) + side * bwid, yv(vals[j1]) - 0.06)
        bw = _need_w(lab, T["label"] + 1, True) * 1.15 + 0.4
        between = vals[min(j0, j1): max(j0, j1) + 1]
        if abs(j1 - j0) > 1 and ph < 1.8:                 # a short plot has no room for an elbow: the gap sits in a
            segs = []                                     # pill over the bar it lands on
            mx, my = cx(j1), max(py + 0.17, yv(vals[j1]) - 0.62)
        elif abs(j1 - j0) >= 1:                           # an elbow above the bars' labels (the think-cell
            ya = max(py + 0.45, yv(max(between)) - lift - 0.2)   # difference arrow), the pill on its top run
            ya = min(ya, yv(max(vals[j0], vals[j1])) - lift - 0.12)   # and the head clear of the label it points at
            segs = [((cx(j0), yv(vals[j0]) - lift), (cx(j0), ya)), ((cx(j0), ya), (cx(j1), ya)),
                    ((cx(j1), ya), (cx(j1), yv(vals[j1]) - lift))]
            mx, my = (cx(j0) + cx(j1)) / 2, ya - 0.2         # the pill sits on top of the run, not across it
        else:
            segs = [(a_, b_)]
            mx, my = (a_[0] + b_[0]) / 2, (a_[1] + b_[1]) / 2   # the pill sits on the arrow (think-cell) when it
            hits = any(abs(mx - cx(j)) < bw / 2 + bwid + 0.02 and my + 0.17 > yv(v) - 0.32    # clears every bar and
                       for j, v in enumerate(vals))                                         # value label
            vx, vy = b_[0] - a_[0], b_[1] - a_[1]
            edge = min(bw / 2 / abs(vx) if vx else 9.0, 0.19 / abs(vy) if vy else 9.0) * 1.08   # where the line
            if not hits and my - 0.17 >= py and edge < 0.35:     # leaves the pill (fraction of the arrow from its
                segs = [(a_, (mx - vx * edge, my - vy * edge)), ((mx + vx * edge, my + vy * edge), b_)]   # middle):
            else:                                         # the line stops at the pill, never runs through its text;
                mx, my = (a_[0] + b_[0]) / 2, max(py + 0.2, yv(max(vals[j0], vals[j1])) - 0.55)   # else above both
                # bars' value labels, never above the plot
        for k_, (p0, p1) in enumerate(segs):
            if k_ == len(segs) - 1:                       # a flat chevron for its head, not a default triangle
                p1 = head_chevron(sl, p0[0], p0[1], p1[0], p1[1], TC.ACCENT_1, name="ov_Head_Delta")
            ln = sl.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(p0[0]), Inches(p0[1]), Inches(p1[0]),
                                         Inches(p1[1]))
            ln.name = "ov_DeltaArrow" + (str(k_ + 1) if len(segs) > 1 else "")
            ln.line.color.theme_color = TC.ACCENT_1
            ln.line.width = Pt(1.25)
        if target is not None and abs(my - yv(target)) < 0.3:   # the pill never sits on the target line or its
            my = min(my, yv(target)) - 0.32                      # label: it rides above them
        box = _fill(sl, mx - bw / 2, my - 0.17, bw, 0.34, TC.BACKGROUND_1, "ov_DeltaLabel", MSO_SHAPE.RECTANGLE)
        box.line.fill.background()                        # the gap as bold accent text on the bracket, no oval: a
        # diagonal arrow with an outlined pill read as improvised, "the main generated tell" (blind review)
        _shape_text(box, [{"text": lab, "size": T["label"] + 1, "bold": True, "numbers": False,
                           "color": TC.ACCENT_1, "align": PP_ALIGN.CENTER}], ctx, n,
                    (mx - bw / 2, my - 0.17, bw, 0.34), MSO_ANCHOR.MIDDLE)
        box.text_frame.word_wrap = False                  # the multiple stays on one line
        ctx.track(n, lab, prov)
    if any(desc):
        dz = max(12, T["label"] - 2)
        for j, d_ in enumerate(desc):
            if d_:
                _write(_box(sl, px + band * j + 0.04, y + h - dh + cat_h, band - 0.08, dh - cat_h, f"ov_CatNote{j + 1}",
                            MSO_ANCHOR.TOP),              # right under its category name, not at the frame's foot
                                                          # (a caption row stranded below the axis: blind review)
                       [{"text": d_, "size": dz, "numbers": False, "color": TC.TEXT_2, "align": PP_ALIGN.CENTER}],
                       ctx, n)
                ctx.track(n, d_, c.get("prov"))           # a descriptor's figures keep the chart's sources (P13)
    if target is not None and any(abs(v - target) <= 1e-9 + 0.002 * abs(target) and _TARGET_CAT.search(str(cv))
                                  for v, cv in zip(vals, cats)):
        target = None                                     # a target bar already stands at the target: a line at
    if target is not None:                                # its top says it twice (blind review); a peer or plan bar
                                                          # at that height keeps the line (its footnote named it)
        yt = yv(target)
        lab_w = max(0.5, min(band * 0.8, 0.9))            # a value label's width over its bar
        cuts = sorted((cx(j) - lab_w / 2 - 0.04, cx(j) + lab_w / 2 + 0.04) for j, v in enumerate(vals)
                      if yv(v) - 0.34 <= yt <= yv(v) + 0.02)   # the line breaks around a value label it would cross
        runs, x0_ = [], px
        for a_, b_ in cuts:
            if a_ > x0_ + 0.05:
                runs.append((x0_, a_))
            x0_ = max(x0_, b_)
        if px + pw > x0_ + 0.05:
            runs.append((x0_, px + pw))
        for k_, (a_, b_) in enumerate(runs):
            ln = sl.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(a_), Inches(yt), Inches(b_), Inches(yt))
            ln.name = "ov_TargetLine" + (str(k_ + 1) if k_ else "")
            ln.line.color.theme_color = TC.ACCENT_1
            ln.line.width = Pt(1.25)
            ln.line.dash_style = 4
        t_dec = 0 if float(target).is_integer() else min(dec or 1, len(f"{target}".split(".")[-1]))
        lab = re.sub(r"\*\*", "", str(c.get("target_label") or "")).strip()[:40] or \
            "Target " + fmt_value(target, unit, t_dec)     # the plan's own words for the line ("All-plant average
        # 47%"): a "Target 47%" label over an average read as a goal the report never set (Daniel, round 2)
        # the target as stated ("2%", not "2.0%": the text says
        # 2% and the figure check flagged the two precisions until the line was dropped)
        lw_ = _need_w(lab, T["label"], True) + 0.1
        bw_half = band / (1 + (c.get("_gap") if c.get("_gap") is not None else 1.5)) / 2

        def clash(xa, xb, ya=None):                       # the label's box [xa, xb] x [ya, ya + 0.28] against a
            ya = yt - 0.3 if ya is None else ya           # bar's value label (just above its bar), a difference
            yb = ya + 0.28                                # arrow's end, or a bar itself ("Target 47%" was drawn on
            return any(yv(v) - 0.3 < yb and yv(v) > ya and cx(j) - lab_w / 2 < xb and xa < cx(j) + lab_w / 2
                       for j, v in enumerate(vals)) or (delta is not None and any(   # the Germany bar, Daniel,
                           abs(ya + 0.15 - (yv(vals[j_]) - 0.34)) < 0.45 and xa - 0.1 < cx(j_) < xb + 0.1   # 0.0.19)
                           for j_ in delta[:2])) or any(
                           yv(v) < yb and xa < cx(j) + bw_half and cx(j) - bw_half < xb
                           for j, v in enumerate(vals))
        if any(abs(v - target) <= 1e-9 + 0.002 * abs(target) for v in vals):
            return                                        # a bar (a peer, a plan) stands at the line: its value label
                                                          # and the footnote name it; a "Target" label overprinted
                                                          # the bar labels beside it (blind review, real-path deck)
        # where the label goes: over the line at its start, at its end, in a free run of it; then under the line at
        # the same places (the 25% value label and "Hurdle 15%" printed over each other when every place above was
        # taken and the label was pushed up against the top of the plot); last, over every bar
        spots = [(px, yt - 0.3), (px + pw - lw_, yt - 0.3)] + \
            [(a_, yt - 0.3) for a_, b_ in runs if b_ - a_ >= lw_] + \
            [(px, yt + 0.03), (px + pw - lw_, yt + 0.03)] + [(a_, yt + 0.03) for a_, b_ in runs if b_ - a_ >= lw_]
        spot = next(((x_, y_) for x_, y_ in spots if y_ >= py - 0.05 and not clash(x_, x_ + lw_, y_)), None)
        if spot is None:                                  # above every bar: the line's label rides over the plot
            spot = (px + pw - lw_, max(min(yt, min(yv(v) for v in vals) - 0.36), py + 0.3) - 0.3)
        lx_, ly_ = spot
        yt = ly_ + 0.3
        _write(_box(sl, lx_, yt - 0.3, lw_, 0.26, "ov_TargetLabel", MSO_ANCHOR.BOTTOM),
               [{"text": lab, "size": T["label"], "bold": True, "numbers": False, "color": TC.ACCENT_1}], ctx, n)
        ctx.track(n, lab, prov)


# ------------------------------------------------------------------ tables (hairline grammar)
def _borders(cell, bottom=None, top=None, left=None, right=None):
    """Each side: (scheme colour, weight pt) or None (no line). Written first in tcPr, as the schema requires."""
    tcPr = cell._tc.get_or_add_tcPr()
    for side in ("lnL", "lnR", "lnT", "lnB"):
        el = tcPr.find(qn(f"a:{side}"))
        if el is not None:
            tcPr.remove(el)
    for i, (side, spec) in enumerate((("lnL", left), ("lnR", right), ("lnT", top), ("lnB", bottom))):
        ln = tcPr.makeelement(qn(f"a:{side}"), {"w": str(int(Pt(spec[1]))) if spec else "0"})
        if spec:
            sf = ln.makeelement(qn("a:solidFill"), {})
            sf.append(sf.makeelement(qn("a:schemeClr"), {"val": spec[0]}))
            ln.append(sf)
        else:
            ln.append(ln.makeelement(qn("a:noFill"), {}))
        tcPr.insert(i, ln)


_TYPED_ARROW = re.compile(r"\s*(?:[→➜➔➝➞⟶⇒]|\s->\s|\s=>\s)\s*")
_TYPED_UPDOWN = re.compile(r"([↑↓▲▼])\s*")


_DUP_CUR = re.compile(r"([$€£])\1+")
_MM_UNIT = re.compile(r"([$€£]\s?\d[\d,]*(?:\.\d+)?)\s?MM\b")


_MIXED_RANGE = re.compile(r"([$€£])(\d[\d,]*(?:\.\d+)?)\s?([MB])\b(\s*(?:to|-|–)\s*)([$€£]?)(\d[\d,]*(?:\.\d+)?)\s?([MB])\b")


def _one_scale(m) -> str:
    """"$1,106M to $1.3B" reads "$1.1B to $1.3B": a range is written in one unit, the larger one, with the decimals
    the other end already shows (more only where fewer would move the figure by over 3%)."""
    cur, a, ua, sep, cur2, b, ub = m.groups()
    if ua == ub:
        return m.group(0)
    lo, hi = (a, b) if ua == "M" else (b, a)
    x = float(lo.replace(",", "")) / 1000
    d = len(hi.split(".")[1]) if "." in hi else 1
    while d < 3 and x and abs(round(x, d) - x) / x > 0.03:
        d += 1
    conv = f"{x:.{d}f}"
    a2, b2 = (conv, b) if ua == "M" else (a, conv)
    return f"{cur}{a2}B{sep}{cur2}{b2}B"


def uncurrency(v):
    """Currency written twice by a writer, deep: "$$88MM" reads "$88M". A doubled sign and the banker's "MM"
    (millions) are model habits that no reader expects on a client page. A range in two units ("$1,106M to $1.3B")
    is written in one."""
    if isinstance(v, str):
        if _MIXED_RANGE.search(v):
            v = _MIXED_RANGE.sub(_one_scale, v)
        if "$$" not in v and "€€" not in v and "££" not in v and "MM" not in v:
            return v
        return _MM_UNIT.sub(r"\1M", _DUP_CUR.sub(r"\1", v))
    if isinstance(v, list):
        return [uncurrency(x) for x in v]
    if isinstance(v, dict):
        return {k: (x if k in ("prov", "notes", "calcs") else uncurrency(x)) for k, x in v.items()}
    return v


_PERIOD = re.compile(r"(?:FY)?\s*(?:19|20)\d\d\s*[A-Za-z ]{0,6}")


def _fig(v, unit: str, decimals) -> str:
    d = decimals if isinstance(decimals, int) else (0 if float(v).is_integer() else 1)
    x = f"{abs(float(v)):,.{d}f}"
    sign = "−" if float(v) < 0 else ""
    u = str(unit or "").strip()
    if u.startswith(("$", "€", "£")):
        return f"{sign}{u[0]}{x}{u[1:]}"
    return f"{sign}{x}{u}" if u in ("%", "bp", "x", "pp") else f"{sign}{x} {u}".strip()


def _thin_charts(s: dict) -> None:
    """Charts that carry no information are not drawn as charts. A series that is the same in every period (a
    multiple repeated over each bar) is dropped; one measure for only two periods that barely moved (two bars: 38bp,
    36bp) becomes a stat with its change and the comparator, which says the same thing without a useless picture."""
    for p in s.get("parts") or []:
        c = p.get("chart") if isinstance(p, dict) else None
        if not isinstance(c, dict) or not isinstance(c.get("series"), list):
            continue
        ser = [x for x in c["series"] if isinstance(x, dict)]
        flat = [x for x in ser if len(ser) > 1 and len(x.get("values") or []) >= 3
                and all(isinstance(v, (int, float)) for v in x["values"]) and len(set(x["values"])) == 1]
        if flat and len(flat) < len(ser):
            c["series"] = [x for x in ser if x not in flat]
            ser = c["series"]
            if c.get("kind") == "combo" and len(ser) == 1:
                c["kind"] = "column"
        cats = [str(x) for x in c.get("categories") or []]
        vals = (ser[0].get("values") or []) if len(ser) == 1 else []
        if len(cats) == 2 and len(vals) == 2 and all(isinstance(v, (int, float)) for v in vals) \
                and all(_PERIOD.fullmatch(x.strip()) for x in cats) and c.get("kind") not in ("waterfall", "range") \
                and not c.get("cagr") and abs(vals[1] - vals[0]) < 0.2 * max(abs(vals[0]), abs(vals[1]), 1e-9):
            # two near-equal bars (38bp, 36bp) say nothing; 410 to 1,260 with its growth arrow still does
            unit, dec = c.get("unit") or ser[0].get("unit") or "", c.get("decimals")
            name = str(ser[0].get("name") or p.get("heading") or "").strip()
            diff = vals[1] - vals[0]
            items = [{"value": _fig(vals[1], unit, dec), "label": f"{name}, {cats[1]}".strip(", "),
                      "delta": f"{'+' if diff >= 0 else ''}{_fig(diff, unit, dec)} from {_fig(vals[0], unit, dec)} "
                               f"in {cats[0]}", "prov": c.get("prov")}]
            if isinstance(c.get("target"), (int, float)):
                items.append({"value": _fig(c["target"], unit, dec),
                              "label": re.sub(r"\s*[-−]?\d[\d.,]*\s*(?:bp|%|x|pp)?\s*$", "",
                                              str(c.get("target_label") or "Comparator")).strip() or "Comparator",
                              "prov": c.get("prov")})
            head = p.get("heading") or c.get("heading") or ""
            p.clear()
            p.update({"type": "stats", "heading": head, "items": items})


_FACT_IDS = re.compile(r"\s*[\(\[](?:facts?\s+)?F\d+[a-z]?(?:\s*(?:,|and|&|-|–)\s*F\d+[a-z]?)*[\)\]]")   # "(F16)": a working id


_LABEL_KEYS = ("label", "action", "lead", "name", "option", "step", "risk", "heading")


def _label_stops(s: dict) -> None:
    """A label is a name, not a sentence: "Take-private at $14.20 a share." loses its full stop. Only short labels
    (12 words or fewer) with no sentence inside them; prose fields keep their punctuation."""
    def fix(t):
        if isinstance(t, str) and t.rstrip().endswith(".") and not t.rstrip().endswith("..") \
                and len(t.split()) <= 12 and not re.search(r"[.!?]\s+\S", t.rstrip()[:-1]) \
                and not re.search(r"\b(?:etc|Inc|Ltd|Co|Corp|No|vs)\.$", t.rstrip()):
            return t.rstrip()[:-1]
        return t

    def walk(v, depth=0):
        if depth > 4:
            return v
        if isinstance(v, list):
            return [walk(x, depth + 1) for x in v]
        if isinstance(v, dict):
            return {k: (fix(x) if k in _LABEL_KEYS else walk(x, depth + 1) if isinstance(x, (list, dict)) else x)
                    for k, x in v.items()}
        return v
    for k in ("rows", "steps", "parts", "options", "risks", "items", "blocks"):
        if isinstance(s.get(k), list):
            s[k] = walk(s[k])


def _top_stats(s: dict) -> None:
    """A top-level "stats" block (some writers add one to any slide) is drawn by no archetype, and its words still
    counted against the page's word budget, so real bullets were cut for figures nobody saw. It becomes a stats part on
    a grid with room, the metrics row of a summary or cover without one, else lines in the notes."""
    st = s.pop("stats")
    items = st.get("items") if isinstance(st, dict) else st
    items = [i for i in items or [] if isinstance(i, dict) and str(i.get("value") or "").strip()]
    if not items:
        return
    a = s.get("archetype")
    if a == "grid" and isinstance(s.get("parts"), list) and len(s["parts"]) < 4:
        s["parts"].append({"type": "stats", "items": items})
    elif a in ("executive_summary", "cover") and not s.get("metrics"):
        s["metrics"] = items
    else:
        _cut_note(s, [f"{i.get('value')}: {i.get('label') or ''}".strip(": ") for i in items])


def _grid_strays(s: dict) -> None:
    """A grid slide draws its parts only. Bullets and a takeaway the writer put beside the parts were dropped from the
    page without a word (live bank deck, slide 7: three bullets and the so-what): they become a text part and a
    callout part while the grid has room (four parts), else they go to the notes."""
    parts = s["parts"]
    room = lambda: len(parts) < 4                           # noqa: E731
    bl = s.pop("bullets", None)
    if isinstance(bl, list) and bl:
        txt = next((p for p in parts if isinstance(p, dict) and p.get("type") == "text"), None)
        if txt is not None:
            txt["bullets"] = list(txt.get("bullets") or []) + bl
        elif room():
            ids = list(dict.fromkeys(i for b in bl if isinstance(b, dict) for i in b.get("prov") or []))
            parts.append({"type": "text", "bullets": bl, **({"prov": ids} if ids else {})})
        else:
            _cut_note(s, [b.get("text", "") if isinstance(b, dict) else str(b) for b in bl])
    tk, co = s.pop("takeaway", None), s.pop("callout", None)
    for j, p in enumerate(parts):                          # a so-what the writer put inside a diagram's part: no part draws it
        if isinstance(p, dict) and p.get("type") not in ("chart", "text", "callout") and p.get("takeaway"):
            parts[j] = {k: v for k, v in p.items() if k != "takeaway"}
            tk = tk or p["takeaway"]
    say = lambda x: str((x.get("text") or x.get("lead") or "") if isinstance(x, dict) else x or "").strip()   # noqa: E731
    if say(co) and say(tk):
        _cut_note(s, [say(co)])
    elif say(co):                                          # its so-what under the other name: the page shipped half empty
        tk = dict(co, text=say(co)) if isinstance(co, dict) else {"text": say(co)}
    t = tk.get("text") if isinstance(tk, dict) else tk
    charts = sum(1 for p in parts if isinstance(p, dict) and p.get("type") == "chart")
    flow = len(parts) == 1 and isinstance(parts[0], dict) and parts[0].get("type") == "process" \
        and not parts[0].get("heading")                     # 0.0.41: step cards end in the same so-what bar
    if isinstance(t, str) and t.strip() and (charts >= 2 or flow) and os.environ.get("MH_EXHIBIT_BAR", "1") != "0" \
            and not any(isinstance(p, dict) and p.get("type") == "callout" for p in parts):
        s["_so_what"] = {"text": t, **({"prov": tk["prov"]} if isinstance(tk, dict) and tk.get("prov") else {})}
        return                                             # 0.0.41: two or more exhibits share one so-what, drawn
                                                           # across the page under them (parts.a_grid), not as a
                                                           # third part squeezed under one of them
    if isinstance(t, str) and t.strip():
        if any(isinstance(p, dict) and p.get("type") == "callout" for p in parts) or not room():
            _cut_note(s, [t])
        else:
            parts.append({"type": "callout", "text": t,
                          **({"prov": tk["prov"]} if isinstance(tk, dict) and tk.get("prov") else {})})


def _echoes(desc: str, cat: str, val) -> bool:
    """A descriptor that only restates its bar: its category and/or its plotted value, nothing else ("2021: $41B")."""
    t = re.sub(r"\*\*", "", str(desc or "")).strip()
    if cat:
        t = re.sub(re.escape(str(cat)), "", t, flags=re.I)
    nums = re.findall(r"\d[\d,]*(?:\.\d+)?", t)
    if val is not None and any(abs(float(x.replace(",", "")) - float(val)) > 0.051 * max(abs(float(val)), 1e-9)
                               for x in nums):
        return False
    t = re.sub(r"(?<=\d)\s?(?:bn|[mbkx]|million|billion|bp)\b", "", t, flags=re.I)
    return not re.sub(r"[\d,.$€£%:;\-–—()\s]", "", t)


def unarrow(v, cells=False):
    """Typed arrows out of slide text, deep: "A → B" becomes "A to B", "↑ 5%" becomes "up 5%". Arrows on a slide
    are drawn as shapes (difference arrows, pointers, chevrons); a typed one reads as a generated deck. Right-to-left
    text is left as written. A table cell that opens with one ("▼ Better") keeps it: there it is the trend's mark,
    drawn in its colour, and all that is left of it in black and white."""
    if isinstance(v, str):
        from .common import is_rtl
        if is_rtl(v) or not re.search(r"[→➜➔➝➞⟶⇒↑↓▲▼]|\s[-=]>\s", v):
            return v
        if cells and MG.trend_text(v):
            return MG.trend_text(v)
        v = _TYPED_ARROW.sub(" to ", v)
        v = _TYPED_UPDOWN.sub(lambda m: "up " if m.group(1) in "↑▲" else "down ", v)
        return re.sub(r"^\s*to\s+", "", re.sub(r"\s+to\s*$", "", v)).strip() if v.strip() else v
    if isinstance(v, list):
        return [unarrow(x, cells) for x in v]
    if isinstance(v, dict):
        grid = isinstance(v.get("columns"), list)
        return {k: (x if k in ("prov", "notes", "calcs") else unarrow(x, cells or grid and k == "rows"))
                for k, x in v.items()}
    return v


def _plain(t) -> str:
    """Text as it renders: markup removed (a ^1 marker is a small superscript, not two characters)."""
    return re.sub(r"\*\*|\^\w+", "", str(t))


def _cellnum(v) -> float:
    """A table cell as a number: $1,234.5 -> 1234.5; (2.5%) and -2.5% -> -2.5. ValueError when it is not one."""
    txt = str(v).strip()
    neg = txt.startswith("(") and txt.endswith(")") or txt.startswith("-")
    num = float(re.sub(r"[^\d.]", "", txt))
    return -num if neg else num


_NA_CELL = re.compile(r"(?i)^\s*(?:(?:n/?a|nm|none)\b|[-—]\s*$|\[gap[^\]]*\]|not (?:stated|available|given|known|"
                      r"measured)\b)")


def _drop_na_columns(t: dict) -> dict:
    """A column most of whose cells say nothing (N/A, not stated) is dropped: a grid of N/A reads as machine filler
    (BCG never shows one). The first column and a column the highlighted row fills stay."""
    cols, rows = t.get("columns") or [], [r for r in t.get("rows") or [] if isinstance(r, list)]
    hl0 = set(t.get("highlight_rows") or [])
    empty = [i for i, r in enumerate(rows) if len(r) > 1 and i not in hl0
             and all(_NA_CELL.match(str(c)) for c in r[1:])]
    if empty and len(rows) - len(empty) >= 2:              # a row of nothing but N/A says nothing: it goes
        keep_r = [i for i in range(len(rows)) if i not in empty]
        t = dict(t, rows=[rows[i] for i in keep_r],
                 highlight_rows=[keep_r.index(i) for i in hl0 if i in keep_r],
                 italic_rows=[keep_r.index(i) for i in t.get("italic_rows") or [] if i in keep_r])
        rows = t["rows"]
    if len(cols) < 3 or len(rows) < 2 or t.get("groups") or t.get("col_widths"):
        return t
    hl = set(t.get("highlight_rows") or [])
    drop = [j for j in range(1, len(cols))
            if sum(bool(_NA_CELL.match(str(r[j]))) for r in rows if j < len(r)) * 2 > len(rows)
            and not any(j < len(rows[i]) and not _NA_CELL.match(str(rows[i][j])) for i in hl if i < len(rows))]
    if not drop or len(cols) - len(drop) < 2:
        return t
    keep = [j for j in range(len(cols)) if j not in drop]
    return dict(t, columns=[cols[j] for j in keep], rows=[[r[j] for j in keep if j < len(r)] for r in rows],
                _dropped_cols=[cols[j] for j in drop])


_UNIT = re.compile(r"[A-Z]{3} (?=[\d.,-]*\d)\S+|\S+")          # "EUR 2.7M" is one word: a code never parts from its figure


def word_widths(cols, rows, size_, f_reg=None, f_bold=None) -> list[float]:
    """Each column's longest word, head or cell, with its cell margins: narrower than this it breaks mid-word."""
    from .common import text_width_in
    f_reg, f_bold = f_reg or _font("body"), f_bold or _font("body", True)
    out = []
    for ci in range(len(cols)):
        heads = [(wd, size_ + 2, f_bold) for wd in re.findall(r"\S+", _plain(cols[ci]))]
        cells = [(wd, size_, f_bold if ci == 0 else f_reg) for r in rows if ci < len(r)
                 for wd in _UNIT.findall(_plain(r[ci]))]
        out.append(max([text_width_in(*a) for a in heads + cells] or [0.3]) / 0.94 + 0.32)
    return out


def _content_widths(cols, rows, w, size_, f_reg, f_bold) -> list[float]:
    """Column widths by content: each column first gets its longest word (so nothing breaks mid-word), then the rest
    of the width in proportion to what its longest cell still needs on one line. Equal shares wrapped a long
    evidence column to four lines beside a one-word status column (blind review); the old split (a third for the
    labels, the rest equal) stands when the words alone do not fit."""
    from .common import text_width_in
    k = len(cols)
    default = [w * 0.32] + [(w * 0.68) / max(1, k - 1)] * (k - 1)
    if k < 2:
        return default
    try:
        mins, needs = word_widths(cols, rows, size_, f_reg, f_bold), []
        for ci in range(k):
            lines = [text_width_in(_plain(r[ci]), size_, f_bold if ci == 0 else f_reg) for r in rows if ci < len(r)]
            needs.append(max(lines + [text_width_in(_plain(cols[ci]), size_ + 2, f_bold) * 0.6] or [0.3]) / 0.94
                         + 0.3)                     # LibreOffice sets a little wider than measured
    except Exception:  # noqa: BLE001 - the fixed split
        return default
    if sum(mins) > w:                                       # too narrow for its words at any size: every column gives way
        return [w * m / sum(mins) for m in mins] if k > 5 else default   # alike (a third for "NR-01" left none for the rest)
    extra = [max(0.0, nd - mn) for nd, mn in zip(needs, mins)]
    room = w - sum(mins)
    if sum(extra) <= room:                                  # everything fits on one line: share the rest evenly
        return [mn + ex + (room - sum(extra)) / k for mn, ex in zip(mins, extra)]
    return [mn + room * ex / sum(extra) for mn, ex in zip(mins, extra)]


HEAD_AIR = 0.11        # under a table's column heads: they sat on their rule while the rows had air (spacing S11)


def _table(ctx, sl, n, t, x, y, w, h, dry=False):
    t = _drop_na_columns(t)
    groups = t.get("groups")
    cols, rows = t["columns"], t["rows"]
    rows, marks = MG.mark_cells(cols, t["rows"], *head_of(ctx, t), known=t.get("_marks"))   # a status, a rating or a trend: a coloured mark before its word
    hdr = 2 if groups else 1
    nrows = hdr + len(rows)
    size_ = t.get("size") or T["cell"]
    from .common import wrap_lines
    f_reg, f_bold = _font("body"), _font("body", True)
    lf = _line_factor(f_reg)                                      # 1.15 for Arial; taller faces (Segoe UI) more
    pad_r = 0.045
    row_min = lambda sz: sz * lf / 72 + pad_r                     # LibreOffice/PowerPoint minimum, measured
    widths = t.get("col_widths")
    colw = [w * cw / sum(widths) for cw in widths] if widths else None
    for sz_ in range(int(size_), 9, -1) if colw is None and len(cols) > 1 else ():       # columns by their words in the
        got = _content_widths(cols, rows, w, sz_, f_reg, f_bold)                         # largest type that lets them
        if got != [w * 0.32] + [(w * 0.68) / (len(cols) - 1)] * (len(cols) - 1):
            colw = got
            break
    colw = colw or _content_widths(cols, rows, w, size_, f_reg, f_bold)

    def col_head_h(sz):
        """Column-header row: as many lines as its most-wrapped (bold, size + 2) heading."""
        lines = max([wrap_lines(_plain(c), max(0.3, colw[ci] - 0.22), sz + 2, f_bold, 0.97) for ci, c in enumerate(cols)]
                    or [1])
        return lines * (sz + 2) * (lf + 0.10) / 72 + 0.08 + HEAD_AIR
    head_h = lambda sz: col_head_h(sz) + ((2 if any(len(g.get("label", "")) > 14 * g.get("span", 1) for g in groups)
                                            else 1) * (sz + 2) * 1.25 / 72 + 0.08 if groups else 0)
    bold_rows = set(t.get("highlight_rows") or []) | ({len(rows) - 1} if t.get("total_row") else set())

    def row_heights(sz, base):
        """Each row as tall as its most-wrapped cell (bold rows measured bold)."""
        out = []
        for i, r in enumerate(rows):
            f = f_bold if i in bold_rows else f_reg
            lines = max([wrap_lines(_plain(c), max(0.3, colw[ci] - 0.22), sz, f, 0.97) for ci, c in enumerate(r[:len(cols)])]
                        or [1])
            out.append(max(base, lines * sz * lf / 72 + pad_r))
        return out
    from .common import font_file, text_width_in

    def plain_heights(sz):
        """The rows as the P20 check reads them, in Arial: rows that open wide do so only where both count the same lines."""
        f = font_file("Arial", False, False, (("Arial", "Liberation Sans"),))[0]
        return [max(wrap_lines(_plain(c), max(0.3, colw[ci] - 0.12), sz, f, 0.97) for ci, c in enumerate(r[:len(cols)])) * sz * 1.15 / 72
                + pad_r for r in rows]

    def more_lines(sz):
        """A row takes more lines in the deck's own face than Arial takes."""
        return any(rv - pad_r > (pv - pad_r) * lf / 1.15 + 0.01 for rv, pv in zip(row_heights(sz, 0), plain_heights(sz)))

    def words_fit(sz):
        """Every word of every heading (bold, sz + 2) and cell (sz) fits its column: else it breaks mid-word."""
        for ci in range(len(cols)):
            room = max(0.3, colw[ci] - 0.3) * 0.94          # cell margins, and LibreOffice sets wider than measured
            heads = re.findall(r"\S+", _plain(cols[ci]))
            if any(text_width_in(wd, sz + 2, f_bold) > room for wd in heads):
                return False
            cells = [wd for r in rows if ci < len(r) for wd in _UNIT.findall(_plain(r[ci]))]
            if any(text_width_in(wd, sz, f_bold if ci == 0 else f_reg) > room for wd in cells):
                return False
        return True
    while size_ > 10 and (sum(row_heights(size_, row_min(size_))) + head_h(size_) > h or not words_fit(size_)):
        size_ -= 1
    base_size = T["cell"]
    if not t.get("_fixed_size") and size_ >= base_size:            # a short table in a tall box: a step or two up
        while (size_ < base_size + 3 and sum(row_heights(size_ + 1, row_min(size_ + 1))) + head_h(size_ + 1)
               + 0.18 * len(rows) <= h * 0.92 and words_fit(size_ + 1)
               and not (t.get("_pad", 0) >= 0.2 and more_lines(size_ + 1))):   # the type (whole words only), so the
            size_ += 1                                                     # page has no empty band
    t["size"] = size_
    hs = row_heights(size_, row_min(size_))
    cap = t.get("_max_rows")                                      # P40: a slide holds so many rows, however small
    if (sum(hs) + head_h(size_) > h + 0.01 and len(rows) > 3) or (cap and len(rows) > cap):
        acc, fit = head_h(size_), 0                               # too tall or too long: carry rows to a continuation
        for hv in hs:
            if acc + hv > h - (0.25 if t.get("total_row") else 0):
                break
            acc += hv
            fit += 1
        fit = min(max(3, fit), cap or len(rows))
        parts = -(-len(rows) // fit)                              # split evenly: never a stub continuation
        keep = max(3, -(-len(rows) // parts))
        ctx.carry_rows, ctx.carry_marks = MG.carried(t["rows"], marks, keep) if not dry else (["dry"], None)
        rows = rows[:keep]
        nrows = hdr + len(rows)
        t["total_row"] = False                                    # the total row travels with the last part
    hs = row_heights(size_, row_min(size_))
    room = h - head_h(size_) - sum(hs)                            # rows stretch to fill the space they have,
    if room > 0:                                                  # a little air per row, never stretched rows:
        pad = t.get("_pad", 0.08 if room < 0.35 * h else 0.18)    # a short table gets a different composition
        most = plain_heights(size_) if pad >= 0.2 else [99.0] * len(hs)
        air = [max(0.0, min(pad, pv + 0.24 - hv)) for hv, pv in zip(hs, most)]
        hs = [hv + av * min(1.0, room / max(0.001, sum(air))) for hv, av in zip(hs, air)]
    if dry:
        return float("inf") if ctx.carry_rows else sum(hs) + head_h(size_)
    gf = sl.shapes.add_table(nrows, len(cols), Inches(x), Inches(y), Inches(w), Inches(sum(hs) + head_h(size_)))
    gf.name = "Table"
    tbl = gf.table
    tblPr = tbl._tbl.find(qn("a:tblPr"))
    for k in list(tblPr.attrib):
        del tblPr.attrib[k]
    sid = tblPr.find(qn("a:tableStyleId"))
    if sid is not None:
        sid.text = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"          # No Style, No Grid
    for ci, cw in enumerate(colw):
        tbl.columns[ci].width = Inches(cw)
    total = bool(t.get("total_row"))
    for ri, hv in enumerate(hs):
        tbl.rows[hdr + ri].height = Inches(hv)
    gh = 0.0
    if groups:                                                   # header heights measured on renders
        two = any(len(g.get("label", "")) > 14 * g.get("span", 1) for g in groups)
        gh = (2 if two else 1) * (size_ + 2) * 1.25 / 72 + 0.08
        tbl.rows[0].height = Inches(gh)
    hh = col_head_h(size_)
    tbl.rows[hdr - 1].height = Inches(hh)
    hl, it = set(t.get("highlight_rows") or []), set(t.get("italic_rows") or [])
    hgs = t.get("heat_grid")                                # diverging scales, one per block of rows, around a base
    hgs = [hgs] if isinstance(hgs, dict) else [h_ for h_ in hgs or [] if isinstance(h_, dict)]
    blk_vals = []
    for h_ in hgs:
        rr = set(h_.get("rows") or range(len(rows)))
        vv = []
        for r_i_, row in enumerate(rows):
            if r_i_ in rr:
                for v in row[1:]:
                    try:
                        vv.append(_cellnum(v))
                    except ValueError:
                        pass
        blk_vals.append(vv)

    def block(r_i_):
        for h_, vv in zip(hgs, blk_vals):
            if r_i_ in set(h_.get("rows") or range(len(rows))):
                return h_, vv
        return None, []
    heat = {}
    for k, v in (t.get("heat") or {}).items():                    # model-supplied heat values: numbers only
        try:
            nums = [float(z) for z in v if isinstance(z, (int, float)) or re.match(r"^-?[\d.]+$", str(z))]
            if nums:
                heat[int(k)] = nums
        except (TypeError, ValueError):
            continue
    size = size_

    def put(cell, text, bold=False, italic=False, align=PP_ALIGN.CENTER, color=TC.TEXT_1, sz=size, anchor=MSO_ANCHOR.MIDDLE):
        cell.margin_left = cell.margin_right = Inches(0.1)   # a 0.2 in gutter
        cell.margin_top = cell.margin_bottom = Inches(0.0)
        cell.vertical_anchor = anchor
        p = cell.text_frame.paragraphs[0]
        p.alignment = align
        p.line_spacing = Pt(_pitch(sz))      # exact, as in body text: a taller face (Segoe UI) cannot grow the rows
        _rich(p, str(text), sz, color, bold, numbers=False, italic=italic, accent=False)   # in a table the accent
        p._p.get_or_add_endParaRPr().set("sz", str(int(sz * 100)))   # colour is the recommended row's alone
    if groups:
        ci = 1
        for g in groups:
            sp = g.get("span", 1)
            if g.get("label"):
                if sp > 1:
                    tbl.cell(0, ci).merge(tbl.cell(0, ci + sp - 1))
                put(tbl.cell(0, ci), g["label"], True, align=PP_ALIGN.LEFT if g.get("left") else PP_ALIGN.CENTER,
                    sz=size + 2, anchor=MSO_ANCHOR.BOTTOM)
            for k in range(ci, ci + sp):
                _borders(tbl.cell(0, k), bottom=("tx1", 0.75) if g.get("label") else None)
            ci += sp
        _borders(tbl.cell(0, 0))
    def _num_col(ci):                                  # a column of numbers aligns right, words align left
        body = [str(r[ci]) for r in rows if ci < len(r) and str(r[ci]).strip() and str(r[ci]).strip() != "n/a"]
        # an accounting negative "(97)" is a figure too (P41 reads it so: table_check.parse), and so is "EUR 2.7M"
        from .table_check import parse
        return bool(body) and sum(1 for v_ in body if parse(v_) or _NUMCELL.match(_plain(v_).replace("−", "-"))) >= 0.6 * len(body)
    col_align = [PP_ALIGN.LEFT if ci == 0 or not _num_col(ci) else PP_ALIGN.RIGHT for ci in range(len(cols))]
    if hgs:                                                # a sensitivity grid's cells are centred: so are its heads
        col_align = [PP_ALIGN.LEFT] + [PP_ALIGN.CENTER] * (len(cols) - 1)
    hl_col = next((j for j, c in enumerate(cols) if j > 0 and re.search(r"(?i)\brecommend", _plain(c))), None) \
        if not hl else None                               # options as columns: the recommended one is tinted
    for ci, c in enumerate(cols):
        cell = tbl.cell(hdr - 1, ci)
        if ci == hl_col:
            cell.fill.solid()
            cell.fill.fore_color.theme_color = TC.BACKGROUND_2
        put(cell, c, True, align=col_align[ci], sz=size + (2 if not groups else 2), anchor=MSO_ANCHOR.BOTTOM,
            color=TC.ACCENT_1 if ci == hl_col else TC.TEXT_1)
        _borders(cell, bottom=("accent1", 1.0))
    for r_i, row in enumerate(rows):
        ri = hdr + r_i
        last = r_i == len(rows) - 1
        for ci in range(len(cols)):
            v = row[ci] if ci < len(row) else ""
            cell = tbl.cell(ri, ci)
            on = r_i in hl
            color = TC.TEXT_1
            hg, hg_vals = block(r_i)
            if hg and ci > 0:
                try:
                    fv = _cellnum(v)
                except ValueError:
                    fv = None
                centre = float(hg.get("center", 0))
                base = (r_i, ci) == tuple(hg.get("base") or (-1, -1))
                if fv is not None and hg_vals:
                    span_ = max(abs(max(hg_vals) - centre), abs(centre - min(hg_vals)), 1e-9)
                    k_ = (fv - centre) / span_                          # -1 .. 1 around the base case
                    cell.fill.solid()
                    if abs(k_) < 0.02 or base:
                        cell.fill.fore_color.theme_color = TC.BACKGROUND_2
                    else:
                        cell.fill.fore_color.theme_color = TC.ACCENT_4 if k_ > 0 else TC.ACCENT_2
                        a_ = min(1.0, abs(k_))                  # two readable bands, never the mid tint where
                        cell.fill.fore_color.brightness = round(   # neither dark nor white text reads (under 3 to 1)
                            0.8 - 0.8 * a_ if a_ <= 0.5 else 0.4 * (1 - a_), 2)
                    color = TC.BACKGROUND_1 if k_ > 0.5 and not base else TC.TEXT_1   # white only on deep blue
                put(cell, v, base, False, PP_ALIGN.CENTER, color)
                _borders(cell, bottom=("bg1", 1.5), top=("bg1", 1.5), left=("bg1", 1.5), right=("bg1", 1.5))
                if base:
                    _borders(cell, bottom=("tx1", 2.0), top=("tx1", 2.0), left=("tx1", 2.0), right=("tx1", 2.0))
                ctx.track(n, str(v), t.get("prov"))
                continue
            if ci == hl_col:                             # the recommended column: a light tint, accent text
                cell.fill.solid()
                cell.fill.fore_color.theme_color = TC.BACKGROUND_2
                color = TC.ACCENT_1
            elif on:                                     # the recommended row: a light tint and accent text
                cell.fill.solid()                        # between accent rules (accent text alone did not mark the
                cell.fill.fore_color.theme_color = TC.BACKGROUND_2   # winner: blind review)
                color = TC.ACCENT_1
            elif ci in heat and not (total and last):
                vals = sorted(heat[ci])
                try:
                    fv = _cellnum(v)
                    q = sum(1 for z in vals if z <= fv) / len(vals)
                    band = min(3, int(q * 4 - 1e-9))
                    # one hue, light to dark: on a client's theme accent 3 and 4 can be unrelated colours (a mint,
                    # a green and a blue in one grid read as categories, not as more and less)
                    shade = [(TC.ACCENT_1, 0.85), (TC.ACCENT_1, 0.6), (TC.ACCENT_1, 0.0), (TC.ACCENT_1, -0.4)][band]
                    cell.fill.solid()
                    cell.fill.fore_color.theme_color = shade[0]
                    if shade[1]:
                        cell.fill.fore_color.brightness = shade[1]
                    color = TC.BACKGROUND_1 if band >= 2 else TC.TEXT_1   # band 1 is the bright accent: white on it is 2 to 1
                except ValueError:
                    cell.fill.background()
            else:
                cell.fill.background()
            put(cell, v, on or (total and last), r_i in it, col_align[ci], TC.TEXT_1 if (r_i, ci) in marks else color)
            if ci in heat and not on:
                # white gutters between heat cells, like separate bars
                _borders(cell, bottom=("bg1", 2.0), top=("bg1", 2.0), left=("bg1", 3.0), right=("bg1", 3.0))
            elif on:
                _borders(cell, top=("accent1", 1.5), bottom=("accent1", 1.5))
            elif r_i in it and r_i - 1 not in it and r_i > 0:   # statistics (mean, median) under the peers: a
                _borders(cell, top=("tx1", 0.75),               # rule above them, as on a banker's comps page
                         bottom=("tx1", 0.75) if last else ("accent5", 0.5))
            else:
                _borders(cell, bottom=("tx1", 0.75) if last else ("accent5", 0.5))
            ctx.track(n, str(v), t.get("prov"))
    if os.environ.get("MH_LIBRARY_TABLES", "1") != "0":        # the library's table look, colours as theme slots; the
        try:                                                   # text, numbers, alignment and widths stay as drawn
            from .library import style_table
            style_table(gf, nrows, len(cols), header_rows=hdr)
        except Exception as _swx:                              # noqa: BLE001
            swallowed(_swx, "forge.render._table")
    MG.paint_marks(gf.table, marks, hdr)
    for cell in gf.table.rows[hdr - 1].cells:                       # whatever the look: the heads keep off their rule
        cell.margin_bottom = max(cell.margin_bottom, Inches(HEAD_AIR))
    _alt(gf, t.get("alt") or "Table")
    gf.rendered_h = sum(hs) + hh + gh
    return gf


# ------------------------------------------------------------------ schema gate (model output -> renderable)
def _txt(v):
    if isinstance(v, dict):                   # a value of 0 is a value: "or" read it as nothing and left the cell blank
        return next((str(v[k]) for k in ("text", "lead", "value") if v.get(k) is not None and str(v[k]).strip()), "")
    return "" if v is None else str(v)


def _row_list(r, cols: list) -> list:
    """A table row as its cells in column order. A row written as a dict keyed by the column headings ({"Next step":
    ..., "Owner": ...}) was read as one cell: _txt found no "text" in it and the whole row drew blank, every cell the
    plan filled. Its values go under the headings they name, the rest in the order written; {"cells": [...]} and
    {"label", "values": [...]} are read the same way."""
    if isinstance(r, list):
        return r
    if not isinstance(r, dict) or "text" in r or "lead" in r or ("value" in r and len(r) <= 2):
        return [r]                                   # one cell that is a dict ({"text", "prov"}), as before
    for k in ("cells", "values"):
        if isinstance(r.get(k), list):
            lab = next((r[x] for x in ("label", "name", "row") if r.get(x) is not None), None)
            return ([lab] if lab is not None else []) + list(r[k])
    key = lambda x: re.sub(r"[^a-z0-9]+", "", _plain(_txt(x)).lower())   # noqa: E731
    by = {key(k): v for k, v in r.items() if k != "prov"}
    heads = [key(c) for c in cols]
    gone = object()
    out = [by.pop(h) if h in by else gone for h in heads]
    rest = list(by.values())                         # keys that name no heading fill the headings no key named
    out = [(rest.pop(0) if rest else "") if v is gone else ("" if v is None else v) for v in out]
    return out + rest


def _plan_value(v) -> str:
    """A cell of the plan as plain text, read without the renderer's normalising (so the check after the draw sees
    what the writer gave even when a reader here drops it): every text or number in it, prov ids left out."""
    if v is None or isinstance(v, bool):
        return ""
    if isinstance(v, (int, float)):
        return f"{v:g}"
    if isinstance(v, dict):
        return " ".join(x for k, y in v.items() if k not in ("prov", "id", "style", "color", "bold", "highlight")
                        for x in [_plan_value(y)] if x)
    if isinstance(v, list):
        return "; ".join(x for x in (_plan_value(y) for y in v) if x)
    return re.sub(r"\*\*", "", str(v)).strip()


def plan_cells(s: dict) -> list[dict]:
    """What the slide's plan puts in each cell of its tables and next steps, as written: [{"kind": "table" | "steps",
    "columns", "rows"}]. Saved with the provenance map, so the check after rendering (validate_pptx.plan_cell_gaps)
    fails a cell the page leaves blank where the plan has data, whatever path drew it."""
    if not isinstance(s, dict):
        return []
    out = []
    tabs = [s.get("table")] + [p.get("table") if isinstance(p.get("table"), dict) else p for p in s.get("parts") or []
                               if isinstance(p, dict) and (p.get("type") == "table" or isinstance(p.get("table"), dict))]
    for t in tabs:
        if not isinstance(t, dict) or not isinstance(t.get("rows"), list):
            continue
        cols = [_plan_value(c) for c in t.get("columns") or []]
        rows = [[_plan_value(c) for c in _row_list(r, t.get("columns") or [])] for r in t["rows"]]
        if cols and rows:                                 # total_row: the check after the draw adds its last row up
            out.append({"kind": "table", "columns": cols, "rows": rows, "total_row": bool(t.get("total_row"))})
    steps = [st for st in s.get("steps") or [] if isinstance(st, dict)]
    if steps and s.get("archetype") == "closing":
        def who(st):
            w_ = " · ".join(_plan_value(st.get(k)) for k in ("owner", "timing") if _plan_value(st.get(k)))
            return "" if w_.lower() in ("owner to confirm", "to confirm", "tbc", "tbd") else w_
        out.append({"kind": "steps", "columns": ["Next step", "What it involves", "Owner and timing"],
                    "rows": [[_plan_value(st.get("action")),
                              "; ".join(x for x in [_plan_value(st.get("detail")), _plan_value(st.get("milestones"))]
                                        if x), who(st)] for st in steps]})
    return out


_META_CELL = re.compile(r"(?i)^\s*(?:(?:n/?a|nm)\s*[:\-–,(]\s*.*|.*\b(?:not stated|not (?:available|given|provided|"
                        r"disclosed|reported|measured)(?: in the (?:sources|facts|evidence|brief))?|no data|unknown|"
                        r"tbd)\s*\.?\s*)$")   # a cell that only reports a gap ("N/A: impact not stated") reads n/a


def _cell(v):
    """A table cell the model wrote as {lead, bullets}: keep the detail, not just the lead. A cell that only says the
    sources are silent ("Not stated") reads n/a: commentary about the evidence belongs in the notes, not the page."""
    t = _cell_text(v)
    if not _META_CELL.match(t):
        return t
    head = re.sub(r"\s*[:;,]\s*[^:;,]*\b(?:not (?:stated|available|given|provided|disclosed|reported|measured)|no data|"
                  r"unknown|tbd)\b[^:;,]*$", "", t).strip(" :;,")       # a figure then a gap note: keep the figure
    head = re.sub(r"\s*[:;,]\s*(?:all|each|every)\s+\w+$", "", head)    # ... and no dangling "all clinics" tail
    return head if re.search(r"\d", head) and not re.match(r"(?i)^\s*n/?a\b", head) else "n/a"


def _cell_text(v):
    if isinstance(v, dict) and v.get("bullets"):
        detail = "; ".join(_txt(b) if isinstance(b, dict) else str(b) for b in v["bullets"])
        lead = _txt(v)
        return f"{lead}: {detail}" if lead else detail
    return _txt(v)


_GAP_RE = re.compile(r"\s*[\(\[]?\[GAP:?\s*([^\]]*)\][\)\]]?")
_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9*$~(])")


def tidy_prose(t: str) -> str:
    """Repair what removing words leaves behind: empty bold markers, doubled spaces, a space before punctuation,
    stacked punctuation (':.', ',.') and a sentence that ends on a dangling 'but'/'and'/'of'."""
    t = re.sub(r"\*\*\s*\*\*", "", t)
    t = re.sub(r"\s{2,}", " ", t)
    t = re.sub(r"\s+([,.;:!?])", r"\1", t)
    t = re.sub(r"([,;:])\s*([.!?])", r"\2", t)
    t = re.sub(r"\(\s*\)", "", t)
    t = re.sub(r"[,;:]?\s+\b(but|and|or|of|with|to|because|while|from|by|for)\s*([.!?])?$",
               lambda m: m.group(2) or "", t.strip(), flags=re.I)
    return t.strip()


def drop_gap_sentences(text: str, gaps: list | None = None) -> str:
    """Prose with a [GAP] marker: the whole sentence that leaned on the missing figure goes (a sentence with a hole
    in it reads as broken: 'market value of $5.5B but.'); what the gap was is recorded in `gaps`."""
    if "[GAP" not in text:
        return text
    if gaps is not None:
        gaps.extend(m.group(1).strip() for m in _GAP_RE.finditer(text))
    keep = []
    for sent in _SENT.split(text):
        if "[GAP" not in sent:
            keep.append(sent)
            continue
        parts = re.split(r"(?<=[,;])\s+", sent)                  # "Margin is 28.9%, net debt [GAP]." keeps
        good = [x for x in parts if "[GAP" not in x]              # "Margin is 28.9%." when what is left is a
        if good and parts[0] in good:                             # leading clause that stands on its own
            head = tidy_prose(" ".join(good)).rstrip(",;")
            from engines.forge.density import _is_clause
            if _is_clause(head):
                keep.append(head if head.endswith((".", "!", "?")) else head + ".")
    return tidy_prose(" ".join(keep))


def _emptied(d: dict) -> bool:
    """A bullet or block whose text was all gap and that has nothing else to show."""
    if "value" in d and not str(d.get("value") or "").strip() and not any(d.get(k) for k in ("text", "lead")):
        return True                                        # a tile whose figure was the gap: its label alone says
    if not any(k in d for k in ("text", "lead")):          # nothing ("European EV charging market estimate")
        return False
    words = "".join(str(d.get(k) or "") for k in ("text", "lead", "label", "value")).strip()
    return not words and not any(d.get(k) for k in ("bullets", "items", "chart", "table", "steps"))


_GAPCELL = re.compile(r"\[GAP[^\]]*\]")
_NA = re.compile(r"(?i)^\s*(n/a|n\.a\.|not available)\s*$")     # a dash is a nil in a finance table, not a gap
_VALUE_HEAD = re.compile(r"(?i)^\s*(value|amount|figure|terms?|number|total|price|size|\$|€|£)\b")


def _is_na(c) -> bool:
    c = re.sub(r"\s*(\^\w+|[¹²³⁴⁵⁶⁷⁸⁹⁰]+)\s*$", "", str(c or ""))     # "n/a¹" is still n/a
    return bool(_NA.match(c)) or bool(_GAPCELL.search(c) and not _GAPCELL.sub("", c).strip())


_ROLE_HEAD = re.compile(r"(?i)^\s*(?:owners?|owner and timing|responsib\w*|accountab\w*|who|lead|timing|when|by when|"
                        r"due(?: date)?|deadline|target date|date)\s*$")


def _role_columns(t: dict, s: dict) -> dict:
    """An owner or timing column (an action table's "Owner", "Timing", "Due") is drawn only when every row fills it,
    as on the next-steps page: grounding takes out the owners and dates the sources do not give, and a column blank in
    rows 3 to 5 shipped (live run, Dec 2026, P24). A column with a hole goes; the values it had are footnoted, so
    nothing sourced is lost and nothing is made up."""
    cols, rows = list(t.get("columns") or []), [list(r) for r in t.get("rows") or [] if isinstance(r, list)]
    if len(cols) < 3 or len(rows) < 2 or t.get("groups") or t.get("heat_grid"):
        return t
    empty = lambda c: not re.sub(r"\*\*", "", str(c or "")).strip() or _is_na(c) or bool(_NA_CELL.match(str(c)))  # noqa: E731
    drop, feet = [], []
    for ci in range(1, len(cols)):
        col = [r[ci] if ci < len(r) else "" for r in rows]
        if not _ROLE_HEAD.match(_plain(cols[ci])) or not any(empty(c) for c in col) or len(cols) - len(drop) <= 2:
            continue
        drop.append(ci)
        have = [(re.sub(r"\*\*", "", str(r[0])), r[ci]) for r in rows if ci < len(r) and not empty(r[ci])]
        if have:
            feet.append(f"{_plain(cols[ci])}: " + "; ".join(f"{b} for {a}" for a, b in have[:3]))   # printed: a
            # note that says what the sources lack is for the presenter only (_META_NOTE)
    if not drop:
        return t
    NT.qa(s, "table columns left out, not filled in every row: " + ", ".join(_plain(cols[ci]) for ci in drop))
    keepc = [ci for ci in range(len(cols)) if ci not in drop]
    t = dict(t, columns=[cols[ci] for ci in keepc], rows=[[r[ci] for ci in keepc if ci < len(r)] for r in rows])
    if t.get("col_widths") and len(t["col_widths"]) == len(cols):
        t["col_widths"] = [t["col_widths"][ci] for ci in keepc]
    if feet:
        s["footnotes"] = list(s.get("footnotes") or []) + feet
    return t


def _table_gaps(t: dict, s: dict) -> dict:
    """A table's gaps, honestly: [GAP] cells are missing values; a row with no value at all goes (in a key-value table such as
    deal terms, a row whose Value is N/A goes: "Equity value: N/A" is not a term); a column that is mostly N/A goes,
    with a footnote that names the few values it had; so does a row most of whose values are missing; whatever is
    left missing reads as a dash, footnoted once (never "N/A" on a slide). What was dropped is
    recorded in the notes. Never invents a value."""
    t = _role_columns(dict(t), s)
    cols, rows = list(t.get("columns") or []), [list(r) for r in t.get("rows") or []]
    gapped = any(_GAPCELL.search(c) for r in rows for c in r)
    if not rows or len(cols) < 2 or not any(_GAPCELL.search(c) or _is_na(c) for r in rows for c in r[1:]):
        return t
    rows = [[_GAPCELL.sub("N/A", c) if _GAPCELL.search(c) and _is_na(c) else _GAPCELL.sub("not available", c)
             for c in r] for r in rows]
    na = lambda c: _is_na(c)                               # noqa: E731
    keyval = len(cols) <= 4 and any(_VALUE_HEAD.match(c) for c in cols[1:2])
    note = lambda m: NT.qa(s, m)  # noqa: E731
    keep, gone = [], []
    for i, r in enumerate(rows):
        vals = r[1:len(cols)]
        if (vals and all(na(c) for c in vals)) or (keyval and len(r) > 1 and na(r[1])):
            gone.append(i)
        else:
            keep.append(i)
    if gone and len(keep) >= 1 and not t.get("heat_grid"):
        note("table rows left out, no value in the sources: " + "; ".join(str(rows[i][0]) for i in gone))
        remap = {old: new for new, old in enumerate(keep)}
        for key in ("highlight_rows", "italic_rows"):
            if t.get(key):
                t[key] = [remap[i] for i in t[key] if i in remap]
        if t.get("total_row") and len(rows) - 1 in gone:
            t["total_row"] = False
        rows = [rows[i] for i in keep]
    feet = []
    if not t.get("groups") and len(rows) >= 2:
        drop = []
        for ci in range(1, len(cols)):
            col = [r[ci] if ci < len(r) else "" for r in rows]
            k = sum(1 for c in col if na(c))
            if k >= 2 and k / len(col) >= 0.5 and len(cols) - len(drop) > 2:   # half or more N/A: the column goes
                drop.append(ci)
                have = [(re.sub(r"\*\*", "", str(r[0])), r[ci]) for r in rows if ci < len(r) and not na(r[ci])]
                feet.append(f"{cols[ci]}: " + ("; ".join(f"{b} for {a}" for a, b in have[:3]) + "; " if have else "")
                            + "not available in the source data for the other rows")
        if drop:
            note("table columns left out, mostly not available: " + ", ".join(cols[ci] for ci in drop))
            keepc = [ci for ci in range(len(cols)) if ci not in drop]
            cols = [cols[ci] for ci in keepc]
            rows = [[r[ci] for ci in keepc if ci < len(r)] for r in rows]
            if t.get("col_widths") and len(t["col_widths"]) == len(keepc) + len(drop):
                t["col_widths"] = [t["col_widths"][ci] for ci in keepc]
            if isinstance(t.get("heat"), dict):
                t["heat"] = {str(keepc.index(int(k))): v for k, v in t["heat"].items()
                             if str(k).isdigit() and int(k) in keepc}
    if len(rows) >= 2 and not t.get("heat_grid"):
        # a row most of whose values are missing goes too (Edita FY2025: "Other | 2.4 | N/A | N/A | N/A" under seven
        # segments with every figure): the one value it had is in the notes
        thin = [i for i, r in enumerate(rows) if i not in set(t.get("highlight_rows") or [])
                and len(r[1:len(cols)]) >= 3 and sum(na(c) for c in r[1:len(cols)]) * 2 > len(r[1:len(cols)])]
        if thin and len(rows) - len(thin) >= 2:
            note("table rows left out, most values not in the sources: " + "; ".join(
                f"{rows[i][0]} ({', '.join(f'{cols[j]} {rows[i][j]}' for j in range(1, min(len(cols), len(rows[i]))) if not na(rows[i][j]))})"
                for i in thin))
            keep = [i for i in range(len(rows)) if i not in thin]
            remap = {old: new for new, old in enumerate(keep)}
            for key in ("highlight_rows", "italic_rows"):
                if t.get(key):
                    t[key] = [remap[i] for i in t[key] if i in remap]
            if t.get("total_row") and len(rows) - 1 in thin:
                t["total_row"] = False
            rows = [rows[i] for i in keep]
    if any(na(c) for r in rows for c in r[1:]):
        # never "N/A" on a slide (house style): a missing value is a dash, as in a financial table, footnoted once
        # (a footnote only when the gap is the sources': an "n/a" the facts themselves give is a plain dash)
        if gapped:
            feet.append("\u2013 not reported in the source")
            note("table contains values not available in the sources")
        rows = [[r[0]] + ["\u2013" if na(c) else c for c in r[1:]] for r in rows]
    if feet:
        s["footnotes"] = list(s.get("footnotes") or []) + feet
    t["columns"], t["rows"] = cols, rows
    return t


DIAGRAM_ITEMS = {"funnel": "stages", "pyramid": "levels", "cycle": "steps", "hub_spoke": "spokes", "venn": "sets",
                 "gantt": "rows", "risk_matrix": "items", "matrix_3x3": "items", "issue_tree": "branches",
                 "market_sizing": "tiers", "tam_sam_som": "tiers"}


def hoist_payload(s):
    """A diagram's items nested under its archetype ({"archetype": "funnel", "funnel": {"stages": [...]}}, or the list
    itself under that name) are lifted to where the renderer reads them; without this the diagram fell back to text
    columns with its stages as loose lines (live water deck, 13 Dec)."""
    if not isinstance(s, dict):
        return s
    a = s.get("archetype")
    key = DIAGRAM_ITEMS.get(a)
    inner = s.get(a) if key else None
    if not key or s.get(key) or not isinstance(inner, (dict, list)):
        return s
    s = dict(s)
    if isinstance(inner, list):
        s[key] = inner
    elif isinstance(inner.get(key), list):
        for k, v in inner.items():
            if k not in s or not s[k]:
                s[k] = v
    else:
        return s
    s.pop(a, None)
    return s


_LISTS = ("bullets", "items", "steps", "milestones", "stages", "footnotes")


def _wordless(v) -> bool:
    """Nothing to read in v: no text and no number, whatever its icon, sources or style say."""
    if isinstance(v, dict):
        return all(_wordless(x) for k, x in v.items() if k not in ("prov", "icon", "style", "type", "kind", "color", "highlight"))
    return all(map(_wordless, v)) if isinstance(v, (list, tuple)) else v is None or isinstance(v, bool) or not str(v).strip()


def drop_blanks(v):
    """v without the entries that hold no words: an empty bullet was drawn as a dot with nothing after it, an empty step
    as a number, an empty table row as an empty line. A step with a detail and no action is named by its detail."""
    if isinstance(v, list):
        return [drop_blanks(x) for x in v]
    if not isinstance(v, dict):
        return v
    out = {k: drop_blanks([x for x in y if not _wordless(x)] if k in _LISTS and isinstance(y, list) else y)
           for k, y in v.items()}
    if "action" in out and _wordless(out["action"]) and isinstance(out.get("detail"), str):
        out["action"], out["detail"] = out["detail"], ""
    rows = out.get("rows")
    if isinstance(rows, list) and "columns" in out and any(isinstance(r, list) and _wordless(r) for r in rows):
        keep = [i for i, r in enumerate(rows) if not (isinstance(r, list) and _wordless(r))]
        out["rows"] = [rows[i] for i in keep]
        for k in ("highlight_rows", "italic_rows"):
            if isinstance(out.get(k), list):
                out[k] = [keep.index(i) for i in out[k] if i in keep]
    return out


def normalize(s: dict) -> dict:
    """Coerce the shapes models commonly produce into the renderer's shapes (never invents content)."""
    s = dict(drop_blanks(hoist_payload(s)))
    g_ = s.get("grid")
    if s.get("archetype") == "grid" and isinstance(g_, dict) and not s.get("parts") and g_.get("parts"):
        s["parts"] = g_["parts"]                          # parts nested in a "grid" object: the same parts
        s.setdefault("layout", g_.get("layout"))
        s.pop("grid", None)
    ex = s.get("exhibit")
    if not s.get("chart") and isinstance(ex, dict) and isinstance(ex.get("chart"), dict):
        s["chart"] = ex["chart"]                          # the model nested the chart in the exhibit: same chart
    if s.get("archetype") == "football_field" and isinstance(s.get("chart"), dict):
        s["chart"] = dict(s["chart"], kind="range")
    if isinstance(s.get("chart"), dict) and _is_bridge(s["chart"]):
        s["chart"] = dict(s["chart"], kind="waterfall")   # start + steps = end: draw it as the bridge it is
    try:
        from .chart_auto import annotate_slide            # the annotation the message needs, from the data and takeaway
        s = annotate_slide(s)
    except Exception as _e:  # noqa: BLE001 - an annotation is never worth a lost slide
        swallowed(_e, "engines.forge.render.normalize")
    t = s.get("table")
    if isinstance(t, dict):
        t = dict(t)
        cell_prov = [p for r in t.get("rows") or [] if isinstance(r, list) for c in r if isinstance(c, dict)
                     for p in (c.get("prov") or []) if isinstance(c.get("prov"), list)]
        if cell_prov:                                     # sources the model put on cells stay the table's sources
            t["prov"] = list(dict.fromkeys(list(t.get("prov") or []) + cell_prov))
        t["columns"] = [_txt(c) for c in t.get("columns") or []]
        t["rows"] = [[_cell(c) for c in _row_list(r, t["columns"])] for r in t.get("rows") or []]
        s["table"] = _table_gaps(t, s)
    if isinstance(s.get("parts"), list):                  # a grid's table parts get the same treatment
        ps = []
        for prt in s["parts"]:
            if isinstance(prt, dict) and prt.get("type") == "table":
                inner = isinstance(prt.get("table"), dict)
                tb = dict(prt["table"] if inner else prt)
                tb["columns"] = [_txt(c) for c in tb.get("columns") or []]
                tb["rows"] = [[_cell(c) for c in _row_list(r, tb["columns"])] for r in tb.get("rows") or []]
                tb = _table_gaps(tb, s)
                prt = dict(prt, table=tb) if inner else dict(prt, **tb)
            ps.append(prt)
        s["parts"] = ps
    for key in ("bullets",):
        if isinstance(s.get(key), list):
            s[key] = [b if isinstance(b, dict) else {"text": str(b)} for b in s[key]]
    for r in s.get("rows") or []:
        if isinstance(r, dict):
            r["cells"] = [c if isinstance(c, dict) else {"lead": "", "bullets": [str(c)]} for c in r.get("cells") or []]
    if isinstance(s.get("callout"), list):
        s["callout"] = {"bullets": s["callout"]}
    if isinstance(s.get("source"), str):
        s["source"] = {"text": s["source"]}
    for k in list(s):                                      # an arrow is a shape the renderer draws, never a typed
        if k not in ("notes", "prov", "calcs", "title_prov"):   # character (user review): "84% → 76%" reads
            s[k] = unarrow(s[k])                                # "84% to 76%"
            s[k] = uncurrency(s[k])                             # "$$88MM" reads "$88M"
    gaps = []
    gap_re = re.compile(r"\s*[\(\[]?\[GAP:?\s*([^\]]*)\][\)\]]?")

    def scrub(v):                                          # prose: a gap is removed and noted, never shown
        if isinstance(v, str) and "[GAP" in v:
            return drop_gap_sentences(v, gaps)
        if isinstance(v, list):
            out = []                                       # a bullet that was only a gap goes, not an empty dot
            for x in v:
                y = scrub(x)
                had_gap = "[GAP" in json.dumps(x, default=str)
                if had_gap and (y == "" or (isinstance(y, dict) and _emptied(y))):
                    continue
                out.append(y)
            return out
        if isinstance(v, dict):
            return {k: (x if k in ("table", "chart", "prov", "notes") else scrub(x)) for k, x in v.items()}
        return v
    for k in list(s):
        if k not in ("table", "chart", "prov", "notes", "footnotes"):   # sources too: a footer showed it
            s[k] = scrub(s[k])
    if isinstance(s.get("footnotes"), list):               # footnotes keep their numbering: the gap is named
        s["footnotes"] = [tidy_prose(_FACT_IDS.sub("", gap_re.sub(" not available in the sources", f)))
                          if isinstance(f, str) else f for f in s["footnotes"]]
    if isinstance(s.get("source"), dict) and isinstance(s["source"].get("text"), str):
        s["source"] = dict(s["source"], text=_FACT_IDS.sub("", s["source"]["text"]).strip())
    if gaps:
        NT.qa(s, "Not available in the sources, left out of the text: " + "; ".join(g for g in gaps if g))
    if s.get("archetype") == "grid" and isinstance(s.get("parts"), list):
        s["parts"] = copy.deepcopy(s["parts"])            # normalize works on a copy: the writer's slide is kept
        _thin_charts(s)
    if "stats" in s:
        for k in ("parts", "metrics"):                     # appended to here: on a copy, never the writer's list
            if isinstance(s.get(k), list):
                s[k] = copy.deepcopy(s[k])
        _top_stats(s)                                      # no archetype draws a top-level "stats": it vanished
    _label_stops(s)                                        # "Pass." as a row label reads as a sentence fragment
    if s.get("archetype") == "grid" and isinstance(s.get("parts"), list):
        _grid_strays(s)                                    # a grid draws only its parts: the rest would vanish
    for k in ("title", "title_right"):                       # no "…" continuation: reviewers read it as cut off
        if isinstance(s.get(k), str):
            s[k] = re.sub(r"^\s*(?:\.\.\.|…)\s*", "", re.sub(r"\s*(?:\.\.\.|…)\s*$", "", s[k]))
            if k == "title_right" and s[k][:1].islower():
                s[k] = s[k][:1].upper() + s[k][1:]
    for k in ("title", "title_right"):
        if isinstance(s.get(k), str) and s[k].rstrip().endswith(".") and not s[k].rstrip().endswith("..."):
            s[k] = s[k].rstrip()[:-1]
    if isinstance(s.get("footnotes"), str):
        s["footnotes"] = [s["footnotes"]]
    if isinstance(s.get("footnotes"), list):                # {"text", "prov"} from some writers: the text is the
        s["footnotes"] = [str(f.get("text") or "") if isinstance(f, dict) else f   # note; a dict crashed the page
                          for f in s["footnotes"]]           # and its fallback, leaving a title over a blank body
        s["footnotes"] = [f for f in s["footnotes"] if not isinstance(f, str) or f.strip()]
        s["footnotes"] = _distinct_notes(s["footnotes"])
    _subtitle_not_heading(s)
    for c in [s.get("chart")] + [p.get("chart") for p in s.get("parts") or [] if isinstance(p, dict)]:
        _one_sided_tornado(c)
    _no_working_words(s)
    return s


_FACTS_WORD = re.compile(r"\b([Tt])he (fact base|facts(?: given| provided| supplied)?)\b")


def _plain_words(v):
    if isinstance(v, str):                       # singular stays singular: "the fact base has" / "the facts have"
        return _FACTS_WORD.sub(lambda m: m.group(1) + ("he source material" if m.group(2) == "fact base"
                                                       else "he reported figures"), v)
    if isinstance(v, list):
        return [_plain_words(x) for x in v]
    if isinstance(v, dict):
        return {k: (x if k in _KEEP_WORDS else _plain_words(x)) for k, x in v.items()}
    return v


_KEEP_WORDS = {"notes", "prov", "id", "node", "archetype", "kind", "type", "layout", "look", "icon", "unit"}


def _no_working_words(s: dict) -> None:
    """'The facts' is the pipeline's word for its working file, not the reader's: "the facts give no mix or cost
    bridge" ran on five of six pages of a board deck (0.0.40). On the page it reads "the reported figures". "The fact
    that" is ordinary English and stays."""
    for k in list(s):
        if k not in _KEEP_WORDS:
            s[k] = _plain_words(s[k])


def _one_sided_tornado(c) -> None:
    """A tornado mirrors two series; with one it is a comparison of bars. 0.0.40: "revenue +12% against opex +9%"
    as a one-series tornado fell back to two bare figures in a 7 in region; drawn as columns with the gap marked."""
    if isinstance(c, dict) and c.get("kind") == "tornado" and \
            len([se for se in c.get("series") or [] if isinstance(se, dict)]) == 1:
        c["kind"] = "column" if len(c.get("categories") or []) <= 4 else "bar"


def _note_words(t: str) -> set:
    return set(re.findall(r"[a-z0-9.%$]+", str(t).lower()))


def _distinct_notes(notes: list) -> list:
    """0.0.40: a footnote that restates an earlier one in other words goes ("each dollar of revenue costs less to
    deliver" and "each dollar of revenue costs the company less to deliver" ran on consecutive lines)."""
    out, seen = [], []
    for f in notes:
        w = _note_words(f) if isinstance(f, str) else None
        if w and any(len(w & o) / max(1, len(w | o)) >= 0.75 for o in seen):
            continue
        if w:
            seen.append(w)
        out.append(f)
    return out


def _subtitle_not_heading(s: dict) -> None:
    """A subtitle that only repeats the heading of the exhibit under it goes: the same line twice, one above the other
    (0.0.40: "Monthly churn, % of installed base, Q2 to Q3" as both)."""
    sub = s.get("subtitle")
    if not isinstance(sub, str) or not sub.strip() or s.get("archetype") != "grid":
        return
    norm = lambda t: re.sub(r"[^a-z0-9%]+", " ", str(t).lower()).strip()  # noqa: E731
    # 0.0.41: the subtitle stays and the exhibit's own heading goes. The subtitle sits in the fixed title zone, so a
    # page keeps the same top as its neighbours; dropping it instead moved the measure under the rule and the title
    # down with it. A heading that is the head of the subtitle ("Monthly churn, % of customers" under "Monthly churn,
    # % of customers, Q2 to Q3") is the same line too.
    for p in s.get("parts") or []:
        if not isinstance(p, dict) or not p.get("heading"):
            continue
        h = norm(p["heading"])
        if h and (h == norm(sub) or (norm(sub).startswith(h + " ") and len(h.split()) >= 3)):
            p.pop("heading", None)


REQUIRED = {"closing": ["steps"], "next_steps": ["steps"], "challenge_matrix": ["columns", "rows"], "exhibit_argument": ["chart", "blocks"],
            "table_focus": ["table"], "bar_takeaway": ["chart"], "column_trend": ["chart"], "line_trend": ["chart"],
            "waterfall_bridge": ["chart"], "stacked_composition": ["chart"], "football_field": ["chart"],
            "benchmark": ["benchmark"], "executive_summary": ["points"],
            "grid": ["parts"], "decision": ["exhibits"]}


_BRIDGE_END = re.compile(r"(?i)total|offer|end|pro ?forma|implied|result|=|price|value|net|after|exit|target")


def _is_bridge(c: dict) -> bool:
    """A single-series bar/column chart whose first value plus the middle steps equals its last value, ending on a
    total-like category (unaffected price + premium = offer price): a bridge, drawn as a waterfall."""
    if c.get("kind") not in (None, "bar", "column") or len(c.get("series") or []) != 1:
        return False
    cats = [str(x) for x in c.get("categories") or []]
    v = c["series"][0].get("values") if isinstance(c["series"][0], dict) else None
    if not v or len(v) != len(cats) or not 3 <= len(v) <= 8 or not all(isinstance(x, (int, float)) for x in v):
        return False
    if not _BRIDGE_END.search(cats[-1]) or abs(v[-1]) < 1e-9:
        return False
    return abs(v[0] + sum(v[1:-1]) - v[-1]) <= 0.002 * abs(v[-1]) and any(abs(x) > 0 for x in v[1:-1])


FF_MIN_METHODS = 3          # a football field is a comparison of methods: fewer than three is a range, not a field


def range_problems(c: dict) -> list[str]:
    """Football field: two series (low, high), one value each per method, >= 3 methods, and every range and marker in
    one unit (a per-share offer against enterprise-value ranges in $B is not one chart)."""
    se = [x for x in c.get("series") or [] if isinstance(x, dict)]
    cats = c.get("categories") or []
    if len(se) != 2 or any(len(x.get("values") or []) != len(cats) for x in se):
        return ["a football field needs two series (low, high) with one value per method"]
    if any(not isinstance(v, (int, float)) for x in se for v in x["values"]):
        return ["football field values must be numbers"]
    bad = [cats[i] for i, (a, b) in enumerate(zip(se[0]["values"], se[1]["values"])) if a > b]
    if bad:
        return [f"low above high for {', '.join(map(str, bad))}"]
    if cats and all(abs(a - b) < 1e-12 for a, b in zip(se[0]["values"], se[1]["values"])):
        return ["every method has the same low and high, so there are no ranges to draw; "
                "a football field needs a low and a high that differ for each method"]
    out = []
    if len(cats) < FF_MIN_METHODS:
        out.append(f"a football field with {len(cats)} method{'s' if len(cats) != 1 else ''} is not a valuation "
                   f"comparison; it needs >= {FF_MIN_METHODS} methods (comps, precedents, DCF, ...) in the offer's unit")
    lo, hi = min(se[0]["values"]), max(se[1]["values"])
    for m in range_markers(c):
        v = m["value"]
        if hi > 0 and (v > 2.5 * hi or (lo > 0 and v < lo / 2.5)):
            out.append(f"the {m['label'] or 'marker'} ({v:g}) is not in the ranges' unit ({lo:g}-{hi:g}); per-share "
                       "values and enterprise values cannot share one axis")
            break
    if re.search(r"(?i)\$\s?b\b|bn|billion|\bEV\b|enterprise", " ".join(map(str, cats))) and \
            re.search(r"(?i)per share|/\s*sh", json.dumps(c.get("unit", "")) + json.dumps(range_markers(c))):
        out.append("the methods mix enterprise values and per-share values; one unit per football field")
    return out


REF_ROW = re.compile(r"52.?w(?:ee)?k|trading range|analyst|price target|broker|for reference", re.I)


def range_markers(c: dict) -> list[dict]:
    """The vertical reference lines of a football field (offer, current price, ...): `markers` or one `marker`;
    an annotation with a value ({"value": 154.2, "text": "Current: $154"}) is a marker too, never dropped."""
    ms = c.get("markers") if isinstance(c.get("markers"), list) else [c.get("marker")] if c.get("marker") else []
    ms = list(ms) + [dict(a, label=a.get("label") or a.get("text")) for a in (c.get("annotations") or [])
                     if isinstance(a, dict) and isinstance(a.get("value"), (int, float)) and not ms]
    out = []
    for m in ms:
        if isinstance(m, dict) and isinstance(m.get("value"), (int, float)):
            out.append({"label": str(m.get("label") or "").strip(), "value": float(m["value"]),
                        "prov": m.get("prov") if isinstance(m.get("prov"), list) else None})
    return out


def _percent_scale(c):
    """A percentage chart given as fractions (0.234 for 23.4%, as a workbook stores it) drew its labels as "0.2%"
    (Dec 2026): when the unit is a percentage, every value is within +-1.5 and the values carry the 3+ decimals of a
    stored fraction, they (and the target or reference line) are put in percent."""
    if not isinstance(c, dict) or not re.search(r"%|percent", str(c.get("unit") or ""), re.I):
        return c
    series = [se for se in c.get("series") or [] if isinstance(se, dict)]
    vals = [float(v) for se in series for v in se.get("values") or [] if isinstance(v, (int, float))]
    if not vals or max(abs(v) for v in vals) > 1.5 or max(abs(v) for v in vals) < 0.01:
        return c
    if sum(1 for v in vals if abs(round(v, 2) - v) > 1e-9) * 2 < len(vals):
        return c                                           # 0.3, 0.5, 1.2: small rates already in percent
    k = lambda v: round(v * 100, 6) if isinstance(v, (int, float)) and not isinstance(v, bool) else v  # noqa: E731
    out = dict(c, series=[dict(se, values=[k(v) for v in se.get("values") or []]) for se in series])
    for key in ("target", "value_line", "reference"):
        if isinstance(c.get(key), (int, float)) and not isinstance(c.get(key), bool):
            out[key] = k(c[key])
        elif isinstance(c.get(key), dict) and isinstance(c[key].get("value"), (int, float)):
            out[key] = dict(c[key], value=k(c[key]["value"]))
    return out


def _clean_chart(c: dict) -> dict:
    """A category with no value in any series is dropped (a site not measured yet is not a bar of zero, and it made
    the whole chart fall back to two bare figures)."""
    c = _percent_scale(c)
    if not isinstance(c, dict) or c.get("kind") in ("bubble", "range", "stats", "waterfall"):
        return c
    cats, series = list(c.get("categories") or []), [se for se in c.get("series") or [] if isinstance(se, dict)]
    keep = [j for j in range(len(cats)) if any(j < len(se.get("values") or []) and
                                                isinstance(se["values"][j], (int, float)) for se in series)]
    if len(keep) == len(cats) or len(keep) < 2:
        return c
    out = dict(c, categories=[cats[j] for j in keep],
               series=[dict(se, values=[se["values"][j] for j in keep]) for se in series])
    if isinstance(c.get("descriptors"), list):
        out["descriptors"] = [c["descriptors"][j] for j in keep if j < len(c["descriptors"])]
    return out


MIXED_UNITS = ("mixed", "various", "multiple", "different units", "several")


def _small_multiples(c: dict) -> bool:
    """Measures with different units as categories of one clustered chart (picks per hour beside an accuracy %):
    drawn as one small chart per measure, each on its own scale."""
    u = str(c.get("unit") or "").strip().lower()
    return (c.get("kind") in ("column", "bar", None) and len(c.get("series") or []) >= 2
            and 2 <= len(c.get("categories") or []) <= 4 and (u in MIXED_UNITS or " and " in u))


def chart_problems(c: dict) -> list[str]:
    """Charts that would mislead: one bar, mixed units in one series, ranks drawn as quantities, short lines."""
    c = _clean_chart(c)
    if not c or c.get("kind") == "bubble" or (isinstance(c, dict) and _small_multiples(c)):
        return []
    if c.get("kind") == "range":
        return range_problems(c)
    from . import chartforms as CF
    kp = CF.kind_problems(c) + CF.annotation_problems(c)
    if kp or c.get("kind") in ("scatter",) + CF.EXTRA_KINDS:
        return kp
    cats = [str(x) for x in c.get("categories") or []]
    series = [se for se in c.get("series") or [] if isinstance(se, dict)]
    out = []
    vals = [float(v) for se in series for v in se.get("values") or [] if isinstance(v, (int, float))]
    # a parenthetical with digits is a qualifier ("Premium (35%)", "Unaffected (5 Nov 2026)"), not a unit
    units = {m.group(0).lower() for cat in cats
             for m in re.finditer(r"\(([^)\d]*)\)|%|\$|thousand|million|share", re.sub(r"\([^)]*\d[^)]*\)", "", cat), re.I)}
    bad = [v for se in series for v in se.get("values") or []
           if not isinstance(v, (int, float)) and not (v is None and (c.get("kind") == "line" or c.get("gaps")))]
    if bad:
        out.append(f"{len(bad)} chart values are not numbers (gap markers or text); chart only the points the facts "
                   "support, or show the numbers you have as a stat stack")
    if c.get("kind") == "waterfall" and len(series) == 1:
        v = [x for x in series[0].get("values") or [] if isinstance(x, (int, float))]
        end_run = _wf_totals(v)[1] if len(v) >= 3 else 0.0
        if len(v) >= 3 and abs(end_run - v[-1]) > max(0.015 * abs(v[-1]), 0.05):
            out.append(f"the bridge does not add up: {v[0]:g} plus the steps (and any subtotals) comes to "
                       f"{end_run:g}, not the end value {v[-1]:g}; a waterfall needs a start total, signed steps in "
                       "the same unit, subtotals equal to the running total, and an end total")
    if len(cats) < 2 and c.get("kind") != "waterfall":
        out.append("a chart with one bar shows nothing; give >= 3 comparable categories or use a stat stack")
    elif (len(cats) == 2 and len(series) == 1 and c.get("kind", "column") in ("bar", "column")
          and any(v == 0 for v in vals) and any(v for v in vals)):
        out.append("one of two bars is zero, so the chart is half empty; show the figure as a stat instead")
    sunits = {bool(re.search(r"%|cagr|share|rate|growth", str(se.get("name", "")), re.I)) for se in series}
    if len(series) > 1 and len(sunits) > 1 and c.get("kind") != "combo":   # a combo puts the rate on its own axis
        out.append("the series mix a percentage with an absolute measure; one chart, one unit")
    if len(units) > 1 or (len(series) == 1 and vals and min(abs(v) for v in vals) > 0
                          and max(abs(v) for v in vals) / min(abs(v) for v in vals) > (10 if len(cats) <= 3 else 40)
                          and len(cats) <= 5
                          and c.get("kind") not in ("waterfall", "pie", "doughnut", "marimekko", "tornado")
                          and not c.get("delta")):   # a stated multiple is the point
        out.append("the chart mixes different measures or units in one series; show one measure in one unit")
    if len(series) == 1 and vals and sorted(vals) == [float(i) for i in range(1, len(vals) + 1)]:
        out.append("the values are ranks 1..n, not quantities; rank in a table or ordered list instead")
    if c.get("kind") == "line" and len(cats) < 4:
        out.append("a line needs >= 4 periods; use columns for fewer")
    return out


def _as_written(v: float, text: str) -> str | None:
    """The figure as the slide's own text writes it ($65.37 per share -> $65.37/sh, $83.0bn, 35%)."""
    if not text:
        return None
    forms = {f"{v:,.2f}", f"{v:,.1f}", f"{v:,.0f}" if v == int(v) else None, f"{v:g}"} - {None}
    for f in sorted(forms, key=len, reverse=True):
        m = re.search(r"(\$?)" + re.escape(f) + r"(?![\d.])\s?((?i:bn|tn|mn|m|b|k)\b|%|x\b|/sh|per share)?", text)
        if m and (m.group(1) or m.group(2)):
            unit = {"per share": "/sh"}.get(m.group(2) or "", m.group(2) or "")
            return f"{m.group(1)}{f}{unit}"
    return None


def part_whole(c: dict) -> dict | None:
    """0.0.34: a single series of shares of one whole (a % unit or a "share" name, the parts adding to 60-100)
    as a doughnut, its zero slices dropped and the rest of the whole as "Rest", or None. A 97% / 2.5% pair was
    turned down as "mixed measures" (a ratio over 10) and shown as two bare numbers; one share on its own (99%)
    became one figure on a half-empty slide. MH_PART_WHOLE=0: neither changes."""
    if not isinstance(c, dict) or os.environ.get("MH_PART_WHOLE", "1") == "0":
        return None
    series = c.get("series") or []
    if len(series) != 1 or c.get("kind", "column") not in ("bar", "column") or c.get("delta") or \
            c.get("target") is not None:
        return None                                        # a target line: the bar chart carries it
    cats, vals = list(c.get("categories") or []), list(series[0].get("values") or [])
    if len(cats) != len(vals) or not all(isinstance(v, (int, float)) and v >= 0 for v in vals):
        return None
    share = "%" in str(c.get("unit") or "") or re.search(r"share|percent", str(series[0].get("name") or ""), re.I)
    if not share or re.search(r"growth|cagr|rate|margin|change|irr|return|yield", str(series[0].get("name") or "") + " " +
                              str(c.get("unit") or ""), re.I):
        return None
    keep = [(str(k), float(v)) for k, v in zip(cats, vals) if v > 0]
    tot = sum(v for _, v in keep)
    if not 1 <= len(keep) <= 5 or tot > 100.5 or (len(keep) == 1 and tot < 80) or (len(keep) > 1 and tot < 90):
        return None                                        # parts of one whole add up to (about) all of it
    if len(keep) > 1 and not chart_problems(c):
        return None                                        # a bar chart that reads well stays one
    if tot <= 99.0:                                        # under a point short is rounding, not a slice
        dec = c.get("decimals") if isinstance(c.get("decimals"), int) else 1
        keep.append(("Rest", round(100 - tot, dec)))
    out = {k: v for k, v in c.items() if k not in ("kind", "categories", "series", "highlight_categories",
                                                   "descriptors", "callout", "auto")}
    out.update({"kind": "doughnut", "categories": [k for k, _ in keep],
                "series": [dict(series[0], values=[v for _, v in keep])], "unit": "%"})
    return out


_ON_SCALE = re.compile(r"^\s*([^\d\s+\-\u2212]{0,3})\s*([+\-\u2212]?\d+(?:[.,]\d+)?)\s*(\D{0,12})$")


def scale_order(c: dict) -> dict:
    """Categories that are points on one scale (+1\u00b0C, +2\u00b0C, +4\u00b0C; 2023, 2024, 2025) read from low to high. Sorted by the
    bar's size they ran backwards: +4\u00b0C, +2\u00b0C, +1\u00b0C."""
    cats, series = (c or {}).get("categories"), (c or {}).get("series")
    if not isinstance(cats, list) or len(cats) < 3 or not isinstance(series, list) or c.get("kind") == "waterfall" or \
            any(not isinstance(e, dict) or len(e.get("values") or []) != len(cats) for e in series):
        return c
    at = [_ON_SCALE.match(str(v)) for v in cats]
    if not all(at) or len({(m.group(1), m.group(3).strip().lower()) for m in at}) != 1:
        return c
    n = [float(m.group(2).replace("\u2212", "-").replace(",", "")) for m in at]
    if any(a <= b for a, b in zip(n, n[1:])):
        return c                                           # only an exact backwards run: any other order was meant
    out = dict(c, categories=cats[::-1], series=[dict(e, values=list(e["values"])[::-1]) for e in series])
    for k in ("descriptors", "_colors"):
        if isinstance(c.get(k), list) and len(c[k]) == len(cats):
            out[k] = c[k][::-1]
    return out


def share_bars(c: dict) -> list | None:
    """0.0.34: separate shares of different wholes in one bar chart ("48% of land had extreme drought", "37% of soils
    dried": percentages, not adding to one whole) as progress bars on a 0-100% track, each with its figure: a
    plain bar chart scaled them to the largest, so its longest bar read as "all of it" (the user's drought slide).
    Stats items with "share", or None. MH_SHARE_BARS=0 keeps the bar chart."""
    if not isinstance(c, dict) or os.environ.get("MH_SHARE_BARS", "1") == "0":
        return None
    series = c.get("series") or []
    unit = str(c.get("unit") or "")
    if len(series) != 1 or c.get("kind", "column") not in ("bar", "column") or not unit.startswith("%"):
        return None
    if c.get("deltas") or re.search(r"(?i)grow|change|increase|decrease|rate|cagr|yoy",
                                    " ".join(str(c.get(k) or "") for k in ("title", "subtitle", "unit", "label"))):
        return None                                        # growth rates or a drawn difference are compared on the
    cats, vals = list(c.get("categories") or []), list(series[0].get("values") or [])
    if not 2 <= len(cats) <= 6 or len(cats) != len(vals) or \
            not all(isinstance(v, (int, float)) and 0 <= v <= 100 for v in vals) or sum(vals) <= 100.5:
        return None
    dec = c.get("decimals") if isinstance(c.get("decimals"), int) else 0
    return [{"value": f"{v:.{dec}f}%", "label": str(k), "share": v / 100} for k, v in zip(cats, vals)]


def stat_stack(c: dict, text: str = "") -> dict:
    """Unrelated headline numbers as big emphasised figures with labels (the consulting way). Each figure keeps its
    unit and precision, taken from how the slide's own text writes it when it does: $48.42/sh, $83.0bn, 35%."""
    items = []
    cunit = str(c.get("unit", "") or "").strip()
    if re.match(r"%\s+\S", cunit):                       # "% of all water": the figure reads 97%, not
        cunit = "%"                                        # "97 % of all water" (the heading names the whole)
    dec = c.get("decimals")
    # the chart's own unit: a ratio/percentage suffix, or a currency with an optional magnitude ($m, €bn, £)
    usfx = {"%": "", "x": "x", "pp": " pp"}.get(cunit.lower())
    cm = re.fullmatch(r"([$€£¥])?\s*(bn|mm|m|k|tn|b)?(\s*/\s*sh)?", cunit, re.I) if usfx is None else None
    other = " " + cunit if cunit and usfx is None and not cm else ""     # a plain unit: 450 stores
    for se in c.get("series") or []:
        for cat, v in zip(c.get("categories") or [], se.get("values") or []):
            if not isinstance(v, (int, float)):
                continue
            cat = str(cat)                                  # categories may be numbers (years)
            ctx_ = f"{cat} {se.get('name', '')}"
            money = bool(cm and (cm.group(1) or cm.group(2)))    # "$M", "€bn": a currency unit is never a percent,
            pct = cunit == "%" or (usfx is None and not other and not money and abs(v) <= 100   # whatever the label
                                   and bool(re.search(r"%|share of|percent|premium|margin|growth", ctx_, re.I)))
            per_share = bool(re.search(r"/\s*sh|per share|price", ctx_, re.I) or (cm and cm.group(3)))
            cur = (cm.group(1) if cm and cm.group(1) else
                   "$" if not (pct or usfx or other) and re.search(r"\$|dollar|price|value|cost|revenue|debt|capex",
                                                                   ctx_ + " " + cunit, re.I) else "")
            mag = ("" if per_share or pct or usfx or other else
                   ((cm.group(2) or "") if (cm.group(2) or "").upper() in ("B", "M") else (cm.group(2) or "").lower())
                   if cm and cm.group(2)
                   else "bn" if re.search(r"\$?bn|billion", ctx_, re.I)
                   else "m" if re.search(r"\$m\b|million", ctx_, re.I) else "")
            d = (dec if isinstance(dec, int) and (v != int(v) or abs(v) < 10) else   # the chart's decimals suit its
                 (2 if per_share and v != int(v) else (1 if v != int(v) else 0)))    # small values: $6,510, not .00
            if per_share:
                d = 2
            num = ("-" if v < 0 else "") + cur + f"{abs(v):,.{d}f}"          # -$4.2m, not $-4.2m
            if not mag and not pct and not per_share and abs(v) >= 100_000:  # a big figure reads $9.2M, never
                q, sfx = (abs(v) / 1e9, "B") if abs(v) >= 1e9 else (abs(v) / 1e6, "M") if abs(v) >= 1e6 \
                    else (abs(v) / 1e3, "K")                                  # $9,200,000 (it wraps in a tile)
                num = ("-" if v < 0 else "") + cur + re.sub(r"\.0$", "", f"{q:.1f}" if q < 100 else f"{q:.0f}") + sfx
            tail = ("/sh" if per_share else "") + (usfx or "") + other
            lab = re.sub(r"^\s*\d+[.)]\s*", "", re.sub(r"\s*\([^)]*\)", "", cat)).strip()
            if len(c.get("series") or []) > 1:
                lab = f"{lab}: {se.get('name', '')}"
            written = _as_written(v, text)
            items.append({"value": written or f"{num}{mag}{'%' if pct else ''}{tail}", "label": lab})
    if 1 < len(items) <= 2 and len(c.get("series") or []) == 1:   # "99% land plants | 0% oceans": the zero
        nz = [it for it, v in zip(items, [v for v in (c["series"][0].get("values") or [])
                                          if isinstance(v, (int, float))]) if v]
        items = nz or items                             # says nothing a figure alone does not
    if len(items) > 6:                                  # keep the first and the last (start and end of a story)
        items = items[:5] + items[-1:]
    return {"kind": "stats", "items": items}


def _stats(ctx, sl, n, c, x, y, w, h):
    """Big figures with labels, spread over the whole exhibit area with hairlines between them."""
    items = c.get("items") or []
    k = max(1, len(items))
    rh = min(1.2, h / k)
    y += (h - rh * k) / 2                                   # a short stack sits centred, not stranded at the top
    big = rh >= 1.25
    vsize, lsize = (40, 16) if big else (28, 14)
    from .parts import _head_w                              # a figure never breaks from its unit ("98M / requests")
    vw = min(w / 2, max([2.6 if big else 1.9] + [_head_w(it["value"], vsize) * 1.1 + 0.25 for it in items]))
    for col in range(24):                                   # the labels start on the page's grid, the figures end a gutter
        gx = span24(col, col)[0]                           # before it: a column of its own invention sat between (P7)
        if x + vw - 0.05 <= gx - (RIGHT - LEFT) / 24 * 0.1 and gx - x <= 0.62 * w:
            vw = gx - 0.1 - x
            break
    ends = [span24(col, col)[0] + span24(col, col)[1] for col in range(24)]
    vend = max([e for e in ends if x + 0.5 < e <= x + vw + 0.1 + 0.01] or [x + vw])
    for i, it in enumerate(items):
        yy = y + i * rh
        _write(_box(sl, x, yy + 0.02, vend - x, rh - 0.1, f"role_subtitle_Stat{i + 1}", MSO_ANCHOR.MIDDLE),
               [{"text": it["value"], "size": vsize, "bold": True, "heading": True, "numbers": False,
                 "color": TC.ACCENT_1}])
        ctx.track(n, str(it["value"]), c.get("prov"))   # the chart's figures keep its sources (P13)
        _write(_box(sl, x + vw + 0.1, yy + 0.02, w - vw - 0.1, rh - 0.1, f"StatLabel{i + 1}", MSO_ANCHOR.MIDDLE),
               [{"text": it["label"], "size": lsize, "numbers": False}])
        if i < k - 1:
            _rule(sl, x, yy + rh, w, TC.ACCENT_5, 0.5, f"StatRule{i + 1}")


def schema_errors(s: dict) -> list[str]:
    """Precise, fixable messages for the repair loop."""
    a = s.get("archetype")
    errs = [f"'{k}' is missing or empty (required for {a})" for k in REQUIRED.get(a, []) if not s.get(k)]
    from .diagrams import ARCHETYPES as DA
    if a in DA:
        from .diagrams import schema_errors as diagram_errors
        return errs + diagram_errors(s)
    if a == "library":                                # a layout from the private slide library (component.py)
        from .component import schema_errors as library_errors
        return errs + library_errors(s)
    if a == "layout":                                 # a built-in layout (layouts.py)
        from .layouts import schema_errors as layout_errors
        return errs + layout_errors(s)
    if a == "decision":                               # exhibits beside their conditions (decision_page.py)
        from .decision_page import errors as decision_errors
        return errs or decision_errors(s)
    if a == "grid":                                   # parts library: each part is checked on its own
        from .parts import grid_errors
        return errs + grid_errors(s)
    t = s.get("table")
    if a in ("table_focus", "table_highlight") and isinstance(t, dict):
        if len(t.get("rows") or []) < 3:
            errs.append("a table needs at least 3 rows of sourced data; with fewer, choose another archetype")
        w = len(t.get("columns") or [])
        cells = [str(c) for r in t.get("rows") or [] for c in r[1:]]
        if cells and sum(1 for c in cells if "[GAP" in c or c.strip().lower() in ("n/a", "")) > 0.3 * len(cells):
            errs.append("over 30% of the table's values are missing; show only rows and columns the facts support")
        if any(len(r) != w for r in t.get("rows") or []):
            errs.append(f"every table row needs {w} cells (one per column)")
    if a == "challenge_matrix":
        rows = s.get("rows") or []
        if not 3 <= len(rows) <= 5:
            errs.append(f"challenge_matrix needs 3-5 rows, got {len(rows)}")
        for i, r in enumerate(rows, 1):
            cells = r.get("cells") or []
            if len(cells) != 2 or not all(c.get("lead") for c in cells if isinstance(c, dict)):
                errs.append(f"row {i}: needs exactly 2 cells, each with a 'lead' sentence and 1-3 bullets")
    if a == "benchmark" and isinstance(s.get("benchmark"), dict):
        k = len(s["benchmark"].get("companies") or [])
        for p in s["benchmark"].get("panels") or []:
            if isinstance(p, dict) and len(p.get("values") or []) != k:
                errs.append(f"benchmark panel '{p.get('title', '')}' needs one value per company ({k}), "
                            f"got {len(p.get('values') or [])}")
    if a == "exhibit_argument" and not s.get("title_right"):
        errs.append("'title_right' is missing: the right half's title continues the left title's thought")
    c = s.get("chart") or {}
    if c and c.get("kind") not in ("bubble", "stats", "histogram", "box_summary") \
            and not (c.get("kind") == "scatter" and c.get("points")) \
            and (not c.get("categories") or not c.get("series")):
        errs.append("chart needs 'categories' and 'series' [{name, values}] with one value per category")
    errs += chart_problems(c) if c.get("kind") != "stats" else []
    return errs


def football_fallback(s: dict) -> dict:
    """A football field without >= 3 comparable methods becomes figures beside the argument (a grid of stats and
    text): each method's range and each reference price as a figure, the takeaway and bullets as the argument."""
    c = s.get("chart") or {}
    unit, dec = c.get("unit", "$"), c.get("decimals")
    items = [{"value": fmt_value(m["value"], unit, dec), "label": re.sub(r"\s*[$€£]?\d[\d,.]*\s*$", "", m["label"])
              or "Reference price", "prov": c.get("prov")} for m in range_markers(c)]
    se = [x for x in c.get("series") or [] if isinstance(x, dict)]
    if len(se) == 2:
        for cat, lo, hi in zip(c.get("categories") or [], se[0].get("values") or [], se[1].get("values") or []):
            if isinstance(lo, (int, float)) and isinstance(hi, (int, float)):
                val = fmt_value(lo, unit, dec) if abs(hi - lo) < 1e-9 else \
                    f"{fmt_value(min(lo, hi), unit, dec)}–{fmt_value(max(lo, hi), unit, dec)}"    # never "$48.42–$48.42"
                items.append({"value": val, "label": str(cat), "prov": c.get("prov")})
    seen, uniq = set(), []                                     # one figure per thing: a price drawn both as a marker
    for it in items:                                           # and as a "range" shows once (the marker's value)
        key = re.sub(r"[^a-z]", "", it["label"].lower().replace("price", ""))
        if key in seen or any(it["value"] == u["value"] for u in uniq):
            continue
        seen.add(key)
        uniq.append(it)
    items = uniq
    tk = s.get("takeaway") or {}
    text = {"type": "text", "lead": tk.get("text", ""), "prov": tk.get("prov"),
            "bullets": [b if isinstance(b, dict) else {"text": str(b)} for b in s.get("bullets") or []]}
    out = {k: v for k, v in s.items() if k not in ("chart", "takeaway", "bullets")}
    NT.qa(out, "football field shown as figures: " + "; ".join(chart_problems(c)))
    if not items:
        return dict(out, archetype="argument_only", blocks=[{"text": text["lead"], "bullets": text["bullets"]}])
    parts = [{"type": "stats", "heading": c.get("title") or s.get("subtitle") or "Valuation reference points",
              "items": items[:4]}]
    if text["lead"] or text["bullets"]:
        parts.append(text)
    out.update(archetype="grid", layout="side_main" if len(parts) == 2 else "full", look="editorial", parts=parts)
    out.pop("subtitle", None)
    return out


def fallback(s: dict) -> dict:
    """When a slide cannot satisfy its archetype, render the evidence it has in the simplest faithful layout."""
    s = dict(s)
    if s.get("archetype") == "grid":
        from .parts import grid_fallback
        return grid_fallback(s)
    from .diagrams import ARCHETYPES as DA
    if s.get("archetype") in DA:
        from .diagrams import fallback as diagram_fallback
        return diagram_fallback(s)
    if s.get("archetype") == "library":
        from .component import fallback as library_fallback
        return library_fallback(s)
    if s.get("archetype") == "layout":
        from .layouts import fallback as layout_fallback
        return layout_fallback(s)
    c = s.get("chart") or {}
    if c.get("kind") == "range" and chart_problems(c):
        return football_fallback(s)
    if c and chart_problems(c):                        # a misleading chart becomes a stat stack, layout kept
        st = stat_stack(c, json.dumps({k: v for k, v in s.items() if k not in ("chart", "table")}, ensure_ascii=False))
        tk = s.get("takeaway")
        st["prov"] = c.get("prov") or s.get("title_prov") or (tk.get("prov") if isinstance(tk, dict) else None)
        if len(st["items"]) < 2:                       # one number is not an exhibit: full-width argument instead
            s["chart"] = None
            s["archetype"] = "argument_only"
            if not s.get("blocks"):
                s["blocks"] = [{"text": "", "bullets": list(s.get("bullets") or [])}]
            if s.get("title_right"):                        # the right half's title leads the text as its intro
                tr = s.pop("title_right").strip(" .…")      # line (glued onto the title it made two sentences)
                s["intro"] = f"**{tr[0].upper() + tr[1:]}**."
            return s                                        # the callout stays a callout (so-what band)
        s["chart"] = st
        if s.get("archetype") in ("exhibit_argument",) and s.get("blocks") and s.get("title_right"):
            return s
        s["archetype"] = "bar_takeaway"
        return s
    if s.get("archetype") in ("table_focus", "table_highlight") and isinstance(s.get("table"), dict):
        t = s["table"]
        keep = [r for r in t.get("rows") or [] if isinstance(r, (list, tuple)) and r
                and not any("[GAP" in str(c) for c in r[1:])]
        said = [[f"{h} {v}" for h, v in zip(t["columns"][1:], r[1:]) if str(v).strip() and not _is_na(v)]
                for r in keep[:6]]                     # a blank cell is left out, never "Owner ;" with nothing
        s["blocks"] = [{"text": (s.get("takeaway") or {}).get("text", ""), "bullets": [
            {"text": f"**{r[0]}**" + (": " + "; ".join(v_) if v_ else "")} for r, v_ in zip(keep[:6], said)]}]
        s["archetype"] = "argument_only"
        return s
    if s.get("archetype") == "challenge_matrix" and s.get("rows"):
        s["blocks"] = [{"text": f"**{_txt(r.get('label'))}**", "bullets": [
            b for cell in r.get("cells") or []
            for b in ([{"text": cell.get("lead", ""), "prov": cell.get("prov") or r.get("prov")}] if cell.get("lead") else [])
            + list(cell.get("bullets") or []) if isinstance(cell, dict)]} for r in s["rows"] if isinstance(r, dict)]
        s["archetype"] = "argument_only"
        return s
    if s.get("chart") and (s["chart"].get("categories") or s["chart"].get("points")):
        s["archetype"] = "bar_takeaway"
        if not s.get("bullets"):
            s["bullets"] = [b for blk in s.get("blocks") or [] for b in (blk.get("bullets") or [])][:4]
        return s
    bullets = [b for blk in s.get("blocks") or [] for b in (blk.get("bullets") or [])] + list(s.get("bullets") or [])
    bullets += list(s["callout"].get("bullets") or []) if isinstance(s.get("callout"), dict) else []
    s["archetype"] = "argument_only"
    s["blocks"] = s.get("blocks") or [{"text": "", "bullets": bullets}]
    return s


def a_argument_only(ctx, s, sl, n):
    """Words-led slide, composed with a visual per block (compose.py): stat figures, a process or icons."""
    from .compose import argument_layout
    argument_layout(ctx, s, sl, n)


def last_line_inset(title: str, w: float, size: float, f, lines: int) -> float:
    """What a cover title box of width w gives up on its far side so that a title of 4 words or more ends on two words, on
    as many lines and with every word whole, whether the program sets it as measured or a little wider or narrower (P26:
    "Harbour Rovers stadium / assessment"). 0 when it already does, or when no width does it."""
    from .visual_check import _lines
    if lines < 2 or len(title.split()) < 4:
        return 0.0
    for k in range(0, 60):                                 # a tenth of an inch at a time
        if w - 0.1 * k < 2.5:
            break
        laid = [_lines(title, w - 0.1 * k, size, f, z) for z in (0.93, 0.97, 1.0)]
        if all(len(ls) <= lines and len(ls[-1].split()) > 1 and not any(ln.endswith(("-", "\u2010", "\u2013")) for ln in ls) for ls in laid):
            return 0.1 * k
    return 0.0


# ------------------------------------------------------------------ archetypes
def a_cover(ctx, s, sl, n):
    """Opening (and end) slide: short accent bar, large serif title, subtitle, hairline, date line, firm label.
    The title stays in the layout's title placeholder so outline view and accessibility tools see it."""
    from . import chrome as CH
    style = CH.cover_style(s)
    if style != "dark":                                    # a brand graphic cover (chrome.py); "dark" is drawn below
        CH.cover_designed(ctx, s, sl, n, style)
        return
    clean = lambda t: re.sub(r"\*\*|\^\w+", "", t or "")
    secs = (getattr(ctx, "sections", None) or []) if s.get("archetype") == "cover" else []
    if getattr(ctx, "agenda_page", False):
        secs = []                                          # an agenda page lists them: one contents list per deck
    secs = secs if 2 <= len(secs) <= 6 else []
    mets = [m for m in (s.get("metrics") or []) if isinstance(m, dict) and str(m.get("value") or "").strip()][:3]
    mets = [] if secs else mets                            # the sections list owns the right half when it is there
    cover_top = COVER_MID - COVER_SPAN / 2
    x, w = LEFT, (colx24(14) if secs else colx24(15 if mets else 17)) - LEFT   # the title keeps the left
    from .common import wrap_lines
    f = _font("head", True)
    size = next((z for z in ((52, 48, 44, 40, 36, 32, 28) if COVER_DARK and secs else
                             (44, 40, 36, 32, 28) if COVER_DARK else (36, 32, 28))
                 if wrap_lines(clean(s["title"]), 0.92 * (w - 0.2), z, f, 0.97) <= 3), 28)
    # 0.0.34: measured 8% narrow, as the renderer's face runs wider: a title measured at three lines set four, grew
    # up from its bottom anchor and ran into the accent bar (the user's water deck cover)
    lines = wrap_lines(clean(s["title"]), 0.92 * (w - 0.2), size, f, 0.97)
    tw_ = w                                                # a last line of one word: narrow the box until the lines
    if lines > 1:                                          # even out at the same count ("... committing / further")
        for k_ in range(1, 16):
            cand = w - 0.2 * k_
            if cand < 0.6 * w or wrap_lines(clean(s["title"]), 0.92 * (cand - 0.6), size, f, 0.97) != lines:   # margin:
                # the renderer's face runs wider than the metrics, and a narrowed title overflowed (P1)
                break
            tw_ = cand
            last = _wrap_last(clean(s["title"]), cand - 0.2, size, f)
            if len(last.split()) >= 3:
                break
    th = lines * _pitch(size, 1.05) / 72 + 0.3
    ty = (4.25 if COVER_DARK else 3.35) - th              # title block ends on a fixed line, whatever its length; on the
                                                           # dark cover the block sits at the optical middle of the page
    sub_z = 16                                             # the deck's own sizes: a new one moved others (P4)
    if secs:                                               # a two-column cover is one block: the accent bar stands on
        sub_h = (0.2 + _need([{"text": clean(s.get("subtitle")), "size": sub_z}], w)) if s.get("subtitle") else 0
        for size in (60, 54, 48, 44, 40, 36, 32, 28):          # the line of the list's top rule, the title starts under
            lines = wrap_lines(clean(s["title"]), 0.92 * (w - 0.2), size, f, 0.97)   # it as large as the block takes,
            th = lines * _pitch(size, 1.05) / 72 + 0.1     # and the subtitle ends on the list's foot
            if lines <= 4 and COVER_LEAD + th + sub_h <= COVER_SPAN and not any(
                    _need_w(w_, size, True) > 0.92 * (w - 0.2) for w_ in clean(s["title"]).split()):
                break                                      # (the owner's water deck: a headline block and a list with
        # no edge in common, afloat on an empty navy page). The block is as tall as the title needs, within limits
        cover_span = min(COVER_SPAN, max(COVER_SPAN - 0.3, COVER_LEAD + th + sub_h + 0.1))
        cover_top = COVER_MID - cover_span / 2
        tw_, ty = w, cover_top + COVER_LEAD
    logo = BRAND.get("logo")                               # full-bleed navy: the title owns the page, no empty white;
    dark = COVER_DARK and not (logo and Path(logo).exists())   # a company logo drawn for white paper keeps the white cover
    ink, soft = (TC.BACKGROUND_1, TC.BACKGROUND_2) if dark else (TC.TEXT_1, TC.TEXT_2)
    if dark:
        bg = _fill(sl, 0, 0, 13.333, 7.5, TC.TEXT_2, "ov_CoverField")
        sp = bg._element
        sp.getparent().remove(sp)
        sl.shapes._spTree.insert(2, sp)                    # behind everything else on the page
    _fill(sl, x, cover_top if secs else ty - 0.32, span24(0, 1)[1], 0.06, TC.ACCENT_1, "CoverBar")
    t = sl.shapes.title
    edge_ = min((colx24(i) + CW for i in range(COLS) if colx24(i) + CW >= x + tw_ - 0.05), default=x + w)
    t.left, t.top, t.width, t.height = Inches(x), Inches(ty), Inches(edge_ - x), Inches(th)   # on a column edge (P7)
    tf = t.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.TOP if secs else MSO_ANCHOR.BOTTOM
    tf.margin_left, tf.margin_right = Inches(0), Inches(last_line_inset(clean(s["title"]), edge_ - x, size, f, lines))
    if secs:
        tf.margin_top = tf.margin_bottom = Inches(0)
    tf.text = clean(s["title"])
    ctx.track(n, clean(s["title"]), s.get("title_prov"))          # cover figures are sourced like any title (P13)
    for p in tf.paragraphs:
        p.alignment = PP_ALIGN.LEFT
        p.line_spacing = Pt(_pitch(size, 1.05))
        for r in p.runs:
            _set_font(r, size, ink, True, heading=True)
    sub = clean(s.get("subtitle"))
    tw, sw_ = set(re.findall(r"[a-z0-9$.]+", clean(s["title"]).lower())), re.findall(r"[a-z0-9$.]+", sub.lower())
    if sw_ and sum(w_ in tw for w_ in sw_) / len(sw_) > 0.6:
        sub = ""                                           # a subtitle that only repeats the title is dropped
    ctx.track(n, sub, s.get("subtitle_prov") or s.get("title_prov"))
    for ph in list(sl.placeholders):
        if ph.placeholder_format.idx == 1:
            if sub:
                sh_ = (sub_h + 0.1) if secs else 1.0
                sy_ = cover_top + cover_span - sh_ if secs else ty + th + 0.15
                ph.left, ph.top, ph.width, ph.height = Inches(x), Inches(sy_), Inches(w), Inches(sh_)
                ph.text_frame.word_wrap = True
                ph.text_frame.vertical_anchor = MSO_ANCHOR.BOTTOM if secs else MSO_ANCHOR.TOP
                if secs:
                    ph.text_frame.margin_bottom = Inches(0.02)
                ph.text_frame.margin_left = Inches(0)
                ph.text = sub
                for p in ph.text_frame.paragraphs:
                    p.alignment = PP_ALIGN.LEFT
                    for r in p.runs:
                        _set_font(r, sub_z, soft)
            else:
                ph._element.getparent().remove(ph._element)
    if secs:                                               # the story's sections down the right: what the deck
        sx = colx24(16)                                    # answers, in order; the 01, 02 marks on every later page
        sw = RIGHT - sx                                    # refer back to them
        rh = cover_span / len(secs)                        # rows of one height from the title's line to its foot
        stext = [clean(sec["title"]) for sec in secs]
        pad = 0.14                                         # each row holds its text between its rules: the size
        for sec_z in (18, 16, 15, 14, 13, 12):             # steps down until the longest fits, then rows share the
            needs = [_need([{"text": t_, "size": sec_z}], sw - 0.7, 0.94) + pad for t_ in stext]   # span by need
            if max(needs) <= rh or sum(max(nd, 0.5) for nd in needs) <= cover_span:
                break
        rows = [rh] * len(secs) if max(needs) <= rh else [max(nd, 0.5) * cover_span / max(
            cover_span, sum(max(nd_, 0.5) for nd_ in needs)) for nd in needs]
        sy = cover_top
        yy = sy
        for k, sec in enumerate(secs):
            rk = rows[k]
            _write(_box(sl, sx, yy, 0.62, rk, f"ov_CoverSecNo{k + 1}", MSO_ANCHOR.MIDDLE),
                   [{"text": f"{k + 1:02d}", "size": 20, "bold": True, "heading": True, "numbers": False,
                     "color": TC.ACCENT_1 if not dark else TC.ACCENT_2}])
            _write(_box(sl, sx + 0.7, yy, sw - 0.7, rk, f"ov_CoverSec{k + 1}", MSO_ANCHOR.MIDDLE),
                   [{"text": stext[k], "size": sec_z, "numbers": False, "color": ink}])
            if k < len(secs) - 1:
                _rule(sl, sx, yy + rk, sw, TC.ACCENT_1 if dark else TC.ACCENT_5, 0.5, f"ov_CoverSecRule{k + 1}")
            yy += rk
        for nm, yy in (("ov_CoverSecRuleTop", sy), ("ov_CoverSecRuleEnd", sy + sum(rows))):   # the list framed
            _rule(sl, sx, yy, sw, TC.ACCENT_1 if dark else TC.ACCENT_5, 0.5, nm)                # top to foot
    if mets:                                               # the cover's empty right half carries the decision's size
        mx = colx24(16) + 0.2
        mw, top, bot = RIGHT - mx, 1.55, 6.25
        mh = (bot - top) / len(mets)
        for i, m in enumerate(mets):
            my = top + i * mh
            if i:
                _rule(sl, mx, my, mw, TC.ACCENT_1 if dark else TC.ACCENT_5, 0.5, f"CoverMetricRule{i}")
            _write(_box(sl, mx, my + 0.1, mw, 0.7, f"role_numeral_CoverMetric{i + 1}"),
                   [{"text": clean(str(m["value"])), "size": 34, "bold": True, "heading": True, "numbers": False,
                     "color": TC.ACCENT_2 if dark else TC.ACCENT_1}])
            ctx.track(n, str(m["value"]), m.get("prov") or s.get("title_prov"))
            _write(_box(sl, mx, my + 0.82, mw, max(0.3, mh - 0.95), f"CoverMetricLabel{i + 1}"),
                   [{"text": clean(str(m.get("label") or "")), "size": 13, "numbers": False, "color": soft}])
    _rule(sl, LEFT, 6.55, RIGHT - LEFT, TC.ACCENT_1 if dark else TC.ACCENT_5, 0.5, "CoverRule")
    if s.get("date"):
        _write(_box(sl, LEFT, 6.65, 6.0, 0.3, "Date"), [{"text": clean(s["date"]), "size": 11, "numbers": False,
                                                         "color": soft}])
    if not dark:                                           # a logo drawn for white paper stays off the dark field
        _logo(sl, RIGHT, 0.5, 0.55, 2.6, "ov_Logo", x_left=LEFT)
    CH._cover_logos(sl, RIGHT, 0.45, plate=dark, align_right=True)   # client and advisor logos (a plate on navy)
    CH.top_row(ctx, s, sl, light=dark)
    cover_label = (BRAND.get("footer") if BRAND.get("footer_every") else None) or s.get("firm") or \
        BRAND.get("firm") or FIRM                          # "Footer on every slide": the cover too
    _write(_box(sl, colx(9), 6.65, RIGHT - colx(9), 0.3, "Firm"),
           [{"text": cover_label, "size": 11, "bold": True, "numbers": False, "align": PP_ALIGN.RIGHT,
             "color": ink}])


def _as_columns(ctx, s, sl, n, items, mode):
    """Items drawn as columns under their markers (compose: numbered chevrons or icons), the body's full height."""
    from .compose import _columns
    notes = s.get("footnotes") or []
    notes_h = _notes_h(notes) if notes else 0
    bottom = FOOT_RULE_Y - 0.06 - notes_h if notes else BODY_B
    if notes:
        ctx.notes_top = FOOT_RULE_Y - 0.03 - notes_h
    y = BODY_Y + 0.1
    _columns(ctx, s, sl, n, items, mode, y, bottom - y)


def _closing_rows(ctx, s, sl, n, steps, ww_of) -> bool:
    """Two to four short next steps as full rows in large type (parts.draw_step_rows): as lines of a table they stood
    2 in apart on an empty page."""
    from . import parts as PT
    units = [{"head": _txt(st.get("action")).replace("**", ""), "when": "", "figure": None, "prov": st.get("prov"),
              "foot": ww_of(st), "bullets": [{"text": _txt(b), "prov": st.get("prov")} for b in
                                             [st.get("detail"), *(st.get("milestones") or [])[:3]] if _txt(b).strip()]}
             for st in steps]
    notes = s.get("footnotes") or []
    bottom = BODY_B - (_notes_h(notes) + 0.02 if notes else 0)
    full = any(u["bullets"] for u in units)
    if full and not all(u["bullets"] for u in units):       # what some steps say stands under their own action (a_closing): as
        return False                                         # a column it left three of four fields blank under its heading
    headed = full and not s.get("recalls")                   # a closing that recalls is no list of steps: no "Next step" over it
    top = BODY_Y + (0.36 if headed else 0)                   # the same column heads as the page of three or more steps
    plan = PT.step_rows_plan(units, RIGHT - LEFT, bottom - top, side=False)
    if plan and not full and plan["rh"] > SP.HOLLOW_MIN:
        plan = None
    icons = None if plan else PT._unit_icons(sl, s, units)
    cols = None if plan else PT.step_columns_plan(units, RIGHT - LEFT, bottom - BODY_Y, icons)
    if cols and len(steps) < 3 and not any(len(st.get("milestones") or []) > 3 for st in steps):
        if notes:
            ctx.notes_top = FOOT_RULE_Y - 0.03 - _notes_h(notes)
        owned = all(u["foot"] for u in units)                # who and by when stand under their own words at the foot
        if owned:
            cols = dict(cols, body=min(cols["body"] + 0.4, bottom - BODY_Y - cols["head"]))
        PT.draw_step_columns(ctx, sl, n, [dict(u, foot="") for u in units] if owned else units,
                             (LEFT, BODY_Y, RIGHT - LEFT, bottom - BODY_Y), cols, icons=icons)
        if owned:
            size, w = min(16, cols.get("words") or PT.WORDS[cols["size"]]), cols["cw"] - 0.5
            two = any(_need_w(u["foot"], size, True) > 0.94 * w for u in units)      # too long for one line in one step: the
            foot = lambda u: [{"text": t, "size": size, "bold": True, "numbers": False, "color": TC.TEXT_2}         # noqa: E731
                              for t in (u["foot"].split(" · ") if two else [u["foot"]])]     # owner over the date in all
            high = max(_need(foot(u), w) for u in units)
            y = BODY_Y + PT.columns_top(cols, bottom - BODY_Y) + cols["head"] + cols["body"] - 0.15 - high
            head = "Owner and timing" if all(st.get("owner") and st.get("timing") for st in steps) else \
                "Owner" if any(st.get("owner") for st in steps) else "Timing"
            for j, u in enumerate(units):
                x = LEFT + j * (cols["cw"] + GUT) + 0.25
                _write(_box(sl, x, y - 0.28, w, 0.26, f"role_subtitle_Head{len(head)}_{j + 1}", MSO_ANCHOR.BOTTOM),
                       [{"text": head, "size": 12, "numbers": False, "color": TC.TEXT_2}])
                _write(_box(sl, x, y, w, high, f"When{j + 1}", MSO_ANCHOR.TOP), foot(u), ctx, n)
        return True
    if not plan or any(len(st.get("milestones") or []) > 3 for st in steps):
        return False
    if notes:
        ctx.notes_top = FOOT_RULE_Y - 0.03 - _notes_h(notes)
    if headed:
        who, when = (any(st.get(k) for st in steps) for k in ("owner", "timing"))
        heads = [(LEFT, plan["lw"], "Next step"), (LEFT + plan["lw"] + 0.3, plan["tw"], "What it involves")]
        if plan["ow"] and all(u["foot"] for u in units):
            heads.append((RIGHT - plan["ow"], plan["ow"], "Owner and timing" if who and when else "Owner" if who else "Timing"))
        for x, w, t in heads:
            _write(_box(sl, x, BODY_Y - 0.06, w, 0.3, f"role_subtitle_Head{len(t)}", MSO_ANCHOR.BOTTOM),
                   [{"text": t, "size": T["head"], "bold": True, "numbers": False}])
    PT.draw_step_rows(ctx, sl, n, units, (LEFT, top, RIGHT - LEFT, bottom - top), plan,
                      field="Detail" if full else None)      # the name the check of blank cells reads
    return True


def a_closing(ctx, s, sl, n):
    """Closing slide: the next steps as numbered rows (action, detail, owner/timing) spread over the body; next to a
    table-like slide (plan_forms), a numbered process: a chevron per step, its detail, then owner and timing."""
    _header(ctx, s, sl, n)
    steps = [st if isinstance(st, dict) else {"action": str(st)} for st in (s.get("steps") or [])][:6]
    if s.get("_form") == "columns" and 2 <= len(steps) <= 5:
        items = []
        for st in steps:
            bl = []
            if st.get("detail"):
                bl.append({"text": st["detail"], "prov": st.get("prov")})
            bl += [{"text": m if isinstance(m, str) else _txt(m), "prov": st.get("prov")}
                   for m in (st.get("milestones") or [])[:2]]
            who = [v for v in (st.get("owner"), st.get("timing")) if v]
            items.append({"lead": str(st.get("action", "")).replace("**", ""), "bullets": bl,
                          "prov": st.get("prov"), "foot": who})
        from .compose import columns_h
        notes_ = s.get("footnotes") or []
        avail_ = (FOOT_RULE_Y - 0.06 - _notes_h(notes_) if notes_ else BODY_B) - BODY_Y - 0.1
        if columns_h(items, "process", avail_) >= (1 - SP.FILL_GAP) * avail_:
            _as_columns(ctx, s, sl, n, items, "process")
            return
        NT.qa(s, "closing drawn as rows: as columns the steps ended high on the page")   # spacing S1
    # a step the sources give no owner or timing for has none: never a name made up, and never a placeholder like
    # "Owner to confirm" printed in front of a client
    def ww_of(st) -> str:
        w_ = " · ".join(str(v) for v in (st.get("owner"), st.get("timing")) if v)
        return "" if w_.strip().lower() in ("owner to confirm", "to confirm", "tbc", "tbd") else w_
    whos = [ww_of(st) for st in steps]
    # the owner and timing column too is drawn only when every step fills it: grounding takes out the owners and
    # dates the sources do not give, so most plans have them for some steps only, and a column with rows 3 to 5
    # blank under "Owner and timing" shipped (live run, Dec 2026, P24). The steps that have one carry it under their
    # action instead.
    has_when = bool(whos) and all(whos)
    when_under = any(whos) and not has_when
    # a column is drawn only when every step fills it: an empty "What it involves" column under its heading read as
    # unfinished (Daniel, 0.0.19: the density pass had moved every detail to the notes), and so did rows 3 and 4 left
    # blank under it while rows 1 and 2 had text (Daniel, round 2). Details some steps lack go under their action.
    what = [bool(str(st.get("detail") or "").strip() or st.get("milestones")) for st in steps]
    has_what = bool(what) and all(what)
    under = any(what) and not has_what
    few = _closing_rows(ctx, s, sl, n, steps, ww_of) if ctx.variant and len(steps) <= 4 and not s.get("columns") else False
    if few:
        return
    nx = LEFT
    ax, aw = span24(1, 7) if has_what else (span24(1, 18) if has_when else span24(1, 23))
    dx, dw = (span24(8, 18) if has_when else span24(8, 23))
    clear = max(0.0, LEFT + POINT_MARK + 0.18 - ax)           # the box starts on its grid column (P7), its words clear of
    aw -= clear                                               # the icons (spacing S10)
    wx, ww = span24(19, 23)
    y0 = TITLE_RULE_Y + 0.06
    who_ = any(st.get("owner") for st in steps)
    when_ = any(st.get("timing") for st in steps)
    when_head = "Owner and timing" if who_ and when_ else "Owner" if who_ else "Timing"
    heads = [(LEFT, aw + clear + ax - LEFT, s.get("columns", ["Action"])[0] if s.get("columns") else "Next step")] + \
        ([(dx, dw, "What it involves")] if has_what else []) + ([(wx, ww, when_head)] if has_when else [])
    hz = T["head"]                                           # every head on one line: "Owner and timing" wrapped
    while hz > 11 and any(_need_w(t, hz, True) > w - 0.04 for x, w, t in heads):   # up into the section number
        hz -= 1                                              # "04" (Daniel, round 2)
    headed = not s.get("recalls") or bool(s.get("columns"))  # things to remember, thanks or questions are no list of steps
    for x, w, t in heads if headed else []:
        _write(_box(sl, x, y0, w, 0.3, f"role_subtitle_Head{len(t)}", MSO_ANCHOR.BOTTOM),
               [{"text": t, "size": hz, "bold": True, "numbers": False}])
    if headed:
        _rule(sl, LEFT, y0 + 0.36, RIGHT - LEFT, TC.ACCENT_1, 0.75, "HeadRule")
    top, bottom = y0 + (0.46 if headed else 0.1), FOOT_RULE_Y - 0.1
    notes = s.get("footnotes") or []
    if notes:
        notes_h = _notes_h(notes)
        bottom -= notes_h + 0.06
        ctx.notes_top = FOOT_RULE_Y - 0.03 - notes_h

    def cells(st, size):
        a = [{"text": st.get("action", ""), "size": size + (4 if size > T["body"] else 2), "bold": True, "numbers": False,
              "prov": st.get("prov")}]                         # an action that names an amount cites it (P13)
        d = [{"text": st.get("detail", ""), "size": size, "prov": st.get("prov")}] if st.get("detail") else []
        d += [{"text": m if isinstance(m, str) else _txt(m), "size": size, "bullet": True, "space_before": 3,
               "prov": st.get("prov")} for m in (st.get("milestones") or [])[:3]]
        if under:                                             # no column of details: the step's own lines go
            a += [dict(b_, space_before=b_.get("space_before", 3), size=b_["size"] - (0 if b_.get("bullet") else 1))
                  for b_ in d]                                # under its action
            d = []
        who_when = ww_of(st)
        fits = lambda set_, z, k: all(_need_w(w_, z) <= k * ww for w_ in set_)     # noqa: E731
        two = " · " in "".join(whos) and not fits(whos, max(size, 16) if len(steps) <= 3 else size, 0.92)
        lines_ = who_when.split(" · ") if two else [who_when]    # on one line, in large type too; else the owner over the
        said_ = [x_ for w_ in whos for x_ in (w_.split(" · ") if two else [w_])]     # date in every row, not a line that ends
        wz = next((z for z in (size, 14, 12) if z <= size and fits(said_, z, 0.86)), size)        # on the dot between them
        wh = [{"text": x_, "size": wz, "numbers": False, "color": TC.TEXT_2} for x_ in lines_] if has_when and who_when else []
        if when_under and who_when:                           # no owner column: the step's own owner and timing
            a.append({"text": who_when, "size": size - 1, "numbers": False, "color": TC.TEXT_2, "space_before": 3})
        return a, d, wh
    size = T["body"] + (2 if len(steps) <= 3 else 0)          # few steps: larger type before larger gaps
    keep_ms = 3
    while True:
        steps_ = [dict(st, milestones=(st.get("milestones") or [])[:keep_ms]) for st in steps]
        laid = [cells(st, size) for st in steps_]
        need = [max(_need(a, aw), _need(d, dw) if d else 0, _need(wh, ww) if wh else 0, 0.4) + 0.12 for a, d, wh in laid]
        if sum(need) <= bottom - top:
            break
        if size > 10:
            size -= 1
        elif keep_ms > 0:                                    # at the floor: milestones go to the notes, not off-page
            keep_ms -= 1
        else:
            break
    if keep_ms == 3:                                         # room to spare: larger type before larger gaps
        for z in range(size + 1, size + 4):
            bigger = [cells(st, z) for st in steps_]
            nb = [max(_need(a, aw), _need(d, dw) if d else 0, _need(wh, ww) if wh else 0, 0.4) + 0.12
                  for a, d, wh in bigger]
            row_ = (bottom - top) / max(1, len(steps)) + 0.01
            if sum(nb) > 0.8 * (bottom - top) or max(need, default=0) <= row_ < max(nb, default=0):
                break                                            # and never larger than rows of one height hold
            size, laid, need = z, bigger, nb
    if keep_ms < 3:
        cut = [f"{st.get('action')}: " + "; ".join((st.get("milestones") or [])[keep_ms:]) for st in steps
               if (st.get("milestones") or [])[keep_ms:]]
        NT.moved(s, cut)
    if sum(need) > bottom - top:
        ctx.miss(n, "the next steps", int((sum(need) - (bottom - top)) * 30))
    share = (bottom - top) / max(1, len(steps))               # the rows share the body, one height for all of them
    gap = max(0.0, share - sum(need) / max(1, len(steps)))
    if max(need, default=0) <= share + 0.01:
        gap, need = max(0.0, share - max(need, default=0)), [max(need, default=0)] * len(steps)
    from . import auto_icons as AI                                    # each step's own icon where its number was,
    icons = (AI.pick([(st.get("icon"), st.get("action"), st.get("detail")) for st in steps])   # when every step
             if not AI.numbers() else None)                           # has one; MH_ICON_NUMBERS=1 keeps numbers
    if icons and not AI.room(sl, s, len(icons)):
        icons = None
    y = top                                                           # under the last step
    for i, ((a, d, wh), h) in enumerate(zip(laid, need)):
        rh = h + gap
        if i % 2 == 0 and gap > 0.15:                                 # alternate rows on a light band
            _fill(sl, LEFT, y, RIGHT - LEFT, rh - 0.02, TC.BACKGROUND_2, f"ov_RowBand{i + 1}")
        mid = MSO_ANCHOR.MIDDLE                                       # in every deck: words, icon and date on one middle
        if icons:                                                     # the icon says which step: no number
            di = POINT_MARK
            iy = y + 0.04 + (rh - 0.1 - di) / 2
            draw_icon(sl, icons[i], nx, iy, di, TC.ACCENT_1, re.sub(r"\*\*", "", str(steps[i].get("action") or ""))[:60])
            # named ov_Icon_<key> (the default): the deck's one-set pass redraws an icon from its name
        else:
            _write(_box(sl, nx, y + 0.04, 0.5, rh - 0.1, f"role_numeral_{i + 1}", mid),
                   [{"text": str(i + 1), "size": T["num"], "bold": True, "heading": True, "numbers": False,
                     "color": TC.ACCENT_1}])
        act = _box(sl, ax, y + 0.04, aw + clear, rh - 0.1, f"Action{i + 1}", mid)
        act.text_frame.margin_left = Inches(clear)
        _write(act, a, ctx, n)
        if d:
            _write(_box(sl, dx, y + 0.04, dw, rh - 0.1, f"Detail{i + 1}", mid), d, ctx, n)
        if wh:
            _write(_box(sl, wx, y + 0.04, ww, rh - 0.1, f"When{i + 1}", mid), wh, ctx, n)
        y += rh
        if i < len(steps) - 1:
            _rule(sl, LEFT, y - 0.02, RIGHT - LEFT, TC.ACCENT_5, 0.5, f"StepRule{i + 1}")


def a_challenge_matrix(ctx, s, sl, n):
    """Numbered rows (serif numeral, line icon, two-weight label) x 2 columns of lead + bullets, hairlines; next to a
    table-like slide (plan_forms), one icon column per row: its label, then each lens's lead and evidence."""
    _header(ctx, s, sl, n)
    rows_ = [dict(r, label=re.sub(r"^(\*\*)?\s*\d{1,2}[.)]?\s+", r"\1", str(r.get("label") or "")))
             for r in s.get("rows") or [] if isinstance(r, dict)]   # the rows are numbered: "1 Price" said it twice
    s = dict(s, rows=rows_)
    whole = all(len(c.get("bullets") or []) <= 1 for r in rows_ for c in (r.get("cells") or [])[:2] if isinstance(c, dict))
    if s.get("_form") == "columns" and 2 <= len(rows_) <= 4 and whole and not ctx.variant:   # a column takes one line
        heads = [h for h in (s.get("columns") or [])[1:3]] + ["", ""]
        items = []
        for r in rows_:
            bl = []
            for k, c in enumerate((r.get("cells") or [])[:2]):
                c = c if isinstance(c, dict) else {"lead": str(c)}
                head = re.sub(r"^[A-Z]\s*[-–]\s*", "", str(heads[k] or "")).strip()
                head = head if len(head.split()) <= 3 else ""        # "Today", "Action"; a long lens name goes
                lead_ = str(c.get("lead") or "")
                if lead_ and not repeats(lead_, r.get("label", ""), 0.7):   # a lead that repeats the label goes
                    bl.append({"text": (f"**{head}:** " if head else "") + lead_, "prov": c.get("prov")})
                for b in (c.get("bullets") or [])[:1]:
                    b = b if isinstance(b, dict) else {"text": str(b)}
                    if not repeats(b["text"], c.get("lead", ""), 0.7):     # a line that repeats its lead goes
                        bl.append({"text": b["text"], "prov": b.get("prov")})
            items.append({"lead": str(r.get("label", "")).replace("**", ""), "bullets": bl,
                          "prov": r.get("prov")})
        _as_columns(ctx, s, sl, n, items, "icons")
        return
    lx, lw = span24(0, 5)
    ax, aw = span24(6, 14)
    bx, bw = span24(15, 23)
    lab_ = colx24(2) - lx if CLF.frame() and 0.65 <= colx24(2) - lx <= 1.05 else 0.85   # beside the icon, on a client's grid
    heads = (s.get("columns") or ["", "", ""]) + ["", "", ""]
    y0 = TITLE_RULE_Y + 0.06                         # the reference starts the column heads right under the rule
    for x, w, t in ((lx, lw, heads[0]), (ax, aw, heads[1]), (bx, bw, heads[2])):
        _write(_box(sl, x, y0, w, 0.3, f"role_subtitle_Head{len(t)}", MSO_ANCHOR.BOTTOM),
               [{"text": t, "size": DENSE["head"], "bold": True, "numbers": False}])
    _rule(sl, LEFT, y0 + 0.36, RIGHT - LEFT, TC.ACCENT_1, 0.75, "HeadRule")
    rows = s.get("rows") or []

    def blocks(c):
        bl = []
        if c.get("lead"):
            bl.append({"text": c["lead"], "size": DENSE["lead"], "bold": True, "numbers": False, "prov": c.get("prov")})
        for b in c.get("bullets") or []:
            b = b if isinstance(b, dict) else {"text": b}
            bl.append({"text": b["text"], "size": DENSE["cell"], "bullet": True, "space_before": 3, "prov": b.get("prov")})
        return bl
    top = y0 + 0.42
    avail = FOOT_RULE_Y - 0.06 - top                 # rows run to the source rule; footnotes sit in the label column
    notes_ = [footnote_text(t) for t in s.get("footnotes") or [] if footnote_text(t)][:NOTE_MAX]
    one_line = notes_ and all(_need([{"text": f"{i + 1}.  {t}", "size": T["note"], "numbers": False}], lw) <= 0.2
                              for i, t in enumerate(notes_))
    if one_line:                                     # a note of one line each fits the foot of the label column
        ctx.label_col_notes = (lx, lw)
    elif notes_:                                     # longer notes take a full-width band above the source rule,
        nh = _notes_h(notes_)                        # measured, never counted in characters
        avail -= nh + 0.02
        ctx.notes_top = FOOT_RULE_Y - 0.03 - nh

    def fit_rows(rs, size):
        out = []
        for r in rs:
            cells = (r.get("cells") or []) + [{}, {}]
            ba, bb = blocks(cells[0]), blocks(cells[1])
            for b in ba + bb:
                b["size"] = size
            lab = [{"text": r.get("label", ""), "size": size, "bold": True}]
            out.append((ba, bb, max(_need(ba, aw, 0.94), _need(bb, bw, 0.94), _need(lab, lw - lab_, 0.94), 0.45) + 0.08))
        return out
    size = DENSE["cell"]
    laid = fit_rows(rows, size)
    while sum(x[2] for x in laid) > avail and size > s.get("min_size", 10):
        size -= 1
        laid = fit_rows(rows, size)
    grow_to = T["cell"] + (2 * DENSITY["bump"] if DENSITY["mode"] == "read" else max(4, 2 * DENSITY["bump"]))
    level = lambda rs: max((x[2] for x in rs), default=0) * len(rs) <= avail  # noqa: E731
    while not level(laid) and size > max(12, s.get("min_size", 10)):
        size -= 1                                          # rows of one height before larger type
        laid = fit_rows(rows, size)
    while size < grow_to:                                  # short content: larger type before larger gaps (a dense
                                                           # send-ahead keeps its type scale)
        bigger = fit_rows(rows, size + 1)
        if sum(x[2] for x in bigger) > avail * 0.97 or (level(laid) and not level(bigger)):
            break
        size, laid = size + 1, bigger
    keep = len(rows)
    while keep > 1 and sum(x[2] for x in laid[:keep]) > avail:
        keep -= 1                                          # carry the rest to a continuation slide
    if keep < len(rows):
        ctx.carry = dict(s, rows=rows[keep:], title=_cont_title(s["title"]), number_from=s.get("number_from", 1) + keep,
                         _cont=True)
    tall = max((x[2] for x in laid[:keep]), default=0)
    if tall * keep <= avail:                               # rows of one set are one height (spacing S8)
        laid = [(a, b, tall) for a, b, _h in laid]
    gap = max(0.0, (avail - sum(x[2] for x in laid[:keep])) / max(1, keep))   # the rows share the body
    y = top
    first = s.get("number_from", 1)
    for i, (r, (ba, bb, need)) in enumerate(zip(rows[:keep], laid[:keep])):
        rh = need + gap
        if i % 2 == 0 and gap > 0.15:                                 # alternate rows on a light band
            _fill(sl, LEFT, y, RIGHT - LEFT, rh, TC.BACKGROUND_2, f"ov_RowBand{i + 1}")
        mid = gap > 0.15                                      # a tall row centres its content
        lab_h = min(rh - 0.1, _need([{"text": r.get("label", ""), "size": size, "bold": True}], lw - lab_) + 0.06)
        top_ = y + ((rh - max(lab_h, 0.5)) / 2 if mid else 0.0)
        iconed = any(r_.get("icon") for r_ in rows[:keep]) and os.environ.get("MH_ICON_NUMBERS", "0") != "1"
        if not iconed:                                      # icons, or numbers, never both (user, 0.0.34)
            _write(_box(sl, lx, top_, 0.42, 0.5, f"role_numeral_{i + 1}"),
                   [{"text": str(first + i), "size": DENSE["num"], "bold": True, "heading": True, "numbers": False}])
        if r.get("icon"):
            _icon(sl, r["icon"], lx + (0.03 if iconed else 0.36), top_ + 0.03, 0.36,
                  re.sub(r"\*\*", "", r.get("label", "")))
        anc = MSO_ANCHOR.MIDDLE if mid else MSO_ANCHOR.TOP
        _write(_box(sl, lx + lab_, y + 0.06, lw - lab_, rh - 0.1, f"Label{i + 1}", anc),
               [{"text": r.get("label", ""), "size": size, "numbers": False}])
        _write(_box(sl, ax, y + 0.06, aw, rh - 0.1, f"A{i + 1}", anc), ba, ctx, n)
        _write(_box(sl, bx, y + 0.06, bw, rh - 0.1, f"B{i + 1}", anc), bb, ctx, n)
        y += rh
        if i < keep - 1:
            _rule(sl, lx, y, RIGHT - lx, TC.ACCENT_5, 0.5, f"RowRule{i + 1}")


def sowhat_dark(ctx) -> bool:
    """The deck's so-what boxes alternate: navy, then bold text under an accent rule (BCG keeps its dark box rare)."""
    k = getattr(ctx, "_sowhats", 0)
    ctx._sowhats = k + 1
    return k % 2 == 0


def a_exhibit_argument(ctx, s, sl, n):
    """Exhibit on white (left); the argument on a grey half-panel (right) ending in a navy 'so what' with an arrow."""
    ctx.last_side = n                                   # a chart slide after it takes the other composition
    c_ = s.get("chart") if isinstance(s.get("chart"), dict) else {}
    wide = str(c_.get("kind") or "").lower() in ("marimekko", "mekko") or (      # a Mekko or a long bridge reads
        str(c_.get("kind") or "").lower() == "waterfall" and len(c_.get("categories") or []) >= 6)   # across: two
    a0, a1 = (16, 17) if wide else (13, 14)           # thirds of the page, the argument in the last third (p3
    lxx, lw = span24(0, a0 - 1)                       # battery: a half-width Mekko in its names and slivers)
    split = colx24(a0)
    panel = _fill(sl, split, TITLE_RULE_Y + 0.02, RIGHT - split, FOOT_RULE_Y - 0.08 - TITLE_RULE_Y,   # under the
                  TC.BACKGROUND_2, "ov_ArgumentPanel")   # white top; it ends at the right margin, with the title rule
                                                         # and the footer (blind MD review: a panel to the slide edge
                                                         # read as bleeding past the margin)
    _header(ctx, s, sl, n)                              # the standard frame: a full-width title, its rule and the
    rx, rw = span24(a1, 23)                             # section number, like every content slide
    if not OPEN_LOOK:                                   # the text keeps an inset from the grey panel's right edge;
        rw -= PANEL_PAD                                 # open on white, it runs to the grid's right edge (P7)
    tr = s.get("title_right", "")
    pt_y = BODY_Y + 0.08                                # where the argument starts in the panel
    ex = s.get("exhibit") or {}
    if tr:                                              # the panel's heading inside the panel, level with the
        hb_ = [{"text": tr, "size": ARGUMENT["exhibit"], "bold": True, "heading": True, "color": TC.ACCENT_1,
                "numbers": False, "line_spacing": 1.0}]   # exhibit's heading opposite (BCG: one baseline per row)
        hh_ = _need(hb_, rw) + 0.08
        _write(_box(sl, rx, BODY_Y - 0.05, rw, hh_, "role_subtitle_Right"), hb_)
        pt_y = BODY_Y - 0.05 + hh_ + 0.1
    y = BODY_Y - 0.05
    if ex.get("title"):
        tb_ = [{"text": ex["title"], "size": ARGUMENT["exhibit"], "bold": True, "numbers": False}]
        if _need(tb_, lw * 0.88) > 0.4:                   # a long exhibit title steps down before it wraps
            tb_[0]["size"] = ARGUMENT["exhibit"] - 2
        th_ = max(0.32, _need(tb_, lw * 0.88) + 0.06)      # measured narrower: the renderer's face sets bold a little
                                                           # wider, and the unit line under a wrapped title never runs
                                                           # into it
        _write(_box(sl, LEFT, y, lw, th_, "role_subtitle_ExhibitTitle"), tb_)
        y += th_
    if ex.get("unit"):
        ub_ = [{"text": ex["unit"], "size": ARGUMENT["unit"], "numbers": False}]
        uh_ = max(0.26, _need(ub_, lw) + 0.02)
        _write(_box(sl, LEFT, y, lw, uh_, "role_subtitle_ExhibitUnit"), ub_)
        y += uh_ + 0.02
    if ex.get("title") or ex.get("unit"):              # the exhibit's subtitle carries the line, not the titles
        if tr and OPEN_LOOK:                           # both headings end on one rule: the right one hung in the air,
            y = max(y, pt_y - 0.1)                     # its points starting at a height of their own (owner)
            _rule(sl, rx, y, rw, TC.TEXT_1, 0.75, "ov_ArgumentRule")
            pt_y = y + 0.1
        _rule(sl, LEFT, y, lw, TC.TEXT_1, 0.75, "SubtitleRule")
        y += 0.06
    notes = s.get("footnotes") or []                   # the exhibit runs down to the footnotes' first line
    foot = BODY_B - (FOOT_RULE_Y - 0.08 - _notes_h(notes)) if notes else 0
    if notes:
        ctx.notes_top = FOOT_RULE_Y - 0.03 - _notes_h(notes)
        panel.height = Inches(max(1.0, ctx.notes_top - 0.06 - (TITLE_RULE_Y + 0.02)))   # the panel stops above the
    ctx.chart_marks = chart_marks(s.get("chart"), s.get("blocks"))                      # notes, never under them
    _chart(ctx, sl, n, s["chart"], LEFT, y, lw, BODY_B - y - foot)
    ctx.chart_marks = None
    blocks = []
    for blk in s.get("blocks") or []:
        blocks.append({"text": blk["text"], "size": ARGUMENT["intro"], "numbers": False, "space_before": 8, "prov": blk.get("prov")})
        for b in blk.get("bullets") or []:
            b = b if isinstance(b, dict) else {"text": b}
            blocks.append({"text": b["text"], "size": ARGUMENT["bullet"], "bullet": True, "level": 1, "space_before": 3,
                           "prov": b.get("prov")})
    if blocks:
        blocks[0]["space_before"] = 0
    co = dict(s.get("callout") or {})
    said = " ".join(str(b_.get("text") if isinstance(b_, dict) else b_) for blk in s.get("blocks") or []
                    if isinstance(blk, dict) for b_ in [blk] + list(blk.get("bullets") or []))
    if co.get("bullets") and said:                    # a so-what that repeats the points says nothing new
        keep_ = [b_ for b_ in co["bullets"] if not repeats(str(b_.get("text") if isinstance(b_, dict) else b_),
                                                            said, 0.75)]
        co["bullets"] = keep_
    one_ = len(co.get("bullets") or []) == 1             # a single so-what line carries no bullet glyph
    cb = [{"text": b["text"] if isinstance(b, dict) else b, "size": ARGUMENT["callout"], "bullet": not one_,
           "color": TC.BACKGROUND_1, "numbers": False, "space_before": 5,
           "prov": b.get("prov") if isinstance(b, dict) else None} for b in co.get("bullets") or []]
    if cb:                                             # the so-what keeps readable type (12 pt at least): a line
        cb, cut_ = _trim_to_fit(cb, rw - 0.3, 1.3, 10 if DENSITY["mode"] == "read" else 12)   # that does not fit
        # goes to the notes (a dense send-ahead page may set it at 10 pt)
        _cut_note(s, cut_)
    ch = (_need(cb, rw - 0.3) + 0.28) if cb else 0
    cy = BODY_B - foot - ch
    space = cy - pt_y - 0.04
    fits_points = bool(draw_points(ctx, s, sl, n, rx, pt_y, rw, cy - 0.15 - (pt_y),
                                   s.get("blocks"), dry=True))
    blocks, ok = _fit(blocks, rw - 0.1, space, 10)
    if not ok:
        ctx.miss(n, "the argument column", max(5, int(sum(len(b["text"].split()) for b in blocks) * 0.15)))
        blocks, dropped = _trim_to_fit(blocks, rw - 0.1, space, 10)
        _cut_note(s, dropped)
        ok = True
    fitted = min((b["size"] for b in blocks if b.get("bullet")), default=ARGUMENT["bullet"])
    if not fits_points:                                # the text column shrank: the callout follows, never under 12
        for b in cb:
            b["size"] = max(12, min(b["size"], fitted))
    if cb:                                             # callout shrinks with the argument: re-measure and re-seat it
        ch = _need(cb, rw - 0.3) + 0.28
        cy = BODY_B - foot - ch
    if not ok:
        ctx.miss(n, "the argument column", max(5, int(sum(len(b["text"].split()) for b in blocks) * 0.15)))
    if not (POINTS["on"] and fits_points and
            draw_points(ctx, s, sl, n, rx, pt_y, rw, cy - 0.15 - (pt_y), s.get("blocks"))):
        _shape_text(panel, blocks, ctx, n, (rx, pt_y, rw, space - 0.13))   # the argument lives in the panel
    elif cb:                                           # the so-what starts under the last point and ends with the
        low = max((sh.top + sh.height) / 914400 for sh in sl.shapes if (sh.name or "").startswith(("ov_PointCard", "PointRule")))
        up = max(0.0, cy - low - 0.4)                  # chart: points that end early left an inch between the two
        cy, ch = cy - min(up, ch), ch + min(up, ch)
    if cb:
        aw_ = max(0.35, rx - split + 0.03)               # the arrow lives in the gutter: never over the chart's labels
        if sowhat_dark(ctx):
            arr = _fill(sl, rx - aw_ + 0.03, cy + ch / 2 - 0.3, aw_, 0.6, TC.TEXT_2, "ov_SoWhatArrow",
                        MSO_SHAPE.PENTAGON)
            arr.rotation = 180
            box = _fill(sl, rx, cy, rw, ch, TC.TEXT_2, "ov_SoWhat")
        else:                                            # every other so-what: bold dark text under an accent rule
            for b_ in cb:                                # across the column, no box (a navy box on every slide reads
                b_["color"] = TC.TEXT_1                  # as one template; a white box with a bar on its left read
                b_["bold"] = True                        # as a stray box: user review)
            _rule(sl, rx, cy, rw, TC.ACCENT_1, 1.5, "ov_SoWhatRule")
            circled_chevron(sl, rx - 0.22, cy + ch / 2 + 0.02, 0.28, "ov_SoWhatPointer")   # into the conclusion
            _write(_box(sl, rx, cy + 0.04, rw, ch - 0.04, "ov_SoWhat", MSO_ANCHOR.MIDDLE), cb, ctx, n)
            return
        _shape_text(box, cb, ctx, n, (rx + 0.12, cy + 0.06, rw - 0.2, ch - 0.1), MSO_ANCHOR.MIDDLE)


def chart_marks(chart, blocks) -> dict:
    """{category index: point number} for the bars a numbered point names ("Germany's 34%..." marks the Germany
    bar 1): each category goes to the first point that names it, and only when the points are numbered (icons carry
    no number to match). Empty when no point names a bar, or every bar would carry the same number."""
    from .compose import MAX_ICONS, item_icons
    if not isinstance(chart, dict) or chart.get("kind") not in (None, "column"):
        return {}
    cats = [str(c_) for c_ in chart.get("categories") or []]
    _, items = point_items(blocks)
    if not 2 <= len(items) <= 4 or not cats:
        return {}
    icons = item_icons([dict(it, lead=f"{it.get('label', '')} {it['lead']}") for it in items])
    if all(icons) and len(items) <= MAX_ICONS:
        return {}
    out = {}
    for j, cv in enumerate(cats):
        if len(cv.strip()) < 2:
            continue
        pat = re.compile(r"(?i)(?<![\w-])" + re.escape(cv.strip()) + r"(?![\w-])")
        best = (0, None)                                  # the point about this bar, not one that names it in
        for k_, it in enumerate(items):                   # passing: its header, then its opening words, then
            lead = _plain(it["lead"])                     # anywhere in it
            sc = (3 if pat.search(it.get("label") or "") else 2 if pat.search(" ".join(lead.split()[:6])) else
                  1 if pat.search(" ".join([lead] + [_plain(b["text"]) for b in it["bullets"]])) else 0)
            if sc > best[0]:
                best = (sc, k_ + 1)
        if best[1]:
            out[j] = best[1]
    return out if out and not (len(out) == len(cats) and len(set(out.values())) == 1) else {}


POINT_PAD, POINT_GAP, POINT_MARK = 0.15, 0.12, 0.42
POINT_SIDE = GUT         # points side by side: a gutter between them (spacing S15)


def point_items(blocks) -> tuple[str, list[dict]]:
    """(intro, points) of an argument column: one point per block (its text the lead, its bullets the detail); a
    single block with 2+ bullets makes its text the intro and each bullet a point."""
    norm = lambda b: b if isinstance(b, dict) else {"text": str(b)}  # noqa: E731
    blocks = [norm(b) for b in blocks or [] if b]
    blocks = [b for b in blocks if (b.get("text") or "").strip() or b.get("bullets")]
    if len(blocks) == 1 and len(blocks[0].get("bullets") or []) >= 2:
        return blocks[0], [{"lead": norm(x)["text"], "bullets": [], "prov": norm(x).get("prov"),
                                              "label": norm(x).get("label") or ""} for x in blocks[0]["bullets"]]
    out = []
    for b in blocks:
        bl = [norm(x) for x in b.get("bullets") or []]
        lead = b.get("text") or (bl.pop(0)["text"] if bl else "")
        out.append({"lead": lead, "bullets": bl, "prov": b.get("prov"), "label": (b.get("label") or "").strip()})
    return "", out


def _point_blocks(it, lead_size, det_size):
    """A point's paragraphs: its header (when it has one) in the accent colour, then the lead (bold without a
    header), then the detail lines."""
    out = []
    if it.get("label"):
        out.append({"text": it["label"], "size": lead_size, "bold": True, "numbers": False, "color": TC.TEXT_2})
    head = not it.get("label") and bool(it["bullets"])         # a lead over detail lines is the point's header
    alone = not it.get("label") and not it["bullets"]          # a one-line point reads at the lead size
    whole = re.fullmatch(r"\*\*([^*]{25,})\*\*([.:]?)", str(it["lead"]).strip()) if alone else None    # a sentence all in the
    lead = whole.group(1) + whole.group(2) if whole else it["lead"]                      # accent colour marks nothing
    out.append({"text": lead, "size": lead_size if head or alone else det_size, "bold": head, "numbers": False,
                "prov": it.get("prov"), "space_before": 2 if it.get("label") else 0})
    for b in it["bullets"]:
        out.append({"text": b["text"], "size": det_size, "bullet": True, "space_before": 3, "prov": b.get("prov")})
    return out


def _point_marker(ctx, sl, n, j, icon, x, y, d, meaning):
    if icon:
        _icon(sl, icon, x, y, d, meaning)
        return
    _write(_box(sl, x - 0.04, y - 0.02, d + 0.16, d + 0.04, f"ov_PointBadge{j + 1}", MSO_ANCHOR.MIDDLE),   # "01" in
           [{"text": f"{j + 1:02d}", "size": _one_line_size("00", T["num"] - 2, d + 0.12, 12), "bold": True,   # the
             "heading": True, "numbers": False,
             "color": TC.ACCENT_1, "align": PP_ALIGN.LEFT}], ctx, n)   # accent, as the summary and the BCG deck
    # number their points: a filled blue disc on every card read as a generated template (blind review)


def draw_points(ctx, s, sl, n, x, y, w, h, blocks, card=TC.BACKGROUND_1, dry=False, fill=True,
                layout="auto") -> float:
    """An argument column drawn as designed points, not a bullet list: 2-4 cards, each with an icon chosen by its
    meaning (numbered badges when not every point has one), a bold lead and its detail. Four short points make a 2x2
    of boxes; otherwise the cards stack and share the height. A one-block column's text is the intro line above them.
    Returns the height used, or 0 when the points do not fit at the 10 pt floor or there are not 2-4 of them (the
    caller then writes the column as text). Nothing is cut."""
    from .compose import MAX_ICONS, item_icons, plain
    intro, items = point_items(blocks)
    if not 2 <= len(items) <= 4 or w < 2.6:
        return 0.0
    icons = item_icons([dict(it, lead=f"{it.get('label', '')} {it['lead']}") for it in items])
    if not all(icons) or len(items) > MAX_ICONS:
        icons = [None] * len(items)
    ib, ih = [], 0.0
    if isinstance(intro, dict):                                # the intro line keeps its sources (P13)
        intro, intro_prov = intro.get("text") or "", intro.get("prov")
    else:
        intro_prov = None
    if intro:
        ib = [{"text": intro, "size": ARGUMENT["intro"], "bold": not (s or {}).get("title_right"), "numbers": False,
               "prov": intro_prov}]                        # under a panel heading the intro is plain: two bold
        # headings stacked over the cards read as redundant (blind review)
        ih = _need(ib, max(w - 0.2, 0.5)) + 0.15           # the box's insets take width: measure the inner width
    room = h - ih
    d = POINT_MARK
    short = all(len(plain(it["lead"]).split()) <= 16 and sum(len(plain(b["text"]).split()) for b in it["bullets"]) <= 14
                for it in items)
    sizes = ((ARGUMENT["intro"], ARGUMENT["bullet"]), (ARGUMENT["bullet"], ARGUMENT["bullet"]),
             (ARGUMENT["bullet"], 13), (13, 12), (12, 12))      # never under 12 pt: detail goes to the notes first
    plan = None
    if layout == "row":                                        # a row of cards under a full-width exhibit
        k = len(items)
        cw = (w - POINT_SIDE * (k - 1)) / k
        tw = cw - 2 * POINT_PAD
        for drop in (False, True):
            its = [dict(it, bullets=[]) for it in items] if drop else items
            for ls, ds in sizes:
                need = max(_need(_point_blocks(it, ls, ds), tw) for it in its) + d + 0.1 + 2 * POINT_PAD
                if need <= room:
                    plan = ("row", ls, ds, need, its)
                    break
            if plan:
                break
        if plan is None:
            return 0.0
        if dry:
            return h
        if ib:
            _write(_box(sl, x, y, w, ih, "ov_PointIntro"), ib, ctx, n)
        _, ls, ds, _, its = plan
        if its is not items:
            _cut_note(s, [b["text"] for it in items for b in it["bullets"]])
        y0 = y + ih
        for j, it in enumerate(its):
            cx = x + j * (cw + POINT_SIDE)
            box = _fill(sl, cx, y0, cw, room, card, f"ov_PointCard{j + 1}")
            ty = y0 + POINT_PAD + d + 0.1
            _shape_text(box, _point_blocks(it, ls, ds), ctx, n, (cx + POINT_PAD, ty, tw, y0 + room - POINT_PAD - ty),
                        MSO_ANCHOR.TOP)
            _point_marker(ctx, sl, n, j, icons[j], cx + POINT_PAD, y0 + POINT_PAD, d, plain(it["lead"])[:60])
        return h
    if len(items) == 4 and short and w >= 4.2 and layout != "stack":   # four short points: a 2x2 of boxes
        cw, chh = (w - POINT_SIDE) / 2, (room - POINT_GAP) / 2
        tw = cw - 2 * POINT_PAD
        for ls, ds in sizes:
            need = max(_need(_point_blocks(it, ls, ds), tw) for it in items) + d + 0.1 + 2 * POINT_PAD
            if need <= chh:
                plan = ("grid", ls, ds, need)
                break
    dropped_detail = False
    if plan is None:                                           # stacked cards, marker on the left
        tw = w - 2 * POINT_PAD - d - 0.12
        for drop in ((False,) if DENSITY["mode"] == "read" else (False, True)):   # a send-ahead page keeps its
            # detail: no room for it in cards means the column is written as text
            its = [dict(it, bullets=[]) for it in items] if drop else items
            for ls, ds in sizes:
                hs = [max(_need(_point_blocks(it, ls, ds), tw) + 0.22, d + 0.26) for it in its]
                if sum(hs) + POINT_GAP * (len(its) - 1) <= room:
                    plan = ("stack", ls, ds, hs)
                    break
            if plan:
                if drop and not dry:
                    _cut_note(s, [b["text"] for it in items for b in it["bullets"]])
                items, dropped_detail = its, drop
                break
    if plan is None:
        return 0.0
    if dry:
        return h
    y0 = y + ih
    kind, ls, ds = plan[0], plan[1], plan[2]
    if ib and kind == "grid":
        _write(_box(sl, x, y, w, ih, "ov_PointIntro"), ib, ctx, n)
    if kind == "grid":
        cw, chh = (w - POINT_SIDE) / 2, (room - POINT_GAP) / 2
        for j, it in enumerate(items):
            cx, cy = x + (j % 2) * (cw + POINT_SIDE), y0 + (j // 2) * (chh + POINT_GAP)
            box = _fill(sl, cx, cy, cw, chh, card, f"ov_PointCard{j + 1}")
            ty = cy + POINT_PAD + d + 0.1                      # the text is written into the card itself (P17)
            _shape_text(box, _point_blocks(it, ls, ds), ctx, n,
                        (cx + POINT_PAD, ty, cw - 2 * POINT_PAD, cy + chh - POINT_PAD - ty), MSO_ANCHOR.TOP)
            _point_marker(ctx, sl, n, j, icons[j], cx + POINT_PAD, cy + POINT_PAD, d, plain(it["lead"])[:60])
        return ih + room
    hs = plan[3]
    if max(hs) * len(hs) + POINT_GAP * (len(hs) - 1) <= room:      # the cards of one set are one height (spacing S8)
        hs = [max(hs)] * len(hs)
    spare = room - sum(hs) - POINT_GAP * (len(items) - 1)
    if kind == "stack" and spare > 0.5 * room and not dropped_detail and ls + 2 <= ARGUMENT["intro"]:
        # 0.0.41: one step up the type scale only when the points would fill less than half their column, and never
        # past the intro's size: a card set larger than the line that introduces it read as shouting (blind review)
        tw_ = w - 2 * POINT_PAD - d - 0.12
        hs2 = [max(_need(_point_blocks(it, ls + 2, ds + 2), tw_) + 0.22, d + 0.26) for it in items]
        if sum(hs2) + POINT_GAP * (len(items) - 1) <= room:
            ls, ds, hs = ls + 2, ds + 2, [max(hs2)] * len(hs2) if max(hs2) * len(hs2) + POINT_GAP * (len(items) - 1) <= room else hs2
            spare = room - sum(hs) - POINT_GAP * (len(items) - 1)
    # 0.0.41 (spacing v2, S2 rhythm): the cards hug their points. They used to share the column's height, so two
    # points beside a tall chart became two 1.9in boxes with a line of text floating in each and a hole between them.
    # Now each card takes its text plus at most SP.CARD_AIR, the cards sit one equal gap apart (SP.GAP_BLOCK, opening
    # to SP.GAP_POINTS when the column has room: P20 'thin' still wants the page used), and what is left stays
    # under the stack, top-aligned with the exhibit beside it (the reference decks' side commentary).
    grow = min(spare / len(items), SP.CARD_AIR) if fill else min(spare / len(items), 0.6)
    gap_, wide_ = POINT_GAP, POINT_GAP
    if kind == "stack" and len(items) > 1:
        gap_ = POINT_GAP + max(0.0, min(SP.GAP_POINTS - POINT_GAP, (spare - grow * len(items)) / (len(items) - 1)))
        if fill:                                           # the gap a reader sees, from words to words, not from
            tw_ = w - 2 * POINT_PAD - d - 0.12             # frame to frame: two lines stood 1 in apart (S2)
            # a program may set the words on one line fewer than measured: the gap has to hold there too
            air = max((hs[j] + grow - _need(_point_blocks(it, ls, ds), tw_ * 1.08) for j, it in enumerate(items)), default=0)
            air = max([air] + [h_ + grow - (d if icons[0] else 0.3) for h_ in hs])        # nor from mark to mark
            wide_, gap_ = gap_, max(0.06, min(gap_, SP.GAP_MAX - 0.05 - air))
    left_ = spare - grow * len(items) - (gap_ - POINT_GAP) * (len(items) - 1)
    k_ = getattr(ctx, "_point_slides", 0)                  # the deck alternates its point columns: boxed cards,
    ctx._point_slides = k_ + 1                             # then open rows between hairlines (BCG varies the two;
    open_ = k_ % 2 == 1 or left_ > 0.45                    # cards on every slide read as one template). A stack that
    # ends well above its neighbour's foot is drawn open: boxes that stop short read as unfinished (P20 feet)
    # 0.0.42: a stack that leaves more than POINT_LIFT_MIN under it is set in the middle of its column, intro and
    # all: two short points beside a full-height chart left a 2.5in hole that P20 failed (the release self-check)
    # judged on the gap the column would have opened: three points that fill it start level with the chart
    lift = left_ / 2 if left_ - max(0.0, wide_ - gap_) * (len(items) - 1) > POINT_LIFT_MIN else 0.0
    if ib:
        _write(_box(sl, x, y + lift, w, ih, "ov_PointIntro"), ib, ctx, n)
    cy = y0 + lift
    for j, (it, hh) in enumerate(zip(items, hs)):
        hh += grow
        box = _fill(sl, x, cy, w, hh, card, f"ov_PointCard{j + 1}")
        if open_:
            box.fill.background()
            if j < len(items) - 1:
                _rule(sl, x, cy + hh + gap_ / 2, w, TC.ACCENT_5, 0.75, f"ov_PointRule{j + 1}")
        tx = x + POINT_PAD + d + 0.12                          # the text is written into the card itself (P17)
        _shape_text(box, _point_blocks(it, ls, ds), ctx, n, (tx, cy + 0.08, x + w - POINT_PAD - tx, hh - 0.16),
                    MSO_ANCHOR.MIDDLE)
        _point_marker(ctx, sl, n, j, icons[j], x + POINT_PAD, cy + (hh - d) / 2, d, plain(it["lead"])[:60])
        cy += hh + gap_
    return cy - gap_ - y                                  # the lift counts: anything under it starts below


POINT_LIFT_MIN = 1.2     # inches left under a point stack beyond which it is centred in its column


from .table_measure import chart_subtitle, label_unit, one_measure  # noqa: E402

_NUMCELL = re.compile(r"^\s*([+\-−]?)\s*([$€£]?)\s*(\d[\d,]*(?:\.\d+)?)\s*(%|pp|x|[KMBT]|bn|m)?\s*$", re.I)


def _table_as_chart(t: dict):
    """A small table of one measure (a ranking, two years, plan and actual) -> clustered bar/column chart data, or None:
    several measures, a total or an average row are read in the table (table_measure)."""
    rows = t.get("rows") or []
    if t.get("heat_grid") or t.get("heat"):            # a sensitivity grid is read cell by cell: it stays a table
        return None
    cols = t.get("columns") or []
    if not 2 <= len(rows) <= 6 or not 2 <= len(cols) <= 4:    # at most 3 value columns: nothing is left out
        return None
    units, series = set(), []
    for ci in range(1, len(cols)):
        parsed = []
        for r in rows:
            m = _NUMCELL.match(_plain(r[ci]).replace("−", "-")) if ci < len(r) else None
            if not m:
                return None                            # a text or blank cell: the table says more than a chart
            sign, cur, num, unit = m.groups()
            parsed.append((-1 if sign in ("-", "−") else 1) * float(num.replace(",", "")))
            units.add((cur or "") + (unit or "").lower())
        series.append({"name": _plain(cols[ci]), "values": parsed})
    if len(units) != 1 or not one_measure(t, [se["values"] for se in series]):   # one chart, one unit, one measure
        return None
    units = units.pop() or label_unit(cols[1:])
    cats = [_plain(r[0]) for r in rows]
    kind = "bar" if max(len(c) for c in cats) > 14 else "column"
    decimals = _decimals([v for se in series for v in se["values"]])
    hl = [cats[i] for i in t.get("highlight_rows") or [] if i < len(cats)] if len(series) == 1 else []
    return {"kind": kind, "categories": cats, "series": series, "unit": units, "decimals": decimals,
            "highlight_categories": hl, "alt": f"{kind} chart: " + "; ".join(se["name"] for se in series)}


def _table_chart(s: dict):
    """The chart a table slide is drawn as, or None when its table is drawn. The plan and the drawing both ask here."""
    t = s.get("table") or {}
    if not s.get("bullets") or t.get("keep_table"):
        return None
    c = _table_as_chart(t)
    if c and DENSITY["mode"] == "present" and len(c["series"]) > 1:
        return None                                        # presenting: one series per chart, else the table
    if c and (line := chart_subtitle(s, c)) != str(s.get("subtitle") or "").strip() and not _subtitle_whole(line):
        return None                                        # what is measured and its unit would be cut off the line over
    return c                                               # the chart: the table has room for all of it


def _trim_to_fit(blocks, w, h, floor):
    """Fit at or above `floor`; if the text still does not fit, drop trailing lines (bullets first) until it does.
    Returns (blocks, dropped texts). A finished slide never overflows; what was cut goes to the notes."""
    bl, ok = _fit(blocks, w, h, floor)
    dropped = []
    while not ok and len(bl) > 1:
        k = max((i for i, b in enumerate(bl) if b.get("bullet")), default=len(bl) - 1)
        dropped.insert(0, bl.pop(k)["text"])
        bl, ok = _fit(bl, w, h, floor)
    return bl, dropped


def _cut_note(s, dropped):
    if dropped:
        NT.moved(s, list(dropped))


def _grow(blocks, w, h, max_bump=2):
    """Short text steps up the type scale (at most two points) instead of leaving the column half empty."""
    import copy
    best = blocks
    for bump in range(1, max_bump + 1):
        trial = copy.deepcopy(blocks)
        for b in trial:
            b["size"] = b.get("size", T["body"]) + bump
        if _need(trial, w) > h * 0.9:
            break
        best = trial
    return best


from . import spacing as SP  # noqa: E402

PANEL_PAD = 0.18
THIN = 0.10               # a composition that leaves more than this share of the body empty is thin: it grows
RHYTHM_MAX = 0.55         # the largest gap between two blocks when a thin slide spreads its rhythm
TABLE_PADS = (0.16,)      # air a table row may take past its text (P20 allows 0.25in, measured on Arial)


def _fill_text(blocks, w, h, max_bump=5):
    """Grow text to use its box: up to max_bump points, then more space between paragraphs, while it fits 92%."""
    import copy
    best = copy.deepcopy(blocks)
    for step in (0, 1):                                    # one step up the type scale at most (P4): bullets body ->
        trial = copy.deepcopy(blocks)                      # head, leads head -> sub; no in-between sizes
        for b in trial:
            lead_ = b.get("bold") and not b.get("bullet")
            b["size"] = max(((T["head"], T["sub"]) if lead_ else (T["body"], T["head"]))[step], b.get("size") or 0)
        if _need(trial, w) > 0.92 * h:
            break
        best = trial
    for gap in (8, 10, 12, 14, 16):
        trial = copy.deepcopy(best)
        for b in trial[1:]:
            b["space_before"] = max(b.get("space_before", 0), gap)
        if _need(trial, w) > 0.92 * h:
            break
        best = trial
    return best


PANEL_FILL = 0.8          # a panel's text fills at least this share of its interior: it grows, then the panel shrinks


def _panel(ctx, s, sl, n, x, y, w, h, lead, bullets, name="ov_Panel", dry=False, anchor="top", grow=True,
           shrink=False):
    """The so-what panel: a shaded box holding the takeaway (bold, full width) and the bullets (one or two columns).
    The text first steps up the type scale (and paragraph spacing) to use the room it has; with shrink=True the panel
    then shrinks to its text, so it never shows an empty interior: `h` is the most it may take, not what it takes. anchor "bottom"
    keeps the panel's foot at y + h (a band under an exhibit), "top" keeps its head at y. Returns the height drawn
    (with dry=True nothing is drawn: the composition is measured first). Text that cannot fit goes to the notes."""
    if h < 0.35 or not (lead or bullets):
        return 0.0
    iw = w - 2 * PANEL_PAD
    two = len(bullets) >= 3 and iw > 6
    if not two:
        blocks, dropped = _trim_to_fit(lead + bullets, iw, h - 0.24, 10)
        blocks = _fill_text(blocks, iw, h - 0.24) if grow else blocks
        ph = min(h, _need(blocks, iw) / 0.95 + 0.24) if (shrink or dry) else h
        if dry:
            return ph
        _cut_note(s, dropped)
        y0 = y + h - ph if anchor == "bottom" else y
        box = _fill(sl, x, y0, w, ph, TC.BACKGROUND_2, name)
        _shape_text(box, blocks, ctx, n, (x + PANEL_PAD, y0 + 0.12, iw, ph - 0.24), MSO_ANCHOR.MIDDLE)
        return ph
    lh = 0.0
    if lead:
        lead = [dict(b, size=max(T["head"], b.get("size") or 0)) for b in lead]
        lh = min(_need(lead, iw) + 0.18, 0.35 * h)
    k = 3 if len(bullets) == 3 and iw > 9 else 2         # three points side by side; more split by height, not
    cw = w / k                                           # count (2 + 1 under a table read as lopsided: blind review)
    bh = h - lh
    icw, ibh = cw - 1.5 * PANEL_PAD, bh - 0.24
    if k == 3:
        cols = [[b] for b in bullets]
    else:
        cut = min(range(1, len(bullets)), key=lambda j: max(_need(bullets[:j], icw), _need(bullets[j:], icw)))
        cols = [bullets[:cut], bullets[cut:]]
    fitted, dropped = [], []
    for c in cols:
        c2, d = _trim_to_fit(c, icw, ibh, 10)
        fitted.append(c2)
        dropped += d
    bump_ok = 0                                        # both columns grow by the same step, on the type scale
    for bump in (0, T["head"] - T["body"]) if grow else (0,):
        if all(_need([dict(b, size=b.get("size", T["body"]) + bump) for b in c], icw) <= 0.92 * ibh for c in fitted):
            bump_ok = bump
        else:
            break
    fitted = [[dict(b, size=b.get("size", T["body"]) + bump_ok) for b in c] for c in fitted]
    if shrink or dry:
        bh = min(bh, max(_need(c, 0.94 * icw) for c in fitted) / 0.95 + 0.24)   # a last word on a line of its own counts
    ph = lh + bh
    if dry:
        return ph
    _cut_note(s, dropped)
    y0 = y + h - ph if anchor == "bottom" else y
    if lead:
        top = _fill(sl, x, y0, w, lh, TC.BACKGROUND_2, name + "Lead")
        _shape_text(top, lead, ctx, n, (x + PANEL_PAD, y0 + 0.12, iw, lh - 0.12), MSO_ANCHOR.BOTTOM)
    for i, c in enumerate(fitted):
        cx = x + i * cw
        box = _fill(sl, cx, y0 + lh, cw, bh, TC.BACKGROUND_2, f"{name}Col{i + 1}")
        _shape_text(box, c, ctx, n, (cx + (PANEL_PAD if i == 0 else PANEL_PAD / 2), y0 + lh + 0.12, icw, bh - 0.24),
                    MSO_ANCHOR.TOP)                       # every column starts on one line
    return ph


def a_table_focus(ctx, s, sl, n):
    as_chart = _table_chart(s)
    if as_chart:                                           # the heading of a single column, a unit in the cells: said
        s["subtitle"] = chart_subtitle(s, as_chart)        # over the chart, which has no place for them
    _header(ctx, s, sl, n)
    t = s["table"]
    y = TITLE_RULE_Y + 0.12
    if s.get("legend"):
        _write(_box(sl, colx(6), y, RIGHT - colx(6), 0.3, "role_subtitle_Legend"),
               [{"text": s["legend"], "size": T["label"], "numbers": False, "align": PP_ALIGN.RIGHT}])
        y += 0.36
    tk = s.get("takeaway") or {}
    notes = s.get("footnotes") or []
    notes_h = _notes_h(notes) if notes else 0
    tk_h = 0.34 if tk.get("text") else 0
    bottom = FOOT_RULE_Y - 0.04 - notes_h - tk_h
    ctx.carry_rows = None
    from .table_check import limits as _table_limits
    t = dict(t, _max_rows=_table_limits()["rows"])         # past the P40 row limit the table continues overleaf
    bullets = [b if isinstance(b, dict) else {"text": b} for b in s.get("bullets") or []]
    natural = _table(ctx, sl, n, dict(t), LEFT, y, RIGHT - LEFT, bottom - y, dry=True)
    ctx.carry_rows = None
    hgt = FOOT_RULE_Y - 0.04 - notes_h - y
    tx, tw = span(0, 7)
    ax, aw = span(8, 11)
    side = None
    if bullets and not as_chart and SPLIT_TABLES["on"] and len(t.get("columns") or []) <= 4 \
            and natural < 0.72 * (bottom - y):
        side = _table(ctx, sl, n, dict(t), tx, y, tw, hgt, dry=True)   # measured at the width it will be drawn
        ctx.carry_rows = None
        if side == float("inf"):
            side = None
    side_t = None
    if side and not as_chart:                              # grow the table for its column first; a table that still
        base = t.get("size") or T["cell"]                  # fills little of the height goes full width with a panel
        top = min(20, base + (5 if DENSITY["mode"] == "present" else 4))
        for z in range(top, base - 1, -1):
            for pad in TABLE_PADS:
                need = _table(ctx, sl, n, dict(t, size=z, _pad=pad), tx, y, tw, hgt, dry=True)
                ctx.carry_rows = None
                if need <= 0.9 * hgt:
                    side_t = dict(t, size=z, _pad=pad) if z != base else dict(t, _pad=pad)
                    break
            if side_t is not None:
                break
        if side_t is None or need < 0.55 * hgt:
            side = None
        elif need < (1 - 2 * THIN) * hgt:                  # a side composition that would still end high: the
            pb = (([{"text": tk["text"], "size": T["head"], "bold": True}] if tk.get("text") else [])  # full-width
                  + [{"text": b["text"], "size": T["body"], "bullet": True, "space_before": 6} for b in bullets])
            ph = _panel(ctx, s, sl, n, ax, y, aw, hgt, [], pb, dry=True)   # table, its panel under it, if that
                                                                           # uses the body better
            if max(need, ph) < (1 - 2 * THIN) * hgt:
                side = None
    if as_chart or side:
        pts_ = [{"text": tk.get("text", ""), "bullets": bullets, "prov": tk.get("prov")}]
        if as_chart and POINTS["on"] and 2 <= len(bullets) <= 4 and s.get("_form") != "side" and \
                (s.get("_form") == "band" or ctx.last_side == n - 1):
            row_h = 0.42 * hgt                             # after a chart-and-column slide: chart across the page,
            if draw_points(ctx, s, sl, n, LEFT, y + hgt - row_h, RIGHT - LEFT, row_h, pts_,   # points in a row
                           card=TC.BACKGROUND_2, dry=True, layout="row"):
                _chart(ctx, sl, n, as_chart, LEFT, y, RIGHT - LEFT, hgt - row_h - 0.2)
                ctx.track(n, " ".join(" ".join(map(str, r)) for r in t["rows"]), t.get("prov"))
                draw_points(ctx, s, sl, n, LEFT, y + hgt - row_h, RIGHT - LEFT, row_h, pts_, card=TC.BACKGROUND_2,
                            layout="row")
                ctx.notes_top = FOOT_RULE_Y - 0.03 - notes_h if notes else None
                return
        if as_chart:                                       # a small table of one measure reads better as a chart
            ctx.last_side = n
            gf = _chart(ctx, sl, n, as_chart, tx, y, tw, hgt)
            ctx.track(n, " ".join(" ".join(map(str, r)) for r in t["rows"]), t.get("prov"))
            eh = gf.height / 914400
        else:                                              # short table: table left, its argument right
            eh = _table(ctx, sl, n, dict(side_t), tx, y, tw, hgt).rendered_h
        lead = ([{"text": tk["text"], "size": T["head"], "bold": True, "numbers": False, "prov": tk.get("prov")}]
                if tk.get("text") else [])
        bl = [{"text": b["text"], "size": T["body"], "bullet": True, "space_before": 6, "prov": b.get("prov")}
              for b in bullets]
        # the panel aligns to the exhibit's height (taller when its text needs it); when the exhibit is short of the
        # body, the panel's text steps up the scale and runs on down the body, so the page does not end high
        ctx.notes_top = FOOT_RULE_Y - 0.03 - notes_h if notes else None
        pts = [{"text": tk.get("text", ""), "bullets": bullets, "prov": tk.get("prov")}]
        if POINTS["on"] and draw_points(ctx, s, sl, n, ax, y, aw, eh, pts, card=TC.BACKGROUND_2):
            return                                         # the points end where the exhibit ends
        need = _panel(ctx, s, sl, n, ax, y, aw, hgt, [], lead + bl, dry=True, grow=False)
        _panel(ctx, s, sl, n, ax, y, aw, max(eh, min(hgt, need)), [], lead + bl)   # never shorter than the exhibit
        return
    # Full width (wide or long table): the table at its natural size, then the so-what panel down to the bottom of
    # the body with the takeaway and bullets, grown to fill it. No dead block under a short table.
    bottom_all = FOOT_RULE_Y - 0.04 - notes_h
    lead = ([{"text": tk["text"], "size": T["head"], "bold": True, "numbers": False, "prov": tk.get("prov")}]
            if tk.get("text") else [])
    bl = [{"text": b["text"], "size": T["body"], "bullet": True, "space_before": 4, "prov": b.get("prov")}
          for b in bullets]
    short = len(t.get("rows") or []) <= 14

    def said(z):                                        # the points under a table of size z, in the table's scale (S12)
        k = max(T["body"], min(16, z)) if short else T["body"]
        return [dict(b, size=max(T["head"], k)) for b in lead], [dict(b, size=k) for b in bl]

    def under(z):                                       # the panel as tall as its text: the table takes the rest
        return _panel(ctx, s, sl, n, LEFT, 0, RIGHT - LEFT, 0.45 * (bottom_all - y), *said(z), dry=True, grow=False) + 0.2 if lead or bl else 0.0
    zt = min(t.get("size") or T["cell"], T["cell"])
    bottom = bottom_all - under(zt)
    if short:                                           # room to spare: up the type scale (two steps past the
        done = False                                    # heading size at most), the points with it, then row air; a size
        for z in (v for v in range(T["head"] + 2, zt - 1, -1) if v == zt or v in (12, 14, 16, 20)):     # the writer gave
            low = bottom_all - under(z)                 # is where the table may start, not a cap
            for pad in TABLE_PADS:
                need = _table(ctx, sl, n, dict(t, size=z, _pad=pad), LEFT, y, RIGHT - LEFT, low - y, dry=True)
                ctx.carry_rows = None
                if need <= 0.95 * (low - y):            # margin for header wrapping the dry run cannot see
                    t, done, bottom, zt = dict(t, size=z, _pad=pad), True, low, z
                    break
            if done:
                break
    gf = _table(ctx, sl, n, t, LEFT, y, RIGHT - LEFT, bottom - y)
    lead, bl = said(zt)
    if ctx.carry_rows:
        ctx.carry = dict(s, table=dict(s["table"], rows=ctx.carry_rows, _marks=ctx.carry_marks, highlight_rows=[]), bullets=[],
                         title=_cont_title(s["title"]), _cont=True)
    ptop = min(bottom + 0.1, y + gf.rendered_h + 0.2)
    if lead or bl:                                      # what the grown panel leaves: a larger gap above it (capped)
        ph = _panel(ctx, s, sl, n, LEFT, ptop, RIGHT - LEFT, bottom_all - ptop, lead, bl, dry=True)
        left_ = bottom_all - ptop - ph
        ptop += max(0.0, min(SP.GAP_BLOCK - 0.2, left_), min(SP.GAP_POINTS - 0.2, left_ - 0.13 * (bottom_all - y)))   # spacing S1/S2: down to the foot,
    _panel(ctx, s, sl, n, LEFT, ptop, RIGHT - LEFT, bottom_all - ptop, lead, bl, shrink=True)   # never loose
    ctx.notes_top = FOOT_RULE_Y - 0.03 - notes_h if notes else None


def a_chart_takeaway(ctx, s, sl, n):
    """Chart with its takeaway. The text goes beside the chart when it fills that column; when it is short, the chart
    takes the full width and the takeaway sits in a band under it, so neither leaves a dead block. With "insights"
    (0.0.41) the chart takes a little over half the page and a panel beside it carries the figures and the insights."""
    if s.get("insights") and isinstance(s.get("chart"), dict):
        from .parts import _insights_page
        c = s["chart"]
        if _insights_page(ctx, dict(s, parts=[{"type": "chart", "chart": c, "heading": c.get("title") or ""}]), sl, n):
            return
    _header(ctx, s, sl, n)
    tk = s.get("takeaway") or {}
    bullets = [b if isinstance(b, dict) else {"text": b} for b in s.get("bullets") or []]
    lead = ([{"text": tk["text"], "size": T["head"], "bold": True, "numbers": False, "prov": tk.get("prov")}]
            if tk.get("text") else [])
    bl = [{"text": b["text"], "size": T["body"], "bullet": True, "space_before": 6, "prov": b.get("prov")}
          for b in bullets]
    body_h = BODY_B - BODY_Y
    bx, bw = span(8, 11)
    long_series = len((s["chart"] or {}).get("categories") or []) >= 8
    short = len((s["chart"] or {}).get("categories") or []) <= 5   # a few bars never take the whole slide
    # Composition variety: a chart slide straight after another side-panel chart slide takes the full width with its
    # so-what in a band underneath (when the text fits a band), so a run of chart pages never reads as one template.
    lx_, lw_ = span(0, 3)
    cw_ = (RIGHT - colx(4) - GUT * (1 if len(bl) >= 3 else 0)) / (2 if len(bl) >= 3 else 1)
    halves = [bl] if len(bl) < 3 else [bl[: (len(bl) + 1) // 2], bl[(len(bl) + 1) // 2:]]
    band_fits = bool(lead) and max([_need(lead, lw_)] + [_need(c, cw_) for c in halves]) + 0.04 <= 0.4 * body_h
    if (POINTS["on"] and 2 <= len(bullets) <= 4 and s.get("layout") != "side" and s.get("_form") not in
            ("side", "mirror") and not short
            and (s.get("_form") == "band" or ctx.last_side == n - 1)):   # after a chart-and-column slide: the
        pts = [{"text": tk.get("text", ""), "bullets": bullets, "prov": tk.get("prov")}]   # row of cards under it,
        row_h = next((f * body_h for f in (0.26, 0.32, 0.38, 0.44)                       # only as tall as needed
                      if draw_points(ctx, s, sl, n, LEFT, BODY_B - f * body_h, RIGHT - LEFT, f * body_h, pts,
                                     card=TC.BACKGROUND_2, dry=True, layout="row")), 0.44 * body_h)
        if draw_points(ctx, s, sl, n, LEFT, BODY_B - row_h, RIGHT - LEFT, row_h, pts, card=TC.BACKGROUND_2,
                       dry=True, layout="row"):
            _chart(ctx, sl, n, s["chart"], LEFT, BODY_Y, RIGHT - LEFT, body_h - row_h - 0.2)
            draw_points(ctx, s, sl, n, LEFT, BODY_B - row_h, RIGHT - LEFT, row_h, pts, card=TC.BACKGROUND_2,
                        layout="row")
            return
    if not (lead or bl):                                # nothing to stand beside it: the chart has the page
        _chart(ctx, sl, n, s["chart"], LEFT, BODY_Y, RIGHT - LEFT, body_h)
        return
    vary = ((s.get("layout") == "band" or ctx.last_side == n - 1) and band_fits and s.get("layout") != "side"
            and s.get("_form") not in ("side", "mirror") and not short)
    if not vary and (not long_series or _need(lead + bl, bw) >= 0.62 * body_h or not (lead or bl)):
        mirror = s.get("_form") == "mirror"
        ctx.last_side = -9 if mirror else n
        # The split follows the text: a narrower column for less text (the chart gains the width), then a step up
        # the type scale; the renderer never adds gaps to fake fullness.
        import copy
        best = None
        cards = POINTS["on"] and 2 <= len(bullets) <= 4
        inset = (2 * POINT_PAD + POINT_MARK + 0.12) if cards else 2 * PANEL_PAD
        for split in ((6, 7) if short else (8, 9)):     # a short chart: half the slide, the argument the rest
            tx, tw = span(split, 11)
            if best and tw - inset < SP.text_w(ARGUMENT["intro"] if cards else T["body"]):
                break                                   # 0.0.40 spacing S3: never a column of three-word lines
            for bump in (0, 1, 2):
                trial = copy.deepcopy(lead + bl)
                for b in trial:
                    b["size"] = b.get("size", T["body"]) + bump
                need = _need(trial, tw)
                if need > body_h - 0.1:
                    break
                best = (split, trial, need)
                if need >= 0.62 * body_h:
                    break
            if best and best[0] == split and best[2] >= 0.62 * body_h:
                break
        split, blocks_, _ = best or ((6 if short else 8), lead + bl, 0)
        x, w = span(0, split - 1)
        bx, bw = span(split, 11)
        if mirror:                                      # the argument on the left, the chart on the right
            bx, bw = span(0, 11 - split)
            x, w = span(12 - split, 11)
        _chart(ctx, sl, n, s["chart"], x, BODY_Y, w, body_h)
        pts = [{"text": tk.get("text", ""), "bullets": bullets, "prov": tk.get("prov")}]
        if POINTS["on"] and 2 <= len(bullets) <= 4 and \
                draw_points(ctx, s, sl, n, bx, BODY_Y, bw, body_h, pts, card=TC.BACKGROUND_2):
            return                                          # the takeaway, then a card per point, down to the foot
        for b in blocks_:                                   # the panel grows the text itself, from the base sizes
            b["size"] = T["head"] if b.get("bold") and not b.get("bullet") else T["body"]
        _panel(ctx, s, sl, n, bx, BODY_Y, bw, body_h, [], blocks_)
        return
    # band under a full-width chart: the takeaway on the left, the bullets beside it in one or two columns
    slim = _need([dict(b, size=T["head"] + 1) for b in lead], span(0, 2)[1] - PANEL_PAD) <= 0.75   # a short takeaway
    lx, lw = LEFT + PANEL_PAD, span(0, 2 if slim else 3)[1] - PANEL_PAD       # leaves the lines beside it more width
    if not bl:                                          # the takeaway alone: it runs the band's width, never
        lw = RIGHT - LEFT - 2 * PANEL_PAD               # wrapped in a third of it beside an empty two thirds
    cols = [bl] if len(bl) < 3 else [bl[: (len(bl) + 1) // 2], bl[(len(bl) + 1) // 2:]]
    cx0 = colx(3 if slim else 4)
    cw = (RIGHT - PANEL_PAD - cx0 - GUT * (len(cols) - 1)) / len(cols)
    lead = [dict(b, size=T["head"] + 1) for b in lead]
    for b in bl:
        b["size"] = T["body"] + 1
    need = max([_need(lead, lw)] + [_need(c, cw) for c in cols if c])
    if need > 0.4 * body_h:
        for b in bl:
            b["size"] = T["body"]
        need = max([_need(lead, lw)] + [_need(c, cw) for c in cols if c])
    cap = 0.45 * body_h
    for _ in range(8):                                  # the band is capped: shrink the type until it fits the cap
        if need + 0.3 <= cap:
            break
        small = False
        for b in bl:
            if b["size"] > 10:
                b["size"] -= 1
                small = True
        for b in lead:
            if b["size"] > 12:
                b["size"] -= 1
                small = True
        if not small:
            break
        need = max([_need(lead, lw)] + [_need(c, cw) for c in cols if c])
    band = min(need + 0.3, cap)
    cy = BODY_B - band
    _chart(ctx, sl, n, s["chart"], LEFT, BODY_Y, RIGHT - LEFT, cy - BODY_Y - 0.15)
    box = _fill(sl, LEFT, cy, RIGHT - LEFT, band, TC.BACKGROUND_2, "ov_Panel")
    _shape_text(box, lead, ctx, n, (lx, cy + 0.12, lw, band - 0.24), MSO_ANCHOR.MIDDLE)
    for i, c in enumerate(cols):
        if c:
            _write(_box(sl, cx0 + i * (cw + GUT), cy + 0.12, cw, band - 0.24, f"ov_PanelCol{i + 1}",
                        MSO_ANCHOR.MIDDLE), c, ctx, n)


_STOP = set("a an the of to for and or in on at by with is are be its it this that as from into than then will "
            "should would can could must we our their his her decision today decide approve s".split())


def _tokens(t: str) -> list[str]:
    t = re.sub(r"\*\*|\^\w+", "", str(t or "")).lower().replace("’", "'")
    words = (w.strip(".-/") for w in re.findall(r"[a-z0-9$€£~.%/-]+", t))
    return [w for w in words if w and w not in _STOP]


def repeats(text: str, title: str, share: float = 0.8) -> bool:
    """Does `text` substantially repeat `title`? At least `share` of the shorter one's content words (normalised:
    no bold marks, case, stop words, or the "Decision today:" label) appear in the other."""
    a, b = _tokens(text), _tokens(title)
    if not a or not b:
        return False
    short, other = (a, set(b)) if len(a) <= len(b) else (b, set(a))
    return sum(1 for w in short if w in other) / len(short) >= share


SUMMARY_PANEL = {"on": False}      # the summary as a statement panel: off (blind review 2026-11-21: no gain, the
                                   # panel read as dead space); the classic numbered rows are the default


PANEL_W = 4.55


def _summary_panel(ctx, s, sl, n) -> bool:
    """The executive summary the way BCG opens a deck: the governing thought large in a tinted panel down the left
    (with the decision and the figures that size it under it), the numbered points down the right, one per section,
    between hairlines. Returns False (the classic layout draws) when the points do not fit."""
    pts = [p if isinstance(p, dict) else {"lead": str(p)} for p in (s.get("points") or [])][:5]
    if not 2 <= len(pts) <= 5 or CLF.frame():              # a client's page keeps its title where the template has it
        return False
    ask = re.sub(r"(?i)^\s*decision today:\s*", "", str(s.get("decision") or "")).strip()
    if ask and repeats(ask, s.get("title", ""), 0.55):
        ask = ""
    said_ = " ".join(_plain(_txt(x)) for p_ in pts for x in [p_.get("lead") or ""] + list(p_.get("bullets") or []))
    mets = [m for m in (s.get("metrics") or []) if isinstance(m, dict) and str(m.get("value") or "").strip()
            and _plain(str(m["value"])).strip() not in said_][:2]
    nx, cw = span24(8, 8)                               # the points on the grid: numeral, claim, evidence
    lx, lw = span24(9, 14)
    dx, dw = span24(15, 23)
    rx = nx
    top, bottom = 0.75, BODY_B
    size = T["body"] + 2

    def rows(z):
        out = []
        for p in pts:
            a = [{"text": p.get("lead", ""), "size": z + 2, "bold": True, "numbers": False,
                  "prov": p.get("prov")}]                     # the lead's figures keep the point's sources (P13)
            d = [{"text": b["text"] if isinstance(b, dict) else str(b), "size": z, "bullet": True, "space_before": 3,
                  "prov": (b.get("prov") if isinstance(b, dict) else None) or p.get("prov")}
                 for b in (p.get("bullets") or [])[:3]]
            out.append((a, d, max(_need(a, lw), _need(d, dw) if d else 0) + 0.24))
        return out
    laid = rows(size)
    while sum(h for *_, h in laid) > bottom - top and size > 13:
        size -= 1
        laid = rows(size)
    if sum(h for *_, h in laid) > bottom - top:
        return False
    # the panel: full height down the left, the answer in it
    pw_ = colx24(8) - 0.32                                # the panel ends a gutter before the points
    panel = _fill(sl, 0, 0, pw_, 7.5, TC.BACKGROUND_2, "ov_StatementPanel")
    tree = sl.shapes._spTree                              # behind the title placeholder (drawn first)
    tree.remove(panel._element)
    tree.insert(2, panel._element)
    t = sl.shapes.title
    tw = span24(0, 6)[1]
    title = re.sub(r"\*\*", "", str(s.get("title") or ""))
    tz = next((z for z in (30, 28, 26, 24, 22, 20) if _need([{"text": title, "size": z, "bold": True,
                                                              "heading": True}], tw) <= 2.7), 20)
    t.left, t.top, t.width = Inches(LEFT), Inches(0.75), Inches(tw)
    th = _need([{"text": title, "size": tz, "bold": True, "heading": True}], tw) + 0.15
    t.height = Inches(th)
    tf = t.text_frame
    tf.text = ""
    tf.margin_left = 0
    tf.vertical_anchor = MSO_ANCHOR.TOP
    _rich(tf.paragraphs[0], title, tz, TC.TEXT_1, True, numbers=False, heading=True)
    ctx.track(n, s["title"], s.get("title_prov"))
    y = 0.75 + th + 0.12
    _rule(sl, LEFT, y, 0.7, TC.ACCENT_1, 1.5, "ov_StatementRule")
    y += 0.25
    if ask:
        ab = [{"text": ask[:1].upper() + ask[1:], "size": T["head"], "bold": True, "numbers": False,
               "color": TC.ACCENT_1}]
        ah = _need(ab, tw) + 0.06
        _write(_box(sl, LEFT, y, tw, ah, "ov_StatementAsk"), ab, ctx, n)
        y += ah + 0.2
    if mets:                                              # the figures that size the answer, at the panel's foot
        mh = 0.95
        my = max(y, BODY_B - mh * len(mets))
        for i, m in enumerate(mets):
            _write(_box(sl, LEFT, my, tw, 0.55, f"role_numeral_Metric{i + 1}"),
                   [{"text": str(m["value"]), "size": _one_line_size(str(m["value"]), T["num"] + 6, tw - 0.2),
                     "bold": True, "heading": True, "numbers": False, "color": TC.ACCENT_1}])
            ctx.track(n, str(m["value"]), m.get("prov") or s.get("title_prov"))
            _write(_box(sl, LEFT, my + 0.55, tw, 0.36, f"MetricLabel{i + 1}"),
                   [{"text": str(m.get("label") or ""), "size": T["body"], "numbers": False}])
            my += mh
    gap = max(0.0, (bottom - top - sum(h for *_, h in laid)) / len(laid))
    yy = top
    for i, (a, d, h) in enumerate(laid):
        rh = h + gap
        _write(_box(sl, nx, yy + 0.08, cw, 0.5, f"role_numeral_{i + 1}"),
               [{"text": f"{i + 1:02d}", "size": _one_line_size("00", T["num"], cw, 12), "bold": True,
                 "heading": True, "numbers": False, "color": TC.ACCENT_1}])
        _write(_box(sl, lx, yy + 0.1, lw, rh - 0.14, f"Claim{i + 1}"), a, ctx, n)
        if d:
            _write(_box(sl, dx, yy + 0.1, dw, rh - 0.14, f"Evidence{i + 1}"), d, ctx, n)
        yy += rh
        if i < len(laid) - 1:
            _rule(sl, rx, yy, RIGHT - rx, TC.ACCENT_5, 0.75, f"SummaryRule{i + 1}")
    return True


def a_executive_summary(ctx, s, sl, n):
    """Executive summary: the answer first. Numbered rows, each a bold claim on the left (the section's message) and
    its evidence on the right, hairlines between rows; an optional dark band at the foot with what to decide."""
    from . import ringviz                                 # 0.0.42: the consulting summary is numbered rows, a claim
    if not HS.consulting() and ringviz.flow_fits(s) and ringviz.draw_summary_flow(ctx, s, sl, n):   # and its evidence
        return                                            # 0.0.34: the claims written on a row of chevrons
    if SUMMARY_PANEL["on"] and not FRAME["band"] and _summary_panel(ctx, s, sl, n):
        return
    _header(ctx, s, sl, n)
    pts = [p if isinstance(p, dict) else {"lead": str(p)} for p in (s.get("points") or [])][:5]
    ask = s.get("decision") or (s.get("callout") or {}).get("text") or ""
    if ask and repeats(re.sub(r"(?i)^\s*decision today:\s*", "", ask), s.get("title", ""), 0.55):   # the title
        # already is the answer: a band saying it again
        NT.qa(s, "decision band left out: it repeats the title: " + ask)
        ask = ""
    top, bottom = BODY_Y + 0.1, BODY_B
    if ask:
        ab = [{"text": ask, "size": T["head"] + 2, "bold": True, "numbers": False, "color": TC.BACKGROUND_1}]
        ah = min(1.1, _need(ab, RIGHT - LEFT - 0.6) + (0.2 if ctx.variant else 0.3))
        band = _fill(sl, LEFT, bottom - ah, RIGHT - LEFT, ah, TC.TEXT_2, "ov_Decision")
        _shape_text(band, ab, ctx, n, (LEFT + 0.3, bottom - ah + 0.05, RIGHT - LEFT - 0.6, ah - 0.1), MSO_ANCHOR.MIDDLE)
        bottom -= ah + 0.2
    if not pts:
        return
    lx, lw = span24(1, 9)
    dx, dw = span24(10, 23)
    refs = list(s.get("_pages") or [])
    refs = refs if len(refs) == len(pts) and len(pts) >= 2 else []
    mets = [m for m in (s.get("metrics") or []) if isinstance(m, dict) and str(m.get("value") or "").strip()][:3]
    said_ = " ".join(_plain(_txt(x)) for p_ in s.get("points") or [] if isinstance(p_, dict)
                     for x in [p_.get("lead") or ""] + list(p_.get("bullets") or []))
    fresh = [m for m in mets if _plain(str(m["value"])).strip() not in said_]
    mets = fresh if len(fresh) >= 2 else []           # a panel that repeats the points says it twice: leave it out
    if ctx.variant:                                       # long evidence: a wider column for it, on fewer lines
        (lx, lw), (dx, dw) = span24(1, 7), span24(8, 23)
    if mets and ctx.variant:                              # the points need the width the figures take
        _cut_note(s, [f"{m['value']} {_txt(m.get('label'))}" for m in mets])
        mets = []
    end = 23
    if mets:                                              # the decision's size, large in a panel beside the points
        dx, dw = span24(10, 18)
        end = 18
    rx, rw = span24(end - 1, end)                         # the page numbers take the last two columns of the grid
    if refs:
        dw = colx24(end - 2) + CW - dx

    def draw_mets(tops, claims):                                  # each figure level with a row (one table, not a panel
        mx, mw = span24(19, 23)                           # floating beside it); evenly spaced when rows are fewer
        _fill(sl, mx, top - 0.05, RIGHT - mx, bottom - top + 0.05, TC.BACKGROUND_2, "ov_MetricsPanel")   # on the
        if not OPEN_LOOK:                                 # grid, a full gutter from the points; its figures inset
            mx, mw = mx + 0.14, mw - 0.14                 # in the grey panel; open, they sit on the grid (P7)
        lh_max = max(_need([{"text": str(m.get("label") or ""), "size": T["body"], "numbers": False}], mw - 0.24)
                     for m in mets) + 0.06
        even = len(tops) < len(mets) or any(              # a row too short for its figure and label: even spacing
            ((tops[i + 1] if i + 1 < len(tops) else bottom) - claims[i]) < 0.62 + lh_max + 0.08
            for i in range(len(mets)))
        for i, m in enumerate(mets):
            my = top + i * (bottom - top) / len(mets) if even else tops[i]     # tops: the row bounds (rules)
            mh = ((bottom - top) / len(mets) if even else
                  (tops[i + 1] if i + 1 < len(tops) else bottom) - my)
            vb = [{"text": str(m["value"]), "size": _one_line_size(str(m["value"]), T["num"] + 6, mw - 0.2),
                   "bold": True, "heading": True, "numbers": False, "color": TC.ACCENT_1}]
            ctx.track(n, str(m["value"]), m.get("prov") or s.get("title_prov"))
            lb_ = [{"text": str(m.get("label") or ""), "size": T["body"], "numbers": False}]
            lh_ = _need(lb_, mw - 0.1) + 0.06
            off = (claims[i] - my - 0.04) if not even else max(0.12, (mh - 0.62 - lh_) / 2)   # level with its
            # row's claim; else
            _write(_box(sl, mx, my + off, mw - 0.1, 0.62, f"role_numeral_Metric{i + 1}"), vb)   # panel: no blank
            _write(_box(sl, mx, my + off + 0.62, mw - 0.1, max(0.3, min(lh_, mh - off - 0.66)),  # foot under each
                        f"MetricLabel{i + 1}"), lb_)
            if i < len(mets) - 1:
                _rule(sl, mx, my + mh, mw - 0.1, TC.ACCENT_5, 0.5, f"MetricRule{i + 1}")
    size = T["body"] + 2
    cellx = 0.12 if HS.consulting() else 0.0             # 0.0.42: each claim on a light cell, the evidence beside it

    def rows(z):
        out = []
        for p in pts:
            a = [{"text": p.get("lead", ""), "size": z + 3, "bold": True, "numbers": False,
                  "prov": p.get("prov")}]                     # the lead's figures keep the point's sources (P13)
            d = [{"text": b["text"] if isinstance(b, dict) else str(b), "size": z, "bullet": True, "space_before": 3,
                  "prov": (b.get("prov") if isinstance(b, dict) else None) or p.get("prov")}
                 for b in (p.get("bullets") or [])[:3]]
            out.append((a, d, max(_need(a, (lw if d else dx + dw - lx) - 2 * cellx, 0.94), _need(d, dw, 0.94) if d else 0) + (0.06 if ctx.variant else 0.2)))   # ruled rows: a
            # line set 5% wider than measured wraps into the next row (live deck: "certainty" over row 04)
        return out
    laid = rows(size)
    while sum(h for *_, h in laid) < 0.62 * (bottom - top) and size < T["body"] + 5:   # thin rows step up the
        size += 1                                                   # type before air is spread between them
        laid = rows(size)
    while max(h for *_, h in laid) * len(laid) > bottom - top and size > SP.TEXT_MIN:   # rows of one height (S8)
        size -= 1
        laid = rows(size)
    while sum(h for *_, h in laid) > bottom - top:                   # then evidence lines go to the notes, the
        longest = max(range(len(pts)), key=lambda k: len(pts[k].get("bullets") or []))   # longest row's last first
        bl_ = list(pts[longest].get("bullets") or [])
        if not bl_:
            break
        _cut_note(s, [bl_[-1]["text"] if isinstance(bl_[-1], dict) else str(bl_[-1])])
        pts[longest] = dict(pts[longest], bullets=bl_[:-1])
        laid = rows(size)
    if sum(h for *_, h in laid) > bottom - top:
        ctx.miss(n, "the executive summary", int((sum(h for *_, h in laid) - (bottom - top)) * 30))
    gap = max(0.0, (bottom - top - sum(h for *_, h in laid)) / max(1, len(laid) - 1))   # the air goes between
    # rows, the hairline in the middle of it: the last row ends on the band, no blank strip above it
    air = 0.0
    if cellx:                                             # rows of cells: every row takes the same share of the air,
        share, gap = (bottom - top) / max(1, len(laid)), 0.0   # above and below its words, which stand in its middle
        tall = max(h for *_, h in laid)
        if share - 0.08 >= SP.HOLLOW_MIN and min(_need(a, lw - 2 * cellx) for a, *_ in laid) < SP.HOLLOW * share:
            share = max(SP.HOLLOW_MIN + 0.07, tall)       # a cell with one line in it stops short of an empty box (S9)
        if tall <= share + 0.01:                          # (rows of one set are one height: spacing S8)
            laid = [(a, d, share) for a, d, _h in laid]
        else:
            air = max(0.0, share - sum(h for *_, h in laid) / max(1, len(laid)))
            laid = [(a, d, h + air) for a, d, h in laid]
        air = 0.0
    from .compose import item_icons
    icons = item_icons([{"lead": p.get("lead", ""), "bullets": []} for p in pts]) if len(pts) <= 4 else []
    if not icons or not all(icons):
        icons = [None] * len(pts)                                  # one look per slide: all icons or all numbers
    y = top
    bounds, claims = [top], []
    tracker = len(pts) >= 2                               # the points are the deck's numbered sections
    for i, (a, d, h) in enumerate(laid):
        rh = h if len(laid) > 1 else h + gap
        if cellx:                                         # the row's band less 0.04in each side: white gaps between; a
            # claim with no evidence fills its row (one row without left the other cells' air to run over the title)
            c0 = y - gap / 2 + 0.04
            c1 = (y + rh + gap / 2 if i < len(laid) - 1 else y + rh) - 0.04
            _fill(sl, LEFT, c0, (lx + lw if d else dx + dw) - LEFT, c1 - c0, TC.BACKGROUND_2, f"ov_ClaimCell{i + 1}")
        mid = MSO_ANCHOR.MIDDLE if cellx else MSO_ANCHOR.TOP
        if icons[i] and not tracker:
            _icon(sl, icons[i], LEFT + cellx, y + 0.08, 0.42, re.sub(r"\*\*", "", pts[i].get("lead", ""))[:60])
        else:                                             # "01": the same mark as the section number on the slide
            nb_ = _box(sl, LEFT, y + 0.06, lx - LEFT, rh - 0.12 if mid else 0.5, f"role_numeral_{i + 1}", mid)    # that proves this point
            nb_.text_frame.word_wrap = False             # 0.0.33: "01" broke to "0" over "1" in a heavy face
            nb_.text_frame.margin_left = Inches(cellx)
            _write(nb_,
                   [{"text": f"{i + 1:02d}" if tracker else str(i + 1),
                     "size": _one_line_size("00", T["num"], min(0.42, lx - LEFT - cellx), 12), "bold": True,  # a wide face never breaks
                     "heading": True, "numbers": False, "color": TC.ACCENT_1}])       # "01" into "0" over "1"
        # 0.0.33: a point with no evidence (a closing line) runs across both columns, not beside an empty one
        cb = _box(sl, lx, y + 0.06, lw if d else dx + dw - lx, rh - 0.12, f"Claim{i + 1}", mid)
        cb.text_frame.margin_left = cb.text_frame.margin_right = Inches(cellx)   # the words stand in from the cell's
        _write(cb, a, ctx, n)                                                       # edges, the box on the grid (P7)
        claims.append(y + 0.08)
        if d:
            _write(_box(sl, dx, y + 0.06, dw, rh - 0.12, f"Evidence{i + 1}", mid), d, ctx, n)
        if refs:
            pb = _box(sl, rx, y + 0.06, rw, rh - 0.12, f"PageRef{i + 1}", mid)      # on the grid, on the row's own line
            pb.text_frame.word_wrap = False
            _write(pb, [{"text": ("p. " if "-" not in refs[i] else "pp. ") + refs[i], "size": T["label"],
                         "numbers": False, "color": TC.ACCENT_6, "align": PP_ALIGN.RIGHT}])
        if i < len(laid) - 1:
            r0 = dx if cellx else LEFT                    # beside the cells, the rule runs under the evidence only
            if not cellx or d and laid[i + 1][1]:         # and none along a claim's own full cell: its edge is the line
                _rule(sl, r0, y + rh + gap / 2, (rx + rw if mets else RIGHT) - r0, TC.ACCENT_5, 0.5,
                      f"SummaryRule{i + 1}")
            bounds.append(y + rh + gap / 2)
        y += rh + gap
    if mets:
        draw_mets(bounds[:len(mets)] if len(mets) <= len(pts) else [], claims)


def a_waterfall_bridge(ctx, s, sl, n):
    a_chart_takeaway(ctx, dict(s, chart=dict(s["chart"], kind="waterfall")), sl, n)


BENCH_LABEL_W = 1.9                                   # names (and logos) column of a benchmark page
BENCH_ROW_MAX = 0.6                                   # a peer's row at most: bars about 0.33in thick at gap 55%
BENCH_ROW_SHORT = 0.85                                # up to three peers and the median: bars about 0.38in thick


def _bench_panel(ctx, sl, n, c, x, y, w, h, rows_n, name, median_row=True):
    """One multiple across the peers: native horizontal bars in a fixed order (the same order in every panel), a
    Median bar at the foot, a dashed median line across the peers and dotted 25th / 75th percentile lines. Values
    that are not meaningful show NM, not a bar. Returns the bar centres (y) for the shared label column."""
    vals = [None if v is None else float(v) for v in c["values"]]
    if len(vals) != rows_n - median_row:
        raise ValueError(f"panel '{c.get('title', '')}' has {len(vals)} values for {rows_n - median_row} companies")
    med = c.get("median")
    pts = [v for v in vals if v is not None] + ([float(med)] if med is not None else [])
    unit = c.get("unit", "x")
    dec = c["decimals"] if isinstance(c.get("decimals"), int) else 0 if unit != "x" and _decimals(pts) == 0 else 1   # "11%", not "11.0%"
    dec = asked(dict(c, unit=unit, decimals=dec), [{"name": c.get("title"), "values": pts}], _decimals(pts))        # nor 12.0 companies
    shown = [0.0 if v is None else v for v in vals] + ([float(med)] if med is not None else [])
    hi = max(pts) if pts else 1.0
    lo = min(0.0, min(pts)) if pts else 0.0
    amax = _nice_bounds(lo, hi)[1]
    PL = (0.02, 0.78)                                      # plot x and width (fractions of the frame)
    px = lambda v: x + w * (PL[0] + PL[1] * (v - lo) / (amax - lo))  # noqa: E731
    band = h / rows_n                                      # one slot per label row (the Median row even without one)
    centres = [y + band * (j + 0.5) for j in range(rows_n)]
    peers_bottom = y + band * len(vals)
    line_xs = []                                           # where the reference lines run: labels keep clear
    for key, dash, wt, colr in (("p25", 3, 0.75, TC.TEXT_2), ("p75", 3, 0.75, TC.TEXT_2), ("median", 4, 1.5, TC.TEXT_1)):
        v = c.get(key)                                     # drawn first: the bars and their labels sit on top
        if v is None:
            continue
        lx = px(float(v))
        line_xs.append(lx)
        ln = sl.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(lx), Inches(y), Inches(lx), Inches(peers_bottom))
        ln.name = f"ov_{name}{key.capitalize()}"
        ln.line.color.theme_color = colr
        ln.line.width = Pt(wt)
        ln.line.dash_style = dash
    cd = CategoryChartData()
    cd.categories = [str(i + 1) for i in range(rows_n)]
    d0 = "0" + ("." + "0" * dec if dec else "")
    fmt = f'{d0}"{unit}";-{d0}"{unit}"' if unit in ("x", "%") else d0
    cd.add_series(c.get("title", "Value"), shown + [None] * (rows_n - len(shown)), fmt)
    gf = sl.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, Inches(x), Inches(y), Inches(w), Inches(h), cd)
    positive_axis_ids(gf.chart)
    gf.name = f"ov_{name}"
    ch = gf.chart
    ch.has_title = ch.has_legend = False
    ch.font.size = Pt(T["label"])
    pa = ch._chartSpace.find(".//" + qn("c:plotArea"))
    lay = pa.find(qn("c:layout"))
    if lay is None:
        lay = pa.makeelement(qn("c:layout"), {})
        pa.insert(0, lay)
    for e in list(lay):
        lay.remove(e)
    ml = lay.makeelement(qn("c:manualLayout"), {})
    for tag, val in (("c:layoutTarget", "inner"), ("c:xMode", "edge"), ("c:yMode", "edge"), ("c:x", PL[0]),
                     ("c:y", 0.0), ("c:w", PL[1]), ("c:h", 1.0)):
        ml.append(ml.makeelement(qn(tag), {"val": str(val)}))
    lay.append(ml)
    plot = ch.plots[0]
    plot.gap_width = 55
    va, ca = ch.value_axis, ch.category_axis
    va.minimum_scale, va.maximum_scale = lo, amax
    va.visible = False
    va.has_major_gridlines = False
    ca.reverse_order = True
    ca.tick_label_position = XL_TICK_LABEL_POSITION.NONE
    ca.format.line.color.theme_color = TC.TEXT_1
    se = plot.series[0]
    se.format.fill.solid()
    se.format.fill.fore_color.theme_color = TC.ACCENT_4
    se.data_labels.show_value = True
    se.data_labels.number_format = fmt
    _no_wrap(se.data_labels)
    se.data_labels.number_format_is_linked = False
    lpos = _LABEL_POS.get(str(c.get("label_pos") or ""))       # a re-layout moves them off the median line
    se.data_labels.position = lpos or XL_LABEL_POSITION.INSIDE_END    # inside the bar end, white: clear of the lines
    se.data_labels.font.size = Pt(T["label"])
    hl = set(c.get("highlight") or [])
    on_bar = lambda j_: ink_for(TC.TEXT_2 if j_ == len(vals) else TC.ACCENT_1 if j_ in hl else TC.ACCENT_4)  # noqa: E731
    se.data_labels.font.color.theme_color = TC.TEXT_1 if lpos == XL_LABEL_POSITION.OUTSIDE_END else on_bar(-1)
    lab_w = _need_w(f"{max(abs(v) for v in shown) if shown else 0:.{dec}f}{unit}", T["label"]) + 0.08
    x0 = px(0 if lo <= 0 else lo)
    crosses = lambda a, b: any(min(a, b) - 0.03 < lx_ < max(a, b) + 0.03 for lx_ in line_xs)  # noqa: E731
    for j, v in enumerate(shown):                          # a bar too short for its number gets it outside
        if lpos is not None or not (j >= len(vals) or vals[j] is not None):
            continue
        end, sgn = px(v), (1 if v >= (0 if lo <= 0 else lo) else -1)
        short = abs(end - x0) < lab_w
        peer = j < len(vals)                               # the reference lines only run across the peers
        spots = [("in_end", end - sgn * lab_w, end), ("out_end", end, end + sgn * lab_w),
                 ("in_base", x0, x0 + sgn * lab_w)]
        if short:
            spots = [sp for sp in spots if sp[0] == "out_end"]
        pick = next((sp[0] for sp in spots if not (peer and crosses(sp[1], sp[2]))), spots[0][0])
        if pick == "in_end" and on_bar(j) == on_bar(-1):
            continue
        _point_label(se, j, {"out_end": XL_LABEL_POSITION.OUTSIDE_END, "in_end": XL_LABEL_POSITION.INSIDE_END}.get(
            pick, XL_LABEL_POSITION.INSIDE_BASE), fmt, T["label"])   # the point's own label keeps the number format
        se.points[j].data_label.font.color.theme_color = TC.TEXT_1 if pick == "out_end" else on_bar(j)
    for j in range(len(shown)):
        if j == len(vals) or j in hl:                     # the Median bar and the subject company stand out
            f = se.points[j].format
            f.fill.solid()
            f.fill.fore_color.theme_color = TC.TEXT_2 if j == len(vals) else TC.ACCENT_1
        if j < len(vals) and vals[j] is None:             # not meaningful: no bar, no number, an NM note
            dls = se._element.find(qn("c:dLbls"))
            d_ = dls.makeelement(qn("c:dLbl"), {})
            d_.append(d_.makeelement(qn("c:idx"), {"val": str(j)}))
            d_.append(d_.makeelement(qn("c:delete"), {"val": "1"}))
            dls.insert(0, d_)
            _write(_box(sl, px(lo) + 0.04, centres[j] - 0.12, 0.6, 0.24, f"ov_{name}NM{j + 1}", MSO_ANCHOR.MIDDLE),
                   [{"text": "NM", "size": T["label"], "italic": True, "numbers": False}], ctx, n)
    _alt(gf, c.get("alt") or f"{c.get('title', 'Multiple')} by company with the median and quartiles")
    return centres


def a_benchmark(ctx, s, sl, n):
    """Peer benchmarking without a table: the companies lined up once (name and optional logo), one panel per
    multiple or metric beside each other in the same order, each with its median line and Median bar, the
    subject company highlighted; the so-what panel under them."""
    _header(ctx, s, sl, n)
    b = s["benchmark"]
    names = [str(v) for v in b["companies"]]
    panels = b["panels"][:4]
    logos = b.get("logos")
    if logos is None:                                  # fetched marks for real companies (logos.py), drawn as vectors
        from .logos import for_names
        logos = for_names(names)
    tk = s.get("takeaway") or {}
    lead = ([{"text": tk["text"], "size": T["head"], "bold": True, "numbers": False, "prov": tk.get("prov")}]
            if tk.get("text") else [])
    bl = [{"text": x["text"] if isinstance(x, dict) else str(x), "size": T["body"], "bullet": True,
           "space_before": 4, "prov": x.get("prov") if isinstance(x, dict) else None} for x in s.get("bullets") or []]
    notes = s.get("footnotes") or []
    notes_h = _notes_h(notes) if notes else 0
    bottom_all = FOOT_RULE_Y - 0.04 - notes_h
    medians = any(p_.get("median") is not None for p_ in panels)   # none: no row for it, or the axis ran on under the bars
    rows_n = len(names) + medians
    head_h = 0.42
    # one composition: the panel's own height first (shrink-wrapped), the peers' rows take the rest (up to 0.62in a
    # row, so bars stay bars), and the panel follows the bars at one gap
    need = (_panel(ctx, s, sl, n, LEFT, 0, RIGHT - LEFT, 0.45 * (bottom_all - BODY_Y), lead, bl, dry=True, grow=False)
            if (lead or bl) else 0)
    # a thin page gives the room to the bars first (up to BENCH_ROW_MAX a row: bars stay well under the P20 slab
    # limit), then to the panel's type, then to the gap between them (capped)
    room = bottom_all - BODY_Y - head_h - (need + 0.25 if need else 0)
    # two peers and a median left half the page empty under 0.6 in rows (0.0.38 Harbor deck): a short list takes
    # taller rows, the bars still well under a slab
    row_max = BENCH_ROW_MAX * (1 if medians else rows_n + 1) / (1 if medians else rows_n) if len(names) > 3 else BENCH_ROW_SHORT
    want_h = min(rows_n * row_max, max(rows_n * 0.36, room))
    top = BODY_Y + head_h
    pgap = 0.25
    if lead or bl:
        rest = bottom_all - (top + want_h + pgap)
        pgap += max(0.0, min(RHYTHM_MAX - pgap,
                             rest - _panel(ctx, s, sl, n, LEFT, 0, RIGHT - LEFT, rest, lead, bl, dry=True)))
    gap = 0.3
    pw = (RIGHT - LEFT - BENCH_LABEL_W - gap * (len(panels) - 1)) / len(panels)
    band = want_h / rows_n
    for j, nm_ in enumerate(names + [b.get("median_label", "Median")] * medians):   # the shared label column, top to bottom
        cy = top + band * (j + 0.5)
        lx, lw_ = LEFT, BENCH_LABEL_W - 0.1
        logo = logos.get(nm_)
        if logo and Path(logo).exists():
            d = min(0.3, band * 0.8)
            lw = logo_shape(sl, logo, lx, cy - d / 2, d, 1.2, f"ov_Logo{j + 1}", f"{nm_} logo")
            if lw:
                lx, lw_ = lx + lw + 0.06, lw_ - lw - 0.06
        is_med = j == len(names)
        hl = j in set(b.get("highlight") or [])
        blk = [{"text": nm_, "size": T["body"], "bold": is_med or hl, "numbers": False, "italic": is_med}]
        fits = lambda: _need(blk, lw_) <= band + 0.06     # noqa: E731  _need's own 0.05 pad; two lines fit a row
        ok = fits()                             # a long name ("Meridian Gauges (Apex Capital, 2025)") wrapped onto
        words = nm_.split()                     # three lines and ran into the rows above and below: shorten it with an
        while not ok and len(words) > 1:        # ellipsis at full size (P5); the full name stays in the alt text
            words = words[:-1]
            blk[0]["text"] = " ".join(words).rstrip(",(") + "…"
            ok = fits()
        box = _box(sl, lx, cy - band / 2, lw_, band, f"ov_BenchName{j + 1}", MSO_ANCHOR.MIDDLE)
        _write(box, blk, ctx, n)
        if blk[0]["text"] != nm_:
            _alt(box, nm_)
    for i, pn in enumerate(panels):
        x = LEFT + BENCH_LABEL_W + i * (pw + gap)
        _write(_box(sl, x, BODY_Y, pw, head_h - 0.06, f"ov_BenchHead{i + 1}", MSO_ANCHOR.BOTTOM),
               [{"text": pn.get("title", ""), "size": T["head"], "bold": True, "numbers": False}], ctx, n)
        _rule(sl, x, top - 0.04, pw, TC.TEXT_1, 0.75, f"ov_BenchRule{i + 1}")
        _bench_panel(ctx, sl, n, dict(pn, highlight=b.get("highlight"), label_pos=pn.get("label_pos") or s.get("label_pos")),
                     x, top, pw, want_h, rows_n, f"Bench{i + 1}", medians)
        ctx.track(n, " ".join(str(v) for v in pn.get("values") or []), pn.get("prov"))
    ptop = top + want_h + pgap
    _panel(ctx, s, sl, n, LEFT, ptop, RIGHT - LEFT, bottom_all - ptop, lead, bl, shrink=True)
    ctx.notes_top = FOOT_RULE_Y - 0.03 - notes_h if notes else None


def _source_prov(s: dict) -> list:
    """The ids the slide's source line cites: the sources of a chart drawn without its own."""
    src = s.get("source")
    return [p for p in (src.get("prov") or []) if p] if isinstance(src, dict) and isinstance(src.get("prov"), list) else []


def a_football_field(ctx, s, sl, n):
    """Valuation summary: the football field across the full width (methods sorted, reference prices as labelled
    lines), the takeaway band directly under it. Only reached with >= 3 methods in one unit (else football_fallback)."""
    _header(ctx, s, sl, n)
    tk = s.get("takeaway") or {}
    lead = ([{"text": tk["text"], "size": T["head"], "bold": True, "numbers": False, "prov": tk.get("prov")}]
            if tk.get("text") else [])
    bl = [{"text": b["text"] if isinstance(b, dict) else str(b), "size": T["body"], "bullet": True, "space_before": 4,
           "prov": b.get("prov") if isinstance(b, dict) else None} for b in s.get("bullets") or []]
    notes = s.get("footnotes") or []
    notes_h = _notes_h(notes) if notes else 0
    bottom = FOOT_RULE_Y - 0.04 - notes_h
    need = _panel(ctx, s, sl, n, LEFT, 0, RIGHT - LEFT, 0.5 * (bottom - BODY_Y), lead, bl, dry=True, grow=False)
    gf = _range_chart(ctx, sl, n, dict(s["chart"], kind="range", prov=s["chart"].get("prov") or _source_prov(s)),
                      LEFT, BODY_Y, RIGHT - LEFT,
                      bottom - BODY_Y - need - 0.25)
    top = BODY_Y + gf.drawn_h + 0.25
    _panel(ctx, s, sl, n, LEFT, top, RIGHT - LEFT, bottom - top, lead, bl, shrink=True)
    ctx.notes_top = FOOT_RULE_Y - 0.03 - notes_h if notes else None


T_AGENDA_WORDS = 85                  # body words on an agenda page, under the 90 of P10


def a_agenda(ctx, s, sl, n):
    """Agenda, and the section tracker that opens each section: one row per section with a filled number disc, a line
    icon, the section name, the claim it proves and its first page, hairlines between rows. With "current" set, that
    row sits on a grey band and the other rows are greyed out, so the reader sees where the deck is (the
    reference decks' tracker). Sections come from the storyline, not from the model, so they always match the deck."""
    secs = [x for x in (s.get("sections") or []) if isinstance(x, dict) and x.get("title")][:7]
    s = dict(s, title=s.get("title") or "Agenda", subtitle=None)
    _header(ctx, s, sl, n)
    cur = str(s.get("current") or "")
    if not secs:
        return
    from .fit import shorten as _shorten                       # a section name is a whole phrase: cut only at a clause, never mid-way
    def _nm(t: str) -> str:
        t = re.sub(r"\*\*", "", t).strip()
        if len(t.split()) <= 9:
            return t
        got = _shorten(t, 9, 3)                                # at a clause break when one is in reach
        from .cutoff import dangling as _dg
        if _dg(got, as_cut=True):                              # a name that stops before its sentence ends stays whole
            return t
        return got if t.startswith(got) and re.match(r"[,;:.!?]|\s", t[len(got):len(got) + 1] or ".") and len(got.split()) < len(t.split()) and \
            re.search(r"[,;:]\s|\s(?:while|because|but|so|whereas)\s", t[len(got) - 1:len(got) + 12]) else t
    secs = [dict(x, title=_nm(x["title"]), full=x["title"]) for x in secs]
    if any(len(x["title"].split()) > 6 for x in secs):          # long names carry the page: the claim line beside them goes
        secs = [dict(x, detail=None) for x in secs]
    top, bottom = TITLE_RULE_Y + 0.25, BODY_B - 0.1
    rh = min(1.15, (bottom - top) / len(secs))
    big = rh >= 0.95
    name_sz, det_sz = (22, 14) if big else (18, 12)
    _lw = max(len(x["title"].split()) for x in secs)
    name_sz = min(name_sz, 20 if _lw > 6 else 22, 18 if _lw > 9 else 22, 16 if _lw > 12 else 22)
    d = min(0.62, rh - 0.3)                                    # number disc
    from .compose import MAX_ICONS as _MI
    from . import auto_icons as AI                              # each section's own icon in place of its number,
    icons = len(secs) <= _MI and AI.wanted()                   # the page's icon cap (P9); the discs number it.
    ix = LEFT + d + 0.3                                        # 0.0.37: none unless asked (consulting default)
    own = (AI.pick([(x.get("icon"), x["title"], x.get("detail")) for x in secs])   # when every section has one
           if not AI.numbers() else None)
    if own and AI.room(sl, s, len(own)):
        icons, ix = own, LEFT                                  # the icon says which section: no number beside it
    else:
        own = None
    snap = lambda v: colx24(min(23, max(0, math.ceil((v - LEFT) / (CW + GUT) - 1e-6))))  # noqa: E731 - next grid edge
    nx = snap(LEFT + d + 0.3 if own else LEFT + 2 * d + 0.6 if icons else LEFT + d + 0.3)  # name, on the grid (P7)
    px = colx24(21)                                            # page column ("03 - 07")
    nw = colx24(10) + CW - nx
    dx, dw = colx24(12), colx24(20) + CW - colx24(12)
    words = lambda t: len(re.findall(r"\S+", t or ""))  # noqa: E731
    budget = T_AGENDA_WORDS - sum(words(x["title"]) for x in secs)
    if sum(words(x.get("detail")) for x in secs) > budget:      # body words within P10: each claim cut to its first clause
        per = max(0, budget // len(secs))
        secs = [dict(x, detail=re.split(r",\s|;\s|:\s|\s(?:so|because|while|as)\s", x.get("detail") or "")[0].strip())
                for x in secs]
        if sum(words(x.get("detail")) for x in secs) > budget or any(words(x["detail"]) > max(per, 12) for x in secs):
            secs = [dict(x, detail=None) for x in secs]        # still too long: names and pages only
    if not any(x.get("detail") for x in secs):                  # no claim column: the names take its width
        nw = px - GUT - nx
    while name_sz > 12 and max(_need([{"text": re.sub(r"\*\*", "", x["title"]), "size": name_sz, "bold": True}], nw)
                               for x in secs) > rh - 0.06:
        name_sz -= 1                                            # 0.0.37: long section names ran into each other
    if not hasattr(ctx, "agenda_slots"):
        ctx.agenda_slots = []
    for i, sec in enumerate(secs):
        y = top + i * rh
        no = str(sec.get("no") or i + 1)
        on = not cur or no == cur
        if cur and on:
            _fill(sl, LEFT - 0.15, y + 0.04, RIGHT - LEFT + 0.3, rh - 0.08, TC.BACKGROUND_2, f"ov_Current{i + 1}")
        cy = y + (rh - d) / 2
        if own:
            pass
        elif tiles():
            disc = _fill(sl, LEFT, cy, d, d, TC.ACCENT_1 if on else TC.ACCENT_5, f"ov_AgendaNo{i + 1}",
                         MSO_SHAPE.OVAL)
            _shape_text(disc, [{"text": no.zfill(2) if no.isdigit() else no, "size": 15 if big else 13, "bold": True,
                                "numbers": False, "color": TC.BACKGROUND_1, "align": PP_ALIGN.CENTER}],
                        ctx, n, (LEFT, cy, d, d), MSO_ANCHOR.MIDDLE)
        else:                                              # the number as type in the accent, no disc under it
            _write(_box(sl, LEFT, y, d + 0.3, rh, f"ov_AgendaNo{i + 1}", MSO_ANCHOR.MIDDLE),
                   [{"text": no.zfill(2) if no.isdigit() else no, "size": name_sz, "bold": True, "heading": True,
                     "numbers": False, "color": TC.ACCENT_1 if on else TC.ACCENT_5}], ctx, n)
        if icons:
            ic = own[i] if own else next((icon_name(c) for c in (sec.get("icon"), sec["title"], sec.get("detail"))
                                          if c and icon_name(c) != "circle-dot"), "circle-dot")
            _icon(sl, ic, ix, y + (rh - d * 0.85) / 2, d * 0.85, sec["title"], muted=not on)
        col = TC.TEXT_1 if on else TC.ACCENT_6
        _write(_box(sl, nx, y, nw, rh, f"AgendaName{i + 1}", MSO_ANCHOR.MIDDLE),
               [{"text": re.sub(r"\*\*", "", sec["title"]), "size": name_sz, "bold": True, "numbers": False, "color": col}])
        if sec.get("detail"):
            _write(_box(sl, dx, y, dw, rh, f"AgendaDetail{i + 1}", MSO_ANCHOR.MIDDLE),
                   [{"text": re.sub(r"\*\*", "", sec["detail"]), "size": det_sz, "numbers": False,
                     "color": TC.TEXT_2 if on else TC.ACCENT_5}], ctx, n)
        ctx.agenda_slots.append({"sl": sl, "x": px, "y": y, "w": RIGHT - px, "h": rh,
                                 "name": f"AgendaPage{i + 1}", "size": det_sz + 2 if big else det_sz,
                                 "color": TC.TEXT_2 if on else TC.ACCENT_5,
                                 "key": re.sub(r"\*\*", "", sec.get("full") or sec["title"]).strip().lower(),
                                 "fallback": sec.get("page")})   # the range is written once every page is known
        if i < len(secs) - 1 and not cur:
            _rule(sl, LEFT, y + rh, RIGHT - LEFT, TC.ACCENT_5, 0.5, f"AgendaRule{i + 1}")


def _named(s: dict) -> None:
    """A slide with no title takes its topic's or section's words, and one with no form the form its content has: left
    out, either cost the slide its whole layout."""
    if not s.get("title"):
        s["title"] = next((str(s[k]) for k in ("topic", "section", "heading", "subtitle") if s.get(k)), "")
    if not s.get("archetype"):
        s["archetype"] = ("bar_takeaway" if s.get("chart") else "grid" if s.get("parts") else "table_focus" if s.get("table")
                          else "argument_only")


def _wipe(sl) -> None:
    """Take what was drawn on this slide off again; its placeholders stay."""
    for shp in list(sl.shapes):
        if not shp.is_placeholder:
            shp._element.getparent().remove(shp._element)


def _words_only(s: dict) -> dict:
    """A slide as its title and its lines, whatever its spec looks like: what is drawn when nothing else could be."""
    lines, seen = [], set()

    def walk(v, key=""):
        if isinstance(v, dict):
            for k, e in v.items():
                walk(e, str(k))
        elif isinstance(v, list):
            for e in v:
                walk(e, key)
        elif isinstance(v, str) and key in ("text", "lead", "action", "detail", "bullets", "heading", "label", "items"):
            t = v.strip()
            if t and t not in seen and len(lines) < 6:
                seen.add(t)
                lines.append({"text": t[:220]})
    walk({k: v for k, v in s.items() if k not in ("title", "source", "footnotes", "notes", "chart", "table")})
    title = next((str(s[k]) for k in ("title", "topic", "section", "subtitle") if s.get(k)), "")
    return {"archetype": "argument_only", "title": title, "node": s.get("node", ""),
            "blocks": [{"text": "", "bullets": lines or [{"text": title or " "}]}]}


def agenda_sections(slides: list[dict]) -> list[dict]:
    """The deck's sections in order, from the slides' "section" / "section_no" (set from the storyline): name, the
    claim of the section's first slide, its first page and an icon meaning. Covers, agendas and dividers are skipped."""
    out, seen = [], {}
    for i, s in enumerate(slides, 1):
        name = (s.get("section") or "").strip()
        if not name or s.get("archetype") in ("cover", "agenda", "section_divider", "end", "executive_summary"):
            continue
        key = name.lower()
        if key in seen:
            continue
        seen[key] = True
        out.append({"no": str(len(out) + 1), "title": name, "detail": re.sub(r"\*\*|\^\w+", "", s.get("title") or ""),
                    "page": i, "icon": s.get("section_icon") or name})
    return out


def a_divider(ctx, s, sl, n):
    from .chrome import a_divider as _d
    return _d(ctx, s, sl, n)


def a_grid(ctx, s, sl, n):
    """A slide assembled from parts (chart, table, stats, text, callout, process, timeline, matrix2x2, harvey, quote)
    on a grid layout; see parts.py. Imported here, not at the top, because parts.py imports this module."""
    from .parts import a_grid as _a_grid
    return _a_grid(ctx, s, sl, n)


ARCHETYPES = {"argument_only": a_argument_only, "cover": a_cover, "section_divider": a_divider, "challenge_matrix": a_challenge_matrix,
              "text_matrix": a_challenge_matrix, "exhibit_argument": a_exhibit_argument, "table_focus": a_table_focus,
              "table_highlight": a_table_focus, "bar_takeaway": a_chart_takeaway, "column_trend": a_chart_takeaway,
              "line_trend": a_chart_takeaway, "stacked_composition": a_chart_takeaway,
              "waterfall_bridge": a_waterfall_bridge, "football_field": a_football_field, "benchmark": a_benchmark, "closing": a_closing, "next_steps": a_closing, "end": a_cover,
              "grid": a_grid, "agenda": a_agenda,
              "executive_summary": a_executive_summary}
DIVIDERS = {"cover", "section_divider", "appendix_divider", "end"}


def _register_diagram_archetypes():
    """risk_matrix, matrix_3x3, gantt, issue_tree, org_chart, cycle, hub_spoke, pyramid, funnel (diagrams/).
    Registered on first render (the diagrams package imports this module)."""
    from .diagrams import ARCHETYPES as DA, a_diagram
    for a in DA:
        ARCHETYPES.setdefault(a, a_diagram)


def _register_library_archetype():
    """library: a layout from the private slide library drawn as native shapes (component.py). Registered on first
    render; it needs no diagram module."""
    from .component import a_library
    ARCHETYPES.setdefault("library", a_library)


def _register_layout_archetype():
    """layout: a built-in layout (engines/forge/data/layouts.json) drawn as native shapes (layouts.py). Registered on
    first render, like library."""
    from .layouts import a_layout
    ARCHETYPES.setdefault("layout", a_layout)


def _register_decision_archetype():
    """decision: a page that carries one decision (decision_page.py)."""
    from .decision_page import a_decision
    ARCHETYPES.setdefault("decision", a_decision)


FRAME_TOP = os.environ.get("FORGE_FRAME", "white") == "lines"   # default: a white top (no hairline across it)
COVER_DARK = os.environ.get("FORGE_COVER", "dark") == "dark"      # "light": the white cover
NOTES = {"words": None, "off": False}  # the most words a slide's speaker notes keep; off: the request said "no notes"
COVER_LEAD = 0.36             # from the accent bar of a two-column cover to its title
COVER_MID, COVER_SPAN = 3.4, 4.3    # a two-column cover: the middle of its field (above the date rule) and the height
                                     # its sections list may run to
NUMBER_ACCENT = os.environ.get("FORGE_NUMBER_ACCENT", "0") == "1"   # legacy: every number in accent blue
RTL_FONT = "Arial"           # the complex-script face: ships Arabic glyphs on Windows and macOS
DIRECTIONAL = {"homePlate", "chevron", "rightArrow", "leftArrow", "notchedRightArrow", "stripedRightArrow",
               "rightArrowCallout", "leftArrowCallout", "pentagon", "triangle", "rtTriangle", "curvedRightArrow"}


_TIME_CAT = re.compile(r"(?i)(?:FY|Q[1-4]|H[12]|W\d)?\W*(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\W*)?(?:19|20)?\d\d\w{0,2}"
                       r"|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*|Q[1-4]|H[12]|(?:يناير|فبراير|مارس|أبريل|مايو|يونيو|يوليو|أغسطس|سبتمبر|"
                       r"أكتوبر|نوفمبر|ديسمبر)\W*\d*|(?:الربع|النصف)\s.*")


def _turn_charts(sl) -> list[tuple]:
    """The charts of a mirrored slide read from the right as well: the bars grow from the right edge and the first column stands
    there. What is drawn over a chart (a bracket, a callout) is mirrored with the slide, so on a chart left as it was the bracket's
    head struck the wrong value and the callout lay on the bars (24 Dec 2026). A chart over time, a pie or a waterfall keeps its own
    direction: its frame is returned, and what lies on it moves with it."""
    stay = []
    for sh in sl.shapes:
        if not getattr(sh, "has_chart", False):
            continue
        cs = sh.chart._chartSpace
        cats = [v.text or "" for c in list(cs.iter(qn("c:cat")))[:1] for v in c.iter(qn("c:v"))]
        kinds = {e.tag.split("}")[-1] for e in cs.iter() if isinstance(e.tag, str) and e.tag.endswith("Chart") and e.tag != qn("c:autoTitleDeleted")}
        if kinds != {"barChart"} or not cats or all(_TIME_CAT.fullmatch(x.strip()) for x in cats) or (sh.name or "").lower().startswith("waterfall") \
                or any(e.get("val") == "stacked" for e in cs.iter(qn("c:grouping"))) and any(s.find(f".//{qn('a:noFill')}") is not None for s in cs.iter(qn("c:ser"))):
            stay.append((sh.left, sh.top, sh.width, sh.height))
            continue
        for ax in cs.iter(qn("c:catAx"), qn("c:valAx"), qn("c:dateAx")):
            pos, o = ax.find(qn("c:axPos")), ax.find(f"{qn('c:scaling')}/{qn('c:orientation')}")
            if pos is not None and pos.get("val") in ("b", "t"):
                if o is None:
                    sc = ax.find(qn("c:scaling"))
                    o = sc.makeelement(qn("c:orientation"), {"val": "minMax"})
                    log = sc.find(qn("c:logBase"))
                    log.addnext(o) if log is not None else sc.insert(0, o)
                o.set("val", "minMax" if o.get("val") == "maxMin" else "maxMin")
        for ml in cs.iter(qn("c:manualLayout")):
            x, w = ml.find(qn("c:x")), ml.find(qn("c:w"))
            if x is not None and w is not None:
                x.set("val", str(round(1 - float(x.get("val")) - float(w.get("val")), 4)))
            elif x is not None and ml.find(qn("c:xMode")) is None:      # a label moved by hand: the other way
                x.set("val", str(-float(x.get("val"))))
        for tag, a, b in (("c:legendPos", "l", "r"), ("c:dLblPos", "l", "r")):
            for e in cs.iter(qn(tag)):
                e.set("val", {a: b, b: a}.get(e.get("val"), e.get("val")))
    return stay


def _on_chart(sh, frame) -> bool:
    """The chart itself, or a mark drawn on it: inside its width, and touching its height."""
    x, y, w, h = frame
    slack = 91440 // 2
    return sh.left >= x - slack and sh.left + sh.width <= x + w + slack and sh.top < y + h - slack and sh.top + (sh.height or 0) > y + slack


def _turn_table(tbl) -> None:
    """The columns of a table in reading order from the right. The file's own right-to-left mark is honoured by PowerPoint and
    ignored by other programs and by the app's preview, so the columns themselves change places."""
    A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"

    def swap(el, one, two):
        x, y = el.get(one), el.get(two)
        for k, v in ((one, y), (two, x)):
            if v is not None:
                el.set(k, v)
            else:
                el.attrib.pop(k, None)
    pr, grid = tbl.find(f"{A}tblPr"), tbl.find(f"{A}tblGrid")
    if grid is None or (pr is not None and pr.get("rtl") in ("1", "true")):
        return
    if pr is not None:
        swap(pr, "firstCol", "lastCol")
    for c in list(grid.findall(f"{A}gridCol")):
        grid.insert(0, c)
    for tr in tbl.findall(f"{A}tr"):
        groups = []                                          # a cell over several columns keeps its covered cells after it
        for tc in tr.findall(f"{A}tc"):
            if tc.get("hMerge") in ("1", "true") and groups:
                groups[-1].append(tc)
            else:
                groups.append([tc])
        for at, tc in enumerate(c for g in reversed(groups) for c in g):
            tr.remove(tc)
            tr.insert(at, tc)
            tp = tc.find(f"{A}tcPr")
            if tp is not None:
                swap(tp, "marL", "marR")
                left, right = tp.find(f"{A}lnL"), tp.find(f"{A}lnR")
                for ln, tag in ((left, "lnR"), (right, "lnL")):
                    if ln is not None:
                        ln.tag = f"{A}{tag}"
                if right is not None and (left is not None):
                    tp.insert(0, right)                      # the format wants the left line first
                    right.addnext(left)


def apply_rtl(prs) -> int:
    """Every paragraph that is mostly Arabic reads right to left: rtl on the paragraph, right alignment (a centred
    paragraph stays centred), the Arabic language tag and a complex-script face on each run. Deterministic, after
    layout, so any model's Arabic text renders correctly. Returns the number of paragraphs changed."""
    from .common import AR_WORDS, in_order, is_rtl
    A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    n = 0
    W = prs.slide_width
    for sl in prs.slides:                    # a slide whose title reads right to left is mirrored as a whole: the
        title = next((sh for sh in sl.shapes if sh.is_placeholder and sh.placeholder_format.type in (1, 3)), None)
        ttext = title.text_frame.text if title is not None and title.has_text_frame else ""
        if not ttext:                        # first column, step 1 and the panel order start on the right
            ttext = " ".join(sh.text_frame.text for sh in sl.shapes if sh.has_text_frame)[:400]
        if is_rtl(ttext) and not any((sh.name or "").startswith("rtl:mirrored") for sh in sl.shapes):
            stay = _turn_charts(sl)
            W = prs.slide_width                   # a client's page with a band down one side: turned within its own margins, never onto the band
            if CLF.frame() and not re.search(r"arch:(?:" + "|".join(DIVIDERS) + r")\b", sl._element.cSld.get("name") or ""):
                W = int((LEFT + RIGHT) * 914400)
            for sh in sl.shapes:
                if sh.is_placeholder and sh.width is not None and sh._element.find(f".//{A}xfrm") is None:
                    # its place is the layout's: moved sideways alone it fell to the top of the page, a footer across the title
                    sh.left, sh.top, sh.width, sh.height = sh.left, sh.top, sh.width, sh.height
                if sh.left is not None and sh.width is not None:
                    chart = next((c for c in stay if _on_chart(sh, c)), None)
                    if chart is not None:                # an arrow over a chart that keeps its time order keeps its place on it
                        sh.left = int(sh.left + W - 2 * chart[0] - chart[2])
                        continue
                    sh.left = int(W - sh.left - sh.width)
                geom = sh._element.find(f".//{A}prstGeom")
                from .chrome import mirrored_align
                mirrored_align(sh)
                body = sh._element.find(f".//{A}bodyPr")     # the text's own margins turn with it: "01" lay on the edge of its box
                sides = (body.get("lIns"), body.get("rIns")) if body is not None else (None, None)
                if sides != (None, None):
                    body.set("lIns", sides[1] or "91440")
                    body.set("rIns", sides[0] or "91440")
                if geom is not None and geom.get("prst") in DIRECTIONAL:     # arrows and chevrons point the other way
                    xfrm = sh._element.find(f".//{A}xfrm")
                    if xfrm is not None:
                        if xfrm.get("flipH") == "1":
                            del xfrm.attrib["flipH"]
                        else:
                            xfrm.set("flipH", "1")
            for t in sl._element.iter(f"{A}tbl"):
                _turn_table(t)
            mark = sl.shapes[0] if len(sl.shapes) else None
            if mark is not None:
                mark.name = "rtl:mirrored " + (mark.name or "")
    for sl in prs.slides:
        turned = any((sh.name or "").startswith("rtl:mirrored") for sh in sl.shapes)
        from .chrome import PREFIXES                       # these keep the edge they hug (chrome.mirrored_align)
        edge = {p for sh in sl.shapes if (sh.name or "").startswith(PREFIXES) for p in sh._element.iter(f"{A}p")}
        under = {p for sh in sl.shapes if (sh.name or "").startswith("role_subtitle") for p in sh._element.iter(f"{A}p")}
        for p in sl._element.iter(f"{A}p"):
            ts = list(p.iter(f"{A}t")) if turned else []        # the engine's own words, in the slide's language
            whole, own = "".join(t.text or "" for t in ts), False
            new = AR_WORDS.get(whole.strip()) or (re.sub(r"^Sources?:\s*", "المصدر: ", whole) if whole.startswith("Source") else whole)
            if ts and new != whole:
                own, ts[0].text = True, new if len(ts) == 1 or new in AR_WORDS.values() else re.sub(r"^Sources?:\s*", "المصدر: ", ts[0].text or "")
                for t in ts[1:] if new in AR_WORDS.values() else []:
                    t.text = ""
            text = "".join(t.text or "" for t in p.iter(f"{A}t"))
            first = next((c for c in text if c.isalpha()), "")            # "سرّعوا SR-01 Al Aziziyah" on an Arabic slide starts from the right
            if not own and not is_rtl(text) and not (turned and is_rtl(first)):
                if turned and text.strip():
                    ppr = p.find(f"{A}pPr")
                    if ppr is None:
                        ppr = p.makeelement(f"{A}pPr", {})
                        p.insert(0, ppr)
                    ppr.set("rtl", "0")                    # said outright: left open, "+9% p.a." was drawn ".p.a 9%+"
                    # "01" over an Arabic name, "$m" under an Arabic title: on the side the words start from
                    if p not in edge and (p in under or not any(c.isalpha() for c in text) and any(c.isdigit() for c in text)) \
                            and ppr.get("algn") in (None, "l", "just"):
                        ppr.set("algn", "r")
                continue
            ppr = p.find(f"{A}pPr")
            if ppr is None:
                ppr = p.makeelement(f"{A}pPr", {})
                p.insert(0, ppr)
            ppr.set("rtl", "1")
            if ppr.get("algn") in (None, "l", "just"):
                ppr.set("algn", "r")
            ts = [t for t in p.iter(f"{A}t") if t.text]
            for t, said in zip(ts, in_order([t.text for t in ts])):
                t.text = said
            for r in p.iter(f"{A}r", f"{A}fld"):
                rpr = r.find(f"{A}rPr")
                if rpr is None:
                    rpr = r.makeelement(f"{A}rPr", {})
                    r.insert(0, rpr)
                rpr.set("lang", rpr.get("lang") if (rpr.get("lang") or "").startswith("ar") else "ar-SA")
                cs = rpr.find(f"{A}cs")
                if cs is None:
                    cs = rpr.makeelement(f"{A}cs", {})
                    order = ["ln", "noFill", "solidFill", "gradFill", "blipFill", "pattFill", "grpFill", "effectLst",
                             "effectDag", "highlight", "uLnTx", "uLn", "uFillTx", "uFill", "latin", "ea"]
                    after = [c for c in rpr if c.tag.split("}")[-1] in order]
                    (after[-1].addnext(cs) if after else rpr.insert(0, cs))
                cs.set("typeface", RTL_FONT)
            n += 1
    return n


_RENDER_LOCK = threading.RLock()     # render() sets module-level state (BRAND, T, FACE, ICON_SET ...): one deck at a time


def _one_deck_at_a_time(fn):
    """Hold _RENDER_LOCK for the whole of the call: two decks built in two threads run one after the other, so one
    deck's brand, fonts, density and icon set never leak into the other."""
    @wraps(fn)
    def run(*a, **k):
        with _RENDER_LOCK:
            return fn(*a, **k)
    return run


def firm_mode() -> str:
    """How a designed company master is used. "native" (the default since 7 Dec 2026): the deck is drawn by the
    forge renderer on the firm's master, so its fonts, colours, logo, tag and footer frame every page and every
    exhibit, panel and argument is kept. "strict" (MH_FIRM_TEMPLATE_MODE=strict): content only goes into the master's
    own placeholders (engines/forge/strict.py), which drops what a layout has no box for."""
    v = (os.environ.get("MH_FIRM_TEMPLATE_MODE") or "native").strip().lower()
    return "strict" if v == "strict" else "native"


_DOUBLE_CUR = ((re.compile(r"\b(USD|US\$|AUD|CAD|NZD|HKD|SGD)\s?\$\s?(?=[\d(])"), r"\1 "),
               (re.compile(r"\$\s?USD\b\s?"), "USD "),
               (re.compile(r"\b(EUR)\s?€\s?(?=[\d(])"), r"\1 "), (re.compile(r"€\s?EUR\b\s?"), "EUR "),
               (re.compile(r"\b(GBP)\s?£\s?(?=[\d(])"), r"\1 "), (re.compile(r"£\s?GBP\b\s?"), "GBP "))


def normalise_currency(obj):
    """One currency mark per amount in slide text: 'USD $237.82' and '$ USD 237.82' read 'USD 237.82'. Edits the slides
    in place (the renderer writes back into them) and returns the same object."""
    if isinstance(obj, str):
        for rx, rep in _DOUBLE_CUR:
            obj = rx.sub(rep, obj)
        return obj
    if isinstance(obj, list):
        for i, x in enumerate(obj):
            obj[i] = normalise_currency(x)
    elif isinstance(obj, dict):
        for k in list(obj):
            if k not in ("archetype", "kind", "layout", "look", "node"):
                obj[k] = normalise_currency(obj[k])
    return obj


@_one_deck_at_a_time
def render(slides: list[dict], out_path: str, template: str | None = None, fix_labels: bool = True,
           carry: bool = True, theme=None, density: str | None = None, brand: dict | None = None,
           icon_set: str | None = None, notes_words: int | None = None, strict: bool = False,
           house_rules: str | None = None, notes: bool = True, house_style: str | None = None) -> dict:
    settle_in_place(slides)                                 # each field in its shape, whoever wrote the slide
    for s_ in slides or []:
        if isinstance(s_, dict):
            _named(s_)
    HS.set_style(house_style)                               # 0.0.42: the consulting grammar unless "classic"
    for s_ in slides or []:                                 # a slide's "topic" heads its title: "Topic | message"
        if isinstance(s_, dict) and s_.get("topic") and s_.get("title"):
            s_["title"] = HS.with_topic(s_)
    with CLF.on(template, brand, theme, slides, strict and firm_mode() == "strict"):   # a client's template: the grid is its page's
        res = _render_deck(slides, out_path, template, fix_labels, carry, theme, density, brand, icon_set, notes_words,
                           strict, house_rules, notes)
    if not strict and not template and os.environ.get("MH_ONE_TITLE_SIZE", "1") != "0":
        try:
            one_title_size(out_path)
        except Exception as e:  # noqa: BLE001 - the deck stands as drawn
            res.setdefault("errors", []).append(f"title size pass skipped: {type(e).__name__}")
    return res


def one_title_size(path: str) -> int:
    """One title size on every content slide (0.0.37, consulting style: the Edita deck set titles at 25, 22 and 20 pt
    by how long each was). The smallest size any content title needed goes to all of them; a title set smaller still
    fits in fewer lines. The cover, dividers and the closing slide keep theirs. Returns slides changed."""
    from pptx import Presentation
    from pptx.util import Pt
    from .merge import _title_shape
    prs = Presentation(path)
    found = []
    for i, sl in enumerate(prs.slides):
        if i == 0:
            continue
        t = _title_shape(sl)
        if t is None or not t.name.lower().startswith("title"):
            continue
        runs = [r for p in t.text_frame.paragraphs for r in p.runs if r.font.size]
        if not runs:
            continue
        top = max(r.font.size.pt for r in runs)
        if 18 <= top <= 26:                       # a divider's or a big-number title is not a running title
            found.append((runs, top))
    if len(found) < 2:
        return 0
    low = min(top for _, top in found)
    n = 0
    for runs, top in found:
        if top != low:
            for r in runs:
                if r.font.size.pt == top:
                    r.font.size = Pt(low)
            n += 1
    if n:
        prs.save(path)
    return n


def _render_deck(slides, out_path, template=None, fix_labels=True, carry=True, theme=None, density=None, brand=None,
                 icon_set=None, notes_words=None, strict=False, house_rules=None, notes=True) -> dict:
    """strict: build exactly on the template's own layouts and placeholders (engines/forge/strict.py), for a designed
    company master; house_rules: the text of the rules that came with it. Everything below is the usual path.

    Render, then (when LibreOffice is available) re-render up to 3 times moving only chart labels that collide.
    carry=False (a fixed slide count): content longer than its slide is never continued on an extra slide; what
    does not fit goes to the speaker notes and is reported, so the content model can cut or merge it.
    theme: a palette name ("navy", "ocean", "forest", "burgundy", "graphite", "mono") or a dict with "palette",
    "fonts" ("serif", "sans", "calibri", "cambria") and slot -> hex overrides; colours stay theme slots, so the deck
    recolours in PowerPoint (Design > Variants) too.
    density: "present", "balanced" (default) or "read" (density.py): the type scale and how much text a slide keeps
    on the page; what a mode cuts goes to the speaker notes. A slide's own "density" overrides the deck's.
    brand: {"firm", "footer", "logo"} from a company profile (engines/forge/brand.py render_kwargs): the firm label,
    and the logo in the footer of every page and on the cover.
    icon_set: one icon set for the whole deck ("phosphor", "material", "carbon", ... engines/icons SETS), also read
    from theme["icon_set"]; icons are then embedded as SVG with a PNG fallback. Default: Lucide as PNG."""
    if strict and template and firm_mode() == "strict":
        from .strict import render_strict
        return render_strict(slides, out_path, template, house_rules, notes_words=notes_words)
    from .template import theme_spec
    try:                                                   # zero images unless the rules allow pictures (P9)
        from .validate_pptx import load_rules
        PICTURES["allow"] = bool(load_rules()["pptx"].get("images", {}).get("allow_pictures", False)) or \
            os.environ.get("MH_ALLOW_PICTURES") == "1"
    except Exception:                                      # noqa: BLE001 - unreadable rules: the strict default
        PICTURES["allow"] = False
    slides = normalise_currency(slides)
    from . import auto_icons as _AI                          # 0.0.37: no icons unless the user asked
    slides = _AI.strip(slides)
    _set_icons(icon_set or (theme.get("icon_set") if isinstance(theme, dict) else None))
    BRAND.update({**BRAND_OFF, **{k: v for k, v in (brand or {}).items() if k in BRAND}})
    if template:                                           # the firm's master prints its own tag and logo
        marks = master_marks(template)
        if marks["confidential"]:
            BRAND["confidential"] = False
        if marks["logo"]:
            BRAND["logo"] = None
    DENSITY["deck"] = set_density(density)
    NOTES["words"] = notes_words or NT.WORDS               # speaker notes: about 40 to 120 words unless asked for more
    NOTES["off"] = not notes                               # "no notes": nothing moved to the notes while drawing either
    spec = theme_spec(theme)
    FRAME["band"] = spec.get("frame") == "band"
    FACE["head"], FACE["body"] = spec["fonts"]["major"], spec["fonts"]["minor"]
    CONTEXT_SLOTS.clear()
    if template and isinstance(theme, dict) and isinstance(theme.get("context_slots"), dict):
        CONTEXT_SLOTS.update(theme["context_slots"])
    if template:                                           # a firm master: the source line starts after its logo
        marks_ = master_marks(template)
        BRAND["footer_left"], BRAND["head_reserve"] = marks_.get("footer_left"), marks_.get("head_reserve")
    template = template or default_template(theme)
    res = _render(slides, out_path, template, carry)
    if not fix_labels:
        return res
    if not _has_bubble_labels(slides):                       # only bubble labels move: no LibreOffice run without them
        set_density(DENSITY["deck"])                         # the state the label check leaves behind
        return res
    from .common import find_soffice
    if not find_soffice():                                   # no LibreOffice: nothing to measure labels with
        return res
    try:
        for _ in range(3):
            moved = _relabel(slides, out_path)
            if not moved:
                break
            res = _render(slides, out_path, template, carry)
    except Exception as e:                                   # QA aid only: never fail the build on it
        res["errors"].append(f"label check skipped: {type(e).__name__}")
    finally:
        set_density(DENSITY["deck"])
    return res


FRAME = {"band": False}         # the deck's content-slide frame (template.FRAMES): "band" = dark title band
SPLIT_TABLES = {"on": False}  # a short table beside its argument; off: the table runs full width, its so-what under it
POINTS = {"on": True}      # argument columns as designed points (icon cards); off: the text column as before
PICTURES = {"allow": False, "dirs": []}     # zero images (rules pptx.images.allow_pictures): raster logos are left out


def logo_shape(sl, path, x, y, h, max_aspect, name, alt, exact_w=None) -> float:
    """A logo at height h: an SVG logo as one native vector shape in the text colour (zero images, recolours with the
    theme); a raster logo only when pictures are allowed. Returns the drawn width in inches (0: not drawn)."""
    p = Path(path)
    if p.suffix.lower() == ".svg":
        from .vector import add_svg_colors, parse_svg, tight_box
        try:
            txt = p.read_text()
            box = tight_box(parse_svg(txt))                 # the mark's own bounds, not its canvas
            w = exact_w or min(h * box[2] / max(box[3], 1e-6), h * max_aspect)
            if not exact_w and w < h * box[2] / max(box[3], 1e-6):      # too wide for the room: keep the aspect
                h = w * box[3] / box[2]
            shp = add_svg_colors(sl, txt, x, y, w, h, name, "logo:" + re.sub(r"\s+logo$", "", alt))   # own colours
            return w if shp is not None else 0.0
        except Exception:                                  # a broken logo never breaks the deck
            return 0.0
    if not PICTURES["allow"]:
        return 0.0
    pic = sl.shapes.add_picture(str(p), Inches(x), Inches(y), height=Inches(h)) if exact_w is None else \
        sl.shapes.add_picture(str(p), Inches(x), Inches(y), Inches(exact_w), Inches(h))
    pic.name = name
    _alt(pic, alt)
    return pic.width / 914400


def _firm_label(s) -> str:
    """The footer label: the company's footer line when it fits the label column, else its name, else the default."""
    foot = BRAND.get("footer") or ""
    if foot and (len(foot) <= 30 or BRAND.get("footer_every")):   # a footer the request spells out is used as
        return foot                                                # written, whatever its length (Daniel, 0.0.19)
    return s.get("firm") or BRAND.get("firm") or FIRM


def _logo_size(path: str, h: float, max_w: float) -> tuple[float, float]:
    if str(path).lower().endswith(".svg"):
        from .vector import parse_svg, tight_box
        _, _, w0, h0 = tight_box(parse_svg(Path(path).read_text()))
    else:
        from PIL import Image
        with Image.open(path) as im:
            w0, h0 = im.size
    w = h * w0 / max(1, h0)
    if w > max_w:
        h, w = h * max_w / w, max_w
    return w, h


def _logo(sl, x_right: float, y: float, h: float, max_w: float, name: str, x_left: float | None = None) -> float:
    """Place the brand logo (right-aligned at x_right, or left-aligned at x_left); returns its width (0 if none)."""
    p = BRAND.get("logo")
    if not p or not Path(p).exists():
        return 0.0
    try:
        w, hh = _logo_size(p, h, max_w)
    except Exception:                                      # an unreadable image never breaks the deck
        return 0.0
    x = x_left if x_left is not None else x_right - w
    return logo_shape(sl, p, x, y + (h - hh) / 2, hh, w / max(hh, 1e-6), name,
                      f"{BRAND.get('firm') or 'Company'} logo", exact_w=w)


_CYCLE = ["right", "left", "above", "below"]
_LABEL_POS = {"outside_end": XL_LABEL_POSITION.OUTSIDE_END, "inside_end": XL_LABEL_POSITION.INSIDE_END,
              "inside_base": XL_LABEL_POSITION.INSIDE_BASE, "center": XL_LABEL_POSITION.CENTER,
              "above": XL_LABEL_POSITION.ABOVE, "below": XL_LABEL_POSITION.BELOW,
              "right": XL_LABEL_POSITION.RIGHT, "left": XL_LABEL_POSITION.LEFT}   # where a data label may sit


def _has_bubble_labels(slides) -> bool:
    """True when some slide has a bubble chart with a labelled point: the only labels _relabel moves. Without one,
    its LibreOffice render (a fresh soffice per deck) could never change anything."""
    for s in slides or []:
        c = (s.get("chart") or {}) if isinstance(s, dict) else {}
        if isinstance(c, dict) and c.get("kind") == "bubble" and any(
                isinstance(p, dict) and p.get("label") for p in c.get("points") or []):
            return True
    return False


def _relabel(slides, out_path) -> int:
    """Render to PDF, find chart labels whose text collides with other text, move each to its next position."""
    import tempfile
    from .common import soffice_convert
    from .validate_pptx import _pdf_spans
    with tempfile.TemporaryDirectory() as td:
        pages = _pdf_spans(str(soffice_convert(out_path, "pdf", td)))
    moved = 0
    for (pw, spans), s in zip(pages, slides):
        c = s.get("chart") or {}
        if c.get("kind") != "bubble":
            continue
        k = 13.333 / pw
        boxes = [(t, (b[0] * k, b[1] * k, b[2] * k, b[3] * k)) for t, b in spans]
        for p in c["points"]:
            lab = p.get("label")
            if not lab:
                continue
            first = lab.split()[0]
            mine = [bx for t, bx in boxes if t.strip().startswith(first)]
            hit = False
            for (x0, y0, x1, y1) in mine:
                for t, (a0, b0, a1, b1) in boxes:
                    if t.strip().startswith(first) or not t.strip():
                        continue
                    if min(x1, a1) - max(x0, a0) > 0.03 and min(y1, b1) - max(y0, b0) > 0.04:
                        hit = True
            if hit:
                cur = p.get("label_pos") or "right"
                nxt = _CYCLE[(_CYCLE.index(cur) + 1) % 4] if cur in _CYCLE else "right"
                tried = p.setdefault("_tried", [cur])
                if nxt not in tried:
                    p["label_pos"] = nxt
                    tried.append(nxt)
                    moved += 1
    return moved


def _tabular(s: dict) -> bool:
    """A slide whose body is rows of text across the page: a table slide, or a grid with a table, Harvey-ball or
    text-only rows part."""
    a = s.get("archetype")
    return a in ("table_focus", "table_highlight") or (a == "grid" and any(
        isinstance(p, dict) and p.get("type") in ("table", "harvey") for p in s.get("parts") or []))


def _flex_rows(s: dict) -> bool:
    """A rows slide that can be drawn as columns instead: 2-4 risks or issues, or 2-4 next steps."""
    a = s.get("archetype")
    if a == "challenge_matrix":
        return 2 <= len(s.get("rows") or []) <= 4
    if a in ("closing", "next_steps"):
        return 2 <= len(s.get("steps") or []) <= 5
    return False


def _chart_kind(s: dict) -> str | None:
    """'flex' for a chart slide that can draw its points beside the chart or under it, 'short' for a chart of a few
    bars (beside its argument, on the left or mirrored), 'side' for one that always has a column beside its exhibit
    (exhibit_argument), None otherwise."""
    if not isinstance(s, dict):
        return None
    if s.get("archetype") == "exhibit_argument" or s.get("layout") == "side":   # asked for: kept
        return "side"
    if s.get("archetype") in CHART_SIDE and isinstance(s.get("chart"), dict) and \
            len(s["chart"].get("categories") or []) <= 5:
        return "short"
    if s.get("archetype") in CHART_SIDE and 2 <= len(s.get("bullets") or []) <= 4:
        return "flex"
    if s.get("archetype") in ("table_focus", "table_highlight") and 2 <= len(s.get("bullets") or []) <= 4 \
            and isinstance(s.get("table"), dict):
        try:                                             # a small table of one measure is drawn as a chart
            if _table_chart(normalize(s)):
                return "flex"
        except Exception:                                # noqa: BLE001 - a table the renderer will report on
            return None
    return None


def plan_chart_forms(slides: list) -> list:
    """Runs of chart slides alternate a column beside the chart ("side") and a row of cards under it ("band"), so two
    chart slides in a row never share a composition; fixed side pages (exhibit + argument) anchor the alternation."""
    out = list(slides)
    i = 0
    while i < len(out):
        if not _chart_kind(out[i]):
            i += 1
            continue
        j = i
        while j + 1 < len(out) and _chart_kind(out[j + 1]):
            j += 1
        want = None
        options = {"side": ["side"], "flex": ["side", "band"], "short": ["side", "mirror"]}
        for k in range(j, i - 1, -1):                    # from the end of the run back: alternate around fixed pages
            kind = _chart_kind(out[k])
            form = next((f for f in options[kind] if f != want), options[kind][0])
            if kind != "side":
                out[k] = dict(out[k], _form=form)
            want = form
        i = j + 1
    return out


def plan_forms(slides: list) -> list:
    """No two slides in a row look alike (house style): a risk matrix or next-steps slide next to a table-like slide
    is drawn as columns (icon columns, a numbered process), banded rows are used once per deck at most, and runs of
    chart slides alternate their composition."""
    from .unit_style import big_units, name_units
    slides = plan_chart_forms([name_units(big_units(hoist_payload(s))) for s in slides])   # 3.4 under "$bn", never 3,400,000,000
    try:                                                  # a layout from the user's slide library where one fits the
        from .library_pick import prefer                  # slide (the slide as written is its fallback)
        slides = prefer(slides)
    except Exception as _swx:                                     # noqa: BLE001 - the library never breaks a deck
        swallowed(_swx, "forge.render.plan_forms")
    secs: dict = {}
    content = [s for s in slides if isinstance(s, dict) and s.get("archetype") not in (
        "cover", "section_divider", "agenda", "end")]
    if len(content) <= 1:                                 # one slide is not a section of anything: no "01" in its
        for k_, s in enumerate(slides):                   # corner (release report, a one-slide TAM/SAM/SOM ask)
            if isinstance(s, dict) and (s.get("tracker") or s.get("section_no")):
                slides[k_] = {k: v for k, v in s.items() if k not in ("tracker", "section_no")}
    for k_, s in enumerate(slides):                       # "01 | Section" over every content slide's title
        if len(content) <= 1:
            break
        if isinstance(s, dict) and s.get("archetype") not in ("cover", "section_divider", "agenda", "end",
                                                              "executive_summary") \
                and str(s.get("section") or "").strip() and str(s.get("section")).strip().lower() != "cover":
            # (the summary carries no number: its numbered points ARE the sections that follow)
            name = re.sub(r"\s+", " ", str(s["section"]).strip())
            secs.setdefault(name.lower(), len(secs) + 1)
            slides[k_] = dict(s, _section=f"{secs[name.lower()]:02d} | {name[:1].upper() + name[1:]}")
    if len(secs) == 1:                                    # one section for the whole deck: "01" on every page
        slides[:] = [{k: v for k, v in s.items() if k != "_section"} if isinstance(s, dict) else s
                     for s in slides]                     # numbers nothing (benchmark: a valuation deck)
    elif len(secs) >= 2:                                  # 0.0.39: the summary's point k names the pages section k
        span: dict = {}                                   # is proved on ("4-5"), as a consulting summary does
        for k_, s in enumerate(slides, 1):
            m_ = re.match(r"(\d+) \|", str(s.get("_section") or "")) if isinstance(s, dict) else None
            if m_:
                lo_, hi_ = span.get(int(m_.group(1)), (k_, k_))
                span[int(m_.group(1))] = (min(lo_, k_), max(hi_, k_))
        pages_ = [(f"{a}" if a == b else f"{a}-{b}") for a, b in (span.get(k) for k in range(1, len(secs) + 1)) if a]
        for k_, s in enumerate(slides):
            if isinstance(s, dict) and s.get("archetype") == "executive_summary" and len(pages_) == len(secs) \
                    and len(slides) >= 10:                # in a short deck "pp. 3-4" read as a note somebody forgot
                slides[k_] = dict(s, _pages=pages_)
        summ = next((s for s in slides if isinstance(s, dict) and s.get("archetype") == "executive_summary"), None)
        if summ is not None and len([p_ for p_ in summ.get("points") or [] if p_]) != len(secs):
            # the owner's water deck: the summary numbered its points 01 to 04, the pages carried 01 and 03 for other
            # things. A number on a page means the summary's point of that number, or there is none
            slides[:] = [{k: v for k, v in s.items() if k not in ("_section", "_pages")} if isinstance(s, dict) else s
                         for s in slides]
    out, prev_tab, rows_used = [], False, 0
    for i, s in enumerate(slides):
        if not isinstance(s, dict):
            out.append(s)
            continue
        nxt = slides[i + 1] if i + 1 < len(slides) and isinstance(slides[i + 1], dict) else {}
        if _flex_rows(s):
            if prev_tab or _tabular(nxt) or rows_used:
                out.append(dict(s, _form="columns"))
                prev_tab = False
                continue
            rows_used += 1
            out.append(s)
            prev_tab = True
            continue
        prv = slides[i - 1] if i > 0 and isinstance(slides[i - 1], dict) else {}
        side_next = nxt.get("archetype") == "exhibit_argument" or nxt.get("_form") == "side"
        side_prev = prv.get("archetype") == "exhibit_argument" or prv.get("_form") == "side"
        if s.get("archetype") == "grid" and (side_next or side_prev) and any(
                isinstance(p_, dict) and p_.get("type") == "chart" for p_ in s.get("parts") or []):
            s = dict(s, _form="mirror")                  # a chart grid beside a chart-and-column page: chart right
        out.append(s)
        prev_tab = _tabular(s)
    return out


CHART_SIDE = ("bar_takeaway", "column_trend", "line_trend", "stacked_composition", "waterfall_bridge")


def _tag_list(s: dict) -> list[str]:
    t = s.get("tags")
    if not isinstance(t, (list, tuple)):
        return []
    return [x for x in (str(v).strip() for v in t if isinstance(v, (str, int, float))) if x]


def _finite(s: dict) -> dict:
    """NaN/Infinity (json.loads accepts them) in chart numbers would abort chart drawing: they become 0."""
    import math

    def fix(v):
        if isinstance(v, float) and not math.isfinite(v):
            return 0.0
        if isinstance(v, list):
            return [fix(x) for x in v]
        if isinstance(v, dict):
            return {k: fix(x) for k, x in v.items()}
        return v
    return dict(s, chart=fix(s["chart"])) if isinstance(s.get("chart"), (dict, list)) else s


_KEEP_PH = {"title", "ctrTitle", "dt", "ftr", "sldNum"}
CONTEXT_SLOTS: dict = {}       # theme slots a firm master holds a brand colour in where the renderer draws context


def _set_context_slots(prs, slots: dict) -> None:
    """Set only the context slots (accent5 rules and peers, accent6 muted text) in every master's theme; the firm's
    other colours and its fonts are untouched (engines/forge/brand.py context_roles)."""
    from lxml import etree as _et
    seen = set()
    for m in prs.slide_masters:
        part = next((r.target_part for r in m.part.rels.values() if r.reltype.endswith("/theme")), None)
        if part is None or id(part) in seen:
            continue
        seen.add(id(part))
        x = _et.fromstring(part.blob)
        a = "http://schemas.openxmlformats.org/drawingml/2006/main"
        cs = x.find(f".//{{{a}}}clrScheme")
        if cs is None:
            continue
        for el in cs:
            name = _et.QName(el).localname
            if name in slots and re.fullmatch(r"[0-9A-Fa-f]{6}", str(slots[name])):
                for c in list(el):
                    el.remove(c)
                _et.SubElement(el, f"{{{a}}}srgbClr", val=str(slots[name]).upper())
        part._blob = _et.tostring(x, xml_declaration=True, encoding="UTF-8", standalone=True)


def _drop_empty_placeholders(prs) -> None:
    """Placeholders a slide left empty go: on a firm's master the renderer draws on its titled layout, and that layout's
    body, tracker and source boxes would show 'Click to add text' in PowerPoint (and a grey frame in some viewers)."""
    for sl in prs.slides:
        for ph in list(sl.placeholders):
            pe = ph._element.find(".//" + qn("p:ph"))
            kind = (pe.get("type") if pe is not None else None) or "body"
            if kind in _KEEP_PH:
                continue
            if ph.has_text_frame and ph.text_frame.text.strip():
                continue
            if ph._element.tag != qn("p:sp"):              # a filled chart, table or picture placeholder stays
                continue
            ph._element.getparent().remove(ph._element)


def master_marks(template: str | None) -> dict:
    """What a firm's master already prints on every page: a confidentiality tag, a logo. The renderer then adds
    neither again (the firm-template Autodesk deck printed 'Strictly Private & Confidential' twice)."""
    out = {"confidential": False, "logo": False, "footer_left": None, "head_reserve": None}
    if not template:
        return out
    try:
        prs = open_pptx(template)
    except Exception:                                      # noqa: BLE001 - unreadable: nothing is known
        return out
    for m in prs.slide_masters:
        for sh in m.shapes:
            if sh.is_placeholder:
                continue
            if sh.shape_type in (6, 13) and "logo" in (sh.name or "").lower() or sh.shape_type == 13:
                out["logo"] = True
            try:                                           # a logo or footer text in the bottom-left corner: the
                h_in = prs.slide_height / 914400           # source line starts after it (0.0.41: text too)
                x1 = (sh.left + sh.width) / 914400
                if sh.top / 914400 > h_in - 0.9 and sh.left / 914400 < 2.5 and x1 < 6.0:
                    out["footer_left"] = max(out["footer_left"] or 0, x1 + 0.12)
            except Exception as _swx:                      # noqa: BLE001 - a shape without a position
                swallowed(_swx, "forge.render.master_marks")
            if sh.has_text_frame and re.search(r"(?i)confidential|private", sh.text_frame.text or ""):
                out["confidential"] = True
            try:                                           # artwork in the title band, right half: titles keep
                w_in = prs.slide_width / 914400            # clear of it
                if sh.top / 914400 < 0.5 and sh.left / 914400 > w_in / 2 and sh.width / 914400 < w_in / 2:
                    out["head_reserve"] = max(out.get("head_reserve") or 0, RIGHT - sh.left / 914400 + 0.1)
            except Exception as _swx:                      # noqa: BLE001 - a shape without a position
                swallowed(_swx, "forge.render.master_marks")
    return out


def _render(slides: list[dict], out_path: str, template: str | None = None, carry: bool = True) -> dict:
    _register_diagram_archetypes()
    _register_library_archetype()
    _register_layout_archetype()
    _register_decision_archetype()
    prs = open_pptx(template) if template else Presentation(default_template())   # a .potx master too
    for sid in list(prs.slides._sldIdLst):
        prs.part.drop_rel(sid.rId)
        prs.slides._sldIdLst.remove(sid)
    if template and CONTEXT_SLOTS:
        _set_context_slots(prs, CONTEXT_SLOTS)
    CLF.paint(prs)
    ctx = Ctx({})
    ctx.design = {}                                       # slide number -> which path drew it (design.py)
    errors = []
    remarks: list[str] = []                               # what was cut, moved or not used, slide by slide
    moved: dict[int, str] = {}                            # slide -> the words drawing moved into its notes
    try:                                                  # the deck's own master: a library layout is measured
        from .library_pick import TRIAL as _LPT           # against the native slide drawn on it (libcheck.py)
        if not _LPT.get("depth"):
            _LPT["template"] = template
    except Exception as _swx:                                      # noqa: BLE001
        swallowed(_swx, "forge.render._render")
    try:
        queue = plan_forms(list(slides))
    except Exception:                                      # noqa: BLE001 - one bad slide must not lose the deck
        queue = []
        for s0 in slides:
            try:
                queue += plan_forms([s0])
            except Exception as e:                         # noqa: BLE001
                errors.append(f"slide {len(queue) + 1}: could not plan its form ({type(e).__name__}: {e}); drawn as given")
                queue.append(s0)
    try:                                                  # planned: the next deck (or a direct prefer) does not
        if not _LPT.get("depth"):                         # measure on this deck's template
            _LPT.pop("template", None)
    except Exception as _swx:                                      # noqa: BLE001
        swallowed(_swx, "forge.render._render")
    ctx.sections = _plain_words(agenda_sections([s0 for s0 in slides if isinstance(s0, dict)]))   # the cover lists them
    ctx.agenda_page = any(isinstance(s0, dict) and s0.get("archetype") == "agenda" for s0 in slides)
    n = 0
    from collections import Counter
    used = Counter(t for s0 in slides if isinstance(s0, dict) and s0.get("archetype") not in DIVIDERS
                   for t in set(_tag_list(s0)))
    deck_stamps = [t for t, k in used.most_common() if k >= 2][:2]   # "Preliminary" marks the deck: every slide (P19)
    while queue:
        s = queue.pop(0)
        mode = set_density(s.get("density") or DENSITY.get("deck"))
        own = [t for t in _tag_list(s) if t not in deck_stamps]
        ctx.stamps = (deck_stamps + own)[:2]               # a slide's own qualifier stays on that slide
        raw = s
        try:
            s = dict(condense(normalize(_finite(s)), mode), tags=[])
            bad = None
        except Exception as e:                             # noqa: BLE001 - a wrong-typed field costs this slide only
            s, bad = dict(raw, tags=[]), f"{type(e).__name__}: {e}"
        spec = s.pop("_design", None)                      # a design-first layout spec (design.py), if any
        n += 1
        try:                                               # the cells as the writer filled them, before any reflow
            if plan_cells(raw):
                ctx.plan[str(n)] = plan_cells(raw)
        except Exception as _px:                           # noqa: BLE001 - a record never costs the slide
            swallowed(_px, "forge.render.plan_cells")
        ctx.carry = None
        try:
            serr = ([f"missing or malformed field: {bad}"] if bad else []) or (
                schema_errors(s) if s.get("archetype") not in DIVIDERS and not s.get("_cont") else [])
        except Exception as e:                             # noqa: BLE001
            serr = [f"missing or malformed field: {type(e).__name__}: {e}"]
        if serr:
            errors += [f"slide {n} ({s.get('archetype')}): {e}" for e in serr]
            try:
                s = fallback(s)
            except Exception:                              # noqa: BLE001
                s = dict(s, archetype="argument_only", chart=None, table=None, blocks=[{"text": _txt(s.get("title")),
                         "bullets": []}], bullets=[])
            if spec:
                ctx.design[n] = {"path": "archetype", "why": "the slide failed its schema; the archetype fallback "
                                 "draws it"}
                spec = None
        arch = s.get("archetype")
        fn = CLF.big_page if CLF.frame() and arch in DIVIDERS else ARCHETYPES.get(arch)
        if fn is None:
            errors.append(f"slide {n}: archetype '{arch}' is not in the library {sorted(ARCHETYPES)}")
            fn = a_chart_takeaway if s.get("chart") else a_challenge_matrix
        sl = prs.slides.add_slide(CLF.layout_for(prs, s) or layout(prs, "Title Slide" if arch in DIVIDERS else "Title Only"))
        try:                                               # chart labels read on the deck's own colours
            from . import chartforms as _CF, component as _CO
            _CF.THEME.set(_CO.target_theme(sl))
        except Exception as _swx:                      # noqa: BLE001 - the stock slots decide
            swallowed(_swx, "forge.render.render")
        fb_ = s.get("fallback") if arch == "library" and isinstance(s.get("fallback"), dict) else {}
        sl._element.find(qn("p:cSld")).set("name", f"arch:{arch} node:{s.get('node', '')} density:{mode}"
                                           + (" computed:1" if s.get("fixed") else "")
                                           + (f" as:{fb_['archetype']}" if fb_.get("archetype") else ""))
        src_ = s.get("source") if isinstance(s.get("source"), dict) else {}
        chart_ = s.get("chart") if isinstance(s.get("chart"), dict) else {}
        ctx.slide_prov = chart_.get("prov") or s.get("title_prov") or src_.get("prov")   # what derived figures
                                                                                          # drawn on the slide cite
        ctx.slide_words = _words_of({k: v for k, v in s.items() if k not in ("chart", "notes")})
        ctx.slide_head, ctx.slide_title = _txt(s.get("subtitle")).strip(), _txt(s.get("title")).strip()   # what is measured, what is said
        global BODY_B
        body_b0 = BODY_B
        if src_.get("text") and s.get("footnotes"):         # a note that only repeats the source line goes: slide 7
            from .visual_check import same_source            # printed the source twice (Daniel, round 2)
            s["footnotes"] = [t for t in s["footnotes"] if not same_source(footnote_text(t), str(src_["text"]))]
        notes_ = [t for t in s.get("footnotes") or [] if footnote_text(t)] if arch not in DIVIDERS else []
        if notes_:                                         # notes taller than the band the body leaves them (three
            BODY_B = min(BODY_B, FOOT_RULE_Y - 0.08 - _notes_h(notes_))   # notes, one per line): the body ends
        try:                                               # higher on this slide, the notes never run together
            def draw():
                if not (spec and _designed(ctx, s, sl, n, spec, mode, arch)):
                    fn(ctx, s, sl, n)
                _one_icon_source(sl)                       # library icons only where every icon of the slide is one
            if arch in DIVIDERS or arch in SP.EXEMPT:
                draw()
            else:                                          # composed, audited, and composed another way when a rule breaks
                from .respace import best_page
                best_page(ctx, s, sl, draw, BODY_Y, BODY_B)
            if arch not in DIVIDERS:
                if notes_ and BODY_B < body_b0 and getattr(ctx, "notes_top", None) is None:
                    ctx.notes_top = FOOT_RULE_Y - 0.03 - _notes_h(notes_)
                _footer(ctx, s, sl, n)
        except Exception as e:                             # noqa: BLE001 - one slide never costs the deck
            errors.append(f"slide {n} ({arch}): missing or malformed field: {type(e).__name__}: {e}")
            _wipe(sl)                                       # never leave a half-drawn slide: redraw it simply
            try:
                fb = fallback(dict(s, chart=None) if s.get("chart") else s)
                if fb.get("archetype") == arch:
                    bl = [b for blk in s.get("blocks") or [] for b in [{"text": blk.get("text", "")}] + list(blk.get("bullets") or [])]
                    fb = dict(s, archetype="argument_only", chart=None,
                              blocks=[{"text": "", "bullets": bl + list(s.get("bullets") or [])}])
                sl._element.find(qn("p:cSld")).set("name", f"arch:{fb['archetype']} node:{s.get('node', '')} density:{mode}")
                ARCHETYPES[fb["archetype"]](ctx, fb, sl, n)
                _footer(ctx, fb, sl, n)
            except Exception as e2:
                errors.append(f"slide {n}: fallback layout failed too: {type(e2).__name__}: {e2}")
                _wipe(sl)
                try:                                       # its words alone, which nothing in the spec can break
                    fb = _words_only(s)
                    ARCHETYPES["argument_only"](ctx, fb, sl, n)
                    _footer(ctx, fb, sl, n)
                except Exception as e3:                    # noqa: BLE001
                    errors.append(f"slide {n}: its words could not be set either: {type(e3).__name__}: {e3}")
        finally:
            BODY_B = body_b0
        if ctx.carry and not carry:                         # fixed slide count: never an extra slide; the rows
            left = ctx.carry.get("rows") or (ctx.carry.get("table") or {}).get("rows") or []   # go to the notes
            NT.moved(s, ["; ".join(_txt(r.get("label")) if isinstance(r, dict) else ", ".join(map(str, r))
                               for r in left)])
        if isinstance(raw, dict):
            _track_cited(ctx, raw, sl, n)
            ctx.cites[str(n)] = cites_of(raw)               # what the plan says and cites on this page (P13, P14)
        if arch not in ("cover", "agenda", "end", "executive_summary") and str(s.get("section") or "").strip():
            ctx.pages.append((n, str(s["section"])))        # page ranges for the agenda (chrome.py)
        if s.get("notes") and not NOTES["off"]:             # the one writer of a slide's notes: presenter prose only
            NT.write(sl, s["notes"], NOTES["words"])
            was, now = str(raw.get("notes") or "").strip() if isinstance(raw, dict) else "", str(s["notes"])
            if now.strip() != was:                          # what drawing moved to the notes: cut on purpose, not lost
                old_lines = set(was.splitlines())
                moved[n] = now[len(was):] if was and now.startswith(was) else \
                    "\n".join(x for x in now.splitlines() if x not in old_lines)
        remarks += [f"slide {n}: {m}" for m in NT.qa_of(s)]   # the renderer's remarks: for the record, not the notes
        if ctx.carry and carry:
            queue.insert(0, ctx.carry)
            errors.append(f"slide {n}: rows carried to a continuation slide (content longer than one slide)")
        elif ctx.carry:
            errors.append(f"slide {n}: rows carried to a continuation slide (content longer than one slide); "
                          f"{len(left)} rows left out because the slide count is fixed")
    errors += ctx.overflow
    _one_icon_family(prs)                                   # library icons and a set's icons never share a deck
    from .chrome import finish_agendas
    finish_agendas(ctx)                                     # the agenda's "03 - 07" from the deck as built
    _drop_empty_placeholders(prs)                           # a firm master's body, tracker or source boxes the
    apply_rtl(prs)                                          # slide did not use ("Click to add text" in PowerPoint)
    _reading_order(prs)
    _no_line_shadows(prs)                                   # arrows and lines never carry a shadow
    _chart_rules(prs)                                       # black text, axes without tick marks
    MG.light_forecasts(prs)
    if OPEN_LOOK:
        _open_boxes(prs)                                    # white space, not grey boxes
    try:                                                    # File > Info: the deck's title and the user, never
        from .docmeta import set_core                       # "generated using python-pptx" / "Steve Canny" (0.0.19)
        first = next((s0 for s0 in slides if isinstance(s0, dict) and s0.get("title")), {})
        set_core(prs.core_properties, title=str(first.get("title") or ""))
    except Exception as e:  # noqa: BLE001 - properties never fail a render
        errors.append(f"document properties skipped: {type(e).__name__}")
    from .unit_style import one_style
    one_style(prs, ctx.prov)                                # "bn" or "B", one of them in the whole deck
    prs.save(out_path)
    try:                                                    # P4: at most the density's sizes per text role
        from .typescale import harmonize
        harmonize(out_path)
        from .respace import finish
        finish(out_path)                                    # and one size across the peers of a page, checked last
    except Exception as e:  # noqa: BLE001 - a QA pass never fails the render
        errors.append(f"type-scale pass skipped: {type(e).__name__}: {e}")
    CLF.finish(out_path, template)                           # a client's own theme back in, whole
    prov_path = str(Path(out_path).with_suffix("")) + ".provenance.json"
    Path(prov_path).write_text(json.dumps({"slides": ctx.prov, **({"plan": ctx.plan} if ctx.plan else {}), "cites": ctx.cites}, indent=1))
    from .integrity import sign as _sign
    _sign(prov_path, out_path)                              # the checker only believes a provenance map we signed
    return {"slides": n, "errors": errors, "provenance": prov_path, "design": ctx.design, "remarks": remarks,
            "drawn_kinds": dict(ctx.drawn), "moved_to_notes": moved}


def _labels_over_lines(shapes, order: list) -> list:
    """A label drawn over a line stays over it: a pill on a difference run or a CAGR arrow starts above the line it
    sits on, so the sort by top put it under the line and LibreOffice struck "+25%" through (p3 battery). The same for anything drawn on
    a filled field: words whose box starts a hair above their field were sorted under it, and the page lost them."""
    E = 9144                                               # 0.01 in

    def box(sh):
        if None in (sh.left, sh.top, sh.width, sh.height):
            return None
        return sh.left / E, sh.top / E, (sh.left + sh.width) / E, (sh.top + sh.height) / E

    def filled(sh):
        pr = sh._element.find(qn("p:spPr"))
        return pr is not None and any(pr.find(qn(f"a:{t}")) is not None for t in ("solidFill", "gradFill", "blipFill", "pattFill"))

    lib = [sh.name.startswith("ov_Lib") and min(sh.width or 0, sh.height or 0) for sh in shapes]
    lines = {i for i, sh in enumerate(shapes) if sh._element.tag.endswith("}cxnSp") or 0 < lib[i] < 8 * E}   # (or a thin rail)
    fields = {i for i, sh in enumerate(shapes) if i not in lines and filled(sh)}
    if not lines and not fields:
        return order
    under = {}                                             # what each shape must stay in front of
    boxes = [box(sh) for sh in shapes]                     # read once: a page of 300 shapes compares 45,000 pairs
    for j, sh in enumerate(shapes):
        b = boxes[j]
        if b is None:
            continue
        area = (b[2] - b[0]) * (b[3] - b[1])
        text = sh.has_text_frame and sh.text_frame.text.strip() or lib[j] and j not in lines     # (or a dot on a rail)
        for i in range(j):
            lb = boxes[i] if i in fields or i in lines and text else None
            if lb is None:
                continue
            w, h = min(b[2], lb[2]) - max(b[0], lb[0]), min(b[3], lb[3]) - max(b[1], lb[1])
            if i in lines and w >= 0 and h >= 0 or i in fields and w > 2 and h > 2 and w * h > 0.3 * area:
                under.setdefault(j, set()).add(i)          # a small shape on a field, never the field on the shape
    if not under:
        return order
    out, done, rest = [], set(), list(order)
    while rest:                                            # the reading order, each shape waiting for what it lies on
        q = next(q for q in rest if under.get(q, set()) <= done)   # (always found: a shape lies on earlier ones only)
        rest.remove(q)
        done.add(q)
        out.append(q)
    return out


def _reading_order(prs) -> None:
    """Screen readers and the tab order follow the shape tree, so it runs top to bottom (P18). A stable sort on each
    shape's top edge: a panel or band starts above the text drawn on it, so it stays behind that text; shapes with
    the same top keep their drawing order."""
    tags = ("sp", "grpSp", "graphicFrame", "cxnSp", "pic")
    for sl in prs.slides:
        tree = sl.shapes._spTree
        shapes = [sh for sh in sl.shapes if sh._element.tag.rsplit("}", 1)[-1] in tags]
        tops = [round((sh.top if sh.top is not None else 0) / 9144) for sh in shapes]   # 0.01in steps
        title = [sh.is_placeholder and sh.placeholder_format.type in (1, 3) for sh in shapes]   # TITLE, CENTER_TITLE
        ti = title.index(True) if any(title) else None
        behind = set()                                     # fills drawn under the title (a full-bleed cover, a band)
        if ti is not None:                                 # stay under it: the title is read first, never hidden
            t = shapes[ti]
            for i in range(ti):
                sh = shapes[i]
                if (not (sh.has_text_frame and sh.text_frame.text.strip()) and None not in (sh.left, sh.top, t.left, t.top)
                        and sh.left < t.left + t.width and t.left < sh.left + sh.width
                        and sh.top < t.top + t.height and t.top < sh.top + sh.height):
                    behind.add(i)
        rank = [0 if i in behind else 1 if title[i] else 2 for i in range(len(shapes))]
        order = sorted(range(len(shapes)), key=lambda i: (rank[i], tops[i] if rank[i] == 2 else 0, i))
        order = _labels_over_lines(shapes, order)
        if order == list(range(len(shapes))):
            continue
        anchor = shapes[-1]._element.getnext()           # extLst (if any) stays last
        els = [shapes[i]._element for i in order]
        for el in els:
            tree.remove(el)
        for el in els:
            if anchor is not None:
                anchor.addprevious(el)
            else:
                tree.append(el)


def _designed(ctx, s, sl, n, spec, mode, arch) -> bool:
    """Draw the slide from its design spec (design.py). On a miss the half-drawn shapes are removed, what the attempt
    reported is forgotten, and False lets the archetype draw it; the reason is kept in ctx.design."""
    from .design import draw_design
    before, notes = len(ctx.overflow), s.get("notes")
    try:
        draw_design(ctx, s, sl, n, spec)
        sl._element.find(qn("p:cSld")).set("name", f"arch:{arch} node:{s.get('node', '')} density:{mode} design:image")
        ctx.design[n] = {"path": "image", "layout": spec.get("layout")}
        return True
    except Exception as e:  # noqa: BLE001 - any failure of the rebuild: the archetype draws the slide
        for shp in list(sl.shapes):
            if not shp.is_placeholder:
                shp._element.getparent().remove(shp._element)
        del ctx.overflow[before:]
        if notes is None:
            s.pop("notes", None)
        else:
            s["notes"] = notes
        ctx.design[n] = {"path": "archetype", "why": f"{type(e).__name__}: {e}"[:300]}
        return False

