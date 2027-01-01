"""The files people really bring, made by code (Appendix C of the brief, and a deck in PDF): invented companies only,
and nothing committed but this script.

    make(folder) -> {name: path} for all of them; make(folder, "locked", "deck") for some: the 120,000 rows take seconds.
    right(folder) -> files with nothing wrong with them, that must be read without a warning."""
from __future__ import annotations

import functools
import io
import shutil
import tempfile
import zipfile
from pathlib import Path

W, H = 960, 540                                     # a 13.33 x 7.5 inch slide, in points
NAVY, TEAL, GREY = "#12355B", "#2A9D8F", "#5F6B76"
PASSWORD = "falcon-2026"
SLIDES = [("Revenue grew 18% to EGP 412m in 2025", "chart"), ("Three branches bring 61% of sales", "chart"),
          ("Gross margin held at 42%", "table"), ("Cash covers 14 months of costs", "chart"),
          ("Costs by branch, EGP m", "table"), ("Plan for 2026", "chart")]


# ---------------------------------------------------------------- Appendix C
def never_calculated(p: Path) -> None:
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    for r in (["Item", "2025"], ["Rent", 120], ["Salaries", 340], ["Total", "=B2+B3"]):
        ws.append(r)
    wb.save(p)


def management_accounts(p: Path) -> None:
    """Title rows, a merged two-line header, the unit in the title, numbers as text, a hidden row and a hidden sheet."""
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "P&L"
    for r in (["Nile Foods S.A.E."], ["Management accounts, EGP 000s"], [], ["Item", "2025", None, "2024", None],
              [None, "Actual", "Budget", "Actual", "Budget"], ["Sales", "1,200", "1 350", 1100, 1150],
              ["Returns", "(50)", -40, -45, -40], ["Old adjustment", 999, 0, 0, 0], ["Other income", "1.450,00", 1400, 1300, 1300],
              ["Total", "=SUM(B6:B9)", "=SUM(C6:C9)", "=SUM(D6:D9)", "=SUM(E6:E9)"]):
        ws.append(r)
    ws.merge_cells("B4:C4")
    ws.merge_cells("D4:E4")
    ws.row_dimensions[8].hidden = True
    old = wb.create_sheet("Old 2023")
    old.append(["Sales", 777])
    old.sheet_state = "hidden"
    wb.save(p)


def semicolons(p: Path) -> None:
    p.write_bytes("الفرع;المبيعات;النسبة\nالقاهرة;1250,50;12,5\nالإسكندرية;980,25;9,8\nالجيزة;1100,00;11,0\n".encode("cp1256"))


def web_page_xls(p: Path) -> None:
    p.write_text("<html><body><table><tr><th>Branch</th><th>Sales</th></tr><tr><td>Cairo</td><td>1250</td></tr>"
                 "<tr><td>Giza</td><td>1100</td></tr></table></body></html>", encoding="utf-8")


def locked(p: Path) -> None:
    from pypdf import PdfReader, PdfWriter
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(_contract_bytes(3))))
    w.encrypt(PASSWORD)
    w.write(str(p))


def cut_deck(p: Path) -> None:
    from pptx import Presentation
    prs, b = Presentation(), io.BytesIO()
    for t, _ in SLIDES:
        prs.slides.add_slide(prs.slide_layouts[5]).shapes.title.text = t
    prs.save(b)
    p.write_bytes(b.getvalue()[:len(b.getvalue()) // 2])


def empty_word(p: Path) -> None:
    import docx
    docx.Document().save(str(p))


def pdf_named_docx(p: Path) -> None:
    p.write_bytes(_contract_bytes(2))


def scan(p: Path) -> None:
    """A balance sheet as a picture on a page, and no text."""
    from PIL import Image, ImageDraw
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    im = Image.new("RGB", (1240, 1754), "#FBFAF7")
    d = ImageDraw.Draw(im)
    d.text((120, 120), "Nile Foods S.A.E.  Balance sheet, 31 December 2025, EGP 000s", fill="black", font=_font(30))
    for i, (a, b) in enumerate([("Cash", "2,410"), ("Receivables", "5,320"), ("Inventory", "3,870"), ("Total assets", "11,600"),
                                ("Loans", "4,100"), ("Payables", "2,900"), ("Equity", "4,600")]):
        d.text((140, 260 + 90 * i), a, fill="black", font=_font(34))
        d.text((900, 260 + 90 * i), b, fill="black", font=_font(34))
    c = canvas.Canvas(str(p), pagesize=(595, 842))
    c.drawImage(ImageReader(im), 0, 0, 595, 842)
    c.save()


def turned(p: Path, degrees: int = 90, text: str = "") -> None:
    """Every page put on its side by the scanner's or printer's own mark (/Rotate); the text itself is sound."""
    from pypdf import PdfReader, PdfWriter
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(_contract_bytes(3, text=text or MEMO))))
    for page in w.pages:
        page.rotate(degrees)
    w.write(str(p))


def big_ledger(p: Path, rows: int = 120_000) -> None:
    import openpyxl
    wb = openpyxl.Workbook(write_only=True)
    ws = wb.create_sheet("Ledger")
    ws.append(["Date", "Account", "Branch", "Debit", "Credit"])
    for i in range(rows):
        ws.append([f"2025-{i % 12 + 1:02d}-{i % 28 + 1:02d}", 4000 + i % 40, ("Cairo", "Giza", "Tanta")[i % 3], i % 977, 0])
    wb.save(p)


# ---------------------------------------------------------------- slides and reports as PDF
def _font(px: int):
    from PIL import ImageFont
    return ImageFont.truetype("DejaVuSans.ttf", px)


def deck(p, n: int = 6, size=(W, H)) -> None:
    """Slides exported to PDF: charts and tables drawn as lines and bars, a few words on each page, no pictures."""
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(p if hasattr(p, "write") else str(p), pagesize=size)
    w, h = size
    for k in range(n):
        title, what = SLIDES[k % len(SLIDES)]
        c.setFillColor(NAVY)
        c.setFont("Helvetica-Bold", 24)
        c.drawString(40, h - 60, title)
        (_chart if what == "chart" else _table)(c, w, h, k)
        c.setFillColor(GREY)
        c.setFont("Helvetica", 9)
        c.drawString(40, 20, "Nile Foods S.A.E.")
        c.drawRightString(w - 40, 20, str(k + 1))
        c.showPage()
    c.save()


def _chart(c, w, h, k):
    base = 80
    c.setStrokeColor("#D0D5DA")
    for i in range(5):
        c.line(60, base + i * 70, w - 60, base + i * 70)
    for i in range(6):
        v = 90 + (i * 37 + k * 23) % 190
        c.setFillColor(TEAL if i == 5 else NAVY)
        c.rect(90 + i * (w - 180) / 6, base, 70, v, stroke=0, fill=1)
        c.setFillColor(GREY)
        c.setFont("Helvetica", 11)
        c.drawCentredString(125 + i * (w - 180) / 6, base + v + 6, str(v))
        c.drawCentredString(125 + i * (w - 180) / 6, base - 16, str(2020 + i))


def _table(c, w, h, k):
    c.setFont("Helvetica", 12)
    for r in range(7):
        y = h - 120 - r * 44
        c.setStrokeColor("#D0D5DA")
        c.line(40, y - 14, w - 40, y - 14)
        c.setFillColor(NAVY if r == 0 else "#222222")
        for i in range(5):
            c.drawString(50 + i * (w - 100) / 5, y, ("Branch" if i == 0 else str(2020 + i)) if r == 0 else
                         ("Cairo Giza Tanta Luxor Aswan Total".split()[r - 1] if i == 0 else str(10 * r + 7 * i + k)))


CLAUSE = ("The Supplier delivers the goods to the warehouse named in Schedule 1 within ten working days of each order. The Buyer checks "
          "them on arrival and tells the Supplier of any fault within five working days. Goods not refused in that time are accepted. ")


MEMO = ("We move from Farringdon to Aldgate on Friday 19 March 2027. Please pack your desk by Thursday afternoon. Crates arrive on Monday, "
        "and the mover, Reed & Sons, collects them on Thursday. Questions? Call Sara, on 4410. ")


def _contract_bytes(n: int = 5, size=(595, 842), text: str = CLAUSE) -> bytes:
    b = io.BytesIO()
    contract(b, n, size, text)
    return b.getvalue()


def contract(p, n: int = 5, size=(595, 842), text: str = CLAUSE) -> None:
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(p if hasattr(p, "write") else str(p), pagesize=size)
    w, h = size
    for k in range(n):
        c.setFont("Times-Bold", 14)
        c.drawString(60, h - 70, "Supply agreement" if k == 0 else f"Clause {k + 1}")
        c.setFont("Times-Roman", 11)
        words, line, y = (text * 6).split(), "", h - 100
        for x in words:
            if c.stringWidth(f"{line} {x}", "Times-Roman", 11) > w - 120:
                c.drawString(60, y, line)
                line, y = x, y - 16
                if y < 70:
                    break
            else:
                line = f"{line} {x}".strip()
        c.setFont("Times-Roman", 9)
        c.drawCentredString(w / 2, 40, f"Page {k + 1} of {n}")
        c.showPage()
    c.save()


def ruled_report(p: Path, n: int = 3) -> None:
    """A long text report whose tables have hundreds of rules: text pages, not figures."""
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(p), pagesize=(595, 842))
    for k in range(n):
        c.setFont("Times-Roman", 8)
        for r in range(60):
            y = 790 - r * 12
            for i in range(8):
                c.rect(40 + i * 64, y - 3, 64, 12)
                c.drawString(42 + i * 64, y, f"cell {k + 1} {r} {i}")
        c.showPage()
    c.save()


