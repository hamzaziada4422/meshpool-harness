"""Does this deck obey the company template it was built on?

`check(deck, template=None, rules=None)` returns findings in plain English, slide by slide ("Slide 4: the chart is not in
the chart area of the layout"). Each finding has `check` (1 to 13, the numbers below), `rule` (a short name), `slide`
(1-based, or None for the whole deck) and `message`.

 1 layouts      the layouts and masters are the template's own (none added, removed or renamed), none is hidden
 2 fitness      the layout suits the slide: charts on a chart layout, tables on a table layout, Arabic on a right-to-left
                layout, the cover first, no hidden layout
 3 placeholders content sits IN the layout's boxes: no empty "Click to add" box, no text box laid over a layout box,
                charts and tables are the placeholder's own frame
 4 footer       footer, date and page number are on every slide whose layout has them, inherited, "Page 4" style
 5 source       a chart or table slide has a source line that starts with "Source:"
 6 master       the master's shapes (logo, tag) and theme are untouched, no slide hides them or carries its own logo
 7 grid         everything sits inside the template's guides and on the layout's own boxes
 8 fonts        no fixed typeface or colour: the theme's fonts and colours; nothing under the smallest size
 9 charts       series colours follow accent1, accent2, accent3 in order; the reserved colour only on negatives; no
                gridlines; data labels on
10 titles       a takeaway sentence: within the line limit, no full stop at the end, not in capitals
11 tracker      the breadcrumb is filled on content slides and starts with the section divider's title
12 render       (optional) the logo and tag look the same on every slide when drawn
13 package      the file is valid Office XML (a fault the template itself came with is not counted against the deck)
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

from lxml import etree

from . import master_catalog as MC
from . import meaning as MG
from .common import font_file, is_rtl, open_pptx, wrap_lines

A, P = MC.A, MC.P
C = "http://schemas.openxmlformats.org/drawingml/2006/chart"
EMU = 914400.0
NAMES = {1: "layouts", 2: "layout fitness", 3: "content in the layout's boxes", 4: "footer and page number", 5: "source line",
         6: "logo, tag and theme", 7: "guides and grid", 8: "template fonts and colours", 9: "chart colours", 10: "titles",
         11: "tracker", 12: "logo and tag on the page", 13: "valid file"}
EXEMPT = {"source", "footnote", "tracker", "legal", "dt", "ftr", "sldnum"}          # may be smaller than the body floor
REQUIRED = {"title", "body", "left", "right", "agenda", "quote", "legal", "secno", "chart", "table", "picture"}
FOOT_ROLES = {"dt": "dt", "ftr": "ftr", "sldnum": "sldNum"}
PAGE_RE = re.compile(r"^\D*\d+\s*$")


def _f(findings, check, slide, msg):
    findings.append({"check": check, "rule": NAMES[check], "slide": slide, "message": (f"Slide {slide}: " if slide else "") + msg})


def _ph(el):
    return el.find(f".//{{{P}}}nvPr/{{{P}}}ph")


def _text(sp) -> str:
    return "".join(t.text or "" for t in sp.iter(f"{{{A}}}t")).strip()


def _frame_kind(gf) -> str | None:
    uri = gf.find(f".//{{{A}}}graphicData")
    u = uri.get("uri") if uri is not None else ""
    return "chart" if u.endswith("/chart") else "table" if u.endswith("/table") else None


def _spec(sh):
    """(shape element, placeholder element, idx, type) for every placeholder-like top-level shape of a slide."""
    return sh


def _slide_items(slide):
    out = []
    for el in slide.shapes._spTree:
        tag = etree.QName(el).localname
        if tag not in ("sp", "graphicFrame", "pic", "grpSp", "cxnSp"):
            continue
        ph = _ph(el)
        out.append((el, tag, ph))
    return out


def _bbox(el):
    off = el.find(f".//{{{A}}}off")
    ext = el.find(f".//{{{A}}}ext")
    if off is None or ext is None or ext.get("cx") is None:
        return None
    x, y, w, h = int(off.get("x")) / EMU, int(off.get("y")) / EMU, int(ext.get("cx")) / EMU, int(ext.get("cy")) / EMU
    return (x, y, x + w, y + h)


def _is_drawing(el) -> bool:
    """A shape meshpool drew for a chart or an exhibit (its name starts with "ov_")."""
    nv = el.find(f".//{{{P}}}cNvPr")
    return nv is not None and (nv.get("name") or "").startswith("ov_")


def _overlap(a, b, tol=0.02):
    return min(a[2], b[2]) - max(a[0], b[0]) > tol and min(a[3], b[3]) - max(a[1], b[1]) > tol


def _master_sig(m) -> str:
    h = hashlib.sha1()
    for el in m._element.find(f".//{{{P}}}spTree"):
        if etree.QName(el).localname in ("sp", "pic", "grpSp", "cxnSp", "graphicFrame") and _ph(el) is None:
            h.update(etree.tostring(el, method="c14n"))
    return h.hexdigest()


def _theme_blob(master) -> bytes:
    return next(r.target_part for r in master.part.rels.values() if r.reltype.endswith("/theme")).blob


def _fault(pr: dict) -> tuple:
    """A package fault without its line number, which changes when the part is saved again."""
    return pr.get("part"), pr.get("check"), re.sub(r"^line \d+: ", "", str(pr.get("detail", "")))


def _template_faults(ooxml, template: str | None) -> set:
    """The faults the client's own masters, layouts and themes came with. The deck keeps those parts as they are, so they
    are not the deck's faults and nothing in the deck can put them right. A slide of the template never excuses a slide."""
    if not template:
        return set()
    keep = ("ppt/slideMasters/", "ppt/slideLayouts/", "ppt/theme/")
    return {_fault(p) for p in ooxml(template, _name=Path(template).name).get("problems", [])
            if str(p.get("part", "")).startswith(keep)}


