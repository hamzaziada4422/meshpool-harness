"""The finish of a built-in layout: the slide's words in one look, at the size the shapes have room for.

A template marks one of its parts as an example (a blue heading, a filled card), mixes plain and bulleted lines, sets some
names in capitals and leaves its sample text small. Drawn with a slide's own words those marks read as mistakes: one of
five equal rules in blue, a first point with no bullet over a second with one, 12 pt words in a shape with room for 16.
Here every part's name looks like the other names and every text like the other texts. A client's own page keeps its look
(component._place does not call this for one).
"""
from __future__ import annotations

import re

from lxml import etree

from . import render as R

INK = "tx1"
ICON_ROOM = 0.54                        # what an icon hung beside a name takes of its line (component._unit_icons)


def _norm(t) -> str:
    return re.sub(r"[\W_]+", " ", re.sub(r"\*\*", "", str(t or ""))).strip().lower()


def _para(p_) -> str:
    from .component import a
    return "".join(t.text or "" for t in p_.iter(a("t")))


def parts(placed: list, items: list) -> list[tuple]:
    """[(shape, paragraph, "head" | "lead" | "body")] of the words of the slide's parts, found by what they say. A lead is
    the claim over a part's points ("High fit, full price" over two names)."""
    from .component import a, local, pn
    heads = {_norm(i[1]) for i in items if _norm(i[1])}
    body = " ".join(_norm(i[2]) for i in items if len(i) > 2)
    leads = {_norm(ln) for i in items if len(i) > 2 for ln in str(i[2] or "").split("\n") if re.fullmatch(r"\*\*.+\*\*", ln.strip())}
    out = []
    for _k, el in placed:
        for sp in el.iter(pn("sp")) if local(el) == "grpSp" else [el]:
            txb = sp.find(pn("txBody")) if local(sp) == "sp" else None
            for p_ in txb.findall(a("p")) if txb is not None else []:
                t = _norm(_para(p_))
                if t:
                    role = "head" if t in heads else "lead" if t in leads else "body" if t in body else ""
                    if role:
                        out.append((sp, p_, role))
    return out


def one_look(placed: list, s: dict) -> None:
    """Names bold, texts plain, both in the deck's ink (component._contrast turns them white on a dark fill); a part with
    several points has a bullet at each, a part with one has none; nothing in capitals."""
    from .component import a
    found = parts(placed, s.get("icon_items") or [])
    both = {"head", "body"} <= {r for _sp, _p, r in found}
    per: dict = {}
    for sp, p_, role in found:
        per.setdefault((id(sp), role), []).append(p_)
        for rp in p_.iter(a("rPr")):
            rp.set("cap", "none")
            for f in rp.findall(a("solidFill")):
                rp.remove(f)
            f = etree.Element(a("solidFill"))
            etree.SubElement(f, a("schemeClr"), val=INK)
            ln = rp.find(a("ln"))
            rp.insert(0 if ln is None else 1, f)
            if both:
                rp.set("b", "0" if role == "body" else "1")
    for (_sp, role), ps in per.items():
        _bullets(ps, role == "body" and len(ps) > 1)
        if role != "head":
            _apart(ps)


def _apart(ps: list) -> None:
    """The points of a part stand equally far apart: the template's second point had more room above it than its third."""
    from .component import a
    for p_ in ps:
        pp = p_.find(a("pPr"))
        for tag in ("spcBef", "spcAft"):
            for x in pp.findall(a(tag)):
                pp.remove(x)
        at = sum(1 for c in pp if etree.QName(c).localname == "lnSpc")
        sb = etree.Element(a("spcBef"))
        etree.SubElement(sb, a("spcPts"), val="600" if len(ps) > 1 else "300")
        pp.insert(at, sb)


def _bullets(ps: list, on: bool) -> None:
    from .component import a
    for p_ in ps:
        pp = p_.find(a("pPr"))
        if pp is None:
            pp = etree.Element(a("pPr"))
            p_.insert(0, pp)
        for tag in ("buNone", "buChar", "buAutoNum", "buBlip", "buFont", "buFontTx", "buClr", "buClrTx", "buSzPct", "buSzPts", "buSzTx"):
            for b in pp.findall(a(tag)):
                pp.remove(b)
        new = [etree.Element(a("buChar"), char="\u2022")] if on else [etree.Element(a("buNone"))]
        pp.set("marL", "171450" if on else "0")
        pp.set("indent", "-171450" if on else "0")
        at = sum(1 for c in pp if etree.QName(c).localname in ("lnSpc", "spcBef", "spcAft"))
        for i, b in enumerate(new):
            pp.insert(at + i, b)


def one_fill(placed: list, n: int) -> None:
    """The n segments of a wheel in the deck's accent: a template marks one of them (five mid-blue, one bright), and
    the mark says that step counts more. Layers that are not n - 1 against one are left as drawn."""
    from .component import _fill_el, _first_color, _has_text, _spPr, a, local, pn
    segs = []
    for _k, el in placed:
        for sp in el.iter(pn("sp")) if local(el) == "grpSp" else [el]:
            pr = _spPr(sp) if local(sp) == "sp" and not _has_text(sp) else None
            f = _fill_el(pr) if pr is not None and pr.find(a("custGeom")) is not None else None
            c = _first_color(f) if f is not None and local(f) == "solidFill" else None
            if c is not None and local(c) == "schemeClr" and c.get("val") != "bg1":
                segs.append(c)
    vals = [c.get("val") for c in segs]
    if n >= 3 and len(segs) == n and sorted(vals.count(v) for v in set(vals)) == [1, n - 1]:
        for c in segs:
            c.set("val", "accent1")
            for m in list(c):
                c.remove(m)


