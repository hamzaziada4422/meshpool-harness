"""Append the slides of one deck to another, keeping the target's own slides exactly as they are.

Used to add forge-built slides to a deck the user already has: forge renders the new slides with that deck's look
(its master and theme, learned by brand.py), and this copies them in after the existing slides. Text, tables,
pictures, native charts (with their data) and links come across; each new slide uses the target's layout of the same
name, else its blank layout.
"""
from __future__ import annotations

import copy
import io
import re
import zipfile
from pathlib import Path

from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.opc.package import Part

_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def _layout(prs, name: str):
    for lay in prs.slide_layouts:
        if lay.name == name:
            return lay
    for lay in prs.slide_layouts:
        if lay.name.lower() in ("blank", "leer", "vide", "en blanco"):
            return lay
    return prs.slide_layouts[len(prs.slide_layouts) - 1]


def open_deck(path):
    """(the presentation, save(out)). python-pptx writes every part of a package again; save() puts back the file's
    own bytes for every part nobody changed, so slides that were not touched stay byte for byte the same."""
    data = Path(path).read_bytes()
    prs = Presentation(io.BytesIO(data))
    pkg = prs.part.package
    with zipfile.ZipFile(io.BytesIO(data)) as z:        # before prs.slides, which renames the slide parts
        was = {p: (z.read(str(p.partname)[1:]), p.blob) for p in pkg.iter_parts()
               if str(p.partname)[1:] in z.namelist()}

    def save(out):
        buf = io.BytesIO()
        prs.save(buf)
        kept = {str(p.partname)[1:]: was[p][0] for p in pkg.iter_parts() if p in was and p.blob == was[p][1]}
        with zipfile.ZipFile(buf) as new, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for info in new.infolist():
                z.writestr(info.filename, kept[info.filename] if info.filename in kept else new.read(info))
    return prs, save


_P14 = "{http://schemas.microsoft.com/office/powerpoint/2010/main}"


def resection(prs, moved=(), renamed=None):
    """Make the deck's sections list exactly its slides, in order: a new or `moved` slide (ids of p:sldId) joins the
    section of the slide before it; `renamed` {old id: new id} keeps a swapped slide where it was."""
    sections = list(prs.part._element.iter(f"{_P14}section"))
    if not sections:
        return
    owner = {(renamed or {}).get(e.get("id"), e.get("id")): k
             for k, sec in enumerate(sections) for e in sec.iter(f"{_P14}sldId")}
    for i in moved:
        owner.pop(i, None)
    ids = [e.get("id") for e in prs.slides._sldIdLst]
    last, at = next((owner[i] for i in ids if i in owner), 0), {}
    for i in ids:
        last = max(last, owner.get(i, last))
        at.setdefault(last, []).append(i)
    for k, sec in enumerate(sections):
        lst = sec.find(f"{_P14}sldIdLst")
        if lst is None:
            continue
        for e in list(lst):
            lst.remove(e)
        for i in at.get(k, []):
            lst.append(lst.makeelement(f"{_P14}sldId", {"id": i}))


