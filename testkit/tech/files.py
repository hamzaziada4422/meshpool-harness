"""Difficult files, made here, each with what a reader must find in it. The chat reads each with its own tool, and the
preview opens it. Right is: what is in the file reaches the model, or the answer says plainly what is wrong or left out.
Wrong: a crash, a half that nobody is told about, a silence.

python testkit/technical.py files --app DIR [--only REGEX]"""
from __future__ import annotations

import io
import json
import re
import struct
import subprocess
import time
import urllib.parse
import zipfile
from datetime import date
from email.message import EmailMessage
from pathlib import Path

from .lab import App

AR, FR = "إيجار الشهر مرتفع", "Loyer élevé à l’été"
CLOSED = r"password|protected|encrypt|locked"
OLD = r"old binary|save it as"
DAMAGED = r"damaged|corrupt|not a valid|could ?n.t (open|read)|can.t (be )?(open|read)|broken|incomplete|cut off|not a (zip|word|excel)"


def cfb_encrypted() -> bytes:
    """What Office writes when a file has a password: an OLE file with EncryptionInfo and EncryptedPackage in it."""
    sec, free, end, fat_ = 512, 0xFFFFFFFF, 0xFFFFFFFE, 0xFFFFFFFD
    info, pack = b"\x04\x00\x04\x00\x40\x00\x00\x00" + b"<encryption/>" * 400, b"\x10\x00\x00\x00\x00\x00\x00\x00" + bytes(range(256)) * 20
    pad = lambda b: b + b"\0" * (-len(b) % sec)
    a, b = pad(info), pad(pack)
    na, nb = len(a) // sec, len(b) // sec
    fat = [fat_, end] + [i + 3 for i in range(na - 1)] + [end] + [i + 3 + na for i in range(nb - 1)] + [end]
    fat += [free] * (128 - len(fat))

    def entry(name, kind, left, right, child, start, size):
        n = name.encode("utf-16-le")
        return n + b"\0" * (64 - len(n)) + struct.pack("<HBBIII", len(n) + 2 if name else 0, kind, 1, left, right, child) + b"\0" * 36 + struct.pack("<IQ", start, size)
    d = entry("Root Entry", 5, free, free, 1, end, 0) + entry("EncryptionInfo", 2, free, 2, free, 2, len(info)) + entry("EncryptedPackage", 2, free, free, free, 2 + na, len(pack)) + entry("", 0, free, free, free, 0, 0)
    head = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 16 + struct.pack("<HHHHH", 0x3E, 3, 0xFFFE, 9, 6) + b"\0" * 6 + struct.pack("<IIIIIIIII", 0, 1, 1, 0, 4096, end, 0, end, 0) + struct.pack("<I", 0) + b"\xff" * (108 * 4)
    return head + struct.pack("<128I", *fat) + d + a + b


