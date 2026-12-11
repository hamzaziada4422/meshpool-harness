#!/usr/bin/env python3
"""deckkit: profile a .pptx template, fill it from a JSON spec, and check the result.

Commands
  profile   TEMPLATE.pptx [-o profile.json]       slot map of every slide: shapes, ids, boxes, font sizes, capacity
  fill      DECK.pptx SPEC.json -o OUT.pptx        write text, tables and chart data into existing shapes by shape id
  fitcheck  DECK.pptx [--slides 2,3]               measure wrapped text against each box before rendering
  leftovers TEMPLATE.pptx DECK.pptx                text still identical to the template's sample text, plus placeholder patterns
  integrity TEMPLATE.pptx DECK.pptx                masters, layouts and theme must be byte-identical to the template
  overlaps  DECK.pptx [--slides 2,3]               text overlapping other shapes, shapes off the slide
  numbers   DECK.pptx                              every number on every slide, plus raw-float and chart number-format flags
  search    --kb KB [--category c --scope s --text t --sheet out.jpg]   find library slides and components
  place     DECK.pptx COMPONENT.pptx --slide N --x --y --w --h -o OUT  drop a library component into a box
  icons     FOLDER --index icons.jsonl  |  icons icons.jsonl --query "growth chart"   index or search icons
  iconpng   ICON.svg --color 03473A --bg FFFFFF -o icon.png         recolor and flatten an icon for PowerPoint
  addimage  DECK.pptx IMG.png --slide N --x --y --w -o OUT           place an icon, logo or picture
  idmap     DECK.pptx --slide N -o ids.png                           the slide rendered with every slot's shape id drawn on it

Structural work (duplicate, reorder, delete slides) is NOT done here: use the pptx skill's
add_slide.py, <p:sldIdLst> edits and clean.py first, then fill.
"""
import argparse, copy, json, re, subprocess, sys, zipfile
from functools import lru_cache

import kitenv
kitenv.need("lxml", "pptx", "PIL")
kitenv.use_soffice()

from lxml import etree

from pptx import Presentation
from pptx.util import Emu
from pptx.enum.shapes import MSO_SHAPE_TYPE

EMU_IN = 914400
PLACEHOLDER_RE = re.compile(r"\bx{3,}\b|^(?:Logo|Flag)$|lorem|ipsum|\bTODO\b|\[insert|click to (add|edit)|this.*(page|slide).*layout", re.I)


# ---------- helpers ----------

def _stype(shape):
    """python-pptx raises NotImplementedError for shapes it does not know (some SmartArt, ink, 3D models)."""
    try:
        return shape.shape_type
    except NotImplementedError:
        return None

def inches(v):
    return round(Emu(v or 0).inches, 3)


def theme_fonts(prs):
    """Major/minor Latin fonts from the first master's theme."""
    out = {}
    master = prs.slide_masters[0]
    for rel in master.part.rels.values():
        if rel.reltype.endswith("/theme"):
            xml = rel.target_part.blob.decode("utf8", "ignore")
            for kind in ("major", "minor"):
                m = re.search(rf"<a:{kind}Font>\s*<a:latin typeface=\"([^\"]*)\"", xml)
                if m:
                    out[kind] = m.group(1)
    return out


SZ = re.compile(r'<a:(?:defRPr|rPr|endParaRPr)[^>]*\bsz="(\d+)"')
LATIN = re.compile(r'<a:latin typeface="([^"]+)"')


def is_title_ph(shape):
    return shape.is_placeholder and str(shape.placeholder_format.type).split(".")[-1].split(" ")[0] in ("TITLE", "CENTER_TITLE")


def inherited(shape):
    """(size_pt, font) a placeholder inherits from its layout placeholder, then the master text styles."""
    if not shape.is_placeholder:
        return None, None
    size = font = None
    try:
        slide = shape.part.slide
        lph = slide.slide_layout.placeholders.get(idx=shape.placeholder_format.idx)
        if lph is not None:
            x = lph._element.xml
            m = SZ.search(x); size = int(m.group(1)) / 100 if m else None
            m = LATIN.search(x); font = m.group(1) if m else None
        if size is None:
            mx = slide.slide_layout.slide_master._element.xml
            style = "titleStyle" if is_title_ph(shape) else "bodyStyle"
            blk = re.search(rf"<p:{style}>(.*?)</p:{style}>", mx, re.S)
            if blk:
                m = re.search(r'<a:lvl1pPr.*?sz="(\d+)"', blk.group(1), re.S)
                size = int(m.group(1)) / 100 if m else None
                if font is None:
                    m = LATIN.search(blk.group(1)); font = m.group(1) if m else None
    except Exception:  # noqa: S110 - a theme part that cannot be read leaves the font unnamed; the profile says so
        pass
    return size, font


def run_font(run, para, shape, tfonts):
    """Best-effort effective font name and size (pt) of a run: run, paragraph, shape, layout, master."""
    f = run.font if run is not None else None
    name = f.name if f is not None and f.name else None
    size = f.size.pt if f is not None and f.size else None
    if size is None and para is not None and para.font.size:
        size = para.font.size.pt
    if name is None and para is not None and para.font.name:
        name = para.font.name
    if size is None:
        m = SZ.search(shape._element.xml)
        size = int(m.group(1)) / 100 if m else None
    if size is None or name is None:
        isz, ifont = inherited(shape)
        size = size or isz
        name = name or ifont
    size = size or 18.0
    major = is_title_ph(shape)
    if name is None or name.startswith("+mj"):
        name = tfonts.get("major" if (major or (name or "").startswith("+mj")) else "minor", "Calibri")
    elif name.startswith("+mn"):
        name = tfonts.get("minor", "Calibri")
    return name, float(size)


# metric-compatible substitutes: same character widths, so render QA stays trustworthy
METRIC_TWIN = {"calibri": "carlito", "cambria": "caladea", "arial": "liberation sans",
               "helvetica": "liberation sans", "times new roman": "liberation serif", "courier new": "liberation mono",
               "segoe ui": "selawik", "segoe ui semibold": "selawik", "segoe ui light": "selawik"}

# Selawik ships with the harness (engines/forge/fonts): the open font with Segoe UI's metrics, so fit checks are exact on
# machines without Segoe UI (every Mac and Linux box). The path is looked up beside the kit when it sits in the app.
_BUNDLED = {"segoe ui": "Selawik"}


def _bundled_font(name, bold):
    fam = _BUNDLED.get(name.lower())
    if not fam:
        return None
    from pathlib import Path
    for parent in Path(__file__).resolve().parents:
        f = parent / "forge" / "fonts" / f"{fam}-{'Bold' if bold else 'Regular'}.ttf"
        if f.is_file():
            return str(f)
    return None