def append(target: str, source: str, out: str, like: dict | None = None) -> int:
    """Write `out`: every slide of `target`, then every slide of `source`. Returns how many slides were added.
    `like` {source slide number: target slide number}: that new slide takes that slide's own layout."""
    (dst, save), src = open_deck(target), Presentation(source)
    pkg = dst.part.package
    pin = _pinner(src)       # theme colours and fonts as the source drew them, whatever the target deck's theme
    # A deck of another shape (4:3): the new slides are scaled evenly to fit and centred, text included
    f = min(dst.slide_width / src.slide_width, dst.slide_height / src.slide_height)
    dx = (dst.slide_width - src.slide_width * f) / 2
    dy = (dst.slide_height - src.slide_height * f) / 2
    added, base = 0, len(dst.slides)
    olds = list(src.slides)
    layouts = {int(k): dst.slides[int(t) - 1].slide_layout for k, t in (like or {}).items()
               if 0 < int(t) <= base}
    news = [dst.slides.add_slide(_layout(dst, s.slide_layout.name)) for s in olds]   # first, so links can find them
    for k, lay in layouts.items():
        if 0 < k <= len(news):
            next(r for r in news[k - 1].part.rels.values() if r.reltype == RT.SLIDE_LAYOUT)._target = lay.part
    as_new = {id(s.part): n.part for s, n in zip(olds, news)}
    copied: dict = {}                                            # a part two slides share is copied once
    for s, new in zip(olds, news):
        for ph in list(new.placeholders):                        # the layout's empty placeholders: not on the copy
            ph._element.getparent().remove(ph._element)
        ids = {}
        for rel in s.part.rels.values():
            if rel.reltype in (RT.SLIDE_LAYOUT, RT.NOTES_SLIDE):
                continue
            if rel.is_external:
                ids[rel.rId] = new.part.relate_to(rel.target_ref, rel.reltype, is_external=True)
            elif rel.reltype == RT.IMAGE:
                _, rid = new.part.get_or_add_image_part(io.BytesIO(rel.target_part.blob))
                ids[rel.rId] = rid
            elif rel.reltype == RT.CHART:
                ids[rel.rId] = new.part.relate_to(_copy_chart(rel.target_part, pkg, pin, f), RT.CHART)
            elif rel.reltype == RT.SLIDE:                        # a link to another slide: to that slide's copy
                if id(rel.target_part) in as_new:
                    ids[rel.rId] = new.part.relate_to(as_new[id(rel.target_part)], RT.SLIDE)
            else:                                                # media, tags, SmartArt, ...: copied under fresh names
                ids[rel.rId] = _copy_part(rel.target_part, new.part, rel.reltype, pkg, copied)
        tree = new.shapes._spTree
        keep_title = _has_title(new.slide_layout)               # the title stays the slide's title placeholder
        for el in s.shapes._spTree.iterchildren():
            if el.tag.endswith("}nvGrpSpPr") or el.tag.endswith("}grpSpPr"):
                continue
            el = copy.deepcopy(el)
            _inherit(el, s)                                      # before it stops being a placeholder
            if abs(f - 1) > 0.002:
                _scale(el, f, dx, dy)
            _renumber(el, base + added + 1)
            pin(el)
            P_ = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
            is_title = any(ph.get("type") in ("title", "ctrTitle") for ph in el.iter(f"{P_}ph"))
            _unplaceholder(el, keep_title and is_title)
            keep_title = keep_title and not is_title             # one title per slide
            for node in el.iter():
                for k, v in list(node.attrib.items()):
                    if k.startswith(_R) and v in ids:
                        node.set(k, ids[v])
            tree.append(el)
        bg = s._element.cSld.bg
        if bg is not None:                                       # the slide's own background, if it has one
            new._element.cSld.insert(0, copy.deepcopy(bg))
        if s.has_notes_slide and s.notes_slide.notes_text_frame is not None:
            from .notes import write as _write_notes          # presenter prose only (notes.py)
            _write_notes(new, s.notes_slide.notes_text_frame.text, None)   # the render already kept their length
        added += 1
    resection(dst)
    save(out)
    return added


_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
# what may follow a:latin inside a run's properties (the schema's order): latin is inserted before the first of these
_AFTER_LATIN = {_A + t for t in ("ea", "cs", "sym", "hlinkClick", "hlinkMouseOver", "rtl", "extLst")}


def _pinner(prs):
    """A function that rewrites theme references in copied XML to the colours and fonts of `prs`'s own theme:
    schemeClr becomes srgbClr (its tint and shade children kept), +mj-lt / +mn-lt become the font names, and text
    with no font of its own gets the body font. Without it the slides took the target deck's theme (stock Office:
    Calibri and purple)."""
    from lxml import etree
    master = prs.slide_masters[0]
    theme = next(r.target_part for r in master.part.rels.values() if r.reltype == RT.THEME)
    t = etree.fromstring(theme.blob)
    colors = {}
    for slot in t.find(f".//{_A}clrScheme"):
        name = slot.tag.rsplit("}", 1)[-1]
        rgb = slot.find(f"{_A}srgbClr")
        sysc = slot.find(f"{_A}sysClr")
        colors[name] = rgb.get("val") if rgb is not None else (sysc.get("lastClr") if sysc is not None else None)
    cmap = master._element.find("{http://schemas.openxmlformats.org/presentationml/2006/main}clrMap")
    alias = dict(cmap.attrib) if cmap is not None else {"bg1": "lt1", "tx1": "dk1", "bg2": "lt2", "tx2": "dk2"}
    major = t.find(f".//{_A}majorFont/{_A}latin").get("typeface")
    minor = t.find(f".//{_A}minorFont/{_A}latin").get("typeface")

    def pin(root):
        for sc in list(root.iter(f"{_A}schemeClr")):
            hexv = colors.get(alias.get(sc.get("val"), sc.get("val")))
            if hexv:
                sc.tag = f"{_A}srgbClr"
                sc.set("val", hexv)
        for lat in root.iter(f"{_A}latin"):
            lat.set("typeface", {"+mj-lt": major, "+mn-lt": minor}.get(lat.get("typeface"), lat.get("typeface")))
        for tag in ("rPr", "defRPr", "endParaRPr"):
            for rp in root.iter(f"{_A}{tag}"):
                if rp.find(f"{_A}latin") is None:
                    lat = etree.Element(f"{_A}latin", typeface=minor)
                    nxt = next((c for c in rp if c.tag in _AFTER_LATIN), None)
                    nxt.addprevious(lat) if nxt is not None else rp.append(lat)
    return pin