def fill_box(placed: list, box: tuple) -> None:
    """The cells of a 2x2 reach the edges of the space they have: scaled as a picture is, a grid over its takeaway stood
    in from the title and the takeaway on both sides. Only a grid of plain boxes and lines, which no stretch bends."""
    from .component import EMU, _rect, _set_rect, a, local
    rects = [(el, _rect(el)) for _k, el in placed]
    for el, r in rects:
        g = el.find(f".//{a('prstGeom')}")
        xf = el.find(f".//{a('xfrm')}")
        if r is None or local(el) not in ("sp", "cxnSp") or g is None or g.get("prst") not in ("rect", "roundRect", "line") \
                or (xf is not None and int(xf.get("rot") or 0)):
            return
    if not rects:
        return
    x0, y0 = min(r[0] for _e, r in rects), min(r[1] for _e, r in rects)
    w, h = max(r[0] + r[2] for _e, r in rects) - x0, max(r[1] + r[3] for _e, r in rects) - y0
    kx, ky = box[2] * EMU / max(1, w), box[3] * EMU / max(1, h)
    if min(kx, ky) < 0.99 or max(kx, ky) > 1.6:
        return
    for el, r in rects:
        _set_rect(el, box[0] * EMU + (r[0] - x0) * kx, box[1] * EMU + (r[1] - y0) * ky, r[2] * kx, r[3] * ky)


def _stretch(shapes: list, placed: list) -> None:
    """A text box that stands in a card reaches down to the card's foot, so its words may grow into the card."""
    from .component import EMU, _has_text, _rect, _set_rect
    rects = [(el, _rect(el)) for _k, el in placed]
    for sp in shapes:
        r = _rect(sp)
        if r is None or not any(el is sp for el, _r in rects):
            continue
        cards = [q for el, q in rects if q and el is not sp and not _has_text(el) and q[0] - 9525 <= r[0] and q[1] - 9525 <= r[1]
                 and r[0] + r[2] <= q[0] + q[2] + 9525 and r[1] + r[3] <= q[1] + q[3] + 9525 and q[3] < 3.5 * EMU]
        if not cards:
            continue
        q = min(cards, key=lambda v: v[2] * v[3])
        foot = q[1] + q[3] - 0.12 * EMU
        under = [v[1] for el, v in rects if v and el is not sp and v[1] >= r[1] + r[3] - 9525 and v[1] < foot
                 and v[0] < r[0] + r[2] and v[0] + v[2] > r[0]]
        foot = min([foot] + [u - 0.05 * EMU for u in under])
        if foot > r[1] + r[3]:
            _set_rect(sp, r[0], r[1], r[2], foot - r[1])


def _sizes(ps: list) -> list:
    from .component import a
    return [r for p_ in ps for r in [*p_.iter(a("rPr")), *p_.iter(a("endParaRPr"))] if r.get("sz")]


def _close(sp, had) -> None:
    """The box stretched for the words ends under them again: an empty tall text box reads as a hollow card."""
    from .component import EMU, _rect, _set_rect, _shape_blocks
    r = _rect(sp)
    if not had or not r or r[3] <= had[3]:
        return
    bl, room = _shape_blocks(sp)
    pad = r[3] / EMU - room[1]
    _set_rect(sp, *r[:3], min(r[3], max(had[3], (1.15 * R._need(bl, 0.9 * (room[0] - ICON_ROOM)) + pad) * EMU)))


def grow(placed: list, s: dict) -> None:
    """Every name in one size and every text in one size, the largest that all their shapes hold (the deck's scale is the
    limit). The words of a layout stood at the template's 12 pt in shapes with room for 16."""
    from .component import _rect, _shape_blocks
    found = parts(placed, s.get("icon_items") or [])
    by = {r: [p_ for _sp, p_, r_ in found if (r_ == "head") == (r == "head")] for r in ("head", "body")}
    runs = {r: _sizes(ps) for r, ps in by.items()}
    shapes = list({id(sp): sp for sp, _p, _r in found}.values())
    if not shapes:
        return
    had = {id(sp): _rect(sp) for sp in shapes}
    _stretch(shapes, placed)
    for r, rs in runs.items():
        for x in rs:
            x.set("sz", str(min(int(q.get("sz")) for q in rs)))

    heads = {id(sp) for sp, _p, r in found if r == "head"}

    def fits() -> bool:
        for sp in shapes:
            bl, room = _shape_blocks(sp)
            wide = room[0] - ICON_ROOM * (id(sp) in heads) if bl else 0
            if not bl or R._need(bl, 0.94 * wide) > 0.92 * room[1] or any(
                    1.08 * R._need_w(w, b["size"], b["bold"]) > wide for b in bl for w in b["text"].split()):
                return False
        return True

    def step(r, d) -> None:
        for x in runs[r]:
            x.set("sz", str(int(x.get("sz")) + d))
    from .libcheck import scale
    cap = scale()["words"]                                 # a fixed 20 pt was refused by the check on a page of 16 pt
    for r in ("body", "head"):
        while runs[r] and int(runs[r][0].get("sz")) + 100 <= 100 * cap:
            if r == "body" and runs["head"] and int(runs["head"][0].get("sz")) < int(runs[r][0].get("sz")) + 100:
                step("head", 100)                          # a name is never smaller than its text
                step(r, 100)
                if not fits():
                    step(r, -100)
                    step("head", -100)
                    break
                continue
            step(r, 100)
            if not fits():
                step(r, -100)
                break
    for sp in shapes:
        _close(sp, had[id(sp)])