@lru_cache(None)
def font_file(name, bold=False):
    """Path of the font file fontconfig would use, and whether it renders true to width."""
    pat = f"{name}:bold" if bold else name
    bundled = _bundled_font(name, bold)
    if bundled:                                              # Segoe UI measured with Selawik: same widths, exact fit
        return bundled, True
    try:
        out = subprocess.run(["fc-match", "-f", "%{file}|%{family}", pat], capture_output=True, text=True).stdout
        path, fam = out.split("|", 1)
        fam = fam.lower()
        ok = name.lower() in fam or METRIC_TWIN.get(name.lower(), "\0") in fam
        return path, ok
    except Exception:
        return None, False


@lru_cache(None)
def pil_font(name, size_pt, bold=False):
    from PIL import ImageFont
    path, _ = font_file(name, bold)
    try:
        return ImageFont.truetype(path, int(round(size_pt * 10)))  # 10 px per pt, scaled below
    except Exception:
        return None


def text_width_in(text, name, size_pt, bold=False):
    f = pil_font(name, size_pt, bold)
    if f is None:
        return len(text) * size_pt * 0.52 / 72
    return f.getlength(text) / 10 / 72  # px at 10px/pt -> pt -> in


def wrap_lines(text, width_in, name, size_pt, bold=False):
    """Number of lines text needs when wrapped at spaces inside width_in."""
    if width_in <= 0:
        return 999
    lines = 0
    for hard in text.split("\n") or [""]:
        words, cur = hard.split(" "), ""
        n = 1
        for w in words:
            trial = (cur + " " + w).strip()
            if text_width_in(trial, name, size_pt, bold) <= width_in or not cur:
                cur = trial
            else:
                n += 1
                cur = w
        lines += n
    return lines


def insets(shape):
    tf = shape.text_frame
    l = inches(tf.margin_left) if tf.margin_left is not None else 0.1
    r = inches(tf.margin_right) if tf.margin_right is not None else 0.1
    t = inches(tf.margin_top) if tf.margin_top is not None else 0.05
    b = inches(tf.margin_bottom) if tf.margin_bottom is not None else 0.05
    return l, r, t, b


def iter_shapes(shapes, depth=0):
    for s in shapes:
        yield s, depth
        if _stype(s) == MSO_SHAPE_TYPE.GROUP:
            yield from iter_shapes(s.shapes, depth + 1)


def abs_box(s):
    """A shape's box in slide coordinates (EMU), with every enclosing group's transform applied.
    python-pptx reports group children in the group's own child coordinate space."""
    x, y, w, h = s.left or 0, s.top or 0, s.width or 0, s.height or 0
    A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
    el = s._element.getparent()
    while el is not None and el.tag == P + "grpSp":
        xf = el.find(P + "grpSpPr/" + A + "xfrm")
        if xf is not None and xf.find(A + "chExt") is not None:
            off, ext = xf.find(A + "off"), xf.find(A + "ext")
            choff, chext = xf.find(A + "chOff"), xf.find(A + "chExt")
            cw, ch = int(chext.get("cx")) or 1, int(chext.get("cy")) or 1
            kx, ky = int(ext.get("cx")) / cw, int(ext.get("cy")) / ch
            x = int(off.get("x")) + (x - int(choff.get("x"))) * kx
            y = int(off.get("y")) + (y - int(choff.get("y"))) * ky
            w, h = w * kx, h * ky
        el = el.getparent()
    return x, y, w, h


def find_shape(slide, sid):
    for s, _ in iter_shapes(slide.shapes):
        if s.shape_id == int(sid):
            return s
    raise KeyError(f"shape id {sid} not on slide")


# ---------- profile ----------
def cmd_profile(a):
    prs = Presentation(a.template)
    tf = theme_fonts(prs)
    fonts_used = set(tf.values())
    slides = []
    for i, slide in enumerate(prs.slides, 1):
        hidden = slide._element.get("show") == "0"
        entry = {"slide": i, "hidden": hidden, "layout": slide.slide_layout.name, "shapes": []}
        for s, depth in iter_shapes(slide.shapes):
            bx, by, bw, bh = abs_box(s)  # slide coordinates, group transforms applied
            d = {"id": s.shape_id, "name": s.name, "depth": depth, "kind": str(_stype(s)).split(".")[-1].split(" ")[0],
                 "x": inches(int(bx)), "y": inches(int(by)), "w": inches(int(bw)), "h": inches(int(bh))}
            if s.is_placeholder:
                d["ph_idx"] = s.placeholder_format.idx
                d["ph_type"] = str(s.placeholder_format.type).split(".")[-1].split(" ")[0]
            if s.has_text_frame and s.text_frame.text.strip():
                paras = s.text_frame.paragraphs
                r0 = next((r for p in paras for r in p.runs), None)
                name, size = run_font(r0, paras[0], s, tf)
                fonts_used.add(name)
                l, r, t, b = insets(s)
                avg_char = text_width_in("abcdefghijklmnopqrstuvwxyz ", name, size) / 27
                d.update({"text": s.text_frame.text[:200], "paragraphs": len(paras), "font": name, "size_pt": size,
                          "cap_lines": max(1, int((inches(s.height) - t - b) / (size * 1.2 / 72))),
                          "cap_chars_per_line": max(1, int((inches(s.width) - l - r) / avg_char)) if avg_char else None,
                          "has_field": "<a:fld" in s._element.xml})
            if s.has_table:
                tbl = s.table
                d["table"] = {"rows": len(tbl.rows), "cols": len(tbl.columns),
                              "header": [c.text for c in tbl.rows[0].cells]}
            if getattr(s, "has_chart", False) and s.has_chart:
                ch = s.chart
                d["chart"] = {"type": str(ch.chart_type).split(".")[-1].split(" ")[0],
                              "series": [p.name for p in ch.plots[0].series] if ch.plots else [],
                              "categories": list(ch.plots[0].categories) if ch.plots else []}
            entry["shapes"].append(d)
        slides.append(entry)
    fonts = {f: font_file(f)[1] for f in sorted(fonts_used) if f}
    prof = {"file": a.template, "size_in": [inches(prs.slide_width), inches(prs.slide_height)],
            "theme_fonts": tf, "fonts_installed": fonts,
            "layouts": [l.name for m in prs.slide_masters for l in m.slide_layouts], "slides": slides}
    out = json.dumps(prof, indent=1, ensure_ascii=False)
    if a.o:
        open(a.o, "w").write(out)
        missing = [f for f, ok in fonts.items() if not ok]
        print(f"profile written: {a.o} ({len(slides)} slides)")
        if missing:
            print("WARNING fonts not installed, render QA will substitute:", ", ".join(missing))
    else:
        print(out)