def _inherit(el, slide):
    """Write onto a placeholder shape what it inherits from its source layout and master (the title's bottom anchor,
    alignment, line spacing, bold), so it looks the same once it is a plain shape in another deck."""
    P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
    ph = next(el.iter(f"{P}ph"), None)
    body = next(el.iter(f"{_A}bodyPr"), None)
    if ph is None or body is None:
        return
    typ, idx = ph.get("type", "body"), ph.get("idx", "0")
    title = typ in ("title", "ctrTitle")
    sources = []                                             # nearest first: the layout's placeholder, then the master's
    for holder in (slide.slide_layout, slide.slide_layout.slide_master):
        for sp in holder.placeholders:
            pf = sp._element.find(f".//{P}ph")
            if pf is not None and (pf.get("idx", "0") == idx and not title
                                   or title and pf.get("type") in ("title", "ctrTitle")):
                sources.append(sp._element)
                break
    for src in sources:
        sb = next(src.iter(f"{_A}bodyPr"), None)
        for k, v in (sb.attrib.items() if sb is not None else ()):
            if k not in body.attrib:
                body.set(k, v)
    master = slide.slide_layout.slide_master._element
    style = master.find(f".//{P}{'titleStyle' if title else 'bodyStyle'}")
    lvl = []
    for src in sources:
        lst = next(src.iter(f"{_A}lstStyle"), None)
        if lst is not None and lst.find(f"{_A}lvl1pPr") is not None:
            lvl.append(lst.find(f"{_A}lvl1pPr"))
    if style is not None and style.find(f"{_A}lvl1pPr") is not None:
        lvl.append(style.find(f"{_A}lvl1pPr"))
    if not lvl:
        return
    for para in el.iter(f"{_A}p"):
        ppr = para.find(f"{_A}pPr")
        if ppr is None:
            ppr = copy.deepcopy(lvl[0])
            ppr.tag = f"{_A}pPr"
            for c in list(ppr):
                if c.tag.endswith("}defRPr"):
                    ppr.remove(c)
            para.insert(0, ppr)
        for lv in lvl:
            if "algn" in lv.attrib and "algn" not in ppr.attrib:
                ppr.set("algn", lv.get("algn"))
            ln = lv.find(f"{_A}lnSpc")
            if ln is not None and ppr.find(f"{_A}lnSpc") is None:
                ppr.insert(0, copy.deepcopy(ln))
        d = next((lv.find(f"{_A}defRPr") for lv in lvl if lv.find(f"{_A}defRPr") is not None), None)
        if d is not None:
            for r in para.iter(f"{_A}rPr"):
                for k in ("b", "i", "sz"):
                    if k in d.attrib and k not in r.attrib:
                        r.set(k, d.get(k))


def _unplaceholder(el, keep_title: bool = False):
    """A copied placeholder would take the target layout's formatting (a centred, middle-anchored title over the
    rule): when it has its own position it becomes a plain shape and keeps the look it was drawn with. The title
    stays the slide's title placeholder when the target layout has one (keep_title): its own position and the
    formatting _inherit wrote onto it win over the layout's, and outline view, accessibility tools and the checks
    (P7, "a filled title placeholder") still find it. Daniel, round 2: slide 7, added to his deck, had its title as a
    plain shape named "Title 1"."""
    P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
    for nv in el.iter(f"{P}nvPr"):
        ph = nv.find(f"{P}ph")
        sp = nv.getparent().getparent() if nv.getparent() is not None else None
        has_xfrm = sp is not None and any(c.tag.endswith("}xfrm") for c in sp.iter())
        if ph is not None and keep_title and ph.get("type") in ("title", "ctrTitle"):
            for k in [k for k in ph.attrib if k not in ("type",)]:
                del ph.attrib[k]                             # the target layout's title, not the source's index
            continue
        if ph is not None and has_xfrm:
            nv.remove(ph)