def searchable_scan(p: Path) -> None:
    """A scanned page with the words laid under the picture, as a good scanner saves it."""
    from PIL import Image
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(p), pagesize=(595, 842))
    for _ in range(2):
        t = c.beginText(60, 780)
        t.setFont("Times-Roman", 11)
        t.setTextRenderMode(3)
        for i in range(0, 1200, 90):
            t.textLine((CLAUSE * 6)[i:i + 90])
        c.drawText(t)
        c.drawImage(ImageReader(Image.new("RGB", (1240, 1754), "#FBFAF7")), 0, 0, 595, 842)
        c.showPage()
    c.save()


# ---------------------------------------------------------------- workbooks with hidden parts
def hidden_parts(p: Path) -> None:
    """Row 4 hidden by hand, row 5 by a filter, column C hidden; the total takes in both rows."""
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Costs"
    for r in (["Item", "2025", "Note"], ["Rent", 100, "a"], ["Power", 200, "b"], ["Old provision", 999, "c"], ["Old lease", 555, "d"],
              ["Total", "=SUM(B2:B5)", "e"]):
        ws.append(r)
    ws.auto_filter.ref = "A1:C5"
    for n in (4, 5):
        ws.row_dimensions[n].hidden = True
    ws.column_dimensions["C"].hidden = True
    wb.save(p)


def helper_column(p: Path) -> None:
    """A hidden helper column that no total uses: worth a mark, not a warning."""
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    for r in (["Item", "2025", "key"], ["Rent", 100, 7], ["Power", 200, 8], ["Total", "=SUM(B2:B3)", None]):
        ws.append(r)
    ws.column_dimensions["C"].hidden = True
    wb.save(p)


def plain_book(p: Path) -> None:
    import openpyxl
    wb = openpyxl.Workbook()
    for r in (["Item", "2025"], ["Rent", 100], ["Power", 200], ["Sum", 300]):
        wb.active.append(r)
    wb.save(p)


# ---------------------------------------------------------------- the lists
FILES = {
    "never_calculated": ("Budget 2025.xlsx", never_calculated), "accounts": ("Management accounts.xlsx", management_accounts),
    "semicolons": ("sales by branch.csv", semicolons), "web_page": ("export.xls", web_page_xls), "locked": ("locked.pdf", locked),
    "cut": ("Board pack.pptx", cut_deck), "empty_word": ("empty.docx", empty_word), "misnamed": ("Supply agreement.docx", pdf_named_docx),
    "scan": ("balance sheet scan.pdf", scan), "turned": ("turned.pdf", turned), "ledger": ("ledger.xlsx", big_ledger),
    "deck": ("Results deck.pdf", deck)}


def make(folder, *names: str) -> dict[str, Path]:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    out = {}
    for k in names or FILES:
        name, fn = FILES[k]
        out[k] = folder / name
        fn(out[k])
    return out


def right(folder) -> dict[str, Path]:
    """Files that are what they say, whole and readable, odd as some of them look."""
    import docx
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    f = {k: folder / n for k, n in (("contract", "contract.pdf"), ("landscape", "landscape contract.pdf"), ("one_page", "one page.pdf"),
                                    ("word", "memo.docx"), ("macro_word", "memo.docm"), ("odt", "memo.odt"), ("pk_csv", "parts.csv"),
                                    ("book", "budget.xlsx"), ("deck", "deck.pdf"), ("names", "report v1.2, final.pdf"))}
    contract(f["contract"])
    contract(f["landscape"], 4, (842, 595))
    contract(f["one_page"], 1)
    contract(f["names"], 2)
    d = docx.Document()
    d.add_paragraph("The office moves on Friday 19 March 2027.")
    d.save(str(f["word"]))
    with zipfile.ZipFile(f["word"]) as z, zipfile.ZipFile(f["macro_word"], "w", zipfile.ZIP_DEFLATED) as out:
        for n in z.namelist():
            out.writestr(n, z.read(n).replace(b"vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml",
                                                   b"vnd.ms-word.document.macroEnabled.main+xml"))
    with zipfile.ZipFile(f["odt"], "w") as z:
        z.writestr("mimetype", "application/vnd.oasis.opendocument.text")
        z.writestr("content.xml", '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
                   'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"><office:body><office:text><text:p>The office moves on '
                   "Friday.</text:p></office:text></office:body></office:document-content>")
    f["pk_csv"].write_text("PK,Name,Qty\n1,Bolt,40\n2,Nut,55\n", encoding="utf-8")
    plain_book(f["book"])
    deck(f["deck"])
    return f


# ---------------------------------------------------------------- more of what goes wrong (package B1)
def _bytes_of(make) -> bytes:
    b = io.BytesIO()
    make(b)
    return b.getvalue()


def word(b, text: str = "") -> None:
    import docx
    d = docx.Document()
    for _ in range(20):
        d.add_paragraph(text or MEMO)
    d.save(b)


def book(b) -> None:
    import openpyxl
    wb = openpyxl.Workbook()
    for i in range(200):
        wb.active.append([f"Item {i}", i * 7])
    wb.save(b)


def picture(b) -> None:
    from PIL import Image
    Image.new("RGB", (500, 300), "white").save(b, "PNG")


