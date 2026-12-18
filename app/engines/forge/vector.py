"""SVG drawings as native PowerPoint shapes: an icon (or any small vector drawing) becomes one shape with custom
geometry (a:custGeom), stroked or filled in a theme colour. No picture part, so the deck has zero images, and the icon
is editable and recolours with the theme (Design > Variants) like every other shape.

Supported SVG: path (M L H V C S Q T A Z, absolute and relative), circle, ellipse, rect (with rx/ry), line, polyline,
polygon, g, and transform (matrix, translate, scale, rotate). Arcs and circles become cubic Bezier curves, so any
reader (PowerPoint, LibreOffice, Keynote, Google Slides) draws the same shape. Fill rules: subpaths in one filled path
are drawn with PowerPoint's alternate rule, which matches SVG evenodd and, for the icon sets Forge bundles, nonzero.
"""
from __future__ import annotations

import math
import re

from lxml import etree
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

SVG_NS = "{http://www.w3.org/2000/svg}"
UNITS = 10000                       # path coordinate space per viewBox side (integers in DrawingML)
_NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_CMD = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


# ------------------------------------------------------------------ geometry
def _mul(a, b):
    """3x2 affine matrices as (a, b, c, d, e, f): x' = a x + c y + e, y' = b x + d y + f."""
    return (a[0] * b[0] + a[2] * b[1], a[1] * b[0] + a[3] * b[1], a[0] * b[2] + a[2] * b[3],
            a[1] * b[2] + a[3] * b[3], a[0] * b[4] + a[2] * b[5] + a[4], a[1] * b[4] + a[3] * b[5] + a[5])


def _apply(m, p):
    return (m[0] * p[0] + m[2] * p[1] + m[4], m[1] * p[0] + m[3] * p[1] + m[5])


def parse_transform(t: str | None):
    m = (1, 0, 0, 1, 0, 0)
    for name, args in re.findall(r"(\w+)\s*\(([^)]*)\)", t or ""):
        v = [float(x) for x in _NUM.findall(args)]
        if name == "matrix" and len(v) == 6:
            n = tuple(v)
        elif name == "translate":
            n = (1, 0, 0, 1, v[0], v[1] if len(v) > 1 else 0)
        elif name == "scale":
            n = (v[0], 0, 0, v[1] if len(v) > 1 else v[0], 0, 0)
        elif name == "rotate":
            a = math.radians(v[0])
            r = (math.cos(a), math.sin(a), -math.sin(a), math.cos(a), 0, 0)
            if len(v) == 3:
                r = _mul(_mul((1, 0, 0, 1, v[1], v[2]), r), (1, 0, 0, 1, -v[1], -v[2]))
            n = r
        else:
            continue
        m = _mul(m, n)
    return m