def _has_title(layout) -> bool:
    P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
    return any((sp._element.find(f".//{P}ph") is not None and sp._element.find(f".//{P}ph").get("type")
                in ("title", "ctrTitle")) for sp in layout.placeholders)


def _renumber(el, n: int):
    """forge writes the page number as text in its "Firm" footer box: give it the slide's place in this deck."""
    name = next((c.get("name") for c in el.iter() if c.tag.endswith("}cNvPr")), None)
    if name != "Firm":
        return
    ts = [t for t in el.iter() if t.tag.endswith("}t") and t.text]
    if ts and re.search(r"\d+\s*$", ts[-1].text):
        ts[-1].text = re.sub(r"\d+(\s*)$", lambda m: f"{n}{m.group(1)}", ts[-1].text)


def _scale(el, f: float, dx: float, dy: float):
    """Scale one top-level shape by f and move it by (dx, dy): positions, sizes, table grids and font sizes."""
    top_off = None
    xfrm = next((c for c in el.iter() if c.tag.endswith("}xfrm")), None)
    if xfrm is not None:
        top_off = next((c for c in xfrm if c.tag.endswith("}off")), None)
    for node in el.iter():
        tag = node.tag.rsplit("}", 1)[-1]
        if tag in ("off", "chOff") and "x" in node.attrib:
            shift = node is top_off
            node.set("x", str(int(int(node.get("x")) * f + (dx if shift else 0))))
            node.set("y", str(int(int(node.get("y")) * f + (dy if shift else 0))))
        elif tag in ("ext", "chExt") and "cx" in node.attrib:
            node.set("cx", str(int(int(node.get("cx")) * f)))
            node.set("cy", str(int(int(node.get("cy")) * f)))
        elif tag == "gridCol" and "w" in node.attrib:
            node.set("w", str(int(int(node.get("w")) * f)))
        elif tag == "tr" and "h" in node.attrib:
            node.set("h", str(int(int(node.get("h")) * f)))
        elif tag in ("rPr", "defRPr", "endParaRPr") and "sz" in node.attrib:
            node.set("sz", str(max(600, int(int(node.get("sz")) * f))))
        elif tag == "spcPts" and "val" in node.attrib:          # line spacing and space before/after, in points
            node.set("val", str(int(int(node.get("val")) * f)))
        elif tag == "bodyPr":                                    # text box padding, in EMU
            for k in ("lIns", "tIns", "rIns", "bIns"):
                if k in node.attrib:
                    node.set(k, str(int(int(node.get(k)) * f)))


def _copy_chart(part, pkg, pin, f: float = 1.0):
    """A chart part and its embedded workbook, copied into pkg under fresh names (so nothing collides)."""
    from lxml import etree
    from pptx.parts.chart import ChartPart
    from .axis_ids import positive_ids
    root = etree.fromstring(part.blob)
    pin(root)
    positive_ids(root)                                         # negative axis ids (python-pptx) make Office repair
    if abs(f - 1) > 0.002:                                       # the chart's own text, on a smaller slide
        for node in root.iter():
            if node.tag.rsplit("}", 1)[-1] in ("rPr", "defRPr", "endParaRPr") and "sz" in node.attrib:
                node.set("sz", str(max(600, int(int(node.get("sz")) * f))))
    blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    new = ChartPart.load(pkg.next_partname("/ppt/charts/chart%d.xml"), part.content_type, pkg, blob)
    for rel in list(part.rels.values()):
        if rel.is_external:
            rid = new.relate_to(rel.target_ref, rel.reltype, is_external=True)
        else:
            sub = rel.target_part
            ext = Path(str(sub.partname)).suffix
            folder = str(sub.partname).rsplit("/", 1)[0]
            copied = Part.load(pkg.next_partname(f"{folder}/Microsoft_Excel_Worksheet%d{ext}" if ext == ".xlsx"
                                                 else f"{folder}/item%d{ext}"), sub.content_type, pkg, sub.blob)
            rid = new.relate_to(copied, rel.reltype)
        if rid != rel.rId:
            _fix_rid(new, rid, rel.rId)
    return new


