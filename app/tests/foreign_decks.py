"""Decks meshpool's engine did not make, for the tests of slide edits (B6): built with python-pptx, then written again
the way PowerPoint writes a package (its XML declaration, slide parts numbered out of slide order, sections, links
between slides, a transition), because a deck a person brings looks like that inside and python-pptx's own files do
not. Helpers read the package itself, by slide order, so a test can say "slide 2 is byte for byte the same"."""
from __future__ import annotations

import io
import posixpath
import re
import struct
import zipfile
import zlib
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData, XyChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.text import PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
P14 = "http://schemas.microsoft.com/office/powerpoint/2010/main"


def png(rgb=(200, 30, 30), w=40, h=20) -> bytes:
    """A plain picture of one colour."""
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    raw = b"".join(b"\0" + bytes(rgb) * w for _ in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def _box(slide, name, text, x, y, w, h, size=14, bold=False, color=None):
    b = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    b.name = name
    b.text_frame.word_wrap = True
    r = b.text_frame.paragraphs[0].add_run()
    r.text, r.font.size, r.font.bold = text, Pt(size), bold
    if color:
        r.font.color.rgb = RGBColor.from_string(color)
    return b


def board(path) -> Path:
    """Seven slides of a company's board deck, 4:3, with the slides' numbers in no order inside the package:
    1 cover, 2 bullets in two formats with notes, 3 a column chart with two series and a picture, 4 a table with a
    merged header, 5 groups inside a group and a link to slide 3, 6 a slide whose title is a plain text box, hidden,
    7 a scatter and a pie chart."""
    prs = Presentation()
    lay = {x.name: x for x in prs.slide_layouts}
    s = prs.slides.add_slide(lay["Title Slide"])
    s.shapes.title.text, s.placeholders[1].text = "Board update", "Third quarter 2026"

    s = prs.slides.add_slide(lay["Title and Content"])
    s.shapes.title.text = "Freight took most of the margin"
    tf = s.placeholders[1].text_frame
    p = tf.paragraphs[0]
    a = p.add_run()
    a.text, a.font.bold, a.font.color.rgb = "Freight: ", True, RGBColor(0xC0, 0x20, 0x20)
    p.add_run().text = "up 18% since January"
    q = tf.add_paragraph()
    q.text, q.level = "Two carriers left the Suez route", 1
    tf.add_paragraph().text = "Freight contracts end in March"
    s.notes_slide.notes_text_frame.text = "Say why the carriers left."

    s = prs.slides.add_slide(lay["Title Only"])
    s.shapes.title.text = "Revenue passed plan in Q3"
    cd = CategoryChartData(number_format="0.0")
    cd.categories = ["Q1", "Q2", "Q3"]
    cd.add_series("Actual", (4.1, 4.6, 5.3))
    cd.add_series("Plan", (4.0, 4.7, 5.0))
    f = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.5), Inches(1.6), Inches(5.5), Inches(4.5), cd)
    f.name = "Revenue chart"
    ser = f.chart.plots[0].series[0]
    ser.format.fill.solid()
    ser.format.fill.fore_color.rgb = RGBColor(0x11, 0x55, 0x99)
    f.chart.has_title = True
    f.chart.chart_title.text_frame.text = "USD million"
    pic = s.shapes.add_picture(io.BytesIO(png()), Inches(6.5), Inches(2), Inches(3), Inches(1.5))
    pic.name = "Plant photo"

    s = prs.slides.add_slide(lay["Title Only"])
    s.shapes.title.text = "Four plants, one below target"
    g = s.shapes.add_table(4, 3, Inches(0.5), Inches(1.7), Inches(8.5), Inches(2.4))
    g.name = "Plants"
    rows = [["Output by plant", "", ""], ["Plant", "Output", "Target"], ["Tanta", "410", "400"], ["Suez", "362", "400"]]
    for i, row in enumerate(rows):
        for j, v in enumerate(row):
            c = g.table.cell(i, j)
            r = c.text_frame.paragraphs[0].add_run()
            r.text, r.font.size, r.font.bold = v, Pt(13), i < 2
            c.text_frame.paragraphs[0].alignment = PP_ALIGN.RIGHT if j else PP_ALIGN.LEFT
    g.table.cell(0, 0).merge(g.table.cell(0, 2))
    g.table.cell(3, 1).text_frame.paragraphs[0].runs[0].font.color.rgb = RGBColor(0xC0, 0x20, 0x20)

    s = prs.slides.add_slide(lay["Title Only"])
    s.shapes.title.text = "Three steps to the new contract"
    grp = s.shapes.add_group_shape()
    grp.name = "Steps"
    for i, word in enumerate(("Tender", "Trial", "Sign")):
        inner = grp.shapes.add_group_shape()
        inner.name = f"Step {i + 1}"
        sh = inner.shapes.add_shape(1, Inches(0.6 + 3 * i), Inches(2.5), Inches(2.6), Inches(1.2))
        sh.name, sh.text_frame.text = f"Step box {i + 1}", word
    link = _box(s, "See chart", "See the revenue chart", 0.6, 5, 4, 0.5)
    link.click_action.target_slide = prs.slides[2]

    s = prs.slides.add_slide(lay["Blank"])
    _box(s, "TextBox 1", "Appendix: how we counted", 0.5, 0.4, 9, 0.8, 28, True)
    _box(s, "TextBox 2", "Output is tonnes shipped, not tonnes made.", 0.5, 1.6, 9, 1)
    s._element.set("show", "0")

    s = prs.slides.add_slide(lay["Title Only"])
    s.shapes.title.text = "Price and volume"
    xy = XyChartData()
    d = xy.add_series("Shops")
    for x, y in ((1.0, 9), (1.4, 7), (2.1, 4)):
        d.add_data_point(x, y)
    s.shapes.add_chart(XL_CHART_TYPE.XY_SCATTER, Inches(0.4), Inches(1.6), Inches(4.4), Inches(4), xy).name = "Shops"
    pie = CategoryChartData()
    pie.categories = ["Retail", "Trade"]
    pie.add_series("Share", (0.7, 0.3))
    s.shapes.add_chart(XL_CHART_TYPE.PIE, Inches(5), Inches(1.6), Inches(4.4), Inches(4), pie).name = "Share"
    prs.save(str(path))
    return as_powerpoint(path, order=[7, 3, 12, 1, 9, 4, 20], sections={"Results": [0, 1, 2, 3], "Next": [4, 5, 6]})


