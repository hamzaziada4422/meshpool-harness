"""The files people really bring, made by code (Appendix C of the brief, and a deck in PDF): invented companies only,
and nothing committed but this script.

    make(folder) -> {name: path} for all of them; make(folder, "locked", "deck") for some: the 120,000 rows take seconds.
    right(folder) -> files with nothing wrong with them, that must be read without a warning."""
from __future__ import annotations

import io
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
    "an error named docx": ("offer.docx", _put(b'{"error": "This link has expired"}'), "plain text", "link has expired"),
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
