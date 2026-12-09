#!/usr/bin/env python3
"""make_house: turn one of your exemplar decks into a clean house template, for decks with no client template.

usage: make_house.py SRC.pptx --slides 1,2,7,19 -o HOUSE.pptx [--neutralize] [--palette OLD=NEW,...]
                     [--logo-part ppt/media/image3.png --logo new_logo.png] [--card house_card.md]

  --slides      slide numbers to keep, in the order wanted (numbers as in the source, hidden slides included)
  --neutralize  replace every slide's text with same-length placeholders (letters -> x, digits -> 0), so no
                client words or figures survive; layout text (firm wordmark, footers) is kept. Charts keep their
                data until the agent fills them; leftovers flags any chart still holding template data
  --rehue       target brand color: rotates every color in the source brand's hue family (theme, slides,
                charts, single-hue icons) to the target hue, keeping lightness, so the design survives a rebrand
  --palette     exact recolor of hard-coded and theme colors everywhere (slides, layouts, masters, theme, charts):
                e.g. 024739=0B3C5D,00A63C=14A38B. Use when the deck is for another brand
  --logo-part   a picture part used by the layouts (listed in the card) to replace with --logo
  --card        write a house card: kept slides, their archetype, title shape id, and pictures that look like
                client logos or flags (to replace or delete per deck)

The result is treated exactly like a client template (playbook path A): profile, duplicate, fill, check.
"""
import argparse, copy, os, re, shutil, subprocess, sys, tempfile, zipfile, json

import kitenv
kitenv.need("lxml", "pptx", "PIL", "numpy")
kitenv.use_soffice()

HERE = os.path.dirname(os.path.abspath(__file__))
_HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.environ.get("PPTX_SKILL_DIR") or next((p for p in (os.path.join(_HERE, "..", "third_party", "pptx"), "/mnt/skills/public/pptx")
                                                  if os.path.exists(os.path.join(p, "scripts", "clean.py"))), "/mnt/skills/public/pptx")


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"failed: {' '.join(cmd)}\n{r.stderr[-800:]}")
    return r.stdout


def keep_slides(src, order, out):
    tmp = tempfile.mkdtemp()
    zipfile.ZipFile(src).extractall(tmp)
    pres = os.path.join(tmp, "ppt", "presentation.xml")
    x = open(pres, encoding="utf8").read()
    ids = re.findall(r"<p:sldId [^>]*/>", x)
    if len(set(order)) < len(order):
        seen = set(); dup = [n for n in order if n in seen or seen.add(n)]
        print(f"slides listed twice are kept once: {sorted(set(dup))}; duplicate them with add_slide.py afterwards")
        seen = set(); order = [n for n in order if not (n in seen or seen.add(n))]
    missing = [n for n in order if n < 1 or n > len(ids)]
    if missing:
        sys.exit(f"source has {len(ids)} slides; not found: {missing}")
    x = re.sub(r"<p:sldIdLst>.*?</p:sldIdLst>", "<p:sldIdLst>" + "".join(ids[n - 1] for n in order) + "</p:sldIdLst>", x, flags=re.S)
    open(pres, "w", encoding="utf8").write(x)
    # unhide every kept slide
    rels = open(os.path.join(tmp, "ppt", "_rels", "presentation.xml.rels"), encoding="utf8").read()
    for n in order:
        rid = re.search(r'r:id="([^"]+)"', ids[n - 1]).group(1)
        target = re.search(rf'Id="{rid}"[^>]*Target="([^"]+)"', rels) or re.search(rf'Target="([^"]+)"[^>]*Id="{rid}"', rels)
        sp = os.path.join(tmp, "ppt", target.group(1))
        s = open(sp, encoding="utf8").read()
        s2 = re.sub(r'(<p:sld\b[^>]*?) show="0"', r"\1", s, count=1)
        if s2 != s:
            open(sp, "w", encoding="utf8").write(s2)
    strip_review(tmp)
    run([sys.executable, os.path.join(SKILL, "scripts", "clean.py"), tmp])
    if os.path.exists(out):
        os.remove(out)
    run(["bash", "-c", f'cd "{tmp}" && zip -qXrDy "{os.path.abspath(out)}" .'])
    shutil.rmtree(tmp)


