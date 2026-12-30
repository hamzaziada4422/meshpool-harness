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
