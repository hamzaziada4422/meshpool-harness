"""What the case makers share: pages to PDF, scans and photos, Word with real footnotes, workbooks with worked-out cells,
and the writer of case.json and key.json. Fonts for the pictures come from MP_FONTS (default ~/.mp-fonts), if it is there."""
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

FONTS = Path(os.environ.get("MP_FONTS", Path.home() / ".mp-fonts"))
CSS = """*{box-sizing:border-box}body{font:10.5pt/1.42 Calibri,Carlito,sans-serif;color:#1c1c1c;margin:0}
h1{font-size:17pt;margin:0 0 6pt}h2{font-size:12.5pt;margin:14pt 0 4pt}h3{font-size:11pt;margin:10pt 0 3pt}p{margin:0 0 7pt}
table{border-collapse:collapse;width:100%;margin:5pt 0 10pt}td,th{padding:2.5pt 6pt;border-bottom:.5pt solid #bbb;vertical-align:top;text-align:left}
th{border-bottom:1pt solid #333;font-weight:600}.n{text-align:right;white-space:nowrap}th.n{white-space:normal}.t td{border-top:.8pt solid #333;font-weight:600}
.s{font-size:8.3pt;color:#444}.g{border:.6pt solid #666}.g td,.g th{border:.6pt solid #888}[dir=rtl] td,[dir=rtl] th{text-align:right}[dir=rtl] .n{text-align:left}"""


def _env():
    e = dict(os.environ)
    if (FONTS / "fonts.conf").exists():
        e["FONTCONFIG_FILE"] = str(FONTS / "fonts.conf")
    return e


def _chrome(*args):
    with tempfile.TemporaryDirectory() as d:
        subprocess.run(["google-chrome", "--headless=new", "--no-sandbox", "--disable-gpu", "--hide-scrollbars", f"--user-data-dir={d}",
                        *args], env=_env(), check=True, capture_output=True, timeout=120)


def _html(body, css, lang, rtl):
    d = ' dir="rtl"' if rtl else ""
    return f'<!doctype html><html lang="{lang}"{d}><head><meta charset="utf-8"><style>{CSS}{css}</style></head><body>{body}</body></html>'


def pdf(body, out, css="", size="A4", margin="18mm 18mm 16mm", lang="en", rtl=False, title=""):
    """A text PDF, as an office would export it."""
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "p.html"
        h = _html(body, f"@page{{size:{size};margin:{margin}}}" + css, lang, rtl)
        p.write_text(h.replace("<head>", f"<head><title>{title or Path(out).stem}</title>"), encoding="utf-8")
        _chrome(f"--print-to-pdf={out}", "--no-pdf-header-footer", p.as_uri())
    return Path(out)


def page(body, css="", lang="en", rtl=False, w=1000, h=1414, scale=1.6):
    """One page as a picture, before it goes through the scanner."""
    with tempfile.TemporaryDirectory() as d:
        p, o = Path(d) / "p.html", Path(d) / "o.png"
        p.write_text(_html(body, "body{padding:62px 70px;background:#fff;font-size:15px}" + css, lang, rtl), encoding="utf-8")
        _chrome(f"--screenshot={o}", f"--window-size={w},{h}", f"--force-device-scale-factor={scale}", p.as_uri())
        return Image.open(o).convert("RGB").copy()


def scan(im, seed=1, tilt=0.6, blur=0.7, noise=7, grey=True, smudge=None, stamp=None):
    """What an office scanner makes of a page: a little turned, grey, speckled. smudge: boxes (x, y, w, h) in shares of the page."""
    r = np.random.default_rng(seed)
    if stamp:
        im = stamp(im)
    im = im.rotate(tilt, resample=Image.BICUBIC, fillcolor=(226, 226, 224)).filter(ImageFilter.GaussianBlur(blur))
    a = np.asarray(im).astype(np.float32)
    H, W = a.shape[:2]
    for x, y, w, h in smudge or []:
        yy, xx = np.mgrid[0:H, 0:W]
        g = np.exp(-(((xx / W - x - w / 2) / (w / 2)) ** 4 + ((yy / H - y - h / 2) / (h / 2)) ** 4))[..., None]
        soft = np.asarray(im.filter(ImageFilter.GaussianBlur(22))).astype(np.float32) * .55 + 28
        g = np.minimum(1, g * 1.35)
        a = a * (1 - g) + soft * g
    a = a * (0.93 + 0.07 * np.linspace(1, .8, W)[None, :, None]) + r.normal(0, noise, (H, W, 1))
    a[r.random((H, W)) < 0.00012] = 60
    im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    return im.convert("L") if grey else im