# ---------- fill ----------
def set_paragraphs(shape, items):
    """Replace a text frame's paragraphs with items, keeping the template's paragraph and run formatting.

    items: list of str, or dict {"text": str, "bold": bool, "level": int,
                                 "runs": [[text, {"bold": true, "italic": false}], ...]}.
    Paragraph k copies the template's k-th paragraph that has text (or its last one). Empty spacer
    paragraphs between bullets in the template are kept between the new ones, so bullet spacing survives.
    In "runs", bold and italic are set on every run (missing means off); run k copies the format of the
    template paragraph's run k (or its last run), so size, color and font stay the template's.
    """
    A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    txBody = shape.text_frame._txBody
    ps = txBody.findall(A + "p")
    has_text = lambda p: any((t.text or "").strip() for t in p.iter(A + "t"))
    if any(x.get("type") == "slidenum" for p in ps for x in p.findall(A + "fld")):
        return  # slide-number boxes keep their field
    content = [p for p in ps if has_text(p)] or ps[:1]
    idx = [i for i, p in enumerate(ps) if has_text(p)]
    spacer = next((ps[i] for i in range(len(ps)) if idx and idx[0] < i < idx[-1] and not has_text(ps[i])), None)
    anchor = ps[0]
    new_ps = []
    for k in range(len(items)):
        new_ps.append(copy.deepcopy(content[min(k, len(content) - 1)]))
        if spacer is not None and k < len(items) - 1:
            new_ps.append(copy.deepcopy(spacer))
    for p_new in new_ps:
        anchor.addprevious(p_new)
    for p in ps:
        txBody.remove(p)
    fill_ps = new_ps[::2] if spacer is not None else new_ps
    for p_el, item in zip(fill_ps, items):
        if isinstance(item, str):
            item = {"text": item}
        explicit = "runs" in item
        runs = item.get("runs") or [[item.get("text", ""), {"bold": item.get("bold")}]]
        for x in p_el.findall(A + "fld"):  # fields (think-cell labels, dates) become plain runs
            r_new = p_el.makeelement(A + "r", {})
            rpr = x.find(A + "rPr")
            if rpr is not None:
                r_new.append(copy.deepcopy(rpr))
            t_new = p_el.makeelement(A + "t", {}); t_new.text = (x.find(A + "t").text if x.find(A + "t") is not None else "")
            r_new.append(t_new)
            x.addprevious(r_new); p_el.remove(x)
        r_els = p_el.findall(A + "r")
        templates = [copy.deepcopy(x) for x in r_els]
        for r in r_els + p_el.findall(A + "br"):
            p_el.remove(r)
        end = p_el.find(A + "endParaRPr")
        for k, run in enumerate(runs):
            txt, opt = (run[0], run[1] if len(run) > 1 else {}) if isinstance(run, (list, tuple)) else (run, {})
            opt = opt or {}
            template_r = templates[min(k, len(templates) - 1)] if templates else None
            if template_r is not None:
                r = copy.deepcopy(template_r)
            else:
                r = p_el.makeelement(A + "r", {})
                rpr0 = p_el.makeelement(A + "rPr", {"lang": "en-US"})
                if end is not None:
                    rpr0.attrib.update({k_: v for k_, v in end.attrib.items() if k_ in ("sz", "b", "i", "lang")})
                    for child in end:
                        rpr0.append(copy.deepcopy(child))
                r.append(rpr0)
                r.append(p_el.makeelement(A + "t", {}))
            r.find(A + "t").text = txt
            rpr = r.find(A + "rPr")
            if rpr is None:
                rpr = p_el.makeelement(A + "rPr", {"lang": "en-US"}); r.insert(0, rpr)
            if explicit:
                rpr.set("b", "1" if opt.get("bold") else "0")
                rpr.set("i", "1" if opt.get("italic") else "0")
            elif opt.get("bold") is not None:
                rpr.set("b", "1" if opt["bold"] else "0")
            if end is not None:
                end.addprevious(r)
            else:
                p_el.append(r)
        if "level" in item:
            ppr = p_el.find(A + "pPr")
            if ppr is None:
                ppr = p_el.makeelement(A + "pPr", {})
                p_el.insert(0, ppr)
            ppr.set("lvl", str(item["level"]))


def chart_users(prs, part):
    return sum(1 for sl in prs.slides for r in sl.part.rels.values() if not r.is_external and r.target_part is part)


def unshare_chart(prs, slide, gframe):
    """Give a duplicated slide its own copy of a chart part (and its workbook, style and color parts).

    add_slide.py duplicates a slide by reference, so both slides point at one chart part:
    without this, replacing data on the copy also changes the original.
    """
    from pptx.opc.package import Part, XmlPart
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from pptx.parts.chart import ChartPart
    old = gframe.chart_part
    pkg = old.package

    def fresh(pn):
        return pkg.next_partname(re.sub(r"\d+(?=\.\w+$)", "%d", str(pn)))

    new = ChartPart.load(fresh(old.partname), old.content_type, pkg, old.blob)
    remap = {}
    for rId, rel in old.rels.items():
        if rel.is_external:
            remap[rId] = new.relate_to(rel.target_ref, rel.reltype, is_external=True)
            continue
        t = rel.target_part
        cls = XmlPart if t.content_type.endswith("+xml") else Part
        copy_part = cls.load(fresh(t.partname), t.content_type, pkg, t.blob)
        remap[rId] = new.relate_to(copy_part, rel.reltype)
    R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
    for el in new._element.iter():
        if el.get(R) in remap:
            el.set(R, remap[el.get(R)])
    new_rId = slide.part.relate_to(new, RT.CHART)
    for el in gframe._element.iter():
        if el.tag.endswith("}chart") and el.get(R):
            old_rId = el.get(R)
            el.set(R, new_rId)
            slide.part.drop_rel(old_rId)
    return new


