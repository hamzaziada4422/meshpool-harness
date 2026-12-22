#!/usr/bin/env python3
"""Writes client templates and slide libraries that differ the way real ones do (every company is made up), to check that a deck
made through the app looks like that client's own deck (testkit/template_audit.py, app/tests/test_client_templates.py).

  northwind   16:9, logo picture top right, a footer bar across the bottom with the page number in it
  obsidian    16:9, a dark page (the master maps background to the dark slot), neon accents
  corvo       16:9, a colour band down the left with the logo in it, a breadcrumb above the title, fonts nobody has here
  halden      4:3 (10 x 7.5 in), a title band across the top
  bergmann    16:9, German layout names, wide margins, a rule under a two-line title area
  petrel      16:9 .potx with no slides in it, a corner shape, rounded font

  northwind_library   12 pages on northwind's own master: process, matrix, table, chart, team, timeline...
  solstice_library    12 pages of a company with no template of its own

    python3 testkit/masters/make_client_templates.py [out_dir] [name ...]
"""
from __future__ import annotations

import io
import sys
import zipfile
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
from pptx.enum.dml import MSO_THEME_COLOR as TC
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml import parse_xml
from pptx.util import Emu, Inches, Pt

A = "http://schemas.openxmlformats.org/drawingml/2006/main"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
NS = {"a": A, "p": P}
W16, H16 = 12192000 / 914400, 7.5
SLOTS = ("dk1", "lt1", "dk2", "lt2", "accent1", "accent2", "accent3", "accent4", "accent5", "accent6")


def _cols(s):
    return dict(zip(SLOTS, s.split()))


