"""A formula as Word's own, which can be edited there: MathML (share_svg.clean_math) to OMML."""
from __future__ import annotations

from lxml import etree

M = "http://schemas.openxmlformats.org/officeDocument/2006/math"
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_BIG = set("\u2211\u220f\u2210\u222b\u222c\u222d\u222e\u222f\u2230\u22c0\u22c1\u22c2\u22c3\u2a00\u2a01\u2a02\u2a04\u2a06")
_ACCENT = {"^": "\u0302", "\u02c6": "\u0302", "~": "\u0303", "\u02dc": "\u0303", "\u02d9": "\u0307", ".": "\u0307", "\u00a8": "\u0308",
           "\u2192": "\u20d7", "\u20d7": "\u20d7", "\u02c7": "\u030c", "\u02d8": "\u0306", "`": "\u0300", "\u02cb": "\u0300", "\u00b4": "\u0301",
           "\u02ca": "\u0301", "\u20db": "\u20db"}
_BARS = {"\u00af", "\u203e", "\u02c9", "_", "\u0332", "\u2015", "\u2013"}
_FACE = {"double-struck": ("double-struck", None), "script": ("script", None), "bold-script": ("script", "b"), "fraktur": ("fraktur", None),
         "bold-fraktur": ("fraktur", "b"), "sans-serif": ("sans-serif", "p"), "bold-sans-serif": ("sans-serif", "b"),
         "monospace": ("monospace", "p"), "normal": (None, "p"), "bold": (None, "b"), "bold-italic": (None, "bi"), "italic": (None, "i")}


def _el(parent, name, **attrs):
    e = etree.SubElement(parent, f"{{{M}}}{name}")
    for k, v in attrs.items():
        e.set(f"{{{M}}}{k}", str(v))
    return e


def _name(e) -> str:
    return e.tag.rsplit("}", 1)[-1]


def _text(e) -> str:
    return "".join(e.itertext()).strip()


def _run(out, text, face=None, style=None):
    r = _el(out, "r")
    if face or style:
        pr = _el(r, "rPr")
        if face:
            _el(pr, "scr", val=face)
        if style:
            _el(pr, "sty", val=style)
    rpr = etree.SubElement(r, f"{{{W}}}rPr")
    f = etree.SubElement(rpr, f"{{{W}}}rFonts")
    f.set(f"{{{W}}}ascii", "Cambria Math")
    f.set(f"{{{W}}}hAnsi", "Cambria Math")
    t = _el(r, "t")
    t.text = text
    t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")


def _flat(e) -> list:
    """The children of an element, without the rows that only group."""
    out = []
    for c in e:
        if _name(c) in ("mstyle", "mpadded", "merror") or (_name(c) == "mrow" and not _fences(c)):
            out += _flat(c)
        else:
            out.append(c)
    return out


def _fences(e):
    """(opening, closing, what stands between) of a row that is held by brackets which grow with it."""
    kids = [c for c in e if _name(c) != "mspace"]
    if len(kids) < 2 or _name(kids[0]) != "mo" or kids[0].get("fence") != "true" or kids[0].get("stretchy") == "false":
        return None
    last = kids[-1]
    closed = _name(last) == "mo" and last.get("fence") == "true"
    if not closed and _name(last) != "mtable":
        return None
    return _text(kids[0]), _text(last) if closed else "", kids[1:-1] if closed else kids[1:]


def _slot(parent, name, *kids):
    s = _el(parent, name)
    _row(s, [x for k in kids for x in ([k] if _name(k) != "mrow" or _fences(k) else _flat(k))])
    return s


def _is_big(e) -> bool:
    return _name(e) == "mo" and _text(e) in _BIG


def _nary(out, op, sub, sup, body, under):
    n = _el(out, "nary")
    pr = _el(n, "naryPr")
    _el(pr, "chr", val=_text(op))
    _el(pr, "limLoc", val="undOvr" if under else "subSup")
    if sub is None:
        _el(pr, "subHide", val=1)
    if sup is None:
        _el(pr, "supHide", val=1)
    _slot(n, "sub", *([sub] if sub is not None else []))
    _slot(n, "sup", *([sup] if sup is not None else []))
    _slot(n, "e", *body)


def _row(out, kids: list):
    i = 0
    while i < len(kids):
        e = kids[i]
        i += 1
        k, sub = _name(e), list(e)
        if k in ("munder", "mover", "munderover", "msub", "msup", "msubsup") and sub and _is_big(sub[0]):
            j = i                                            # what the sum goes over: up to the next = or +
            while j < len(kids) and not (_name(kids[j]) == "mo" and _text(kids[j]) and _text(kids[j]) not in "\u2061\u2062()[]|" and j > i):
                j += 1
            if j > i:
                low = sub[1] if k in ("munder", "munderover", "msub", "msubsup") and len(sub) > 1 else None
                high = sub[-1] if k in ("mover", "munderover", "msup", "msubsup") and len(sub) > 1 else None
                _nary(out, sub[0], low, high, kids[i:j], k[1] in "uo")
                i = j
                continue
        _one(out, e)


