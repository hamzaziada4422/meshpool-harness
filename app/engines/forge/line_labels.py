"""Value labels of a native line chart, kept clear of the line they stand on.

A label centred over a point of a rising line has the next stretch of the line running through its right half. Here each
label is moved to the free side: left of a rising point, right of a falling one, over a peak and under a dip, half its own
height away from the line (c:manualLayout, which PowerPoint, Keynote and LibreOffice all read as an offset)."""
from __future__ import annotations

from pptx.oxml.ns import qn

from . import whitespace as WS

GAP = 0.6              # of the label's height, between a label and the line
NEAR = 0.05            # inches the programs themselves leave between a point and its label


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _plots(sh):
    """(line series element, its values) for the chart's line plots, and the plot's frame: (x step, inches per unit)."""
    cs = sh.chart._chartSpace
    lines = cs.findall(".//" + qn("c:lineChart"))
    if not lines or cs.find(".//" + qn("c:barChart")) is not None:
        return [], 0.0, 0.0
    ser = []
    for se in (s for ln in lines for s in ln.findall(qn("c:ser"))):
        cache = se.find(f"{qn('c:val')}//{qn('c:numCache')}")
        if cache is None:
            continue
        n = int(cache.find(qn("c:ptCount")).get("val"))
        vals = [None] * n
        for pt in cache.findall(qn("c:pt")):
            vals[int(pt.get("idx"))] = _num(pt.findtext(qn("c:v")))
        ser.append((se, vals))
    allv = [v for _s, vs in ser for v in vs if v is not None]
    if len(allv) < 2:
        return [], 0.0, 0.0
    sc = cs.find(f".//{qn('c:valAx')}/{qn('c:scaling')}")
    lo, hi = ((_num(sc.find(qn(k)).get("val")) if sc is not None and sc.find(qn(k)) is not None else None) for k in ("c:min", "c:max"))
    lo = lo if lo is not None else min(0.0, min(allv))
    hi = hi if hi is not None else max(allv) + 0.05 * (max(allv) - lo)
    w, h = WS._emu(sh.width), WS._emu(sh.height)
    n = max(len(vs) for _s, vs in ser)
    return ser, 0.96 * w / max(1, n), max(0.4, h - 0.45) / ((hi - lo) or 1.0)


def _shown(se, vals):
    """(index, dLbl or None, side, size) of each label the series shows."""
    dls = se.find(qn("c:dLbls"))
    if dls is None:
        return []
    own = {int(d.find(qn("c:idx")).get("val")): d for d in dls.findall(qn("c:dLbl"))}

    def on(node):
        v = node.find(qn("c:showVal"))
        return v is not None and v.get("val", "1") in ("1", "true")

    def size(node):
        z = node.find(f".//{qn('a:defRPr')}") if node is not None else None
        return int(z.get("sz")) / 100 if z is not None and z.get("sz") else None
    out = []
    for j, v in enumerate(vals):
        d = own.get(j)
        if v is None or (d is not None and (d.find(qn("c:delete")) is not None or not on(d))) or (d is None and not on(dls)):
            continue
        if d is not None and d.find(qn("c:tx")) is not None:
            continue                                       # a written label (a series' name) is placed by hand
        node = next((x for x in (d, dls) if x is not None and x.find(qn("c:dLblPos")) is not None), None)
        out.append((j, d, node.find(qn("c:dLblPos")).get("val") if node is not None else "r", size(d) or size(dls) or 12))
    return out


def _text(se, v: float) -> str:
    fmt = next((x.get("formatCode") for x in se.iter(qn("c:numFmt"))), "") or ""
    dec = len(fmt.split(";")[0].split(".")[1].split('"')[0].strip("% ")) if "." in fmt.split(";")[0] else 0
    return f"{v:,.{dec}f}" + ("%" if "%" in fmt else "")


def _clear(vals, j, box, step, per) -> float:
    """The least distance up or down, in inches, from the line to a label box (x0, y0, x1, y1 from the point, y up)."""
    x0, y0, x1, y1 = box
    best = 99.0
    for a, b in ((j - 1, j), (j, j + 1)):
        if not (0 <= a and b < len(vals)) or vals[a] is None or vals[b] is None:
            continue
        ya, yb = (vals[a] - vals[j]) * per, (vals[b] - vals[j]) * per
        xa = (a - j) * step
        for k in range(13):
            f = k / 12
            x, y = xa + f * step, ya + f * (yb - ya)
            if x0 - 0.01 <= x <= x1 + 0.01:
                best = min(best, y0 - y if y0 > y else y - y1 if y > y1 else 0.0)
    for y, x in ((0.0, 0.0),):                             # the point itself
        if x0 <= x <= x1:
            best = min(best, y0 - y if y0 > y else y - y1 if y > y1 else 0.0)
    return best