def strip_review(root):
    """Remove review comments and comment authors: internal notes never travel into a house template."""
    for dirpath, _, files in os.walk(root):
        for f in files:
            if f.endswith(".rels"):
                p = os.path.join(dirpath, f)
                x = open(p, encoding="utf8").read()
                y = re.sub(r'<Relationship [^>]*Type="[^"]*(?:comments|commentAuthors|authors)"[^>]*/>', "", x)
                if y != x:
                    open(p, "w", encoding="utf8").write(y)
    sd = os.path.join(root, "ppt", "slides")
    for f in os.listdir(sd) if os.path.isdir(sd) else []:
        if f.endswith(".xml"):
            p = os.path.join(sd, f)
            x = open(p, encoding="utf8").read()
            y = re.sub(r'<p:ext uri="[^"]*">(?:(?!</p:ext>).)*commentRel(?:(?!</p:ext>).)*</p:ext>', "", x, flags=re.S)
            y = re.sub(r"<p:extLst>\s*</p:extLst>", "", y)
            if y != x:
                open(p, "w", encoding="utf8").write(y)
    for rel in ("ppt/comments", "ppt/commentAuthors.xml", "ppt/authors.xml"):
        full = os.path.join(root, rel)
        if os.path.isdir(full):
            shutil.rmtree(full)
        elif os.path.exists(full):
            os.remove(full)
    ct = os.path.join(root, "[Content_Types].xml")
    x = open(ct, encoding="utf8").read()
    y = re.sub(r'<Override PartName="/ppt/(?:comments/[^"]*|commentAuthors\.xml|authors\.xml)"[^>]*/>', "", x)
    open(ct, "w", encoding="utf8").write(y)


def neutral(text):
    return re.sub(r"\d", "0", re.sub(r"[^\W\d_]", lambda m: "X" if m.group(0).isupper() else "x", text))


def is_logo(pic):
    """A picture that is probably a client or competitor logo: wide, or multi-colored and larger than a flag chip."""
    import io
    import numpy as np
    from PIL import Image
    w, h = pic.width / 914400, pic.height / 914400
    if w / h > 1.6:
        return True
    try:
        im = Image.open(io.BytesIO(pic.image.blob)).convert("RGBA").resize((64, 64))
    except Exception:
        return False
    a = np.asarray(im).astype(np.float32) / 255
    rgb, al = a[..., :3], a[..., 3]
    d = rgb.max(-1) - rgb.min(-1)
    sat = (al > 0.3) & (d > 0.2)
    if sat.sum() < 40:
        return False  # mostly one neutral color: an icon or a rule
    mx = rgb.max(-1)
    hue = np.where(mx == rgb[..., 0], ((rgb[..., 1] - rgb[..., 2]) / (d + 1e-9)) % 6,
                   np.where(mx == rgb[..., 1], (rgb[..., 2] - rgb[..., 0]) / (d + 1e-9) + 2, (rgb[..., 0] - rgb[..., 1]) / (d + 1e-9) + 4)) * 60
    bins = np.histogram(hue[sat], bins=12, range=(0, 360))[0]
    multi = (bins > 0.12 * sat.sum()).sum() >= 2
    flag_size = max(w, h) <= 0.6
    return multi and not flag_size


def is_flag(pic, brand_hue=None):
    """A small raster chip in colors outside the brand family: a country flag, which would reveal the
    markets studied. SVG-backed icons and single-hue brand icons are left alone."""
    import io
    import numpy as np
    from PIL import Image
    w, h = pic.width / 914400, pic.height / 914400
    if max(w, h) > 0.75 or max(w, h) / min(w, h) > 1.6 or b"svgBlip" in __import__("lxml.etree").etree.tostring(pic._element):
        return False
    if _multi_hue(pic):
        return True
    try:
        a = np.asarray(Image.open(io.BytesIO(pic.image.blob)).convert("RGBA").resize((64, 64))).astype(np.float32) / 255
    except Exception:
        return False
    rgb, al = a[..., :3], a[..., 3]
    mx, d = rgb.max(-1), rgb.max(-1) - rgb.min(-1)
    sat = (al > 0.3) & (d > 0.2)
    if sat.sum() < 0.15 * max((al > 0.3).sum(), 1):
        return False
    hue = np.where(mx == rgb[..., 0], ((rgb[..., 1] - rgb[..., 2]) / (d + 1e-9)) % 6,
                   np.where(mx == rgb[..., 1], (rgb[..., 2] - rgb[..., 0]) / (d + 1e-9) + 2, (rgb[..., 0] - rgb[..., 1]) / (d + 1e-9) + 4)) * 60
    if brand_hue is None:
        return False
    dist = np.abs(((hue[sat] - brand_hue * 360) + 180) % 360 - 180)
    return (dist < 25).mean() < 0.6


def _multi_hue(pic):
    import io
    import numpy as np
    from PIL import Image
    try:
        im = Image.open(io.BytesIO(pic.image.blob)).convert("RGBA").resize((64, 64))
    except Exception:
        return False
    a = np.asarray(im).astype(np.float32) / 255
    rgb, al = a[..., :3], a[..., 3]
    d = rgb.max(-1) - rgb.min(-1)
    sat = (al > 0.3) & (d > 0.2)
    if sat.sum() < 40:
        return False
    mx = rgb.max(-1)
    hue = np.where(mx == rgb[..., 0], ((rgb[..., 1] - rgb[..., 2]) / (d + 1e-9)) % 6,
                   np.where(mx == rgb[..., 1], (rgb[..., 2] - rgb[..., 0]) / (d + 1e-9) + 2, (rgb[..., 0] - rgb[..., 1]) / (d + 1e-9) + 4)) * 60
    bins = np.histogram(hue[sat], bins=12, range=(0, 360))[0]
    return (bins > 0.12 * sat.sum()).sum() >= 2