def ole(*streams: str, data: bytes = b"") -> bytes:
    """An old binary Office container with these parts, all empty but the first (data): enough to say what it is."""
    data = data and data.ljust(4096, b"\0")                       # shorter parts are kept in another way
    n_data = -(-len(data) // 512)
    import struct
    free, end, none = 0xFFFFFFFF, 0xFFFFFFFE, 0xFFFFFFFF
    head = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 16 + struct.pack("<HHHHH6xIIIIIIIII", 0x3E, 3, 0xFFFE, 9, 6, 0, 1, 1, 0, 4096, end, 0, end, 0)
    head += struct.pack("<I", 0) + struct.pack("<I", free) * 108
    n_dir = -(-(len(streams) + 1) // 4)
    chain = [0xFFFFFFFD, *range(2, 1 + n_dir), end, *range(2 + n_dir, 1 + n_dir + n_data), *([end] if data else [])]
    fat = struct.pack(f"<{len(chain)}I", *chain) + struct.pack("<I", free) * (128 - len(chain))

    def entry(name, kind, child=none, right=none, start=end, size=0):
        n = (name + "\0").encode("utf-16-le")
        return n.ljust(64, b"\0") + struct.pack("<HBBIII", len(n), kind, 1, none, right, child) + b"\0" * 36 + struct.pack("<III", start, size, 0)
    ents = [entry("Root Entry", 5, child=1)] + [entry(s, 2, right=i + 2 if i + 1 < len(streams) else none, start=1 + n_dir if data and not i else end,
                                                    size=len(data) if not i else 0) for i, s in enumerate(streams)]
    return head + fat + b"".join(ents) + b"\0" * 128 * (-len(ents) % 4) + data


def without(data: bytes, *names: str, **put: bytes) -> bytes:
    """A zip without some of its parts, or with others in their place (put: part name with __ for / and no ending .xml)."""
    b, swap = io.BytesIO(), {k.replace("__", "/") + ".xml": v for k, v in put.items()}
    with zipfile.ZipFile(io.BytesIO(data)) as z, zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as out:
        for n in z.namelist():
            if n not in names:
                out.writestr(n, swap.get(n, z.read(n)))
    return b.getvalue()


def locked_odt(p: Path) -> None:
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("mimetype", "application/vnd.oasis.opendocument.text")
        z.writestr("META-INF/manifest.xml", "<manifest><file-entry><encryption-data/></file-entry></manifest>")
        z.writestr("content.xml", bytes(range(256)) * 9)


def web_pdf_cut(p: Path) -> None:
    """The first part of a PDF made for the web: it opens, with its page count, and most pages are not there."""
    whole = _contract_bytes(3, text=MEMO)
    p.write_bytes(whole.replace(b"\n", b"\n1 0 obj\n<< /Linearized 1 /L %d /N 3 >>\nendobj\n" % len(whole), 1)[:-60])


# the first records of an Excel 97 workbook with a password: its start, then the one that holds the password's check
LOCKED_BOOK = (b"\x09\x08\x10\x00\x00\x06\x05\x00\xbb\x0d\xcc\x07\x00\x00\x00\x00\x06\x00\x00\x00" + b"\x2f\x00\x36\x00\x01\x00\x01\x00\x01\x00" + b"\x5a" * 48)


def _put(make):
    return lambda p: p.write_bytes(make() if callable(make) else make)


# name of the case: (file name, maker). Each gets one plain sentence with a next step
MORE_BROKEN = {
    "half odt": ("half.odt", _put(lambda: _bytes_of(word)[:9000])), "half docm": ("half.docm", _put(lambda: _bytes_of(word)[:9000])),
    "docx, broken inside": ("inside.docx", _put(lambda: without(_bytes_of(word), word__document=b"<w:document><w:body>"))),
    "half pdf for the web": ("statement.pdf", web_pdf_cut), "pdf, noise after its start": ("noise.pdf", _put(b"%PDF-1.7\n" + b"\x07\x9c\x00\x11" * 900)),
    "half zip": ("files.zip", _put(lambda: _bytes_of(word)[:9000])), "noise pptx": ("noise.pptx", _put(b"\x07\x9c\x00\x11" * 900)),
    "locked odt": ("locked.odt", locked_odt), "locked docx": ("locked.docx", _put(ole("EncryptionInfo", "EncryptedPackage"))),
    "locked xlsx named csv": ("figures.csv", _put(ole("EncryptionInfo", "EncryptedPackage"))),
    "locked old xls": ("old.xls", _put(ole("Workbook", data=LOCKED_BOOK))), "locked old xls named xlsx": ("new.xlsx", _put(ole("Workbook", data=LOCKED_BOOK))),
    "locked pdf named docx": ("contract.docx", locked), "half docx named pdf": ("letter.pdf", _put(lambda: _bytes_of(word)[:9000])),
    "old word named pdf": ("memo.pdf", _put(ole("WordDocument", "1Table"))), "rar named docx": ("pack.docx", _put(b"Rar!\x1a\x07\x01\0" + b"\x9c\0" * 900)),
    "empty pptx": ("empty.pptx", lambda p: __import__("pptx").Presentation().save(str(p))),
    "empty xlsx": ("empty.xlsx", lambda p: __import__("openpyxl").Workbook().save(p)),
    "blank pdf": ("blank.pdf", lambda p: _blank(p)), "empty txt": ("empty.txt", _put(b"")),
    "odt with only a picture": ("scan.odt", lambda p: _picture_odt(p))}


def _blank(p: Path) -> None:
    from pypdf import PdfWriter
    w = PdfWriter()
    for _ in range(3):
        w.add_blank_page(595, 842)
    w.write(str(p))


def _picture_odt(p: Path) -> None:
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("mimetype", "application/vnd.oasis.opendocument.text")
        z.writestr("content.xml", "<office:document-content xmlns:office='o' xmlns:draw='d'><draw:image/></office:document-content>")
        z.writestr("Pictures/1.png", _bytes_of(picture))


def _picture_word(p: Path) -> None:
    import docx
    d = docx.Document()
    d.add_picture(io.BytesIO(_bytes_of(picture)))
    d.save(str(p))


# what a wiki's "Export to Word" saves: a web page with its pictures in one file, as mail does it
WIKI_DOC = (b"Date: Mon, 1 Mar 2027 09:00:00 +0000\r\nSubject: Exported From Wiki\r\nMIME-Version: 1.0\r\nContent-Type: multipart/related;\r\n\tboundary=\"X1\"\r\n"
            b"\r\n--X1\r\nContent-Type: text/html; charset=UTF-8\r\nContent-Transfer-Encoding: quoted-printable\r\n\r\n<html xmlns:o=3D'urn:x'><body><h1>Pl=\r\nan"
            b"</h1><p>The office moves on Friday.</p></body></html>\r\n--X1--\r\n")
WORD_2003_XML = (b'<?xml version="1.0"?>\n<?mso-application progid="Word.Document"?>\n<w:wordDocument xmlns:w="http://schemas.microsoft.com/office/word/2003/wordml">'
                 b"<w:body><w:p><w:r><w:t>Plan</w:t></w:r></w:p></w:body></w:wordDocument>")


# (file name, maker, its real kind as it is said, words that must be read, if any)
MORE_MISNAMED = {
    "word named zip": ("letter.zip", _put(lambda: _bytes_of(word)), "Word", "pack your desk"),
    "word named doc": ("letter.doc", _put(lambda: _bytes_of(word)), "Word", "pack your desk"),
    "book named xls.pdf": ("items.pdf", _put(lambda: _bytes_of(book)), "Excel", "Item 3"),
    "book named txt": ("items.txt", _put(lambda: _bytes_of(book)), "Excel", "Item 3"),
    "slides named docx": ("board.docx", lambda p: deck_file(p), "PowerPoint", "Three branches"),
    "pdf named html": ("terms.html", _put(lambda: _contract_bytes(1)), "PDF", "delivers the goods"),
    "slides named log": ("board.log", lambda p: deck_file(p), "PowerPoint", "Three branches"),
    "pdf named xlsx": ("terms.xlsx", _put(lambda: _contract_bytes(1)), "PDF", "delivers the goods"),
    "pdf named csv": ("terms.csv", _put(lambda: _contract_bytes(1)), "PDF", "delivers the goods"),
    "pdf named jpg": ("terms.jpg", _put(lambda: _contract_bytes(1)), "PDF", "delivers the goods"),
    "picture named xlsx": ("table.xlsx", _put(lambda: _bytes_of(picture)), "picture", "500x300"),
    "picture named pdf": ("table.pdf", _put(lambda: _bytes_of(picture)), "picture", "500x300"),
    "sign-in page named pdf": ("invoice.pdf", _put(b"<!DOCTYPE html><html><body><p>Please sign in again</p></body></html>"), "web page", "sign in again"),
    "web page named csv": ("export.csv", _put(b"<html><table><tr><td>Cairo</td><td>1250</td></tr></table></html>"), "web page", "| Cairo | 1250 |"),
    "an error named docx": ("offer.docx", _put(b'{"error": "This link has expired"}'), "answer from a website", "link has expired"),
    "rtf named doc": ("notice.doc", _put(rb"{\rtf1\ansi The office moves on Friday.}"), "RTF", "moves on Friday"),
    "wiki page exported as doc": ("Plan.doc", _put(WIKI_DOC), "web page", "moves on Friday"),
    "zip named docx": ("bundle.docx", lambda p: _plain_zip(p), "zip archive", "notes.txt")}


def deck_file(p) -> None:
    from pptx import Presentation
    prs = Presentation()
    for t, _ in SLIDES:
        prs.slides.add_slide(prs.slide_layouts[5]).shapes.title.text = t
    prs.save(p if hasattr(p, "write") else str(p))


def _plain_zip(p: Path) -> None:
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("notes.txt", "The office moves on Friday.")


def more_right(folder) -> dict[str, Path]:
    """Odd files that are right all the same."""
    from pypdf import PdfReader, PdfWriter
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)

    def put(name: str, data) -> None:
        (folder / name).write_bytes(data.encode("utf-8") if isinstance(data, str) else data)
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(_contract_bytes(2))))
    w.encrypt("", "only for editing")                            # opens without a password, as most "secured" PDFs do
    w.write(str(folder / "secured.pdf"))
    put("line before.pdf", b"\n" + _contract_bytes(1))
    put("bytes after.pdf", _contract_bytes(1) + b"\0" * 3000)
    put("drawing.ai", _contract_bytes(1))
    put("pdf notes.txt", "%PDF-1.7 is how such a file starts.\nThe rest is up to you.\n")
    put("tags.csv", "<table>,<html>\n1,2\n")
    put("GIF89a.csv", "GIF89a Ltd,Qty\nBolt,40\n")
    put("readme.md", "# Plan\n<html> is a tag\n")
    put("page.html", "<html><body><h1>Plan</h1><p>Move on Friday</p></body></html>")
    put("source.txt", "<html><body><p>Kept as text</p></body></html>")
    put("letter.rtf", r"{\rtf1\ansi Dear Sara, the office moves.}")
    put("jpeg.png", _bytes_of(lambda b: __import__("PIL.Image").Image.new("RGB", (400, 300), "white").save(b, "JPEG")))
    deck_file(folder / "slides.pptx")
    slides = (folder / "slides.pptx").read_bytes()
    put("show.ppsx", without(slides, _=b""))
    put("macro.pptm", slides)
    put("macro.xlsm", _bytes_of(book))
    put("template.dotx", _bytes_of(word))
    _plain_zip(folder / "files.zip")
    with zipfile.ZipFile(folder / "with office inside.zip", "w") as z:
        z.writestr("letter.docx", _bytes_of(word))
        z.writestr("word/notes.txt", "a folder called word")
    with zipfile.ZipFile(folder / "book.epub", "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("a.xhtml", "<html><body><p>Chapter one</p></body></html>")
    deck(folder / "80 pages.pdf", 80)
    _picture_word(folder / "photo.docx")
    _form(folder / "form.pdf")
    _mostly_blank(folder / "backs.pdf")
    _photo_deck(folder / "photos.pdf")
    return {x.name: x for x in sorted(folder.iterdir())}


def _form(p: Path) -> None:
    """A form whose words are all in its fields: its pages are not empty."""
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(p), pagesize=(595, 842))
    c.acroForm.textfield(name="tenant", x=60, y=700, width=300, height=20, value="Nile Foods S.A.E.")
    c.showPage()
    c.save()


def _mostly_blank(p: Path) -> None:
    """45 sheets scanned back and front as text, with only page 3 written on: a look at some pages meets none of it."""
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(p), pagesize=(595, 842))
    for i in range(45):
        if i == 2:
            c.drawString(60, 700, "The office moves on Friday 19 March 2027.")
        c.showPage()
    c.save()


def _photo_deck(p: Path) -> None:
    """Slides with a photo page and a cover of two words between them: no scan."""
    from PIL import Image
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(p), pagesize=(W, H))
    for k in range(6):
        if k in (0, 3):
            c.drawImage(ImageReader(Image.new("RGB", (960, 540), "#88AACC")), 0, 0, W, H)
        else:
            c.setFont("Helvetica", 20)
            c.drawString(40, 400, SLIDES[k][0])
        c.showPage()
    c.save()


# ---------------------------------------------------------------- workbooks, tables, Word, zip and email (package B2)
def _save(p: Path, sheets: dict, look=None) -> None:
    """sheets: {name: rows}; look(wb) for what is not a value."""
    import openpyxl
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(list(r))
    if look:
        look(wb)
    wb.save(p)


def reviewed_word(p: Path) -> None:
    """A contract with a deletion, an insertion, a comment on two words and nothing accepted yet."""
    import docx
    from docx.oxml import parse_xml
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    who = 'w:author="Sara Adel" w:date="2026-01-05T10:00:00Z"'
    d = docx.Document()
    d.add_paragraph("Supply agreement between Nile Foods and Delta Packing.")
    a = d.add_paragraph("Payment is due within ")
    a._p.append(parse_xml(f'<w:del {ns} w:id="901" {who}><w:r><w:delText>30 days</w:delText></w:r></w:del>'))
    a._p.append(parse_xml(f'<w:ins {ns} w:id="902" {who}><w:r><w:t>45 days</w:t></w:r></w:ins>'))
    a.add_run(" of the invoice.")
    b = d.add_paragraph("The price is fixed for ")
    run = b.add_run("two years")
    b.add_run(".")
    d.add_comment(run, text="Finance wants one year.", author="Omar Fathy", initials="OF")
    d.save(str(p))


