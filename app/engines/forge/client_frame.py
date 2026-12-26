"""The client's own page as the renderer's page: a deck made on a client's template keeps that template whole.

A template used to be taken apart: when its artwork, its title or its page size did not match the engine's fixed grid, the
master was dropped and only colours, fonts and the logo were carried over, onto the engine's own white page. Here the grid
moves instead. read() measures the template (the title's place, the body area, what the master draws, the footer), enter()
points the renderer's grid at that area for the length of one render, and the content pages are drawn inside it:

- the title goes into the layout's own title placeholder, in the template's type, size, colour and place;
- the footer text and the page number are the layout's own placeholders; the source line sits above them;
- the cover, the section pages and the closing page use the template's layouts for them;
- while drawing, the theme holds colours that suit the engine's roles (rules, muted text, a light panel); finish() then puts
  the template's theme back, untouched, and writes each role as a tint or shade of a theme colour, so a colour changed in
  PowerPoint (Design > Variants) still recolours the page.

A template read() cannot serve (no titled layout, artwork through the middle of the page, a portrait page) returns None with
the reason in WHY, and the old way (colours, fonts and logo) stays.
"""
from __future__ import annotations

import copy
import re
import zipfile
from pathlib import Path

from lxml import etree
from pptx.oxml.ns import qn
from pptx.util import Pt

A = "http://schemas.openxmlformats.org/drawingml/2006/main"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
EMU = 914400.0
FOOT = ("dt", "ftr", "sldNum")
WHY: dict = {"why": ""}
NOW: dict = {"frame": None}                    # the frame of the render in progress (render() holds one lock per process)
_GRID = ("LEFT", "RIGHT", "CW", "TITLE_RULE_Y", "SUB_Y", "BODY_Y", "BODY_B", "FOOTNOTE_Y", "FOOT_RULE_Y", "SRC_Y")
SUB_H = 0.34                                   # a subtitle's line, taken from the top of the body
SRC_H = 0.32                                   # the source line above the footer (two lines at 9 pt)
COVER_RX = re.compile(r"(?i)title ?slide|titelfolie|\bcover\b|deck ?blatt|page de garde|portada|copertina|غلاف")
SECTION_RX = re.compile(r"(?i)section|divider|abschnitt|kapitel|chapter|intercalaire|secci|sezione|فاصل")
CLOSING_RX = re.compile(r"(?i)closing|thank|^end\b|back ?cover|contact|disclaimer|legal notice|schluss|abschluss|danke|\bfin\b|merci|cierre|gracias|chiusura|ختام|شكر")


def frame():
    """The client frame being drawn on, or None."""
    return NOW["frame"]


# ------------------------------------------------------------------------------------------------ reading a template
def _kind(ph) -> str:
    e = ph._element.find(f".//{{{P}}}nvPr/{{{P}}}ph")
    return (e.get("type") or "obj") if e is not None else "obj"


def _box(sh):
    if sh.left is None or sh.width is None or sh.top is None or sh.height is None:
        return None
    return sh.left / EMU, sh.top / EMU, (sh.left + sh.width) / EMU, (sh.top + sh.height) / EMU


def _shows_master(lay) -> bool:
    return lay._element.get("showMasterSp") not in ("0", "false")


def artwork(prs, lay) -> list:
    """(name, box) of what a page of this layout already shows: the master's and the layout's own shapes, without a
    background that covers the page."""
    W, H = prs.slide_width / EMU, prs.slide_height / EMU
    out = []
    for holder in ([lay.slide_master] if _shows_master(lay) else []) + [lay]:
        for sh in holder.shapes:
            b = None if sh.is_placeholder else _box(sh)
            if b and (b[2] - b[0]) * (b[3] - b[1]) < 0.85 * W * H:
                out.append((sh.name, b))
    return out


def _layouts(prs) -> list:
    return [lay for m in prs.slide_masters for lay in m.slide_layouts if lay._element.get("show") != "0"]


def cover_layout(prs):
    lays = _layouts(prs)
    return next((x for x in lays if any(_kind(p) == "ctrTitle" for p in x.placeholders) and not CLOSING_RX.search(x.name or "")), None) \
        or next((x for x in lays if x._element.get("type") == "title" or COVER_RX.search(x.name or "")), None)


def section_layout(prs):
    lays = [x for x in _layouts(prs) if any(_kind(p) in ("title", "ctrTitle") for p in x.placeholders)]
    return next((x for x in lays if x._element.get("type") == "secHead"), None) \
        or next((x for x in lays if SECTION_RX.search(x.name or "")), None)


def closing_layout(prs):
    cov = cover_layout(prs)
    return next((x for x in _layouts(prs) if x is not cov and CLOSING_RX.search(x.name or "")
                 and any(_kind(p) in ("title", "ctrTitle", "body", "subTitle") for p in x.placeholders)), None)


def _style(el, path: str) -> dict:
    d = el.find(path) if el is not None else None
    if d is None:
        return {}
    out = {k: d.get(k) for k in ("sz", "b") if d.get(k)}
    return out


