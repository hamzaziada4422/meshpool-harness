#!/usr/bin/env python3
"""Writes the template-matrix masters: fictional company templates that differ the way real ones do, so one deck can be
built on each and checked (testkit/template_matrix.py, app/tests/test_look_and_templates_0041.py).

Every brand here is made up. Each file is a small deck (its master, its layouts, one sample slide) as a user would
upload it:

  aurora        plain 16:9 master, teal and amber, Calibri, a word mark top right on the master
  basalt        a dark title band across the top of every content slide, the title in white inside it, Georgia/Arial
  cobalt_small  16:9 at 10 x 5.625 in (the old PowerPoint widescreen size), scaled by meshpool to 13.33 x 7.5
  dune_43       4:3 (10 x 7.5 in): meshpool keeps the colours and fonts and draws on its own 16:9 layout
  ember         an accent stripe down the left edge, a footer line and a picture logo bottom right, 32 pt titles
  fjord         a tall title area (two-line titles) with a rule under it, Cambria/Calibri, greens
  graphite_1610 16:10 (13.33 x 8.33 in): kept as colours and fonts, like 4:3

The designed master with two slide masters and named placeholders is testkit/masters/hrc_master.pptx.

    python3 testkit/masters/make_matrix_masters.py [out_dir]     # default: testkit/masters/matrix
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.util import Emu, Inches, Pt

A = "http://schemas.openxmlformats.org/drawingml/2006/main"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
NS = {"a": A, "p": P}
EMU = 914400

SPECS = {
    "aurora": {"expect": "master", "size": (13.333, 7.5), "fonts": ("Calibri", "Calibri"),
               "colors": {"dk1": "1B2A2F", "lt1": "FFFFFF", "dk2": "0E4D57", "lt2": "EEF5F5", "accent1": "0F8B8D",
                          "accent2": "F2A541", "accent3": "5FB7B9", "accent4": "7A9EA3", "accent5": "C8D3D5",
                          "accent6": "5E6B6E"},
               "mark": "AURORA", "title_box": (0.6, 0.35, 12.13, 0.9)},
    "basalt": {"expect": "master", "size": (13.333, 7.5), "fonts": ("Georgia", "Arial"),
               "colors": {"dk1": "222222", "lt1": "FFFFFF", "dk2": "2E3138", "lt2": "F1F1EF", "accent1": "B5523B",
                          "accent2": "E3C9A8", "accent3": "D98C6C", "accent4": "8A8D93", "accent5": "CFCFCB",
                          "accent6": "6C6F75"},
               "band": 1.15, "title_box": (0.6, 0.18, 12.13, 0.8), "title_white": True},
    "cobalt_small": {"expect": "master", "size": (10.0, 5.625), "fonts": ("Arial", "Arial"),
                     "colors": {"dk1": "111827", "lt1": "FFFFFF", "dk2": "1E3A8A", "lt2": "EFF4FF", "accent1": "2563EB",
                                "accent2": "93C5FD", "accent3": "0EA5E9", "accent4": "60A5FA", "accent5": "CBD5E1",
                                "accent6": "64748B"},
                     "title_box": (0.45, 0.25, 9.1, 0.7)},
    "dune_43": {"expect": "forge", "size": (10.0, 7.5), "fonts": ("Trebuchet MS", "Trebuchet MS"),
                "colors": {"dk1": "2B2118", "lt1": "FFFFFF", "dk2": "6B4F2A", "lt2": "F7F1E8", "accent1": "C0841A",
                           "accent2": "E9D3A8", "accent3": "8C6A3B", "accent4": "B9A27F", "accent5": "D9CFC0",
                           "accent6": "7A6A58"},
                "title_box": (0.5, 0.3, 9.0, 0.9)},
    "ember": {"expect": "master", "size": (13.333, 7.5), "fonts": ("Calibri", "Calibri"),
              "colors": {"dk1": "1F1A17", "lt1": "FFFFFF", "dk2": "5C1F12", "lt2": "FBF1EC", "accent1": "D9480F",
                         "accent2": "FFD8A8", "accent3": "F08C4B", "accent4": "A6624A", "accent5": "DDD2CC",
                         "accent6": "6F625B"},
              "stripe": 0.28, "footer": "Ember Holdings | Internal", "logo": True, "title_box": (0.75, 0.3, 11.9, 0.95),
              "title_pt": 32},
    "fjord": {"expect": "forge", "size": (13.333, 7.5), "fonts": ("Cambria", "Calibri"),
              "colors": {"dk1": "102A1E", "lt1": "FFFFFF", "dk2": "1D4D35", "lt2": "EEF4EF", "accent1": "2F8F5B",
                         "accent2": "C7E3CF", "accent3": "66B88A", "accent4": "8FAF9A", "accent5": "C9D6CD",
                         "accent6": "5B6F63"},
              "title_box": (0.6, 0.3, 12.13, 1.35), "rule_y": 1.72},
    "graphite_1610": {"expect": "forge", "size": (13.333, 8.333), "fonts": ("Segoe UI", "Segoe UI"),
                      "colors": {"dk1": "1A1A1A", "lt1": "FFFFFF", "dk2": "2B2B2B", "lt2": "F0F0F0", "accent1": "E8590C",
                                 "accent2": "FFD43B", "accent3": "F08C4B", "accent4": "8C8C8C", "accent5": "CFCFCF",
                                 "accent6": "6B6B6B"},
                      "title_box": (0.6, 0.35, 12.13, 0.9)},
}


def _theme(prs):
    return prs.slide_masters[0].part.part_related_by(RT.THEME)


def _set_theme(prs, colors: dict, fonts: tuple, name: str) -> None:
    part = _theme(prs)
    root = etree.fromstring(part.blob)
    cs = root.find(".//a:clrScheme", NS)
    cs.set("name", name.title())
    for slot, hexv in colors.items():
        el = cs.find(f"a:{slot}", NS)
        if el is None:
            continue
        for ch in list(el):
            el.remove(ch)
        etree.SubElement(el, f"{{{A}}}srgbClr", val=hexv)
    fs = root.find(".//a:fontScheme", NS)
    fs.set("name", name.title())
    for tag, face in zip(("majorFont", "minorFont"), fonts):
        fs.find(f"a:{tag}/a:latin", NS).set("typeface", face)
    part._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def _rescale(holder, sx: float, sy: float) -> None:
    for sh in holder.shapes:
        if sh.left is not None:
            sh.left, sh.top = int(sh.left * sx), int(sh.top * sy)
            sh.width, sh.height = int(sh.width * sx), int(sh.height * sy)


def _title_ph(holder):
    for sh in holder.placeholders:
        if sh.placeholder_format.type in (1, 3):           # title, centre title
            return sh
    return None


class _OnMaster:
    """Shapes drawn on a scratch slide and moved onto the master (python-pptx adds shapes to slides only)."""

    def __init__(self, prs, m):
        self.prs, self.m = prs, m
        blank = next(lay for lay in m.slide_layouts if lay.name == "Blank")
        self.sl = prs.slides.add_slide(blank)
        self.shapes = self.sl.shapes

    def keep(self, shp, back=False):
        el = shp._element
        el.getparent().remove(el)
        tree = self.m.shapes._spTree
        if back:
            tree.insert(2, el)                             # after nvGrpSpPr and grpSpPr: drawn first, under the text
        else:
            tree.append(el)
        return el

    def picture(self, data: bytes, x, y, w, h, name):
        pic = self.shapes.add_picture(io.BytesIO(data), x, y, w, h)
        pic.name = name
        el = self.keep(pic)
        _part, rid = self.m.part.get_or_add_image_part(io.BytesIO(data))
        el.find(".//a:blip", NS).set("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed", rid)

    def done(self):
        sid = self.prs.slides._sldIdLst[-1]
        self.prs.part.drop_rel(sid.rId)
        self.prs.slides._sldIdLst.remove(sid)


def _logo_png() -> bytes:
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (360, 120), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((6, 18, 90, 102), fill=(217, 72, 15, 255))
    d.rectangle((110, 46, 350, 74), fill=(31, 26, 23, 255))
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


def build(name: str, spec: dict, out_dir: Path) -> Path:
    prs = Presentation()
    w, h = spec["size"]
    sx, sy = Inches(w) / prs.slide_width, Inches(h) / prs.slide_height
    prs.slide_width, prs.slide_height = Inches(w), Inches(h)
    m = prs.slide_masters[0]
    _rescale(m, sx, sy)
    for lay in m.slide_layouts:
        _rescale(lay, sx, sy)
    _set_theme(prs, spec["colors"], spec["fonts"], name)
    tb = spec["title_box"]
    for holder in [m] + [lay for lay in m.slide_layouts if lay.name != "Title Slide"]:
        t = _title_ph(holder)
        if t is not None:
            t.left, t.top, t.width, t.height = (Inches(v) for v in tb)
    # the master's title style: left aligned, bottom anchored, sized; white in a band
    tstyle = m._element.find(".//p:txStyles/p:titleStyle/a:lvl1pPr", NS)
    tstyle.set("algn", "l")
    rpr = tstyle.find("a:defRPr", NS)
    rpr.set("sz", str(int(spec.get("title_pt", 28) * 100)))
    rpr.set("b", "1")
    if spec.get("title_white"):
        for ch in list(rpr):
            if ch.tag == f"{{{A}}}solidFill":
                rpr.remove(ch)
        fill = etree.Element(f"{{{A}}}solidFill")
        etree.SubElement(fill, f"{{{A}}}schemeClr", val="bg1")
        rpr.insert(0, fill)
    t = _title_ph(m)
    body = m._element.find(".//p:cSld/p:spTree", NS)
    del body
    if t is not None:
        bp = t._element.find(".//a:bodyPr", NS)
        bp.set("anchor", "b")
    # artwork on the master
    om = _OnMaster(prs, m)
    if spec.get("band"):
        band = om.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, Inches(spec["band"]))
        band.name = "Brand band"
        band.fill.solid()
        band.fill.fore_color.rgb = RGBColor.from_string(spec["colors"]["dk2"])
        band.line.fill.background()
        om.keep(band, back=True)
    if spec.get("stripe"):
        st = om.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Inches(spec["stripe"]), prs.slide_height)
        st.name = "Brand stripe"
        st.fill.solid()
        st.fill.fore_color.rgb = RGBColor.from_string(spec["colors"]["accent1"])
        st.line.fill.background()
        om.keep(st, back=True)
    if spec.get("rule_y"):
        ln = om.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(tb[0]), Inches(spec["rule_y"]), Inches(tb[2]), Emu(12700))
        ln.name = "Title rule"
        ln.fill.solid()
        ln.fill.fore_color.rgb = RGBColor.from_string(spec["colors"]["accent1"])
        ln.line.fill.background()
        om.keep(ln)
    if spec.get("mark"):
        tx = om.shapes.add_textbox(Inches(w - 2.2), Inches(0.12), Inches(1.8), Inches(0.3))
        tx.name = "Word mark"
        p = tx.text_frame.paragraphs[0]
        p.text = spec["mark"]
        p.runs[0].font.size, p.runs[0].font.bold = Pt(11), True
        p.runs[0].font.color.rgb = RGBColor.from_string(spec["colors"]["accent1"])
        from pptx.enum.text import PP_ALIGN
        p.alignment = PP_ALIGN.RIGHT
        om.keep(tx)
    if spec.get("footer"):
        tx = om.shapes.add_textbox(Inches(spec.get("stripe", 0) + 0.45), Inches(h - 0.42), Inches(5), Inches(0.28))
        tx.name = "Footer text"
        p = tx.text_frame.paragraphs[0]
        p.text = spec["footer"]
        p.runs[0].font.size = Pt(9)
        p.runs[0].font.color.rgb = RGBColor.from_string(spec["colors"]["accent6"])
        om.keep(tx)
    if spec.get("logo"):
        om.picture(_logo_png(), Inches(w - 1.65), Inches(h - 0.55), Inches(1.2), Inches(0.4), "Logo")
    om.done()
    # one sample slide, as a user's deck would have
    lay = next(lay for lay in m.slide_layouts if lay.name == "Title Only")
    s = prs.slides.add_slide(lay)
    s.shapes.title.text = f"{name.replace('_', ' ').title()} sample page"
    tb2 = s.shapes.add_textbox(Inches(tb[0]), Inches(2.0), Inches(6), Inches(1))
    tb2.text_frame.text = "Body text in the house font"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{name}.pptx"
    prs.save(out)
    return out


def build_all(out_dir: str) -> list[Path]:
    """Every master in SPECS, written into out_dir."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    return [build(name, spec, out) for name, spec in SPECS.items()]


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    out = Path(a[0]) if a else Path(__file__).with_name("matrix")
    for name, spec in SPECS.items():
        print(build(name, spec, out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