SPECS = {
    "northwind": dict(company="Northwind Meridian", fonts=("Georgia", "Calibri"), size=(W16, H16),
                      colors=_cols("1C2430 FFFFFF 12355B EEF2F6 12355B C8963E 3E7CB1 7FA3C2 C4CCD4 5D6875"),
                      title=(0.6, 0.4, 10.3, 0.95), body=(0.6, 1.6, 12.13, 5.0), title_pt=26, title_col="tx2",
                      art=[("rect", 0, 7.08, W16, 0.42, "dk2"), ("rect", 0, 7.03, W16, 0.05, "accent2")], logo=(11.35, 0.42, 1.38, 0.5),
                      ftr=(0.6, 7.13, 8.0, 0.32), num=(11.7, 7.13, 1.03, 0.32), foot_col="bg1", ftr_text="Northwind Meridian  |  Confidential",
                      cover="dk2", names=("Title Slide", "Title and Content", "Two Content", "Section Header", "Title Only", "Closing")),
    "obsidian": dict(company="Obsidian Grid", fonts=("Arial", "Arial"), size=(W16, H16), dark=True,
                     colors=_cols("0E1116 FFFFFF 1B2230 E6E9EF 00D1B2 FFB000 5B8DEF 9B6BFF 4A5568 A0AEC0"),
                     title=(0.7, 0.45, 11.9, 0.9), body=(0.7, 1.65, 11.9, 4.9), title_pt=28, title_col="tx1",
                     art=[("rect", 0.7, 0.32, 0.9, 0.06, "accent1")], logo=(0.7, 6.92, 1.3, 0.34),
                     ftr=(4.4, 6.92, 4.5, 0.34), num=(11.6, 6.92, 1.0, 0.34), foot_col="accent6", ftr_text="Obsidian Grid 2026",
                     cover="dk1", names=("Title Slide", "Title and Content", "Two Content", "Section Header", "Title Only", "Thank you")),
    "corvo": dict(company="Corvo & Hale", fonts=("Canela Deck", "Graphik"), size=(W16, H16),
                  colors=_cols("2A1F2D FFFFFF 5B2245 F6F1F4 8C2F5D D9A5B3 B5651D A88B9D CFC4CB 6E6070"),
                  title=(1.55, 0.95, 11.1, 0.95), body=(1.55, 2.15, 11.1, 4.45), title_pt=26, title_col="tx2",
                  art=[("rect", 0, 0, 1.05, H16, "dk2"), ("rect", 1.05, 0, 0.07, H16, "accent2")], logo=(0.17, 6.65, 0.7, 0.5),
                  crumb=(1.55, 0.5, 8.0, 0.32), ftr=(1.55, 6.95, 7.0, 0.3), num=(11.65, 6.95, 1.0, 0.3), foot_col="accent6",
                  ftr_text="Corvo & Hale LLP. Privileged and confidential", cover="dk2",
                  names=("Cover", "Text", "Two columns", "Divider", "Headline only", "Back cover")),
    "halden": dict(company="Halden Water", fonts=("Calibri", "Calibri"), size=(10.0, 7.5),
                   colors=_cols("16302B FFFFFF 0B5D51 EDF5F3 0B7A6B F2B632 3FA796 8CBDB4 C5D3D0 566B66"),
                   title=(0.5, 0.15, 7.6, 0.85), body=(0.5, 1.45, 9.0, 5.25), title_pt=24, title_col="bg1",
                   art=[("rect", 0, 0, 10.0, 1.15, "dk2"), ("rect", 0, 1.15, 10.0, 0.06, "accent2")], logo=(8.35, 0.32, 1.2, 0.5),
                   ftr=(0.5, 6.98, 6.0, 0.3), num=(8.5, 6.98, 1.0, 0.3), foot_col="accent6", ftr_text="Halden Municipal Water",
                   cover="dk2", names=("Title Slide", "Title and Content", "Two Content", "Section Header", "Title Only", "End")),
    "bergmann": dict(company="Bergmann Werke", fonts=("Verdana", "Verdana"), size=(W16, H16),
                     colors=_cols("222222 FFFFFF 3A3F45 F3F2EF C4381B F4C7A8 E28743 8C8F94 CFCFCB 6A6D72"),
                     title=(1.2, 0.5, 9.4, 1.05), body=(1.2, 1.95, 10.93, 4.6), title_pt=22, title_col="tx1",
                     art=[("rect", 1.2, 1.62, 10.93, 0.03, "accent1"), ("rect", 1.2, 6.82, 10.93, 0.01, "accent5")], logo=(10.85, 0.62, 1.28, 0.48),
                     ftr=(1.2, 6.92, 7.0, 0.3), num=(11.13, 6.92, 1.0, 0.3), foot_col="accent6", ftr_text="Bergmann Werke AG  |  Intern",
                     cover="accent1", names=("Titelfolie", "Titel und Inhalt", "Zwei Inhalte", "Abschnittsüberschrift", "Nur Titel", "Schlussfolie")),
    "petrel": dict(company="Petrel Health", fonts=("Century Gothic", "Century Gothic"), size=(W16, H16),
                   colors=_cols("1F2340 FFFFFF 3B2E83 F1F0FA 5B4BC4 FFC2B4 FF6F59 9A90DB CDCBE0 66688A"),
                   title=(0.8, 0.55, 10.4, 0.9), body=(0.8, 1.75, 11.73, 4.75), title_pt=26, title_col="tx2",
                   art=[("tri", 11.9, 0, W16 - 11.9, 1.45, "accent3")], logo=(0.8, 6.88, 1.2, 0.36),
                   ftr=(3.0, 6.9, 6.5, 0.32), num=(11.53, 6.9, 1.0, 0.32), foot_col="accent6", ftr_text="Petrel Health  |  For discussion",
                   cover="lt2", potx=True, names=("Title Slide", "Title and Content", "Two Content", "Section Header", "Title Only", "Closing")),
    "solstice": dict(company="Solstice Retail", fonts=("Trebuchet MS", "Trebuchet MS"), size=(W16, H16),
                     colors=_cols("2B2118 FFFFFF 7A3E12 FBF4EC D9660A F5D9A8 A3B18A C9A27A D9CFC0 7A6A58"),
                     title=(0.6, 0.4, 12.1, 0.9), body=(0.6, 1.6, 12.13, 5.0), title_pt=26, title_col="tx2",
                     art=[("rect", 0, 0, W16, 0.12, "accent1")], logo=(11.5, 6.9, 1.2, 0.36), ftr=(0.6, 6.92, 6.0, 0.32),
                     num=(9.8, 6.92, 1.0, 0.32), foot_col="accent6", ftr_text="Solstice Retail Group", cover="accent1",
                     names=("Title Slide", "Title and Content", "Two Content", "Section Header", "Title Only", "Closing")),
}