def neutralize(path):
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    prs = Presentation(path)
    n = 0
    th = zipfile.ZipFile(path).read("ppt/theme/theme1.xml").decode("utf8")
    m = re.search(r"<a:accent2>.*?srgbClr val=\"(\w{6})\"", th, re.S) or re.search(r"<a:dk2>.*?(?:srgbClr val|lastClr)=\"(\w{6})\"", th, re.S)
    brand_hue = _hsl(m.group(1))[0] if m else None

    def walk(shapes):
        for s in shapes:
            if s.shape_type == MSO_SHAPE_TYPE.GROUP:
                yield from walk(s.shapes)
            else:
                yield s
    for slide in prs.slides:
        for s in walk(slide.shapes):
            frames = []
            if s.has_text_frame:
                frames.append(s.text_frame)
            if getattr(s, "has_table", False) and s.has_table:
                frames += [c.text_frame for row in s.table.rows for c in row.cells]
            A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
            for tf in frames:
                for p in tf.paragraphs:
                    for r in p.runs:
                        if r.text.strip():
                            r.text = neutral(r.text); n += 1
                    for fld in p._p.findall(A + "fld"):  # think-cell labels and other fields carry real figures
                        if fld.get("type") == "slidenum":
                            continue
                        t = fld.find(A + "t")
                        if t is not None and (t.text or "").strip():
                            t.text = neutral(t.text); n += 1
        if slide.has_notes_slide:  # speaker notes can carry client detail
            slide.notes_slide.notes_text_frame.text = ""
        # client and competitor logos (wide pictures) become neutral placeholder boxes of the same size
        from pptx.enum.shapes import MSO_SHAPE
        from pptx.dml.color import RGBColor
        for s in list(walk(slide.shapes)):
            if s.shape_type != MSO_SHAPE_TYPE.PICTURE or not (s.width and s.height):
                continue
            alt = (s._element.nvPicPr.cNvPr.get("descr") or "") + " " + s.name
            kind = "Flag" if re.search(r"\bflag", alt, re.I) or is_flag(s, brand_hue) else ("Logo" if is_logo(s) else None)
            if kind:
                parent = s._element.getparent()
                shape = MSO_SHAPE.OVAL if kind == "Flag" and abs(s.width - s.height) < s.height * 0.25 else MSO_SHAPE.ROUNDED_RECTANGLE
                box = slide.shapes.add_shape(shape, s.left, s.top, s.width, s.height)
                box.fill.solid(); box.fill.fore_color.rgb = RGBColor(0xEE, 0xEF, 0xF0)
                box.line.color.rgb = RGBColor(0xCC, 0xCF, 0xD2)
                box.text_frame.text = kind
                for r in box.text_frame.paragraphs[0].runs:
                    r.font.size = 800 * 127; r.font.color.rgb = RGBColor(0x88, 0x8E, 0x94)
                el = box._element
                el.getparent().remove(el)
                s._element.addprevious(el)
                parent.remove(s._element)
                n += 1
        # chart data becomes an illustrative ramp: same chart type, series names, series count and point count
        from pptx.chart.data import CategoryChartData
        C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
        for s in list(walk(slide.shapes)):
            if not (getattr(s, "has_chart", False) and s.has_chart):
                continue
            ch = s.chart
            sers = list(ch._chartSpace.iter(C + "ser"))
            if not sers or any(x.tag.endswith("scatterChart") or x.tag.endswith("bubbleChart") for x in ch._chartSpace.iter()):
                print(f"  chart left as is on slide {prs.slides.index(slide) + 1} (no series, or scatter/bubble): replace its data when filling")
                continue
            cat_el = sers[0].find(C + "cat")
            cats = [v.text or "" for v in cat_el.iter(C + "v")] if cat_el is not None else []
            npts = max(len(list(sr.find(C + "val").iter(C + "v"))) if sr.find(C + "val") is not None else 0 for sr in sers)
            if not cats:
                cats = [str(i + 1) for i in range(npts)]
            cats = [c if re.fullmatch(r"(19|20)\d\d[A-Za-z]?", c.strip()) else neutral(c) for c in cats][:npts] or cats
            names = []
            for sr in sers:
                t = sr.find(C + "tx")
                vs = [v.text for v in t.iter(C + "v")] if t is not None else []
                names.append(neutral(vs[0]) if vs and vs[0] else f"Series {len(names) + 1}")
            # keep each chart's shape (stack proportions, growth curve) but not its figures:
            # scale every series by one random factor per chart and jitter each point by up to 15%
            import random
            rng = random.Random(len(cats) * 7919 + len(sers))
            f_chart = rng.uniform(0.6, 1.4)
            data = CategoryChartData(); data.categories = cats
            for k, (nm, sr) in enumerate(zip(names, sers)):
                v_el = sr.find(C + "val")
                raw = {}
                if v_el is not None:
                    for pt in v_el.iter(C + "pt"):
                        v = pt.find(C + "v")
                        try:
                            raw[int(pt.get("idx"))] = float(v.text)
                        except (TypeError, ValueError):
                            pass
                vals = []
                for i in range(len(cats)):
                    if i not in raw:
                        vals.append(None); continue
                    x = raw[i]
                    scale = 1.0 if abs(x) <= 1.0 else f_chart  # shares and percentages keep their scale
                    nv = x * scale * (1 + rng.uniform(-0.15, 0.15))
                    vals.append(round(nv, 3 if abs(x) <= 1.0 else 1))
                data.add_series(nm, vals)
            before = copy.deepcopy(ch._chartSpace)
            had_title = ch.has_title
            try:
                ch.replace_data(data); n += 1
                ch.has_title = had_title  # replace_data can surface an automatic title from the series name
            except Exception as e:
                ch.part._element = before
                print(f"  chart left as is on slide {prs.slides.index(slide) + 1}: {e}")
    # shapes parked off the slide (old drafts, stashes) leave: they carry text nobody reviews
    W, H = prs.slide_width, prs.slide_height
    for slide in prs.slides:
        for sh in list(slide.shapes):
            if sh.left is None or sh.width is None:
                continue
            if sh.left + sh.width <= 0 or sh.top + sh.height <= 0 or sh.left >= W or sh.top >= H:
                sh._element.getparent().remove(sh._element); n += 1
    # no all-caps or small-caps styling: house decks set case in the text itself
    for part in [sl.part for sl in prs.slides] + [l.part for m in prs.slide_masters for l in m.slide_layouts] + [m.part for m in prs.slide_masters]:
        for el in part._element.iter():
            if el.get("cap") in ("all", "small"):
                del el.attrib["cap"]
    cp = prs.core_properties
    cp.title = "House template"; cp.subject = ""; cp.author = ""; cp.last_modified_by = ""
    cp.keywords = ""; cp.comments = ""; cp.category = ""
    prs.save(path)
    return n