# ----------------------------------------------------------------------------------------------- the checks
def check(deck_path: str, template: str | None = None, rules: dict | str | None = None, render: bool = False) -> dict:
    """{"ok", "findings": [...], "by_check": {1: [...], ...}, "checked": [1..13]}."""
    rl = rules if isinstance(rules, dict) and "min_font" in rules else MC.parse_rules(rules if isinstance(rules, str) else (rules or {}).get("text"))
    prs = open_pptx(deck_path)
    cat = MC.catalogue(prs)
    tpl = open_pptx(template) if template else None
    findings: list = []
    by_layout = {id(lay.layout._element): lay for lay in cat.layouts}
    fit_major = font_file(cat.fonts.get("major") or "Georgia")[0]
    slides = list(prs.slides)

    # ---- 1 layouts and masters
    if tpl is not None:
        if len(prs.slide_masters) != len(tpl.slide_masters):
            _f(findings, 1, None, f"The deck has {len(prs.slide_masters)} slide masters; the template has {len(tpl.slide_masters)}.")
        for mno, (dm, tm) in enumerate(zip(prs.slide_masters, tpl.slide_masters), 1):
            dn, tn = [lay.name for lay in dm.slide_layouts], [lay.name for lay in tm.slide_layouts]
            if dn != tn:
                _f(findings, 1, None, f"The layouts of master {mno} differ from the template's (missing: "
                   f"{', '.join(sorted(set(tn) - set(dn))) or 'none'}; added: {', '.join(sorted(set(dn) - set(tn))) or 'none'}).")
    for n, sl in enumerate(slides, 1):
        lay = by_layout.get(id(sl.slide_layout._element))
        if lay is None:
            _f(findings, 1, n, "the layout is not one of the template's layouts.")
            continue
        if lay.hidden:
            _f(findings, 1, n, f"the hidden layout '{lay.name}' is used.")

    # ---- per slide
    sections: list[str] = []
    section_now = ""
    for n, sl in enumerate(slides, 1):
        lay = by_layout.get(id(sl.slide_layout._element))
        if lay is None:
            continue
        items = _slide_items(sl)
        ph_by_idx = {int(ph.get("idx", "0")): (el, tag, ph) for el, tag, ph in items if ph is not None}
        slots = {s.idx: s for s in lay.slots}
        title_el = next((el for el, tag, ph in items if ph is not None and ph.get("type") in ("title", "ctrTitle")), None)
        title = _text(title_el) if title_el is not None else ""
        has_chart = any(tag == "graphicFrame" and _frame_kind(el) == "chart" for el, tag, ph in items)
        has_table = any(tag == "graphicFrame" and _frame_kind(el) == "table" for el, tag, ph in items)
        body_words = " ".join(_text(el) for el, tag, ph in items if tag == "sp" and ph is not None)

        # ---- 2 fitness
        if has_chart and not lay.get("chart"):
            _f(findings, 2, n, f"it holds a chart, but its layout '{lay.name}' has no chart area.")
        if has_table and not lay.get("table"):
            _f(findings, 2, n, f"it holds a table, but its layout '{lay.name}' has no table area.")
        if rl.get("arabic_on_ar", True) and cat.has_rtl and is_rtl(title + " " + body_words) and not lay.rtl:
            _f(findings, 2, n, f"the text is Arabic but the layout '{lay.name}' reads left to right; use the right-to-left layout.")
        if lay.role == "cover":
            if n != 1:
                _f(findings, 2, n, "the cover layout is used after the first slide.")
        if n == 1 and any(x.role == "cover" for x in cat.layouts) and lay.role != "cover":
            _f(findings, 2, n, "the deck does not open with the template's cover layout.")

        # ---- 3 placeholders filled, not overlaid
        for el, tag, ph in items:
            if ph is None or ph.get("type") in ("dt", "ftr", "sldNum"):
                continue
            if tag == "sp" and not _text(el):
                _f(findings, 3, n, f"an empty box ('{ph.get('type') or 'content'} {ph.get('idx', '')}') is left on the slide.")
        for idx, s in slots.items():
            if s.role in REQUIRED and idx not in ph_by_idx and s.role not in ("body", "left", "right", "chart", "table", "picture", "agenda", "legal", "quote", "secno"):
                _f(findings, 3, n, f"the layout's {s.role} box is not filled.")
        # required boxes: a text layout with an unfilled body is a blank slide; chart/table/picture only when the slide shows one
        if lay.role == "text" and lay.one("body") is not None and lay.one("body").idx not in ph_by_idx:
            _f(findings, 3, n, "the layout's text box is not filled.")
        for el, tag, ph in items:
            if tag == "graphicFrame" and ph is None and _frame_kind(el):
                _f(findings, 3, n, f"the {_frame_kind(el)} is not in the {_frame_kind(el)} area of the layout (it is a loose shape on top).")
            if tag == "sp" and ph is None and _text(el):
                bb = _bbox(el)
                if bb and _is_drawing(el):
                    # meshpool's own drawing (named "ov_"): an annotation on the chart, or an exhibit in the free part of
                    # the content area. It may sit on the layout's boxes, but never on a box that holds text on this slide
                    # or on a table or picture
                    busy = [_bbox(e2) or (slots[int(p2.get("idx", "0"))].box if int(p2.get("idx", "0")) in slots else None)
                            for e2, t2, p2 in items
                            if p2 is not None and p2.get("type") not in ("dt", "ftr", "sldNum")
                            and (_text(e2) if t2 == "sp" else t2 in ("pic",) or (t2 == "graphicFrame" and _frame_kind(e2) == "table"))]
                    if any(b2 and _overlap(bb, b2) for b2 in busy):
                        _f(findings, 3, n, "a drawn shape is laid over text, a table or a picture of the slide.")
                elif bb and any(_overlap(bb, s.box) for s in lay.slots if s.role not in ("dt", "ftr", "sldnum")):
                    _f(findings, 3, n, "a text box is laid over a box of the layout; the text belongs in the layout's own box.")
            if tag == "pic" and ph is None:
                if re.search(r"(?i)logo", (el.find(f".//{{{P}}}cNvPr").get("name") or "")):
                    _f(findings, 6, n, "the slide carries its own copy of the logo; the master's logo is the only one.")
                else:
                    bb = _bbox(el)
                    if bb and any(s.role == "picture" and _overlap(bb, s.box) for s in lay.slots):
                        _f(findings, 3, n, "a picture is laid over the layout's picture area instead of filling it.")

        # ---- 4 footer
        if lay.role is not None:
            for role, typ in FOOT_ROLES.items():
                slot = lay.one(role)
                if slot is None:
                    continue
                hit = [(el, ph) for el, tag, ph in items if ph is not None and ph.get("type") == typ]
                if not hit:
                    _f(findings, 4, n, f"the {'page number' if role == 'sldnum' else 'footer' if role == 'ftr' else 'date'} of the layout is missing.")
                    continue
                el, ph = hit[0]
                if el.find(f"{{{P}}}spPr/{{{A}}}xfrm") is not None:
                    _f(findings, 4, n, f"the {role} box was moved off the layout's position.")
                txt = _text(el)
                if role == "sldnum":
                    fld = [f for f in el.iter(f"{{{A}}}fld") if f.get("type") == "slidenum"]
                    want = re.sub(r"[‹<]?#[›>]?|\d+", "", _text(slot.element)).strip()
                    if not fld:
                        _f(findings, 4, n, "the page number is typed text, not the page-number field.")
                    elif not PAGE_RE.match(txt) or (want and not txt.startswith(want)):
                        _f(findings, 4, n, f"the page number reads '{txt}'; the template's style is '{want} 4'.")
                elif role == "ftr" and txt != _text(slot.element):
                    _f(findings, 4, n, f"the footer reads '{txt}'; the template's footer is '{_text(slot.element)}'.")
                elif role == "dt" and not txt:
                    _f(findings, 4, n, "the date is empty.")

        # ---- 5 source
        src = lay.one("source")
        if has_chart or has_table:
            what = "chart" if has_chart else "table"
            if src is None:
                _f(findings, 5, n, f"the {what} has no source line: its layout has no source box.")
            else:
                hit = ph_by_idx.get(src.idx)
                st = _text(hit[0]) if hit else ""
                pre = rl.get("source_prefix") or "Source:"
                if not st:
                    _f(findings, 5, n, f"the {what} has no source line.")
                elif not (st.startswith(pre) or st.startswith("المصدر")):
                    _f(findings, 5, n, f"the source line does not start with '{pre}'.")

        # ---- 6 slide hides master shapes
        if sl._element.get("showMasterSp") == "0":
            _f(findings, 6, n, "the slide hides the master's logo and tag.")

        # ---- 7 grid
        gx = cat.guides_x
        for el, tag, ph in items:
            bb = _bbox(el)
            if bb is None:
                continue
            if bb[0] < -0.01 or bb[1] < -0.01 or bb[2] > cat.size[0] + 0.01 or bb[3] > cat.size[1] + 0.01:
                _f(findings, 7, n, "a shape runs off the page.")
            elif gx and lay.role not in ("cover", "section", "quote") and (bb[0] < gx[0] - 0.02 or bb[2] > gx[-1] + 0.02) and ph is not None:
                _f(findings, 7, n, f"a shape sits outside the template's guides ({gx[0]:.2f} to {gx[-1]:.2f} in).")
            if ph is not None and tag in ("graphicFrame", "pic"):
                s = slots.get(int(ph.get("idx", "0")))
                if s is not None:
                    sb = s.box
                    if abs(bb[0] - sb[0]) > 0.03 or abs(bb[1] - sb[1]) > 0.03 or abs(bb[2] - sb[2]) > 0.05 or bb[3] > sb[3] + 0.05:
                        _f(findings, 7, n, f"the {s.role} is moved or resized away from the layout's {s.role} area.")
            if ph is not None and tag == "sp" and el.find(f"{{{P}}}spPr/{{{A}}}xfrm") is not None:
                s = slots.get(int(ph.get("idx", "0")))
                if s is not None:
                    sb, off = s.box, bb
                    if max(abs(off[0] - sb[0]), abs(off[1] - sb[1]), abs(off[2] - sb[2]), abs(off[3] - sb[3])) > 0.03:
                        _f(findings, 7, n, f"the {s.role} box was moved from where the layout puts it.")

        # ---- 8 fonts and colours
        xml = etree.tostring(sl._element).decode("utf8")
        bad_faces = {m for m in re.findall(r'<a:(?:latin|ea|cs) typeface="([^"]*)"', xml) if m and not m.startswith("+")}
        if bad_faces:
            _f(findings, 8, n, f"a fixed typeface is used ({', '.join(sorted(bad_faces))}) instead of the theme's fonts.")
        loose = 0
        for r_ in sl._element.iter(f"{{{A}}}r"):         # text that has no layout to inherit from names the theme font itself
            sp = next((e for e in r_.iterancestors() if e.tag in (f"{{{P}}}sp", f"{{{A}}}tc")), None)
            if sp is None or (sp.tag == f"{{{P}}}sp" and sp.find(f".//{{{P}}}ph") is not None):
                continue
            rp = r_.find(f"{{{A}}}rPr")
            if not (r_.findtext(f"{{{A}}}t") or "").strip():
                continue
            if rp is None or rp.find(f"{{{A}}}latin") is None:
                loose += 1
        if loose:
            _f(findings, 8, n, "text in a free text box or a table cell does not name the theme's font, so it can fall back to another font.")
        if set(re.findall(r'<a:srgbClr val="(\w+)"', xml)) - MG.FIXED:   # green, amber and red of a status mark are no brand's
            _f(findings, 8, n, "a fixed colour is used instead of a theme colour.")
        floor = float(rl.get("min_font") or 12)
        small = [int(x) / 100 for x in re.findall(r'<a:(?:rPr|defRPr|endParaRPr)[^>]* sz="(\d+)"', xml)]
        small = [z for z in small if z < floor]
        if small:
            _f(findings, 8, n, f"text is set at {min(small):g} pt, under the {floor:g} pt minimum.")
        for el, tag, ph in items:
            if ph is not None and tag == "sp":
                s = slots.get(int(ph.get("idx", "0")))
                if s is not None and s.role not in EXEMPT and s.role not in ("cover",) and _text(el) and s.size < floor and s.role in ("body", "left", "right", "takeaway", "agenda", "kpi"):
                    _f(findings, 8, n, f"the layout's {s.role} text is {s.size:g} pt, under the {floor:g} pt minimum.")

        # ---- 9 charts
        for el, tag, ph in items:
            if tag == "graphicFrame" and _frame_kind(el) == "chart":
                _chart_checks(sl, el, n, rl, findings, floor)

        # ---- 10 titles
        if title_el is not None and title:
            tslot = lay.one("title")
            w = tslot.w if tslot else 12.0
            size = tslot.size if tslot else 24.0
            lines = wrap_lines(title, w, size, fit_major, 0.93)
            if lines > int(rl.get("title_max_lines", 2)) and lay.role not in ("cover", "section"):
                _f(findings, 10, n, f"the title runs to {lines} lines; the limit is {rl.get('title_max_lines', 2)}.")
            if rl.get("title_no_period", True) and title.endswith("."):
                _f(findings, 10, n, "the title ends with a full stop.")
            letters = [c for c in title if c.isalpha()]
            if len(letters) > 4 and all(c.isupper() for c in letters if c.isascii()) and any(c.isascii() for c in letters):
                _f(findings, 10, n, "the title is in capital letters.")
            words = len(title.split())
            if lay.role not in ("cover", "section", "disclaimer") and not (3 <= words <= 25):
                _f(findings, 10, n, f"the title has {words} words; a takeaway sentence runs 3 to 25.")

        # ---- 11 tracker
        if lay.role == "section":
            section_now = title
            sections.append(title)
        tr = lay.one("tracker")
        if tr is not None and section_now and lay.role not in ("section", "cover"):
            hit = ph_by_idx.get(tr.idx)
            t = _text(hit[0]) if hit else ""
            if not t:
                _f(findings, 11, n, "the tracker (breadcrumb) is empty.")
            elif not t.startswith(section_now):
                _f(findings, 11, n, f"the tracker reads '{t}'; it should start with the section '{section_now}'.")

    # ---- 6 master and theme (needs the template)
    if tpl is not None:
        for mno, (dm, tm) in enumerate(zip(prs.slide_masters, tpl.slide_masters), 1):
            if _master_sig(dm) != _master_sig(tm):
                _f(findings, 6, None, f"the artwork on master {mno} (logo, tag, bars) was changed.")
            if _theme_blob(dm) != _theme_blob(tm):
                _f(findings, 6, None, f"the theme of master {mno} (colours and fonts) was changed.")
            for dl, tl in zip(dm.slide_layouts, tm.slide_layouts):
                if _master_sig(dl) != _master_sig(tl):
                    _f(findings, 6, None, f"the layout '{tl.name}' was changed (its artwork differs from the template's).")
                    break
    # ---- 12 render (optional)
    checked = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 13]
    if render:
        checked.append(12)
        _render_check(deck_path, prs, cat, findings)
    # ---- 13 package validity
    try:
        from .ooxml_check import check as ooxml
        own = _template_faults(ooxml, template)
        for pr in [p for p in ooxml(deck_path).get("problems", []) if _fault(p) not in own][:5]:
            _f(findings, 13, None, f"the file has a technical problem ({pr.get('detail', '')}) in {pr.get('part', 'the package')}.")
    except Exception as e:  # noqa: BLE001
        _f(findings, 13, None, f"the file could not be checked for validity ({type(e).__name__}).")
    # one message per slide and check: a repeated finding is said once
    seen, uniq = set(), []
    for f in findings:
        k = (f["check"], f["message"])
        if k not in seen:
            seen.add(k)
            uniq.append(f)
    by = {c: [f for f in uniq if f["check"] == c] for c in range(1, 14)}
    return {"ok": not uniq, "findings": uniq, "by_check": by, "checked": checked, "names": NAMES}