def _one(out, e):
    k, sub = _name(e), list(e)
    if k in ("mi", "mn", "mo", "mtext", "ms"):
        t = e.text or ""
        t = t.replace("\u2061", "").replace("\u2062", "").replace("\u2063", "")
        if not t:
            return
        face, style = _FACE.get(e.get("mathvariant") or "", (None, None))
        if not e.get("mathvariant") and (k == "mtext" or k == "mi" and len(t.strip()) > 1):
            style = "p"
        _run(out, t, face, style)
    elif k == "mspace":
        try:
            wide = float((e.get("width") or "0").replace("em", "") or 0)
        except ValueError:
            wide = 0
        if wide >= 0.9:
            _run(out, "\u2003" * min(4, round(wide)))
        elif wide >= 0.2:
            _run(out, "\u2005")
    elif k == "mfrac" and len(sub) == 2:
        f = _el(out, "f")
        if (e.get("linethickness") or "1")[:1] == "0" and (e.get("linethickness") or "").strip("0.pxemt ") == "":
            _el(_el(f, "fPr"), "type", val="noBar")
        _slot(f, "num", sub[0])
        _slot(f, "den", sub[1])
    elif k == "msqrt":
        r = _el(out, "rad")
        _el(_el(r, "radPr"), "degHide", val=1)
        _el(r, "deg")
        _slot(r, "e", *sub)
    elif k == "mroot" and len(sub) == 2:
        r = _el(out, "rad")
        _slot(r, "deg", sub[1])
        _slot(r, "e", sub[0])
    elif k in ("msub", "msup", "msubsup") and len(sub) == (3 if k == "msubsup" else 2):
        s = _el(out, {"msub": "sSub", "msup": "sSup", "msubsup": "sSubSup"}[k])
        _slot(s, "e", sub[0])
        if k != "msup":
            _slot(s, "sub", sub[1])
        if k != "msub":
            _slot(s, "sup", sub[-1])
    elif k in ("munder", "mover") and len(sub) == 2:
        mark, top = _text(sub[1]), k == "mover"
        if _name(sub[1]) == "mo" and mark in _BARS:
            b = _el(out, "bar")
            _el(_el(b, "barPr"), "pos", val="top" if top else "bot")
            _slot(b, "e", sub[0])
        elif top and _name(sub[1]) == "mo" and mark in _ACCENT:
            a = _el(out, "acc")
            _el(_el(a, "accPr"), "chr", val=_ACCENT[mark])
            _slot(a, "e", sub[0])
        elif _name(sub[1]) == "mo" and mark in "\u23de\u23df\u23b4\u23b5" and mark:
            g = _el(out, "groupChr")
            pr = _el(g, "groupChrPr")
            _el(pr, "chr", val=mark)
            _el(pr, "pos", val="top" if top else "bot")
            _el(pr, "vertJc", val="bot" if top else "top")
            _slot(g, "e", sub[0])
        else:
            m = _el(out, "limUpp" if top else "limLow")
            _slot(m, "e", sub[0])
            _slot(m, "lim", sub[1])
    elif k == "munderover" and len(sub) == 3:
        m = _el(out, "limUpp")
        low = _el(_el(m, "e"), "limLow")
        _slot(low, "e", sub[0])
        _slot(low, "lim", sub[1])
        _slot(m, "lim", sub[2])
    elif k == "mtable":
        rows = [[c for c in r if _name(c) == "mtd"] for r in sub if _name(r) in ("mtr", "mlabeledtr")]
        wide = max((len(r) for r in rows), default=0)
        if not wide:
            return
        t = _el(out, "m")
        how = (e.get("columnalign") or "").split()
        mcs = _el(_el(t, "mPr"), "mcs")
        for i in range(wide):
            pr = _el(_el(mcs, "mc"), "mcPr")
            _el(pr, "count", val=1)
            _el(pr, "mcJc", val=(how[min(i, len(how) - 1)] if how and how[min(i, len(how) - 1)] in ("left", "right") else "center"))
        for r in rows:
            mr = _el(t, "mr")
            for i in range(wide):
                _slot(mr, "e", *(list(r[i]) if i < len(r) else []))
    elif k == "menclose":
        b = _el(out, "borderBox")
        _slot(b, "e", *sub)
    elif k == "mphantom":
        p = _el(out, "phant")
        _el(_el(p, "phantPr"), "show", val=0)
        _slot(p, "e", *sub)
    elif k == "mrow" and (f := _fences(e)):
        d = _el(out, "d")
        pr = _el(d, "dPr")
        _el(pr, "begChr", val=f[0])
        _el(pr, "endChr", val=f[1])
        _slot(d, "e", *f[2])
    else:
        _row(out, _flat(e))


def omml(math, display: bool = False):
    """An <m:oMath> element for a cleaned <math>, or None when nothing readable comes out. display: it has a line of its own."""
    out = etree.Element(f"{{{M}}}oMath", nsmap={"m": M, "w": W})
    try:
        _row(out, _flat(math))
    except RecursionError:
        return None
    for e in () if display else out.iter(f"{{{M}}}limLoc"):
        e.set(f"{{{M}}}val", "subSup")
    return out if any((t.text or "").strip() for t in out.iter(f"{{{M}}}t")) else None
