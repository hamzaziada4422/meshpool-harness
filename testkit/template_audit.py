#!/usr/bin/env python3
"""Does a finished deck look like the client's own deck? Measures it against the template it was made on.

    python testkit/template_audit.py DECK.pptx --template TEMPLATE.pptx|.potx [--json OUT] [--quiet]

One line per fault, a total per rule, exit code 1 when there is a fault. The rules:
  size      the slide size is the template's
  master    every slide sits on one of the template's own layouts, and that master keeps the template's artwork
  title     a content page's title is a title placeholder inside the layout's own title area
  body      everything else on a content page is inside the template's body area (its margins; a source line may sit
            between the body and the footer)
  artwork   nothing lies on the logo, the colour band, the footer or the page number
  fonts     text, charts and tables use the theme's fonts and no other
  colours   the theme is the template's, and every colour is a theme colour or one of the few fixed ones that mean good,
            warning or bad (engines/forge/meaning.py), which are the same on every template
  ends      the first page is the template's cover, the last one its closing page, a section page its section page
  leftover  no empty placeholder and no text of the template's sample pages
  footer    the page number and the footer text are the template's, where the template has them
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import sys
from pathlib import Path

from lxml import etree

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
E = 914400
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
FOOT = ("dt", "ftr", "sldNum")
TOL = 0.06


def _open(p):
    from engines.forge.common import open_pptx
    return open_pptx(str(p))


def _type(sh):
    e = sh._element.find(f".//{{{P}}}nvPr/{{{P}}}ph")
    return None if e is None else (e.get("type") or "obj")


def _box(sh):
    if sh.left is None or sh.width is None:
        return None
    return sh.left / E, sh.top / E, (sh.left + sh.width) / E, (sh.top + sh.height) / E


def _inter(a, b):
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    return (w, h) if w > 0 and h > 0 else (0.0, 0.0)


def _theme(master):
    part = next(r.target_part for r in master.part.rels.values() if r.reltype.endswith("/theme"))
    x = etree.fromstring(part.blob)
    cols = {}
    for el in x.find(f".//{{{A}}}clrScheme"):
        c = el[0]
        cols[etree.QName(el).localname] = (c.get("lastClr") or c.get("val")).upper()
    fonts = {k: x.find(f".//{{{A}}}{k}Font/{{{A}}}latin").get("typeface") for k in ("major", "minor")}
    return cols, fonts


def _art(holder, W, H):
    out = []
    for sh in holder.shapes:
        b = _box(sh)
        if sh.is_placeholder or not b or (b[2] - b[0]) * (b[3] - b[1]) > 0.85 * W * H:
            continue
        out.append((sh.name, b))
    return out


def _sig(layout, W, H):
    return sorted((round(b[0], 1), round(b[1], 1), round(b[2], 1), round(b[3], 1)) for _, b in _art(layout.slide_master, W, H))


def facts(template) -> dict:
    """What the template says about its pages: size, artwork, title and body areas, footers, theme, kinds of layout."""
    prs = _open(template)
    W, H = prs.slide_width / E, prs.slide_height / E
    out = {"size": (W, H), "layouts": {}, "sample": set(), "theme": _theme(prs.slide_masters[0])}
    for m in prs.slide_masters:
        for lay in m.slide_layouts:
            phs = {}
            for ph in lay.placeholders:
                phs.setdefault(_type(ph), []).append(_box(ph))
            kind = "cover" if "ctrTitle" in phs else lay._element.get("type") == "secHead" and "section" or "content"
            if lay._element.get("showMasterSp") == "0" and kind == "content":
                kind = "closing"
            shows = lay._element.get("showMasterSp") != "0"
            out["layouts"][lay.name] = {"kind": kind, "phs": phs, "sig": _sig(lay, W, H),
                                        "art": (_art(m, W, H) if shows else []) + _art(lay, W, H)}
    bodies = [b for lay in out["layouts"].values() if lay["kind"] == "content" for t in ("obj", "body")
              for b in lay["phs"].get(t, []) if b and (b[3] - b[1]) > 1.5]
    if not bodies:
        bodies = [_box(ph) for ph in prs.slide_masters[0].placeholders if _type(ph) == "body"]
    out["body"] = (min(b[0] for b in bodies), min(b[1] for b in bodies), max(b[2] for b in bodies), max(b[3] for b in bodies))
    for s in prs.slides:
        for sh in s.shapes:
            if sh.has_text_frame and _type(sh) not in FOOT:
                t = re.sub(r"\s+", " ", sh.text_frame.text).strip().lower()
                if len(t) > 8 and t != "thank you":
                    out["sample"].add(t)
    return out


def _leaves(shapes):
    for sh in shapes:
        if sh.shape_type == 6:
            yield from _leaves(sh.shapes)
        else:
            yield sh


def _roots(slide):
    yield slide._element
    for r in slide.part.rels.values():
        if r.reltype.endswith("/chart"):
            yield r.target_part._element


def audit(deck, template) -> list[dict]:
    from engines.forge.meaning import FIXED
    T = facts(template)
    prs = _open(deck)
    W, H = prs.slide_width / E, prs.slide_height / E
    out = []

    def f(n, rule, msg):
        out.append({"slide": n, "rule": rule, "message": msg})
    if abs(W - T["size"][0]) > 0.01 or abs(H - T["size"][1]) > 0.01:
        f(0, "size", f"{W:.2f} x {H:.2f} in, the template is {T['size'][0]:.2f} x {T['size'][1]:.2f} in")
    cols, fonts = _theme(prs.slide_masters[0])
    diff = [k for k, v in T["theme"][0].items() if cols.get(k) != v]
    if diff:
        f(0, "colours", "the theme's colours were changed: " + ", ".join(f"{k} {T['theme'][0][k]} to {cols.get(k)}" for k in diff[:6]))
    if fonts != T["theme"][1]:
        f(0, "fonts", f"the theme's fonts were changed: {T['theme'][1]} to {fonts}")
    okf = {x.lower() for x in T["theme"][1].values()} | {"+mj-lt", "+mn-lt"}
    okc = set(T["theme"][0].values()) | FIXED
    slides = list(prs.slides)
    kinds = []
    has_cover = any(v["kind"] == "cover" for v in T["layouts"].values())
    has_close = any(v["kind"] == "closing" for v in T["layouts"].values())
    bx0, by0, bx1, by1 = T["body"]
    for n, s in enumerate(slides, 1):
        lay = T["layouts"].get(s.slide_layout.name)
        if lay is None or _sig(s.slide_layout, W, H) != lay["sig"]:
            f(n, "master", f"the layout '{s.slide_layout.name}' is not the template's own")
        kind = lay["kind"] if lay else "content"
        kinds.append(kind)
        for root in _roots(s):
            bad = collections.Counter(e.get("typeface") for e in root.iter(f"{{{A}}}latin", f"{{{A}}}ea")
                                      if e.get("typeface") and e.get("typeface").lower() not in okf)
            for k, c in bad.items():
                f(n, "fonts", f"{c} text runs in {k}")
            bad = collections.Counter(e.get("val").upper() for e in root.iter(f"{{{A}}}srgbClr") if e.get("val").upper() not in okc)
            if bad:
                f(n, "colours", "colours that are not the theme's: " + ", ".join(f"{k} x{c}" for k, c in bad.most_common(5)))
        texts = []
        for sh in _leaves(s.shapes):
            t = re.sub(r"\s+", " ", sh.text_frame.text).strip() if sh.has_text_frame else ""
            if sh.is_placeholder and sh.has_text_frame and not t:
                f(n, "leftover", f"empty placeholder {sh.name}")
            if t.lower() in T["sample"]:
                f(n, "leftover", f"sample text of the template: {t[:60]}")
            texts.append(t)
        if kind != "content":
            continue
        LP = (lay or {}).get("phs", {})
        tb = (LP.get("title") or [None])[0]
        title = next((sh for sh in s.shapes if _type(sh) in ("title", "ctrTitle")), None)
        if title is None:
            f(n, "title", "no title placeholder")
        elif tb:
            b = _box(title)
            if b[0] < tb[0] - TOL or b[1] < tb[1] - TOL or b[2] > tb[2] + TOL or b[3] > tb[3] + TOL:
                f(n, "title", "the title is at %.2f %.2f %.2f %.2f, the template's title area is %.2f %.2f %.2f %.2f" % (*b, *tb))
        foot_top = min([b[1] for t in FOOT for b in LP.get(t, []) if b] or [H])
        art = list((lay or {}).get("art") or [])
        foots = [(t, b) for t in FOOT for b in LP.get(t, []) if b]
        for sh in s.shapes:
            t, b = _type(sh), _box(sh)
            if not b or t in ("title", "ctrTitle") + FOOT:
                continue
            for nm, a in art + foots:
                w, h = _inter(b, a)
                if w > 0.03 and h > 0.03:
                    f(n, "artwork", f"{sh.name} lies on {nm} ({w:.2f} x {h:.2f} in)")
                    break
            low = foot_top if sh.name.startswith(("Source", "Footnotes")) or re.search(r"(?i)source|footnote", sh.name) else by1 + 0.1
            if t in (None, "obj", "body", "chart", "tbl") and not _same(b, LP.get(t) or []):
                off = [w for w, bad in (("left", b[0] < bx0 - TOL), ("right", b[2] > bx1 + TOL), ("above", b[1] < by0 - 0.12), ("below", b[3] > max(low, by1) + TOL)) if bad]
                if off:
                    f(n, "body", f"{sh.name} runs {' and '.join(off)} the body area ({b[0]:.2f} {b[1]:.2f} {b[2]:.2f} {b[3]:.2f}; area {bx0:.2f} {by0:.2f} {bx1:.2f} {by1:.2f})")
        have = {_type(sh): sh for sh in s.shapes}
        if LP.get("sldNum") and "sldNum" not in have:
            f(n, "footer", "the template's page number is missing")
        if LP.get("ftr") and "ftr" not in have:
            f(n, "footer", "the template's footer text is missing")
        extra = [sh.name for sh in s.shapes if _type(sh) is None and "slidenum" in etree.tostring(sh._element).decode()]
        if extra:
            f(n, "footer", "a page number that is not the template's: " + ", ".join(extra))
    if slides and has_cover and kinds[0] != "cover":
        f(1, "ends", "the first page is not on the template's cover layout")
    if slides and has_close and kinds[-1] != "closing":
        f(len(slides), "ends", "the last page is not on the template's closing layout")
    return out


def _marks(shapes) -> set:
    """What a page is drawn with: (shape, filled or not) of each of its shapes that is not a placeholder."""
    out = set()
    for sh in _leaves(shapes):
        geom = sh._element.find(".//{*}spPr/{*}prstGeom")
        if geom is not None and not sh.is_placeholder:
            out.add((geom.get("prst"), sh._element.find("./{*}spPr/{*}solidFill") is not None))
    return out


def library_pages(deck, library) -> tuple[dict, list[dict]]:
    """({slide: the pages of the client's library it can have been drawn from}, faults): a page of the deck drawn from a slide library has the shapes of
    one of the client's own pages; a page from any other library is a fault, and so is a library that was not used at all."""
    pages = {i: _marks(s.shapes) for i, s in enumerate(_open(library).slides, 1)}
    used, faults = {}, []
    for n, s in enumerate(_open(deck).slides, 1):
        ours = [sh for sh in s.shapes if sh.name.startswith("ov_Lib") and not sh.name.startswith("ov_LibSteps")]
        if not ours:
            continue
        m = _marks(ours)
        fit = [i for i, pg in pages.items() if m and m <= pg]
        if fit:
            used[n] = fit
        else:
            faults.append({"slide": n, "rule": "library", "message": "drawn from a page that is not in the client's library"})
    if not used:
        faults.append({"slide": 0, "rule": "library", "message": "no page of the client's library was used"})
    return used, faults


def _same(b, boxes):
    return any(x and all(abs(p - q) < 0.02 for p, q in zip(b, x)) for x in boxes)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("deck")
    ap.add_argument("--template")
    ap.add_argument("--library", help="the client's slide library: pages taken from a library must be its pages")
    ap.add_argument("--json")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)
    got = audit(a.deck, a.template) if a.template else []
    if a.library:
        used, more = library_pages(a.deck, a.library)
        got += more
        print("slide: library page", used)
    if a.json:
        Path(a.json).write_text(json.dumps(got, indent=1))
    for x in got if not a.quiet else []:
        print(f"slide {x['slide']} {x['rule']}: {x['message']}")
    print(f"{Path(a.deck).name}: {len(got)} faults", dict(collections.Counter(x["rule"] for x in got)))
    return 1 if got else 0


if __name__ == "__main__":
    sys.exit(main())