def calculated(p: Path, values: dict) -> None:
    """The results Excel saves beside its formulas: {(sheet number, cell): value}; openpyxl writes none."""
    import re
    parts = dict(_parts(p))
    for (n, cell), v in values.items():
        name = f"xl/worksheets/sheet{n}.xml"
        kind = b' t="str"' if isinstance(v, str) else b""
        parts[name], k = re.subn(rb'<c r="' + cell.encode() + rb'"([^>]*)>(<f\b.*?(?:</f>|/>))<v\s*(?:/>|></v>)', lambda m: b'<c r="' + cell.encode() + b'"' + m[1]
                                 + kind + b">" + m[2] + b"<v>" + str(v).encode() + b"</v>", parts[name], flags=re.S)
        assert k == 1, (cell, k)
    _put_parts(p, parts)


def _parts(p: Path) -> list:
    with zipfile.ZipFile(p) as z:
        return [(n, z.read(n)) for n in z.namelist()]


def _put_parts(p: Path, parts: dict) -> None:
    with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in parts.items():
            z.writestr(n, b)


def one_column_four_ways(p: Path) -> None:
    _save(p, {"Sales": [["Branch", "Sales"], ["Cairo", "1,200"], ["Giza", "1 200"], ["Tanta", "1.200,00"], ["Returns", "(50)"]]})


def three_line_headings(p: Path) -> None:
    def look(wb):
        for ref in ("B1:E1", "B2:C2", "D2:E2", "F1:G1", "F2:G2", "A1:A3"):
            wb["P&L"].merge_cells(ref)
    _save(p, {"P&L": [["Branch", "2025", None, None, None, "2024", None], [None, "H1", None, "H2", None, "H1", None],
                      [None, "Actual", "Budget", "Actual", "Budget", "Actual", "Budget"], ["Cairo", 1, 2, 3, 4, 5, 6], ["Giza", 7, 8, 9, 10, 11, 12]]}, look)


def merged_down(p: Path) -> None:
    def look(wb):
        wb["Shops"].merge_cells("A2:A4")
        wb["Shops"].merge_cells("A5:A6")
    _save(p, {"Shops": [["City", "Shop", "Sales"], ["Cairo", "Maadi", 10], [None, "Zamalek", 20], [None, "Nasr City", 30], ["Giza", "Dokki", 40],
                        [None, "Haram", 50]]}, look)


def filtered_ledger(p: Path) -> None:
    """A filter on "Cairo": B8 leaves the filtered rows out by itself, B9 does not."""
    from openpyxl.worksheet.filters import FilterColumn, Filters

    def look(wb):
        ws = wb["Ledger"]
        ws.auto_filter.ref = "A1:B6"
        ws.auto_filter.filterColumn.append(FilterColumn(colId=0, filters=Filters(filter=["Cairo"])))
        for r in (3, 5, 6):
            ws.row_dimensions[r].hidden = True
    _save(p, {"Ledger": [["Branch", "Sales"], ["Cairo", 100], ["Giza", 7], ["Cairo", 200], ["Tanta", 9], ["Tanta", 11], [],
                         ["Filtered", "=SUBTOTAL(9,B2:B6)"], ["All", "=SUM(B2:B6)"]]}, look)
    calculated(p, {(1, "B8"): 300, (1, "B9"): 327})


def linked(p: Path) -> None:
    """Prices from a workbook that did not come along; their last values are saved."""
    from openpyxl.packaging.relationship import Relationship
    from openpyxl.workbook.external_link.external import ExternalBook, ExternalLink

    def look(wb):
        link = ExternalLink(externalBook=ExternalBook())
        link.file_link = Relationship(type="externalLinkPath", Target="file:///C:/Users/mona/Old/prices%202024.xlsx", TargetMode="External")
        wb._external_links.append(link)
    _save(p, {"Orders": [["Item", "Price"], ["Bolt", "=[1]List!$B$2"], ["Nut", "='[1]List'!$B$3"], ["Both", "=B2+B3"]]}, look)
    calculated(p, {(1, "B2"): 4.5, (1, "B3"): 2, (1, "B4"): 6.5})


def macro_book(p: Path) -> None:
    plain_book(p)
    parts = dict(_parts(p))
    parts["xl/vbaProject.bin"] = b"\xd0\xcf\x11\xe0 not a real project"
    parts["[Content_Types].xml"] = parts["[Content_Types].xml"].replace(
        b"openxmlformats-officedocument.spreadsheetml.sheet.main", b"ms-excel.sheet.macroEnabled.main").replace(
        b"<Default ", b'<Default Extension="bin" ContentType="application/vnd.ms-office.vbaProject"/><Default ', 1)
    _put_parts(p, parts)


def pivot(p: Path) -> None:
    """A pivot table as Excel saves it: its figures are ordinary cells, its source stands in two parts of their own."""
    _save(p, {"Summary": [["Row labels", "Sum of Sales"], ["Cairo", 300], ["Giza", 7], ["Grand Total", 307]],
              "Data": [["Branch", "Sales"], ["Cairo", 100], ["Giza", 7], ["Cairo", 200]]})
    parts, ns = dict(_parts(p)), b'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    rel = b"http://schemas.openxmlformats.org/officeDocument/2006/relationships/"

    def rels(kind: bytes, target: bytes) -> bytes:
        return (b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="' + rel + kind
                + b'" Target="' + target + b'"/></Relationships>')
    parts["xl/worksheets/_rels/sheet1.xml.rels"] = rels(b"pivotTable", b"../pivotTables/pivotTable1.xml")
    parts["xl/pivotTables/pivotTable1.xml"] = b"<pivotTableDefinition " + ns + b' name="PivotTable1" cacheId="1"><location ref="A1:B4" firstHeaderRow="1"/></pivotTableDefinition>'
    parts["xl/pivotTables/_rels/pivotTable1.xml.rels"] = rels(b"pivotCacheDefinition", b"../pivotCache/pivotCacheDefinition1.xml")
    parts["xl/pivotCache/pivotCacheDefinition1.xml"] = (b"<pivotCacheDefinition " + ns + b' refreshedDate="46027.5"><cacheSource type="worksheet"><worksheetSource ref="A1:B4" '
                                                        b'sheet="Data"/></cacheSource></pivotCacheDefinition>')
    _put_parts(p, parts)


def thirty_tabs(p: Path, rows: int = 5) -> None:
    _save(p, {f"Branch {i:02d}": [["Item", "Amount"], *([f"Line {k} of branch {i}", 100 * i + k] for k in range(rows))] for i in range(1, 31)})


def text_dates(p: Path, dates=("03/04/2026", "05/06/2026", "11/12/2026"), sep: str = ",") -> None:
    p.write_text("\n".join([sep.join(["Date", "Amount"]), *(sep.join([d, "5"]) for d in dates)]) + "\n", encoding="utf-8")


def swapped_dates(p: Path) -> None:
    """Day-first dates opened by an Excel set to month first: 3 April became 4 March, and the 15th stayed a text."""
    import datetime
    _save(p, {"Log": [["Date", "Amount"], [datetime.datetime(2026, 3, 4), 1], ["15/04/2026", 2], [datetime.datetime(2026, 6, 5), 3], ["28/06/2026", 4]]})


def arabic_figures(p: Path) -> None:
    _save(p, {"المبيعات": [["قائمة الدخل، بالألف جنيه مصري"], ["البند", "٢٠٢٥"], ["المبيعات", "١٬٢٠٠"], ["المصروفات", "(٥٠)"], ["النسبة", "١٢٫٥"], ["الربح", 1150]]})


def lakhs(p: Path) -> None:
    _save(p, {"P&L": [["Asha Mills Ltd"], ["Profit and loss (Rs in lakhs)"], ["Item", "FY25"], ["Sales", "1,20,000"], ["Costs", 90000], ["Profit", 30000]]})


def shown_in_thousands(p: Path) -> None:
    """The person sees 1,235 under "EGP 000s"; the file holds 1234567."""
    def look(wb):
        for r in (3, 4):
            wb["P&L"][f"B{r}"].number_format = "#,##0,"
    _save(p, {"P&L": [["Results, EGP 000s"], ["Item", "2025"], ["Sales", 1234567], ["Costs", 900000]]}, look)


def closed_groups(p: Path) -> None:
    """An outline as models have it: the lines of each subtotal folded away. Nothing is hidden from anyone."""
    def look(wb):
        for r in (2, 3, 5, 6):
            wb["Costs"].row_dimensions[r].hidden = True
            wb["Costs"].row_dimensions[r].outlineLevel = 1
    _save(p, {"Costs": [["Item", "2025"], ["Rent", 10], ["Power", 20], ["Premises", "=SUM(B2:B3)"], ["Pay", 30], ["Bonus", 40], ["People", "=SUM(B5:B6)"],
                        ["Total", "=B4+B7"]]}, look)
    calculated(p, {(1, "B4"): 30, (1, "B7"): 70, (1, "B8"): 100})