# ------------------------------------------------------------------------------------------------ building blocks
def _logo_png(sp, light: bool) -> bytes:
    from PIL import Image, ImageDraw
    x, y, w, h = sp["logo"]
    W, H = int(w * 300), int(h * 300)
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    rgb = lambda k: tuple(int(sp["colors"][k][i:i + 2], 16) for i in (0, 2, 4)) + (255,)   # noqa: E731
    a = rgb("accent2" if light else "accent1")
    d.ellipse((2, 2, H - 2, H - 2), fill=a)
    d.pieslice((2, 2, H - 2, H - 2), 300, 60, fill=(255, 255, 255, 255) if light else rgb("dk2"))
    for i, k in enumerate((0.9, 0.62)):                                         # two bars for the name: no font needed
        d.rectangle((H + 12, int(H * (0.2 + 0.36 * i)), H + 12 + int((W - H - 14) * k), int(H * (0.42 + 0.36 * i))),
                    fill=(255, 255, 255, 255) if light else rgb("dk1" if not sp.get("dark") else "lt1"))
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


def _emu(v):
    return str(int(round(v * 914400)))


def _art(i, kind, x, y, w, h, clr):
    geom, flip = ("rtTriangle", ' flipH="1" flipV="1"') if kind == "tri" else ("rect", "")
    return parse_xml(f'<p:sp xmlns:p="{P}" xmlns:a="{A}"><p:nvSpPr><p:cNvPr id="{60 + i}" name="Artwork {i + 1}"/><p:cNvSpPr/><p:nvPr userDrawn="1"/>'
                     f'</p:nvSpPr><p:spPr><a:xfrm{flip}><a:off x="{_emu(x)}" y="{_emu(y)}"/><a:ext cx="{_emu(w)}" cy="{_emu(h)}"/></a:xfrm>'
                     f'<a:prstGeom prst="{geom}"><a:avLst/></a:prstGeom><a:solidFill><a:schemeClr val="{clr}"/></a:solidFill><a:ln><a:noFill/></a:ln>'
                     f'</p:spPr><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr lang="en-US"/></a:p></p:txBody></p:sp>')


def _ph(i, name, typ, idx, box, prompt, pt=None, col=None, bold=None, algn=None, anchor=None, extra=""):
    x, y, w, h = box
    t = f' type="{typ}"' if typ else ""
    ix = f' idx="{idx}"' if idx is not None else ""
    rp = "".join([f' sz="{int(pt * 100)}"' if pt else "", f' b="{int(bold)}"' if bold is not None else ""])
    fill = f'<a:solidFill><a:schemeClr val="{col}"/></a:solidFill>' if col else ""
    al = f' algn="{algn}"' if algn else ""
    none = "<a:buNone/>" if idx == 13 else ""
    lst = f'<a:lstStyle><a:lvl1pPr{al}{extra}>{none}<a:defRPr{rp}>{fill}</a:defRPr></a:lvl1pPr></a:lstStyle>' if rp or fill or al or extra else "<a:lstStyle/>"
    run = ('<a:fld id="{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}" type="slidenum"><a:rPr lang="en-US"/><a:t>‹#›</a:t></a:fld>' if typ == "sldNum"
           else f'<a:r><a:rPr lang="en-US"/><a:t>{prompt}</a:t></a:r>')
    anc = f' anchor="{anchor}"' if anchor else ""
    return parse_xml(f'<p:sp xmlns:p="{P}" xmlns:a="{A}"><p:nvSpPr><p:cNvPr id="{i}" name="{name}"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>'
                     f'<p:nvPr><p:ph{t}{ix}/></p:nvPr></p:nvSpPr><p:spPr><a:xfrm><a:off x="{_emu(x)}" y="{_emu(y)}"/><a:ext cx="{_emu(w)}" cy="{_emu(h)}"/>'
                     f'</a:xfrm></p:spPr><p:txBody><a:bodyPr lIns="0" rIns="0" tIns="0" bIns="0"{anc}><a:normAutofit/></a:bodyPr>{lst}<a:p>{run}</a:p></p:txBody></p:sp>')