def title_type(lay, sh=None) -> tuple[float, bool]:
    """(size in pt, bold) a title set in this layout gets when nothing is written on the slide."""
    from pptx.oxml.ns import qn as q
    got: dict = {}
    m = lay.slide_master
    got.update(_style(m._element, f"{q('p:txStyles')}/{q('p:titleStyle')}/{q('a:lvl1pPr')}/{q('a:defRPr')}"))
    for holder in (m, lay):
        t = next((p for p in holder.placeholders if _kind(p) in ("title", "ctrTitle")), None)
        if t is not None:
            got.update(_style(t._element, f"{q('p:txBody')}/{q('a:lstStyle')}/{q('a:lvl1pPr')}/{q('a:defRPr')}"))
    return int(got.get("sz") or 2800) / 100, got.get("b") in ("1", "true")


def read(path) -> dict | None:
    """The template's page: {"size", "layout", "title", "body", "foot", "src_y", "dark", "crumb"...} or None (see WHY)."""
    from .common import open_pptx
    try:
        prs = path if hasattr(path, "slide_masters") else open_pptx(str(path))
        return _read(prs)
    except Exception as e:                                             # noqa: BLE001 - an odd file keeps the old way
        WHY["why"] = f"its slide master could not be read ({type(e).__name__})"
        return None


def _read(prs) -> dict | None:
    from .brand import find_layout
    WHY["why"] = ""
    W, H = prs.slide_width / EMU, prs.slide_height / EMU
    if W / H < 1.2:
        WHY["why"] = "its pages are upright"
        return None
    if H < 7.4:                                                        # a small page is scaled up first (brand.make_master)
        WHY["why"] = "its pages are small"
        return None
    try:
        lay = find_layout(prs, "Title Only")
    except KeyError as e:
        WHY["why"] = str(e).strip("'\"")
        return None
    title = next((_box(p) for p in lay.placeholders if _kind(p) in ("title", "ctrTitle")), None)
    if not title or title[2] - title[0] < 2.0 or title[3] - title[1] < 0.25:
        WHY["why"] = "its title has no place on the page"
        return None
    # the body area: where the content layouts with this same title put their text
    boxes = []
    for x in _layouts(prs):
        if x.slide_master is not lay.slide_master:
            continue
        t = next((_box(p) for p in x.placeholders if _kind(p) == "title"), None)
        if not t or any(abs(a - b) > 0.15 for a, b in zip(t, title)):
            continue
        boxes += [b for p in x.placeholders if _kind(p) in ("obj", "body", "chart", "tbl") and (b := _box(p))
                  and b[3] - b[1] > 1.5 and b[2] - b[0] > 1.5]
    if not boxes:
        boxes = [b for p in lay.slide_master.placeholders if _kind(p) in ("body", "obj") and (b := _box(p)) and b[3] - b[1] > 1.5]
    if boxes:
        x0, y0, x1, y1 = min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)
    else:                                                              # no body anywhere: under the title, in its margins
        x0, y0, x1, y1 = title[0], title[3] + 0.2, max(title[2], W - title[0]), H - 0.7
    off = lambda b: b[0] < -0.05 or b[1] < -0.05 or b[2] > W + 0.05 or b[3] > H + 0.05                  # noqa: E731
    if off(title) or off((x0, y0, x1, y1)) or any(off(b) for p in lay.placeholders if _kind(p) in FOOT and (b := _box(p))):
        WHY["why"] = "its text boxes run off the page"                  # a page size changed without its layouts
        return None
    art = artwork(prs, lay)
    if title[1] < y0 and title[3] < y1 - 2 and min(title[2], x1) - max(title[0], x0) > 0.5:
        y0 = max(y0, title[3] + 0.12)
    foots = {k: b for p in lay.placeholders if (k := _kind(p)) in FOOT and (b := _box(p))}
    floor = min([b[1] for b in foots.values() if b[1] > H * 0.8] + [b[1] for _, b in art if b[1] > H * 0.8 and b[0] < x1 and b[2] > x0]
                + [H - 0.25])
    beside = None
    for nm, b in art:                                                  # what the master draws stays clear of the content
        if min(b[2], x1) - max(b[0], x0) <= 0.01 or min(b[3], floor) - max(b[1], y0) <= 0.01:
            continue
        if b[2] < x0 + (x1 - x0) * 0.3:
            x0 = b[2] + 0.2
        elif b[0] > x1 - (x1 - x0) * 0.3:
            beside = (b[0], y0, x1, b[1] - 0.15) if beside is None else ()      # the room over a mark in the right margin: a decision page may use it
            x1 = b[0] - 0.2
        elif b[3] < y0 + 1.0:
            y0 = b[3] + 0.15
        elif b[1] > floor - 1.0:
            floor = b[1]
        else:
            WHY["why"] = f"its master draws {nm} through the middle of the page"
            return None
    y1 = min(y1, floor)
    src_y = min(max(y1, floor - SRC_H - 0.06), floor - SRC_H)
    if x1 - x0 < 6.0 or src_y - y0 < 3.2:
        WHY["why"] = f"its content area is too small ({x1 - x0:.1f} x {src_y - y0:.1f} in)"
        return None
    crumb = next((p.placeholder_format.idx for p in lay.placeholders if _kind(p) == "body" and (b := _box(p))
                  and b[3] - b[1] < 0.5 and b[3] <= title[1] + 0.1), None)
    size, bold = title_type(lay)
    cov, sec, end = cover_layout(prs), section_layout(prs), closing_layout(prs)
    cm = lay.slide_master._element.find(qn("p:clrMap"))
    cmap = dict(cm.attrib) if cm is not None else {}
    theme, fonts = _theme(lay.slide_master)
    from .brand import luminance
    bg = theme.get(cmap.get("bg1", "lt1"), "FFFFFF")
    return {"size": (W, H), "layout": lay.name, "title": title, "title_pt": size, "title_bold": bold, "body": (x0, y0, x1, y1), "beside": beside or None,
            "floor": floor, "src_y": src_y, "foot": sorted(foots), "crumb": crumb, "theme": theme, "cmap": cmap, "fonts": fonts,
            "dark": luminance(bg) < 0.2, "cover": cov.name if cov is not None else None, "section": sec.name if sec is not None else None,
            "closing": end.name if end is not None else None}