def ordinary_books(folder) -> dict[str, Path]:
    """Workbooks as people have them, with nothing to point out: read as before, with no new sentence."""
    import datetime
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    f = {k: folder / f"{k}.xlsx" for k in ("budget", "staff", "model", "stock", "layout", "empty results")}

    def widths(wb):                                              # the unused columns and rows hidden, a frozen title, a merged title, a filter not in use
        ws = wb["Report"]
        ws.merge_cells("A1:C1")
        ws.merge_cells("A2:C2")
        ws.freeze_panes = "A5"
        ws.auto_filter.ref = "A4:C7"
        ws.column_dimensions.group("F", "XFD", hidden=True)
        for r in (9, 10):
            ws.row_dimensions[r].hidden = True
        ws.row_dimensions[12].height = 30
    _save(f["budget"], {"2025": [["Item", "Jan", "Feb", "Total"], ["Rent", 100, 110, "=SUM(B2:C2)"], ["Power", 50.5, 60, "=SUM(B3:C3)"],
                                 ["Total", "=SUM(B2:B3)", "=SUM(C2:C3)", "=SUM(D2:D3)"]]})
    calculated(f["budget"], {(1, "D2"): 210, (1, "D3"): 110.5, (1, "B4"): 150.5, (1, "C4"): 170, (1, "D4"): 320.5})
    _save(f["staff"], {"Staff": [["Code", "Name", "Phone", "Started", "Version", "Year", "Note"],
                                 ["00123", "Mona", "+20 100 123 4567", datetime.date(2026, 5, 3), "1.1", "2024", "(1)"],
                                 ["00124", "Omar", "010 1234 5678", datetime.date(2026, 5, 28), "1.2", "2025", "(2)"]]})
    _save(f["model"], {"Inputs": [["Growth", 0.05], ["Price", 12.5]], "Model": [["Year", 2025, 2026], ["Sales", 100, "=B2*(1+Inputs!B1)"]]})
    calculated(f["model"], {(2, "C2"): 105})
    _save(f["stock"], {"Stock": [["Item", "Sizes", "Qty", "When"], ["Pipe 5 x 10", "10-20", 5, "03.04.2026"], ["Bolt, 1,200 per box", "20-30", 7, "05.04.2026"]]})
    _save(f["layout"], {"Report": [["Nile Foods S.A.E."], ["Sales by branch, 2025"], [], ["Branch", "Plan", "Sales"], ["Cairo", 1, 2], ["Giza", 3, 4], ["Tanta", 5, 6]]}, widths)
    _save(f["empty results"], {"List": [["Item", "Flag"], ["Rent", '=IF(1=1,"","x")'], ["Power", '=IF(1=2,"","late")']]})
    calculated(f["empty results"], {(1, "B2"): "", (1, "B3"): "late"})
    return f


def zip_in_zip(p: Path) -> None:
    import io
    deep = io.BytesIO()
    with zipfile.ZipFile(deep, "w") as z:
        z.writestr("2024/ledger.csv", "Branch,Sales\nCairo,1\n")
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, "w") as z:
        z.writestr("accounts/march.xlsx", b"not really a workbook")
        z.writestr("older.zip", deep.getvalue())
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("read me.txt", "hello")
        z.writestr("months.zip", inner.getvalue())


def mail_with_files(p: Path) -> None:
    from email.message import EmailMessage
    m, fwd = EmailMessage(), EmailMessage()
    m["From"], m["To"], m["Subject"], m["Date"] = "mona@nile-foods.example", "omar@delta.example", "Offer for March", "Mon, 05 Jan 2026 10:00:00 +0200"
    m.set_content("Dear Omar,\nThe offer is attached.\nMona")
    m.add_attachment(b"%PDF-1.4 " + b"x" * 2000, maintype="application", subtype="pdf", filename="offer.pdf")
    m.add_attachment("السعر,1200\n".encode(), maintype="text", subtype="csv", filename="الأسعار.csv")
    fwd["From"], fwd["Subject"] = "sara@nile-foods.example", "Old terms"
    fwd.set_content("30 days")
    m.add_attachment(fwd)
    p.write_bytes(m.as_bytes())


def reviewed_table_and_header(p: Path) -> None:
    """Changes where they are easily missed: a price in a table, a word in the page header, one word in two formats, a whole
    sentence moved, a deleted empty paragraph, and a comment that was answered and resolved."""
    import docx
    from docx.opc.constants import CONTENT_TYPE as CT
    from docx.opc.packuri import PackURI
    from docx.opc.part import Part
    from docx.oxml import parse_xml
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    who = f'xmlns:w="{w}" w:author="Sara Adel" w:date="2026-01-05T10:00:00Z"'

    def change(kind: str, text: str, n: int, bold: bool = False):
        tag = "delText" if kind in ("del", "moveFrom") else "t"
        look = "<w:rPr><w:b/></w:rPr>" if bold else ""
        return parse_xml(f'<w:{kind} {who} w:id="{n}"><w:r>{look}<w:{tag} xml:space="preserve">{text}</w:{tag}></w:r></w:{kind}>')
    d = docx.Document()
    cells = d.add_table(rows=1, cols=2).rows[0].cells
    cells[0].text = "Price per ton"
    cells[1].paragraphs[0]._p.append(change("del", "900", 11))
    cells[1].paragraphs[0]._p.append(change("ins", "950", 12))
    head = d.sections[0].header.paragraphs[0]
    head._p.append(change("ins", "Draft", 13))
    two = d.add_paragraph("Delivery is ")
    two._p.append(change("ins", "always ", 14))
    two._p.append(change("ins", "free", 15, bold=True))
    d.add_paragraph()._p.append(change("moveFrom", "Cairo law applies.", 16))
    d.add_paragraph()._p.get_or_add_pPr().append(parse_xml(f'<w:rPr xmlns:w="{w}"><w:del {who} w:id="17"/></w:rPr>'))
    run = d.add_paragraph("Notice: ").add_run("ten days")
    first = d.add_comment(run, text="Too short?", author="Omar Fathy", initials="OF")
    second = d.add_comment(run, text="Agreed with legal.", author="Sara Adel", initials="SA")
    w14, w15 = "http://schemas.microsoft.com/office/word/2010/wordml", "http://schemas.microsoft.com/office/word/2012/wordml"
    for c, i in ((first, "00000A01"), (second, "00000A02")):
        c._comment_elm.findall(f"{{{w}}}p")[-1].set(f"{{{w14}}}paraId", i)
    xml = (f'<w15:commentsEx xmlns:w15="{w15}"><w15:commentEx w15:paraId="00000A01" w15:done="1"/>'
           '<w15:commentEx w15:paraId="00000A02" w15:paraIdParent="00000A01" w15:done="1"/></w15:commentsEx>').encode()
    d.part.relate_to(Part(PackURI("/word/commentsExtended.xml"), CT.WML_COMMENTS.replace("comments+", "commentsExtended+"), xml, d.part.package),
                     "http://schemas.microsoft.com/office/2011/relationships/commentsExtended")
    d.save(str(p))