REMOVE_REL_TYPES = ("tags", "changesInfo", "revisionInfo", "webextensiontaskpanes", "comments", "commentAuthors", "authors")


def _drop_thinkcell_frames(xml):
    """Remove think-cell's hidden OLE data frames. A frame sits either inside mc:AlternateContent
    (then the whole AlternateContent goes) or carries AlternateContent inside its graphicData
    (then the whole frame goes). Never leave an empty OLE frame behind: PowerPoint repairs those."""
    if "TCLayout" not in xml and "think-cell data" not in xml:
        return xml
    from lxml import etree
    P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
    MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
    head = re.match(r"<\?xml[^>]*\?>\s*", xml)
    root = etree.fromstring(xml[head.end():].encode("utf8") if head else xml.encode("utf8"))
    for fr in list(root.iter(P + "graphicFrame")):
        blob = etree.tostring(fr, encoding="unicode")
        if "TCLayout" not in blob and "think-cell data" not in blob:
            continue
        node, up = fr, fr.getparent()
        while up is not None and up.tag in (MC + "Choice", MC + "Fallback", MC + "AlternateContent"):
            node, up = up, up.getparent()
        if up is not None:
            up.remove(node)
    out = etree.tostring(root, encoding="unicode")
    return "<?xml version='1.0' encoding='UTF-8' standalone='yes'?>\n" + out