def cmd_fill(a):
    prs = Presentation(a.deck)
    spec = json.load(open(a.spec))
    slides = list(prs.slides)
    log = []
    for s_spec in spec["slides"]:
        slide = slides[s_spec["slide"] - 1]
        for sid, items in s_spec.get("text", {}).items():
            set_paragraphs(find_shape(slide, sid), items if isinstance(items, list) else [items])
            log.append(f"slide {s_spec['slide']} shape {sid}: text")
        for sid, rows in s_spec.get("table", {}).items():
            tbl = find_shape(slide, sid).table
            for ri, row in enumerate(rows):
                for ci, val in enumerate(row):
                    if val is None or ri >= len(tbl.rows) or ci >= len(tbl.columns):
                        continue
                    cell = tbl.cell(ri, ci)
                    set_paragraphs(cell, val if isinstance(val, list) else [str(val)])
            log.append(f"slide {s_spec['slide']} shape {sid}: table {len(rows)} rows")
        for sid, cd in s_spec.get("chart", {}).items():
            from pptx.chart.data import CategoryChartData
            data = CategoryChartData()
            data.categories = cd["categories"]
            for name, vals in cd["series"].items():
                data.add_series(name, vals)
            gf = find_shape(slide, sid)
            if chart_users(prs, gf.chart_part) > 1:
                unshare_chart(prs, slide, gf)
                gf = find_shape(slide, sid)
                log.append(f"slide {s_spec['slide']} shape {sid}: chart part was shared, copied first")
            gf.chart.replace_data(data)  # rewrites the chart XML and its embedded workbook
            ch = gf.chart
            C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
            vals = [v for vs in cd["series"].values() for v in vs if isinstance(v, (int, float))]
            for ax in ch._chartSpace.iter(C + "valAx"):  # a fixed axis sized for the sample data clips new data
                sc = ax.find(C + "scaling")
                mx, mn = sc.find(C + "max"), sc.find(C + "min")
                if vals and ((mx is not None and max(vals) > float(mx.get("val"))) or (mn is not None and min(vals) < float(mn.get("val")))):
                    for el in (mx, mn):
                        if el is not None:
                            sc.remove(el)
                    log.append(f"slide {s_spec['slide']} shape {sid}: value axis bounds were fixed for the sample data; set to automatic")
            if cd.get("point_colors"):  # one color per point: hex (FF8800) or a theme slot (accent1, tx1) that follows a rebrand
                from pptx.dml.color import RGBColor
                from pptx.enum.dml import MSO_THEME_COLOR
                ser = ch.plots[0].series[0]
                for i, c in enumerate(cd["point_colors"]):
                    fill = ser.points[i].format.fill
                    fill.solid()
                    if re.fullmatch(r"[0-9A-Fa-f]{6}", c):
                        fill.fore_color.rgb = RGBColor.from_string(c)
                    else:
                        fill.fore_color.theme_color = getattr(MSO_THEME_COLOR, {"tx1": "TEXT_1", "tx2": "TEXT_2", "bg1": "BACKGROUND_1", "bg2": "BACKGROUND_2"}.get(c, c.upper()))
            elif "<c:dPt>" in ch._chartSpace.xml:
                log.append(f"slide {s_spec['slide']} shape {sid}: WARNING per-point colors kept by position from the template; pass point_colors")
            if cd.get("label_format"):  # e.g. "#,##0.0" so labels never show raw floats
                # set it on every label group, plot level and series level: series-level labels win in PowerPoint
                for dl in ch._chartSpace.iter(C + "dLbls"):
                    nf = dl.find(C + "numFmt")
                    if nf is None:
                        nf = dl.makeelement(C + "numFmt", {})
                        kids = dl.findall(C + "dLbl")
                        (kids[-1].addnext(nf) if kids else dl.insert(0, nf))
                    nf.set("formatCode", cd["label_format"]); nf.set("sourceLinked", "0")
                for dl in ch._chartSpace.iter(C + "dLbl"):
                    nf = dl.find(C + "numFmt")
                    if nf is not None:
                        nf.set("formatCode", cd["label_format"]); nf.set("sourceLinked", "0")
            log.append(f"slide {s_spec['slide']} shape {sid}: chart data")
        for sid in s_spec.get("delete", []):
            el = find_shape(slide, sid)._element
            el.getparent().remove(el)
            # an animation that targets the deleted shape makes PowerPoint offer a repair: drop <p:timing>
            t = slide._element.find("{http://schemas.openxmlformats.org/presentationml/2006/main}timing")
            if t is not None and f'spid="{sid}"' in etree.tostring(t).decode():
                slide._element.remove(t)
                log.append(f"slide {s_spec['slide']}: removed <p:timing> (animated shape deleted)")
            log.append(f"slide {s_spec['slide']} shape {sid}: deleted")
        if "notes" in s_spec:
            slide.notes_slide.notes_text_frame.text = s_spec["notes"]
    prs.save(a.o)
    print("\n".join(log))
    print(f"saved {a.o}")


# ---------- fitcheck ----------
def _ptext(p):
    """All text in a paragraph, fields included (think-cell labels are fields)."""
    return "".join(t.text or "" for t in p._p.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}t"))


def _line_width(s, tf):
    """Width of the widest paragraph set on one line, in inches (for labels that sit beside other shapes)."""
    w = 0.0
    for p in s.text_frame.paragraphs:
        txt = _ptext(p)
        r0 = p.runs[0] if p.runs else None
        name, size = run_font(r0, p, s, tf)
        w = max(w, text_width_in(txt, name, size, bool(r0 and r0.font.bold)) if txt else 0)
    return w


def _need_inches(s, tf):
    l, r, t, b = insets(s)
    w = inches(s.width) - l - r
    h = inches(s.height) - t - b
    need = 0.0
    for p in s.text_frame.paragraphs:
        txt = _ptext(p)
        r0 = p.runs[0] if p.runs else None
        name, size = run_font(r0, p, s, tf)
        bold = bool(r0 and r0.font.bold)
        n = wrap_lines(txt, w, name, size, bold) if txt else 1
        need += n * size * 1.2 / 72
    return need, h


def cmd_fitcheck(a):
    prs = Presentation(a.deck)
    tf = theme_fonts(prs)
    want = {int(x) for x in a.slides.split(",")} if a.slides else None
    base = {}
    if a.baseline:  # the structure deck before filling: boxes the design already lets spill are not flagged
        bp = Presentation(a.baseline)
        btf = theme_fonts(bp)
        for i, slide in enumerate(bp.slides, 1):
            for s, _ in iter_shapes(slide.shapes):
                if s.has_text_frame and s.text_frame.text.strip() and s.width is not None and s.height is not None:
                    base[(i, s.shape_id)] = (_need_inches(s, btf)[0], _line_width(s, btf))
    problems = 0
    for i, slide in enumerate(prs.slides, 1):
        if want and i not in want:
            continue
        for s, _ in iter_shapes(slide.shapes):
            if not s.has_text_frame or not s.text_frame.text.strip():
                continue
            if s.width is None or s.height is None:
                continue
            need, h = _need_inches(s, tf)
            ratio = need / h if h > 0 else 9
            auto = "normAutofit" in s._element.xml or "spAutoFit" in s._element.xml
            flag = "OVERFLOW" if ratio > 1.02 else ("TIGHT" if ratio > 0.92 else None)
            if flag and (i, s.shape_id) in base and need <= base[(i, s.shape_id)][0] * 1.02:
                flag = None  # the template's own sample text spilled at least this far: a designed spill
            if not flag and (i, s.shape_id) in base:
                lw, bw = _line_width(s, tf), base[(i, s.shape_id)][1]
                box_w = inches(s.width)
                if bw and lw > bw * 1.25 and lw - bw > 0.3 and lw > box_w * 0.6:
                    # short labels and footers grow sideways into icons and neighbors without wrapping
                    print(f"slide {i:>2} shape {s.shape_id:>3} WIDER    {lw:.2f}in of text where the template had {bw:.2f}in; "
                          f"check what sits beside it  '{s.text_frame.text[:60]}'")
                    problems += 1
                    continue
            if flag:
                problems += 1
                print(f"slide {i:>2} shape {s.shape_id:>3} {flag:8} needs {need:.2f}in of {h:.2f}in "
                      f"({ratio:.0%}){' [autofit on]' if auto else ''}  '{s.text_frame.text[:60]}'")
    print(f"{problems} box(es) flagged" if problems else "no overflow predicted")
    sys.exit(1 if problems and a.strict else 0)


# ---------- leftovers ----------
def slide_texts(path):
    prs = Presentation(path)
    out = []
    for i, slide in enumerate(prs.slides, 1):
        for s, _ in iter_shapes(slide.shapes):
            if s.has_text_frame:
                for p in s.text_frame.paragraphs:
                    # all text in the paragraph, fields included (think-cell labels are fields)
                    t = "".join(x.text or "" for x in p._p.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}t")).strip()
                    if t:
                        out.append((i, s.shape_id, t))
            if s.has_table:
                for row in s.table.rows:
                    for c in row.cells:
                        t = c.text.strip()
                        if t:
                            out.append((i, s.shape_id, t))
    return out