def _arc(p0, rx, ry, phi, large, sweep, p1):
    """SVG elliptical arc -> cubic Bezier segments [(c1, c2, end), ...] (the W3C endpoint-to-centre conversion)."""
    if rx == 0 or ry == 0 or p0 == p1:
        return [(p0, p1, p1)]
    rx, ry = abs(rx), abs(ry)
    cp, sp = math.cos(math.radians(phi)), math.sin(math.radians(phi))
    dx, dy = (p0[0] - p1[0]) / 2, (p0[1] - p1[1]) / 2
    x1, y1 = cp * dx + sp * dy, -sp * dx + cp * dy
    lam = x1 * x1 / (rx * rx) + y1 * y1 / (ry * ry)
    if lam > 1:
        rx, ry = rx * math.sqrt(lam), ry * math.sqrt(lam)
    num = rx * rx * ry * ry - rx * rx * y1 * y1 - ry * ry * x1 * x1
    den = rx * rx * y1 * y1 + ry * ry * x1 * x1
    co = math.sqrt(max(0.0, num / den)) if den else 0.0
    if large == sweep:
        co = -co
    cx1, cy1 = co * rx * y1 / ry, -co * ry * x1 / rx
    cx = cp * cx1 - sp * cy1 + (p0[0] + p1[0]) / 2
    cy = sp * cx1 + cp * cy1 + (p0[1] + p1[1]) / 2

    def ang(u, v):
        a = math.atan2(u[0] * v[1] - u[1] * v[0], u[0] * v[0] + u[1] * v[1])
        return a
    t1 = ang((1, 0), ((x1 - cx1) / rx, (y1 - cy1) / ry))
    dt = ang(((x1 - cx1) / rx, (y1 - cy1) / ry), ((-x1 - cx1) / rx, (-y1 - cy1) / ry))
    if not sweep and dt > 0:
        dt -= 2 * math.pi
    elif sweep and dt < 0:
        dt += 2 * math.pi
    n = max(1, math.ceil(abs(dt) / (math.pi / 2) - 1e-9))
    d = dt / n
    k = 4 / 3 * math.tan(d / 4)

    def pt(t):
        x, y = rx * math.cos(t), ry * math.sin(t)
        return (cp * x - sp * y + cx, sp * x + cp * y + cy)

    def dpt(t):
        x, y = -rx * math.sin(t), ry * math.cos(t)
        return (cp * x - sp * y, sp * x + cp * y)
    out = []
    for i in range(n):
        a, b = t1 + i * d, t1 + (i + 1) * d
        pa, pb, da, db = pt(a), pt(b), dpt(a), dpt(b)
        out.append(((pa[0] + k * da[0], pa[1] + k * da[1]), (pb[0] - k * db[0], pb[1] - k * db[1]),
                    p1 if i == n - 1 else pb))
    return out


def parse_path(d: str) -> list[list]:
    """SVG path data -> subpaths, each [("M", p), ("L", p), ("C", c1, c2, p), ("Z",)] in absolute coordinates."""
    toks = _CMD.findall(d or "")
    subs: list[list] = []
    cur = None
    pos = start = (0.0, 0.0)
    last_c = last_q = None
    cmd = None
    i = 0

    def num():
        nonlocal i
        v = float(toks[i])
        i += 1
        return v

    def flag():
        """An arc flag is one character: "011" packs two flags and a number (compact SVG, e.g. Simple Icons)."""
        nonlocal i
        t = toks[i]
        if len(t) > 1 and t[0] in "01":
            toks[i] = t[1:]
            return int(t[0])
        i += 1
        return int(float(t))
    while i < len(toks):
        if re.fullmatch(r"[A-Za-z]", toks[i]):
            cmd = toks[i]
            i += 1
            if cmd in "Zz":
                if cur is not None:
                    cur.append(("Z",))
                pos = start
                last_c = last_q = None
                continue
        if cmd is None:
            break
        rel = cmd.islower()
        C = cmd.upper()
        ox, oy = pos if rel else (0.0, 0.0)
        if C == "M":
            pos = (ox + num(), oy + num())
            start = pos
            cur = [("M", pos)]
            subs.append(cur)
            cmd = "l" if rel else "L"              # further pairs are line-tos
            last_c = last_q = None
        elif C in "LHV":
            if C == "L":
                p = (ox + num(), oy + num())
            elif C == "H":
                p = ((pos[0] if rel else 0) + num(), pos[1])
            else:
                p = (pos[0], (pos[1] if rel else 0) + num())
            if cur is None:
                cur = [("M", pos)]
                subs.append(cur)
            cur.append(("L", p))
            pos = p
            last_c = last_q = None
        elif C in "CS":
            if C == "C":
                c1 = (ox + num(), oy + num())
            else:
                c1 = (2 * pos[0] - last_c[0], 2 * pos[1] - last_c[1]) if last_c else pos
            c2 = (ox + num(), oy + num())
            p = (ox + num(), oy + num())
            cur.append(("C", c1, c2, p))
            last_c, last_q, pos = c2, None, p
        elif C in "QT":
            if C == "Q":
                q = (ox + num(), oy + num())
            else:
                q = (2 * pos[0] - last_q[0], 2 * pos[1] - last_q[1]) if last_q else pos
            p = (ox + num(), oy + num())
            c1 = (pos[0] + 2 / 3 * (q[0] - pos[0]), pos[1] + 2 / 3 * (q[1] - pos[1]))
            c2 = (p[0] + 2 / 3 * (q[0] - p[0]), p[1] + 2 / 3 * (q[1] - p[1]))
            cur.append(("C", c1, c2, p))
            last_q, last_c, pos = q, None, p
        elif C == "A":
            rx, ry, phi = num(), num(), num()
            large, sweep = flag(), flag()
            p = (ox + num(), oy + num())
            for c1, c2, e in _arc(pos, rx, ry, phi, large, sweep, p):
                cur.append(("C", c1, c2, e))
            pos = p
            last_c = last_q = None
        else:
            break
    return [s for s in subs if len(s) > 1]


