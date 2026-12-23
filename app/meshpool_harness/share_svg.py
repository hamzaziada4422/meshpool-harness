"""Drawings and formulas for an exported file, taken apart and built again from an allow list.

The page draws them (Mermaid and KaTeX, bundled with it) from what a reply says, and a reply is not trusted: only shapes,
words and plain looks go on. No script, no address, no style that reaches outside the drawing."""
from __future__ import annotations

import re

from lxml import etree

SVG = "http://www.w3.org/2000/svg"
MATHML = "http://www.w3.org/1998/Math/MathML"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
MAX_CHARS, MAX_DEPTH = 6_000_000, 90
_SHAPES = {"svg", "g", "defs", "marker", "path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "text", "tspan", "title",
           "desc", "linearGradient", "radialGradient", "stop", "clipPath", "mask", "pattern", "symbol", "use", "style"}
_LOOKS = {
    "class", "id", "d", "x", "y", "x1", "y1", "x2", "y2", "cx", "cy", "r", "rx", "ry", "fx", "fy", "dx", "dy", "width", "height",
    "points", "transform", "viewBox", "preserveAspectRatio", "refX", "refY", "markerWidth", "markerHeight", "markerUnits", "orient",
    "offset", "gradientUnits", "gradientTransform", "patternUnits", "patternContentUnits", "patternTransform", "clipPathUnits",
    "maskUnits", "textLength", "lengthAdjust", "rotate", "pathLength", "style", "fill", "fill-opacity", "fill-rule", "stroke",
    "stroke-width", "stroke-dasharray", "stroke-dashoffset", "stroke-linecap", "stroke-linejoin", "stroke-miterlimit", "stroke-opacity",
    "opacity", "color", "stop-color", "stop-opacity", "marker-start", "marker-mid", "marker-end", "clip-path", "clip-rule", "mask",
    "font-family", "font-size", "font-weight", "font-style", "text-anchor", "text-decoration", "dominant-baseline", "alignment-baseline",
    "baseline-shift", "letter-spacing", "word-spacing", "direction", "visibility", "display", "overflow", "paint-order", "role"}
_CSS_NO = re.compile(r"url\(\s*(?![\"']?#)|expression|javascript:|@|\\|<|(?:^|;)\s*(?:position|behavior|-moz-binding|content)\s*:", re.I)
_MATH = {"math", "mrow", "mi", "mn", "mo", "mtext", "ms", "mspace", "mfrac", "msqrt", "mroot", "msub", "msup", "msubsup", "munder",
         "mover", "munderover", "mtable", "mtr", "mlabeledtr", "mtd", "mstyle", "mpadded", "mphantom", "menclose", "mmultiscripts",
         "mprescripts", "none", "merror"}
_MATH_LOOKS = {"mathvariant", "stretchy", "fence", "separator", "accent", "accentunder", "displaystyle", "scriptlevel", "columnalign",
               "rowalign", "rowspacing", "columnspacing", "columnlines", "rowlines", "linethickness", "lspace", "rspace", "width", "height",
               "depth", "minsize", "maxsize", "largeop", "movablelimits", "symmetric", "notation", "mathcolor", "mathbackground", "form",
               "side", "rowspan", "columnspan"}


def _tree(text):
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_CHARS:
        return None
    text = re.sub("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", "", text)
    try:
        return etree.fromstring(text.strip().encode("utf-8"), etree.XMLParser(resolve_entities=False, no_network=True, recover=True,
                                                                              load_dtd=False, remove_comments=True, remove_pis=True))
    except (etree.XMLSyntaxError, ValueError):
        return None


def _local(e) -> str:
    return e.tag.rsplit("}", 1)[-1] if isinstance(e.tag, str) else ""