# ---------------------------------------------------------------- slides in PDF that become a deck (package B3)
def _photo(w: int = 640, h: int = 400):
    """A picture with something on every part of it, the same each time."""
    from PIL import Image
    im = Image.new("RGB", (w, h))
    im.putdata([((x + y) % 255, (x * 2 + y) % 200, 255 - y * 255 // h) for y in range(h) for x in range(w)])
    return im


def _page(c, ground: str, ink: str, title: str, lines=(), font: str = "Helvetica") -> None:
    c.setFillColor(ground)
    c.rect(0, 0, W, H, stroke=0, fill=1)
    c.setFillColor(ink)
    c.setFont(f"{font}-Bold" if font in ("Helvetica", "Courier") else "Times-Bold", 26)
    c.drawString(40, 480, title)
    c.setFont(font, 16)
    for i, t in enumerate(lines):
        c.drawString(60, 400 - 34 * i, t)


def _canvas(p, size=(W, H)):
    from reportlab.pdfgen import canvas
    return canvas.Canvas(p if hasattr(p, "write") else str(p), pagesize=size)


def dark_deck(p) -> None:
    """White on dark blue: a chart, a list and a table."""
    c = _canvas(p)
    _page(c, "#0B1F33", "white", "Revenue grew 18% in 2025")
    _chart(c, W, H, 1)
    c.showPage()
    _page(c, "#0B1F33", "white", "Three branches bring 61% of sales", ("Cairo EGP 148m", "Giza EGP 71m", "Alexandria EGP 33m"))
    c.showPage()
    _page(c, "#0B1F33", "#E9C46A", "Next steps", ("Open Luxor in May 2026", "Renew the bank line by 30 June"), "Times-Roman")
    c.setStrokeColor("white")
    c.line(40, 460, 920, 460)
    c.showPage()
    c.save()


def pictures_deck(p) -> None:
    """Every page is one picture, as a scan or an export "as images" gives it."""
    from PIL import ImageDraw
    from reportlab.lib.utils import ImageReader
    c = _canvas(p)
    for k in range(3):
        im = _photo(1280, 720)
        ImageDraw.Draw(im).text((90, 90), SLIDES[k][0], fill="white", font=_font(52))
        c.drawImage(ImageReader(im), 0, 0, W, H)
        c.showPage()
    c.save()


def mixed_deck(p) -> None:
    """Pages of four sizes, one upright: LibreOffice alone gives all of them the first page's size."""
    from pypdf import PdfReader, PdfWriter
    w = PdfWriter()
    for k, size in enumerate(((960, 540), (720, 540), (960, 540), (540, 720), (1920, 1080))):
        b = io.BytesIO()
        deck(b, 1, size)
        w.append(PdfReader(b))
    w.write(p if hasattr(p, "write") else str(p))


def turned_deck(p) -> None:
    """A page turned to each side, one cut to a crop box, one that starts away from 0."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import RectangleObject
    b = io.BytesIO()
    deck(b, 6)
    w = PdfWriter(clone_from=PdfReader(b))
    for k, turn in enumerate((90, 180, 270)):
        w.pages[k].rotate(turn)
    w.pages[4].cropbox = RectangleObject((100, 50, 900, 500))
    w.pages[5].mediabox = w.pages[5].cropbox = RectangleObject((-40, -20, 920, 520))
    w.write(p if hasattr(p, "write") else str(p))


def far_fonts_deck(p) -> None:
    """Fonts named in the PDF but not in it, nor on this computer."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import DictionaryObject, NameObject
    b = io.BytesIO()
    deck(b, 4)
    w = PdfWriter(clone_from=PdfReader(b))
    for o in list(w._objects):
        if isinstance(o, DictionaryObject) and o.get("/Type") == "/Font":
            n = NameObject("/Montserrat-Bold" if "Bold" in o["/BaseFont"] else "/Montserrat-Regular")
            o[NameObject("/BaseFont")], o[NameObject("/Subtype")] = n, NameObject("/TrueType")
            o[NameObject("/FontDescriptor")] = w._add_object(DictionaryObject({NameObject("/Type"): NameObject("/FontDescriptor"), NameObject("/FontName"): n}))
    w.write(p if hasattr(p, "write") else str(p))


def busy_deck(p) -> None:
    """What decks are full of, and all of it comes out well: a pale panel, a shade over a photo, turned words, signs, a pie, dashes,
    small print."""
    from reportlab.lib.colors import Color
    from reportlab.lib.utils import ImageReader
    c = _canvas(p)
    _page(c, "white", NAVY, "Cash covers 14 months")
    c.setFillColor("#F2F4F7")
    c.rect(40, 80, 420, 360, stroke=0, fill=1)
    c.drawImage(ImageReader(_photo()), 500, 80, 420, 360)
    c.setFillColor(Color(0, 0, 0, alpha=.5))
    c.rect(500, 80, 420, 90, stroke=0, fill=1)
    c.setFillColor("white")
    c.setFont("Helvetica", 18)
    c.drawString(520, 120, "Cairo warehouse, March 2025")
    c.saveState()
    c.translate(940, 200)
    c.rotate(90)
    c.setFillColor(GREY)
    c.setFont("Helvetica", 12)
    c.drawString(0, 0, "Nile Foods S.A.E. 2025")
    c.restoreState()
    c.showPage()
    _page(c, "white", "black", "Next steps", ("Open Luxor in May", "Renew the bank line", "Hire 4 drivers"))
    c.setFont("ZapfDingbats", 14)
    for i in range(3):
        c.drawString(40, 400 - 34 * i, "4")
    for i, color in enumerate((NAVY, TEAL, "#E9C46A", "#E76F51", GREY)):
        c.setFillColor(color)
        c.wedge(520, 100, 820, 400, i * 72, 72, stroke=0, fill=1)
    c.setDash(6, 4)
    c.line(40, 460, 920, 460)
    c.showPage()
    _page(c, "white", "black", "Risks")
    c.setFont("Helvetica", 11)
    for k in range(2):
        for i in range(24):
            c.drawString(40 + k * 460, 440 - i * 15, (CLAUSE * 4)[i * 70:i * 70 + 72])
    c.showPage()
    c.save()


def hard_deck(p) -> None:
    """Pages LibreOffice gets wrong by itself: 2 a photo cut to a circle (it comes back square), 3 words drawn so that
    nobody sees them (they come back in black), 4 a photo cut to a triangle. Page 1 is fine."""
    from reportlab.lib.utils import ImageReader
    c = _canvas(p)
    _page(c, "white", NAVY, "The team", ("Four people run the depot",))
    c.showPage()
    for shape in ("circle", "", "triangle"):
        if not shape:
            t = c.beginText(60, 400)
            t.setFont("Helvetica", 30)
            t.setTextRenderMode(3)
            t.textLine("Hidden words")
            c.drawText(t)
            c.showPage()
            continue
        _page(c, "white", NAVY, "The team")
        c.saveState()
        path = c.beginPath()
        if shape == "circle":
            path.circle(300, 250, 120)
        else:
            path.moveTo(150, 120)
            path.lineTo(450, 120)
            path.lineTo(300, 380)
            path.close()
        c.clipPath(path, stroke=0)
        c.drawImage(ImageReader(_photo()), 150, 120, 300, 260)
        c.restoreState()
        c.showPage()
    c.save()


def office_deck(p, arabic: bool = False) -> None:
    """A deck as PowerPoint makes it, with a real chart and a real table: to be exported to PDF."""
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches, Pt
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    title = "نمت الإيرادات 18% إلى 412 مليون جنيه" if arabic else SLIDES[0][0]
    body = ("افتتحنا ثلاثة فروع جديدة في القاهرة والجيزة", "ارتفع هامش الربح إلى 42%", "السيولة تكفي 14 شهرا") if arabic else (
        "Three branches opened in Cairo and Giza", "Gross margin held at 42%", "Cash covers 14 months of costs")
    for k in range(3):
        s = prs.slides.add_slide(prs.slide_layouts[6])

        def words(x, y, w, h, lines, size, bold=False):
            f = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h)).text_frame
            f.word_wrap = True
            for i, line in enumerate(lines):
                par = f.paragraphs[0] if i == 0 else f.add_paragraph()
                r = par.add_run()
                r.text, r.font.size, r.font.bold, r.font.name = line, Pt(size), bold, "DejaVu Sans"
                if arabic:
                    par._p.get_or_add_pPr().set("rtl", "1")
                    par._p.get_or_add_pPr().set("algn", "r")
        words(.6, .4, 12, .9, (title,), 28, True)
        words(8, 1.7, 4.8, 4, body, 18)
        if k == 1:
            t = s.shapes.add_table(6, 5, Inches(.6), Inches(1.6), Inches(7), Inches(4)).table
            for r in range(6):
                for j in range(5):
                    t.cell(r, j).text = str(r * 13 + j * 7) if r and j else ("فرع" if arabic else "Branch")
        else:
            cd = CategoryChartData()
            cd.categories = ["2021", "2022", "2023", "2024", "2025"]
            cd.add_series("Revenue", (210, 250, 301, 349, 412))
            cd.add_series("Costs", (150, 170, 190, 220, 251))
            kind = XL_CHART_TYPE.LINE_MARKERS if k else XL_CHART_TYPE.COLUMN_CLUSTERED
            s.shapes.add_chart(kind, Inches(.6), Inches(1.6), Inches(7), Inches(5), cd).chart.has_legend = True
        words(12, 6.9, 1, .4, (str(k + 1),), 10)
    prs.save(str(p))


def numbered_letters(p) -> None:
    """A font in the file whose letters are only numbers, with no table that says which letter each is: copied out of a reader the
    page is nonsense."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import DictionaryObject
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    pdfmetrics.registerFont(TTFont("BringLetters", _font(20).path))
    b = io.BytesIO()
    c = _canvas(b)
    for t in ("Revenue grew 18%", "Cash covers 14 months"):
        c.setFont("BringLetters", 30)
        c.drawString(60, 400, t)
        c.showPage()
    c.save()
    w = PdfWriter(clone_from=PdfReader(b))
    for o in w._objects:
        if isinstance(o, DictionaryObject) and o.get("/Type") == "/Font" and "/ToUnicode" in o:
            del o["/ToUnicode"]
    w.write(p if hasattr(p, "write") else str(p))


def signed(p: Path) -> None:
    """Slides with a signature on them (only its place in the file; nobody checks it here)."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import ArrayObject, DictionaryObject, NameObject, TextStringObject
    b = io.BytesIO()
    deck(b, 2)
    w = PdfWriter(clone_from=PdfReader(b))
    seal = w._add_object(DictionaryObject({NameObject("/Type"): NameObject("/Sig"), NameObject("/Filter"): NameObject("/Adobe.PPKLite"),
                                           NameObject("/Name"): TextStringObject("Nile Foods S.A.E.")}))
    field = w._add_object(DictionaryObject({NameObject("/FT"): NameObject("/Sig"), NameObject("/T"): TextStringObject("Signature1"), NameObject("/V"): seal}))
    w._root_object[NameObject("/AcroForm")] = DictionaryObject({NameObject("/Fields"): ArrayObject([field])})
    w.write(str(p))


def curves_deck(p) -> None:
    """As a design tool exports: 1 words drawn as curves, so there is no text to find, 2 a photo with words on it, 3 a photo cut to a
    circle beside words drawn as curves."""
    from matplotlib.font_manager import FontProperties
    from matplotlib.textpath import TextPath
    from reportlab.lib.utils import ImageReader
    face = FontProperties(fname=_font(20).path)
    c = _canvas(p)

    def curves(x, y, size, text, color):
        path, at = c.beginPath(), (0, 0)
        for q, code in TextPath((x, y), text, size=size, prop=face).iter_segments(curves=True):
            q, end = [float(v) for v in q], tuple(float(v) for v in q[-2:])
            if code == 3:                                            # one point to pull at, where a PDF has two
                q = [a + (b - a) * 2 / 3 for a, b in zip(at, q[:2])] + [e + (b - e) * 2 / 3 for e, b in zip(end, q[:2])] + [*end]
            {1: path.moveTo, 2: path.lineTo, 3: path.curveTo, 4: path.curveTo, 79: lambda *_: path.close()}[int(code)](*q)
            at = end
        c.setFillColor(color)
        c.drawPath(path, stroke=0, fill=1)
    curves(60, 420, 44, "Summer menu 2026", NAVY)
    curves(60, 340, 20, "Twelve new dishes, from EGP 85", GREY)
    c.setFillColor(TEAL)
    c.roundRect(60, 80, 380, 180, 30, stroke=0, fill=1)
    c.showPage()
    c.drawImage(ImageReader(_photo()), 0, 0, W, H)
    c.setFillColor("white")
    c.setFont("Helvetica-Bold", 40)
    c.drawString(60, 60, "Open until midnight")
    c.showPage()
    curves(480, 300, 36, "Our chef", NAVY)
    c.saveState()
    path = c.beginPath()
    path.circle(250, 270, 150)
    c.clipPath(path, stroke=0)
    c.drawImage(ImageReader(_photo()), 100, 120, 300, 300)
    c.restoreState()
    c.showPage()
    c.save()


# ---------------------------------------------------------------- decks of different looks that get a new slide (package B4)
LOOKS = {
    "light": dict(ground="#FFFFFF", ink="#12355B", text="#2B2B2B", hues=("#12355B", "#2A9D8F"), font="DejaVu Sans", foot="Nile Foods S.A.E.", side="l", band="", rule="#2A9D8F"),
    "dark": dict(ground="#0B1F33", ink="#E9C46A", text="#F2F4F7", hues=("#E9C46A", "#4FB3BF"), font="DejaVu Serif", foot="Delta Dairy, board pack", side="ctr", band="", rule=""),
    "arabic": dict(ground="#FFFFFF", ink="#FFFFFF", text="#22333B", hues=("#7A1F3D", "#C9A227"), font="DejaVu Sans", foot="شركة النيل للأغذية", side="r", band="#7A1F3D", rule=""),
}
_WORDS = {
    "": ("Results 2025", "Board of directors, January 2026", "Thank you", "Revenue, EGP m",
         ("Revenue grew 18% to EGP 412m", "Costs grew slower than revenue", "Cairo brings a third of sales", "Two plans cover most delivery customers"),
         ("Three branches opened in Cairo and Giza", "Gross margin held at 42%", "Cash covers 14 months of costs"),
         (("Branch", "2024", "2025"), ("Cairo", "118", "148"), ("Giza", "64", "71"), ("Alexandria", "29", "33")),
         ("Basic costs EGP 900 a month and Pro EGP 2,400", "Basic is for one branch", "Pro adds stock and reports", "Prices hold until June 2027")),
    "arabic": ("نتائج 2025", "مجلس الإدارة، يناير 2026", "شكرا لكم", "الإيرادات بالمليون جنيه",
               ("نمت الإيرادات 18% إلى 412 مليون جنيه", "التكاليف نمت أبطأ من الإيرادات", "القاهرة تحقق ثلث المبيعات", "خطتان تغطيان أغلب عملاء التوصيل"),
               ("افتتحنا ثلاثة فروع جديدة في القاهرة والجيزة", "ثبت هامش الربح عند 42%", "السيولة تكفي 14 شهرا"),
               (("الفرع", "2024", "2025"), ("القاهرة", "118", "148"), ("الجيزة", "64", "71"), ("الإسكندرية", "29", "33")),
               ("الأساسية 900 جنيه في الشهر والمتقدمة 2,400 جنيه", "الأساسية لفرع واحد", "المتقدمة تضيف المخزون والتقارير", "الأسعار ثابتة حتى يونيو 2027")),
}


def look_deck(p, look: str = "light", size=(13.333, 7.5)) -> None:
    """A deck as an office makes it: a cover, two charts, a table, a list with the prices, a closing page; a logo, a footer and
    page numbers on every page between them. To be exported to PDF (look_pdf)."""
    from PIL import Image, ImageDraw
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.dml.color import RGBColor
    from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
    from pptx.util import Inches, Pt
    L, rtl = LOOKS[look], look == "arabic"
    cover, under, bye, unit, titles, points, rows, prices = _WORDS.get(look, _WORDS[""])
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(size[0]), Inches(size[1])
    W_, H_ = size
    logo = io.BytesIO()
    im = Image.new("RGB", (220, 80), L["hues"][0])
    ImageDraw.Draw(im).ellipse((14, 14, 66, 66), fill=L["hues"][1])
    ImageDraw.Draw(im).text((84, 24), "NILE", fill="white", font=_font(30))
    im.save(logo, "PNG")

    def color(x):
        return RGBColor.from_string(x.strip("#"))

    def block(s, x, y, w, h, fill):
        b = s.shapes.add_shape(1, Inches(x), Inches(y), Inches(w), Inches(h))
        b.fill.solid()
        b.fill.fore_color.rgb = color(fill)
        b.line.fill.background()

    def words(s, x, y, w, h, lines, pt, ink, bold=False, side=""):
        f = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h)).text_frame
        f.word_wrap = True
        for i, line in enumerate(lines):
            par = f.paragraphs[0] if i == 0 else f.add_paragraph()
            par.space_after = Pt(8)
            r = par.add_run()
            r.text, r.font.size, r.font.bold, r.font.name, r.font.color.rgb = line, Pt(pt), bold, L["font"], color(ink)
            ppr = par._p.get_or_add_pPr()
            ppr.set("algn", side or ("r" if rtl else "l"))
            if rtl:
                ppr.set("rtl", "1")

    def tinted(ch, size=12):
        ch.font.size, ch.font.name, ch.font.color.rgb = Pt(size), L["font"], color(L["text"])
    for k in range(6):
        s = prs.slides.add_slide(prs.slide_layouts[6])
        block(s, 0, 0, W_, H_, L["ground"])
        if k in (0, 5):
            block(s, 0, H_ * .62, W_, .12, L["hues"][1])
            words(s, .6, H_ * .36, W_ - 1.2, 1.2, (cover if k == 0 else bye,), 44, L["hues"][0], True, L["side"])
            if k == 0:
                words(s, .6, H_ * .5, W_ - 1.2, .6, (under,), 18, L["text"], False, L["side"])
            continue
        if L["band"]:
            block(s, 0, 0, W_, 1.15, L["band"])
        gap = .6 if L["side"] == "ctr" else 2.6
        words(s, gap if rtl or L["side"] == "ctr" else .6, .32, W_ - .6 - gap, .7, (titles[k - 1],), 26, L["ink"], True, L["side"])
        if L["rule"]:
            block(s, .6, 1.12, W_ - 1.2, .03, L["rule"])
        logo.seek(0)
        s.shapes.add_picture(logo, Inches(.5 if rtl else W_ - 1.8), Inches(.3 if L["side"] != "ctr" else H_ - .75), Inches(1.3))
        words(s, W_ / 2 if rtl else .6, H_ - .5, W_ / 2 - .6, .35, (L["foot"],), 10, L["text"])
        words(s, .6 if rtl else W_ / 2 - .4, H_ - .5, .8, .35, (str(k + 1),), 10, L["text"], False, "l" if rtl else "ctr")
        x, wide = (5.4 if rtl else .6), W_ - 6.0
        if k == 3:
            frame = s.shapes.add_table(len(rows), 3, Inches(.6), Inches(1.7), Inches(W_ - 1.2), Inches(2.6))
            frame._element.find(".//{*}tblPr").set("rtl", "1" if rtl else "0")
            for i, row in enumerate(rows):
                for j, c in enumerate(row):
                    cell = frame.table.cell(i, j)
                    cell.text = c
                    cell.fill.solid()
                    cell.fill.fore_color.rgb = color(L["hues"][0] if i == 0 else L["ground"])
                    for r in cell.text_frame.paragraphs[0].runs:
                        r.font.size, r.font.name, r.font.color.rgb = Pt(14), L["font"], color(L["ground"] if i == 0 else L["text"])
                    cell.text_frame.paragraphs[0]._p.get_or_add_pPr().set("algn", "r" if rtl or j else "l")
        elif k == 4:
            words(s, .6, 1.7, W_ - 1.2, 4, prices, 18, L["text"])
        else:
            cd = CategoryChartData()
            cd.categories = ["2021", "2022", "2023", "2024", "2025"]
            cd.add_series(unit, (210, 250, 301, 349, 412))
            if k == 2:
                cd.add_series("التكاليف" if rtl else "Costs, EGP m", (150, 170, 190, 220, 251))
            ch = s.shapes.add_chart(XL_CHART_TYPE.LINE if k == 2 else XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(x), Inches(1.6), Inches(wide), Inches(H_ - 2.5), cd).chart
            ch.has_legend, ch.has_title = k == 2, False
            if k == 2:
                ch.legend.position, ch.legend.include_in_layout = XL_LEGEND_POSITION.BOTTOM, False
            tinted(ch)
            ch.value_axis.has_major_gridlines = False
            for i, ser in enumerate(ch.plots[0].series):
                if k == 2:
                    ser.format.line.color.rgb, ser.smooth = color(L["hues"][i]), False
                else:
                    ser.format.fill.solid()
                    ser.format.fill.fore_color.rgb = color(L["hues"][0])
            words(s, .6 if rtl else W_ - 5.0, 1.8, 4.4, 3, points, 16, L["text"])
    prs.save(p if hasattr(p, "write") else str(p))