def cmd_leftovers(a):
    sample = {t for _, _, t in slide_texts(a.template) if len(t) > 12}
    hits = 0
    for i, sid, t in slide_texts(a.deck):
        why = []
        if t in sample:
            why.append("unchanged from template")
        if PLACEHOLDER_RE.search(t):
            why.append("placeholder pattern")
        if why:
            hits += 1
            print(f"slide {i:>2} shape {sid:>3}: {', '.join(why)}: '{t[:70]}'")
    print(f"{hits} line(s) to review (footers and repeated labels can be intended)")


# ---------- integrity ----------
def _canon(blob):
    """Canonical XML (C14N), so a rewritten XML declaration or quote style is not a change."""
    from lxml import etree
    try:
        return etree.tostring(etree.fromstring(blob), method="c14n")
    except Exception:
        return blob


def cmd_integrity(a):
    za, zb = zipfile.ZipFile(a.template), zipfile.ZipFile(a.deck)
    pat = re.compile(r"ppt/(theme|slideMasters|slideLayouts)/[^/]+\.xml$")
    names = sorted(n for n in za.namelist() if pat.match(n))
    changed = []
    for n in names:
        if n not in zb.namelist():
            changed.append(f"missing  {n}")
        elif za.read(n) != zb.read(n) and _canon(za.read(n)) != _canon(zb.read(n)):
            changed.append(f"changed  {n}")
    print("\n".join(changed) if changed else f"OK: {len(names)} theme/master/layout parts identical to template")
    sys.exit(1 if changed else 0)


# ---------- numbers ----------
NUM = re.compile(r"(?<![\w.])[-+]?[$€£]?\d[\d,]*(?:\.\d+)?\s?(?:%|bn|Bn|mn|M|K|k|x|pp)?(?![\w])")


def cmd_numbers(a):
    for i, sid, t in slide_texts(a.deck):
        if re.fullmatch(r"\d{1,3}", t):  # a page number on its own
            continue
        nums = [n.strip() for n in NUM.findall(t)]
        raw = [n for n in nums if re.search(r"\.\d{4,}", n)]  # unformatted floats, e.g. 0.38675372
        if nums:
            print(f"slide {i:>2} shape {sid:>3}: {', '.join(nums)}  | {t[:70]}" + ("   RAW FLOAT: format it" if raw else ""))
    # chart data labels are numbers too: flag charts whose label format shows raw floats
    prs = Presentation(a.deck)
    for i, slide in enumerate(prs.slides, 1):
        for s, _ in iter_shapes(slide.shapes):
            if getattr(s, "has_chart", False) and s.has_chart:
                xml = s.chart._chartSpace.xml
                vals = [float(v) for v in re.findall(r"<c:v>(-?\d+\.\d+)</c:v>", xml)]
                fmt = re.search(r'<c:numFmt formatCode="([^"]+)"', xml)
                long_ = [v for v in vals if len(repr(v).split(".")[1]) > 3]
                if long_ and (not fmt or fmt.group(1) == "General"):
                    print(f"slide {i:>2} chart {s.shape_id:>3}: {len(long_)} values with long decimals and no number format; set numFmt (e.g. '0.0')")


