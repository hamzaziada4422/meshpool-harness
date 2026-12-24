"""Library components: a layout from the private slide library, drawn as native, editable shapes in the deck's theme.

A library item is a one-slide .pptx in the slide library (kb.location(): MESHPOOL_KB, else the user's library in the
data folder). A `library` slide names one item and gives the text for its
slots; the renderer re-expresses the item's shapes (never a picture) in theme colours and theme fonts, scales them
into the body, writes the slot texts and leaves the rest to the rules (P5 type floors, P6 theme colours, P8 overlaps
declared with the `ov_` prefix, P9 zero pictures, P17 group depth). Nothing from the library is stored in the repo; it
is read at render time only, and nothing that names a library item is written into shape names, alt text or notes.

    {"archetype": "library", "item": "<library id>", "slots": {"17": "Where the money goes", "10": "01"},
     "title": "...", "subtitle": "...", "takeaway": {"text": "..."}, "bullets": ["..."], "source": {"text": "..."},
     "text_place": "side" (default: the takeaway and bullets in the right third) or "below" (under a wide layout),
     "even": [[slot index, ...], ...] (optional: groups of equal slots, one per step; a member filled unlike the
     others, a template's highlighted step, takes their fill),
     "fallback": {an ordinary slide dict, drawn instead when the library is off or the item cannot be used}}

`slots` keys are the shape's index in the item's top-level shape order (what the slot labels call `k`); a value is the
text (lines separated by newlines) or, for a table, a list of rows. Every other text in the item is cleared.

Off unless the library holds items and the slide asks for it (the planner, library_pick.py, asks when a layout
fits). Colour mapping (restyle): near white -> bg1, light grey or tint -> bg2, near black -> tx1, dark colour ->
tx2, saturated mid tones -> accent1 for the first hue, accent3 for the second, accent2 and accent4 for further hues,
mid greys -> accent6, light greys -> accent5, pastel tones -> accent4.
"""
from __future__ import annotations

import colorsys
import copy
import os
import io
import re

from lxml import etree
from pptx import Presentation
from pptx.oxml.ns import qn

from . import kb
from . import parts as P
from . import render as R
from meshpool_harness.core.swallowed import swallowed

A = "http://schemas.openxmlformats.org/drawingml/2006/main"
PN = "http://schemas.openxmlformats.org/presentationml/2006/main"
RN = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
EMU = 914400
MIN_PT, MAX_PT = 10.0, 44.0     # 44: a template's big KPI figures stay big (a 28 pt cap shrank them)
MAX_LINE = 19050                       # 1.5 pt: P9 forbids heavier unconnected rules
MAX_SCALE = 1.6

COLOR_TAGS = {f"{{{A}}}{t}" for t in ("srgbClr", "sysClr", "prstClr", "scrgbClr", "hslClr", "schemeClr")}
BAD_TAGS = {f"{{{A}}}{t}" for t in ("gradFill", "effectLst", "effectDag", "scene3d", "sp3d", "blipFill", "blip",
                                    "pattFill", "latin", "ea", "cs", "sym", "buFont", "hlinkClick", "hlinkHover",
                                    "hlinkMouseOver", "extLst")} | {f"{{{PN}}}{t}" for t in
                                                                    ("pic", "style", "custDataLst", "extLst")}
SKIP_PH = {"sldNum", "dt", "ftr"}
GROW = "_grow"                          # a mark on a:bodyPr while a layout is prepared (never written to a deck)
# 140 preset named colours that matter (the rest map by their luminance through the default branch)
PRST = {"black": "000000", "white": "FFFFFF", "red": "FF0000", "green": "008000", "blue": "0000FF", "yellow": "FFFF00",
        "gray": "808080", "grey": "808080", "silver": "C0C0C0", "orange": "FFA500", "navy": "000080",
        "dkGray": "A9A9A9", "ltGray": "D3D3D3", "dkBlue": "00008B", "dkRed": "8B0000", "dkGreen": "006400",
        "ltBlue": "ADD8E6", "ltGreen": "90EE90", "ltYellow": "FFFFE0", "cyan": "00FFFF", "magenta": "FF00FF"}
SYS = {"windowText": "000000", "window": "FFFFFF", "menuText": "000000", "btnFace": "F0F0F0", "btnText": "000000",
       "grayText": "808080"}
NS_SCHEME = {"bg1": "lt1", "tx1": "dk1", "bg2": "lt2", "tx2": "dk2"}
SLOTS = {"bg1": "lt1", "bg2": "lt2", "tx1": "dk1", "tx2": "dk2", "accent1": "accent1", "accent2": "accent2",
         "accent3": "accent3", "accent4": "accent4", "accent5": "accent5", "accent6": "accent6"}
DEFAULT_THEME = {"dk1": "0A1A2F", "lt1": "FFFFFF", "dk2": "0A2540", "lt2": "EEF3FA", "accent1": "1E5BD8",
                 "accent2": "D6E3F8", "accent3": "29B6E8", "accent4": "1A73B8", "accent5": "BFBFBF",
                 "accent6": "6B6B6B"}
HUE_SLOTS = ("accent1", "accent3", "accent2", "accent4")


class Unusable(Exception):
    """The item cannot be re-expressed (nested groups, nothing left, a colour that will not map)."""


def a(t):
    return f"{{{A}}}{t}"


def pn(t):
    return f"{{{PN}}}{t}"


def local(el) -> str:
    return el.tag.rsplit("}", 1)[-1] if isinstance(el.tag, str) else ""


# ------------------------------------------------------------------ loading
_BYTES: dict = {}
# asset ids the registry files outside the slide libraries (the house kit's cut slides and parts) -> their .pptx;
# filled by assets/registry.py, read first, so one drawing path serves every source
PATHS: dict = {}


def _path(item_id):
    if item_id and str(item_id) in PATHS:
        return PATHS[str(item_id)]
    if not item_id or not kb.available():
        return None
    return kb.item_file(str(item_id))


def load(item_id):
    """The item's one-slide Presentation, or None when the knowledge base is off or the item is missing."""
    p = _path(item_id)
    if p is None:
        return None
    key = (str(p), p.stat().st_mtime_ns)
    if key not in _BYTES:
        _BYTES.clear()
        _BYTES[key] = p.read_bytes()
    try:
        prs = Presentation(io.BytesIO(_BYTES[key]))
    except Exception:  # noqa: BLE001 - a damaged file is an unusable item
        return None
    return prs if len(prs.slides) >= 1 else None


