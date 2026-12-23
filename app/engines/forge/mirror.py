"""Mirrors one shape of a slide that reads right to left (render.apply_rtl moves the box; this turns what is in it).

A chart is turned as well as its marks: the axis that runs across the slide is reversed and the plot, the legend and
the side labels change side, so a total still stands over its own stack and an arrow still ends on its own bar.
"""
from __future__ import annotations

import re

from pptx.oxml.ns import qn

DIRECTIONAL = {"homePlate", "chevron", "rightArrow", "leftArrow", "notchedRightArrow", "stripedRightArrow",
               "rightArrowCallout", "leftArrowCallout", "pentagon", "triangle", "rtTriangle", "curvedRightArrow"}
_SIDE = {"l": "r", "r": "l", "tr": "tl"}


def turn_shape(sh) -> None:
    """Arrows, chevrons and lines point the other way: flipped, and turned back by the angle they were turned."""
    el = sh._element
    line = el.tag == qn("p:cxnSp")
    geom = el.find(".//" + qn("a:prstGeom"))
    if not line and (geom is None or geom.get("prst") not in DIRECTIONAL):
        return
    xfrm = el.find(".//" + qn("a:xfrm"))
    if xfrm is None:
        return
    if xfrm.get("flipH") == "1":
        del xfrm.attrib["flipH"]
    else:
        xfrm.set("flipH", "1")
    turn = int(xfrm.get("rot") or 0)
    if turn:                                               # a head that points down still points down
        xfrm.set("rot", str(-turn % 21600000))


def turn_chart(chart) -> None:
    cs = chart._chartSpace
    for ax in [a for t in ("catAx", "dateAx", "valAx", "serAx") for a in cs.iter(qn(f"c:{t}"))]:
        pos, scale = ax.find(qn("c:axPos")), ax.find(qn("c:scaling"))
        if pos is not None and pos.get("val") in _SIDE:
            pos.set("val", _SIDE[pos.get("val")])
        elif scale is not None:                            # the axis along the bottom or the top
            o = scale.find(qn("c:orientation"))
            if o is None:
                o = scale.makeelement(qn("c:orientation"), {"val": "minMax"})
                log = scale.find(qn("c:logBase"))
                scale.insert(0 if log is None else 1, o)
            o.set("val", "minMax" if o.get("val") == "maxMin" else "maxMin")
    for ml in cs.iter(qn("c:manualLayout")):
        x, w, mode = (ml.find(qn(f"c:{t}")) for t in ("x", "w", "xMode"))
        if x is None:
            continue
        at = float(x.get("val"))
        if mode is not None and mode.get("val") == "edge":
            x.set("val", str(round(1 - at - (float(w.get("val")) if w is not None else 0.0), 5)))
        else:                                              # an offset from where the label would stand
            x.set("val", str(-at))
    for tag in ("dLblPos", "legendPos"):
        for e in cs.iter(qn(f"c:{tag}")):
            if e.get("val") in ("l", "r"):
                e.set("val", _SIDE[e.get("val")])
    for t in cs.iter(qn("a:t")):                           # "+32" on a bar of the bridge read "32+"
        if re.match(r"[+\u2212-]\d", t.text or ""):
            t.text = "\u200e" + t.text


def turn(sh) -> None:
    if getattr(sh, "has_chart", False) and sh.has_chart:
        turn_chart(sh.chart)
    else:
        turn_shape(sh)