def _css(text: str, own: str) -> str:
    """The rules that speak about this drawing alone (Mermaid writes "#its-id .node{...}")."""
    text = re.sub(r"/\*.*?\*/", " ", text or "", flags=re.S)
    text = re.sub(r"@[^{};]*(?:;|\{(?:[^{}]|\{[^{}]*\})*\})", " ", text)           # @import, @keyframes, @media
    out = []
    for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", text):
        names = [x.strip() for x in sel.split(",") if x.strip()]
        keep = [d.strip() for d in body.split(";") if ":" in d and not _CSS_NO.search(d)]
        if own and keep and names and all(re.match(re.escape("#" + own) + r"(?![\w-])", x) for x in names) and not re.search(r"[<\\@]", sel):
            out.append(",".join(names) + "{" + ";".join(keep) + "}")
    return "".join(out)


def clean_svg(text) -> str:
    """The drawing with nothing in it but shapes and words, or "" when none is left."""
    src = _tree(text)
    if src is None or _local(src) != "svg":
        return ""
    own = src.get("id") or ""
    own = own if re.fullmatch(r"[\w-]{1,80}", own) else ""

    def copy(e, parent, depth):
        name = _local(e)
        if depth > MAX_DEPTH:
            return
        if name == "a" and parent is not None:                 # a link in a drawing: its words stay
            for c in e:
                copy(c, parent, depth + 1)
            return
        if name not in _SHAPES:
            return
        me = etree.Element(f"{{{SVG}}}{name}", nsmap={None: SVG}) if parent is None else etree.SubElement(parent, f"{{{SVG}}}{name}")
        for k, v in e.attrib.items():
            k = k.rsplit("}", 1)[-1]
            if k == "href" and name == "use" and re.fullmatch(r"#[\w-]+", v):
                me.set("href", v)
            elif k == "space" and v == "preserve":
                me.set(XML_SPACE, v)
            elif k == "style":
                keep = ";".join(d.strip() for d in v.split(";") if ":" in d and not _CSS_NO.search(d))
                me.set(k, keep) if keep else None
            elif k in _LOOKS and not re.search(r"url\(\s*(?![\"']?#)|javascript:|&#|<", v, re.I):
                me.set(k, v)
        if name == "style":
            me.text = _css("".join(e.itertext()), own)
            if not me.text:
                parent.remove(me) if parent is not None else None
            return
        words = name in ("text", "tspan", "title", "desc")
        me.text = e.text if words else None
        for c in e:
            before = len(me)
            copy(c, me, depth + 1)
            if words and c.tail:
                if len(me) > before:
                    me[-1].tail = c.tail
                elif len(me):
                    me[-1].tail = (me[-1].tail or "") + c.tail
                else:
                    me.text = (me.text or "") + c.tail
        return me
    out = copy(src, None, 0)
    if out is None or not any(_local(x) in ("path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "text") for x in out.iter()):
        return ""
    if not re.fullmatch(r"\s*-?[\d.]+(?:[\s,]+-?[\d.]+){3}\s*", out.get("viewBox") or ""):
        return ""                                               # with no size of its own it could cover the page
    return etree.tostring(out, encoding="unicode")


def svg_words(svg: str) -> str:
    t = _tree(svg)
    return " ".join(" ".join(e.itertext()) for e in t.iter(f"{{{SVG}}}text")) if t is not None else ""


def clean_math(text):
    """The formula as an element tree of MathML's own parts, or None."""
    src = _tree(text)
    if src is None or _local(src) != "math":
        return None
    left = []

    def copy(e, parent, depth):
        name = _local(e)
        if depth > MAX_DEPTH or name in ("annotation", "annotation-xml"):
            return
        if name in ("semantics", "maction"):
            for c in e:
                copy(c, parent, depth + 1)
            return
        if name not in _MATH:
            left.append(name)
            return
        me = etree.Element(f"{{{MATHML}}}{name}", nsmap={None: MATHML}) if parent is None else etree.SubElement(parent, f"{{{MATHML}}}{name}")
        for k, v in e.attrib.items():
            if k in _MATH_LOOKS and re.fullmatch(r"[\w\s.%#,+-]{0,80}", v):
                me.set(k, v)
        if name in ("mi", "mn", "mo", "mtext", "ms"):
            me.text = (e.text or "") + "".join(c.tail or "" for c in e)
            return me
        for c in e:
            copy(c, me, depth + 1)
        return me
    out = copy(src, None, 0)
    if out is None or not "".join(out.itertext()).strip():
        return None
    return out