def prune_layouts(path):
    """Drop layouts no slide uses, then masters left without layouts, so a house file carries only what
    its slides need (and no other brand's leftover layouts, logos or names)."""
    tmp = tempfile.mkdtemp()
    zipfile.ZipFile(path).extractall(tmp)
    j = lambda *a: os.path.join(tmp, *a)
    used = set()
    for f in os.listdir(j("ppt", "slides", "_rels")):
        used |= set(re.findall(r'slideLayouts/(slideLayout\d+\.xml)', open(j("ppt", "slides", "_rels", f)).read()))
    removed_l, removed_m = 0, 0
    ct = open(j("[Content_Types].xml")).read()
    pres = open(j("ppt", "presentation.xml")).read()
    prels = open(j("ppt", "_rels", "presentation.xml.rels")).read()
    for mf in sorted(os.listdir(j("ppt", "slideMasters"))):
        if not mf.endswith(".xml"):
            continue
        mrel_p = j("ppt", "slideMasters", "_rels", mf + ".rels")
        mrel = open(mrel_p).read()
        mx = open(j("ppt", "slideMasters", mf)).read()
        for rid, lay in re.findall(r'Id="(rId\d+)"[^>]*Target="\.\./slideLayouts/(slideLayout\d+\.xml)"', mrel) + \
                [(b, a) for a, b in re.findall(r'Target="\.\./slideLayouts/(slideLayout\d+\.xml)"[^>]*Id="(rId\d+)"', mrel)]:
            if lay in used:
                continue
            mx = re.sub(rf'<p:sldLayoutId [^>]*r:id="{rid}"[^>]*/>', "", mx)
            mrel = re.sub(rf'<Relationship [^>]*Id="{rid}"[^>]*/>', "", mrel)
            for f in (j("ppt", "slideLayouts", lay), j("ppt", "slideLayouts", "_rels", lay + ".rels")):
                if os.path.exists(f):
                    os.remove(f)
            ct = re.sub(rf'<Override PartName="/ppt/slideLayouts/{lay}"[^>]*/>', "", ct)
            removed_l += 1
        if not re.search(r"<p:sldLayoutId ", mx):  # a master with no layouts left
            m = re.search(rf'<Relationship [^>]*Id="(rId\d+)"[^>]*Target="slideMasters/{mf}"[^>]*/>', prels) or \
                re.search(rf'<Relationship [^>]*Target="slideMasters/{mf}"[^>]*Id="(rId\d+)"[^>]*/>', prels)
            if m:
                pres = re.sub(rf'<p:sldMasterId [^>]*r:id="{m.group(1)}"[^>]*/>', "", pres)
                prels = prels.replace(m.group(0), "")
            for f in (j("ppt", "slideMasters", mf), mrel_p):
                os.remove(f)
            ct = re.sub(rf'<Override PartName="/ppt/slideMasters/{mf}"[^>]*/>', "", ct)
            removed_m += 1
            continue
        mx = re.sub(r"<p:sldLayoutIdLst>\s*</p:sldLayoutIdLst>", "", mx)
        open(j("ppt", "slideMasters", mf), "w").write(mx)
        open(mrel_p, "w").write(mrel)
    open(j("[Content_Types].xml"), "w").write(ct)
    open(j("ppt", "presentation.xml"), "w").write(pres)
    open(j("ppt", "_rels", "presentation.xml.rels"), "w").write(prels)
    run([sys.executable, os.path.join(SKILL, "scripts", "clean.py"), tmp])
    os.remove(path)
    run(["bash", "-c", f'cd "{tmp}" && zip -qXrDy "{os.path.abspath(path)}" .'])
    shutil.rmtree(tmp)
    return removed_l, removed_m