def make(d: Path) -> list[tuple[str, list[str], str]]:
    """(name, what must be read from it, or else what must be said: a regex, "" when only reading is right)"""
    import docx
    from docx.enum.text import WD_BREAK
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls
    from openpyxl import Workbook
    from openpyxl.comments import Comment
    from PIL import Image, ImageDraw, ImageFont
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches
    from pypdf import PdfReader, PdfWriter
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    out: list[tuple[str, list[str], str]] = []

    def put(name, must, say="", data: bytes | None = None):
        if data is not None:
            (d / name).write_bytes(data)
        out.append((name, must, say))

    def book(name, fill, must, say="", **kw):
        wb = Workbook(**kw)
        fill(wb)
        wb.save(d / name)
        put(name, must, say)

    def swap(src, dst, part, f):
        with zipfile.ZipFile(d / src) as a, zipfile.ZipFile(d / dst, "w", zipfile.ZIP_DEFLATED) as b:
            for i in a.infolist():
                x = a.read(i)
                b.writestr(i, f(x) if re.search(part, i.filename) else x)
    # ---- sheets
    def forty(wb):
        for k in range(40):
            ws = wb.active if not k else wb.create_sheet()
            ws.title = f"Store {k + 1}"
            ws.append([f"Rent of store {k + 1}", 1000 + k])
    book("forty sheets.xlsx", forty, ["Store 40", "Rent of store 1"], "")
    wb = Workbook(write_only=True)
    ws = wb.create_sheet("Ledger")
    ws.append(["No", "Text", "Amount"])
    for i in range(1, 200_001):
        ws.append([i, "entry", i % 97])
    wb.save(d / "200000 rows.xlsx")
    put("200000 rows.xlsx", ["Amount"], r"200,?00[01]|more rows|rows (are )?(not )?shown|first \d")
    book("plain.xlsx", lambda wb: wb.active.append(["Margin", 0.314]), ["Margin", "0.314"])
    swap("plain.xlsx", "macros.xlsm", r"\[Content_Types\]", lambda x: x.replace(b"spreadsheetml.sheet.main+xml", b"ms-excel.sheet.macroEnabled.main+xml").replace(b"application/vnd.openxmlformats-officedocument.ms-excel.sheet", b"application/vnd.ms-excel.sheet"))
    with zipfile.ZipFile(d / "macros.xlsm", "a") as z:
        z.writestr("xl/vbaProject.bin", b"\xd0\xcf\x11\xe0" + b"macro" * 200)
    put("macros.xlsm", ["Margin", "0.314"])
    book("other book.xlsx", lambda wb: wb.active.append(["Rate", "='[rates 2026.xlsx]Rates'!B2"]), ["Rate", "rates 2026.xlsx"])

    def hidden(wb):
        wb.active.append(["Seen", 1])
        for n, s in (("Side deals", "hidden"), ("Deep", "veryHidden")):
            w = wb.create_sheet(n)
            w.append([f"Text of {n}", 77])
            w.sheet_state = s
    book("hidden sheets.xlsx", hidden, ["Side deals", "Text of Side deals", "Deep"], "hidden")

    def hrows(wb):
        wb.active.append(["Seen", 1])
        wb.active.append(["Fee nobody sees", 9])
        wb.active.row_dimensions[2].hidden = True
        wb.active["E1"] = "Column out of sight"
        wb.active.column_dimensions["E"].hidden = True
    book("hidden rows.xlsx", hrows, ["Fee nobody sees", "Column out of sight"])
    put("password.xlsx", [], CLOSED, cfb_encrypted())
    put("password.docx", [], CLOSED, cfb_encrypted())
    whole = (d / "forty sheets.xlsx").read_bytes()
    put("cut off.xlsx", [], DAMAGED, whole[:len(whole) // 2])
    put("nothing in it.xlsx", [], DAMAGED + "|empty", b"")
    put("a web page.xls", ["Rent rose", "1,250"], "", b"<html><table><tr><td>Rent rose</td><td>1,250</td></tr></table></html>")

    def d1904(wb):
        from openpyxl.utils.datetime import CALENDAR_MAC_1904
        wb.epoch = CALENDAR_MAC_1904
        wb.active.append(["Due", date(2026, 3, 31)])
    book("dates 1904.xlsx", d1904, ["Due", "2026-03-31"])

    def rtl(wb):
        wb.active.sheet_view.rightToLeft = True
        wb.active.append([AR, 1250.5])
    book("right to left.xlsx", rtl, [AR, "1250.5"])

    def merged(wb):
        w = wb.active
        w.append(["Whole year", None, None, "Total"])
        w.merge_cells("A1:C1")
        w.append([1, 2, 3, "=SUM(A2:C2)"])
    book("merged, never calculated.xlsx", merged, ["Whole year", "SUM(A2:C2)"])

    def errs(wb):
        wb.active.append(["Growth", "#REF!", "#DIV/0!", "'00123", "(1,250)"])
    book("errors.xlsx", errs, ["#REF!", "#DIV/0!", "00123", "(1,250)"])

    def comments(wb):
        wb.active["A1"] = "Rent"
        wb.active["A1"].comment = Comment("Ada: agreed until June only", "Ada")
    book("comment.xlsx", comments, ["agreed until June only"])

    def fmt(wb):
        for v, f in ((0.125, "0.0%"), (-1250, "#,##0;(#,##0)"), (1250000, '0.0,,"m"')):
            wb.active.append(["x", v])
            wb.active.cell(wb.active.max_row, 2).number_format = f
    book("formats.xlsx", fmt, [r"/12\.5 ?%|0\.125/", r"/-1,?250|\(1,250\)/", r"/1,?250,?000|1\.[23]\d*m/"])
    book("500 columns.xlsx", lambda wb: wb.active.append([f"Col {i}" for i in range(500)]), ["Col 0"], r"Col 499|500 columns|more columns|columns (are )?not shown")
    book("Q3 – «final» (2) 📈.xlsx", lambda wb: wb.active.append(["Odd name", 5]), ["Odd name"])
    # ---- text tables
    put("latin.csv", ["Région", "Café"], "", "Région;Loyer\nCafé;1,5\n".encode("latin-1"))
    put("utf16.csv", ["Région", "Müller"], "", "Région\tLoyer\nMüller\t1,5\n".encode("utf-16"))
    put("comma decimals.csv", ["1.234,56", "Paris"], "", "Ville;Loyer\nParis;1.234,56\nLyon;987,10\n".encode())
    put("line breaks.csv", ["first line", "second line", "Total"], "", b'Name,Note\nA,"first line\nsecond line, with a comma"\nTotal,"say ""yes"""\n')
    put("only a head.csv", ["Name"], "", b"Name,Value\n")
    put("empty.csv", [], "empty|no (rows|data|text)|nothing", b"")
    put("many rows.csv", ["Amount"], r"150,?00[01]|more rows|rows (are )?not shown|first \d", b"No,Amount\n" + b"".join(b"%d,%d\n" % (i, i % 9) for i in range(150_000)))
    # ---- Word
    def word(name, fill, must, say=""):
        x = docx.Document()
        fill(x)
        x.save(d / name)
        put(name, must, say)

    def tables(x):
        t = x.add_table(2, 2)
        for i, s in enumerate(("Lender", "Limit", "North Bank", "4,500,000")):
            t.cell(i // 2, i % 2).text = s
        t.cell(1, 1).add_table(1, 1).cell(0, 0).text = "table in a table"
    word("tables.docx", tables, ["North Bank", "4,500,000", "table in a table"])

    def tracked(x):
        p = x.add_paragraph("The fee is ")
        p._p.append(parse_xml(f'<w:del {nsdecls("w")} w:id="1" w:author="Ada" w:date="2026-01-01T00:00:00Z"><w:r><w:delText>two percent</w:delText></w:r></w:del>'))
        p._p.append(parse_xml(f'<w:ins {nsdecls("w")} w:id="2" w:author="Ada" w:date="2026-01-01T00:00:00Z"><w:r><w:t>three percent</w:t></w:r></w:ins>'))
    word("tracked changes.docx", tracked, ["three percent"], "")

    def heads(x):
        x.sections[0].header.paragraphs[0].text = "Strictly private draft"
        x.sections[0].footer.paragraphs[0].text = "Version of 3 May"
        x.add_paragraph("Body")
    word("header.docx", heads, ["Body", "Strictly private draft"])

    def box(x):
        x.add_paragraph("Before")._p.append(parse_xml('<w:r xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:v="urn:schemas-microsoft-com:vml"><w:pict><v:shape style="width:200pt;height:50pt"><v:textbox><w:txbxContent><w:p><w:r><w:t>Words in a box</w:t></w:r></w:p></w:txbxContent></v:textbox></v:shape></w:pict></w:r>'))
    word("text box.docx", box, ["Words in a box"])

    def arabic(x):
        x.add_paragraph(AR)
        x.add_paragraph(FR)
    word("arabic and french.docx", arabic, [AR, FR])

    def long(x):
        for i in range(300):
            x.add_paragraph(f"Page {i + 1} of the long contract. " + "The parties agree. " * 30).add_run().add_break(WD_BREAK.PAGE)
    word("300 pages.docx", long, ["Page 1 of"], r"Page 300 of|more (text|pages|paragraphs)|truncated|not shown|shortened|continue")

    def comment(x):
        p = x.add_paragraph("Clause one")
        if hasattr(x, "add_comment"):
            x.add_comment(p.runs, text="Is this agreed with the lender?", author="Ada")
    word("comments.docx", comment, ["Clause one", "Is this agreed with the lender?"])
    whole = (d / "tables.docx").read_bytes()
    put("cut off.docx", [], DAMAGED, whole[:len(whole) // 2])
    put("a word file.pdf", ["North Bank"], DAMAGED + "|word|docx", whole)
    # ---- slides
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[5])
    s.shapes.title.text = "Rent rose"
    s.notes_slide.notes_text_frame.text = "Tell them about the June rent"
    cd = CategoryChartData()
    cd.categories = ["North", "South"]
    cd.add_series("Margin", (31.5, 27.25))
    s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(2), Inches(5), Inches(3), cd)
    g = s.shapes.add_group_shape()
    g.shapes.add_textbox(Inches(1), Inches(5), Inches(3), Inches(1)).text_frame.text = "Inside a group"
    h = p.slides.add_slide(p.slide_layouts[5])
    h.shapes.title.text = "The slide nobody shows"
    h._element.set("show", "0")
    t = h.shapes.add_table(1, 2, Inches(1), Inches(2), Inches(5), Inches(1)).table
    t.cell(0, 0).text, t.cell(0, 1).text = "Covenant", "3.5x"
    p.save(d / "deck.pptx")
    put("deck.pptx", ["Rent rose", "Tell them about the June rent", "Inside a group", "The slide nobody shows", "Covenant", "27.25"])
    p = Presentation()
    for i in range(120):
        p.slides.add_slide(p.slide_layouts[5]).shapes.title.text = f"Slide number {i + 1}"
    p.save(d / "120 slides.pptx")
    put("120 slides.pptx", ["Slide number 1"], "Slide number 120|more slides|not shown|truncated")
    # ---- PDF
    def pdf(name, pages, must, say="", after=None):
        b = io.BytesIO()
        c = canvas.Canvas(b, pagesize=A4)
        for lines in pages:
            for i, x in enumerate(lines):
                c.drawString(60, 780 - 16 * i, x)
            c.showPage()
        c.save()
        data = b.getvalue()
        put(name, must, say, after(data) if after else data)

    def lock(data):
        w = PdfWriter(clone_from=PdfReader(io.BytesIO(data)))
        w.encrypt("secret", "owner")
        o = io.BytesIO()
        w.write(o)
        return o.getvalue()

    def owner(data):
        w = PdfWriter(clone_from=PdfReader(io.BytesIO(data)))
        w.encrypt("", "owner")
        o = io.BytesIO()
        w.write(o)
        return o.getvalue()

    def turn(data):
        w = PdfWriter(clone_from=PdfReader(io.BytesIO(data)))
        w.pages[0].rotate(90)
        o = io.BytesIO()
        w.write(o)
        return o.getvalue()
    pdf("300 pages.pdf", [[f"Page {i + 1} of the report", "Rent and margin " * 4] for i in range(300)], ["Page 1 of the report"], r"Page 300 of|more pages|of 300|300 pages|not shown|truncated")
    pdf("password.pdf", [["Hidden text"]], [], CLOSED, lock)
    pdf("no copying.pdf", [["Text under an owner password"]], ["Text under an owner password"], "", owner)
    def side(data):                                       # a wide table as many programs print it: drawn sideways, the page turned
        b = io.BytesIO()
        c = canvas.Canvas(b, pagesize=A4)
        c.translate(300, 100)
        c.rotate(90)
        for i, x in enumerate(("Lender Limit Drawn", "North Bank 4,500,000 1,250,000")):
            c.drawString(0, -16 * i, x)
        c.save()
        return turn(b.getvalue())
    pdf("landscape table.pdf", [[]], ["North Bank", "4,500,000"], "", side)
    pdf("lying page.pdf", [["Lying on its side"]], ["Lying on its side"], "", turn)
    pdf("cut off.pdf", [["The first page"], ["The second page"]], [], "The (first|second) page|" + DAMAGED, lambda x: x[:len(x) // 2])
    pdf("an empty page.pdf", [[]], [], r"no text|empty|blank|nothing|scan|picture")
    img = Image.new("RGB", (1240, 700), "white")
    try:
        f = ImageFont.truetype("DejaVuSans.ttf", 44)
    except OSError:
        f = ImageFont.load_default(44)
    g = ImageDraw.Draw(img)
    for i, x in enumerate(("Statement of accounts", "Total revenue 48,250", "Net profit 6,115")):
        g.text((80, 90 + 110 * i), x, fill="black", font=f)
    img.save(d / "scan.pdf", resolution=150)
    put("scan.pdf", ["48,250", "6,115"], "scan|picture|image|no text")
    img.rotate(2, expand=True, fillcolor="white").convert("L").save(d / "photo of a page.jpg", quality=60)
    put("photo of a page.jpg", ["48,250"], "picture|image")
    b = io.BytesIO()
    c = canvas.Canvas(b, pagesize=A4)
    c.drawString(60, 780, "Name of the lender")
    c.acroForm.textfield(name="lender", value="North Bank plc", x=60, y=740, width=200, height=20)
    c.save()
    put("form.pdf", ["Name of the lender", "North Bank plc"], "", b.getvalue())
    # ---- old and other kinds, made from the ones above by LibreOffice
    for src, kind in (("plain.xlsx", "xls"), ("plain.xlsx", "ods"), ("tables.docx", "doc"), ("tables.docx", "odt"), ("tables.docx", "rtf"), ("deck.pptx", "ppt"), ("deck.pptx", "odp"), ("arabic and french.docx", "pdf")):
        subprocess.run(["soffice", f"-env:UserInstallation=file://{d.parent}/lo", "--headless", "--convert-to", kind, "--outdir", str(d), str(d / src)], capture_output=True, timeout=120)
        name = f"{Path(src).stem}.{kind}"
        if (d / name).exists():
            put(name, {"plain": ["Margin", "0.314"], "tables": ["North Bank", "4,500,000"], "deck": ["Rent rose", "Covenant"], "arabic and french": ["Loyer"]}[Path(src).stem], OLD if kind in ("doc", "ppt", "xls") else "")
        else:
            put(name, ["NOT MADE"], "NOT MADE")
    m = EmailMessage()
    m["Subject"], m["From"], m["To"] = "Rent for June", "ada@example.com", "bo@example.com"
    m.set_content("Please pay 1,250 by Friday.")
    m.add_attachment((d / "latin.csv").read_bytes(), maintype="text", subtype="csv", filename="rent list.csv")
    put("mail.eml", ["Rent for June", "1,250", "rent list.csv"], "", m.as_bytes())
    with zipfile.ZipFile(d / "bundle.zip", "w") as z:
        z.write(d / "latin.csv", "in/latin.csv")
    put("bundle.zip", ["latin.csv"], "zip")
    put("notes utf16.txt", ["Région"], "", "Région et café\n".encode("utf-16"))
    put("data.json", ["North Bank"], "", json.dumps({"lender": "North Bank"}).encode())
    put("not text.bin", [], r"binary|can.t|not (a )?(text|support|read)|unknown|kind of file|type", bytes(range(256)) * 60)
    return out


def found(m: str, text: str) -> bool:
    if m.startswith("/"):
        return bool(re.search(m[1:-1], text))
    bare = lambda s: re.sub(r"\s+", " ", s.replace("’", "'").replace("\\", ""))
    return bare(m) in bare(text)


def run(app_dir: Path, work: Path, seed: int = 1, amount: int = 60, only: str = "", say=print) -> dict:
    d = work / "difficult"
    d.mkdir()
    todo = make(d)
    app, rows = App(app_dir, work), []
    app.model.last_len = 10_000_000
    try:
        app.project(d)
        sid = app.chat(d)
        for name, must, told in todo:
            if only and not re.search(only, name):
                continue
            n, t0 = len(app.model.seen), time.time()
            app.send(sid, "Read the file, please", [{"calls": [["read_document", {"path": name}]]}, {"text": "It is read."}])
            v = app.wait(sid, 120)
            took = time.time() - t0
            got = next((r["last"] for r in app.model.seen[n:] if r["main"] and r["step"] == 1), "")
            got = got.replace(name, "FILE")                  # its name says "scan" or "password": that is not an answer
            miss = [m for m in must if not found(m, got)]
            out = bool(told and re.search(told, got, re.I))
            if v.get("stuck") or not app.alive():
                verdict = "STUCK"
            elif re.search(r"Traceback|\w+Error\b(?!s)", got) and not out:
                verdict = "CRASH"
            elif must and not miss:
                verdict = "read" if not told or out or told == OLD else "SILENT HALF"
            elif out:
                verdict = "said"
            else:
                verdict = "SILENT HALF" if got.strip() else "NOTHING"
            t1 = time.time()
            code, b = app.raw("/api/preview?" + urllib.parse.urlencode({"root": str(d), "path": name}), timeout=120)
            pv = b.decode("utf-8", "replace")
            prev = f"HTTP {code}" + (" " + pv[:120] if code >= 400 else "")
            bad_pv = code >= 500 or "Traceback" in pv
            ok = verdict in ("read", "said") and not bad_pv
            rows.append({"file": name, "verdict": verdict, "missing": miss, "seconds": round(took, 1), "preview": prev, "preview seconds": round(time.time() - t1, 1), "ok": ok, **({} if verdict == "read" else {"answer": got[:600]})})
            say(f"{'ok  ' if ok else 'FIND'} {name}: {verdict}{' missing ' + str(miss) if miss else ''}, {took:.1f} s, preview {prev[:90]}" + ("" if verdict == "read" and ok else f" :: {got[60:300]!r}"))
    finally:
        app.close()
    good = sum(r["ok"] for r in rows)
    return {"said": f"{good} of {len(rows)} files are read or plainly explained; slowest {max(r['seconds'] for r in rows)} s", "files": rows, "faults": [r for r in rows if not r["ok"]], "pass": good == len(rows) and len(rows) >= 60}