# Parts of the source deck's frame: never copied along with a slide's media, tags or SmartArt.
_FRAME = (RT.SLIDE, RT.SLIDE_LAYOUT, RT.SLIDE_MASTER, RT.NOTES_SLIDE, RT.NOTES_MASTER, RT.HANDOUT_MASTER, RT.THEME,
          RT.OFFICE_DOCUMENT)


def _copy_part(part, owner, reltype: str, pkg, copied: dict) -> str:
    """Relate `owner` to a copy of the source deck's `part` (and the parts it relates to) under fresh names in pkg,
    and return the new relationship id. The source part itself would keep its name, and the target deck may already
    have a part of that name (ppt/tags/tag1.xml, ppt/media/media1.mp4): both were written under it."""
    from pptx.opc.packuri import PackURI
    if id(part) in copied:
        return owner.relate_to(copied[id(part)], reltype)
    name = str(part.partname)
    folder, file = name.rsplit("/", 1)
    stem, dot, ext = file.rpartition(".") if "." in file else (file, "", "")
    template = f"{folder}/{re.sub(r'[0-9]+$', '', stem).replace('%', '')}%d{dot}{ext}"
    new = Part.load(PackURI(pkg.next_partname(template)), part.content_type, pkg, part.blob)
    copied[id(part)] = new
    rid = owner.relate_to(new, reltype)                          # in the package now: the next fresh name skips it
    for rel in list(part.rels.values()):
        if rel.is_external:
            got = new.relate_to(rel.target_ref, rel.reltype, is_external=True)
        elif rel.reltype in _FRAME:
            continue
        else:
            got = _copy_part(rel.target_part, new, rel.reltype, pkg, copied)
        if got != rel.rId:
            _fix_rid(new, got, rel.rId)
    return rid


def _fix_rid(part, got: str, want: str):
    """The copied chart XML names its parts by the source's ids: give the new relationship that id."""
    rels = part.rels._rels
    rel = rels.pop(got)
    rel._rId = want
    rels[want] = rel


def insert(target: str, source: str, out: str, at: int) -> int:
    """Write `out`: `target` with every slide of `source` placed before its slide number `at` (1-based; past the end
    appends). The new slides take the target's look as in append(); every forge page number in the result is
    renumbered to its place. Returns how many slides were added."""
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        tmp = str(Path(d) / "appended.pptx")
        added = append(target, source, tmp)
        prs, save = open_deck(tmp)
        lst = prs.slides._sldIdLst
        ids = list(lst)
        new = ids[len(ids) - added:]
        pos = max(0, min(int(at) - 1, len(ids) - added))
        for el in new:
            lst.remove(el)
        for k, el in enumerate(new):
            lst.insert(pos + k, el)
        renumber(prs)
        resection(prs, moved=[el.get("id") for el in new])
        save(out)
    return added


def replace(target: str, source: str, out: str, pairs: dict, keep: bool = False) -> int:
    """Write `out`: `target` with some of its slides swapped for slides of `source`, each in the same place.
    pairs: {target slide number: source slide number} (1-based). Every other slide of `target` stays exactly as it was;
    the new slides take the target's look as in append(), and forge page numbers are renumbered. A revision of a slide
    that add_slides put into the user's deck goes back into that place (engine.revise_deck). Returns how many slides
    were replaced. `keep`: the slide is the person's own drawn again, so it keeps its layout and notes."""
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        tmp = str(Path(d) / "appended.pptx")
        n_target = len(Presentation(target).slides)
        added = append(target, source, tmp, like={k: t for t, k in pairs.items()} if keep else None)
        prs, save = open_deck(tmp)
        lst = prs.slides._sldIdLst
        ids = list(lst)
        old, new = ids[:n_target], ids[n_target:]
        use = {int(t): int(k) for t, k in (pairs or {}).items() if 0 < int(t) <= n_target and 0 < int(k) <= added}
        for el in ids:
            lst.remove(el)
        order = [new[use[i] - 1] if i in use else el for i, el in enumerate(old, 1)]
        for el in order:
            lst.append(el)
        part_of = lambda el: prs.part.related_part(el.get(_R + "id"))    # noqa: E731
        swapped = {part_of(old[t - 1]): part_of(new[k - 1]) for t, k in use.items()}
        for was, now in swapped.items():
            _take_over(was.slide, now.slide, keep)
        for el in order:                                         # other slides' links go to the new version
            part = part_of(el)
            for rel in part.rels.values():
                if not rel.is_external and rel.reltype == RT.SLIDE and rel.target_part in swapped:
                    rel._target = swapped[rel.target_part]
        for el in ids:                                           # the slides left out: their parts go with them
            if el not in order:
                prs.part.rels.pop(el.get(_R + "id"))
        renumber(prs)
        resection(prs, renamed={old[t - 1].get("id"): new[k - 1].get("id") for t, k in use.items()})
        save(out)
    return len(use)