def odd_master(path) -> Path:
    """Three slides on a client's own master: 10 x 5.63 in, dark ground, a narrow title at the left side, layouts with
    the client's names, a picture placeholder left empty on slide 2, no title placeholder on slide 3."""
    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(9144000), Emu(5143500)
    m = prs.slide_master
    bg = etree.fromstring('<p:bg xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://'
                          'schemas.openxmlformats.org/drawingml/2006/main"><p:bgPr><a:solidFill><a:srgbClr val="14213D"/>'
                          '</a:solidFill><a:effectLst/></p:bgPr></p:bg>')
    for old in m._element.cSld.findall(qn("p:bg")):
        m._element.cSld.remove(old)
    m._element.cSld.insert(0, bg)
    for style in m._element.find(qn("p:txStyles")):
        for fill in style.iter(qn("a:schemeClr")):
            fill.set("val", "bg1")
    names = {"Title Slide": "ACME Opening", "Title and Content": "ACME Story left", "Two Content": "ACME Two up",
             "Picture with Caption": "ACME Photo", "Blank": "ACME Free", "Title Only": "ACME Headline"}
    keep = [x for x in prs.slide_layouts if x.name in names]
    for x in list(prs.slide_layouts):
        if x not in keep:
            prs.slide_layouts.remove(x)
    for x in keep:
        x._element.cSld.set("name", names[x.name])
        for ph in x.placeholders:
            if ph.placeholder_format.type is not None and ph.placeholder_format.idx == 0:
                ph.left, ph.top, ph.width, ph.height = Inches(0.4), Inches(0.5), Inches(2.6), Inches(3.8)
            elif ph.placeholder_format.idx in (1, 2) and x.name != "ACME Two up":
                ph.left, ph.top, ph.width, ph.height = Inches(3.4), Inches(0.5), Inches(6.2), Inches(4.2)
    lay = {x.name: x for x in prs.slide_layouts}
    s = prs.slides.add_slide(lay["ACME Story left"])
    s.shapes.title.text = "Coffee is sold by the cup"
    s.placeholders[1].text = "A kilo makes 120 cups"
    s = prs.slides.add_slide(lay["ACME Photo"])
    s.shapes.title.text = "The roastery"
    s = prs.slides.add_slide(lay["ACME Free"])
    _box(s, "Headline", "Where the beans come from", 0.4, 0.4, 8, 0.8, 26, True, "FFFFFF")
    _box(s, "Body", "Ethiopia, Yemen and Brazil", 0.4, 1.6, 8, 1, 16, False, "FFFFFF")
    prs.save(str(path))
    with zipfile.ZipFile(path) as z:
        parts = {i.filename: z.read(i) for i in z.infolist()}
    for n in parts:                                          # the client's own theme, not PowerPoint's stock one
        if n.startswith("ppt/theme/"):
            t = parts[n].replace(b'name="Office Theme"', b'name="ACME 2026"')
            t = re.sub(rb'(<a:accent1>\s*<a:srgbClr val=")\w{6}', rb"\g<1>FCA311", t)
            parts[n] = re.sub(rb'(<a:(?:major|minor)Font>\s*<a:latin typeface=")[^"]*', rb"\g<1>Georgia", t)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for n, blob in parts.items():
            z.writestr(n, blob)
    return as_powerpoint(path, order=[2, 5, 1])