def _theme_part(master):
    return next(r.target_part for r in master.part.rels.values() if r.reltype.endswith("/theme"))


def _theme(master) -> tuple[dict, dict]:
    x = etree.fromstring(_theme_part(master).blob)
    cols = {}
    for el in x.find(f".//{{{A}}}clrScheme"):
        if len(el):
            cols[etree.QName(el).localname] = (el[0].get("lastClr") or el[0].get("val") or "000000").upper()
    fonts = {}
    for k in ("major", "minor"):
        lat = x.find(f".//{{{A}}}{k}Font/{{{A}}}latin")
        fonts[k] = lat.get("typeface") if lat is not None and lat.get("typeface") else "Calibri"
    return cols, fonts


# ------------------------------------------------------------------------------------------------ colours
def _mod(h: str, mods: tuple) -> str:
    from .brand import _mods
    el = etree.Element("x")
    for n, v in mods:
        etree.SubElement(el, f"{{{A}}}{n}", val=str(v))
    return _mods(h, el)


_SHADES = ((), (("lumMod", 75000),), (("lumMod", 50000),))
_TINTS = ((), (("lumMod", 60000), ("lumOff", 40000)), (("lumMod", 40000), ("lumOff", 60000)))


def roles(theme: dict, cmap: dict) -> dict:
    """What each colour the renderer names becomes on this template: {name: (theme colour, ((mod, value), ...), hex)}."""
    from .brand import chroma, contrast
    sch = {k: cmap.get(k, v) for k, v in (("tx1", "dk1"), ("bg1", "lt1"), ("tx2", "dk2"), ("bg2", "lt2"))}
    val = lambda n: theme.get(sch.get(n, n)) or {"bg1": "FFFFFF", "tx1": "000000"}.get(n, "808080")   # noqa: E731
    bg, ink = val("bg1"), val("tx1")
    from .brand import luminance
    dark = luminance(bg) < luminance(ink)
    out = {}

    def pick(role, cands, ok):
        got = [(n, m, _mod(val(n), m)) for n, m in cands]
        out[role] = next((g for g in got if ok(g[2])), got[-1])
    out["tx1"], out["bg1"] = ("tx1", (), ink), ("bg1", (), bg)
    shift = _TINTS if dark else _SHADES
    accents = [f"accent{i}" for i in range(1, 7) if theme.get(f"accent{i}")]
    # a panel: the theme's second background when it is close to the page, else a step away from the page's own colour
    pick("bg2", [("bg2", ()), ("tx1", (("lumMod", 15000), ("lumOff", 0))) if dark else ("bg1", (("lumMod", 95000),))],
         lambda c: 1.02 <= contrast(c, bg) <= 1.45 and contrast(c, ink) >= 6)
    panel = out["bg2"][2]
    read_ = lambda c: contrast(c, bg) >= 4.5 and contrast(c, panel) >= 4.2                          # noqa: E731
    pick("accent1", [("accent1", m) for m in shift] + [("tx2", ()), ("tx1", ())], read_)
    pick("tx2", [("tx2", ()), ("accent1", shift[1]), ("accent1", shift[2]), ("tx1", ())], lambda c: contrast(c, bg) >= 4.5)
    # the one highlighted row and light fills behind text: a light (on a dark page, a deep) step of the first accent
    pick("accent2", [("accent1", (("lumMod", 50000),)), ("accent1", (("lumMod", 25000),)), ("bg2", ())] if dark else
         [("accent1", (("lumMod", 20000), ("lumOff", 80000))), ("accent1", (("lumMod", 10000), ("lumOff", 90000))), ("bg1", (("lumMod", 85000),))],
         lambda c: contrast(c, ink) >= 5 and contrast(c, bg) >= 1.05)
    # series after the first: the template's next accents, as its own charts take them
    rest = [a for a in accents[1:] if chroma(theme[a]) > 0.12 and contrast(theme[a], bg) >= 1.5]
    pick("accent4", [(a, ()) for a in rest] + [("accent1", _TINTS[1] if not dark else (("lumMod", 60000),))], lambda c: True)
    left = [a for a in rest if a != out["accent4"][0]]
    pick("accent3", [(a, m) for a in left for m in ((), shift[1])] + [("tx2", ())], lambda c: contrast(c, bg) >= 2.2)
    grey = lambda c: chroma(c) <= 0.12                                                               # noqa: E731
    pick("accent5", [(a, ()) for a in ("accent5", "accent6") if a in accents] + [("tx1", (("lumMod", 50000),)) if dark else ("bg1", (("lumMod", 75000),))],
         lambda c: grey(c) and 1.25 <= contrast(c, bg) <= 2.6)
    pick("accent6", [(a, ()) for a in ("accent6", "accent5") if a in accents] + [("tx1", (("lumMod", 75000),)) if dark else ("tx1", (("lumMod", 65000), ("lumOff", 35000))), ("tx1", ())],
         lambda c: grey(c) and read_(c))
    return out