def _take_over(old, new, keep: bool):
    """What stays with a place in the deck when its slide is swapped: hidden, the transition and the notes."""
    if old._element.get("show") is not None:
        new._element.set("show", old._element.get("show"))
    move = old._element.find(f"{_P}transition")
    if move is not None and new._element.find(f"{_P}transition") is None:
        after = new._element.find(f"{_P}clrMapOvr")
        (after if after is not None else new._element.cSld).addnext(copy.deepcopy(move))
    if old.has_notes_slide and old.notes_slide.notes_text_frame is not None:
        text = old.notes_slide.notes_text_frame.text
        if text.strip() and (keep or not (new.has_notes_slide and new.notes_slide.notes_text_frame.text.strip())):
            new.notes_slide.notes_text_frame.text = text


def consolidate(decks: list[str], out: str) -> int:
    """Write `out`: the first deck, then each other deck's slides in order, all in the first deck's look, page numbers
    renumbered. Returns the total slide count."""
    import shutil
    import tempfile
    if not decks:
        raise ValueError("no decks to consolidate")
    with tempfile.TemporaryDirectory() as d:
        cur = str(Path(d) / "c0.pptx")
        shutil.copyfile(decks[0], cur)
        for i, src in enumerate(decks[1:], 1):
            nxt = str(Path(d) / f"c{i}.pptx")
            append(cur, src, nxt)
            cur = nxt
        prs = Presentation(cur)
        renumber(prs)
        prs.save(out)
        return len(prs.slides)


def renumber(prs) -> None:
    """Every forge "Firm" footer gets its slide's place in this deck."""
    for i, sl in enumerate(prs.slides, 1):
        for el in sl.shapes._spTree.iterchildren():
            _renumber(el, i)


def _title_shape(slide):
    """The slide's title: its title placeholder, else the topmost text in the top fifth of the slide at 18pt or more."""
    from pptx.util import Pt
    for sh in slide.shapes:
        if sh.is_placeholder and sh.placeholder_format.type in (1, 3) and sh.has_text_frame and sh.text_frame.text.strip():
            return sh
    best = None
    for sh in slide.shapes:
        if not sh.has_text_frame or not sh.text_frame.text.strip() or sh.top is None:
            continue
        sizes = [r.font.size for p in sh.text_frame.paragraphs for r in p.runs if r.font.size]
        if sizes and max(sizes) >= Pt(18) and (best is None or sh.top < best.top):
            best = sh
    return best


def deck_title_pt(path: str) -> float | None:
    """The title size most of a deck's content slides use (not the cover or the last slide), or None."""
    from collections import Counter
    prs = Presentation(path)
    sl = list(prs.slides)[1:-1] or list(prs.slides)
    got = Counter()
    for s in sl:
        t = _title_shape(s)
        sizes = [r.font.size.pt for p in (t.text_frame.paragraphs if t else []) for r in p.runs if r.font.size]
        if sizes:
            got[max(sizes)] += 1
    return got.most_common(1)[0][0] if got else None


def deck_body_pt(path: str) -> float | None:
    """The body text size of a deck's content slides (not the cover or the last slide): the size most of its body
    characters are set in, leaving out the titles, footnotes and page numbers (under 10pt) and big numbers and headings
    (20pt and up). None when the deck sets no sizes on its text."""
    from collections import Counter
    prs = Presentation(path)
    sl = list(prs.slides)[1:-1] or list(prs.slides)
    got = Counter()
    for s in sl:
        title = _title_shape(s)
        for sh in s.shapes:
            if sh is title or not getattr(sh, "has_text_frame", False) or not sh.has_text_frame:
                continue
            for para in sh.text_frame.paragraphs:
                for r in para.runs:
                    if r.font.size is None or not r.text.strip():
                        continue
                    pt = round(r.font.size.pt * 2) / 2
                    if 10 <= pt < 20:
                        got[pt] += len(r.text.strip())
    return got.most_common(1)[0][0] if got else None