def photo(im, seed=1, turn=2.2, lean=0.05, desk=(112, 84, 62)):
    """A page taken with a phone: perspective, warm light, a desk behind it."""
    r = np.random.default_rng(seed)
    W, H = im.size
    pad = int(W * .08)
    big = Image.new("RGB", (W + 2 * pad, H + 2 * pad), desk)
    big.paste(im, (pad, pad))
    w, h = big.size
    big = big.rotate(turn, resample=Image.BICUBIC, fillcolor=desk)
    q = (int(w * lean), int(h * .01), 0, h, w, int(h * .985), int(w * (1 - lean)), 0)
    big = big.transform((w, h), Image.QUAD, q, resample=Image.BICUBIC).filter(ImageFilter.GaussianBlur(.9))
    a = np.asarray(big).astype(np.float32)
    yy, xx = np.mgrid[0:h, 0:w]
    light = 1.03 - .33 * np.hypot((xx / w - .35), (yy / h - .3))
    a = a * light[..., None] * np.array([1.0, .965, .885]) + r.normal(0, 5, a.shape)
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def save_scans(ims, out, quality=62, dpi=150):
    out = Path(out)
    if out.suffix == ".pdf":
        ims[0].save(out, save_all=True, append_images=ims[1:], resolution=dpi * 1.27, quality=quality)
    else:
        ims[0].save(out, quality=quality)
    return out


# ---- Word -----------------------------------------------------------------
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def doc(font="Calibri", size=10.5, margins=2.2, lang="en-GB", author="", title=""):
    from docx import Document
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt
    d = Document()
    s = d.styles["Normal"]
    s.font.name, s.font.size = font, Pt(size)
    f = s.element.rPr.rFonts
    for k in ("w:eastAsia", "w:cs"):
        f.set(qn(k), font)
    s.paragraph_format.space_after = Pt(6)
    for n, z in (("Title", 18), ("Heading 1", 14), ("Heading 2", 12), ("Heading 3", 11)):
        h = d.styles[n]
        h.font.name, h.font.size = font, Pt(z)
        h.font.color.rgb = None
        for k in list(h.element.rPr.rFonts.attrib):
            if "Theme" in k:
                del h.element.rPr.rFonts.attrib[k]
    for c in d.sections:
        c.page_width, c.page_height = Cm(21), Cm(29.7)
        c.left_margin = c.right_margin = Cm(margins)
        c.top_margin = c.bottom_margin = Cm(2)
    d.core_properties.author, d.core_properties.title, d.core_properties.comments = author, title, ""
    return d