def look_pdf(p: Path, look: str = "light", size=(13.333, 7.5)) -> Path:
    """That deck exported to PDF. LibreOffice stands in for PowerPoint."""
    from meshpool_harness import pdf_deck
    with tempfile.TemporaryDirectory() as tmp:
        look_deck(src := Path(tmp) / "slides.pptx", look, size)
        shutil.move(str(pdf_deck._office(src, "pdf")), str(p))
    return Path(p)


# ---------------------------------------------------------------- printed by a browser, or exported by LibreOffice, once in a run
_SHEET = ("*{box-sizing:border-box}body{margin:0;font-family:'DejaVu Sans',sans-serif}section{position:relative;overflow:hidden;break-after:page}"
          "section>*{position:absolute;margin:0}table{border-collapse:collapse}ul{padding-inline-start:40px}")
_WIDE = (_SHEET + "section{width:1280px;height:720px}h1{left:64px;right:220px;top:62px;font-size:30px;line-height:1.25}"
         ".body{left:64px;right:64px;top:210px;font-size:20px;line-height:1.7}.num{right:64px;bottom:28px;font-size:12px}"
         ".foot{left:64px;bottom:28px;font-size:11px}table{width:800px}td,th{padding:8px 14px;border-bottom:1px solid #8888;text-align:start}")
_TOTALS = (_SHEET + "section{width:1280px;height:720px}h1{top:44px;right:64px;left:64px;font-size:34px;color:#4B2A7B}"
           ".body{top:150px;right:64px;left:64px;font-size:22px;line-height:1.6}.num,.foot{bottom:22px;font-size:13px;color:#777}.num{left:64px}.foot{right:64px}"
           ".cover{background:#4B2A7B}.cover *{color:#fff}.cover h1{top:280px;font-size:52px}.cover .body{top:370px}"
           "ul{margin:0}.bars{display:flex;gap:50px;align-items:flex-end;height:330px}.bars div{display:flex;flex-direction:column;align-items:center;width:110px}"
           ".bars i{width:100px;background:#8C6BC0}.bars em{font-style:normal;font-size:16px}"
           "table{width:100%;font-size:19px}td,th{padding:10px 14px;border-bottom:1px solid #ccc;text-align:start}th{background:#4B2A7B;color:#fff}")