def _chart_checks(sl, frame, n, rl, findings, floor):
    rid = frame.find(f".//{{{C}}}chart").get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
    part = sl.part.related_part(rid)
    cs = etree.fromstring(part.blob)
    plot = cs.find(f".//{{{C}}}plotArea")
    kinds = [etree.QName(e).localname for e in plot if etree.QName(e).localname.endswith("Chart")]
    pie = any(k in ("pieChart", "doughnutChart") for k in kinds)
    reserved = rl.get("negative_accent")
    sers = cs.findall(f".//{{{C}}}ser")
    order = [a for a in ("accent1", "accent2", "accent3", "accent4", "accent5", "accent6") if a != reserved]

    def scheme(el):
        sp = el.find(f"{{{C}}}spPr")
        if sp is None:
            return None, False
        own = sp.find(f".//{{{A}}}srgbClr")
        if own is not None:
            return None, own.get("val") not in MG.FIXED
        c = sp.find(f".//{{{A}}}schemeClr")
        return (c.get("val") if c is not None else None), False
    names = [(s.find(f".//{{{C}}}tx//{{{C}}}v").text or "") if s.find(f".//{{{C}}}tx//{{{C}}}v") is not None else "" for s in sers]
    # a status, a loss or a plan is coloured by what it means, not by its place in the template's order
    meant = any(h.encode() in part.blob for h in MG.FIXED) or len(names) > 1 and any(MG.is_plan(nm) for nm in names)
    waterfall = len(sers) >= 2 and names[0] == "Base" and sers[0].find(f"{{{C}}}spPr/{{{A}}}noFill") is not None
    for i, ser in enumerate(sers):
        vals = [float(v.text) for v in ser.findall(f"{{{C}}}val//{{{C}}}v") if v.text not in (None, "")]
        if waterfall:                          # a waterfall's bars are floating spans; its colours say increase, decrease, total
            clr, fixed = scheme(ser)
            if fixed:
                _f(findings, 9, n, "a chart series uses a fixed colour instead of a theme accent.")
            for d in ser.findall(f"{{{C}}}dPt"):
                if scheme(d)[1]:
                    _f(findings, 9, n, "a chart point uses a fixed colour instead of a theme accent.")
            continue
        if not pie and rl.get("chart_accents", True):
            clr, fixed = scheme(ser)
            if fixed:
                _f(findings, 9, n, "a chart series uses a fixed colour instead of a theme accent.")
            elif clr is not None and not meant and clr != order[i % len(order)]:
                _f(findings, 9, n, f"chart series {i + 1} is {clr}; the template's order gives {order[i % len(order)]}.")
        for d in ser.findall(f"{{{C}}}dPt"):
            idx = int(d.find(f"{{{C}}}idx").get("val"))
            clr, fixed = scheme(d)
            if fixed:
                _f(findings, 9, n, "a chart point uses a fixed colour instead of a theme accent.")
            if reserved and clr == reserved and not (idx < len(vals) and vals[idx] < 0):
                _f(findings, 9, n, f"the reserved colour ({reserved}) is used on a number that is not negative.")
            if reserved and clr != reserved and idx < len(vals) and vals[idx] < 0 and not pie:
                _f(findings, 9, n, "a negative number is not in the reserved colour.")
        if reserved:
            clr, _ = scheme(ser)
            if clr == reserved:
                _f(findings, 9, n, f"a whole series uses the reserved colour ({reserved}); it is only for negative numbers.")
            if not pie and any(v < 0 for v in vals):
                neg = {int(d.find(f"{{{C}}}idx").get("val")) for d in ser.findall(f"{{{C}}}dPt") if scheme(d)[0] == reserved}
                miss = [j for j, v in enumerate(vals) if v < 0 and j not in neg]
                if miss and "line" not in kinds[0].lower() and "area" not in kinds[0].lower():
                    _f(findings, 9, n, "a negative number is not in the reserved colour.")
    if rl.get("no_gridlines", True) and cs.find(f".//{{{C}}}majorGridlines") is not None:
        _f(findings, 9, n, "the chart has gridlines.")
    if rl.get("data_labels", True):
        on = any(d.find(f"{{{C}}}showVal") is not None and d.find(f"{{{C}}}showVal").get("val") in ("1", "true") for d in cs.iter(f"{{{C}}}dLbls"))
        if not on:
            _f(findings, 9, n, "the chart has no data labels.")
    for sz in re.findall(rb' sz="(\d+)"', part.blob):
        if int(sz) / 100 < floor:
            _f(findings, 8, n, f"chart text is set at {int(sz) / 100:g} pt, under the {floor:g} pt minimum.")
            break