def density_for_body(pt: float | None) -> str | None:
    """The engine's type scale (engines/forge/density.py) whose body size is the deck's: 16pt present, 14pt
    balanced; None for 12pt and under (the default reading scale) or no size."""
    if not pt:
        return None
    if pt >= 15.5:
        return "present"
    if pt >= 13.5:
        return "balanced"
    return None


def deck_title_bold(path: str) -> bool | None:
    """Whether most of a deck's content-slide titles are set bold (True), regular (False), or it cannot tell (None)."""
    from collections import Counter
    prs = Presentation(path)
    got = Counter()
    for s in list(prs.slides)[1:-1] or list(prs.slides):
        t = _title_shape(s)
        runs = [r for p in (t.text_frame.paragraphs if t else []) for r in p.runs if r.text.strip()]
        if runs and all(r.font.bold is not None for r in runs):
            got[all(r.font.bold for r in runs)] += 1
    return got.most_common(1)[0][0] if got else None


def match_title_size(path: str, slides: list[int], pt: float | None, bold: bool | None = None) -> int:
    """Give the added slides (1-based) the deck's own title size, when it is within 4pt of theirs, and its title
    weight (`bold`: the deck's, None to leave it): a check (P19) flags titles that differ, and the owner's added slide
    had a 25pt bold title beside the deck's 24pt regular ones. Returns slides changed."""
    from pptx.util import Pt
    if not pt and bold is None:
        return 0
    prs, save = open_deck(path)
    n = 0
    for i in slides:
        if not 1 <= i <= len(prs.slides):
            continue
        t = _title_shape(prs.slides[i - 1])
        runs = [r for p in (t.text_frame.paragraphs if t else []) for r in p.runs]
        cur = max((r.font.size.pt for r in runs if r.font.size), default=None)
        changed = False
        if pt and cur is not None and cur != pt and abs(cur - pt) <= 4:
            for r in runs:
                if r.font.size and r.font.size.pt == cur:
                    r.font.size = Pt(pt)
            changed = True
        if bold is not None and runs and any(bool(r.font.bold) != bold for r in runs):
            for r in runs:
                r.font.bold = bold
            changed = True
        n += changed
    if n:
        save(path)
    return n


_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"


def _geo(el):
    """(x, y, w, h) of a shape element in EMU, or None."""
    off, ext = el.find(f".//{_A}xfrm/{_A}off"), el.find(f".//{_A}xfrm/{_A}ext")
    if off is None or ext is None:
        return None
    return int(off.get("x", 0)), int(off.get("y", 0)), int(ext.get("cx", 0)), int(ext.get("cy", 0))


def _key(g, step=45720):                                  # 0.05 in
    return tuple(round(v / step) for v in g)


def _text(el) -> str:
    return "".join(t.text or "" for t in el.iter(f"{_A}t")).strip()


def _chrome_kind(el, sw, sh):
    """'bg' (fills most of the slide), 'pic', 'shape' (no text), 'num' (a slide number), else None."""
    tag = el.tag.rsplit("}", 1)[-1]
    g = _geo(el)
    if g is None or tag not in ("pic", "sp", "cxnSp"):
        return None
    t = _text(el)
    if tag == "sp" and t:
        return "num" if t.isdigit() and g[1] > sh * 0.85 else None
    if g[2] * g[3] >= sw * sh * 0.8:
        return "bg"
    band = g[1] + g[3] <= sh * 0.22 or g[1] >= sh * 0.85      # the top band (logo, rule) or the bottom one
    if tag == "pic":
        return "pic" if band else None
    if tag == "sp" and el.find(f"{_P}txBody") is not None and el.find(f".//{_A}solidFill") is None \
            and el.find(f".//{_A}blipFill") is None:
        return None                                       # an empty text box
    thin = min(g[2], g[3]) <= 45720                       # a rule: a line, or a box 0.05 in thin
    return "shape" if thin or (tag == "cxnSp") else None