def _slotted(blob: bytes, slots: dict, fonts: dict | None = None) -> bytes:
    x = etree.fromstring(blob)
    for el in x.find(f".//{{{A}}}clrScheme"):
        v = slots.get(etree.QName(el).localname)
        if v:
            for c in list(el):
                el.remove(c)
            etree.SubElement(el, f"{{{A}}}srgbClr", val=v)
    for k, v in (fonts or {}).items():
        lat = x.find(f".//{{{A}}}{k}Font/{{{A}}}latin")
        if lat is not None:
            lat.set("typeface", v)
    return etree.tostring(x, xml_declaration=True, encoding="UTF-8", standalone=True)


def palette() -> dict | None:
    """{"dk1": the text's colour, "lt1": the page's, ...}: what each slot shows on the client's page being drawn on (on a dark
    template the master maps "lt1" to a dark colour)."""
    f = NOW["frame"]
    if not f:
        return None
    r = {k: v[2] for k, v in f["roles"].items()}
    return {"dk1": r["tx1"], "lt1": r["bg1"], "dk2": r["tx2"], "lt2": r["bg2"], **{k: v for k, v in r.items() if k.startswith("accent")}}


def same_colour(hexv: str) -> str | None:
    """The colour name that shows (nearly) this colour on the client's page, so a page of their own library keeps its colours."""
    f = NOW["frame"]
    rgb = lambda h: [int(h[i:i + 2], 16) for i in (0, 2, 4)]                                           # noqa: E731
    near = sorted((sum((p - q) ** 2 for p, q in zip(rgb(hexv), rgb(v[2]))), k) for k, v in f["roles"].items()) if f else []
    return near[0][1] if near and near[0][0] <= 90 ** 2 else None


def paint(prs) -> None:
    """The working theme: each slot holds the colour its role has on this template, so contrast is judged on real colours."""
    from . import render as R
    f = NOW["frame"]
    if not f:
        return
    R.BRAND.update(logo=None, footer_left=None, head_reserve=None)     # the master has the logo; the body is clear of its artwork
    sch = {"tx1": "dk1", "bg1": "lt1", "tx2": "dk2", "bg2": "lt2", **{k: v for k, v in f["cmap"].items() if k in ("tx1", "bg1", "tx2", "bg2")}}
    slots = {sch.get(k, k): v[2] for k, v in f["roles"].items()}
    for m in prs.slide_masters:
        part = _theme_part(m)
        part._blob = _slotted(part.blob, slots, f["wanted_fonts"])


def finish(out_path, template) -> None:
    """The template's own theme goes back into the file, and the colours the pages use are written as that theme's colours."""
    f = NOW["frame"]
    if not f:
        return
    from .common import open_pptx
    src = open_pptx(str(template))
    themes = {}
    from . import common
    prs = common.open_pptx(str(out_path))
    for a, b in zip(src.slide_masters, prs.slide_masters):
        themes[str(_theme_part(b).partname).lstrip("/")] = _theme_part(a).blob
    if f.get("wanted") or f.get("wanted_fonts"):                       # colours or fonts the user changed in Settings
        for k, blob in themes.items():
            themes[k] = _slotted(blob, f["wanted"], f["wanted_fonts"])
    tmp = Path(str(out_path) + ".tmp")
    with zipfile.ZipFile(out_path) as zi, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zo:
        for it in zi.infolist():
            d = zi.read(it.filename)
            if it.filename in themes:
                d = themes[it.filename]
            elif re.fullmatch(r"ppt/(slides/slide|charts/chart)[^/]*\.xml", it.filename):
                d = _recolour(_dim(d) if f.get("dark") else d, f["roles"])
            zo.writestr(it, d)
    tmp.replace(out_path)