# ------------------------------------------------------------------ colours
def _lum(hexv: str) -> float:
    def ch(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (int(hexv[i:i + 2], 16) for i in (0, 2, 4))
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def _ratio(h1: str, h2: str) -> float:
    l1, l2 = sorted((_lum(h1), _lum(h2)), reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


def _hls(hexv):
    r, g, b = (int(hexv[i:i + 2], 16) / 255 for i in (0, 2, 4))
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    return h * 360, s, l


def _hex(r, g, b):
    return "".join(f"{max(0, min(255, int(round(v * 255)))):02X}" for v in (r, g, b))


def source_theme(prs) -> tuple[dict, dict]:
    """(slot -> hex, colour map) of the item's own theme, used only to tell what its scheme colours looked like."""
    theme, cmap = {}, {"bg1": "lt1", "tx1": "dk1", "bg2": "lt2", "tx2": "dk2"}
    try:
        master = prs.slide_masters[0]
        cm = master._element.find(pn("clrMap"))
        if cm is not None:
            for k in cmap:
                if cm.get(k):
                    cmap[k] = cm.get(k)
        for rel in master.part.rels.values():
            if rel.reltype.endswith("/theme"):
                root = etree.fromstring(rel.target_part.blob)
                cs = root.find(f".//{a('clrScheme')}")
                for ch_ in cs:
                    c = ch_[0]
                    theme[local(ch_)] = (c.get("lastClr") or c.get("val") or "000000") if local(c) == "sysClr" \
                        else (c.get("val") or "000000")
    except Exception as _swx:  # noqa: BLE001
        swallowed(_swx, "forge.component.source_theme")
    return theme, cmap


def target_theme(sl) -> dict:
    """The deck's palette (slot -> hex) read from the slide's theme part; the engine's default when unreadable."""
    from .client_frame import palette
    if palette():                                                  # a client's page: what each role shows on it
        return palette()
    try:
        master = sl.slide_layout.slide_master
        for rel in master.part.rels.values():
            if rel.reltype.endswith("/theme"):
                root = etree.fromstring(rel.target_part.blob)
                cs = root.find(f".//{a('clrScheme')}")
                out = dict(DEFAULT_THEME)
                for ch_ in cs:
                    c = ch_[0]
                    out[local(ch_)] = ((c.get("lastClr") or "000000") if local(c) == "sysClr" else c.get("val")
                                       or "000000")
                return out
    except Exception as _swx:  # noqa: BLE001
        swallowed(_swx, "forge.component.target_theme")
    return dict(DEFAULT_THEME)


class Mapper:
    """Colour -> theme slot, by role. The first saturated hue of an item gets accent1, the second accent3, then
    accent2 and accent4; later hues share the nearest earlier one."""

    def __init__(self, src_theme=None, clrmap=None):
        self.src = src_theme or {}
        self.cmap = clrmap or NS_SCHEME
        self.hues: list[float] = []

    def effective(self, c) -> str:
        """The hex a colour element shows (transforms applied); '000000' when it cannot be resolved."""
        t = local(c)
        if t == "srgbClr":
            base = (c.get("val") or "000000")
        elif t == "sysClr":
            base = c.get("lastClr") or SYS.get(c.get("val"), "000000")
        elif t == "prstClr":
            base = PRST.get(c.get("val"), "808080")
        elif t == "scrgbClr":
            base = _hex(*(int(c.get(k) or 0) / 100000 for k in ("r", "g", "b")))
        elif t == "hslClr":
            r, g, b = colorsys.hls_to_rgb(int(c.get("hue") or 0) / 21600000, int(c.get("lum") or 0) / 100000,
                                          int(c.get("sat") or 0) / 100000)
            base = _hex(r, g, b)
        else:                                                  # schemeClr
            v = c.get("val") or "tx1"
            v = self.cmap.get(v, v)
            base = self.src.get(v) or {"lt1": "FFFFFF", "dk1": "000000", "lt2": "EEEEEE", "dk2": "333333"}.get(v)
            if base is None:
                base = "808080" if v.startswith("accent") else "000000"
        if not re.fullmatch(r"[0-9A-Fa-f]{6}", base or ""):
            base = "000000"
        h, s, l = _hls(base)
        h /= 360
        for m in c:
            t2, v = local(m), int(m.get("val") or 0) / 100000
            if t2 == "lumMod":
                l *= v
            elif t2 == "lumOff":
                l += v
            elif t2 == "satMod":
                s *= v
            elif t2 == "satOff":
                s += v
            elif t2 == "tint":
                l = l + (1 - l) * (1 - v)
            elif t2 == "shade":
                l *= v
        l, s = max(0.0, min(1.0, l)), max(0.0, min(1.0, s))
        return _hex(*colorsys.hls_to_rgb(h, l, s))

    def role(self, hexv: str) -> str:
        h, s, l = _hls(hexv)
        if l >= 0.965:
            return "bg1"
        if s < 0.13:                                            # greys
            if l >= 0.82:
                return "bg2"
            if l <= 0.18:
                return "tx1"
            return "accent5" if l >= 0.62 else "accent6"
        if l >= 0.86:
            return "bg2"
        if l <= 0.12:
            return "tx1"
        if l <= 0.30:
            return "tx2"
        if l >= 0.64 or s < 0.2:
            return "accent4" if l >= 0.64 else "accent6"
        for i, hh in enumerate(self.hues):
            d = abs(h - hh)
            if min(d, 360 - d) <= 35:
                return HUE_SLOTS[min(i, len(HUE_SLOTS) - 1)]
        self.hues.append(h)
        return HUE_SLOTS[min(len(self.hues) - 1, len(HUE_SLOTS) - 1)]

    def convert(self, c):
        """Replace colour element c by a schemeClr of its role (children, transforms and alpha dropped)."""
        from .client_frame import same_colour
        hexv = self.effective(c)
        new = etree.Element(a("schemeClr"), val=same_colour(hexv) or self.role(hexv))
        par = c.getparent()
        par.replace(c, new)
        return new


# ------------------------------------------------------------------ small XML helpers
def _xfrm(el):
    t = local(el)
    if t in ("sp", "cxnSp"):
        sp = el.find(pn("spPr"))
        return sp.find(a("xfrm")) if sp is not None else None
    if t == "grpSp":
        sp = el.find(pn("grpSpPr"))
        return sp.find(a("xfrm")) if sp is not None else None
    if t == "graphicFrame":
        return el.find(pn("xfrm"))
    return None


def _rect(el):
    x = _xfrm(el)
    if x is None:
        return None
    o, e = x.find(a("off")), x.find(a("ext"))
    if o is None or e is None:
        return None
    return int(o.get("x")), int(o.get("y")), int(e.get("cx")), int(e.get("cy"))


def _set_rect(el, x, y, w, h):
    xf = _xfrm(el)
    xf.find(a("off")).set("x", str(int(round(x))))
    xf.find(a("off")).set("y", str(int(round(y))))
    xf.find(a("ext")).set("cx", str(max(0, int(round(w)))))
    xf.find(a("ext")).set("cy", str(max(0, int(round(h)))))


def _cnv(el):
    for t in ("nvSpPr", "nvGrpSpPr", "nvCxnSpPr", "nvGraphicFramePr"):
        nv = el.find(pn(t))
        if nv is not None:
            return nv.find(pn("cNvPr"))
    return None


def _text_of(el) -> str:
    return "".join(t.text or "" for t in el.iter(a("t"))).strip()


def _spPr(el):
    return el.find(pn("spPr"))


def _fill_el(spPr):
    if spPr is None:
        return None
    for ch in spPr:
        if local(ch) in ("solidFill", "noFill", "gradFill", "pattFill", "blipFill", "grpFill"):
            return ch
    return None


def _insert_after_geom(spPr, el):
    pos = 0
    for i, ch in enumerate(spPr):
        if local(ch) in ("xfrm", "custGeom", "prstGeom"):
            pos = i + 1
    spPr.insert(pos, el)


def _grad_to_solid(g):
    gs = g.find(f"{a('gsLst')}/{a('gs')}")
    solid = etree.Element(a("solidFill"))
    if gs is not None and len(gs):
        solid.append(copy.deepcopy(gs[0]))
    else:
        etree.SubElement(solid, a("schemeClr"), val="bg2")
    return solid


def _patt_to_solid(g):
    fg = g.find(a("fgClr"))
    solid = etree.Element(a("solidFill"))
    if fg is not None and len(fg):
        solid.append(copy.deepcopy(fg[0]))
    else:
        etree.SubElement(solid, a("schemeClr"), val="bg2")
    return solid


def _depth_check(el):
    for g in el.iter(pn("grpSp")):
        if g.find(f".//{pn('grpSp')}") is not None:
            raise Unusable("a group is nested inside a group")


# ------------------------------------------------------------------ restyle
def _is_table(el) -> bool:
    return local(el) == "graphicFrame" and el.find(f".//{a('tbl')}") is not None


def _first_color(node):
    """The first colour child of a fill-like node (solidFill, fillRef, fontRef ...)."""
    if node is None:
        return None
    for ch in node:
        if etree.QName(ch).namespace == A and ch.tag in COLOR_TAGS:
            return ch
    return None


def _resolve_style(el):
    """Replace p:style by explicit fill, line and text colour where the shape has none of its own."""
    st = el.find(pn("style"))
    if st is None:
        return
    spPr = _spPr(el)
    ref = lambda n: st.find(a(n))  # noqa: E731
    if spPr is not None and local(el) == "sp":
        fr = ref("fillRef")
        if _fill_el(spPr) is None:
            c = _first_color(fr)
            idx = int(fr.get("idx") or 0) if fr is not None else 0
            if idx > 0 and c is not None:
                f = etree.Element(a("solidFill"))
                f.append(copy.deepcopy(c))
            else:
                f = etree.Element(a("noFill"))
            _insert_after_geom(spPr, f)
    lr = ref("lnRef")
    if spPr is not None:
        ln = spPr.find(a("ln"))
        idx = int(lr.get("idx") or 0) if lr is not None else 0
        c = _first_color(lr)
        has_fill = ln is not None and any(local(x) in ("solidFill", "noFill", "gradFill", "pattFill") for x in ln)
        if not has_fill:
            if ln is None:
                ln = etree.Element(a("ln"))
                kids = [i for i, ch in enumerate(spPr) if local(ch) in ("xfrm", "custGeom", "prstGeom", "solidFill",
                                                                         "noFill", "gradFill", "pattFill", "blipFill")]
                spPr.insert(max(kids) + 1 if kids else 0, ln)
            if idx > 0 and c is not None:
                if ln.get("w") is None:
                    ln.set("w", str({1: 9525, 2: 15875}.get(idx, 19050)))
                f = etree.Element(a("solidFill"))
                f.append(copy.deepcopy(c))
                ln.insert(0, f)
            else:
                ln.insert(0, etree.Element(a("noFill")))
    fnt = ref("fontRef")
    fc = _first_color(fnt)
    if fc is not None:
        for tag in ("rPr", "endParaRPr"):
            for r in el.iter(a(tag)):
                if _first_fill_child(r) is None:
                    _rpr_color(r, copy.deepcopy(fc))
    el.remove(st)


def _first_fill_child(r):
    for ch in r:
        if local(ch) in ("solidFill", "noFill", "gradFill", "pattFill", "blipFill"):
            return ch
    return None


def _rpr_color(r, c):
    f = etree.Element(a("solidFill"))
    f.append(c)
    pos = 1 if (len(r) and local(r[0]) == "ln") else 0
    r.insert(pos, f)


def _prune(el, k: int) -> bool:
    """Drop what cannot be a native shape inside el; False when el itself should go. Raises Unusable on nesting."""
    t = local(el)
    if t == "pic":
        return False
    cnv = _cnv(el)
    if cnv is not None and cnv.get("hidden") in ("1", "true"):
        return False
    if t == "graphicFrame" and not _is_table(el):
        return False
    if t == "sp":
        sp = _spPr(el)
        if sp is not None and sp.find(a("blipFill")) is not None:
            return False
    if t == "grpSp":
        for ch in list(el):
            if local(ch) in ("sp", "grpSp", "cxnSp", "graphicFrame", "pic") and not _prune(ch, k):
                el.remove(ch)
            elif local(ch) == "graphicFrame":
                el.remove(ch)
        return any(local(ch) in ("sp", "grpSp", "cxnSp") for ch in el)
    return True


def _clean_generic(el):
    """Remove relationships, fonts, effects, 3-D and extensions from the whole subtree; gradients and patterns
    become solid fills of their first stop."""
    for g in list(el.iter(a("gradFill"))):
        g.getparent().replace(g, _grad_to_solid(g))
    for g in list(el.iter(a("pattFill"))):
        g.getparent().replace(g, _patt_to_solid(g))
    for node in list(el.iter()):
        if not isinstance(node.tag, str) or node.getparent() is None:
            continue
        if node.tag in BAD_TAGS and node is not el:
            par = node.getparent()
            if par is not None:
                par.remove(node)
            continue
        for k in list(node.attrib):
            if k.startswith(f"{{{RN}}}"):
                del node.attrib[k]
    for sh in el.iter(pn("cNvPr")):
        for k in ("descr", "title"):
            sh.attrib.pop(k, None)
    for t in ("bodyPr",):
        for bp in el.iter(a(t)):
            for ch in list(bp):
                if local(ch) in ("normAutofit", "spAutoFit", "noAutofit", "prstTxWarp", "scene3d", "sp3d"):
                    if local(ch) == "spAutoFit":
                        bp.set(GROW, "1")                  # the box grew with its text: it may grow when placed
                    bp.remove(ch)
    for t in ("txBody",):
        pass
    # Wingdings and Symbol bullets need their font; use a plain bullet instead
    for bu in el.iter(a("buChar")):
        ch = bu.get("char") or ""
        if ch and (ord(ch[0]) > 0xE000 or ord(ch[0]) < 0x20 or ch in "üqnl§Ø"):
            bu.set("char", "•")


def _inherit_ph_sizes(sh, prs) -> dict:
    """Sizes (and bold) a placeholder inherits through layout and master, by paragraph level: {lvl: (sz, b)}."""
    out: dict = {}
    node = sh
    for _ in range(3):
        node = getattr(node, "_base_placeholder", None)
        if node is None:
            break
        ls = node._element.find(f"{pn('txBody')}/{a('lstStyle')}")
        if ls is None:
            continue
        for lvl in range(1, 10):
            d = ls.find(f"{a(f'lvl{lvl}pPr')}/{a('defRPr')}")
            if d is not None and (lvl - 1) not in out and d.get("sz"):
                out[lvl - 1] = (d.get("sz"), d.get("b"))
    try:
        ph = sh._element.find(f".//{pn('ph')}")
        typ = ph.get("type") if ph is not None else None
        style = "titleStyle" if typ in ("title", "ctrTitle") else ("otherStyle" if typ in ("subTitle",) else "bodyStyle")
        if typ is None or typ == "body" or typ == "obj":
            style = "bodyStyle"
        tx = prs.slide_masters[0]._element.find(pn("txStyles"))
        st = tx.find(pn(style)) if tx is not None else None
        if st is not None:
            for lvl in range(1, 10):
                d = st.find(f"{a(f'lvl{lvl}pPr')}/{a('defRPr')}")
                if d is not None and (lvl - 1) not in out and d.get("sz"):
                    out[lvl - 1] = (d.get("sz"), d.get("b"))
    except Exception as _swx:  # noqa: BLE001
        swallowed(_swx, "forge.component._inherit_ph_sizes")
    return out


def _bake_placeholders(slide, prs) -> list:
    """(k, element) of every top-level shape, with placeholder geometry and sizes written into the element itself.
    Slide number, date and footer placeholders are left out (the deck draws its own footer)."""
    pairs = []
    for k, sh in enumerate(slide.shapes):
        el = sh._element
        ph = el.find(f".//{pn('nvPr')}/{pn('ph')}") if local(el) == "sp" else None
        if ph is not None:
            if ph.get("type") in SKIP_PH:
                continue
            try:
                l, t, w, h = sh.left, sh.top, sh.width, sh.height
            except Exception:  # noqa: BLE001
                continue
            if None in (l, t, w, h):
                continue
            el = copy.deepcopy(el)
            sp = el.find(pn("spPr"))
            if sp is None:
                continue
            xf = sp.find(a("xfrm"))
            if xf is None:
                xf = etree.Element(a("xfrm"))
                sp.insert(0, xf)
                etree.SubElement(xf, a("off"))
                etree.SubElement(xf, a("ext"))
            xf.find(a("off")).set("x", str(int(l)))
            xf.find(a("off")).set("y", str(int(t)))
            xf.find(a("ext")).set("cx", str(int(w)))
            xf.find(a("ext")).set("cy", str(int(h)))
            inh = _inherit_ph_sizes(sh, prs)
            tb = el.find(pn("txBody"))
            if tb is not None and inh:
                ls = tb.find(a("lstStyle"))
                if ls is None:
                    ls = etree.Element(a("lstStyle"))
                    tb.insert(1, ls)
                for lvl, (sz, b) in inh.items():
                    pp = ls.find(a(f"lvl{lvl + 1}pPr"))
                    if pp is None:
                        pp = etree.SubElement(ls, a(f"lvl{lvl + 1}pPr"))
                    d = pp.find(a("defRPr"))
                    if d is None:
                        d = etree.SubElement(pp, a("defRPr"))
                    d.set("sz", d.get("sz") or sz)
                    if b and d.get("b") is None:
                        d.set("b", b)
            nv = el.find(f"{pn('nvSpPr')}/{pn('nvPr')}")
            nv.remove(nv.find(pn("ph")))
        pairs.append((k, el))
    return pairs


def _base_size(el, lvl: int) -> float:
    """The size a paragraph of this shape shows when its run sets none: the shape's own list style, else 18 pt."""
    ls = el.find(f"{pn('txBody')}/{a('lstStyle')}")
    if ls is not None:
        d = ls.find(f"{a(f'lvl{min(lvl, 8) + 1}pPr')}/{a('defRPr')}")
        if d is not None and d.get("sz"):
            return int(d.get("sz")) / 100
    return 18.0


def _bake_sizes(el):
    """Give every run, paragraph end and list-style level an explicit size (nothing inherited is left to scale)."""
    for txb in el.iter(pn("txBody"), a("txBody")):
        for p_ in txb.findall(a("p")):
            ppr = p_.find(a("pPr"))
            lvl = int(ppr.get("lvl") or 0) if ppr is not None else 0
            base = _base_size(txb.getparent(), lvl) if txb.getparent() is not None else 18.0
            bold = None
            ls = txb.find(a("lstStyle"))
            if ls is not None:
                d = ls.find(f"{a(f'lvl{min(lvl, 8) + 1}pPr')}/{a('defRPr')}")
                if d is not None:
                    bold = d.get("b")
            for r in list(p_.findall(a("r"))) + list(p_.findall(a("fld"))):
                rpr = r.find(a("rPr"))
                if rpr is None:
                    rpr = etree.Element(a("rPr"), lang="en-US")
                    r.insert(0, rpr)
                if rpr.get("sz") is None:
                    rpr.set("sz", str(int(round(base * 100))))
                if bold and rpr.get("b") is None:
                    rpr.set("b", bold)
            end = p_.find(a("endParaRPr"))
            if end is not None and end.get("sz") is None:
                end.set("sz", str(int(round(base * 100))))


def _default_colors(el):
    """Runs with no colour of their own take the list style's colour, else the text colour (tx1)."""
    for txb in el.iter(pn("txBody"), a("txBody")):
        ls = txb.find(a("lstStyle"))
        for p_ in txb.findall(a("p")):
            ppr = p_.find(a("pPr"))
            lvl = int(ppr.get("lvl") or 0) if ppr is not None else 0
            col = None
            if ls is not None:
                d = ls.find(f"{a(f'lvl{min(lvl, 8) + 1}pPr')}/{a('defRPr')}")
                if d is not None:
                    f = d.find(a("solidFill"))
                    col = _first_color(f)
            for r in p_.findall(a("r")) + p_.findall(a("fld")):
                rpr = r.find(a("rPr"))
                if rpr is not None and _first_fill_child(rpr) is None:
                    c = copy.deepcopy(col) if col is not None else etree.Element(a("schemeClr"), val="tx1")
                    _rpr_color(rpr, c)


def _map_colors(el, mapper: Mapper):
    for c in list(el.iter(*COLOR_TAGS)):
        if c.getparent() is None:
            continue
        par = c.getparent()
        if local(par) in ("fillRef", "lnRef", "fontRef", "effectRef"):
            par.remove(c)
            continue
        mapper.convert(c)
    for h in list(el.iter(a("highlight"))):             # a highlighter colour has no role in the theme
        h.getparent().remove(h)


def _table_style(el, mapper):
    """The table style is not carried: header and banded rows get explicit theme fills and a rule under each row."""
    tbl = el.find(f".//{a('tbl')}")
    tp = tbl.find(a("tblPr"))
    first = tp is not None and tp.get("firstRow") in ("1", "true")
    band = tp is not None and tp.get("bandRow") in ("1", "true")
    if tp is not None:
        for ch in list(tp):
            if local(ch) == "tableStyleId":
                tp.remove(ch)
    for ri, tr in enumerate(tbl.findall(a("tr"))):
        for tc in tr.findall(a("tc")):
            pr = tc.find(a("tcPr"))
            if pr is None:
                pr = etree.SubElement(tc, a("tcPr"))
            has = any(local(ch) in ("solidFill", "noFill") for ch in pr)
            head = first and ri == 0
            if not has:
                role = "tx2" if head else ("bg2" if band and ri % 2 == 1 else None)
                if role:
                    f = etree.Element(a("solidFill"))
                    etree.SubElement(f, a("schemeClr"), val=role)
                    pr.append(f)
            if pr.find(a("lnB")) is None:
                ln = etree.Element(a("lnB"), w="6350")
                f = etree.SubElement(ln, a("solidFill"))
                etree.SubElement(f, a("schemeClr"), val="accent5")
                pos = sum(1 for ch in pr if local(ch) in ("lnL", "lnR", "lnT"))
                pr.insert(pos, ln)
            if head:
                for r in tc.iter(a("rPr")):
                    fl = _first_fill_child(r)
                    if fl is None or (_first_color(fl) is not None and _first_color(fl).get("val") == "tx1"):
                        if fl is not None:
                            r.remove(fl)
                        c = etree.Element(a("schemeClr"), val="bg1")
                        _rpr_color(r, c)


def _drop_diagonals(el) -> bool:
    """An unconnected diagonal line is decoration (P9): False when el should be removed."""
    if local(el) != "cxnSp":
        return True
    r = _rect(el)
    nv = el.find(f"{pn('nvCxnSpPr')}/{pn('cNvCxnSpPr')}")
    glued = nv is not None and (nv.find(a("stCxn")) is not None or nv.find(a("endCxn")) is not None)
    if r and not glued and r[2] > 0.02 * EMU and r[3] > 0.02 * EMU and min(r[2], r[3]) > 0.02 * max(r[2], r[3]):
        return False
    return True


def _finalize_names(el, k, ids: list):
    kinds = {"sp": "Shape", "grpSp": "Group", "cxnSp": "Line", "graphicFrame": "Table"}
    n = 0
    for node in el.iter():
        if not isinstance(node.tag, str):
            continue
        if node.tag == pn("cNvPr"):
            parent_el = node.getparent().getparent()
            kind = kinds.get(local(parent_el), "Shape")
            if local(parent_el) == "sp" and _text_of(parent_el):
                kind = "Text"
            node.set("name", f"ov_Lib{k}_{kind}" if parent_el is el else f"ov_Lib{k}_{n}_{kind}")
            node.set("_old", node.get("id") or "")
            ids.append(node)
            n += 1


def _scan(el):
    """Anything a theme-only, picture-free slide forbids that is still in the shape: the item is unusable."""
    for node in el.iter():
        if not isinstance(node.tag, str):
            continue
        t = node.tag
        if t in BAD_TAGS and t != f"{{{PN}}}style" or t in COLOR_TAGS and local(node) != "schemeClr":
            raise Unusable(f"{local(node)} left in the shape")
        if t in COLOR_TAGS and node.get("val") not in SLOTS and node.get("val") not in ("tx1", "bg1", "bg2", "tx2"):
            raise Unusable("a colour outside the theme")
        for k in node.attrib:
            if k.startswith(f"{{{RN}}}"):
                raise Unusable("a relationship is left in the shape")


def lib_floor() -> float:
    """0.0.34: the smallest size a library layout's text may take: the deck's own floor less a point (what the
    check allows), so a layout scaled down to fit is not refused for 10 pt text. MH_LIBRARY_LIFT=0: the old 10 pt."""
    if os.environ.get("MH_LIBRARY_LIFT", "1") == "0":
        return float(MIN_PT)
    try:
        from .libcheck import scale
        return max(float(MIN_PT), scale()["floor"] - 1.0)
    except Exception:                                      # noqa: BLE001
        return float(MIN_PT)


def _clamp_sz(v: float) -> int:
    return int(round(max(lib_floor(), min(MAX_PT, v)) * 2)) * 50


def _scale_el(el, scale: float, top: bool = True):
    """Fonts (clamped 10-44 pt), insets, spacing, indents, line weights and table dimensions by `scale`."""
    for node in el.iter():
        if not isinstance(node.tag, str):
            continue
        t = local(node)
        if t in ("rPr", "endParaRPr", "defRPr") and node.get("sz"):
            node.set("sz", str(_clamp_sz(int(node.get("sz")) / 100 * scale)))
        elif t == "bodyPr":
            for k, d in (("lIns", 91440), ("rIns", 91440), ("tIns", 45720), ("bIns", 45720)):
                node.set(k, str(int(int(node.get(k) if node.get(k) is not None else d) * scale)))
        elif t == "pPr":
            for k in ("marL", "marR", "indent"):
                if node.get(k):
                    node.set(k, str(int(int(node.get(k)) * scale)))
        elif t in ("spcBef", "spcAft"):
            sp = node.find(a("spcPts"))
            if sp is not None:
                sp.set("val", str(int(int(sp.get("val")) * scale)))
        elif t == "lnSpc":
            if node.find(a("spcPts")) is not None:
                node.getparent().remove(node)
        elif t in ("ln", "lnL", "lnR", "lnT", "lnB") and node.get("w"):
            node.set("w", str(max(3175, min(MAX_LINE, int(int(node.get("w")) * scale)))))
        elif t == "tcPr":
            for k in ("marL", "marR", "marT", "marB"):
                if node.get(k):
                    node.set(k, str(int(int(node.get(k)) * scale)))
        elif t == "gridCol":
            node.set("w", str(int(int(node.get("w")) * scale)))
        elif t == "tr":
            node.set("h", str(int(int(node.get("h")) * scale)))


def restyle(elements, scale: float = 1.0, theme: dict | None = None, finish: bool = True, src_theme=None,
            clrmap=None):
    """Deep-copy top-level shapes (p:sp, p:grpSp, p:cxnSp and table graphicFrames only) as native, theme-only shapes.

    Pictures, charts, SmartArt, OLE and media are dropped; an item whose group nests deeper than one level raises
    Unusable. Every colour becomes a schemeClr by role (see the module doc); gradients become the first stop's solid
    fill; effects, shadows and 3-D go; p:style becomes explicit fill, line and text colour; typefaces go (theme
    fonts); every shape is named ov_Lib<k>_... (a declared overlay); sizes are multiplied by `scale` and clamped
    to 10-28 pt (finish=False leaves geometry, sizes and widths for the caller to scale).
    `elements` are elements or (k, element) pairs; the result has the same form. `theme` (slot -> hex) is the
    deck's palette, used to keep text readable on the fill behind it."""
    theme = theme or DEFAULT_THEME
    mapper = Mapper(src_theme, clrmap)
    pairs = [(i, e) if not isinstance(e, tuple) else e for i, e in enumerate(elements)]
    out = []
    for k, el0 in pairs:
        if local(el0) not in ("sp", "grpSp", "cxnSp", "graphicFrame"):
            continue
        el = copy.deepcopy(el0)
        if not _prune(el, k):
            continue
        _depth_check(el)
        _bake_sizes(el)
        for node in list(el.iter(pn("sp"), pn("cxnSp"))):
            _resolve_style(node)
        _clean_generic(el)
        for node in list(el.iter(pn("cxnSp"))):
            if node is not el and not _drop_diagonals(node):
                node.getparent().remove(node)
        if local(el) == "cxnSp" and not _drop_diagonals(el):
            continue
        if _is_table(el):
            _table_style(el, mapper)
        _default_colors(el)
        _map_colors(el, mapper)
        out.append((k, el))
    if finish:
        for k, el in out:
            _scale_el(el, scale)
        for k, el in out:
            _contrast([el], theme)
            _scan(el)
    plain = bool(elements) and not isinstance(elements[0], tuple)
    return [e for _, e in out] if plain else out


PALE_ROLES = ("bg2", "accent2", "accent5", "accent6")      # tints and greys: nearly invisible on white, or gray


def _visible_marks(elements) -> None:
    """0.0.34: a template's gray rims and pale dots, rules and connectors were mapped to the deck's panel tint or its
    greys, so they barely showed (and the check refused the layout as 'leftover gray / a tint too pale to see').
    A shape with no text of its own now draws in the deck's mid accent, unless it is a panel behind text, which stays
    the light panel tint. Text colours are untouched."""
    flat = []
    for el in elements:
        flat.extend(_flatten(el))
    texts = [(x, y, w, h) for el, x, y, w, h in flat if local(el) in ("sp", "graphicFrame") and _text_of(el)]

    def under_text(x, y, w, h):
        return any(min(x + w, tx + tw) - max(x, tx) > 0 and min(y + h, ty + th) - max(y, ty) > 0
                   for tx, ty, tw, th in texts)
    for el, x, y, w, h in flat:
        if local(el) not in ("sp", "cxnSp") or _text_of(el):
            continue
        sp = _spPr(el)
        if sp is None:
            continue
        f = _fill_el(sp)
        if f is not None and local(f) == "solidFill":
            c = _first_color(f)
            if c is not None and c.get("val") in PALE_ROLES:
                big_panel = min(w, h) > 0.4 * EMU and under_text(x, y, w, h)
                c.set("val", "bg2" if big_panel else "accent4")
        ln = sp.find(a("ln"))
        lf = ln.find(a("solidFill")) if ln is not None else None
        if lf is not None:
            c = _first_color(lf)
            if c is not None and c.get("val") in PALE_ROLES:
                c.set("val", "accent4")


# ------------------------------------------------------------------ contrast
def _slot_hex(role: str, theme: dict) -> str:
    return theme.get(SLOTS.get(role, "dk1"), "000000")


def _flatten(el, parent=None):
    """(element, x, y, w, h) in slide EMU, z-order, descending one group level."""
    r = _rect(el)
    if r is None:
        return
    yield el, *r
    if local(el) == "grpSp":
        xf = _xfrm(el)
        co, ce = xf.find(a("chOff")), xf.find(a("chExt"))
        if co is None or ce is None or not int(ce.get("cx")) or not int(ce.get("cy")):
            return
        sx, sy = r[2] / int(ce.get("cx")), r[3] / int(ce.get("cy"))
        for ch in el:
            if local(ch) in ("sp", "cxnSp", "grpSp", "graphicFrame"):
                cr = _rect(ch)
                if cr is None:
                    continue
                yield ch, r[0] + (cr[0] - int(co.get("x"))) * sx, r[1] + (cr[1] - int(co.get("y"))) * sy, \
                    cr[2] * sx, cr[3] * sy


def _own_fill_role(el):
    sp = _spPr(el)
    f = _fill_el(sp)
    if f is not None and local(f) == "solidFill":
        c = _first_color(f)
        return c.get("val") if c is not None else None
    return None


def _contrast(elements, theme, base_role="bg1"):
    """Text on a fill (or on the shape beneath it) that would be hard to read flips to bg1 or tx1."""
    flat = []
    for el in elements:
        flat.extend(_flatten(el))
    for i, (el, x, y, w, h) in enumerate(flat):
        if local(el) not in ("sp", "graphicFrame") or not _text_of(el):
            continue
        back = _own_fill_role(el) if local(el) == "sp" else None
        if back is None:
            cx, cy = x + w / 2, y + h / 2
            back = base_role
            for el2, x2, y2, w2, h2 in flat[:i]:
                if local(el2) == "sp" and x2 <= cx <= x2 + w2 and y2 <= cy <= y2 + h2:
                    r2 = _own_fill_role(el2)
                    if r2 is not None:
                        back = r2
        bh = _slot_hex(back, theme)
        for rpr in el.iter(a("rPr")):
            f = rpr.find(a("solidFill"))
            c = _first_color(f)
            if c is None:
                continue
            if _ratio(_slot_hex(c.get("val"), theme), bh) < 4.5:
                best = "bg1" if _ratio(theme.get("lt1", "FFFFFF"), bh) >= _ratio(theme.get("dk1", "000000"), bh) \
                    else "tx1"
                if _ratio(_slot_hex(best, theme), bh) > _ratio(_slot_hex(c.get("val"), theme), bh):
                    c.set("val", best)


# ------------------------------------------------------------------ text: slots, clearing, fitting
def _slot_map(slots) -> dict:
    """{index: {"text": ..., "prov": ...}} from {"k": text} or [{"k", "text"}]; bad entries are skipped (schema_errors
    names them)."""
    out: dict = {}
    if isinstance(slots, dict):
        it = [(k, v) for k, v in slots.items()]
    elif isinstance(slots, list):
        it = [(e.get("k"), e) for e in slots if isinstance(e, dict)]
    else:
        return out
    for k, v in it:
        try:
            k = int(str(k).strip().lstrip("k"))
        except (TypeError, ValueError):
            continue
        prov = None
        if isinstance(v, dict):
            prov = v.get("prov")
            v = v.get("text", v.get("rows"))
        if v is None:
            continue
        out[k] = {"text": v if isinstance(v, list) else str(v), "prov": prov}
    return out


def _no_space_after_last(el):
    """A template's space after its last paragraph only pushes the text down its shape: dropped."""
    for txb in el.iter(pn("txBody"), a("txBody")):
        paras = txb.findall(a("p"))
        if paras:
            ppr = paras[-1].find(a("pPr"))
            sa = ppr.find(a("spcAft")) if ppr is not None else None
            if sa is not None:
                ppr.remove(sa)


def _clear_text(el):
    for txb in el.iter(pn("txBody"), a("txBody")):
        paras = txb.findall(a("p"))
        for p_ in paras:
            for ch in list(p_):
                if local(ch) in ("r", "fld", "br"):
                    p_.remove(ch)
        for p_ in paras[1:]:
            txb.remove(p_)


def _template_rpr(txb):
    for p_ in txb.findall(a("p")):
        r = p_.find(a("r"))
        if r is not None and r.find(a("rPr")) is not None:
            return copy.deepcopy(r.find(a("rPr")))
    for p_ in txb.findall(a("p")):
        e = p_.find(a("endParaRPr"))
        if e is not None:
            n = copy.deepcopy(e)
            n.tag = a("rPr")
            return n
    return etree.Element(a("rPr"), lang="en-US", sz="1800")


def _write_slot(el, text: str):
    """Replace the shape's text with `text` (lines = paragraphs), keeping the first run's look and the paragraph
    properties of the matching template paragraph."""
    txb = el.find(pn("txBody"))
    if txb is None:
        return
    paras = txb.findall(a("p"))
    base = _template_rpr(txb)
    ppr_t = []
    for p_ in paras:
        pp = p_.find(a("pPr"))
        r = p_.find(a("r"))
        rp = r.find(a("rPr")) if r is not None else None
        ppr_t.append((copy.deepcopy(pp) if pp is not None else None, copy.deepcopy(rp) if rp is not None else base))
    raw = text.replace("\r", "").split("\n") or [""]
    leads = [ln.startswith("**") and ln.endswith("**") and len(ln) > 4 for ln in raw]
    lines = [re.sub(r"\*\*", "", ln) for ln in raw]
    for p_ in paras:
        txb.remove(p_)
    for i, line in enumerate(lines):
        pp, rp = ppr_t[min(i, len(ppr_t) - 1)] if ppr_t else (None, base)
        np_ = etree.SubElement(txb, a("p"))
        if pp is not None:
            np_.append(copy.deepcopy(pp))
        r = etree.SubElement(np_, a("r"))
        rp = copy.deepcopy(rp)
        if rp is not None:
            rp.attrib.pop("cap", None)                     # 0.0.33: our words are never set in capitals
            if any(leads):                                 # a lead in bold over its text in one shape
                rp.set("b", "1" if leads[i] else "0")
            r.append(rp)
        etree.SubElement(r, a("t")).text = line
    bp = txb.find(a("bodyPr"))
    if bp is not None:
        bp.set("wrap", "square")


def _write_table(el, value):
    rows = value
    if isinstance(value, str):
        rows = [[c.strip() for c in ln.split("|")] for ln in value.split("\n") if ln.strip()]
    tbl = el.find(f".//{a('tbl')}")
    for ri, tr in enumerate(tbl.findall(a("tr"))):
        for ci, tc in enumerate(tr.findall(a("tc"))):
            txb = tc.find(a("txBody"))
            if txb is None:
                continue
            txt = ""
            if ri < len(rows) and isinstance(rows[ri], (list, tuple)) and ci < len(rows[ri]):
                txt = str(rows[ri][ci])
            elif ri < len(rows) and isinstance(rows[ri], str) and ci == 0:
                txt = rows[ri]
            if txt:
                _write_cell(txb, txt)
            else:
                _clear_text(tc)


def _write_cell(txb, text):
    base = _template_rpr(txb)
    p0 = txb.find(a("p"))
    pp = p0.find(a("pPr")) if p0 is not None else None
    for p_ in txb.findall(a("p")):
        txb.remove(p_)
    np_ = etree.SubElement(txb, a("p"))
    if pp is not None:
        np_.append(copy.deepcopy(pp))
    r = etree.SubElement(np_, a("r"))
    r.append(base)
    etree.SubElement(r, a("t")).text = re.sub(r"\*\*", "", text)


def _visible(el) -> bool:
    """True when the shape draws something of its own (a fill or a line)."""
    sp = _spPr(el)
    if sp is None:
        return False
    f = _fill_el(sp)
    if f is not None and local(f) == "solidFill":
        return True
    ln = sp.find(a("ln"))
    if ln is not None and ln.find(a("solidFill")) is not None and (ln.get("w") is None or int(ln.get("w")) > 0):
        return True
    return False


def _has_text(el) -> bool:
    return bool(_text_of(el))


def _prune_empty(el, had_text=frozenset(), slide_area=0) -> bool:
    """After clearing: drop text-only shapes with no text, small filled shapes whose template text was cleared
    (a badge or header box left empty reads as a defect; large cards stay), and groups with nothing left; True keeps
    el."""
    t = local(el)
    if t == "grpSp":
        for ch in list(el):
            if local(ch) in ("sp", "cxnSp", "grpSp", "graphicFrame") and not _prune_empty(ch, had_text, slide_area):
                el.remove(ch)
        if not any(local(ch) in ("sp", "cxnSp", "grpSp", "graphicFrame") for ch in el):
            return False
        _fit_group(el)
        return True
    if t == "sp":
        if _has_text(el):
            return True
        if id(el) in had_text and slide_area:
            r = _rect(el)
            if r and r[2] * r[3] < 0.04 * slide_area:
                return False
        return _visible(el)
    return True


def _fit_group(grp):
    """Shrink a group's frame to its remaining children."""
    xf = _xfrm(grp)
    co, ce = xf.find(a("chOff")), xf.find(a("chExt"))
    if co is None or ce is None or not int(ce.get("cx")) or not int(ce.get("cy")):
        return
    kids = [_rect(c) for c in grp if local(c) in ("sp", "cxnSp", "grpSp", "graphicFrame") and _rect(c)]
    if not kids:
        return
    x0, y0 = min(k[0] for k in kids), min(k[1] for k in kids)
    x1, y1 = max(k[0] + k[2] for k in kids), max(k[1] + k[3] for k in kids)
    o, e = xf.find(a("off")), xf.find(a("ext"))
    sx, sy = int(e.get("cx")) / int(ce.get("cx")), int(e.get("cy")) / int(ce.get("cy"))
    nx = int(o.get("x")) + (x0 - int(co.get("x"))) * sx
    ny = int(o.get("y")) + (y0 - int(co.get("y"))) * sy
    o.set("x", str(int(nx)))
    o.set("y", str(int(ny)))
    e.set("cx", str(max(1, int((x1 - x0) * sx))))
    e.set("cy", str(max(1, int((y1 - y0) * sy))))
    co.set("x", str(x0))
    co.set("y", str(y0))
    ce.set("cx", str(max(1, x1 - x0)))
    ce.set("cy", str(max(1, y1 - y0)))


GEOM_FACTOR = {"ellipse": 0.74, "diamond": 0.5, "triangle": 0.5, "rtTriangle": 0.5, "hexagon": 0.8, "octagon": 0.85,
               "donut": 0.5, "chevron": 0.7, "homePlate": 0.85, "pentagon": 0.8, "parallelogram": 0.8,
               "trapezoid": 0.75, "flowChartTerminator": 0.9, "plus": 0.5, "star5": 0.5, "cloud": 0.6}


def _shape_blocks(el, mult=(1.0, 1.0)):
    """(blocks, (iw, ih)) of a text shape: paragraph texts with their sizes, and the room its text has (inches).
    `mult` maps a group child's own coordinates to the slide."""
    txb = el.find(pn("txBody"))
    r = _rect(el)
    if txb is None or r is None:
        return None, None
    r = (r[0], r[1], r[2] * mult[0], r[3] * mult[1])
    bp = txb.find(a("bodyPr"))
    if bp is not None and min(r[2], r[3]) < 0.7 * EMU:          # a small badge or label: tight insets
        for k_ in ("lIns", "rIns", "tIns", "bIns"):
            bp.set(k_, str(min(int(bp.get(k_) or 91440), 18288)))
    ins = [int(bp.get(k) if bp is not None and bp.get(k) is not None else d)
           for k, d in (("lIns", 91440), ("tIns", 45720), ("rIns", 91440), ("bIns", 45720))]
    w, h = r[2] / EMU, r[3] / EMU
    rot = int(_xfrm(el).get("rot") or 0)
    vert = bp is not None and (bp.get("vert") or "horz") not in ("horz",)
    if vert or (rot // 60000) % 180 in range(80, 100):
        w, h = h, w
    g = el.find(f"{pn('spPr')}/{a('prstGeom')}")
    f = GEOM_FACTOR.get(g.get("prst"), 1.0) if g is not None else 1.0
    iw, ih = w * f - (ins[0] + ins[2]) / EMU, h * f - (ins[1] + ins[3]) / EMU
    blocks = []
    for p_ in txb.findall(a("p")):
        runs = p_.findall(a("r"))
        text = "".join((r_.findtext(a("t")) or "") for r_ in runs)
        rp = runs[0].find(a("rPr")) if runs else None
        ppr = p_.find(a("pPr"))
        bullet = ppr is not None and (ppr.find(a("buChar")) is not None or ppr.find(a("buAutoNum")) is not None)
        sb = ppr.find(f"{a('spcBef')}/{a('spcPts')}") if ppr is not None else None
        blocks.append({"text": text, "size": (int(rp.get("sz")) / 100 if rp is not None and rp.get("sz") else 18),
                       "bold": bool(rp is not None and rp.get("b") in ("1", "true")), "bullet": bullet,
                       "space_before": int(sb.get("val")) / 100 if sb is not None else 0, "numbers": False})
    return blocks, (iw, ih)


def _apply_blocks(el, blocks, keep: list):
    txb = el.find(pn("txBody"))
    paras = txb.findall(a("p"))
    for i, p_ in enumerate(paras):
        if i not in keep:
            txb.remove(p_)
    live = [p_ for i, p_ in enumerate(paras) if i in keep]
    for p_, b in zip(live, blocks):
        runs = p_.findall(a("r"))
        old = int(runs[0].find(a("rPr")).get("sz")) / 100 if runs and runs[0].find(a("rPr")) is not None else b["size"]
        if runs:
            runs[0].find(a("t")).text = b["text"]
            for r_ in runs[1:]:
                p_.remove(r_)
        for r_ in runs[:1]:
            r_.find(a("rPr")).set("sz", str(int(round(b["size"] * 100))))
        end = p_.find(a("endParaRPr"))
        if end is not None and old != b["size"]:
            end.set("sz", str(int(round(b["size"] * 100))))


def _grow_shape(el, mult=(1.0, 1.0)):
    """A text box that grew with its text in the layout (spAutoFit) grows down to hold the text written into it."""
    bp = el.find(f"{pn('txBody')}/{a('bodyPr')}")
    if bp is None or bp.get(GROW) != "1" or _fill_el(_spPr(el)) is not None and local(_fill_el(_spPr(el))) == "solidFill":
        return
    blocks, room = _shape_blocks(el, mult)
    if not blocks or room is None:
        return
    sp = [int(x.get("val")) / 100000 for x in el.iter(a("spcPct")) if x.getparent() is not None
          and local(x.getparent()) == "lnSpc" and (x.get("val") or "").isdigit()]
    after = sum(int(x.get("val") or 0) for x in el.iter(a("spcPts")) if x.getparent() is not None
                and local(x.getparent()) == "spcAft") / 100 / 72
    need = R._need(blocks, room[0]) * max([1.0] + sp) + after   # line spacing and space after, as the checks measure
    if need > room[1]:                                      # a little, as the planner allows (library_pick._fits):
        r = _rect(el)                                       # a long text is cut by _fit_shape, never runs down
        grow = min(need - room[1] + 0.03, max(1.2 * room[1], 0.45 - room[1], 0.04))
        _set_rect(el, r[0], r[1], r[2], r[3] + grow * EMU / max(1e-6, mult[1]))


def _fit_shape(el, k, s, ctx, n, mult=(1.0, 1.0)):
    """Cut text that does not fit its shape at the floor size (10 pt); what was left out goes to the notes."""
    blocks, room = _shape_blocks(el, mult)
    if not blocks or not any(b["text"].strip() for b in blocks):
        return
    iw, ih = room
    if iw <= 0.05 or ih <= 0.05:
        return
    shrunk = False                                         # 0.0.33: a word wider than the shape is set smaller
    for b in blocks:                                       # (down to the floor) rather than broken mid-word
        while b["size"] > MIN_PT and any(1.08 * R._need_w(wd, b["size"], b["bold"]) > iw for wd in b["text"].split()):
            b["size"] = max(MIN_PT, b["size"] - 0.5)
            shrunk = True
    # 0.0.34: text lifted to the deck's floor (lib_floor) that no longer fits a small shape (a "Step 1" in a
    # chevron) goes back down, to the hard floor, before anything is cut
    def _label_wraps():                                    # a label of up to three words meant for one line
        if s.get("own") and len(blocks) == 1 and 2.6 * blocks[0]["size"] / 72 <= ih:
            return False                                   # the client's own page: two lines fit, at the size of its neighbours
        return any(len(b["text"].split()) <= 3 and R._need([b], iw) <= 1.6 * b["size"] / 72 and
                   1.3 * R._need_w(b["text"], b["size"], True) > iw and b["size"] > MIN_PT for b in blocks)
    while (R._need(blocks, 0.92 * iw) > ih + 0.04 and any(b["size"] > MIN_PT for b in blocks)) or _label_wraps():
        # 8% narrow: the renderer's stand-in fonts are wider (render._short_title measures titles the same way)
        for b in blocks:
            b["size"] = max(MIN_PT, b["size"] - 0.5)
        shrunk = True
    if R._need(blocks, iw) <= ih + 0.04:
        if shrunk:
            _apply_blocks(el, [dict(b) for b in blocks], list(range(len(blocks))))
        return
    for i, b in enumerate(blocks):
        b["_i"] = i
    bl, dropped = R._trim_to_fit(blocks, iw, ih, MIN_PT)
    if dropped:
        R._cut_note(s, dropped)
        ctx.miss(n, f"slot {k} of the library layout", max(3, sum(len(d.split()) for d in dropped)))
    keep = [b["_i"] for b in bl]
    cut_words = 0
    for b in bl:                                           # a single paragraph can still be too long: cut its tail
        b.pop("_i", None)
    while R._need(bl, iw) > ih + 0.04:
        j = max(range(len(bl)), key=lambda q: len(bl[q]["text"].split()))
        words = bl[j]["text"].split()
        if len(words) <= 1:
            break
        cut = max(1, len(words) // 10)
        cut_words += cut
        bl[j]["text"] = " ".join(words[:-cut])
    if cut_words:
        from .notes import qa
        qa(s, f"The text of slot {k} of the library layout was cut by about {cut_words} words to fit its shape.")
        ctx.miss(n, f"slot {k} of the library layout", cut_words)
    _apply_blocks(el, bl, keep)


def _fit_table(el, k, s, ctx, n):
    """Table cells: rows grow to hold their text (the frame follows); cell text is never cut."""
    tbl = el.find(f".//{a('tbl')}")
    cols = [int(g.get("w")) for g in tbl.find(a("tblGrid"))]
    total = 0
    for tr in tbl.findall(a("tr")):
        need = int(tr.get("h"))
        for ci, tc in enumerate(tr.findall(a("tc"))):
            txb = tc.find(a("txBody"))
            if txb is None or ci >= len(cols):
                continue
            pr = tc.find(a("tcPr"))
            mar = lambda key, d: int(pr.get(key) if pr is not None and pr.get(key) else d)  # noqa: E731
            w = (cols[ci] - mar("marL", 91440) - mar("marR", 91440)) / EMU
            blocks = []
            for p_ in txb.findall(a("p")):
                runs = p_.findall(a("r"))
                rp = runs[0].find(a("rPr")) if runs else None
                blocks.append({"text": "".join(r_.findtext(a("t")) or "" for r_ in runs),
                               "size": int(rp.get("sz")) / 100 if rp is not None and rp.get("sz") else 12,
                               "bold": bool(rp is not None and rp.get("b") in ("1", "true")), "numbers": False})
            if w > 0.1 and any(b["text"] for b in blocks):
                need = max(need, int((R._need(blocks, w) + (mar("marT", 45720) + mar("marB", 45720)) / EMU) * EMU))
        tr.set("h", str(need))
        total += need
    r = _rect(el)
    _set_rect(el, r[0], r[1], sum(cols), total)


# ------------------------------------------------------------------ analysis of an item (cached)
_ANALYSIS: dict = {}


def _dims(prs):
    return int(prs.slide_width), int(prs.slide_height)


UNGROUP_BASE = 1000                     # a shape lifted out of top-level group k gets the key UNGROUP_BASE * (k + 1) + j


def _ungroup(pairs: list) -> list:
    """Top-level groups that hold text or another group, as their shapes laid out on the slide: [(k, element)].

    A layout whose words sit inside groups (a cycle's segments with their labels, a pyramid's tiers) shows no text
    shape at the top level, so its slots could not be read or written, and a group inside a group could not be drawn.
    Each shape of such a group keeps its look and its place on the page (the group's offset and scale are applied to
    its position and size; type sizes and line widths are as PowerPoint shows them, which a group does not scale), and
    a shape filled "as the group" takes the group's fill. A group that is rotated or flipped, or holds only
    decoration, stays as it is. Shapes lifted out of top-level group k get the keys UNGROUP_BASE * (k + 1) + j, so
    the keys of the other shapes do not change. MH_LIBRARY_UNGROUP=0 turns this off."""
    if os.environ.get("MH_LIBRARY_UNGROUP", "1") == "0":
        return pairs
    out = []
    for k, el in pairs:
        if local(el) != "grpSp" or not _liftable(el):
            out.append((k, el))
            continue
        kids = list(_lift(el, None))
        if not kids:
            out.append((k, el))
            continue
        out += [(UNGROUP_BASE * (k + 1) + j, ch) for j, ch in enumerate(kids)]
    return out


def _liftable(g) -> bool:
    """A group worth lifting: it holds text or another group, and no group in it is rotated or flipped."""
    if g.find(f".//{pn('grpSp')}") is None and not any(_text_of(ch) for ch in g if local(ch) == "sp"):
        return False
    for node in [g] + list(g.iter(pn("grpSp"))):
        xf = _xfrm(node)
        if xf is None or xf.find(a("chOff")) is None or xf.find(a("chExt")) is None:
            return False
        if int(xf.get("rot") or 0) or xf.get("flipH") == "1" or xf.get("flipV") == "1":
            return False
        ce = xf.find(a("chExt"))
        if not int(ce.get("cx") or 0) or not int(ce.get("cy") or 0):
            return False
    return True


def _lift(g, fill):
    """The shapes of group g (and of the groups inside it) as copies placed in the coordinates g lives in."""
    xf = _xfrm(g)
    o, e, co, ce = xf.find(a("off")), xf.find(a("ext")), xf.find(a("chOff")), xf.find(a("chExt"))
    ox, oy, ex, ey = int(o.get("x")), int(o.get("y")), int(e.get("cx")), int(e.get("cy"))
    cx0, cy0, cw, chh = int(co.get("x")), int(co.get("y")), int(ce.get("cx")), int(ce.get("cy"))
    sx, sy = ex / cw, ey / chh
    gpr = g.find(pn("grpSpPr"))
    own = _fill_el(gpr)
    if own is not None and local(own) != "grpFill":
        fill = own
    for ch in g:
        t = local(ch)
        if t not in ("sp", "cxnSp", "grpSp", "graphicFrame"):
            continue
        c = copy.deepcopy(ch)
        r = _rect(c)
        if r is None:
            continue
        cx = ox + (r[0] - cx0) * sx
        cy = oy + (r[1] - cy0) * sy
        if t == "grpSp":                                   # its own children move with it: place it, then lift it
            cxf = _xfrm(c)
            cxf.find(a("off")).set("x", str(int(round(cx))))
            cxf.find(a("off")).set("y", str(int(round(cy))))
            cxf.find(a("ext")).set("cx", str(max(0, int(round(r[2] * sx)))))
            cxf.find(a("ext")).set("cy", str(max(0, int(round(r[3] * sy)))))
            yield from _lift(c, fill)
            continue
        _set_rect(c, cx, cy, r[2] * sx, r[3] * sy)
        sp = c.find(pn("spPr"))
        gf = _fill_el(sp) if sp is not None else None
        if gf is not None and local(gf) == "grpFill":     # "as the group": the group's own fill, or none
            idx = list(sp).index(gf)
            sp.remove(gf)
            sp.insert(idx, copy.deepcopy(fill) if fill is not None else etree.Element(a("noFill")))
        yield c


def _brand_ids(item_id) -> set:
    """Shape ids the library labels mark as brand (a logo, a vendor name, a watermark): never drawn."""
    try:
        from .assets import registry as RG
        f = getattr(RG, "brand_ids", None)
        return set(f(str(item_id)) or ()) if f else set()
    except Exception as _swx:                              # noqa: BLE001 - no labels: nothing to drop
        swallowed(_swx, "forge.component.brand")
        return set()


def _drop_brand(item_id, pairs: list) -> list:
    """The item's shapes without any the labels mark as brand, inside groups too; each kept shape keeps its k."""
    bids = {str(i) for i in _brand_ids(item_id)}
    if not bids:
        return pairs
    out = []
    for k, el in pairs:
        nv = el.find(".//" + pn("cNvPr"))
        if nv is not None and nv.get("id") in bids and local(el) != "grpSp":
            continue
        for sub in list(el.iter(pn("sp"), pn("pic"), pn("cxnSp"), pn("grpSp"), pn("graphicFrame"))):
            if sub is el:
                continue
            snv = sub.find(".//" + pn("cNvPr"))
            if snv is not None and snv.get("id") in bids and sub.getparent() is not None:
                sub.getparent().remove(sub)
        out.append((k, el))
    return out


ICON_SLOT = "mh-icon"


def _icon_slots(slide, item_id: str | None = None) -> int:
    """A template's small square pictures (an icon on each step) become empty icon slots at the same place and size,
    so the layout keeps them and each takes its own step's icon (_own_icons); a picture is never copied into a deck.
    Larger pictures are left, and a layout with them is not used (library_pick.structure). Returns how many."""
    if os.environ.get("MH_LIBRARY_ICON_SLOTS", "1") == "0":
        return 0
    labelled = set()
    try:                                                   # the labels name a layout's icons: up to 1.6 in
        from .assets import registry as RG
        lab = RG.label_of(item_id) if item_id else None
        labelled = {str(x.get("id")) for x in (lab or {}).get("shapes") or [] if x.get("role") == "icon"}
    except Exception as _swx:  # noqa: BLE001
        swallowed(_swx, "forge.component.icon_slots")
    n = 0
    for pic in list(slide.shapes._spTree.iter(pn("pic"))):
        xf = pic.find(f"{pn('spPr')}/{a('xfrm')}")
        ext = xf.find(a("ext")) if xf is not None else None
        if ext is None:
            continue
        nv = pic.find(f".//{pn('cNvPr')}")
        cx, cy = int(ext.get("cx") or 0), int(ext.get("cy") or 0)
        top = 1.6 if nv is not None and nv.get("id") in labelled else 0.95
        if not (0.12 * EMU <= cx <= top * EMU and 0.12 * EMU <= cy <= top * EMU and 0.5 <= cx / max(1, cy) <= 2.0):
            continue
        sp = etree.SubElement(etree.Element("x"), pn("sp"))
        nvsp = etree.SubElement(sp, pn("nvSpPr"))
        c = etree.SubElement(nvsp, pn("cNvPr"))
        c.set("id", nv.get("id") if nv is not None else "9999")
        c.set("name", ICON_SLOT)
        etree.SubElement(nvsp, pn("cNvSpPr"))
        etree.SubElement(nvsp, pn("nvPr"))
        spr = etree.SubElement(sp, pn("spPr"))
        spr.append(copy.deepcopy(xf))
        g = etree.SubElement(spr, a("prstGeom"))
        g.set("prst", "rect")
        etree.SubElement(g, a("avLst"))
        etree.SubElement(spr, a("noFill"))
        etree.SubElement(etree.SubElement(spr, a("ln")), a("noFill"))
        pic.getparent().replace(pic, sp)
        n += 1
    return n


def _is_icon_slot(el) -> bool:
    nv = el.find(f"{pn('nvSpPr')}/{pn('cNvPr')}") if local(el) == "sp" else None
    return nv is not None and nv.get("name") == ICON_SLOT


def _prepare(item_id, ctx_texts=None):
    """Load the item and restyle its shapes at scale 1: (prs, slide, [(k, element)], mapper pieces) or raise Unusable."""
    prs = load(item_id)
    if prs is None:
        raise Unusable("the item is not in the library")
    slide = prs.slides[0]
    _icon_slots(slide, item_id)
    pairs = _drop_brand(item_id, _ungroup(_bake_placeholders(slide, prs)))
    src, cmap = source_theme(prs)
    kept = restyle(pairs, 1.0, None, finish=False, src_theme=src, clrmap=cmap)
    if not kept:
        raise Unusable("nothing in the item can be drawn as shapes")
    return prs, slide, kept


def analyse(item_id) -> dict:
    """{"ok": bool, "reason": str, "slots": [k, ...]}: which top-level shapes of the item take text. Cached."""
    p = _path(item_id)
    if p is None:
        return {"ok": False, "reason": "the slide library is off or the item is not in it", "slots": []}
    key = (str(p), p.stat().st_mtime_ns, os.environ.get("MH_LIBRARY_UNGROUP", "1"))
    if key in _ANALYSIS:
        return _ANALYSIS[key]
    try:
        _, _, kept = _prepare(item_id)
        slots = [k for k, el in kept if (local(el) == "sp" and _has_text(el)) or _is_table(el)]
        res = {"ok": True, "reason": "", "slots": slots}
    except Unusable as e:
        res = {"ok": False, "reason": str(e), "slots": []}
    except Exception as e:  # noqa: BLE001 - a malformed item is an unusable item, never a crash
        res = {"ok": False, "reason": f"the item could not be read ({type(e).__name__})", "slots": []}
    if len(_ANALYSIS) > 64:
        _ANALYSIS.clear()
    _ANALYSIS[key] = res
    return res


# ------------------------------------------------------------------ place
def _inside(r, b) -> float:
    """The share of rectangle r that lies inside rectangle b."""
    ix = min(r[0] + r[2], b[0] + b[2]) - max(r[0], b[0])
    iy = min(r[1] + r[3], b[1] + b[3]) - max(r[1], b[1])
    return (ix * iy) / (r[2] * r[3]) if ix > 0 and iy > 0 and r[2] * r[3] else 0.0


def _merge_text(kept, W, H):
    """A text box laid over an empty filled shape moves into the shape (P17: one object to edit, not two). A card that
    holds several elements stays as drawn."""
    out = list(kept)
    for k, tb in kept:
        rt = _rect(tb)
        if local(tb) != "sp" or not _has_text(tb) or _own_fill_role(tb) is not None or rt is None:
            continue
        for k2, bx in kept:
            rb = _rect(bx)
            if bx is tb or local(bx) != "sp" or _has_text(bx) or _own_fill_role(bx) is None or rb is None \
                    or rb[2] * rb[3] > 0.6 * W * H or _inside(rt, rb) < 0.8:
                continue
            if any(o is not bx and o is not tb and local(o) != "cxnSp" and _rect(o) and _inside(_rect(o), rb) >= 0.8
                   for _, o in kept):
                continue
            new = copy.deepcopy(tb.find(pn("txBody")))
            bp = new.find(a("bodyPr"))
            tin = [int(bp.get(q) if bp.get(q) is not None else d) for q, d in
                   (("lIns", 91440), ("tIns", 45720), ("rIns", 91440), ("bIns", 45720))]
            bp.set("lIns", str(max(0, rt[0] - rb[0]) + tin[0]))
            bp.set("tIns", str(max(0, rt[1] - rb[1]) + tin[1]))
            bp.set("rIns", str(max(0, rb[0] + rb[2] - rt[0] - rt[2]) + tin[2]))
            bp.set("bIns", str(max(0, rb[1] + rb[3] - rt[1] - rt[3]) + tin[3]))
            old = bx.find(pn("txBody"))
            if old is not None:
                bx.replace(old, new)
            else:
                bx.find(pn("spPr")).addnext(new)
            out.remove((k, tb))
            break
    return out


def _full_bleed(r, W, H):
    return r[2] * r[3] >= 0.85 * W * H


def _chrome(el, W, H, theme=None) -> bool:
    """Text-free full-slide backgrounds in light tones, and thin bands along the slide's top and bottom edge."""
    if _has_text(el) or local(el) not in ("sp", "grpSp"):
        return False
    r = _rect(el)
    if r is None:
        return False
    if _full_bleed(r, W, H):
        return _own_fill_role(el) in (None, "bg1", "bg2")
    thin = r[2] >= 0.85 * W and r[3] <= 0.2 * H
    return thin and (r[1] + r[3] / 2 < 0.15 * H or r[1] + r[3] / 2 > 0.85 * H)


def _place(sl, item_id, box, slots, s, ctx, n) -> tuple[bool, str]:
    try:
        prs, slide, kept = _prepare(item_id)
    except Unusable as e:
        return False, str(e)
    except Exception as e:  # noqa: BLE001
        return False, f"the item could not be read ({type(e).__name__})"
    W, H = _dims(prs)
    reg = s.get("region") if isinstance(s, dict) else None
    if reg and len(reg) == 4:                              # one diagram of a slide that holds several (the same wheel
        rx, ry, rw, rh = (float(v) for v in reg)           # at 2 to 8 segments): only its own shapes are drawn
        pad = 0.02 * max(rw, rh)

        def _in(el):
            r_ = _rect(el)
            return r_ is not None and rx - pad <= r_[0] + r_[2] / 2 <= rx + rw + pad and \
                ry - pad <= r_[1] + r_[3] / 2 <= ry + rh + pad
        kept = [(k, el) for k, el in kept if _in(el)]
        if not kept:
            return False, "nothing of the item lies inside the chosen diagram"
    ad = s.get("adapt") if isinstance(s.get("adapt"), dict) else None
    units_after = None
    if ad:                                              # part of a template, re-counted, re-spaced (assets/adapt.py)
        import sys as _sys
        from .assets import adapt as AD
        rects = {k: _rect(el) for k, el in kept if _rect(el) is not None}
        pl = AD.plan(rects, ad.get("units") or [], ad.get("kind") or "", ad.get("n"), ad.get("box_aspect"),
                     ad.get("keep"), bool(ad.get("fill")))
        if pl is None:
            return False, "the layout cannot be adapted to this slide"
        kept = AD.to_elements(kept, pl, _sys.modules[__name__])
        units_after = pl["units"]
        if not kept:
            return False, "nothing of the layout is left after it is adapted"
    nk = {str(k) for k in (s.get("nums") or [])}
    if nk and os.environ.get("MH_ICON_NUMBERS", "0") != "1" and _iconed(kept, len(nk)):
        slots = {k: v for k, v in _slot_map(slots).items() if str(k) not in nk}   # icons say which step: no numbers
        kept = [(k, el) for k, el in kept if not (str(k) in nk and local(el) == "sp" and (r_ := _rect(el))
                                                   and r_[2] <= 0.8 * EMU and r_[3] <= 0.8 * EMU)]   # a number badge goes
    smap = _slot_map(slots)
    theme = target_theme(sl)
    # 1. texts: slot text in, every other text cleared (group children included)
    had_text = {id(e) for _, el in kept for e in el.iter() if local(e) == "sp" and _has_text(e)}
    for k, el in kept:
        if _is_table(el):
            if k in smap:
                _write_table(el, smap[k]["text"])
                if smap[k].get("prov") or s.get("prov"):
                    pass
            else:
                _clear_text(el)
        elif local(el) == "sp" and k in smap and isinstance(smap[k]["text"], str) and _has_text(el):
            _write_slot(el, smap[k]["text"])
            ctx.track(n, smap[k]["text"], smap[k].get("prov") or s.get("prov"))
        else:
            _clear_text(el)
    kept = [(k, el) for k, el in kept if _prune_empty(el, had_text, W * H)]
    kept = [(k, el) for k, el in kept if not _chrome(el, W, H)]
    kept = _merge_text(kept, W, H)
    if not kept:
        return False, "no shape of the item is left after the empty ones are removed"
    rects = [_rect(el) for _, el in kept]
    rects = [r for r in rects if r]
    if not rects:
        return False, "the item's shapes have no geometry"
    x0, y0 = min(r[0] for r in rects), min(r[1] for r in rects)
    x1, y1 = max(r[0] + r[2] for r in rects), max(r[1] + r[3] for r in rects)
    bw, bh = max(1, x1 - x0) / EMU, max(1, y1 - y0) / EMU
    bx, by, bwid, bhgt = box
    scale = min(bwid / bw, bhgt / bh, MAX_SCALE)
    if scale < 0.3:
        return False, "the item is too large and detailed for the space"
    dx = bx * EMU + (bwid * EMU - (x1 - x0) * scale) / 2 - x0 * scale
    dy = by * EMU + (bhgt * EMU - (y1 - y0) * scale) / 2 - y0 * scale
    # 2. scale, then keep text readable and fitted
    placed = []
    for k, el in kept:
        r = _rect(el)
        if r is None:
            continue
        _scale_el(el, scale)
        _set_rect(el, r[0] * scale + dx, r[1] * scale + dy, r[2] * scale, r[3] * scale)
        placed.append((k, el))
    if s.get("form") == "matrix" and not s.get("own"):
        from . import library_finish as LFN
        LFN.fill_box(placed, box)
    if s.get("even"):
        _even(placed, s.get("even"))
        if os.environ.get("MH_LIBRARY_EVEN_TWINS", "1") != "0":
            _even_twins(placed)
    if reg:
        _even_segments(placed, len(s.get("steps") or []) or len([v for v in (slots or {}).values()]) // 2)
        _ungray(placed)                                     # a wheel's tan rim; other layouts keep their gray (it loses)
    if not isinstance(s.get("highlight"), int):
        _one_colour(placed)
    from .client_frame import frame
    keep = bool(s.get("own") and frame())                   # the client's own page on their template keeps its tints
    if not keep:
        _line_only(placed)                                  # gray decoration becomes thin accent line work
    if not s.get("own"):                                    # (and its cards on any page)
        _open_panels(placed)                                # a sheet behind several parts goes, the parts' own fill stays
        from . import library_finish as LFN
        LFN.one_look(placed, s)                             # equals look equal, whatever the template marked
    if not keep and os.environ.get("MH_LIBRARY_VISIBLE_MARKS", "1") != "0":
        _visible_marks([el for _, el in placed])        # 0.0.34: gray and ghost marks take the deck's mid accent
    if not s.get("own") and not isinstance(s.get("highlight"), int):
        LFN.one_fill(placed, len(s.get("icon_items") or []))
    if isinstance(s.get("highlight"), int) and units_after:
        import sys as _sys
        from .assets import adapt as AD
        AD.highlight(placed, units_after, s["highlight"], _sys.modules[__name__])
    _contrast([el for _, el in placed], theme)
    for k, el in placed:
        mult = (1.0, 1.0)
        if local(el) == "grpSp":
            xf = _xfrm(el)
            ce = xf.find(a("chExt"))
            mult = (int(xf.find(a("ext")).get("cx")) / max(1, int(ce.get("cx"))),
                    int(xf.find(a("ext")).get("cy")) / max(1, int(ce.get("cy"))))
        for node in el.iter(pn("sp")) if local(el) == "grpSp" else [el]:
            if local(node) == "sp" and _has_text(node):
                _no_space_after_last(node)                 # 0.0.34: it pushed a "1" in a chevron past its box
                _grow_shape(node, mult)
                _fit_shape(node, k, s, ctx, n, mult)
            elif _is_table(node):
                _fit_table(node, k, s, ctx, n)
    _same_size(placed, s.get("even"))
    if units_after:
        _same_size(placed, _twins(placed, units_after))
    if not s.get("own"):
        LFN.grow(placed, s)
    _fill_cards(placed, s.get("form") == "matrix")
    for k, el in placed:                                    # the preparation mark never reaches the deck
        for bp in el.iter(a("bodyPr")):
            bp.attrib.pop(GROW, None)
    try:
        for k, el in placed:
            _scan(el)
    except Unusable as e:
        return False, str(e)
    # 3. names, ids, glue
    tree = sl.shapes._spTree
    nid = sl.shapes._next_shape_id
    remap, cnvs = {}, []
    for k, el in placed:
        _finalize_names(el, k, cnvs)
    for c in cnvs:
        remap[c.get("_old")] = str(nid)
        c.set("id", str(nid))
        del c.attrib["_old"]
        nid += 1
    for k, el in placed:
        for tag in ("stCxn", "endCxn"):
            for g in list(el.iter(a(tag))):
                if g.get("id") in remap:
                    g.set("id", remap[g.get("id")])
                else:
                    g.getparent().remove(g)
        tree.insert_element_before(el, "p:extLst")
    _own_icons(sl, placed, s)
    _unit_icons(sl, placed, s)
    if reg:                                                 # on the slide now: one group, words drawn last
        _text_to_front(placed)
    return True, ""


def _iconed(kept, n: int) -> bool:
    """The layout draws an icon on each of its n steps (small wordless glyphs or pictures)."""
    k = 0
    for _, el in kept:
        r = _rect(el)
        if r is None or _has_text(el) or not (0.15 * EMU <= r[2] <= 0.8 * EMU and 0.15 * EMU <= r[3] <= 0.8 * EMU):
            continue
        if local(el) in ("grpSp", "pic") or el.find(f"{pn('spPr')}/{a('custGeom')}") is not None or _is_icon_slot(el):
            k += 1
    return k >= n >= 2


def _own_icons(sl, placed, s):
    """A template draws the same sample icon on every step (a dart on each of three next steps): each becomes the
    icon of its own step, at the same place and size, when every step has one (else the samples stay). 0.0.33."""
    items = s.get("icon_items") if isinstance(s, dict) else None
    if not items or os.environ.get("MH_LIBRARY_OWN_ICONS", "1") == "0":
        return
    icons = [el for _, el in placed if local(el) in ("grpSp", "sp") and not _has_text(el)
             and (r := _rect(el)) and r[2] <= 0.8 * EMU and r[3] <= 0.8 * EMU and r[2] >= 0.2 * EMU
             and (local(el) == "grpSp" or el.find(f"{pn('spPr')}/{a('custGeom')}") is not None or _is_icon_slot(el))]
    if len(icons) != len(items):
        return
    from . import render as R
    keys = R.icons_for_items([tuple(x) for x in items])
    if not keys:
        return
    from pptx.enum.dml import MSO_THEME_COLOR as TC
    icons.sort(key=lambda el: (round(_rect(el)[1] / (0.3 * EMU)), _rect(el)[0]))   # reading order, as the steps
    for key, el, it in zip(keys, icons, items):
        x, y, w, h = (v / EMU for v in _rect(el))
        d = min(w, h)
        shp = R.draw_icon(sl, key, x + (w - d) / 2, y + (h - d) / 2, d, TC.ACCENT_1, meaning=str(it[1] or ""))
        if shp is not None and el.getparent() is not None:
            el.getparent().remove(el)


def _unit_icons(sl, placed, s) -> int:
    """A layout with no icons of its own: each part's heading gets its icon, hung at the heading's left with the text
    indented past it (the user, 14 Dec: "all of these slides need more visuals, icons"). Only when every part has a
    clear icon, the parts are 2 to the slide's icon limit (P9: 4) and nothing on the slide is an icon yet.
    MH_LIBRARY_UNIT_ICONS=0 turns it off. Returns how many icons were drawn."""
    items = s.get("icon_items") if isinstance(s, dict) else None
    if not items or os.environ.get("MH_LIBRARY_UNIT_ICONS", "1") == "0":
        return 0
    if not 2 <= len(items) <= UNIT_ICONS_MAX or s.get("form") == "matrix" and not all(it[0] for it in items):
        return 0                                           # a quadrant's name (Weaknesses, Low effort) has no picture: a
                                                           # banknote and a wifi sign stood there. Only the writer's own
    tree = sl.shapes._spTree
    if any(str(c.get("descr") or "").startswith("icon:") or str(c.get("name") or "").startswith("ov_Icon")
           for c in tree.iter(pn("cNvPr"))):
        return 0

    def norm(t):
        return re.sub(r"\W+", " ", str(t or "")).strip().lower()
    nodes = []
    for _, el in placed:
        for node in el.iter(pn("sp")) if local(el) == "grpSp" else [el]:
            if local(node) == "sp" and _has_text(node) and el.getparent() is not None:
                p0 = node.find(f"{pn('txBody')}/{a('p')}")
                nodes.append((node, norm("".join(t.text or "" for t in p0.iter(a("t")))) if p0 is not None else ""))
    if all(re.fullmatch(r"(?i)\s*(?:fy\s?)?(?:q[1-4]|h[12]|(?:19|20)?\d{2})(?:\s*(?:fy\s?)?(?:19|20)?\d{2})?[aefpb]?\s*",
                        str(it[1] or "")) for it in items):
        return 0                    # 0.0.40: periods (Q2, Q3) have no icon that means anything: a banknote by "Q2"
    heads = []
    for it in items:
        h = norm(it[1])
        m = next((nd for nd, t in nodes if h and t and (t == h or t.startswith(h) or h.startswith(t))
                  and all(nd is not x for x in heads)), None)
        if m is None:
            return 0
        heads.append(m)
    from . import render as R
    keys = R.icons_for_items([tuple(x) for x in items])
    if not keys or len(set(keys)) != len(keys):
        return 0
    from pptx.enum.dml import MSO_THEME_COLOR as TC
    nums = [nd for nd, t in nodes if re.fullmatch(r"0?\d{1,2}[.)]?", t.replace(" ", ""))
            and _full_text(nd).strip().rstrip(".)").lstrip("0").isdigit() and _rect(nd) is not None]
    if len(nums) == len(items):                            # the icons say which part, so the layout's own numbers go
        return _icons_for_numbers(sl, R, TC, keys, heads, items, nums)   # (the user: no numbers with icons), each
    d, gap = 0.42, 0.12                                    # icon in its number's place: the layout's spacing holds
    rects = [_rect(nd) for nd in heads]
    if any(r is None or r[2] < 1.2 * EMU for r in rects):
        return 0                                           # a narrow box has no room beside its words: no part gets
    if any((p0 := nd.find(f"{pn('txBody')}/{a('p')}")) is not None and (p0.find(a("pPr")) is not None)
           and p0.find(a("pPr")).get("algn") == "ctr" for nd in heads):
        return 0                    # 0.0.40 spacing: an icon hung at the left edge of a centred label floats away
        # from its words (the icon sat 1 in left of "Q2" under a waffle)
    rules = [q for _, el in placed if not _has_text(el) and (q := _rect(el)) and q[3] < 0.05 * EMU]
    if any(q[0] < r[0] + d * EMU and q[0] + q[2] > r[0] and r[1] < q[1] < r[1] + (d + 0.05) * EMU for q in rules for r in rects):
        return 0                                           # a leader line under the names would run through the icons
    n = 0                                                  # an icon, never some parts with and some without
    for key, node, it, r in zip(keys, heads, items, rects):
        x, y = r[0] / EMU, r[1] / EMU
        bp = node.find(f"{pn('txBody')}/{a('bodyPr')}")
        lins = int(bp.get("lIns") or 91440) / EMU if bp is not None else 0.1
        tins = int(bp.get("tIns") or 45720) / EMU if bp is not None else 0.05
        shp = R.draw_icon(sl, key, x + lins, y + tins, d, TC.ACCENT_1,
                          meaning=str(it[1] or ""))
        if shp is None:
            continue
        if bp is not None:
            bp.set("lIns", str(int((lins + d + gap) * EMU)))
            bp.set("anchor", "t")                          # the icon hangs at the top, so the words start there
        n += 1
    return n


def _icons_for_numbers(sl, R, TC, keys, heads, items, nums) -> int:
    """Each part's icon drawn where its number was (the number nearest its heading), centred in the number's box and
    the number removed, so the layout keeps its spacing and no part loses its mark. A box too small for an icon (under
    0.25 in): no icons at all, the numbers stay."""
    def centre(nd):
        r = _rect(nd)
        return (r[0] + r[2] / 2, r[1] + r[3] / 2)
    left, pairs = list(nums), []
    for h in heads:
        hc = centre(h) if _rect(h) is not None else (0, 0)
        nd = min(left, key=lambda q: (centre(q)[0] - hc[0]) ** 2 + (centre(q)[1] - hc[1]) ** 2)
        left.remove(nd)
        pairs.append(nd)
    rects = [_rect(nd) for nd in pairs]
    if any(min(r[2], r[3]) < 0.25 * EMU for r in rects):
        return 0
    n = 0
    for key, it, nd, r in zip(keys, items, pairs, rects):
        d = min(0.5, 0.6 * min(r[2], r[3]) / EMU)
        x, y = (r[0] + r[2] / 2) / EMU - d / 2, (r[1] + r[3] / 2) / EMU - d / 2
        sp = _spPr(nd)
        fill = sp.find(a("solidFill")) if sp is not None else None
        if R.draw_icon(sl, key, x, y, d, TC.BACKGROUND_1 if fill is not None else TC.ACCENT_1,
                       meaning=str(it[1] or "")) is not None:
            n += 1
            if fill is not None:                           # a chevron or disc holding the number: the shape stays,
                for r_ in list(nd.iter(a("r"))):           # only its number goes, and the icon is drawn on it in
                    r_.getparent().remove(r_)              # the background colour
            elif nd.getparent() is not None:
                nd.getparent().remove(nd)
    return n


def _full_text(node) -> str:
    return "".join(t.text or "" for t in node.iter(a("t")))


UNIT_ICONS_MAX = 6                                          # rules.yaml pptx.icons.max_per_slide (P9)


def _same_size(placed, groups):
    """The members of one series (a wheel's labels, a row of step names) are set in one type size, the smallest any
    of them needed to fit: a word that had to shrink left one label smaller than its neighbours (0.0.33)."""
    by_k = dict(placed)
    for g in groups if isinstance(groups, list) else []:
        runs = []
        for k in g:
            el = by_k.get(int(k)) if str(k).lstrip("-").isdigit() else None
            if el is not None:
                runs += [r_ for r_ in el.iter(a("rPr")) if r_.get("sz")] + [r_ for r_ in el.iter(a("endParaRPr"))
                                                                              if r_.get("sz")]
        sizes = [int(r_.get("sz")) for r_ in runs]
        if len(set(sizes)) > 1:
            m = min(sizes)
            for r_ in runs:
                r_.set("sz", str(m))


def _twins(placed, units) -> list:
    """The text shapes of one size in different units of a re-counted layout: the names in its chevrons, the words under them."""
    unit = {int(k): i for i, u in enumerate(units) for k in u if str(k).lstrip("-").isdigit()}
    by: dict[tuple, list] = {}
    for k, el in placed:
        r = _rect(el)
        if k in unit and r and local(el) == "sp" and _has_text(el):
            by.setdefault((round(r[2] / EMU, 1), round(r[3] / EMU, 1)), []).append(k)
    return [g for g in by.values() if len({unit[k] for k in g}) == len(g) > 1]


def _mid_gray(c) -> bool:
    """A colour element that comes out a neutral mid gray on a white page: a gray srgbClr or prstClr, or white or
    black darkened or lightened by lumMod/lumOff into the middle."""
    if c is None:
        return False
    t = local(c)
    if t == "srgbClr":
        from .libcheck import _gray
        return _gray(c.get("val") or "")
    if t == "prstClr":
        return "gray" in (c.get("val") or "").lower() or "grey" in (c.get("val") or "").lower()
    if t != "schemeClr":
        return False
    v = c.get("val")
    mod = {local(m): int(m.get("val") or 0) / 100000 for m in c}
    if v in ("bg1", "lt1"):
        lum = mod.get("lumMod", 1.0) + mod.get("lumOff", 0.0)
        return 0.2 < lum < 0.93
    if v in ("tx1", "dk1"):
        lum = mod.get("lumOff", 0.0) + (0.0 if "lumMod" in mod else 0.0)
        return 0.15 < lum < 0.93
    return False


def _line_only(placed):
    """A template's gray decoration becomes line work (the user, Dec 2026: "line only", white space over gray boxes):
    a gray filled shape with no words loses its fill and keeps a thin outline in the deck's accent; a gray line or
    outline takes the accent. Shapes that carry words keep their colours."""
    if os.environ.get("MH_LIBRARY_LINE_ONLY", "1") == "0":
        return
    for _, el in placed:
        for node in el.iter(pn("sp"), pn("cxnSp")) if local(el) == "grpSp" else [el]:
            if local(node) not in ("sp", "cxnSp") or _has_text(node) or _is_icon_slot(node):
                continue
            sp = _spPr(node)
            if sp is None:
                continue
            f = sp.find(a("solidFill"))
            ln = sp.find(a("ln"))
            lf = ln.find(a("solidFill")) if ln is not None else None
            if f is not None and _mid_gray(_first_color(f)):
                f.getparent().replace(f, etree.Element(a("noFill")))
                if ln is None:
                    ln = etree.SubElement(sp, a("ln"))
                if lf is None or _mid_gray(_first_color(lf)):
                    for ch in list(ln):
                        if local(ch) in ("noFill", "solidFill", "gradFill", "pattFill"):
                            ln.remove(ch)
                    ln.set("w", ln.get("w") or "9525")
                    sf = etree.Element(a("solidFill"))
                    etree.SubElement(sf, a("schemeClr"), val="accent1")
                    ln.insert(0, sf)
                continue
            if lf is not None and _mid_gray(_first_color(lf)):
                lf.getparent().replace(lf, _accent_fill())


def _open_panels(placed):
    """A template's pale panel behind several parts is dropped: words stand on the page, not on a tinted sheet (the user,
    13 Dec: white space over grey boxes). The parts themselves keep their fill, as the engine's own cards do: without it a
    wheel lost three of its four segments and a funnel its first two bands. MH_PANEL_BOXES=1 keeps every fill."""
    if os.environ.get("MH_PANEL_BOXES", "0") == "1":
        return
    rects = [(el, r) for _, el in placed for r in [_rect(el)] if r and _has_text(el)]
    for _, el in placed:
        for node in el.iter(pn("sp")) if local(el) == "grpSp" else [el]:
            if local(node) != "sp" or _is_icon_slot(node) or _has_text(node):
                continue
            r = _rect(node)
            if r is None or max(r[2], r[3]) < EMU or sum(
                    o is not node and r[0] <= q[0] + q[2] / 2 <= r[0] + r[2] and r[1] <= q[1] + q[3] / 2 <= r[1] + r[3]
                    for o, q in rects) < 3:                # a small mark, a segment, or the card of one part
                continue
            sp = _spPr(node)
            f = sp.find(a("solidFill")) if sp is not None else None
            c = _first_color(f) if f is not None else None
            if c is not None and local(c) == "schemeClr" and c.get("val") in ("bg2", "lt2"):
                f.getparent().replace(f, etree.Element(a("noFill")))


def _accent_fill():
    sf = etree.Element(a("solidFill"))
    etree.SubElement(sf, a("schemeClr"), val="accent1")
    return sf


def _ungray(placed):
    """A template's neutral decoration (a tan or gray rim, a frame ring: the deck's gray slots accent5 and accent6)
    takes a tint of the deck's accent: the checks reject leftover gray decoration, and the shapes library's muted tan
    mapped to gray (0.0.33). Text shapes and the deck's own panels (bg2) keep their colour."""
    for _, el in placed:
        for node in el.iter(pn("sp")) if local(el) == "grpSp" else [el]:
            if local(node) != "sp" or _has_text(node):
                continue
            sp = _spPr(node)
            f = _fill_el(sp) if sp is not None else None
            c = _first_color(f) if f is not None and local(f) == "solidFill" else None
            if c is not None and local(c) == "schemeClr" and c.get("val") in ("accent5", "accent6"):
                c.set("val", "accent1")
                for m in list(c):
                    c.remove(m)
                etree.SubElement(c, a("lumMod"), val="40000")
                etree.SubElement(c, a("lumOff"), val="60000")
            ln = sp.find(a("ln")) if sp is not None else None
            lc = _first_color(ln.find(a("solidFill"))) if ln is not None and ln.find(a("solidFill")) is not None \
                else None
            if lc is not None and local(lc) == "schemeClr" and lc.get("val") in ("accent5", "accent6"):
                lc.set("val", "accent1")


def _one_colour(placed):
    """A row of arrows that alternated between two colours lost its beat when the slide had fewer steps than the page: one
    lighter step was left, as if it were marked. The row takes the colour most of its arrows have; a row that still
    alternates keeps it."""
    row = []
    for _, el in placed:
        sp = _spPr(el) if local(el) == "sp" and _has_text(el) else None
        g = sp.find(a("prstGeom")) if sp is not None else None
        f = _fill_el(sp) if sp is not None else None
        if g is not None and g.get("prst") in ("chevron", "homePlate") and f is not None and _rect(el):
            row.append((_rect(el), etree.tostring(f), f))
    row.sort(key=lambda r: r[0][0])
    said = [c for _r, c, _f in row]
    if len(row) < 3 or len(set(said)) != 2 or any(abs(r[0][1] - row[0][0][1]) > 0.05 * EMU for r in row) or \
            all(p != q for p, q in zip(said, said[1:])):
        return
    most = max(set(said), key=said.count)
    for _r, c, f in row:
        if c != most and said.count(most) > len(said) / 2:
            f.getparent().replace(f, etree.fromstring(most))


def _text_to_front(placed):
    """A round diagram's shapes become one group, the shapes that carry words drawn last in it: a rim arc drawn after
    a wedge laid its box over the wedge's label, and the deck's reading-order pass (a sort of the slide's shapes by
    top edge) put the rim back over it. The sort leaves a group's own order alone. The parts do not overlap where
    they are filled, so the look does not change (0.0.33)."""
    els = [el for _, el in placed if el.getparent() is not None]
    if len(els) < 2 or len({id(el.getparent()) for el in els}) != 1:
        return
    par = els[0].getparent()
    rs = [r for r in (_rect(el) for el in els) if r]
    if not rs:
        return
    x0, y0 = min(r[0] for r in rs), min(r[1] for r in rs)
    x1, y1 = max(r[0] + r[2] for r in rs), max(r[1] + r[3] for r in rs)
    grp = etree.Element(pn("grpSp"))
    nv = etree.SubElement(grp, pn("nvGrpSpPr"))
    ids = [int(c.get("id")) for c in par.getroottree().iter(pn("cNvPr")) if (c.get("id") or "").isdigit()]
    etree.SubElement(nv, pn("cNvPr"), id=str(max(ids or [1]) + 1), name="ov_LibRing")
    etree.SubElement(nv, pn("cNvGrpSpPr"))
    etree.SubElement(nv, pn("nvPr"))
    gp = etree.SubElement(grp, pn("grpSpPr"))
    xf = etree.SubElement(gp, a("xfrm"))
    for tag, (u, v) in (("off", (x0, y0)), ("ext", (x1 - x0, y1 - y0)), ("chOff", (x0, y0)), ("chExt", (x1 - x0, y1 - y0))):
        etree.SubElement(xf, a(tag), **({"x": str(int(u)), "y": str(int(v))} if "Off" in tag or tag == "off"
                                         else {"cx": str(int(u)), "cy": str(int(v))}))
    par.insert(par.index(els[0]), grp)
    for el in sorted(els, key=lambda e: _has_text(e)):      # stable: plain shapes first, worded ones after
        par.remove(el)
        grp.append(el)


def _even_segments(placed, n: int):
    """The segments of an n-step diagram take one fill: when one fill covers n - 1 of them, the odd segment (a
    template's highlight nobody asked for: shapes library s022, one navy segment in a blue wheel) takes it. A diagram
    drawn in layers (a rim of n arcs over n wedges) keeps each complete layer as it is (0.0.33)."""
    if n < 3:
        return
    segs = []
    for _, el in placed:
        for node in el.iter(pn("sp")) if local(el) == "grpSp" else [el]:
            sp = _spPr(node) if local(node) == "sp" else None
            if sp is None or sp.find(a("custGeom")) is None:  # a segment may carry its label (merged into it)
                continue
            f = _fill_el(sp)
            c = _first_color(f) if f is not None and local(f) == "solidFill" else None
            if c is not None and local(c) == "schemeClr" and c.get("val") not in ("bg1", "bg2"):
                segs.append(c)
    roles = [c.get("val") for c in segs]
    major = [r_ for r_ in set(roles) if roles.count(r_) == n - 1]
    odd = [r_ for r_ in set(roles) if roles.count(r_) == 1]
    if len(major) == 1 and len(odd) == 1:
        for c in segs:
            if c.get("val") == odd[0]:
                c.set("val", major[0])
                for m in list(c):
                    c.remove(m)


def _even_twins(placed):
    """Wordless shapes of one size drawn as a series (the chevrons under a list's words, the rules between its rows)
    look equal: when all but one share a fill, the odd one (a template's highlighted step) takes it."""
    groups: dict = {}
    for _, el in placed:
        if local(el) not in ("sp", "cxnSp") or _has_text(el):
            continue
        r = _rect(el)
        if r is None or r[2] < 0.3 * EMU:
            continue
        groups.setdefault((round(r[2] / (0.05 * EMU)), round(r[3] / (0.05 * EMU))), []).append(el)
    for els in groups.values():
        if len(els) < 3:
            continue
        roles = [_scheme_fill_role(el) or _line_role(el) for el in els]
        known = [r_ for r_ in roles if r_]
        if len(known) != len(els):
            continue
        common = max(set(known), key=known.count)
        if known.count(common) != len(known) - 1:
            continue
        for el, r_ in zip(els, roles):
            if r_ != common:
                if _scheme_fill_role(el):
                    _set_fill_role(el, common)
                else:
                    _set_line_role(el, common)


def _scheme_fill_role(el):
    sp = _spPr(el)
    f = _fill_el(sp) if sp is not None else None
    c = _first_color(f) if f is not None and local(f) == "solidFill" else None
    return c.get("val") if c is not None and local(c) == "schemeClr" else None


def _line_role(el):
    sp = _spPr(el)
    ln = sp.find(a("ln")) if sp is not None else None
    f = ln.find(a("solidFill")) if ln is not None else None
    c = _first_color(f) if f is not None else None
    return c.get("val") if c is not None and local(c) == "schemeClr" else None


def _set_line_role(el, role):
    sp = _spPr(el)
    ln = sp.find(a("ln")) if sp is not None else None
    f = ln.find(a("solidFill")) if ln is not None else None
    c = _first_color(f) if f is not None else None
    if c is not None and local(c) == "schemeClr":
        c.set("val", role)


def _set_fill_role(el, role):
    sp = _spPr(el)
    f = _fill_el(sp)
    c = _first_color(f) if f is not None and local(f) == "solidFill" else None
    if c is not None:
        c.set("val", role)


def _fill_cards(placed, quadrants: bool = False) -> None:
    """Tall equal cards that hold a few words each: the words grow together, within the deck's scale, and stand in the
    middle of their card. At the layout's own size two short lines sat at the top of a card three inches tall.
    quadrants: the two rows of a 2x2 are judged as one, else a fuller row starts at its top and the other in its middle."""
    from .libcheck import HOLLOW, scale
    by: dict[tuple, list] = {}
    for _k, el in placed:
        r = _rect(el)
        if r and local(el) == "sp" and _has_text(el) and r[3] >= 1.5 * EMU:
            by.setdefault(tuple(round(v / EMU, 1) for v in r[2 if quadrants else 1:]), []).append((el, r))
    rects = [(el, _rect(el)) for _k, el in placed]
    cap = scale()["words"]
    for g in by.values():
        inside = any(o is not el and q and r[0] <= q[0] + q[2] / 2 <= r[0] + r[2] and r[1] <= q[1] + q[3] / 2 <= r[1] + r[3]
                     for el, r in g for o, q in rects)         # an icon or a number stands in the card: left as drawn
        plans = [_shape_blocks(el) for el, _r in g]
        if len(g) < 2 or inside or any(not bl or room[0] < 1 or room[1] < 1 for bl, room in plans):
            continue

        def share(z):
            return max(R._need([{**b, "size": b["size"] + z} for b in bl], 0.92 * room[0]) / room[1] for bl, room in plans)

        if share(0) >= HOLLOW:
            continue
        top = max(b["size"] for bl, _room in plans for b in bl)
        z = 0
        while top + z + 1 <= cap and share(z + 1) <= 0.7 and all(
                R._need_w(wd, b["size"] + z + 1, b["bold"]) * 1.08 <= room[0]
                for bl, room in plans for b in bl for wd in b["text"].split()):
            z += 1
        for el, _r in g:
            for tag in ("rPr", "endParaRPr"):
                for r_ in el.iter(a(tag)):
                    if r_.get("sz"):
                        r_.set("sz", str(int(r_.get("sz")) + 100 * z))
            bp = el.find(f"{pn('txBody')}/{a('bodyPr')}")
            if bp is not None:
                bp.set("anchor", "ctr")


def _even(placed, groups):
    """Steps that are equals look equal: in each group of slot indexes (one per unit of a series), a member whose fill
    differs from the others' (a template's highlighted step) takes theirs, and so does a shape of that fill drawn
    right at it (its pointer or tab)."""
    by_k = dict(placed)
    for g in groups if isinstance(groups, list) else []:
        mem = [by_k.get(int(k)) for k in g if str(k).lstrip("-").isdigit() and by_k.get(int(k)) is not None]
        roles = [_own_fill_role(el) for el in mem]
        known = [r_ for r_ in roles if r_]
        if len(known) < 3:
            continue
        common = max(set(known), key=known.count)
        if known.count(common) < len(known) - 1 or known.count(common) == len(known):
            continue                                       # all alike, or no clear majority: left as drawn
        for el, r_ in zip(mem, roles):
            if not r_ or r_ == common:
                continue
            _set_fill_role(el, common)
            rr = _rect(el)
            for _, other in placed:
                ro = _rect(other)
                if other is el or ro is None or _own_fill_role(other) != r_ or local(other) != "sp":
                    continue
                cx = ro[0] + ro[2] / 2
                near = min(abs(ro[1] - (rr[1] + rr[3])), abs(rr[1] - (ro[1] + ro[3]))) <= 0.5 * EMU
                if rr[0] <= cx <= rr[0] + rr[2] and near and ro[2] * ro[3] <= rr[2] * rr[3]:
                    _set_fill_role(other, common)


def _match_layout(slide, box):
    """box, its top and bottom moved to those of the library layout drawn on slide (shapes named ov_Lib...), when
    the layout came out shorter than the body: the side text then ends where the layout ends (P20)."""
    ys = [(sh.top, sh.top + sh.height) for sh in slide.shapes
          if str(sh.name).startswith("ov_Lib") and sh.top is not None and sh.height]
    if not ys:
        return box
    top, bot = min(a for a, _ in ys) / EMU, max(b for _, b in ys) / EMU
    x, y, w, h = box
    if bot - top < 0.5 * h or (top <= y + 0.05 and bot >= y + h - 0.05):
        return box
    return (x, max(y, top), w, min(y + h, bot) - max(y, top))


def place(slide, item_id, box, slots, s, ctx, n) -> bool:
    """Draw the library item inside box (x, y, w, h inches) of `slide` with the slot texts. True on success; False
    when the item cannot be used (the reason is in s["_library_why"])."""
    before = {sh.shape_id for sh in slide.shapes}
    ok, why = _place(slide, item_id, box, slots, s, ctx, n)
    if not ok:
        s["_library_why"] = why
    elif s.get("shares"):
        data_fill(slide, before, item_id, s["shares"], s.get("split") if s.get("text_place") == "split" else None,
                  s.get("share_words"))
    return ok


def data_fill(slide, before: set, item_id: str, shares: list, span: float | None = None,
              words: list | None = None) -> bool:
    """A 100-cell grid template drawn with the slide's own shares: in each grid the first round(share x cells) cells
    in the accent colour, the rest a quiet tint; grids beyond the shares are removed with the words over them. A
    template that kept its own filled dots (35 / 57 / 79) would show numbers the slide does not have."""
    from pptx.enum.shapes import MSO_SHAPE, MSO_SHAPE_TYPE
    from pptx.enum.dml import MSO_THEME_COLOR as TC
    from .library_pick import DATA_GRIDS
    spec = DATA_GRIDS.get(item_id)
    if not spec:
        return False
    new = [sh for sh in slide.shapes if sh.shape_id not in before]
    E = 914400

    def small_dot(sh):
        try:
            return sh.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE and sh.auto_shape_type == MSO_SHAPE.OVAL \
                and sh.width < 0.3 * E and sh.height < 0.3 * E
        except Exception:                                  # noqa: BLE001 - not an autoshape
            return False
    cells = [sh for sh in new if small_dot(sh)]
    k = spec["cols"]
    if len(cells) < 20 * k:
        return False
    cells.sort(key=lambda sh: sh.left + sh.width / 2)
    gaps = sorted(range(1, len(cells)), key=lambda j: -((cells[j].left) - (cells[j - 1].left)))[:k - 1]
    cuts = sorted(gaps)
    groups, start = [], 0
    for c_ in cuts + [len(cells)]:
        groups.append(cells[start:c_])
        start = c_
    import math
    centers = [sum(sh.left + sh.width / 2 for sh in grp) / len(grp) for grp in groups]
    col = {sh.shape_id: min(range(k), key=lambda j: abs(centers[j] - (sh.left + sh.width / 2))) for sh in new}
    if len(shares) == k + 1 and words and len(words) == len(shares):
        import copy                                        # one share more than grids: the last grid copied, with
        tree = slide.shapes._spTree                        # its ring and label, and the new share's words written in
        nid = max([int(e.get("id") or 0) for e in tree.iter(pn("cNvPr"))] + [0]) + 1
        old_v, old_h = [str(x).strip() for x in words[k - 1]]
        new_v, new_h = [str(x).strip() for x in words[k]]
        src = [sh for sh in new if col[sh.shape_id] == k - 1]
        before_ids = {sh.shape_id for sh in slide.shapes}
        for sh in src:
            el = copy.deepcopy(sh._element)
            for e in el.iter(pn("cNvPr")):
                e.set("id", str(nid))
                nid += 1
            tree.append(el)
        clones = [sh for sh in slide.shapes if sh.shape_id not in before_ids]
        for sh in clones:
            if sh.has_text_frame:
                t = re.sub(r"\s+", " ", sh.text_frame.text).strip()
                rep = new_v if t == old_v else new_h if t == re.sub(r"\s+", " ", old_h) else None
                if rep is not None:
                    paras = sh.text_frame.paragraphs
                    runs = paras[0].runs
                    if runs:
                        runs[0].text = rep
                        for r_ in runs[1:]:
                            r_._r.getparent().remove(r_._r)
                    for para in paras[1:]:
                        para._p.getparent().remove(para._p)
            col[sh.shape_id] = k
        new += clones
        groups.append([sh for sh in clones if small_dot(sh)])
        centers.append(centers[-1])
    if len(shares) != k:                                   # fewer or more figures than grids: the grids, with the
        m = len(shares)                                    # words and rings over them, spread over the body's width
        lo_, hi_ = int(R.LEFT * E), int((R.LEFT + span if span else R.RIGHT) * E)
        targets = [lo_ + (hi_ - lo_) * (j + 1) / (m + 1) for j in range(m)] if m < k else \
            [lo_ + (hi_ - lo_) * (2 * j + 1) / (2 * m) for j in range(m)]   # evenly, gaps alike
        for sh in new:
            g = col[sh.shape_id]
            if g < m:
                sh.left = int(sh.left + targets[g] - centers[g])
        if m > k:                                          # a label written into a copied box may need more lines
            pitch_ = (hi_ - lo_) / m                       # than the one it copied: each label as wide as its column
            labs = [sh for sh in new if col[sh.shape_id] < m and sh.has_text_frame and sh.text_frame.text.strip()
                    and not (sh.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE and sh.auto_shape_type == MSO_SHAPE.OVAL)]
            tall = max([sh.height for sh in labs] + [0])
            for sh in labs:
                if sh.width < 0.92 * pitch_:
                    c_ = sh.left + sh.width / 2
                    sh.width = int(0.92 * pitch_)
                    sh.left = int(c_ - sh.width / 2)
                sh.height = tall
    for g, grp in enumerate(groups):
        if g >= len(shares):                               # no figure for this grid: remove it and what sits over it
            for sh in new:
                if col[sh.shape_id] == g and sh._element.getparent() is not None:
                    sh._element.getparent().remove(sh._element)
            continue
        if spec["order"] == "bottom_up":
            grp.sort(key=lambda sh: (-round(sh.top / (0.02 * E)), sh.left))
        else:
            grp.sort(key=lambda sh: (round(sh.left / (0.02 * E)), sh.top))
        on = int(math.floor(shares[g] * len(grp) + 0.5))   # half up: 2.5% of 100 cells is 3, not 2
        if shares[g] > 0 and on == 0:
            on = 1                                         # a share under one cell still shows as one
        for j, sh in enumerate(grp):
            sh.fill.solid()
            sh.fill.fore_color.theme_color = TC.ACCENT_1
            if j >= on:                                    # the rest a pale tint of the accent (a gray rest reads
                sh.fill.fore_color.brightness = 0.78       # as leftover template decoration)
            sh.line.fill.background()
    if len(shares) != k:                                   # room freed by the dropped grid: the kept grids larger,
        kept = [sh for sh in new if sh._element.getparent() is not None]   # centred in the body (a band of white
        if kept:                                           # under a short layout is dead space, P20)
            x0 = min(sh.left for sh in kept)
            x1 = max(sh.left + sh.width for sh in kept)
            y0 = min(sh.top for sh in kept)
            y1 = max(sh.top + sh.height for sh in kept)
            top, bot = (R.BODY_Y + 0.1) * E, (R.BODY_B - 0.05) * E
            hf = 0.96
            if not span and len(shares) > k:               # notes below the grids: the grids keep their own band
                top, bot, hf = y0, y1, 1.0
            lo_, hi_ = R.LEFT * E, (R.LEFT + span if span else R.RIGHT) * E
            cap = 1.4 if len(shares) > 1 else 3.0          # one grid kept of three: drawn as large as the body allows
            f_ = min(cap, hf * (bot - top) / max(1, y1 - y0), 0.96 * (hi_ - lo_) / max(1, x1 - x0))
            if f_ > 1.02 or f_ < 0.98:                     # (a grid added: smaller, so all fit the body)
                cx0, cy0 = (x0 + x1) / 2, (y0 + y1) / 2
                cx1, cy1 = (lo_ + hi_) / 2, (top + bot) / 2
                pitch = (hi_ - lo_) / max(1, len(shares))
                for sh in kept:
                    sx, sy = sh.left + sh.width / 2, sh.top + sh.height / 2
                    w2, h2 = sh.width * f_, sh.height * f_
                    words_ = sh.has_text_frame and sh.text_frame.text.strip() and not (
                        sh.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE and sh.auto_shape_type == MSO_SHAPE.OVAL)
                    if words_ and f_ < 1:                  # a label keeps its lines when the grids shrink: as wide
                        w2 = max(w2, sh.width, 0.9 * pitch) if sh.width < 0.9 * pitch else w2   # as its column,
                        h2 = sh.height                     # its height kept
                    nx, ny = cx1 + (sx - cx0) * f_, cy1 + (sy - cy0) * f_
                    sh.left, sh.top, sh.width, sh.height = int(nx - w2 / 2), int(ny - h2 / 2), int(w2), int(h2)
                    if f_ > 1.02 and sh.has_text_frame:    # its number grows with the ring it sits in
                        for para in sh.text_frame.paragraphs:
                            for r_ in para.runs:
                                if re.search(r"\d", r_.text) and len(shares) == 1:
                                    r_.font.size = int(min((r_.font.size or 14 * 12700) * f_, 36 * 12700))
    for sh in slide.shapes:                                # the figure rings and their numbers in the accent
        if sh.shape_id in before:
            continue
        try:
            ring = sh.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE and sh.auto_shape_type == MSO_SHAPE.OVAL \
                and sh.width >= 0.3 * E
        except Exception:                                  # noqa: BLE001
            ring = False
        if ring:
            sh.line.color.theme_color = TC.ACCENT_1
            if sh.has_text_frame:
                for para in sh.text_frame.paragraphs:
                    for r in para.runs:
                        r.font.color.theme_color = TC.ACCENT_1
    return True


# ------------------------------------------------------------------ the archetype
def _texts(s) -> list[str]:
    out = []
    for v in (_slot_map(s.get("slots")) or {}).values():
        t = v["text"]
        if isinstance(t, list):
            out += [" | ".join(map(str, r)) if isinstance(r, (list, tuple)) else str(r) for r in t]
        elif t.strip():
            out += [ln.strip() for ln in re.sub(r"\*\*", "", t).split("\n") if ln.strip()]
    return out


def _plain_fallback(s) -> dict:
    texts = _texts(s)
    tk = s.get("takeaway")
    return {"archetype": "argument_only", "title": s.get("title", ""),
            "blocks": [{"text": (tk.get("text") if isinstance(tk, dict) else (tk or "")),
                        "bullets": [{"text": t} for t in texts[:8]] or [{"text": "[GAP]"}]}]}


def _fallback_dict(s, why: str) -> dict:
    fb = s.get("fallback")
    if not (isinstance(fb, dict) and fb.get("archetype") and fb.get("archetype") != "library"
            and fb.get("archetype") not in R.DIVIDERS):
        fb = _plain_fallback(s)
    fb = dict(fb)
    for key in ("title", "subtitle", "source", "footnotes", "node", "id", "section", "density", "title_prov", "_section", "tracker", "topic"):
        if s.get(key) is not None and fb.get(key) is None:
            fb[key] = s[key]
    fb = R.normalize(fb)
    if s.get("notes"):
        fb["notes"] = s["notes"]
    from .notes import qa
    qa(fb, f"The library layout was not used: {why}.")
    return fb


def schema_errors(s: dict) -> list[str]:
    """Precise messages for a library slide. The knowledge base being off is not an error (a note at draw time)."""
    errs = []
    item = s.get("item")
    if not isinstance(item, str) or not item.strip():
        errs.append("'item' is missing: name the library layout to draw (its id, a string)")
    slots = s.get("slots")
    keys: list = []
    if slots is None or slots == {} or slots == []:
        errs.append("'slots' is missing or empty: give the text for the layout's slots as {slot index: text}")
    elif isinstance(slots, dict):
        keys = list(slots.keys())
    elif isinstance(slots, list):
        for i, e in enumerate(slots, 1):
            if not isinstance(e, dict) or "k" not in e or "text" not in e:
                errs.append(f"slots entry {i}: needs 'k' (the slot index) and 'text'")
            else:
                keys.append(e["k"])
    else:
        errs.append("'slots' must be an object {slot index: text} or a list of {k, text}, not "
                    f"{type(slots).__name__}")
    ks = []
    for k in keys:
        try:
            ks.append(int(str(k).strip().lstrip("k")))
        except ValueError:
            errs.append(f"slot key '{k}' is not a slot index (a whole number)")
    fb = s.get("fallback")
    if fb is not None and not isinstance(fb, dict):
        errs.append("'fallback' must be a slide object {archetype, title, ...}")
    elif isinstance(fb, dict) and fb.get("archetype") in (None, "", "library"):
        errs.append("'fallback' needs an 'archetype' other than library (the slide drawn when the layout cannot be)")
    if ks and isinstance(item, str) and item.strip():
        info = analyse(item.strip())
        if info["ok"]:
            allowed = set(info["slots"])
            if isinstance(s.get("adapt"), dict):        # a re-counted layout: clones of slot k are k + CLONE_BASE * j
                from .assets import adapt as AD
                allowed |= {k for k in ks if k >= AD.CLONE_BASE and k % AD.CLONE_BASE in info["slots"]}
            bad = sorted(k for k in set(ks) if k not in allowed)
            if bad:
                errs.append(f"slot {', '.join(map(str, bad))} {'is' if len(bad) == 1 else 'are'} not a slot of the "
                            f"layout; its slots are {info['slots']}")
    return errs


def fallback(s: dict) -> dict:
    """A library slide that fails its schema keeps its fallback slide (or its slot texts as a plain argument)."""
    s = dict(s)
    return _fallback_dict(s, "the slide did not meet the library layout's requirements")


def _clear_body(sl):
    for shp in list(sl.shapes):
        if not shp.is_placeholder:
            shp._element.getparent().remove(shp._element)


def _draw_fallback(ctx, s, sl, n, why):
    fb = _fallback_dict(s, why)
    errs = R.schema_errors(fb)
    if errs:
        fb = R.fallback(fb)
    arch = fb.get("archetype")
    fn = R.ARCHETYPES.get(arch)
    if fn is None or arch == "library":
        fb = _plain_fallback(s) | {"notes": fb.get("notes", ""), "_qa": fb.get("_qa") or []}
        arch, fn = "argument_only", R.ARCHETYPES["argument_only"]
    sl._element.find(qn("p:cSld")).set("name", re.sub(r"arch:\w+", f"arch:{arch}",
                                                      sl._element.find(qn("p:cSld")).get("name") or ""))
    fn(ctx, fb, sl, n)
    for key in ("notes", "source", "footnotes", "_qa"):
        if fb.get(key) is not None:
            s[key] = fb[key]


def below_band(lead: str, bullets: list, w: float, h: float) -> float:
    """The height of the band under a wide layout for its takeaway and bullets: what they need, at most 40% of h."""
    bl = P._text_blocks({"lead": lead, "bullets": bullets or []})
    return min(0.4 * h, max(0.8, R._need(bl, w - 0.3) + 0.25))


def _own(item: str) -> bool:
    """A layout from the user's own or the firm's library: always kept, it is what they asked decks to look like. The two
    libraries that come with meshpool, in the installer and fetched, are not theirs."""
    from .client_pages import is_own
    return is_own(kb.item(item))


def a_library(ctx, s, sl, n):
    """A library layout drawn as native shapes in the body, with the takeaway and bullets in the right third."""
    item = (s.get("item") or "").strip() if isinstance(s.get("item"), str) else ""
    if not kb.available():
        return _draw_fallback(ctx, s, sl, n, "the slide library is off")
    if getattr(ctx, "variant", 0) and s.get("fallback") and not _own(item):   # a built-in layout that leaves the page
        from .library_pick import TRIAL
        if TRIAL.get("depth") or s.get("form"):            # measured against the native page and chosen over it: as itself
            raise ValueError("a layout on trial has no other form")
        return _draw_fallback(ctx, s, sl, n, "the built-in layout broke a spacing rule")    # uneven: drawn natively
    info = analyse(item) if item else {"ok": False, "reason": "no item was named", "slots": []}
    if not info["ok"]:
        return _draw_fallback(ctx, s, sl, n, info["reason"])
    R._header(ctx, s, sl, n)
    tk = s.get("takeaway")
    tk = tk if isinstance(tk, dict) else ({"text": str(tk)} if tk else {})
    bullets = [b if isinstance(b, dict) else {"text": str(b)} for b in s.get("bullets") or []]
    notes = s.get("footnotes") or []
    notes_h = R._notes_h([R.footnote_text(t) for t in notes]) if notes else 0
    bottom = R.FOOT_RULE_Y - 0.08 - notes_h if notes else R.BODY_B
    if notes:
        ctx.notes_top = R.FOOT_RULE_Y - 0.03 - notes_h
    side = bool(tk.get("text") or bullets)
    steps = s.get("steps") if s.get("text_place") == "steps" and isinstance(s.get("steps"), list) else None
    if steps:                                           # a round diagram on the left, its numbered steps beside it
        from .library_pick import steps_left
        x0, y0, w0, h0 = P.regions("full", R.BODY_Y + 0.05, bottom)[0]
        wl = steps_left(w0, h0, side)
        boxes = [(x0, y0, wl, h0), (x0 + wl + 0.4, y0, w0 - wl - 0.4, h0)]
        if side:                                        # 0.0.34: the slide's notes in a third column
            rest = w0 - wl - 0.4 - P.GAP
            boxes = [boxes[0], (x0 + wl + 0.4, y0, rest * 0.55, h0),
                     (x0 + wl + 0.4 + rest * 0.55 + P.GAP, y0, rest * 0.45, h0)]
    elif side and s.get("text_place") == "split" and s.get("split"):   # 0.0.34: a round layout at its own width
        x0, y0, w0, h0 = P.regions("full", R.BODY_Y + 0.05, bottom)[0]
        wl = max(0.3 * w0, min(float(s["split"]), w0 - 2.5))
        boxes = [(x0, y0, wl, h0), (x0 + wl + P.GAP, y0, w0 - wl - P.GAP, h0)]
    elif side and s.get("text_place") == "below":         # a wide layout: full width, the takeaway and bullets under it
        x0, y0, w0, h0 = P.regions("full", R.BODY_Y + 0.05, bottom)[0]
        band = below_band(tk.get("text", ""), bullets, w0, h0)
        boxes = [(x0, y0, w0, h0 - band - P.GAP), (x0, y0 + h0 - band, w0, band)]
    else:
        boxes = P.regions("main_side" if side else "full", R.BODY_Y + 0.05, bottom)
    if s.get("heading"):                                # what the exhibit is, over it, as the native page has it
        from .library_pick import HEAD_H
        x0, y0, w0, h0 = boxes[0]
        P._frame(ctx, sl, n, {"type": "process", "heading": s["heading"]}, (x0, y0, w0, h0), "editorial", 1, s)
        boxes = [(x0, y0 + HEAD_H, w0, h0 - HEAD_H)] + list(boxes[1:])
    ok = place(sl, item, boxes[0], s.get("slots"), s, ctx, n)
    if not ok:
        why = s.pop("_library_why", "the layout could not be drawn")
        _clear_body(sl)
        return _draw_fallback(ctx, s, sl, n, why)
    s.pop("_library_why", None)
    if steps:
        from .diagrams.radial import _slots
        texts = [(f"{j + 1}  {st.get('title') or ''}".strip(), st.get("text") or "", st.get("prov"))
                 for j, st in enumerate(steps)]
        bx, by, bw, bh = boxes[1]
        _slots(ctx, sl, n, s, bx, by, bw, bh, texts, None, "ov_LibSteps_", "step text")
    if side:
        part = {"type": "text", "lead": tk.get("text", ""), "prov": tk.get("prov"), "bullets": bullets}
        if s.get("shares"):
            part["_layout"] = "stack"                   # beside a dot grid the notes read down, never a 2x2 of boxes
        sb = boxes[-1]
        if not steps and s.get("text_place") != "below" and os.environ.get("MH_LIBRARY_SIDE_MATCH", "1") != "0":
            sb = _match_layout(sl, sb)                  # 0.0.34: the notes beside a layout share its top and bottom
        P.p_text(ctx, sl, n, part, sb, "editorial", 2, s, None)
    return None
