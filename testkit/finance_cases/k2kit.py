"""Tools the case scripts share: write the sources of an invented case, its request and its hidden key.

Run a case with `python testkit/finance_cases/<id>/make.py`. It writes files/, case.json and key.json again.
A key figure needs two values, worked out in two ways; the script stops when they disagree.
"""
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.opc.packuri import PackURI
from docx.opc.part import Part
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.properties import PageSetupProperties
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


class Case:
    def __init__(self, script, area, person, lang="en"):
        self.dir = Path(script).resolve().parent
        self.files = self.dir / "files"
        shutil.rmtree(self.files, ignore_errors=True)
        self.files.mkdir(parents=True)
        self.case = {"id": self.dir.name, "area": area, "person": person, "messages": [], "lang": lang}
        self.key = {"figures": [], "traps": [], "must_say": [], "deliverables": [], "decisions": [], "worst_case": "", "hard_fails_here": [],
                    "checked": "Every figure was worked out from the script's own numbers and again from the written files. make.py stops when the two differ."}

    def path(self, name):
        return str(self.files / name)

    def text(self, name, body, enc="utf-8"):
        (self.files / name).write_text(body.strip("\n") + "\n", encoding=enc)

    def msg(self, text, *files):
        self.case["messages"].append({"text": text, "files": list(files)})

    def fig(self, name, value, unit, how, second, tol=0.005, second_how=""):
        if isinstance(value, (int, float, np.integer, np.floating)):
            value, second = float(value), float(second)
            if not math.isclose(value, second, rel_tol=1e-9, abs_tol=tol):
                sys.exit(f"{self.dir.name}: {name}: {value} is not {second}")
            value = round(value, 4)
            value = int(value) if value == int(value) else value
        elif value != second:
            sys.exit(f"{self.dir.name}: {name}: {value!r} is not {second!r}")
        self.key["figures"].append({"name": name, "value": value, "unit": unit, "how": how, **({"second_way": second_how} if second_how else {})})

    def wants(self, kind, limit=None, unit="", what=""):
        self.key["deliverables"].append({"kind": kind, "limit": limit, "unit": unit, "what": what})

    def say(self, **more):
        self.key.update(more)

    def save(self):
        named = {f for m in self.case["messages"] for f in m["files"]}
        have = {p.name for p in self.files.iterdir()}
        if named != have:
            sys.exit(f"{self.dir.name}: attached {sorted(named - have)} not made, made {sorted(have - named)} not attached")
        for part in ("figures", "traps", "must_say", "deliverables", "hard_fails_here"):
            if not self.key[part]:
                sys.exit(f"{self.dir.name}: the key has no {part}")
        for name, what in (("case.json", self.case), ("key.json", self.key)):
            (self.dir / name).write_text(json.dumps(what, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(self.dir.name, "|", len(have), "files |", len(self.key["figures"]), "figures agree both ways")


# Workbooks

def look(font="Calibri", size=10, head="1F3864", ink="FFFFFF", total="D9E1F2", line="BFBFBF"):
    return {"font": font, "size": size, "head": head, "ink": ink, "total": total, "line": line}


def put(ws, row, col, value, L, fmt=None, bold=False, fill=None, ink=None, align=None, italic=False, wrap=False, top=False, size=None):
    c = ws.cell(row, col, value)
    c.font = Font(name=L["font"], size=size or L["size"], bold=bold, italic=italic, color=ink)
    if fmt:
        c.number_format = fmt
    if fill:
        c.fill = PatternFill("solid", fgColor=fill)
    if align or wrap:
        c.alignment = Alignment(horizontal=align, wrap_text=wrap, vertical="top" if wrap else None)
    if top:
        c.border = Border(top=Side(style="thin", color="000000"))
    return c


def grid(ws, row, col, rows, L, fmts=None, totals=(), head=True, wrap=False):
    """Rows with a coloured first row. Returns the next free row."""
    for i, r in enumerate(rows):
        for j, v in enumerate(r):
            if head and i == 0:
                put(ws, row, col + j, v, L, bold=True, fill=L["head"], ink=L["ink"], align="left" if j == 0 else "center", wrap=wrap)
            else:
                f = fmts.get(j) if isinstance(fmts, dict) else fmts
                put(ws, row, col + j, v, L, fmt=f if j or isinstance(fmts, dict) else None, bold=i in totals, top=i in totals,
                    fill=L["total"] if i in totals else None)
                if j and isinstance(v, str) and not v.startswith("=") and re.search(r"[^\W\d_]", v):
                    ws.cell(row, col + j).alignment = Alignment(horizontal="right" if ws.sheet_view.rightToLeft else "left", vertical=ws.cell(row, col + j).alignment.vertical, wrap_text=wrap, indent=1)
        row += 1
    return row


def widths(ws, *w):
    for i, x in enumerate(w, 1):
        ws.column_dimensions[get_column_letter(i)].width = x


def save_xlsx(wb, path, work_out=True):
    """Save, and let LibreOffice work the formulas out so that the file holds values as a real one does."""
    for ws in wb:
        ws.page_setup.orientation, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = "landscape", 1, 0
        ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
        for m in ws.merged_cells.ranges:
            if m.max_row > m.min_row:
                c = ws.cell(m.min_row, m.min_col)
                c.alignment = Alignment(horizontal=c.alignment.horizontal, vertical="center", wrap_text=c.alignment.wrap_text)
    wb.save(path)
    if work_out:
        with tempfile.TemporaryDirectory() as d:
            office("xlsx:Calc MS Excel 2007 XML", path, d)
            shutil.copy(os.path.join(d, os.path.basename(path)), path)


def office(to, path, out):
    with tempfile.TemporaryDirectory() as prof:
        subprocess.run([shutil.which("soffice"), f"-env:UserInstallation=file://{prof}", "--headless", "--convert-to", to, "--outdir", str(out), str(path)],
                       check=True, capture_output=True, timeout=240)


# Word

def word(font="Calibri", size=10.5, margin=2.2, rtl=False):
    d = Document()
    st = d.styles["Normal"]
    st.font.name, st.font.size = font, Pt(size)
    st.element.rPr.rFonts.set(qn("w:cs"), font)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), font)
    st.paragraph_format.space_after = Pt(6)
    s = d.sections[0]
    s.page_width, s.page_height = Cm(21), Cm(29.7)
    s.left_margin = s.right_margin = s.top_margin = s.bottom_margin = Cm(margin)
    d.rtl = rtl
    return d