def arabic(path) -> Path:
    """Two slides in Arabic, right to left: bullets with a Latin brand name inside, and a right-to-left table."""
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[1])
    s.shapes.title.text = "نتائج الربع الثالث"
    s.placeholders[1].text = "ارتفعت المبيعات بنسبة 12%"
    s.placeholders[1].text_frame.add_paragraph().text = "شركة Edita تتصدر السوق"
    s2 = prs.slides.add_slide(prs.slide_layouts[5])
    s2.shapes.title.text = "المصانع"
    g = s2.shapes.add_table(3, 2, Inches(1), Inches(2), Inches(7), Inches(1.6))
    g.name = "جدول"
    g._element.graphic.graphicData.tbl.tblPr.set("rtl", "1")
    for i, row in enumerate((("المصنع", "الإنتاج"), ("طنطا", "410"), ("السويس", "362"))):
        for j, v in enumerate(row):
            g.table.cell(i, j).text = v
    for sl in (s, s2):
        for p in sl._element.iter(qn("a:p")):
            pp = p.get_or_add_pPr()
            pp.set("algn", "r")
            pp.set("rtl", "1")
            for rp in p.iter(qn("a:rPr")):
                rp.set("lang", "ar-EG")
    prs.save(str(path))
    return as_powerpoint(path, order=[4, 2])


def as_powerpoint(path, order, sections: dict | None = None) -> Path:
    """The same deck as PowerPoint saves it: double quotes and a CRLF in the XML declaration, slide parts named after
    `order` (PowerPoint numbers them by when they were made), a transition on slide 1, sections in the slide list."""
    path = Path(path)
    with zipfile.ZipFile(path) as z:
        parts = {i.filename: z.read(i) for i in z.infolist()}
    names = {f"slide{i + 1}": f"slide{n}" for i, n in enumerate(order)}
    new = {}
    for name, blob in parts.items():
        if name.endswith((".xml", ".rels")):
            blob = re.sub(rb"(slides/(?:_rels/)?)(slide\d+)(\.xml)",
                          lambda m: m[1] + names[m[2].decode()].encode() + m[3], blob)
            if re.match(r"ppt/slides/_rels/", name):      # a slide's link to another slide
                blob = re.sub(rb'(Target=")(slide\d+)(\.xml)', lambda m: m[1] + names[m[2].decode()].encode() + m[3], blob)
        name = re.sub(r"(slides/(?:_rels/)?)(slide\d+)(\.xml)", lambda m: m[1] + names[m[2]] + m[3], name)
        new[name] = blob
    first = f"ppt/slides/slide{order[0]}.xml"
    new[first] = new[first].replace(b"</p:clrMapOvr>", b'</p:clrMapOvr><p:transition spd="slow"><p:fade/></p:transition>')
    if sections:
        root = etree.fromstring(new["ppt/presentation.xml"])
        ids = [x.get("id") for x in root.find(qn("p:sldIdLst"))]
        body = "".join(f'<p14:section name="{n}" id="{{0000000{k}-0000-4000-8000-000000000000}}"><p14:sldIdLst>'
                       + "".join(f'<p14:sldId id="{ids[i]}"/>' for i in at) + "</p14:sldIdLst></p14:section>"
                       for k, (n, at) in enumerate(sections.items(), 1))
        ext = etree.fromstring(f'<p:extLst xmlns:p="{root.nsmap["p"]}"><p:ext uri="{{521415D9-36F7-43E2-AB2F-B90AF26B5E84}}">'
                               f'<p14:sectionLst xmlns:p14="{P14}">{body}</p14:sectionLst></p:ext></p:extLst>')
        old = root.find(qn("p:extLst"))
        if old is not None:
            root.remove(old)
        root.append(ext)
        new["ppt/presentation.xml"] = etree.tostring(root)
    head = b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, blob in new.items():
            if name.endswith((".xml", ".rels")):
                blob = head + re.sub(rb"^\s*<\?xml[^>]*\?>\s*", b"", blob)
            z.writestr(name, blob)
    return path