_ALIAS = {"dk1": "tx1", "lt1": "bg1", "dk2": "tx2", "lt2": "bg2"}


def _dim(xml: bytes) -> bytes:
    """On a dark page the second text colour is a light one: a box filled with it was a white card on black. Its words
    take the text colour and the box the page's own tint."""
    x = etree.fromstring(xml)
    q = lambda el: _ALIAS.get(el.get("val"), el.get("val"))  # noqa: E731
    for sp in x.iter(f"{{{P}}}sp"):
        fill = sp.find(f"{{{P}}}spPr/{{{A}}}solidFill/{{{A}}}schemeClr")
        body = sp.find(f"{{{P}}}txBody")
        if fill is None or q(fill) != "tx2" or body is None or not "".join(body.itertext()).strip():
            continue
        words = [c for c in body.iter(f"{{{A}}}schemeClr") if q(c) == "bg1"]
        if words:
            fill.set("val", "bg2")
            for c in words:
                c.set("val", "tx1")
    return etree.tostring(x, xml_declaration=True, encoding="UTF-8", standalone=True)


def _recolour(xml: bytes, rs: dict) -> bytes:
    x = etree.fromstring(xml)
    for el in list(x.iter(f"{{{A}}}schemeClr")):
        v = _ALIAS.get(el.get("val"), el.get("val"))
        if v not in rs:
            continue
        name, mods, _ = rs[v]
        el.set("val", name)
        for i, (n, val) in enumerate(m for m in mods if not (m[0] == "lumOff" and m[1] == 0)):
            el.insert(i, etree.Element(f"{{{A}}}{n}", val=str(val)))
    return etree.tostring(x, xml_declaration=True, encoding="UTF-8", standalone=True)


# ------------------------------------------------------------------------------------------------ the renderer's grid
class on:
    """with on(template, brand, theme, slides): the renderer draws on the template's page when the brand asks for it
    (brand["client_frame"], from brand.render_kwargs); its own grid comes back after."""

    def __init__(self, template, brand=None, theme=None, slides=None, off=False):
        self.template = template if (brand or {}).get("client_frame") and not off else None
        self.wanted, self.slides = theme if isinstance(theme, dict) else None, slides or []

    def __enter__(self):
        from . import render as R
        self.saved = {k: getattr(R, k) for k in _GRID}
        self.before = NOW["frame"]
        f = read(self.template) if self.template else None
        NOW["frame"] = f
        if not f:
            return None
        diff = {k: v for k, v in (self.wanted or {}).items() if k in f["theme"] and "link" not in k.lower() and re.fullmatch(r"[0-9A-F]{6}", str(v)) and f["theme"][k] != v}
        fonts = (self.wanted or {}).get("fonts")
        f["wanted_fonts"] = {k: v for k, v in fonts.items() if v and v != f["fonts"].get(k)} if isinstance(fonts, dict) else {}
        f["wanted"] = diff
        f["roles"] = roles({**f["theme"], **diff}, f["cmap"])
        x0, y0, x1, y1 = f["body"]
        R.LEFT, R.RIGHT = x0, x1
        R.CW = (x1 - x0 - R.GUT * (R.COLS - 1)) / R.COLS
        R.SRC_Y = f["src_y"]
        R.FOOT_RULE_Y = R.SRC_Y - 0.02
        R.BODY_B = min(y1, R.FOOT_RULE_Y - 0.06)
        R.FOOTNOTE_Y = R.FOOT_RULE_Y - 0.4
        _top(R, y0)
        self._design()
        plan_titles(self.slides)
        return f

    @staticmethod
    def _design():
        import sys
        from . import render as R
        D = sys.modules.get("engines.forge.design")                    # its own copy of the body area
        if D is not None:
            D.BODY = (R.LEFT, R.BODY_Y, R.RIGHT, R.BODY_B)

    def __exit__(self, *a):
        from . import render as R
        for k, v in self.saved.items():
            setattr(R, k, v)
        self._design()
        NOW["frame"] = self.before


def _top(R, y: float) -> None:
    R.BODY_Y, R.TITLE_RULE_Y, R.SUB_Y = y, y - 0.13, y - 0.02


def layout_for(prs, s: dict):
    """The template's own layout for this page, or None without a client's template. A page with a subtitle starts its body one
    line lower: the subtitle is the body's first line."""
    from . import render as R
    f, arch = NOW["frame"], s.get("archetype")
    if not f:
        return None
    _top(R, f["body"][1] + (SUB_H if s.get("subtitle") else 0.0))
    name = {"cover": f["cover"], "end": f["closing"] or f["cover"], "section_divider": f["section"] or f["cover"],
            "appendix_divider": f["section"] or f["cover"]}.get(arch) or f["layout"]
    return next((x for x in _layouts(prs) if x.name == name), None) or _layouts(prs)[0]