def _render_check(deck_path, prs, cat, findings):
    """12: draw the deck and compare the logo and tag regions with the same regions on the first slide that shows the master."""
    import tempfile
    from .common import find_soffice, soffice_convert
    if not find_soffice():
        return
    import importlib.util
    if importlib.util.find_spec("pypdfium2") is None:
        return
    with tempfile.TemporaryDirectory() as td:
        try:                                   # the shared LibreOffice launcher: clean environment, own profile, kept session
            pdf = soffice_convert(deck_path, "pdf", td)
        except Exception:  # noqa: BLE001 - an optional check never fails the deck
            return
        if not pdf.exists():
            return
        from meshpool_harness import pdfium_lock as PL
        with PL.LOCK:                          # PDFium is not thread-safe: the app-wide lock
            doc = PL.checkout(pdf)
            try:
                pages = []
                for i in range(len(doc)):
                    pg = doc[i]
                    try:
                        pages.append(PL.page_image(pg, scale=50 / 72, mode=""))
                    finally:
                        pg.close()
            finally:
                PL.checkin(doc)
        ref = {}
        for n, (sl, pg) in enumerate(zip(prs.slides, pages), 1):
            lay = next((x for x in cat.layouts if x.layout._element is sl.slide_layout._element), None)
            if lay is None or not lay.shows_master:
                continue
            im = pg.convert("L")
            sx = im.width / cat.size[0]
            for name in ("HRC_Logo", "HRC_Tag"):
                for sh in sl.slide_layout.slide_master.shapes:
                    if sh.name == name:
                        box = (int(sh.left / EMU * sx), int(sh.top / EMU * sx), int((sh.left + sh.width) / EMU * sx), int((sh.top + sh.height) / EMU * sx))
                        crop = list(im.crop(box).getdata())
                        if name not in ref:
                            ref[name] = crop
                        else:
                            diff = sum(abs(a - b) for a, b in zip(ref[name], crop)) / max(len(crop), 1)
                            if diff > 18:
                                _f(findings, 12, n, f"the {name.split('_')[1].lower()} is covered or changed when the slide is drawn.")


def is_strict_deck(path: str) -> bool:
    """Was this deck built by the follow-my-template builder? Its slides carry 'strict:<role>' in their name."""
    import zipfile
    try:
        with zipfile.ZipFile(path) as z:
            return any(b"strict:" in z.read(n)[:3000] for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n))
    except Exception:  # noqa: BLE001
        return False


def plain(res: dict, limit: int = 12) -> str:
    """The findings as a few plain sentences for the person who asked for the deck."""
    if res.get("ok"):
        return "The deck follows your template."
    lines = [f["message"][0].upper() + f["message"][1:] for f in res["findings"][:limit]]
    more = len(res["findings"]) - limit
    return "\n".join(lines) + (f"\nAnd {more} more." if more > 0 else "")