# ---------- asset library: search ----------
def cmd_search(a):
    """Query one or more slide libraries (each a folder with library/components.db, SQLite + FTS5).

    Results from all libraries are merged: house template pieces first (client-free), then your exemplar
    cut-outs, then your other uploads,
    then consulting-grade packs, then business packs.
    """
    import sqlite3, os
    rank = {"house": 0, "exemplar": 1, "example": 2, "consulting_grade": 3, "business": 4, "general": 5}
    tiers = a.tiers.split(",") if a.tiers else ["house", "exemplar", "example", "consulting_grade", "business"]
    cols = ["id", "scope", "category", "subcategory", "tier", "n_nodes", "w_in", "h_in", "file", "thumb"]
    rows = []
    for kb in a.kb:
        db = os.path.join(kb, "library", "components.db")
        if not os.path.exists(db):
            print(f"no index at {db}", file=sys.stderr); continue
        con = sqlite3.connect(db)
        where, args = [], []
        if a.category:
            where.append("i.category = ?"); args.append(a.category)
        if a.scope:
            where.append("i.scope = ?"); args.append(a.scope)
        where.append("i.tier IN (%s)" % ",".join("?" * len(tiers))); args += tiers
        if a.nodes:
            lo, hi = a.nodes.split("-")
            where.append("i.n_nodes BETWEEN ? AND ?"); args += [int(lo), int(hi)]
        base = "SELECT " + ", ".join("i." + c for c in cols) + ", i.bytes FROM items i"
        q, qa = base, list(args)
        if a.text:
            q += " JOIN items_fts f ON f.id = i.id"
            qa_w = where + ["items_fts MATCH ?"]; qa += [a.text]
        else:
            qa_w = where
        q += " WHERE " + " AND ".join(qa_w) + " LIMIT 400"
        try:
            got = con.execute(q, qa).fetchall()
        except sqlite3.OperationalError:
            q = base + " WHERE " + " AND ".join(where + ["(i.title LIKE ? OR i.text_sample LIKE ?)"]) + " LIMIT 400"
            got = con.execute(q, args + [f"%{a.text}%", f"%{a.text}%"]).fetchall()
        rows += [(kb, r) for r in got]
    # visual richness from the thumbnail: share of non-white pixels. Near-blank items (a lone title,
    # a chart whose chart part was not carried over) are dropped; richer items rank higher.
    from PIL import Image
    def ink(kb, thumb):
        p = os.path.join(kb, thumb or "")
        if not thumb or not os.path.exists(p):
            return None
        im = Image.open(p).convert("L").resize((64, 40))
        px = list(im.get_flattened_data()) if hasattr(im, "get_flattened_data") else list(im.getdata())
        return sum(1 for v in px if v < 235) / len(px)
    scored = []
    for kb, r in rows:
        k = ink(kb, r[9])
        if k is not None and k < a.min_ink:
            continue
        scored.append((rank.get(r[4], 9), -(min(k, 0.45) if k is not None else 0.1), -(r[5] or 0), kb, r))
    scored.sort(key=lambda t: t[:3])
    rows = [(t[3], t[4]) for t in scored][: a.limit]
    for kb, r in rows:
        d = dict(zip(cols, r))
        d["file"] = os.path.join(kb, d["file"]); d["thumb"] = os.path.join(kb, d["thumb"] or "")
        print(json.dumps(d))
    if a.sheet and rows:
        # contact sheet of thumbnails so the model can look before choosing
        from PIL import Image, ImageDraw
        tiles = []
        for kb, r in rows:
            p = os.path.join(kb, r[9] or "")
            im = Image.open(p).convert("RGB") if r[9] and os.path.exists(p) else Image.new("RGB", (320, 180), "#EEEEEE")
            im.thumbnail((320, 200))
            tile = Image.new("RGB", (330, 225), "white"); tile.paste(im, (5, 5))
            ImageDraw.Draw(tile).text((6, 208), r[0][:52], fill="black")
            tiles.append(tile)
        n = 4
        sheet = Image.new("RGB", (n * 330, ((len(tiles) + n - 1) // n) * 225), "white")
        for k, t in enumerate(tiles):
            sheet.paste(t, ((k % n) * 330, (k // n) * 225))
        sheet.save(a.sheet, quality=85)
        print(f"thumbnail sheet: {a.sheet}")


# ---------- asset library: place a component onto a deck slide ----------
KEEP_NODES = {"sp", "grpSp", "graphicFrame", "pic", "cxnSp"}


def _node_xfrm(node):
    from pptx.oxml.ns import qn
    ln = etree.QName(node).localname
    if ln == "grpSp":
        return node.find(qn("p:grpSpPr")).find(qn("a:xfrm"))
    if ln == "graphicFrame":
        return node.find(qn("p:xfrm"))
    sppr = node.find(qn("p:spPr"))
    return sppr.find(qn("a:xfrm")) if sppr is not None else None


def copy_part_tree(src, dst_pkg):
    """Copy a part and every part it links to into another package; return the new top part."""
    from pptx.opc.package import Part, XmlPart
    from pptx.parts.chart import ChartPart

    def fresh(pn):
        return dst_pkg.next_partname(re.sub(r"\d+(?=\.\w+$)", "%d", str(pn)) if re.search(r"\d+\.\w+$", str(pn))
                                     else re.sub(r"(\.\w+)$", r"%d\1", str(pn)))
    cls = ChartPart if src.content_type.endswith("drawingml.chart+xml") else (XmlPart if src.content_type.endswith("+xml") else Part)
    new = cls.load(fresh(src.partname), src.content_type, dst_pkg, src.blob)
    if not hasattr(new, "_element"):
        return new
    remap = {}
    for rId, rel in src.rels.items():
        if rel.is_external:
            remap[rId] = new.relate_to(rel.target_ref, rel.reltype, is_external=True)
        else:
            remap[rId] = new.relate_to(copy_part_tree(rel.target_part, dst_pkg), rel.reltype)
    R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
    for el in new._element.iter():
        if el.get(R) in remap:
            el.set(R, remap[el.get(R)])
    return new


def cmd_place(a):
    """Copy every shape of a one-slide library component onto slide N, scaled into a box.

    Scheme colors inside the component (schemeClr) resolve against the deck's theme, so the
    component re-skins to the template. Pictures are copied; charts and embedded objects are
    skipped (build charts natively from data instead).
    """
    from pptx.oxml.ns import qn
    R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    prs = Presentation(a.deck)
    slide = list(prs.slides)[a.slide - 1]
    if a.clear:  # empty the target slide first; a full exemplar slide brings its own title and furniture
        for sh in list(slide.shapes):
            sh._element.getparent().remove(sh._element)
    src = Presentation(a.component).slides[0]
    nodes = [el for el in src.shapes._spTree if etree.QName(el).localname in KEEP_NODES]
    # bounding box of the component in source EMU
    boxes = []
    for n in nodes:
        xf = _node_xfrm(n)
        if xf is None or xf.find(qn("a:off")) is None:
            continue
        o, e = xf.find(qn("a:off")), xf.find(qn("a:ext"))
        boxes.append((int(o.get("x")), int(o.get("y")), int(o.get("x")) + int(e.get("cx")), int(o.get("y")) + int(e.get("cy"))))
    x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
    x1, y1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
    bw, bh = x1 - x0, y1 - y0
    tx, ty, tw, th = (int(v * EMU_IN) for v in (a.x, a.y, a.w, a.h))
    k = min(tw / bw, th / bh)  # keep proportions, fit inside the box
    ox = tx + (tw - bw * k) / 2 if a.center else tx
    oy = ty
    skipped, added, charts = 0, 0, 0
    next_id = max([s.shape_id for s, _ in iter_shapes(slide.shapes)] + [1]) + 1
    for n in nodes:
        new = copy.deepcopy(n)
        for cd in list(new.iter("{%s}custDataLst" % P_NS)):  # add-in tags (think-cell etc.) point at parts we don't copy
            cd.getparent().remove(cd)
        portable = True
        for el in new.iter():
            for key, v in list(el.attrib.items()):
                if key.startswith("{%s}" % R):
                    rel = src.part.rels.get(v) if hasattr(src.part.rels, "get") else src.part.rels[v]
                    if rel is None or rel.is_external:
                        continue
                    ct = rel.target_part.content_type
                    if "image" in ct:  # png, jpg, svg, emf: copied as parts, so SVG logos survive
                        img = copy_part_tree(rel.target_part, slide.part.package)
                        el.set(key, slide.part.relate_to(img, rel.reltype))
                    elif ct.endswith("drawingml.chart+xml"):
                        # carry the styled native chart over: chart part, workbook, style and color parts
                        new_chart = copy_part_tree(rel.target_part, slide.part.package)
                        el.set(key, slide.part.relate_to(new_chart, rel.reltype))
                        charts += 1
                    else:
                        portable = False
        if not portable:
            skipped += 1
            continue
        # scale every offset and extent in the subtree that is in slide space
        top = _node_xfrm(new)
        for xf in [top] if etree.QName(new).localname != "grpSp" else [top]:
            if xf is None:
                continue
            o, e = xf.find(qn("a:off")), xf.find(qn("a:ext"))
            o.set("x", str(int(ox + (int(o.get("x")) - x0) * k))); o.set("y", str(int(oy + (int(o.get("y")) - y0) * k)))
            e.set("cx", str(int(int(e.get("cx")) * k))); e.set("cy", str(int(int(e.get("cy")) * k)))
        if abs(k - 1) > 0.05:  # text scales with the shape, floored at the deck's minimum
            for r in new.iter("{%s}rPr" % A_NS, "{%s}defRPr" % A_NS, "{%s}endParaRPr" % A_NS):
                if r.get("sz"):
                    r.set("sz", str(max(int(a.min_pt * 100), int(int(r.get("sz")) * k))))
        if a.palette:
            reskin(new, a.palette.split(","))
        for c in new.iter("{%s}cNvPr" % P_NS):  # fresh ids so the slide stays valid
            c.set("id", str(next_id)); next_id += 1
        slide.shapes._spTree.append(new)
        added += 1
    prs.save(a.o)
    print(f"placed {added} shape(s) from {a.component} on slide {a.slide} at scale {k:.2f}"
          + (f"; carried {charts} native chart(s) with their styling: replace their data with fill" if charts else "")
          + (f"; skipped {skipped} non-portable (embedded object or diagram)" if skipped else ""))
    print("next: deckkit profile to get the new shape ids, then fill them")


A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"


def _lum(h):
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def reskin(node, palette):
    """Map every saturated hard-coded color in a component onto the deck palette, darkest to darkest.

    Whites, near-whites, blacks and greys are kept; a component's own scheme colors already
    follow the deck theme. palette: hex strings, e.g. ['03473A', '038569', 'BFBFBF'].
    """
    def saturated(h):
        r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
        return max(r, g, b) - min(r, g, b) > 30
    els = [e for e in node.iter("{%s}srgbClr" % A_NS) if saturated(e.get("val", "000000"))]
    src = sorted({e.get("val").upper() for e in els}, key=_lum)
    pal = sorted((p.upper() for p in palette), key=_lum)
    if not src or not pal:
        return
    mapping = {c: pal[min(len(pal) - 1, int(i * len(pal) / len(src)))] for i, c in enumerate(src)}
    for e in els:
        e.set("val", mapping[e.get("val").upper()])


def overlap_pairs(slide, W, H):
    """{(name1, name2): share} for text and object collisions on one slide, plus off-slide shapes."""
    out = {}
    boxes = []
    for s in slide.shapes:  # top level only: groups are designed units
        if s.width is None or _stype(s) == MSO_SHAPE_TYPE.LINE or "Connector" in s.name:
            continue
        boxes.append((s, s.left, s.top, s.left + s.width, s.top + s.height))
        if s.left < -9525 or s.top < -9525 or s.left + s.width > W + 9525 or s.top + s.height > H + 9525:
            out[("OFF SLIDE", s.name)] = 1.0

    def kind(sh):
        if sh.has_text_frame and sh.text_frame.text.strip():
            return "text"
        if _stype(sh) in (MSO_SHAPE_TYPE.PICTURE, MSO_SHAPE_TYPE.TABLE) or (getattr(sh, "has_chart", False) and sh.has_chart):
            return "object"
        return "panel"  # plain fills and outlines are backgrounds by design
    for k, (s1, l1, t1, r1, b1) in enumerate(boxes):
        for s2, l2, t2, r2, b2 in boxes[k + 1:]:
            ix, iy = min(r1, r2) - max(l1, l2), min(b1, b2) - max(t1, t2)
            if ix <= 0 or iy <= 0 or "panel" in (kind(s1), kind(s2)):
                continue
            small = min((r1 - l1) * (b1 - t1), (r2 - l2) * (b2 - t2)) or 1
            share = ix * iy / small
            if 0.05 < share < 0.95:
                out[tuple(sorted((s1.name, s2.name)))] = round(share, 2)
    return out


def cmd_overlaps(a):
    """Text and object collisions, and shapes off the slide.

    Designed slides layer text on shapes on purpose, so give a baseline: the template (after filling it)
    or the exemplar file (after placing one). Only collisions the baseline did not have, or that grew
    by more than 10 points, are reported.
    """
    prs = Presentation(a.deck)
    W, H = prs.slide_width, prs.slide_height
    want = {int(x) for x in a.slides.split(",")} if a.slides else None
    base = Presentation(a.baseline) if a.baseline else None
    n = 0
    for i, slide in enumerate(prs.slides, 1):
        if want and i not in want:
            continue
        pairs = overlap_pairs(slide, W, H)
        ref = {}
        if base is not None:
            bi = a.baseline_slide or i
            if bi <= len(base.slides):
                ref = overlap_pairs(list(base.slides)[bi - 1], base.slide_width, base.slide_height)
        for key, share in pairs.items():
            if key in ref and share <= ref[key] + 0.10:
                continue
            n += 1
            what = "OFF SLIDE" if key[0] == "OFF SLIDE" else f"OVERLAP {share:.0%} of the smaller"
            print(f"slide {i:>2} {what}: '{key[0]}' x '{key[1]}'" if key[0] != "OFF SLIDE" else f"slide {i:>2} OFF SLIDE: '{key[1]}'")
    print(f"{n} new collision(s)" + (" against the baseline" if base is not None else " (no baseline: expect some intended layering)"))


# ---------- icons ----------
def cmd_icons(a):
    """Index a folder of icons (svg/png) into icons.jsonl, or search an index by words."""
    import os
    if a.index:
        n = 0
        with open(a.index, "w") as out:
            for root, _, files in os.walk(a.folder):
                for f in files:
                    if f.lower().endswith((".svg", ".png")):
                        rel = os.path.relpath(os.path.join(root, f), a.folder)
                        words = re.split(r"[\\/_\-\s.]+", rel.lower())
                        style = next((w for w in words if w in ("line", "outline", "filled", "solid", "duotone", "thin", "bold", "regular", "light")), "")
                        out.write(json.dumps({"path": rel, "name": os.path.splitext(f)[0], "tags": [w for w in words if w and w not in ("svg", "png")], "style": style}) + "\n")
                        n += 1
        print(f"indexed {n} icons into {a.index}")
        return
    terms = [t.lower() for t in a.query.split()]
    hits = []
    for line in open(a.folder):  # folder = path of icons.jsonl when searching
        d = json.loads(line)
        score = sum(2 if t == d["name"].lower() else (1 if any(t in g for g in d["tags"]) else 0) for t in terms)
        if score and (not a.style or d["style"] == a.style):
            hits.append((score, d))
    for s, d in sorted(hits, key=lambda h: -h[0])[: a.limit]:
        print(json.dumps(d))


def cmd_iconpng(a):
    """Recolor a one-color SVG icon and rasterize it to a PNG flattened on its background color.

    PowerPoint handles flat RGB PNGs everywhere; an RGBA icon PNG is a known source of
    rejected images, so the icon is flattened onto the exact color it will sit on.
    """
    import tempfile, os
    svg = open(a.svg, encoding="utf8").read()
    svg = re.sub(r'fill="(?!none)[^"]*"', f'fill="#{a.color}"', svg)
    svg = re.sub(r'stroke="(?!none)[^"]*"', f'stroke="#{a.color}"', svg)
    svg = svg.replace("currentColor", f"#{a.color}")
    if 'fill="' not in svg.split(">", 1)[0]:
        svg = svg.replace("<svg", f'<svg fill="#{a.color}"', 1)
    with tempfile.NamedTemporaryFile("w", suffix=".svg", delete=False) as t:
        t.write(svg)
    tmp_png = t.name + ".png"
    subprocess.run(["rsvg-convert", "-w", str(a.size), "-h", str(a.size), "-o", tmp_png, t.name], check=True)
    from PIL import Image
    im = Image.open(tmp_png).convert("RGBA")
    bg = Image.new("RGBA", im.size, "#" + a.bg)
    Image.alpha_composite(bg, im).convert("RGB").save(a.o)
    os.unlink(t.name); os.unlink(tmp_png)
    print(f"icon written: {a.o} ({a.size}px, #{a.color} on #{a.bg})")


def cmd_idmap(a):
    """Render one slide and draw every text and chart box with its shape id, so slots can be mapped by eye."""
    import os, shutil, subprocess, tempfile
    from PIL import Image, ImageDraw
    prs = Presentation(a.deck)
    W, H = prs.slide_width, prs.slide_height
    slide = prs.slides[a.slide - 1]
    tmp = tempfile.mkdtemp(prefix="meshpool-lo-idmap-")   # a meshpool profile folder (lo_run.meshpool_profile)
    soffice = kitenv.find_soffice()
    if not soffice:
        sys.exit("idmap needs LibreOffice: install it or set SOFFICE to the soffice program")
    cmd = [soffice, "--headless", f"-env:UserInstallation=file://{tmp}/u", "--convert-to", "pdf", "--outdir", tmp, a.deck]
    try:                       # inside meshpool: the clean environment, the run cap and a crash retried (lo_run)
        from meshpool_harness import lo_run
        lo_run.run_soffice(cmd, 240)
    except ImportError:        # the kit on its own: LibreOffice as it is installed
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=240)
    pdf = os.path.join(tmp, os.path.splitext(os.path.basename(a.deck))[0] + ".pdf")
    subprocess.run(["pdftoppm", "-png", "-r", str(a.dpi), "-f", str(a.slide), "-l", str(a.slide), "-singlefile", pdf, os.path.join(tmp, "s")], check=True)
    im = Image.open(os.path.join(tmp, "s.png")).convert("RGB")
    sx, sy = im.size[0] / W, im.size[1] / H
    d = ImageDraw.Draw(im)
    n = 0
    for s, _ in iter_shapes(slide.shapes):
        if s.width is None or s.left is None:
            continue
        bx, by, bw, bh = abs_box(s)
        is_text = s.has_text_frame and s.text_frame.text.strip()
        is_obj = getattr(s, "has_chart", False) and s.has_chart or getattr(s, "has_table", False) and s.has_table
        if not (is_text or is_obj):
            continue
        x0, y0 = bx * sx, by * sy
        x1, y1 = (bx + bw) * sx, (by + bh) * sy
        color = (220, 40, 40) if is_obj else (20, 110, 230)
        d.rectangle([x0, y0, x1, y1], outline=color, width=1)
        tag = str(s.shape_id)
        tw = 6 * len(tag) + 4
        d.rectangle([x0, y0, x0 + tw, y0 + 11], fill=color)
        d.text((x0 + 2, y0), tag, fill="white")
        n += 1
    im.save(a.o)
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"{a.o}: {n} boxes (blue: text, red: chart or table) on slide {a.slide}")


def cmd_addimage(a):
    """Put a picture (an icon PNG, a logo) on slide N at an exact box, in inches."""
    from pptx.util import Inches
    prs = Presentation(a.deck)
    slide = list(prs.slides)[a.slide - 1]
    pic = slide.shapes.add_picture(a.image, Inches(a.x), Inches(a.y), Inches(a.w), Inches(a.h) if a.h else None)
    if a.alt:
        pic._element.nvPicPr.cNvPr.set("descr", a.alt)
    prs.save(a.o)
    print(f"picture added on slide {a.slide} as shape {pic.shape_id}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("profile"); p.add_argument("template"); p.add_argument("-o"); p.set_defaults(f=cmd_profile)
    p = sp.add_parser("fill"); p.add_argument("deck"); p.add_argument("spec"); p.add_argument("-o", required=True); p.set_defaults(f=cmd_fill)
    p = sp.add_parser("fitcheck"); p.add_argument("deck"); p.add_argument("--slides"); p.add_argument("--strict", action="store_true"); p.add_argument("--baseline", help="the unfilled structure deck: designed spills are not flagged"); p.set_defaults(f=cmd_fitcheck)
    p = sp.add_parser("leftovers"); p.add_argument("template"); p.add_argument("deck"); p.set_defaults(f=cmd_leftovers)
    p = sp.add_parser("integrity"); p.add_argument("template"); p.add_argument("deck"); p.set_defaults(f=cmd_integrity)
    p = sp.add_parser("numbers"); p.add_argument("deck"); p.set_defaults(f=cmd_numbers)
    p = sp.add_parser("overlaps", help="shapes overlapping text or leaving the slide")
    p.add_argument("deck"); p.add_argument("--slides"); p.add_argument("--baseline", help="template or exemplar file to compare with")
    p.add_argument("--baseline-slide", type=int, help="slide in the baseline to compare with (default: same number)")
    p.set_defaults(f=cmd_overlaps)
    p = sp.add_parser("search", help="find library slides and components")
    p.add_argument("--kb", required=True, action="append", help="library folder holding library/components.db; repeat to search several"); p.add_argument("--category")
    p.add_argument("--scope", choices=["full_slide", "partial_slide", "shape"]); p.add_argument("--text")
    p.add_argument("--nodes", help="e.g. 4-6"); p.add_argument("--tiers", help="default house,exemplar,example,consulting_grade,business")
    p.add_argument("--limit", type=int, default=8); p.add_argument("--sheet", help="write a thumbnail contact sheet")
    p.add_argument("--min-ink", type=float, default=0.06, help="drop near-blank items (share of non-white pixels)")
    p.set_defaults(f=cmd_search)
    p = sp.add_parser("place", help="place a library component on a slide")
    p.add_argument("deck"); p.add_argument("component"); p.add_argument("--slide", type=int, required=True)
    for k in ("x", "y", "w", "h"):
        p.add_argument("--" + k, type=float, required=True)
    p.add_argument("--min-pt", type=float, default=10); p.add_argument("--center", action="store_true")
    p.add_argument("--clear", action="store_true", help="empty the slide first (use when placing a whole exemplar slide)")
    p.add_argument("--palette", help="re-skin hard-coded colors, e.g. 03473A,038569,BFBFBF")
    p.add_argument("-o", required=True); p.set_defaults(f=cmd_place)
    p = sp.add_parser("icons", help="index an icon folder, or search an index")
    p.add_argument("folder", help="icon folder (with --index) or icons.jsonl (to search)")
    p.add_argument("--index"); p.add_argument("--query", default=""); p.add_argument("--style")
    p.add_argument("--limit", type=int, default=10); p.set_defaults(f=cmd_icons)
    p = sp.add_parser("iconpng", help="recolor an SVG icon and flatten it to PNG")
    p.add_argument("svg"); p.add_argument("--color", required=True); p.add_argument("--bg", default="FFFFFF")
    p.add_argument("--size", type=int, default=256); p.add_argument("-o", required=True); p.set_defaults(f=cmd_iconpng)
    p = sp.add_parser("idmap", help="render a slide with every text, chart and table box labeled by shape id")
    p.add_argument("deck"); p.add_argument("--slide", type=int, required=True); p.add_argument("-o", required=True)
    p.add_argument("--dpi", type=int, default=110); p.set_defaults(f=cmd_idmap)
    p = sp.add_parser("addimage", help="add a picture to a slide")
    p.add_argument("deck"); p.add_argument("image"); p.add_argument("--slide", type=int, required=True)
    for k in ("x", "y", "w"):
        p.add_argument("--" + k, type=float, required=True)
    p.add_argument("--h", type=float); p.add_argument("--alt"); p.add_argument("-o", required=True); p.set_defaults(f=cmd_addimage)
    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