# ------------------------------------------------------------------------------------------------ drawing
def _wraps(text: str, w: float, size: float, bold: bool) -> int:
    from . import render as R
    from .common import font_file, wrap_lines
    f = NOW["frame"] or {}                                             # the deck's one title size is planned before the
    face = ({**f.get("fonts", {}), **f.get("wanted_fonts", {})}).get("major") or R.FACE["head"]   # renderer has its faces
    return wrap_lines(text, max(0.5, w), size, font_file(face, bold, False, R.METRIC)[0], 0.95)


TITLE_MIN = 20                                  # rules.yaml text_fit.min_title_pt: the smallest a page's title is set


def title_words(template, brand=None, theme=None) -> int | None:
    """How many words of a title fit two lines of this template's own title box at a size close to its own (six sevenths,
    never under 20 pt). A narrow box holds 16 words, not the 24 of a full-width title: told late, every title went back
    to the writer. None without a client's template."""
    with on(template, brand, theme) as f:
        if not f:
            return None
        said = ("Revenue rose 12.4% to EUR 21.4M in the first half, but waiting times and late cancellations show that "
                "scheduling, not demand, is the limit on growth this year").split()
        z, w = max(TITLE_MIN, f["title_pt"] * 6 / 7), f["title"][2] - f["title"][0] - 0.2
        n = len(said)
        while n > 8 and _wraps(" ".join(said[:n]), w, z, f["title_bold"]) > 2:
            n -= 1
        return n


def _fit_size(text: str, box, size: float, bold: bool, most: int = 2, floor: float = 0.6,
              inset: float = 0.2) -> float:
    """The template's title size, or the next smaller one at which the words fit the box (at most `most` lines)."""
    w, h = box[2] - box[0] - inset, box[3] - box[1]
    z = size
    while z > max(14, size * floor):
        n = _wraps(text, w, z, bold)
        if n <= most and n * z * 1.2 / 72 <= h + 0.04:
            return z
        z -= 1
    return max(14, round(size * floor))


def _put(sh, text: str, size: float | None = None) -> None:
    """Words in a placeholder in the template's own type: a size is written only when the words need a smaller one."""
    tf = sh.text_frame
    tf.text = text
    if size:
        for p in tf.paragraphs:
            for r in p.runs:
                r.font.size = Pt(size)


def _inset(sh) -> float:
    b = sh._element.find(f".//{{{A}}}bodyPr")
    return (int(b.get("lIns", 91440)) + int(b.get("rIns", 91440))) / EMU if b is not None else 0.2


def title_text(s: dict) -> str:
    """The page's title as this template shows it: the message. "Topic | message" is meshpool's own grammar, not the client's;
    their page says its topic in the line over the title, where it has one."""
    from . import house as HS
    title = re.sub(r"\*\*|\^\w+", "", str(s.get("title") or "")).strip()
    topic, sep, msg = HS.split_topic(title)
    return msg if topic and (sep == "|" or topic.lower() == str(s.get("topic") or "").strip().lower()) else title


def two_lines(text: str, w: float, size: float, bold: bool) -> tuple[str, str]:
    """(line 1, line 2) for a title that leaves one or two words alone on its second line (three as measured: the
    viewer's face may fit one more on the first): broken where the lines are
    closest in width. (text, "") when it fits one line or already wraps evenly."""
    from . import render as R
    words = text.split()
    n = _wraps(text, w, size, bold)
    tail = len(words) - next((k for k in range(len(words) - 1, 0, -1) if _wraps(" ".join(words[:k]), w, size, bold) == 1), 0)
    near = n == 1 and _wraps(text, w * 0.95, size, bold) > 1      # the viewer's face may set a little wider
    if len(words) < 6 or not (near or n == 2 and tail <= 3):
        return text, ""
    best = None
    for k in range(2, len(words) - 1):
        one, two = " ".join(words[:k]), " ".join(words[k:])
        if _wraps(one, w * 0.97, size, bold) > 1 or _wraps(two, w * 0.97, size, bold) > 1:
            continue
        d = R._need_w(one, size, bold) - R._need_w(two, size, bold)
        d = abs(d) + (0.15 * -d if d < 0 else 0) - (0.25 * w if re.search(r"[:;,]$", one) else 0)
        if best is None or d < best[0]:
            best = (d, one, two)
    return best[1:] if best else (text, "")


def no_lone_word(text: str, w: float, size: float, bold: bool) -> tuple[str, str]:
    """two_lines, and the same care for the three lines a cover or a section page may take: with one word alone on the
    last line, that line takes its neighbours too."""
    first, second = two_lines(text, w, size, bold)
    words = text.split()
    n = _wraps(text, w, size, bold)
    if second or n < 3 or _wraps(" ".join(words[:-1]), w, size, bold) == n:
        return first, second
    for k in (3, 2, 4):
        one, two = " ".join(words[:-k]), " ".join(words[-k:])
        if _wraps(one, w, size, bold) == n - 1 and _wraps(two, w * 0.97, size, bold) == 1:
            return one, two
    return text, ""