def carry_chrome(path: str, slides: list[int]) -> int:
    """The deck's own repeated pieces on the added slides (1-based): a background, a logo, a rule, the slide number,
    each where most of the deck's content slides have it. A deck made from a PDF (or saved by LibreOffice) keeps
    these on every slide, not on a master, so the added slides came without the logo and background (the owner's
    meshpool deck, 15 Dec 2026). A piece the added slide already has at that spot is not added twice. Returns the
    number of pieces added."""
    from collections import Counter
    prs, save = open_deck(path)
    sw, sh = prs.slide_width, prs.slide_height
    allsl = list(prs.slides)
    content = [s for i, s in enumerate(allsl, 1) if i not in slides][1:-1]
    if len(content) < 2:
        return 0
    first, counts = {}, Counter()
    for s in content:
        keys = set()
        for el in s.shapes._spTree.iterchildren():
            kind = _chrome_kind(el, sw, sh)
            if kind:
                k = (kind, _key(_geo(el)))
                keys.add(k)
                first.setdefault(k, (s, el))
        counts.update(keys)
    need = max(2, int(len(content) * 0.6 + 0.999))
    chrome = [k for k, n in counts.items() if n >= need]
    if not chrome:
        return 0
    order = {"bg": 0, "shape": 1, "pic": 2, "num": 3}
    chrome.sort(key=lambda k: order[k[0]])
    added = removed = 0
    for i in slides:
        if not 1 <= i <= len(allsl):
            continue
        new = allsl[i - 1]
        tree = new.shapes._spTree
        have = {(_chrome_kind(el, sw, sh), _key(_geo(el))) for el in tree.iterchildren() if _chrome_kind(el, sw, sh)}
        nums = {k for k in chrome if k[0] == "num"}
        if nums:                                        # the deck's slide number replaces the engine's own
            for el in list(tree.iterchildren()):
                if _chrome_kind(el, sw, sh) == "num" and ("num", _key(_geo(el))) not in nums:
                    tree.remove(el)
                    removed += 1
            have = {k for k in have if k[0] != "num" or k in nums}
        at = 2                                           # after nvGrpSpPr and grpSpPr: behind the content
        for k in chrome:
            if k in have:
                continue
            src, el = first[k]
            el = copy.deepcopy(el)
            for node in el.iter():
                for att, v in list(node.attrib.items()):
                    if att.startswith(_R) and v in src.part.rels:
                        rel = src.part.rels[v]
                        if rel.reltype == RT.IMAGE:
                            _, rid = new.part.get_or_add_image_part(io.BytesIO(rel.target_part.blob))
                            node.set(att, rid)
            if k[0] == "num":
                for t in el.iter(f"{_A}t"):
                    t.text = ""
                ts = list(el.iter(f"{_A}t"))
                if ts:
                    ts[0].text = str(i)
                tree.append(el)
            elif k[0] == "pic":
                tree.append(el)                          # a logo sits on top
            else:
                tree.insert(at, el)
                at += 1
            top = max((int(c.get("id", 0)) for c in tree.iter(f"{_P}cNvPr") if str(c.get("id", "")).isdigit()), default=1)
            for c in el.iter(f"{_P}cNvPr"):              # a fresh id: PowerPoint repairs a deck with two the same
                top += 1
                c.set("id", str(top))
            added += 1
        removed += _drop_second_logo(new, [k for k in chrome if k[0] == "pic"], first, sw, sh)
    if added or removed:                                # a removal alone is a change too (0.0.36 review)
        save(path)
    return added


def _blob_of(slide, pic_el):
    """The image bytes a picture element shows, or None."""
    for node in pic_el.iter():
        for att, v in node.attrib.items():
            if att.startswith(_R) and v in slide.part.rels and slide.part.rels[v].reltype == RT.IMAGE:
                return slide.part.rels[v].target_part.blob
    return None


def _drop_second_logo(new, pics: list, first: dict, sw, sh) -> int:
    """The engine puts the deck's logo in its own spot as well (bottom right): with the deck's logo carried to where
    the deck has it, that second copy goes (it sat on the page number, the owner's deck)."""
    import hashlib
    keep = {k[1] for k in pics}
    carried = set()
    for k in pics:
        src, el = first[k]
        b = _blob_of(src, el)
        if b:
            carried.add(hashlib.sha1(b).hexdigest())
    if not carried:
        return 0
    tree, n = new.shapes._spTree, 0
    for el in list(tree.iterchildren()):
        if el.tag != f"{_P}pic" or _key(_geo(el)) in keep:
            continue
        b = _blob_of(new, el)
        if b and hashlib.sha1(b).hexdigest() in carried:
            tree.remove(el)
            n += 1
    return n