def scrub(path):
    """Package-level cleanup for a neutralized house template: anything that can still carry the source
    engagement's content leaves. think-cell keeps a full copy of every chart's data and legend text in a
    hidden OLE frame per slide and in tags; PowerPoint keeps edit history in changesInfos; docProps/app.xml
    lists the original slide titles. Charts stay as native shapes; think-cell simply no longer links to them."""
    tmp = tempfile.mkdtemp()
    zipfile.ZipFile(path).extractall(tmp)
    removed = 0
    for dirpath, _, files in os.walk(os.path.join(tmp, "ppt")):
        for f in files:
            if not f.endswith(".xml") or "_rels" in dirpath:
                continue
            p = os.path.join(dirpath, f)
            x = open(p, encoding="utf8").read()
            y = _drop_thinkcell_frames(x)
            y = re.sub(r"<p:custDataLst>.*?</p:custDataLst>", "", y, flags=re.S)
            y = re.sub(r"<p:custDataLst/>", "", y)
            if y != x:
                removed += x.count("think-cell data") - y.count("think-cell data")
                open(p, "w", encoding="utf8").write(y)
            # relationships whose ids are no longer used by this part
            rp = os.path.join(dirpath, "_rels", f + ".rels")
            if os.path.exists(rp):
                r = open(rp, encoding="utf8").read()
                def keep(m):
                    rel = m.group(0)
                    rid = re.search(r'Id="([^"]+)"', rel).group(1)
                    t = re.search(r'Type="([^"]+)"', rel).group(1).rsplit("/", 1)[-1]
                    if t in REMOVE_REL_TYPES:
                        return ""
                    if t in ("oleObject", "image", "package", "vmlDrawing", "chart") and f'"{rid}"' not in y:
                        return ""
                    return rel
                r2 = re.sub(r"<Relationship [^>]*/>", keep, r)
                if r2 != r:
                    open(rp, "w", encoding="utf8").write(r2)
    rr = os.path.join(tmp, "_rels", ".rels")
    r = open(rr, encoding="utf8").read()
    open(rr, "w", encoding="utf8").write(re.sub(r'<Relationship [^>]*Type="[^"]*webextensiontaskpanes"[^>]*/>', "", r))
    for rel in ("ppt/tags", "ppt/changesInfos", "ppt/revisionInfo.xml", "ppt/webextensions"):
        full = os.path.join(tmp, rel)
        if os.path.isdir(full):
            shutil.rmtree(full)
        elif os.path.exists(full):
            os.remove(full)
    ct = os.path.join(tmp, "[Content_Types].xml")
    x = open(ct, encoding="utf8").read()
    x = re.sub(r'<Override PartName="/ppt/(?:tags/|changesInfos/|revisionInfo\.xml|webextensions/)[^"]*"[^>]*/>', "", x)
    open(ct, "w", encoding="utf8").write(x)
    # sample text typed into layouts and masters (other than prompts and fields) and theme names can name
    # the firm or a past client: neutralize the text, give the color schemes a plain name
    for sub in ("slideLayouts", "slideMasters"):
        d = os.path.join(tmp, "ppt", sub)
        for f in os.listdir(d) if os.path.isdir(d) else []:
            if not f.endswith(".xml"):
                continue
            p = os.path.join(d, f)
            x = open(p, encoding="utf8").read()
            x2 = re.sub(r"<a:fld\b.*?</a:fld>", lambda m: m.group(0).replace("<a:t>", "<a:t\x00>"), x, flags=re.S)
            def keep(t):  # prompts and short generic headings ("Table of", "Contents", "Sources") stay
                if re.match(r"^\s*(Click|Edit|‹#›|<#>)", t):
                    return True
                return len(t.split()) <= 3 and not re.search(r"\b[A-Z]{3,}\b|\d", t)
            x2 = re.sub(r"<a:t>([^<]*)</a:t>", lambda m: "<a:t>" + (m.group(1) if keep(m.group(1)) else neutral(m.group(1))) + "</a:t>", x2)
            x2 = x2.replace("<a:t\x00>", "<a:t>")
            if x2 != x:
                open(p, "w", encoding="utf8").write(x2)
    d = os.path.join(tmp, "ppt", "theme")
    for f in os.listdir(d) if os.path.isdir(d) else []:
        p = os.path.join(d, f)
        x = open(p, encoding="utf8").read()
        x2 = re.sub(r'(<a:(?:clrScheme|fontScheme|fmtScheme) name=")[^"]*(")', r"\1House\2", x)
        if x2 != x:
            open(p, "w", encoding="utf8").write(x2)
    app = os.path.join(tmp, "docProps", "app.xml")
    if os.path.exists(app):
        x = open(app, encoding="utf8").read()
        x = re.sub(r"<HeadingPairs>.*?</HeadingPairs>|<TitlesOfParts>.*?</TitlesOfParts>|<Company>.*?</Company>|<Manager>.*?</Manager>", "", x, flags=re.S)
        open(app, "w", encoding="utf8").write(x)
    run([sys.executable, os.path.join(SKILL, "scripts", "clean.py"), tmp])
    os.remove(path)
    run(["bash", "-c", f'cd "{tmp}" && zip -qXrDy "{os.path.abspath(path)}" .'])
    shutil.rmtree(tmp)
    return removed


def recolor(path, mapping):
    tmp = tempfile.mkdtemp()
    zipfile.ZipFile(path).extractall(tmp)
    changed = 0
    for root, _, files in os.walk(tmp):
        for f in files:
            if not f.endswith(".xml"):
                continue
            p = os.path.join(root, f)
            x = open(p, encoding="utf8").read()
            y = x
            for old, new in mapping.items():
                y = re.sub(rf'(val|lastClr)="{old}"', rf'\1="{new}"', y, flags=re.I)
            if y != x:
                open(p, "w", encoding="utf8").write(y); changed += 1
    os.remove(path)
    run(["bash", "-c", f'cd "{tmp}" && zip -qXrDy "{os.path.abspath(path)}" .'])
    shutil.rmtree(tmp)
    return changed


def _hsl(h):
    import colorsys
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return colorsys.rgb_to_hls(r, g, b)


def _hex(hls):
    import colorsys
    r, g, b = colorsys.hls_to_rgb(*hls)
    return "%02X%02X%02X" % (round(r * 255), round(g * 255), round(b * 255))