def plan_titles(slides: list) -> None:
    """One title size for the whole deck: the template's, or the largest at which every title fits its place."""
    from . import render as R
    f = NOW["frame"]
    if not f:
        return
    sizes = [f["title_pt"]]
    for s in slides:
        if isinstance(s, dict) and s.get("archetype") not in R.DIVIDERS and s.get("title"):
            try:
                sizes.append(_fit_size(title_text(s), f["title"], f["title_pt"], f["title_bold"]))
            except Exception:                                          # noqa: BLE001 - an odd title is measured when drawn
                continue
    f["deck_pt"] = min(sizes)


def header(ctx, s, sl, n, title_w=None) -> None:
    from . import notes as NT
    from . import render as R
    f = NOW["frame"]
    t = sl.shapes.title
    title = title_text(s)
    w = f["title"][2] - f["title"][0] - _inset(t)
    size = min(f.get("deck_pt") or f["title_pt"], _fit_size(title, f["title"], f["title_pt"], f["title_bold"]))
    if _wraps(title, w, size, f["title_bold"]) > 2:
        short = R._short_title(title, w)
        if short:
            NT.qa(s, "title shortened to fit two lines; in full: " + title)
            title = short
        else:
            ctx.miss(n, "the title", max(3, len(title.split()) // 4))
    first, second = two_lines(title, w, size, f["title_bold"])
    _put(t, f"{first} \v{second}" if second else title, size if size < f["title_pt"] else None)
    ctx.track(n, s["title"], s.get("title_prov"))
    if f["crumb"] is not None:                                         # the template's own line over the title: the section
        ph = next((p for p in sl.placeholders if p.placeholder_format.idx == f["crumb"]), None)
        words = str(s.get("section") or s.get("topic") or "").strip()
        if ph is not None and words:
            ph.text_frame.text = words
    if s.get("subtitle"):
        sub = str(s["subtitle"])
        z = next((z for z in (16, 15, 14, 13, 12) if R._need([{"text": sub, "size": z}], (R.RIGHT - R.LEFT) * 0.95) <= z * 1.2 / 72 + 0.1), 12)
        R._write(R._box(sl, R.LEFT, f["body"][1] - 0.02, R.RIGHT - R.LEFT, SUB_H - 0.04, "role_subtitle_Subtitle", R.MSO_ANCHOR.TOP),
                 [{"text": sub, "size": z, "numbers": False, "accent": False}])


def footer(ctx, s, sl, n) -> None:
    """The page's notes and source line, and the template's own footer text and page number."""
    from . import render as R
    R._notes_and_source(ctx, s, sl, n)
    for sh in list(sl.shapes):
        if sh.name == "SourceRule":                                    # the template draws its own lines
            sh._element.getparent().remove(sh._element)
        elif sh.name == "Source":
            sh.height = int(0.3 * EMU)
    f = NOW["frame"]
    marks = [str(x) for x in (getattr(ctx, "stamps", None) or [])]
    if marks:                                                          # "Preliminary": at the right end of the source line
        w = 0.15 + R._need_w("  |  ".join(marks), R.T["tag"], True)
        R._write(R._box(sl, R.RIGHT - w, R.SRC_Y, w, 0.2, "ov_Tag0"),
                 [{"text": "  |  ".join(marks), "size": R.T["tag"], "bold": True, "numbers": False, "align": R.PP_ALIGN.RIGHT}])
    foot_placeholders(sl, f.get("foot_text"))


def _room_below(sl, lay, sh) -> None:
    """A subtitle of two lines and a date in a place made for two lines: the place grows down over the free space under
    it, in the template's own type, never onto its artwork or another placeholder."""
    b = _box(sh)
    if not b:
        return
    ph = sh.placeholder_format
    src = next((p for p in lay.placeholders if p.placeholder_format.idx == ph.idx), None)
    got = _style(lay.slide_master._element, f"{qn('p:txStyles')}/{qn('p:bodyStyle')}/{qn('a:lvl1pPr')}/{qn('a:defRPr')}")
    if src is not None:
        got.update(_style(src._element, f"{qn('p:txBody')}/{qn('a:lstStyle')}/{qn('a:lvl1pPr')}/{qn('a:defRPr')}"))
    z = int(got.get("sz") or 1800) / 100
    paras = [p.text for p in sh.text_frame.paragraphs if p.text.strip()]
    lines = sum(_wraps(t, b[2] - b[0] - _inset(sh), z, False) for t in paras)
    need = lines * z * 1.2 / 72 + 0.12 * len(paras) + 0.1
    if need <= b[3] - b[1]:
        return
    others = [o for _, o in artwork(lay.part.package.presentation_part.presentation, lay)] + [o for p in sl.placeholders if p.shape_id != sh.shape_id and (o := _box(p))]
    H = (NOW["frame"] or {}).get("size", (0, 7.5))[1]
    end = min([o[1] for o in others if o[1] >= b[3] - 0.05 and o[0] < b[2] and o[2] > b[0]] + [H - 0.3]) - 0.1
    if end > b[3]:
        x, y, w = sh.left, sh.top, sh.width
        sh.left, sh.top, sh.width, sh.height = x, y, w, int((min(end, b[1] + need) - b[1]) * EMU)


def _said_by_master(lay) -> bool:
    """Whether the master or the layout itself prints a confidentiality tag on the page."""
    return any(not sh.is_placeholder and sh.has_text_frame and re.search(r"(?i)confidential|private", sh.text_frame.text or "")
               for part in (lay.slide_master, lay) for sh in part.shapes)


def _once(words: str, lay) -> str:
    """The footer's words without the confidentiality words that the master prints beside them: the page said
    "Strictly confidential" twice."""
    if not re.search(r"(?i)confidential|private", words) or not _said_by_master(lay):
        return words
    return "  |  ".join(w.strip() for w in re.split(r"\s*[|\u00b7\u2022]\s*|\s+[-\u2013\u2014]\s+", words)
                        if w.strip() and not re.search(r"(?i)confidential|private", w))


def foot_placeholders(sl, text: str | None = None) -> None:
    """The layout's footer text and page number, shown on the page the way PowerPoint's Insert > Header and Footer does."""
    have = {_kind(p) for p in sl.placeholders}
    for ph in sl.slide_layout.placeholders:
        k = _kind(ph)
        if k not in ("ftr", "sldNum") or k in have:
            continue
        words = ph.text_frame.text.strip() if ph.has_text_frame else ""
        shown = _once(text or words, sl.slide_layout) if k == "ftr" else words
        if k == "ftr" and not shown:
            continue
        el = copy.deepcopy(ph._element)
        sp = el.find(f"{{{P}}}spPr")
        for c in list(sp):                                             # place, fill and type stay the layout's
            sp.remove(c)
        ls = el.find(f"{{{P}}}txBody/{{{A}}}lstStyle")
        for c in list(ls) if ls is not None else []:
            ls.remove(c)
        bp = el.find(f"{{{P}}}txBody/{{{A}}}bodyPr")
        if bp is not None:
            bp.attrib.clear()
            for c in list(bp):
                bp.remove(c)
        ids = [int(e.get("id")) for e in sl._element.iter(f"{{{P}}}cNvPr") if str(e.get("id", "")).isdigit()]
        el.find(f".//{{{P}}}cNvPr").set("id", str(max(ids, default=1) + 1))
        sl.shapes._spTree.append(el)
        if k == "ftr" and shown != words:
            next(p for p in sl.placeholders if _kind(p) == "ftr").text_frame.text = shown


def big_page(ctx, s, sl, n) -> None:
    """A cover, a section page or a closing page: the template's layout with its words in, and nothing else."""
    lay = sl.slide_layout
    clean = lambda x: re.sub(r"\*\*|\^\w+", "", str(x or "")).strip()   # noqa: E731
    title = clean(title_text(s))                                   # "Decision | Approve it": the label is ours, not theirs
    arch = s.get("archetype")
    if arch == "cover":
        sl._element.cSld.set("name", "ov_cover")                       # the template's own cover (template_ends.py)
    elif arch == "end":
        sl._element.cSld.set("name", "ov_closing")
    t = sl.shapes.title
    pt, bold = title_type(lay)
    rest = sorted((p for p in sl.placeholders if _kind(p) in ("subTitle", "body", "obj") and p.has_text_frame), key=lambda p: (_kind(p) != "subTitle", p.top or 0))
    if t is None and rest:
        t = rest.pop(0)
        pt = 28
    if t is not None:
        b = _box(t)
        z = _fit_size(title, b, pt, bold, most=3 if b[3] - b[1] > 1.2 else 2)
        first, second = no_lone_word(title, b[2] - b[0] - _inset(t), z, bold)
        _put(t, f"{first} \v{second}" if second else title, z if z < pt else None)
        ctx.track(n, title, s.get("title_prov"))
    if arch in ("section_divider", "appendix_divider"):
        no = str(s.get("_section") or "").split(" | ")[0]
        claim = next((sec.get("detail") for sec in (s.get("sections") or getattr(ctx, "sections", None) or [])
                      if str(sec.get("no")) == no and sec.get("detail")), "")
        words = [clean(s.get("subtitle") or claim)]
    else:
        words = [clean(s.get("subtitle")), clean(s.get("date"))]
    words = [w for w in words if w]
    if rest and words:
        _put(rest[0], "\n".join(words))
        if len(rest) > 1 and len(words) > 1 and (_box(rest[1]) or (0, 0, 0, 9))[3] - (_box(rest[1]) or (0, 0, 0, 0))[1] < 0.8:
            _put(rest[0], words[0])                                    # a line of its own for the date
            _put(rest[1], words[1])
        else:
            _room_below(sl, lay, rest[0])
        ctx.track(n, words[0], s.get("subtitle_prov") or s.get("title_prov"))