def _clear(holder):
    tree = holder.shapes._spTree
    for el in list(tree):
        if el.tag.rsplit("}", 1)[-1] in ("sp", "pic", "grpSp", "cxnSp", "graphicFrame"):
            tree.remove(el)
    return tree


def _bg(holder, clr):
    c = holder._element.find("p:cSld", NS)
    old = c.find("p:bg", NS)
    if old is not None:
        c.remove(old)
    c.insert(0, parse_xml(f'<p:bg xmlns:p="{P}" xmlns:a="{A}"><p:bgPr><a:solidFill><a:schemeClr val="{clr}"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>'))


def _logo(holder, png, box):
    """A picture on a master or layout: python-pptx adds pictures to slides only."""
    _, rid = holder.part.get_or_add_image_part(io.BytesIO(png))
    x, y, w, h = box
    holder.shapes._spTree.append(parse_xml(
        f'<p:pic xmlns:p="{P}" xmlns:a="{A}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><p:nvPicPr>'
        f'<p:cNvPr id="80" name="Logo" descr="Logo"/><p:cNvPicPr/><p:nvPr userDrawn="1"/></p:nvPicPr><p:blipFill><a:blip r:embed="{rid}"/>'
        f'<a:stretch><a:fillRect/></a:stretch></p:blipFill><p:spPr><a:xfrm><a:off x="{_emu(x)}" y="{_emu(y)}"/><a:ext cx="{_emu(w)}" cy="{_emu(h)}"/></a:xfrm>'
        f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>'))


def _on_dark(sp):
    return sp["cover"] not in ("lt2", "lt1")


def template(name: str):
    """The template as a Presentation with its master and six layouts and no slides."""
    sp = SPECS[name]
    prs = Presentation()
    W, H = sp["size"]
    prs.slide_width, prs.slide_height = Emu(round(W * 914400)), Emu(round(H * 914400))
    m = prs.slide_masters[0]
    part = m.part.part_related_by(RT.THEME)
    x = etree.fromstring(part.blob)
    x.set("name", sp["company"].replace("&", "and"))
    cs = x.find(".//a:clrScheme", NS)
    cs.set("name", sp["company"].replace("&", "and"))
    for el in cs:
        k = etree.QName(el).localname
        v = sp["colors"].get(k) or {"hlink": sp["colors"]["accent1"], "folHlink": sp["colors"]["accent6"]}.get(k)
        for c in list(el):
            el.remove(c)
        etree.SubElement(el, f"{{{A}}}srgbClr", val=v)
    for kind, f in zip(("major", "minor"), sp["fonts"]):
        x.find(f".//a:{kind}Font/a:latin", NS).set("typeface", f)
    part._blob = etree.tostring(x, xml_declaration=True, encoding="UTF-8", standalone=True)
    if sp.get("dark"):
        cm = m._element.find("p:clrMap", NS)
        cm.set("bg1", "dk1"), cm.set("tx1", "lt1"), cm.set("bg2", "dk2"), cm.set("tx2", "lt2")
    tx = m._element.find("p:txStyles", NS)
    t1 = tx.find("p:titleStyle/a:lvl1pPr", NS)
    t1.set("algn", "l")
    d = t1.find("a:defRPr", NS)
    d.set("sz", str(sp["title_pt"] * 100)), d.set("b", "0" if name in ("northwind", "corvo") else "1")
    d.find("a:solidFill/a:schemeClr", NS).set("val", sp["title_col"])
    for lvl, sz in zip(range(1, 6), (18, 16, 14, 12, 12)):
        tx.find(f"p:bodyStyle/a:lvl{lvl}pPr/a:defRPr", NS).set("sz", str(sz * 100))
    _bg(m, "bg1")
    tree = _clear(m)
    for i, a in enumerate(sp["art"]):
        tree.append(_art(i, *a))
    foot = lambda n: [_ph(n, "Footer Placeholder", "ftr", 11, sp["ftr"], sp["ftr_text"].replace("&", "&amp;"), 9, sp["foot_col"], False, "l", "ctr"),   # noqa: E731
                      _ph(n + 1, "Slide Number Placeholder", "sldNum", 12, sp["num"], "", 9, sp["foot_col"], False, "r", "ctr")]
    for el in [_ph(2, "Title Placeholder", "title", None, sp["title"], "Click to edit the title", anchor="b" if name != "bergmann" else "t"),
               _ph(3, "Text Placeholder", "body", 1, sp["body"], "Click to edit the text")] + foot(4):
        tree.append(el)
    light = sp["logo"][0] < 1.0 and name == "corvo" or name == "halden" or bool(sp.get("dark"))
    _logo(m, _logo_png(sp, light), sp["logo"])
    lays = list(prs.slide_layouts)
    for lay in lays[6:]:
        prs.slide_layouts.remove(lay)
    bx, by, bw, bh = sp["body"]
    g = 0.35
    dark = _on_dark(sp)
    fg = ("bg1" if not sp.get("dark") else "tx1") if dark else "tx2"
    cx = max(sp["title"][0], 0.9)
    for lay, nm, k in zip(lays, sp["names"], ("cover", "text", "two", "section", "title", "closing")):
        lay.name = nm
        t = _clear(lay)
        if k in ("cover", "section", "closing"):
            lay._element.set("showMasterSp", "0")
            lay._element.set("type", {"cover": "title", "section": "secHead", "closing": "blank"}[k]) if k != "closing" else lay._element.attrib.pop("type", None)
            _bg(lay, sp["cover"] if k != "section" else "lt2" if dark and not sp.get("dark") else sp["cover"])
            f = fg if k != "section" else ("tx2" if dark and not sp.get("dark") else fg)
            t.append(_art(0, "rect", 0, H - 0.55, W, 0.55, "accent2"))
            t.append(_art(1, "rect", cx, 3.95 if k == "cover" else 3.6, 1.6, 0.06, "accent2" if k != "section" else "accent1"))
            wide = min(W - 2 * cx, 10.0)
            t.append(_ph(2, "Title", "ctrTitle" if k == "cover" else "title", None, (cx, 1.9 if k == "cover" else 2.2, wide, 1.8 if k == "cover" else 1.2),
                         "Presentation title", 38 if k == "cover" else 32, f, None, "l", "b"))
            t.append(_ph(3, "Subtitle", "subTitle" if k == "cover" else "body", 1, (cx, 4.2 if k == "cover" else 3.85, wide, 0.9),
                         "Subtitle, date" if k == "cover" else "Short description", 18, f, None, "l", "t", ' marL="0" indent="0"'))
            t[-1].find(".//a:lvl1pPr", NS).insert(0, parse_xml(f'<a:buNone xmlns:a="{A}"/>'))
            box = (cx, 0.6, sp["logo"][2] * (1.3 if name != "corvo" else 1), sp["logo"][3] * (1.3 if name != "corvo" else 1))
            _logo(lay, _logo_png(sp, (dark and k != "section") or bool(sp.get("dark"))), box)
            continue
        lay._element.set("type", {"text": "obj", "two": "twoObj", "title": "titleOnly"}[k])
        t.append(_ph(2, "Title", "title", None, sp["title"], "Click to edit the title"))
        t[-1].find("p:spPr", NS).remove(t[-1].find("p:spPr/a:xfrm", NS))
        if k == "text":
            t.append(_ph(3, "Content", None, 1, sp["body"], "Click to edit the text"))
        if k == "two":
            w2 = (bw - g) / 2
            t.append(_ph(3, "Content left", None, 1, (bx, by, w2, bh), "Click to edit the text"))
            t.append(_ph(4, "Content right", None, 2, (bx + w2 + g, by, w2, bh), "Click to edit the text"))
        if sp.get("crumb"):
            t.append(_ph(7, "Breadcrumb", "body", 13, sp["crumb"], "Section", 11, "accent1", None, "l", "ctr", ' marL="0" indent="0"'))
        for el in foot(8):
            t.append(el)
    return prs


# ------------------------------------------------------------------------------------------------ slides
def _slide(prs, lay, title, *texts, sp=None):
    """A slide on layout number `lay` with its placeholders filled, the footer and page number shown as PowerPoint does."""
    layout = prs.slide_layouts[lay]
    s = prs.slides.add_slide(layout)
    s.shapes.title.text = title
    phs = [p for p in s.placeholders if p.placeholder_format.type is not None and p.placeholder_format.idx not in (0, 13)]
    for p, t in zip(phs, texts):
        p.text_frame.text = t[0] if isinstance(t, (list, tuple)) else t
        for x in t[1:] if isinstance(t, (list, tuple)) else ():
            p.text_frame.add_paragraph().text = x
    for p in list(s.placeholders):
        if p.placeholder_format.idx == 13:
            p.text_frame.text = "Quarterly review"
        elif not p.text_frame.text.strip():
            p._element.getparent().remove(p._element)
    if sp and lay in (1, 2, 4):
        import copy
        for q in layout.placeholders:
            if q.placeholder_format.idx in (11, 12):
                s.shapes._spTree.append(copy.deepcopy(q._element))
    return s


def _box(s, x, y, w, h, text="", fill="accent1", fg="bg1", shape=MSO_SHAPE.RECTANGLE, pt=14, bold=False, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE):
    tc = {"bg1": TC.BACKGROUND_1, "tx1": TC.TEXT_1, "tx2": TC.TEXT_2, "bg2": TC.BACKGROUND_2, **{f"accent{i}": getattr(TC, f"ACCENT_{i}") for i in range(1, 7)}}
    b = s.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    b.shadow.inherit = False
    b.line.fill.background()
    if fill:
        b.fill.solid()
        b.fill.fore_color.theme_color = tc[fill]
    else:
        b.fill.background()
    tf = b.text_frame
    tf.word_wrap, tf.vertical_anchor = True, anchor
    for i, ln in enumerate(text.split("\n")):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        r = p.add_run()
        r.text, r.font.size, r.font.bold = ln, Pt(pt if i == 0 or not bold else pt - 2), bold and i == 0
        r.font.color.theme_color = tc[fg]
    return b


def _chart(s, kind, x, y, w, h, cats, series, accents=(TC.ACCENT_1, TC.ACCENT_2, TC.ACCENT_3)):
    cd = CategoryChartData()
    cd.categories = cats
    for n, v in series:
        cd.add_series(n, v)
    ch = s.shapes.add_chart(kind, Inches(x), Inches(y), Inches(w), Inches(h), cd).chart
    ch.has_legend = len(series) > 1
    if ch.has_legend:
        ch.legend.position, ch.legend.include_in_layout = XL_LEGEND_POSITION.BOTTOM, False
    ch.font.size = Pt(12)
    for ser, c in zip(ch.plots[0].series, accents):
        ser.format.fill.solid()
        ser.format.fill.fore_color.theme_color = c
    ch.plots[0].has_data_labels = True
    return ch


def _table(s, x, y, w, rows, rh=0.42):
    t = s.shapes.add_table(len(rows), len(rows[0]), Inches(x), Inches(y), Inches(w), Inches(rh * len(rows))).table
    for i, r in enumerate(rows):
        for j, v in enumerate(r):
            c = t.cell(i, j)
            c.text = v
            c.text_frame.paragraphs[0].runs[0].font.size = Pt(12)
    return t


def samples(name: str, prs):
    """The template's own sample pages: cover, text, two columns, chart, section, closing."""
    sp = SPECS[name]
    bx, by, bw, bh = sp["body"]
    _slide(prs, 0, f"{sp['company']} presentation title", "Subtitle and date", sp=sp)
    _slide(prs, 1, "Our group serves four regions from nine sites", ["Founded in 1987 with a single site", "Nine sites in four regions today", "2,400 colleagues"], sp=sp)
    _slide(prs, 3, "Section title", "What this section covers", sp=sp)
    s = _slide(prs, 4, "Sales grew in every quarter of the year", sp=sp)
    _chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, bx, by, bw, bh, ["Q1", "Q2", "Q3", "Q4"], [("2025", (12, 14, 15, 17)), ("2026", (15, 17, 18, 21))])
    s = _slide(prs, 4, "Two of our sites carry most of the volume", sp=sp)
    _table(s, bx, by, bw, [["Site", "Volume", "Share"], ["North", "412", "38%"], ["East", "301", "28%"], ["Other sites", "367", "34%"]])
    _slide(prs, 5, "Thank you", "contact@example.com", sp=sp)


def library(name: str, prs):
    """Twelve pages in the client's style, one structure each."""
    sp = SPECS[name]
    x, y, w, h = sp["body"]
    n = lambda k, gap: (w - gap * (k - 1)) / k   # noqa: E731
    s = _slide(prs, 4, "Process: five steps from order to cash", sp=sp)
    for i, t in enumerate(("Order", "Plan", "Pick", "Ship", "Invoice")):
        cw = n(5, 0.08)
        _box(s, x + i * (cw + 0.08), y + 0.3, cw, 1.0, t, "accent1" if i % 2 == 0 else "accent3", shape=MSO_SHAPE.CHEVRON if i else MSO_SHAPE.PENTAGON, pt=16, bold=True)
        _box(s, x + i * (cw + 0.08), y + 1.55, cw - 0.15, 2.4, f"What happens in the step called {t.lower()} and who does it", "bg2", "tx1", pt=14, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP)
    s = _slide(prs, 4, "Matrix: effort and value of each initiative", sp=sp)
    q = (("Quick wins", "accent1", "bg1"), ("Major projects", "tx2", "bg1"), ("Fill-ins", "bg2", "tx1"), ("Reconsider", "accent5", "tx1"))
    for i, (t, f, c) in enumerate(q):
        qw, qh = n(2, 0.15), (h - 0.15) / 2
        _box(s, x + (i % 2) * (qw + 0.15), y + (i // 2) * (qh + 0.15), qw, qh, f"{t}\nShort text that explains the quadrant", f, c, pt=18, bold=True)
    s = _slide(prs, 4, "Table: status of each workstream", sp=sp)
    _table(s, x, y + 0.1, w, [["Workstream", "Owner", "Status", "Due"], ["Sites", "A. Moreno", "On track", "March"], ["Systems", "J. Okafor", "At risk", "May"], ["People", "L. Brandt", "On track", "June"], ["Finance", "S. Ito", "Done", "January"]], 0.6)
    s = _slide(prs, 4, "Chart: sales by product line", sp=sp)
    _chart(s, XL_CHART_TYPE.COLUMN_STACKED, x, y, w * 0.62, h, ["2023", "2024", "2025", "2026"], [("Core", (30, 32, 35, 37)), ("New", (4, 8, 13, 19)), ("Services", (6, 7, 9, 12))])
    _box(s, x + w * 0.66, y + 0.2, w * 0.34, h - 0.6, "What the chart shows\nTwo or three lines of comment go here", "bg2", "tx1", pt=16, bold=True, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP)
    s = _slide(prs, 4, "Team: the people who lead the programme", sp=sp)
    for i, t in enumerate(("Ana Moreno", "James Okafor", "Lena Brandt", "Sho Ito")):
        cw = n(4, 0.25)
        _box(s, x + i * (cw + 0.25), y + 0.2, cw, 3.9, "", "bg2", "tx1")
        _box(s, x + i * (cw + 0.25) + cw / 2 - 0.55, y + 0.5, 1.1, 1.1, "".join(p[0] for p in t.split()), "accent1", shape=MSO_SHAPE.OVAL, pt=20, bold=True)
        _box(s, x + i * (cw + 0.25), y + 1.8, cw, 0.9, f"{t}\nRole in the team", None, "tx1", pt=16, bold=True)
    s = _slide(prs, 4, "Timeline: milestones of the year", sp=sp)
    _box(s, x, y + 1.7, w, 0.06, "", "accent5")
    for i, t in enumerate(("January", "April", "July", "October")):
        cw = n(4, 0.2)
        _box(s, x + i * (cw + 0.2) + 0.02, y + 1.58, 0.3, 0.3, "", "accent2", shape=MSO_SHAPE.OVAL)
        _box(s, x + i * (cw + 0.2), y + 0.9, cw, 0.5, t, None, "accent1", pt=18, bold=True, align=PP_ALIGN.LEFT)
        _box(s, x + i * (cw + 0.2), y + 2.1, cw, 1.4, "What is finished by this date", None, "tx1", pt=14, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP)
    s = _slide(prs, 4, "Three pillars of the strategy", sp=sp)
    for i, t in enumerate(("Grow", "Simplify", "Invest")):
        cw = n(3, 0.3)
        _box(s, x + i * (cw + 0.3), y + 0.2, cw, 0.8, t, "tx2", pt=20, bold=True)
        _box(s, x + i * (cw + 0.3), y + 1.0, cw, 3.2, "What the pillar means for the business and how it is measured", "bg2", "tx1", pt=14, anchor=MSO_ANCHOR.TOP)
    s = _slide(prs, 4, "Key figures of the year", sp=sp)
    for i, (v, t) in enumerate((("$214M", "Revenue"), ("14.7%", "Margin"), ("96%", "On-time delivery"), ("2,400", "Colleagues"))):
        cw = n(4, 0.25)
        _box(s, x + i * (cw + 0.25), y + 0.8, cw, 1.1, v, None, "accent1", pt=36, bold=True)
        _box(s, x + i * (cw + 0.25), y + 1.95, cw, 0.7, t, None, "tx1", pt=14)
    s = _slide(prs, 4, "Funnel: from lead to customer", sp=sp)
    for i, t in enumerate(("Leads", "Meetings", "Offers", "Customers")):
        fw = w * (0.62 - 0.11 * i)
        _box(s, x + (w * 0.62 - fw) / 2, y + 0.1 + i * 1.08, fw, 0.98, t, ("accent1", "accent3", "accent4", "tx2")[i], pt=16, bold=True)
        _box(s, x + w * 0.66, y + 0.1 + i * 1.08, w * 0.34, 0.98, "What happens at this stage", None, "tx1", pt=14, align=PP_ALIGN.LEFT)
    s = _slide(prs, 4, "Cycle: plan, do, check, act", sp=sp)
    for i, t in enumerate(("Plan", "Do", "Check", "Act")):
        px, py = ((0, -1), (1, 0), (0, 1), (-1, 0))[i]
        _box(s, x + w / 2 - 0.8 + px * 2.4, y + h / 2 - 0.55 + py * 1.6, 1.6, 1.1, t, ("accent1", "accent3", "tx2", "accent4")[i], shape=MSO_SHAPE.OVAL, pt=16, bold=True)
    s = _slide(prs, 4, "Agenda: what we will cover today", sp=sp)
    for i, t in enumerate(("Results", "Outlook", "Risks", "Decisions")):
        _box(s, x, y + 0.2 + i * 1.0, 0.8, 0.8, f"0{i + 1}", "accent1", pt=20, bold=True)
        _box(s, x + 1.0, y + 0.2 + i * 1.0, w - 1.0, 0.8, t, "bg2", "tx1", pt=18, align=PP_ALIGN.LEFT)
    s = _slide(prs, 2, "Two columns: today and tomorrow", ["Today", "Nine sites with their own plans", "Two order systems"], ["Tomorrow", "One plan for every site", "One order system"], sp=sp)


def save(prs, path: Path, potx: bool = False) -> Path:
    prs.save(path)
    if potx:                                                    # a real .potx has its own content type
        b = path.read_bytes()
        out = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(b)) as zi, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zo:
            for it in zi.namelist():
                d = zi.read(it)
                if it == "[Content_Types].xml":
                    d = d.replace(b"presentationml.presentation.main+xml", b"presentationml.template.main+xml")
                zo.writestr(it, d)
        path.write_bytes(out.getvalue())
    return path


FILES = {"northwind": "Northwind Meridian template.pptx", "obsidian": "Obsidian Grid master.pptx", "corvo": "Corvo Hale deck template.pptx",
         "halden": "Halden Water 4x3.pptx", "bergmann": "Bergmann Vorlage.pptx", "petrel": "Petrel Health.potx",
         "northwind_library": "Northwind slide library.pptx", "solstice_library": "Solstice slide library.pptx"}


def make(name: str, out: Path) -> Path:
    base = name.replace("_library", "")
    prs = template(base)
    if name.endswith("_library"):
        library(base, prs)
    elif not SPECS[base].get("potx"):
        samples(base, prs)
    prs.core_properties.title = SPECS[base]["company"]
    return save(prs, Path(out) / FILES[name], bool(SPECS[base].get("potx")) and not name.endswith("_library"))


if __name__ == "__main__":
    o = Path(sys.argv[1] if len(sys.argv) > 1 else "client_templates")
    o.mkdir(parents=True, exist_ok=True)
    for n_ in sys.argv[2:] or list(FILES):
        print(make(n_, o))