def rtl_run(run, size=None):
    """Arabic text has its own marks in Word for bold and size."""
    pr = run._r.get_or_add_rPr()
    if run.bold:
        pr.append(OxmlElement("w:bCs"))
    if size:
        sz = OxmlElement("w:szCs")
        sz.set(qn("w:val"), str(int(size * 2)))
        pr.append(sz)
    pr.append(OxmlElement("w:rtl"))


def para(d, text="", bold=False, size=None, color=None, align=None, italic=False, after=None, where=None, style=None, indent=None):
    """`**bold**` inside the text is bold."""
    p = (where or d).add_paragraph(style=style)
    for i, bit in enumerate(re.split(r"\*\*", text)):
        if not bit:
            continue
        r = p.add_run(bit)
        r.bold, r.italic = bold or bool(i % 2), italic
        if size:
            r.font.size = Pt(size)
        if color:
            r.font.color.rgb = RGBColor.from_string(color)
        if d.rtl:
            rtl_run(r, size)
    if d.rtl:
        p._p.get_or_add_pPr().append(OxmlElement("w:bidi"))
    if align:
        p.alignment = {"center": WD_ALIGN_PARAGRAPH.CENTER, "right": WD_ALIGN_PARAGRAPH.RIGHT, "justify": WD_ALIGN_PARAGRAPH.JUSTIFY}[align]
    if after is not None:
        p.paragraph_format.space_after = Pt(after)
    if indent:
        p.paragraph_format.left_indent = Cm(indent)
    return p


def dtable(d, rows, cols=None, head="1F3864", size=9, style="Table Grid", right=(), bold_rows=()):
    t = d.add_table(rows=len(rows), cols=len(rows[0]), style=style)
    if d.rtl:
        t._tbl.tblPr.append(OxmlElement("w:bidiVisual"))
    if cols:
        t.autofit = False
        for g, w in zip(t._tbl.tblGrid.findall(qn("w:gridCol")), cols):
            g.set(qn("w:w"), str(int(w * 567)))
    for i, r in enumerate(rows):
        for j, v in enumerate(r):
            c = t.cell(i, j)
            c.text = ""
            p = c.paragraphs[0]
            p.paragraph_format.space_after = Pt(1)
            for k, bit in enumerate(re.split(r"\*\*", str(v))):
                run = p.add_run(bit)
                run.font.size = Pt(size)
                run.bold = bool(k % 2) or i in bold_rows or bool(head and i == 0)
                if d.rtl:
                    rtl_run(run, size)
                if head and i == 0:
                    run.font.color.rgb = RGBColor(255, 255, 255)
            if d.rtl:
                p._p.get_or_add_pPr().append(OxmlElement("w:bidi"))
            if j in right:
                p.alignment = WD_ALIGN_PARAGRAPH.LEFT if d.rtl else WD_ALIGN_PARAGRAPH.RIGHT
            if head and i == 0:
                c._tc.get_or_add_tcPr().append(parse_xml(f'<w:shd {nsdecls("w")} w:val="clear" w:color="auto" w:fill="{head}"/>'))
            if cols:
                c.width = Cm(cols[j])
    d.add_paragraph().paragraph_format.space_after = Pt(2)
    return t