def rehue(path, target, source=None, span=0.11):
    """Rotate every color in the source brand's hue family to the target brand's hue.

    Keeps each color's lightness, so the design's light-to-dark ladder survives a rebrand. Greys,
    whites and blacks are untouched. Single-hue raster icons are rotated too; multi-hue pictures
    (flags, photos, logos) are left alone. source defaults to the theme's accent2 or dk2.
    """
    import io, colorsys
    from PIL import Image
    tmp = tempfile.mkdtemp()
    zipfile.ZipFile(path).extractall(tmp)
    if not source:
        th = open(os.path.join(tmp, "ppt", "theme", "theme1.xml"), encoding="utf8").read()
        m = re.search(r"<a:accent2>.*?srgbClr val=\"(\w{6})\"", th, re.S) or re.search(r"<a:dk2>.*?(?:srgbClr val|lastClr)=\"(\w{6})\"", th, re.S)
        source = m.group(1)
    sh, _, _ = _hsl(source)
    th_, tl, ts = _hsl(target)

    def near(h):
        d = abs(h - sh)
        return min(d, 1 - d) <= span

    def conv(hexv):
        h, l, sat = _hsl(hexv)
        if sat < 0.18 or l < 0.06 or l > 0.97 or not near(h):
            return hexv
        return _hex((th_, l, min(1.0, sat * (ts / max(_hsl(source)[2], 0.01)))))
    changed = 0
    for dp, _, files in os.walk(tmp):
        for f in files:
            p = os.path.join(dp, f)
            if f.endswith(".xml") or f.endswith(".svg"):
                x = open(p, encoding="utf8").read()
                y = re.sub(r'((?:val|lastClr)=")([0-9A-Fa-f]{6})(")', lambda m: m.group(1) + conv(m.group(2).upper()) + m.group(3), x)
                y = re.sub(r"(#)([0-9A-Fa-f]{6})\b", lambda m: m.group(1) + conv(m.group(2).upper()), y) if f.endswith(".svg") else y
                if y != x:
                    open(p, "w", encoding="utf8").write(y); changed += 1
            elif f.lower().endswith((".png", ".jpg", ".jpeg")):
                if recolor_image(p, near_deg=span * 360, src_h=sh * 360, dst_h=th_ * 360):
                    changed += 1
    os.remove(path)
    run(["bash", "-c", f'cd "{tmp}" && zip -qXrDy "{os.path.abspath(path)}" .'])
    shutil.rmtree(tmp)
    return changed


def _hsl(h):
    import colorsys
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return colorsys.rgb_to_hls(r, g, b)


def _hex(hls):
    import colorsys
    r, g, b = colorsys.hls_to_rgb(*hls)
    return "%02X%02X%02X" % (round(r * 255), round(g * 255), round(b * 255))


def recolor_image(p, near_deg, src_h, dst_h):
    """Rotate the source hue family to the target hue in one picture, if the picture is single-hue.

    Pictures where under 85% of the saturated pixels sit in the source family (flags, photos,
    client logos) are left alone.
    """
    import numpy as np
    from PIL import Image
    im = Image.open(p)
    mode = im.mode
    rgba = np.asarray(im.convert("RGBA")).astype(np.float32) / 255.0
    rgb, alpha = rgba[..., :3], rgba[..., 3]
    mx, mn = rgb.max(-1), rgb.min(-1)
    d = mx - mn
    l = (mx + mn) / 2
    sat = np.where(d == 0, 0, d / (1 - np.abs(2 * l - 1) + 1e-9))
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    h = np.zeros_like(mx)
    m = d > 0
    rc = (mx == r) & m; gc = (mx == g) & m & ~rc; bc = m & ~rc & ~gc
    h[rc] = ((g - b)[rc] / d[rc]) % 6
    h[gc] = (b - r)[gc] / d[gc] + 2
    h[bc] = (r - g)[bc] / d[bc] + 4
    h = h * 60
    satmask = (alpha > 0.15) & (d > 0.16)
    if satmask.sum() == 0:
        return False
    dist = np.minimum(np.abs(h - src_h), 360 - np.abs(h - src_h))
    fam = satmask & (dist <= near_deg)
    if fam.sum() / satmask.sum() < 0.85:
        return False
    # convert every pixel in the family, faint and nearly transparent ones included: low-alpha
    # brand-colored triangles over a dark background otherwise keep the old hue and show through
    fam = (alpha > 0) & (d > 0.02) & (dist <= near_deg)
    hn = np.where(fam, dst_h, h) / 60.0
    c = (1 - np.abs(2 * l - 1)) * sat
    x = c * (1 - np.abs(hn % 2 - 1))
    z = np.zeros_like(c)
    sector = np.floor(hn).astype(int) % 6
    rgb2 = np.select([sector[..., None] == k for k in range(6)],
                     [np.stack(t, -1) for t in ((c, x, z), (x, c, z), (z, c, x), (z, x, c), (x, z, c), (c, z, x))])
    rgb2 = rgb2 + (l - c / 2)[..., None]
    out = np.where(fam[..., None], rgb2, rgb)
    res = np.concatenate([out, alpha[..., None]], -1)
    img = Image.fromarray((np.clip(res, 0, 1) * 255).astype(np.uint8), "RGBA")
    has_alpha = mode in ("RGBA", "LA", "PA") or (mode == "P" and "transparency" in im.info)
    if not has_alpha or p.lower().endswith((".jpg", ".jpeg")):
        img = img.convert("RGB")  # palette images with transparency keep their alpha, or clear areas turn black
    img.save(p)
    return True