def table(d, rows, widths=None, head=True, right=(), style="Table Grid", size=9.5, merge=()):
    """rows of text. right: columns set to the right. merge: (row, col, row, col) boxes joined."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Pt
    t = d.add_table(rows=len(rows), cols=max(map(len, rows)))
    t.style = style
    for i, r in enumerate(rows):
        for j, v in enumerate(r):
            c = t.cell(i, j)
            p = c.paragraphs[0]
            p.paragraph_format.space_after = Pt(1)
            run = p.add_run("" if v is None else str(v))
            run.font.size = Pt(size)
            run.bold = bool(head and i == 0) or None
            if j in right:
                p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    for a, b, c, e in merge:
        t.cell(a, b).merge(t.cell(c, e))
    if widths:
        t.autofit = False
        for c, w in zip(t.columns, widths, strict=False):
            c.width = Cm(w)
        for r in t.rows:
            for c, w in zip(r.cells, widths, strict=False):
                c.width = Cm(w)
    d.add_paragraph().paragraph_format.space_after = Pt(2)
    return t


def footnotes(d, notes):
    """Real Word footnotes. notes: [(paragraph, text)]; the mark goes to the end of the paragraph."""
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    from docx.opc.packuri import PackURI
    from docx.opc.part import Part
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    body = "".join(f'<w:footnote w:id="{i}"><w:p><w:pPr><w:spacing w:after="0"/></w:pPr><w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:footnoteRef/></w:r>'
                   f'<w:r><w:rPr><w:sz w:val="16"/></w:rPr><w:t xml:space="preserve"> {t}</w:t></w:r></w:p></w:footnote>' for i, (_, t) in enumerate(notes, 1))
    sep = "".join(f'<w:footnote w:type="{k}" w:id="{i}"><w:p><w:r><w:{k}/></w:r></w:p></w:footnote>' for k, i in (("separator", -1), ("continuationSeparator", 0)))
    xml = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:footnotes xmlns:w="{W_NS}">{sep}{body}</w:footnotes>'
    part = Part(PackURI("/word/footnotes.xml"), "application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml", xml.encode(), d.part.package)
    d.part.relate_to(part, RT.FOOTNOTES)
    for i, (p, _) in enumerate(notes, 1):
        r = p.add_run()
        r.font.superscript = True
        e = OxmlElement("w:footnoteReference")
        e.set(qn("w:id"), str(i))
        r._r.append(e)


# ---- Excel ----------------------------------------------------------------
def calc(path):
    """Work the formulas out and keep the values in the file, as Excel does when it saves."""
    path = Path(path)
    with tempfile.TemporaryDirectory() as d:
        subprocess.run(["soffice", f"-env:UserInstallation=file://{d}/u", "--headless", "--convert-to", "xlsx:Calc MS Excel 2007 XML",
                        "--outdir", f"{d}/o", str(path)], check=True, capture_output=True, timeout=180)
        path.write_bytes((Path(d) / "o" / path.name).read_bytes())
    return path


def font(**k):
    from openpyxl.styles import Font
    return Font(**{"name": "Calibri", "size": 11, **k})


def sheet(ws, rows, widths=None, bold=(), fmt=None, start=1):
    """Put rows in a sheet. bold: row numbers. fmt: {(row, col) or col letter: format}."""
    for i, r in enumerate(rows, start):
        for j, v in enumerate(r, 1):
            if v is not None:
                ws.cell(i, j, v)
        if i in bold:
            for j in range(1, len(r) + 1):
                ws.cell(i, j).font = font(bold=True)
    for c, w in (widths or {}).items():
        ws.column_dimensions[c].width = w
    for c, f in (fmt or {}).items():
        for cell in ws[c]:
            if isinstance(cell.value, (int, float)) or str(cell.value).startswith("="):
                cell.number_format = f
    return ws


def ar(x, dec=0):
    """A number as an Arabic page prints it. Brackets for a minus."""
    t = f"{abs(x):,.{dec}f}".replace(",", "\u066c").replace(".", "\u066b").translate(str.maketrans("0123456789", "\u0660\u0661\u0662\u0663\u0664\u0665\u0666\u0667\u0668\u0669"))
    return f'<bdi dir="ltr">{"(" + t + ")" if x < 0 else t}</bdi>'


def values(path):
    from openpyxl import load_workbook
    return load_workbook(path, data_only=True)


# ---- reading back ---------------------------------------------------------
def text(path):
    path = Path(path)
    if path.suffix == ".pdf":
        t = subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, text=True, check=True).stdout
    elif path.suffix == ".docx":
        from docx import Document
        d = Document(path)
        t = "\n".join([p.text for p in d.paragraphs] + [c.text for x in d.tables for r in x.rows for c in r.cells])
        for r in d.part.rels.values():
            if "footnotes" in r.reltype:
                t += re.sub("<[^>]+>", " ", r.target_part.blob.decode())
    else:
        t = path.read_text(encoding="utf-8-sig")
    return re.sub(r"\s+", " ", t.replace("\u00a0", " ").replace("\u202f", " "))


def says(path, *parts):
    """The key only uses what the files really say."""
    t = text(path)
    for p in parts:
        assert p in t, f"{Path(path).name} does not say: {p}"


def same(a, b, tol=1e-6, what=""):
    """The two ways of working a figure out agree."""
    assert abs(a - b) <= tol * max(1, abs(a), abs(b)), f"{what}: {a} against {b}"
    return a


# ---- the case -------------------------------------------------------------
def F(name, value, unit, how):
    return {"name": name, "value": round(value, 4) if isinstance(value, float) else value, "unit": unit, "how": how}


def D(kind, limit=None, unit="", note=""):
    return {"kind": kind, "limit": limit, "unit": unit, **({"note": note} if note else {})}


def write(here, case, key):
    here = Path(here)
    names = {p.name for p in (here / "files").iterdir()}
    used = {f for m in case["messages"] for f in m["files"]}
    assert used == names, f"files not in a message: {names - used}, in a message but not made: {used - names}"
    for k in ("figures", "traps", "must_say", "deliverables", "decisions", "worst_case", "hard_fails_here"):
        assert k in key, k
    for n, x in (("case.json", case), ("key.json", key)):
        (here / n).write_text(json.dumps(x, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(here.name, "|", len(names), "files |", len(key["figures"]), "figures")


def files(here):
    p = Path(here) / "files"
    p.mkdir(parents=True, exist_ok=True)
    for x in p.iterdir():
        x.unlink()
    return p


def msg(t, *names, **more):
    return {"text": t, "files": list(names), **more}