def _box(side, w, h, dx=0.0, dy=0.0) -> tuple:
    """A label's box from its point (inches, y up), moved right by dx and down by dy."""
    x, y = {"t": (-w / 2, NEAR), "b": (-w / 2, -NEAR - h), "r": (NEAR, -h / 2), "l": (-NEAR - w, -h / 2)}.get(side, (-w / 2, -h / 2))
    return x + dx, y - dy, x + dx + w, y - dy + h


def clearances(sh) -> list[float]:
    """For every label of a line chart, its distance from the line as a share of its own height."""
    ser, step, per = _plots(sh)
    W, H = WS._emu(sh.width), WS._emu(sh.height)
    out = []
    for se, vals in ser:
        for j, d, side, pt in _shown(se, vals):
            w, h = WS._width(_text(se, vals[j]), pt), pt * 0.95 / 72
            lay = d.find(f"{qn('c:layout')}/{qn('c:manualLayout')}") if d is not None else None
            dx, dy = ((_num(lay.find(qn(k)).get("val")) if lay is not None and lay.find(qn(k)) is not None else 0.0) for k in ("c:x", "c:y"))
            c = _clear(vals, j, _box(side, w, h, dx * W, dy * H), step, per)
            out.append(1.0 if c > 90 else c / h)
    return out


def settle(slide) -> None:
    """Move the labels of the slide's line charts that touch their line."""
    for sh in WS._flatten(slide.shapes):
        if getattr(sh, "has_chart", False) and sh.has_chart:
            ser, step, per = _plots(sh)
            for se, vals in ser:
                for j, d, side, pt in _shown(se, vals):
                    if side == "r" and not any(v is not None for v in vals[j + 1:]):
                        continue                            # past the end of its line: it stands clear of it
                    _place(sh, se, vals, j, d, side if side in ("t", "b") else "t", pt, step, per, len(ser))


def _place(sh, se, vals, j, d, side, pt, step, per, k) -> None:
    w, h = WS._width(_text(se, vals[j]), pt), pt * 0.95 / 72
    lift = max(0.0, GAP * h - NEAR)
    near = [(vals[i] - vals[j]) for i in (j - 1, j + 1) if 0 <= i < len(vals) and vals[i] is not None]
    sides = [side] if k > 1 else ["b"] if near and min(near) > 0 else ["t", "b"]       # several lines keep the side they were given
    tries = []
    for s in sides:
        up = 1 if s == "t" else -1
        for dx in (0.0, -(w / 2 + 0.03), w / 2 + 0.03):
            for more in (0.0, 0.05, 0.1, 0.15, 0.2, 0.3):
                dy = -up * (lift + more)
                got = _clear(vals, j, _box(s, w, h, dx, dy), step, per)
                ok = got >= 0.55 * h
                tries.append((not ok, 0 if ok else -got, more + 0.35 * abs(dx) + (0.1 if s != sides[0] else 0), s, dx, dy))
    _b, _g, _c, s, dx, dy = min(tries)
    _write(sh, se, j, d, s, dx / WS._emu(sh.width), dy / WS._emu(sh.height))


def _write(sh, se, j, d, side, fx, fy) -> None:
    from copy import deepcopy

    from pptx.oxml import parse_xml
    dls = se.find(qn("c:dLbls"))
    ns = 'xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart"'
    if d is None:
        d = parse_xml(f'<c:dLbl {ns}><c:idx val="{j}"/></c:dLbl>')
        for tag in ("c:numFmt", "c:spPr", "c:txPr", "c:dLblPos", "c:showLegendKey", "c:showVal", "c:showCatName", "c:showSerName",
                    "c:showPercent", "c:showBubbleSize"):
            node = dls.find(qn(tag))
            if node is not None:
                d.append(deepcopy(node))
        later = [x for x in dls.findall(qn("c:dLbl")) if int(x.find(qn("c:idx")).get("val")) > j]
        if later:
            later[0].addprevious(d)
        else:
            dls.insert(len(dls.findall(qn("c:dLbl"))), d)
    old = d.find(qn("c:layout"))
    if old is not None:
        d.remove(old)
    d.find(qn("c:idx")).addnext(parse_xml(f'<c:layout {ns}><c:manualLayout><c:x val="{fx:.4f}"/><c:y val="{fy:.4f}"/></c:manualLayout></c:layout>'))
    pos = d.find(qn("c:dLblPos"))
    if pos is not None:
        pos.set("val", side)