# ------------------------------------------------------------------------------------------------ reading a package

def package(path) -> dict[str, bytes]:
    with zipfile.ZipFile(path) as z:
        assert len(set(z.namelist())) == len(z.namelist()), "a part is in the package twice"
        return {n: z.read(n) for n in z.namelist()}


def rels(parts: dict, name: str) -> dict[str, tuple[str, str]]:
    """{relationship id: (its kind, the part it points at, or the address when it is outside)}."""
    d, b = posixpath.split(name)
    blob = parts.get(f"{d}/_rels/{b}.rels")
    out = {}
    for r in (etree.fromstring(blob) if blob else ()):
        t = r.get("Target")
        if r.get("TargetMode") != "External":
            t = t.lstrip("/") if t.startswith("/") else posixpath.normpath(posixpath.join(d, t))
        out[r.get("Id")] = (r.get("Type").rsplit("/", 1)[-1], t)
    return out


def slide_parts(path) -> list[str]:
    """The slide parts in the order a person sees them."""
    parts = package(path)
    at = rels(parts, "ppt/presentation.xml")
    lst = etree.fromstring(parts["ppt/presentation.xml"]).find(qn("p:sldIdLst"))
    return [at[x.get(f"{{{R}}}id")][1] for x in lst]


def slide_bytes(path) -> list[dict]:
    """Slide by slide, everything that slide shows: its own XML and the bytes of its charts, their workbooks, its
    pictures, notes and layout. Part names are left out: only the content has to stay."""
    parts, order = package(path), slide_parts(path)

    def under(name, seen):
        out = {"": parts[name]}
        for rid, (kind, target) in sorted(rels(parts, name).items()):
            if target in parts and target not in seen and kind in ("chart", "package", "image", "notesSlide", "slideLayout"):
                if kind == "slideLayout":
                    out[rid + " slideLayout"] = parts[target]
                    continue
                for k, v in under(target, seen | {target}).items():
                    out[f"{rid} {kind} {k}".strip()] = v
        return out
    return [under(n, {n}) for n in order]


def problems(path) -> list[str]:
    """What PowerPoint would repair or refuse: a part nobody points at, a link to a part that is gone, a content type
    missing, two slides or shapes with one id, a section naming a slide that is not in the deck."""
    parts, out = package(path), []
    reach, todo = set(), ["ppt/presentation.xml"]
    while todo:
        n = todo.pop()
        if n in reach:
            continue
        reach.add(n)
        for rid, (kind, t) in rels(parts, n).items():
            if t in parts:
                todo.append(t)
            elif not re.match(r"[a-z]+:", t):
                out.append(f"{n} {rid} points at {t}, which is not there")
    out += [f"{n} is left over: nothing points at it" for n in parts
            if n.startswith("ppt/") and "/_rels/" not in n and n not in reach]
    out += [f"{n} is left over: nothing points at it" for n in parts if n.startswith("ppt/") and "/_rels/" in n
            and n.replace("/_rels/", "/")[:-5] not in parts]
    root = etree.fromstring(parts["ppt/presentation.xml"])
    ids = [x.get("id") for x in root.find(qn("p:sldIdLst"))]
    if len(set(ids)) != len(ids):
        out.append("two slides have one id")
    sec = [x.get("id") for x in root.iter(f"{{{P14}}}sldId")]
    if sec and sorted(sec) != sorted(ids):
        out.append(f"the sections list slides {sorted(sec)}, the deck has {sorted(ids)}")
    order = slide_parts(path)
    if len(set(order)) != len(order):
        out.append("two places in the deck show one slide part")
    types = etree.fromstring(parts["[Content_Types].xml"])
    named = {x.get("PartName").lstrip("/") for x in types if x.get("PartName")}
    out += [f"{n} has no content type" for n in order if n not in named]
    out += [f"[Content_Types].xml names {n}, which is not there" for n in named if n not in parts]
    for n in (n for n in order if n in parts):
        x = etree.fromstring(parts[n])
        sid = [e.get("id") for e in x.iter(qn("p:cNvPr"))]
        if len(set(sid)) != len(sid):
            out.append(f"{n}: two shapes have one id")
        used = {v for e in x.iter() if isinstance(e.tag, str) for k, v in e.attrib.items() if k.startswith(f"{{{R}}}") and v}
        out += [f"{n} uses {u}, which it has no link for" for u in used - set(rels(parts, n))]
    return out