def _list(*lines: str) -> str:
    return "<ul>" + "".join(f"<li>{x}</li>" for x in lines) + "</ul>"


def _rows(*rows: tuple) -> str:
    return "<table>" + "".join("<tr>" + "".join(f"<{'td' if i else 'th'}>{x}</{'td' if i else 'th'}>" for x in row) + "</tr>" for i, row in enumerate(rows)) + "</table>"


def _pages(css: str, pages: list, rtl: bool = False) -> str:
    return f"<html dir={'rtl' if rtl else 'ltr'}><meta charset=utf-8><style>{css}</style>" + "".join(pages)


def _figures_html(font: str) -> str:
    """Figures, dates, ranges and per cents inside Arabic lines: three pages of 960 by 540 pixels."""
    css = _SHEET + (f"body{{font-family:{font}}}section{{width:960px;height:540px}}h1{{right:50px;top:38px;font-size:28px;line-height:39px;color:#0B3D5E}}"
                    "p{right:50px;font-size:18px;line-height:35px}.num{left:48px;bottom:14px;font-size:11px}")
    said = [("نما الطلب بنسبة 24% في 2026", "مليون جنيه، يناير إلى 30 سبتمبر 2026", "بلغ الإيراد 1,350 مليون جنيه مقابل 1,085", "الهامش 18.5% مقابل 16.2% في 2025"),
            ("سُحب 73% من خطوط البنوك", "مدة السداد 30-45 يوم عمل", "تاريخ التوقيع 12/03/2026 في القاهرة", "السنة المالية 2025-2026 منتهية"),
            ("الشحن فاق المبيعات", "ارتفع الشحن من 6% إلى 19% من المبيعات", "صافي الدين -250 مليون جنيه", "ثبتت الرواتب عند 14%")]
    return _pages(css, [f"<section><h1>{t}</h1>" + "".join(f"<p style='top:{107 + 35 * k}px'>{x}</p>" for k, x in enumerate(lines)) + f"<div class=num>{i}</div></section>"
                        for i, (t, *lines) in enumerate(said, 1)], True)


def _latin_html() -> str:
    """A Latin name or a code in each Arabic line."""
    said = ("نما EBITDA خلال العام الماضي", "القروض بعملة USD فقط لا غير", "وفق معايير IFRS المعتمدة", "نتائج Q3 أفضل من Q2 بكثير", "الدين 2.6x مقابل 3.1x سابقا",
            "رمز A12B في السجل", "الربع الأول 1Q26 جيد")
    return _pages(_WIDE + "section{color:#222}", [f"<section><h1>خطة العمل للعام القادم في الشركة</h1><div class=body>{_list(x)}</div><div class=foot>النيل</div></section>" for x in said], True)


def _totals_html() -> str:
    """An Arabic deck with "2 / 5" in one box at the foot of its pages."""
    bars = "".join(f"<div><span>{v}</span><i style='height:{h}px'></i><em>{y}</em></div>" for y, v, h in ((2023, 210, 160), (2024, 265, 202), (2025, 341, 260)))
    said = [("المبيعات زادت في كل المحافظات", _list("زيادة 18% في الدلتا", "افتتاح 6 فروع في الصعيد", "هامش الربح 27%")), ("الإيرادات في ثلاث سنوات", f"<div class=bars>{bars}</div>"),
            ("الفروع حسب المنطقة", _rows(("المنطقة", "الفروع", "الإيرادات بالمليون"), ("القاهرة", 24, 160), ("الدلتا", 18, 112), ("الصعيد", 11, 69))),
            ("القرارات المطلوبة", _list("الموافقة على ميزانية 2027"))]
    return _pages(_TOTALS, ["<section class=cover><h1>خطة شركة دواء النيل</h1><div class=body>عرض مجلس الإدارة، أكتوبر 2026</div></section>"] + [
        f"<section><h1>{t}</h1><div class=body>{x}</div><div class=foot>دواء النيل</div><div class=num>{i} / 5</div></section>" for i, (t, x) in enumerate(said, 2)], True)


def _round_html() -> str:
    """A round gradient behind every page."""
    said = [("Demand grew 24% in 2026, ahead of plan", _list("Volumes rose in every region", "Prices held in the second half")),
            ("Bank lines are 73% drawn before March", _rows(("Lender", "Limit"), ("Bank A", 400), ("Bank B", 250))),
            ("Freight is the one cost that outgrew sales", _list("Freight rose from 6% to 9%", "Energy fell by one point")),
            ("Two plants run below the level they need", _list("Tanta runs at 61%", "Giza runs at 58%")),
            ("Cash covers four months of payroll today", _list("Cash stood at EGP 310m", "Payroll is EGP 78m a month"))]
    return _pages(_WIDE + "section{background:radial-gradient(circle at 20% 20%,#fef6e4,#f3d2c1 60%,#8bd3dd);color:#001858}", [
        f"<section><h1>{t}</h1><div class=body>{x}</div><div class=foot>Nile Capital</div><div class=num>{i}</div></section>" for i, (t, x) in enumerate(said, 1)])


def totals_deck(p) -> None:
    """An Arabic deck whose pages say "2 / 5", to be exported by LibreOffice, which puts the total into a box of its own."""
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.dml.color import RGBColor
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches, Pt
    prs, green = Presentation(), "2F6B2F"
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)

    def block(s, x, y, w, h):
        b = s.shapes.add_shape(1, Inches(x), Inches(y), Inches(w), Inches(h))
        b.fill.solid()
        b.fill.fore_color.rgb = RGBColor.from_string(green)
        b.line.fill.background()

    def words(s, x, y, w, h, lines, pt, ink, bold=False, side="r"):
        f = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h)).text_frame
        f.word_wrap = True
        for i, line in enumerate(lines):
            par = f.paragraphs[0] if i == 0 else f.add_paragraph()
            r = par.add_run()
            r.text, r.font.size, r.font.bold, r.font.name, r.font.color.rgb = line, Pt(pt), bold, "DejaVu Sans", RGBColor.from_string(ink)
            par._p.get_or_add_pPr().set("rtl", "1")
            par._p.get_or_add_pPr().set("algn", side)
    for k, (title, *said) in enumerate((("مزارع الفيوم", "عرض للبنك، نوفمبر 2026"), ("الإنتاج في تحسن", "• محصول الزيتون زاد 14%", "• التصدير إلى 3 دول", "• مخزن تبريد جديد"),
                                        ("الإنتاج بالطن",), ("التكاليف",), ("طلبنا من البنك", "• قرض 40 مليون جنيه")), 1):
        s = prs.slides.add_slide(prs.slide_layouts[6])
        if k == 1:
            block(s, 0, 4.5, 13.333, 3)
            words(s, .6, 2.25, 12.1, 1, (title,), 38, "222222", True)
            words(s, .6, 5.25, 12.1, .6, said, 18, "FFFFFF")
            continue
        words(s, .6, .35, 12.1, .8, (title,), 26, green, True)
        block(s, .6, 1.15, 12.1, .03)
        if said:
            words(s, .6, 1.6, 12.1, 3, said, 18, "222222")
        elif k == 3:
            d = CategoryChartData()
            d.categories = ["2023", "2024", "2025"]
            d.add_series("طن", (820, 935, 1066))
            c = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(.6), Inches(1.5), Inches(12.1), Inches(4.9), d).chart
            c.plots[0].has_data_labels, c.has_legend = True, False
        else:
            rows = (("بالمليون جنيه", "2024", "2025"), ("أجور", "22", "26"), ("مياه", "9", "11"))
            t = s.shapes.add_table(3, 3, Inches(.6), Inches(1.6), Inches(12.1), Inches(1.35)).table
            for r in range(3):
                for j in range(3):
                    t.cell(r, j).text = rows[r][j]
        words(s, .6, 6.95, 6, .35, ("مزارع الفيوم",), 10, "888888")
        words(s, 11.7, 6.95, 1, .35, (f"{k} / 5",), 10, "888888", side="l")
    prs.save(str(p))


PRINTED = {"arabic figures": lambda: _figures_html("'DejaVu Sans'"), "arabic figures, serif": lambda: _figures_html("FreeSerif"), "arabic with latin names": _latin_html,
           "arabic totals, browser": _totals_html, "round gradient": _round_html}


@functools.lru_cache(None)
def _print(name: str) -> bytes:
    import os

    import pytest
    if name not in PRINTED:
        from meshpool_harness import pdf_deck
        with tempfile.TemporaryDirectory() as tmp:
            {"arabic totals, office": totals_deck}[name](src := Path(tmp) / "slides.pptx")
            return Path(pdf_deck._office(src, "pdf")).read_bytes()
    api = pytest.importorskip("playwright.sync_api")
    with api.sync_playwright() as pw:
        try:
            b = pw.chromium.launch()
        except Exception as e:  # noqa: BLE001
            if os.environ.get("CI"):
                raise
            pytest.skip(f"no Chromium for Playwright here: {e}")
        tab = b.new_page()
        tab.set_content(PRINTED[name]())
        wide = tab.eval_on_selector("section", "x => [x.offsetWidth + 'px', x.offsetHeight + 'px']")
        made = tab.pdf(width=wide[0], height=wide[1], print_background=True)
        b.close()
    return made


def printed(p: Path, name: str) -> Path:
    """One of these decks as a PDF: printed by the browser that is here, or exported by its LibreOffice, the first time a run asks for it."""
    Path(p).write_bytes(_print(name))
    return Path(p)