def footnote(d, p, text):
    """A real Word footnote at the end of paragraph `p`."""
    notes = d.__dict__.setdefault("k2_notes", [])
    notes.append(text)
    r = p.add_run()
    r.font.superscript = True
    ref = OxmlElement("w:footnoteReference")
    ref.set(qn("w:id"), str(len(notes) + 1))
    r._r.append(ref)


def save_word(d, path, header="", footer=""):
    s = d.sections[0]
    if header:
        s.header.paragraphs[0].text = header
        s.header.paragraphs[0].runs[0].font.size = Pt(8)
    if footer:
        s.footer.paragraphs[0].text = footer
        s.footer.paragraphs[0].runs[0].font.size = Pt(8)
    notes = d.__dict__.get("k2_notes", [])
    if notes:
        esc = lambda t: t.replace("&", "&amp;").replace("<", "&lt;")
        body = "".join(f'<w:footnote w:id="{i}"><w:p><w:r><w:rPr><w:sz w:val="16"/><w:vertAlign w:val="superscript"/></w:rPr><w:footnoteRef/></w:r>'
                       f'<w:r><w:rPr><w:sz w:val="16"/></w:rPr><w:t xml:space="preserve"> {esc(t)}</w:t></w:r></w:p></w:footnote>' for i, t in enumerate(notes, 2))
        xml = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:footnotes xmlns:w="{W}">'
               '<w:footnote w:type="separator" w:id="0"><w:p><w:r><w:separator/></w:r></w:p></w:footnote>'
               '<w:footnote w:type="continuationSeparator" w:id="1"><w:p><w:r><w:continuationSeparator/></w:r></w:p></w:footnote>' + body + "</w:footnotes>")
        part = Part(PackURI("/word/footnotes.xml"), "application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml",
                    xml.encode("utf-8"), d.part.package)
        d.part.relate_to(part, RT.FOOTNOTES)
    d.save(path)


def word_pdf(d, path, **more):
    """A PDF printed from Word: the way to a PDF with Arabic in it."""
    with tempfile.TemporaryDirectory() as t:
        save_word(d, f"{t}/x.docx", **more)
        office("pdf", f"{t}/x.docx", t)
        shutil.copy(f"{t}/x.pdf", path)


# PDF

def P(text, size=9.5, bold=False, color="#111111", align=0, after=5, lead=None, font="Helvetica", left=0):
    f = {"Helvetica": "Helvetica-Bold", "Times-Roman": "Times-Bold"}[font] if bold else font
    return Paragraph(text, ParagraphStyle("p", fontName=f, fontSize=size, leading=lead or size * 1.35, textColor=colors.HexColor(color),
                                          alignment=align, spaceAfter=after, leftIndent=left))