def _ellipse(cx, cy, rx, ry) -> list:
    k = 0.5522847498
    return [("M", (cx + rx, cy)),
            ("C", (cx + rx, cy + k * ry), (cx + k * rx, cy + ry), (cx, cy + ry)),
            ("C", (cx - k * rx, cy + ry), (cx - rx, cy + k * ry), (cx - rx, cy)),
            ("C", (cx - rx, cy - k * ry), (cx - k * rx, cy - ry), (cx, cy - ry)),
            ("C", (cx + k * rx, cy - ry), (cx + rx, cy - k * ry), (cx + rx, cy)), ("Z",)]


def _rect(x, y, w, h, rx, ry) -> list:
    if not rx and not ry:
        return [("M", (x, y)), ("L", (x + w, y)), ("L", (x + w, y + h)), ("L", (x, y + h)), ("Z",)]
    rx, ry = min(rx or ry, w / 2), min(ry or rx, h / 2)
    d = f"M{x + rx},{y} H{x + w - rx} A{rx},{ry} 0 0 1 {x + w},{y + ry} V{y + h - ry} A{rx},{ry} 0 0 1 {x + w - rx},{y + h}" \
        f" H{x + rx} A{rx},{ry} 0 0 1 {x},{y + h - ry} V{y + ry} A{rx},{ry} 0 0 1 {x + rx},{y} Z"
    return parse_path(d)[0]


def _f(el, k, default=0.0) -> float:
    v = el.get(k)
    try:
        return float(_NUM.match(v).group()) if v is not None else default
    except (AttributeError, ValueError):
        return default