def swap_logo(path, part, new_logo):
    tmp = tempfile.mkdtemp()
    zipfile.ZipFile(path).extractall(tmp)
    target = os.path.join(tmp, part)
    if not os.path.exists(target):
        sys.exit(f"no part {part} in the deck")
    ext_old, ext_new = os.path.splitext(part)[1].lower(), os.path.splitext(new_logo)[1].lower()
    if ext_old != ext_new:
        sys.exit(f"logo must have the same file type as {part} ({ext_old}); convert it first")
    shutil.copy(new_logo, target)
    os.remove(path)
    run(["bash", "-c", f'cd "{tmp}" && zip -qXrDy "{os.path.abspath(path)}" .'])
    shutil.rmtree(tmp)


def card(path, src_numbers, out_md, src_name):
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    prs = Presentation(path)
    lines = [f"# House card: {os.path.basename(path)}", "",
             f"Built by make_house.py from {src_name}, source slides {', '.join(map(str, src_numbers))}.", "",
             "| House slide | Source slide | Layout | Title shape id | Pictures that look like logos or flags (id: w x h in) |",
             "| --- | --- | --- | --- | --- |"]
    for i, (slide, srcn) in enumerate(zip(prs.slides, src_numbers), 1):
        title_id = next((s.shape_id for s in slide.placeholders if "TITLE" in str(s.placeholder_format.type)), "")
        pics = []

        def walk(shapes):
            for s in shapes:
                if s.shape_type == MSO_SHAPE_TYPE.GROUP:
                    yield from walk(s.shapes)
                else:
                    yield s
        for s in walk(slide.shapes):
            if s.shape_type == MSO_SHAPE_TYPE.PICTURE and s.width and s.height:
                w, h = s.width / 914400, s.height / 914400
                if w / h > 1.6 or (0.95 < w / h < 1.05 and w < 0.45 and "flag" in (s.name or "").lower()):
                    pics.append(f"{s.shape_id}: {w:.2f} x {h:.2f}")
        lines.append(f"| {i} | {srcn} | {slide.slide_layout.name} | {title_id} | {'; '.join(pics[:8]) or '-'} |")
    layout_pics = set()
    for m in prs.slide_masters:
        for part in [m.part] + [l.part for l in m.slide_layouts]:
            for rel in part.rels.values():
                if not rel.is_external and "image" in rel.reltype:
                    layout_pics.add(str(rel.target_part.partname).lstrip("/"))
    lines += ["", "Pictures used by masters and layouts (firm logo candidates for --logo-part): " + ", ".join(sorted(layout_pics))]
    open(out_md, "w").write("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src"); ap.add_argument("--slides", required=True); ap.add_argument("-o", required=True)
    ap.add_argument("--neutralize", action="store_true"); ap.add_argument("--palette")
    ap.add_argument("--rehue", help="target brand color: rotate the source brand's color family to it, e.g. 0B3C5D")
    ap.add_argument("--logo-part"); ap.add_argument("--logo"); ap.add_argument("--card")
    ap.add_argument("--prune-layouts", action="store_true", help="drop layouts and masters no kept slide uses")
    ap.add_argument("--swap", action="append", default=[], help="PART=FILE, repeatable: replace a picture part, e.g. ppt/media/image3.png=client_logo.png")
    a = ap.parse_args()
    order = [int(x) for x in a.slides.split(",")]
    keep_slides(a.src, order, a.o)
    print(f"kept {len(order)} slides -> {a.o}")
    if a.neutralize:
        print(f"neutralized {neutralize(a.o)} text runs")
        print(f"scrubbed package: {scrub(a.o)} think-cell data frames removed, tags, edit history and title list removed")
    if a.prune_layouts:
        l, m = prune_layouts(a.o); print(f"pruned {l} unused layouts and {m} unused masters")
    if a.palette:
        mapping = dict(kv.split("=") for kv in a.palette.split(","))
        print(f"recolored {recolor(a.o, mapping)} parts")
    if a.rehue:
        print(f"re-hued {rehue(a.o, a.rehue.upper())} parts toward #{a.rehue.upper()}")
    if a.logo_part and a.logo:
        a.swap.append(f"{a.logo_part}={a.logo}")
    for sw in a.swap:
        part, f = sw.split("=", 1)
        swap_logo(a.o, part, f); print(f"picture replaced: {part} <- {f}")
    if a.card:
        card(a.o, order, a.card, os.path.basename(a.src)); print(f"card written: {a.card}")
    out = run([sys.executable, os.path.join(SKILL, "scripts", "office", "validate.py"), a.o])
    print(out.strip().splitlines()[-1] if out.strip() else "validated")


if __name__ == "__main__":
    main()