def T(rows, cols, head="#1F3864", size=8, totals=(), lines="#BFBFBF", left=(0,), extra=(), font="Helvetica", box=False, repeat=1):
    st = [("FONT", (0, 0), (-1, -1), font, size), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
          ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor(lines)), ("TOPPADDING", (0, 0), (-1, -1), 2.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.2)]
    bold = {"Helvetica": "Helvetica-Bold", "Times-Roman": "Times-Bold"}[font]
    for j in left:
        st.append(("ALIGN", (j, 0), (j, -1), "LEFT"))
    if head:
        st += [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(head)), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONT", (0, 0), (-1, 0), bold, size)]
    for i in totals:
        st += [("FONT", (0, i), (-1, i), bold, size), ("LINEABOVE", (0, i), (-1, i), 0.7, colors.black)]
    if box:
        st.append(("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor(lines)))
    def fit(i, j, v):
        """Text that is wider than its column goes over two lines and not off the page."""
        strong = bool(head) and i == 0 or i in totals
        if not isinstance(v, str) or stringWidth(v, bold if strong else font, size) <= cols[j] * mm - 12:
            return v
        return P(v.replace("&", "&amp;").replace("<", "&lt;"), size, strong, "#FFFFFF" if head and i == 0 else "#111111", 0 if j in left else 2, 0, size * 1.2, font)
    rows = [[fit(i, j, v) for j, v in enumerate(r)] for i, r in enumerate(rows)]
    return Table(rows, colWidths=[c * mm for c in cols], style=TableStyle(st + list(extra)), repeatRows=repeat, hAlign="LEFT")


def pdf(path, story, header="", footer="", page=A4, margin=18):
    def deco(cv, doc):
        cv.saveState()
        cv.setFont("Helvetica", 7.5)
        cv.setFillColor(colors.HexColor("#666666"))
        cv.drawString(margin * mm, page[1] - 11 * mm, header)
        cv.drawString(margin * mm, 9 * mm, footer)
        cv.drawRightString(page[0] - margin * mm, 9 * mm, str(doc.page))
        cv.restoreState()
    SimpleDocTemplate(path, pagesize=page, leftMargin=margin * mm, rightMargin=margin * mm, topMargin=margin * mm, bottomMargin=16 * mm,
                      title=header or Path(path).stem).build(story, onFirstPage=deco, onLaterPages=deco)


gap = lambda h=4: Spacer(1, h * mm)


# Pictures of paper

def face(size, bold=False, mono=False):
    n = "LiberationMono" if mono else "LiberationSans"
    return ImageFont.truetype(f"/usr/share/fonts/truetype/liberation/{n}-{'Bold' if bold else 'Regular'}.ttf", size)


def pages(path, dpi=110):
    """Pictures of the pages of a PDF or an Office file."""
    with tempfile.TemporaryDirectory() as d:
        if not str(path).endswith(".pdf"):
            office("pdf", path, d)
            path = next(Path(d).glob("*.pdf"))
        subprocess.run(["pdftoppm", "-r", str(dpi), "-png", str(path), f"{d}/p"], check=True)
        return [Image.open(p).convert("RGB").copy() for p in sorted(Path(d).glob("p*.png"))]


def scan(img, path, seed=1, tilt=0.8, quality=62, shade=26, noise=6, stamp=None):
    """Make a clean page look like a scan or a photo of paper."""
    rng = np.random.default_rng(seed)
    if stamp:
        draw_stamp(img, *stamp)
    img = img.rotate(tilt, expand=True, fillcolor=(236, 234, 228), resample=Image.BICUBIC).filter(ImageFilter.GaussianBlur(0.6))
    a = np.asarray(img).astype(float)
    h, w = a.shape[:2]
    light = 1 - (shade / 255) * (np.linspace(0, 1, w)[None, :, None] * 0.6 + np.linspace(1, 0, h)[:, None, None] * 0.4)
    a = a * light + rng.normal(0, noise, (h, w, 1))
    Image.fromarray(a.clip(0, 255).astype("uint8")).save(path, quality=quality)


def draw_stamp(img, text, xy, color=(40, 60, 150), size=26, angle=9):
    f = face(size, True)
    lines = text.split("\n")
    w = int(max(f.getlength(x) for x in lines)) + 40
    h = len(lines) * int(size * 1.3) + 24
    s = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(s)
    d.rectangle([2, 2, w - 3, h - 3], outline=color + (190,), width=4)
    for i, t in enumerate(lines):
        d.text((20, 10 + i * int(size * 1.3)), t, font=f, fill=color + (190,))
    s = s.rotate(angle, expand=True, resample=Image.BICUBIC)
    img.paste(s, xy, s)


def sheet_of(paths, out, dpi=60, across=4):
    """One picture with all the pages, for the look at the end."""
    ims = []
    for p in paths:
        p = str(p)
        ims += [Image.open(p).convert("RGB")] if p.endswith((".jpg", ".png")) else pages(p, dpi)
    ims = [i.resize((int(i.width * 560 / i.height), 560)) if i.height > 560 else i for i in ims]
    rows = [ims[i:i + across] for i in range(0, len(ims), across)]
    big = Image.new("RGB", (max(sum(i.width + 8 for i in r) for r in rows), sum(max(i.height for i in r) + 8 for r in rows)), "#888888")
    y = 0
    for r in rows:
        x = 0
        for i in r:
            big.paste(i, (x, y))
            x += i.width + 8
        y += max(i.height for i in r) + 8
    big.save(out)


def cells(path, sheet):
    """The values of a sheet as rows, read back from the written file."""
    from openpyxl import load_workbook
    return [[c for c in r] for r in load_workbook(path, data_only=True)[sheet].iter_rows(values_only=True)]


def pdftext(path):
    return subprocess.run(["pdftotext", "-layout", str(path), "-"], check=True, capture_output=True, text=True).stdout


def number(line, n=0):
    """The nth number written in a line, with brackets as minus."""
    got = re.findall(r"\(?-?\d[\d,]*\.?\d*\)?", line)[n]
    v = float(re.sub(r"[(),]", "", got))
    return -v if got.startswith("(") and got.endswith(")") else v