def parse_svg(svg: str) -> dict:
    """{"box": (x, y, w, h), "paths": [{"subs", "fill", "stroke", "width", "cap", "join"}]} with the transforms
    applied. "fill"/"stroke" are booleans: what the drawing paints (currentColor or any colour counts, none does not)."""
    root = etree.fromstring(re.sub(r"<\?xml[^>]*>", "", svg).strip().encode())
    classes: dict[str, dict] = {}                      # simple CSS: .cls-1{fill:#1434cb;stroke:none}
    for st_el in root.iter(SVG_NS + "style"):
        for sel, body in re.findall(r"([^{}]+)\{([^}]*)\}", st_el.text or ""):
            decl = {k.strip(): v.strip() for k, v in (d.split(":", 1) for d in body.split(";") if ":" in d)}
            for c in re.findall(r"\.([\w-]+)", sel):
                classes.setdefault(c, {}).update(decl)
    grads: dict[str, str] = {}                          # gradient id -> its first stop colour (no gradients: P9)
    for g in root.iter(SVG_NS + "linearGradient", SVG_NS + "radialGradient"):
        stop = g.find(SVG_NS + "stop")
        if stop is not None:
            col = stop.get("stop-color") or dict(d.split(":", 1) for d in (stop.get("style") or "").split(";")
                                                 if ":" in d).get("stop-color")
            if col:
                grads[g.get("id")] = col.strip()
    vb = [float(x) for x in _NUM.findall(root.get("viewBox") or "")] or [0, 0, _f(root, "width", 24),
                                                                         _f(root, "height", 24)]
    out = []

    def style(el, inh):
        st = dict(inh)
        for c in (el.get("class") or "").split():
            st.update(classes.get(c, {}))
        for k in ("fill", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin", "fill-rule", "opacity"):
            if el.get(k) is not None:
                st[k] = el.get(k)
        for decl in (el.get("style") or "").split(";"):
            if ":" in decl:
                k, v = decl.split(":", 1)
                st[k.strip()] = v.strip()
        return st

    def walk(el, m, inh):
        tag = el.tag.replace(SVG_NS, "") if isinstance(el.tag, str) else ""
        if tag in ("defs", "clipPath", "mask", "title", "desc", "style", "linearGradient", "radialGradient"):
            return
        st = style(el, inh)
        m = _mul(m, parse_transform(el.get("transform")))
        subs = None
        if tag == "path":
            subs = parse_path(el.get("d", ""))
        elif tag == "circle":
            r = _f(el, "r")
            subs = [_ellipse(_f(el, "cx"), _f(el, "cy"), r, r)] if r > 0 else None
        elif tag == "ellipse":
            subs = [_ellipse(_f(el, "cx"), _f(el, "cy"), _f(el, "rx"), _f(el, "ry"))]
        elif tag == "rect":
            w, h = _f(el, "width"), _f(el, "height")
            subs = [_rect(_f(el, "x"), _f(el, "y"), w, h, _f(el, "rx"), _f(el, "ry"))] if w > 0 and h > 0 else None
        elif tag == "line":
            subs = [[("M", (_f(el, "x1"), _f(el, "y1"))), ("L", (_f(el, "x2"), _f(el, "y2")))]]
        elif tag in ("polyline", "polygon"):
            pts = [float(x) for x in _NUM.findall(el.get("points", ""))]
            pp = list(zip(pts[::2], pts[1::2]))
            if len(pp) >= 2:
                subs = [[("M", pp[0])] + [("L", p) for p in pp[1:]] + ([("Z",)] if tag == "polygon" else [])]
        if subs:
            def tr(seg):
                return (seg[0],) + tuple(_apply(m, p) for p in seg[1:])
            sc = math.sqrt(abs(m[0] * m[3] - m[1] * m[2])) or 1.0
            fill, stroke = st.get("fill", "black"), st.get("stroke", "none")
            if float(st.get("opacity", 1) or 1) > 0:
                def colour(v):
                    m = re.match(r"url\(#([^)]+)\)", v or "")
                    return grads.get(m.group(1), "#000000") if m else v
                out.append({"subs": [[tr(s) for s in sub] for sub in subs],
                            "fill": fill not in ("none", "transparent"),
                            "stroke": stroke not in ("none", "transparent"),
                            "fill_val": colour(fill), "stroke_val": colour(stroke),
                            "width": float(_NUM.match(str(st.get("stroke-width", "1"))).group()) * sc,
                            "cap": st.get("stroke-linecap", "butt"), "join": st.get("stroke-linejoin", "miter")})
        for ch in el:
            walk(ch, m, st)

    walk(root, (1, 0, 0, 1, 0, 0), {})
    return {"box": tuple(vb[:4]), "paths": out}


# ------------------------------------------------------------------ DrawingML
def _pt(p, box, W, H):
    x, y, w, h = box
    return (int(round((p[0] - x) / w * W)), int(round((p[1] - y) / h * H)))


def tight_box(d: dict) -> tuple:
    """The drawing's own bounds (control points included), for marks drawn small inside a square canvas."""
    pts = [q for p in d["paths"] for sub in p["subs"] for seg in sub for q in seg[1:]]
    if not pts:
        return d["box"]
    x0, y0 = min(p[0] for p in pts), min(p[1] for p in pts)
    x1, y1 = max(p[0] for p in pts), max(p[1] for p in pts)
    return (x0, y0, max(x1 - x0, 1e-6), max(y1 - y0, 1e-6))


BADGE_GLYPH = 0.56                  # the line glyph's share of its badge's diameter


def add_svg(sl, svg: str, x: float, y: float, w: float, h: float, name: str, theme_color, alt: str = "",
            stroke_scale: float = 1.0, min_stroke_pt: float = 0.5, tight: bool = False, badge=None):
    """Draw an SVG as one native shape at (x, y, w, h) inches in a theme colour. Stroked paths keep their stroke width
    (scaled to the drawn size, times stroke_scale); filled paths are filled. Returns the shape, or None when the SVG
    has nothing drawable.

    badge (a theme colour, 0.0.41): a line icon drawn as a consulting badge, one shape still: a filled circle the size
    of the box in that colour, the glyph centred in it at BADGE_GLYPH of its diameter, stroked in theme_color. Only
    for line icons (no filled path): a solid glyph would vanish into its own disc, so it is drawn plain."""
    d = parse_svg(svg)
    paths = [p for p in d["paths"] if p["fill"] or p["stroke"]]
    if not paths:
        return None
    if badge is not None and all(p["stroke"] for p in paths):
        paths = [dict(p, fill=False) for p in paths]   # a dot both filled and stroked (Lucide's tag hole) reads the
                                                       # same as a stroked ring at icon size: white in the disc
    if badge is not None and (any(p["fill"] for p in paths) or not any(p["stroke"] for p in paths)):
        theme_color, badge = badge, None               # a solid glyph: drawn plain, in the badge's colour (in the
                                                       # glyph's white it vanished on the page)
    box = tight_box(d) if tight else d["box"]
    W = H = UNITS
    if box[2] != box[3]:                               # keep the aspect: the longer side gets UNITS
        W, H = (UNITS, int(UNITS * box[3] / box[2])) if box[2] > box[3] else (int(UNITS * box[2] / box[3]), UNITS)
    shp = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    shp.name = name
    sp = shp._element
    if alt:
        sp.find(qn("p:nvSpPr")).find(qn("p:cNvPr")).set("descr", alt)
    for el in list(sp):                                # no style: theme colours set below, nothing inherited
        if el.tag == qn("p:style"):
            sp.remove(el)
    spPr = sp.find(qn("p:spPr"))
    prst = spPr.find(qn("a:prstGeom"))
    geom = etree.SubElement(spPr, qn("a:custGeom"))
    prst.addprevious(geom)
    spPr.remove(prst)
    for t in ("avLst", "gdLst", "ahLst", "cxnLst"):
        etree.SubElement(geom, qn(f"a:{t}"))
    rect = etree.SubElement(geom, qn("a:rect"), l="l", t="t", r="r", b="b")
    del rect
    lst = etree.SubElement(geom, qn("a:pathLst"))
    stroked = [p for p in paths if p["stroke"]]
    filled = any(p["fill"] for p in paths)
    sc = 1.0
    if badge is not None:                              # the disc: four quarter arcs, filled, never stroked
        U, k = UNITS, 0.5523 * UNITS / 2
        c = etree.SubElement(lst, qn("a:path"), w=str(U), h=str(U), stroke="0")
        r, m = U / 2, U / 2
        pts = [((m, 0),), ((m + k, 0), (U, m - k), (U, m)), ((U, m + k), (m + k, U), (m, U)),
               ((m - k, U), (0, m + k), (0, m)), ((0, m - k), (m - k, 0), (m, 0))]
        mv = etree.SubElement(c, qn("a:moveTo"))
        etree.SubElement(mv, qn("a:pt"), x=str(int(pts[0][0][0])), y=str(int(pts[0][0][1])))
        for seg in pts[1:]:
            cb = etree.SubElement(c, qn("a:cubicBezTo"))
            for q in seg:
                etree.SubElement(cb, qn("a:pt"), x=str(int(q[0])), y=str(int(q[1])))
        etree.SubElement(c, qn("a:close"))
        del r
        sc = BADGE_GLYPH
        # the glyph in its own coordinate space, 1/sc as large, offset so it sits centred in the disc (the disc is
        # square; a glyph wider than tall keeps its aspect inside it)
        side = max(W, H)
        PW, PH = int(round(side / sc)), int(round(side / sc))
        ox, oy = (PW - W) // 2, (PH - H) // 2
    for p in paths:
        if badge is not None:
            pa = etree.SubElement(lst, qn("a:path"), w=str(PW), h=str(PH))
        else:
            pa = etree.SubElement(lst, qn("a:path"), w=str(W), h=str(H))
        if not p["fill"]:
            pa.set("fill", "none")
        if not p["stroke"]:
            pa.set("stroke", "0")
        off = (ox, oy) if badge is not None else (0, 0)
        P_ = lambda q: tuple(str(v + o) for v, o in zip(_pt(q, box, W, H), off))   # noqa: E731
        for sub in p["subs"]:
            for seg in sub:
                if seg[0] == "M":
                    m = etree.SubElement(pa, qn("a:moveTo"))
                    etree.SubElement(m, qn("a:pt"), dict(zip(("x", "y"), P_(seg[1]))))
                elif seg[0] == "L":
                    m = etree.SubElement(pa, qn("a:lnTo"))
                    etree.SubElement(m, qn("a:pt"), dict(zip(("x", "y"), P_(seg[1]))))
                elif seg[0] == "C":
                    m = etree.SubElement(pa, qn("a:cubicBezTo"))
                    for q in seg[1:]:
                        etree.SubElement(m, qn("a:pt"), dict(zip(("x", "y"), P_(q))))
                else:
                    etree.SubElement(pa, qn("a:close"))
    if badge is not None:
        shp.fill.solid()
        shp.fill.fore_color.theme_color = badge
    elif filled:
        shp.fill.solid()
        shp.fill.fore_color.theme_color = theme_color
    else:
        shp.fill.background()
    if stroked:
        sw = max(p["width"] for p in stroked)
        size_in = max(w, h) * max(W, H) / UNITS * sc
        pt = max(min_stroke_pt, sw / max(box[2], box[3]) * size_in * 72 * stroke_scale * (1.25 if badge is not None else 1))
        shp.line.color.theme_color = theme_color
        shp.line.width = Pt(pt)
        ln = shp.line._get_or_add_ln()
        cap = {"round": "rnd", "square": "sq"}.get(stroked[0]["cap"], "flat")
        ln.set("cap", cap)
        join = stroked[0]["join"]
        for t in ("a:round", "a:bevel", "a:miter"):
            for old in ln.findall(qn(t)):
                ln.remove(old)
        etree.SubElement(ln, qn("a:round" if join == "round" else ("a:bevel" if join == "bevel" else "a:miter")))
    else:
        shp.line.fill.background()
    tf = shp.text_frame
    tf.text = ""
    return shp


def emu_in(v) -> float:
    return Emu(v).inches


# ------------------------------------------------------------------ logos in their own colours
_NAMED = {"black": "000000", "white": "FFFFFF", "red": "FF0000", "green": "008000", "blue": "0000FF",
          "yellow": "FFFF00", "orange": "FFA500", "gray": "808080", "grey": "808080", "currentcolor": "000000"}


def hex_colour(v) -> str | None:
    """'#1434cb', '#fff', 'rgb(20,52,203)', 'black' -> '1434CB' (None for none/transparent/unknown)."""
    v = (v or "").strip().lower()
    if v in ("", "none", "transparent"):
        return None
    if v in _NAMED:
        return _NAMED[v]
    m = re.fullmatch(r"#([0-9a-f]{3}|[0-9a-f]{6})", v)
    if m:
        h = m.group(1)
        return (h if len(h) == 6 else "".join(c * 2 for c in h)).upper()
    m = re.match(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", v)
    if m:
        return "".join(f"{min(255, int(x)):02X}" for x in m.groups())
    return None


def _geometry(shp, paths, box, W, H):
    """Write the paths into the shape as custom geometry (the shape's own fill and line are set by the caller)."""
    sp = shp._element
    spPr = sp.find(qn("p:spPr"))
    prst = spPr.find(qn("a:prstGeom"))
    geom = etree.SubElement(spPr, qn("a:custGeom"))
    prst.addprevious(geom)
    spPr.remove(prst)
    for t in ("avLst", "gdLst", "ahLst", "cxnLst"):
        etree.SubElement(geom, qn(f"a:{t}"))
    etree.SubElement(geom, qn("a:rect"), l="l", t="t", r="r", b="b")
    lst = etree.SubElement(geom, qn("a:pathLst"))
    for p in paths:
        pa = etree.SubElement(lst, qn("a:path"), w=str(W), h=str(H))
        if not p["fill"]:
            pa.set("fill", "none")
        if not p["stroke"]:
            pa.set("stroke", "0")
        for sub in p["subs"]:
            for seg in sub:
                tag = {"M": "a:moveTo", "L": "a:lnTo", "C": "a:cubicBezTo"}.get(seg[0])
                if tag is None:
                    etree.SubElement(pa, qn("a:close"))
                    continue
                m = etree.SubElement(pa, qn(tag))
                for q in seg[1:]:
                    etree.SubElement(m, qn("a:pt"), dict(zip(("x", "y"), map(str, _pt(q, box, W, H)))))


def add_svg_colors(sl, svg: str, x: float, y: float, w: float, h: float, name: str, alt: str):
    """A logo in its own colours: one native shape per colour, grouped (one level, P17), each the size of the whole
    drawing so the parts line up; colours written as they are (srgbClr) and the group tagged alt "logo:<company>",
    which P6 counts apart. Gradients use their first colour (P9). None when nothing is drawable."""
    from pptx.dml.color import RGBColor
    d = parse_svg(svg)
    paths = [p for p in d["paths"] if p["fill"] or p["stroke"]]
    if not paths:
        return None
    box = tight_box(d)
    W, H = UNITS, UNITS
    if box[2] != box[3]:
        W, H = (UNITS, int(UNITS * box[3] / box[2])) if box[2] > box[3] else (int(UNITS * box[2] / box[3]), UNITS)
    groups: dict[tuple, list] = {}
    for p in paths:
        key = (hex_colour(p["fill_val"]) if p["fill"] else None,
               hex_colour(p["stroke_val"]) if p["stroke"] else None, round(p["width"], 2) if p["stroke"] else 0)
        if key[0] is None and key[1] is None:
            key = ("000000", None, 0)
        groups.setdefault(key, []).append(p)
    grp = sl.shapes.add_group_shape()
    grp.name = name
    grp._element.find(qn("p:nvGrpSpPr")).find(qn("p:cNvPr")).set("descr", alt)
    size_in = max(w, h) * max(W, H) / UNITS
    for k, ((fill, line, width), ps) in enumerate(groups.items()):
        shp = grp.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
        shp.name = f"{name}_{k + 1}"
        shp._element.find(qn("p:nvSpPr")).find(qn("p:cNvPr")).set("descr", alt)
        for el in list(shp._element):
            if el.tag == qn("p:style"):
                shp._element.remove(el)
        _geometry(shp, ps, box, W, H)
        if fill:
            shp.fill.solid()
            shp.fill.fore_color.rgb = RGBColor.from_string(fill)
        else:
            shp.fill.background()
        if line:
            shp.line.color.rgb = RGBColor.from_string(line)
            shp.line.width = Pt(max(0.5, width / max(box[2], box[3]) * size_in * 72))
        else:
            shp.line.fill.background()
    return grp
