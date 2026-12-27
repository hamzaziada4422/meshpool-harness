"""Makes the invented users of testkit/users: their files, user.md, truth.md and setup.json.

    . testkit/swarm_env.sh
    testkit/heavy.sh python testkit/users/_build/make.py [NAME ...]      writes the folders again and checks every sum

Each user is one function in baseline.py, desk.py, abroad.py, home.py or round2.py. The figures in truth.md are worked out from the script's own numbers
and compared with what the finished files say; make.py stops when two ways to the same figure disagree. Pictures and PDF pages
come from testkit/finance_cases/_k1/kit.py.
"""
import csv
import io
import json
import shutil
import subprocess
import sys
import tempfile
from email.message import EmailMessage
from pathlib import Path

HERE = Path(__file__).resolve().parent
USERS = HERE.parent
sys.path.insert(0, str(USERS.parent / "finance_cases" / "_k1"))
import kit as K  # noqa: E402

page, scan, photo, doc, table, says, text = K.page, K.scan, K.photo, K.doc, K.table, K.says, K.text
ALL = {}


def user(name, **setup):
    """Registers a user. setup goes to setup.json: round, size, zoom, hands, wheel, dark."""
    def keep(fn):
        ALL[name] = (fn, setup)
        return fn
    return keep


class User:
    def __init__(self, name, setup):
        self.name, self.dir = name, USERS / name
        self.files = self.dir / "files"
        shutil.rmtree(self.files, ignore_errors=True)
        self.files.mkdir(parents=True)
        (self.dir / "setup.json").write_text(json.dumps(setup) + "\n", encoding="utf-8")
        self.books, self.checks = [], []

    def path(self, name):
        p = self.files / name
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    # ---- the person and the truth
    def person(self, title, who, knows, writes, came_for, half_way, next_day, gives_up):
        out = [f"# {title}"]
        for head, t in (("Who you are", who), ("What you know and don't", knows), ("How you write and talk", writes), ("What you came for", came_for),
                        ("Half way through", half_way), ("The next day", next_day), ("When you would give up", gives_up)):
            out.append(f"## {head}\n\n{t.strip()}")
        (self.dir / "user.md").write_text("\n\n".join(out) + "\n", encoding="utf-8")

    def truth(self, traps, figures, good, sums=""):
        """traps, good: lists of sentences. figures: rows (what, value, how)."""
        rows = "\n".join(f"| {a} | {b} | {c} |" for a, b, c in figures)
        (self.dir / "truth.md").write_text(
            "# Never shown to the person or the model\n\n## The traps\n\n" + "\n".join(f"- {x}" for x in traps) +
            f"\n\n## The right figures\n\n| What | Value | From |\n|---|---|---|\n{rows}\n\n## A good result\n\n" + "\n".join(f"- {x}" for x in good) +
            (f"\n\n{sums}" if sums else "") + "\n", encoding="utf-8")

    # ---- files
    def pdf(self, name, body, look=None, foot="", **kw):
        """look: the issuer's letterhead, see paper()."""
        return K.pdf(paper(body, look, foot, kw.get("lang", "en")) if look is not None else body, self.path(name), **kw)

    def save_doc(self, name, d):
        d.save(self.path(name))

    def book(self, name):
        """A new workbook; make.py works its formulas out at the end, all books in one go."""
        from openpyxl import Workbook
        wb = Workbook()
        wb.remove(wb.active)
        self.books.append((wb, self.path(name)))
        return wb

    def mail(self, name, *mails, attach=()):
        """One .eml with a chain: mails newest first, (from, to, date, subject, words). The older ones are quoted under it."""
        m = EmailMessage()
        f, to, date, subject, words = mails[0]
        m["From"], m["To"], m["Subject"], m["Date"] = f, to, subject, date
        for old in mails[1:]:
            words += f"\n\n-----Original Message-----\nFrom: {old[0]}\nSent: {old[2]}\nTo: {old[1]}\nSubject: {old[3]}\n\n{old[4]}"
        m.set_content(words, charset="utf-8", cte="8bit")
        for p in attach:
            m.add_attachment(Path(p).read_bytes(), maintype="application", subtype="octet-stream", filename=Path(p).name)
        self.path(name).write_bytes(m.as_bytes())

    def csv(self, name, rows, sep=",", enc="utf-8-sig"):
        s = io.StringIO()
        csv.writer(s, delimiter=sep, lineterminator="\r\n").writerows(rows)
        self.path(name).write_bytes(s.getvalue().encode(enc))

    def pic(self, name, im, quality=62):
        im.save(self.path(name), quality=quality)

    def scans(self, name, ims, quality=55):
        K.save_scans(ims, self.path(name), quality=quality)

    # ---- checks that run when the books are worked out
    def check(self, fn):
        self.checks.append(fn)

    def value(self, book, cell):
        sheet, ref = cell.rsplit("!", 1)
        return K.values(self.path(book))[sheet][ref].value


def near(a, b, tol=0.006, what=""):
    assert abs(a - b) <= tol * max(1, abs(b)), f"{what}: {a} against {b}"
    return a


# ---- pages and sheets
def rows_html(rows, head=1, num=(), total=(), cls="", small=False):
    """A table of text. num: columns to the right. total: numbers of the rows with a line above."""
    out = [f'<table class="{cls}"{" style=font-size:8.6pt" if small else ""}>']
    for i, r in enumerate(rows):
        tag = "th" if i < head else "td"
        out.append(f'<tr{" class=t" if i in total or i - len(rows) in total else ""}>' + "".join(f'<{tag}{" class=n" if j in num else ""}>{"" if c is None else c}</{tag}>' for j, c in enumerate(r)) + "</tr>")
    return "".join(out) + "</table>"


def f0(x):
    return f"({abs(x):,.0f})" if x < 0 else f"{x:,.0f}"


def f1(x):
    return f"({abs(x):,.1f})" if x < 0 else f"{x:,.1f}"


def f2(x):
    return f"({abs(x):,.2f})" if x < 0 else f"{x:,.2f}"


def fr(x, d=0):
    """A number as a French page prints it."""
    return f"{x:,.{d}f}".replace(",", "\u202f").replace(".", ",")


def de(x, d=2):
    return f"{x:,.{d}f}".replace(",", "~").replace(".", ",").replace("~", ".")


def sheet(wb, name, rows, widths=None, bold=(), fmt=None, merge=(), fill=(), rtl=False, freeze="", font="Calibri"):
    """A sheet from rows. merge: ranges, fill: row numbers with a coloured head, fmt: {column letter: format}."""
    from openpyxl.styles import Alignment, Font, PatternFill
    ws = wb.create_sheet(name)
    ws.sheet_view.rightToLeft = rtl
    for i, r in enumerate(rows, 1):
        for j, v in enumerate(r, 1):
            if v is None:
                continue
            c = ws.cell(i, j, v)
            c.font = Font(name=font, size=10, bold=i in bold or i in fill, color="FFFFFF" if i in fill else None)
            if i in fill:
                c.fill = PatternFill("solid", fgColor="44546A")
            letter = c.column_letter
            if fmt and letter in fmt and (isinstance(v, (int, float)) or str(v).startswith("=")):
                c.number_format = "0" if i in fill else fmt[letter]     # a head of years: 2027, not 2,027.0
    for m in merge:
        ws.merge_cells(m)
        ws[m.split(":")[0]].alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for c, w in (widths or {}).items():
        ws.column_dimensions[c].width = w
    if freeze:
        ws.freeze_panes = freeze
    return ws


def work_out(users):
    """All new workbooks through LibreOffice once, so their cells hold values as after a save in Excel."""
    todo = [(wb, p) for u in users for wb, p in u.books]
    if not todo:
        return
    with tempfile.TemporaryDirectory() as d:
        a, b = Path(d) / "a", Path(d) / "b"
        a.mkdir()
        for i, (wb, _) in enumerate(todo):
            wb.save(a / f"{i}.xlsx")
        subprocess.run(["soffice", f"-env:UserInstallation=file://{d}/u", "--headless", "--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir", str(b), *map(str, sorted(a.iterdir()))],
                       check=True, capture_output=True, timeout=600)
        for i, (_, p) in enumerate(todo):
            shutil.copyfile(b / f"{i}.xlsx", p)


def deck(path, slides, font="Calibri", color="1F3864"):
    """An old deck: slides are (title, [lines] or rows of a table, notes)."""
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Inches, Pt
    d = Presentation()
    d.slide_width, d.slide_height = Inches(13.333), Inches(7.5)
    for k, (title, body, *notes) in enumerate(slides):
        s = d.slides.add_slide(d.slide_layouts[6])
        t = s.shapes.add_textbox(Inches(.6), Inches(.4 if k else 2.6), Inches(12), Inches(1)).text_frame
        t.word_wrap = True
        r = t.paragraphs[0].add_run()
        r.text, r.font.size, r.font.bold, r.font.name, r.font.color.rgb = title, Pt(28 if k else 38), True, font, RGBColor.from_string(color)
        if body and isinstance(body[0], (list, tuple)):
            g = s.shapes.add_table(len(body), len(body[0]), Inches(.6), Inches(1.6), Inches(12), Inches(.42 * len(body))).table
            for i, row in enumerate(body):
                for j, v in enumerate(row):
                    c = g.cell(i, j)
                    c.text = str(v)
                    for p in c.text_frame.paragraphs:
                        for x in p.runs:
                            x.font.size, x.font.name = Pt(14), font
        else:
            b = s.shapes.add_textbox(Inches(.6), Inches(1.6 if k else 3.8), Inches(12), Inches(4)).text_frame
            b.word_wrap = True
            for i, line in enumerate(body or []):
                p = b.paragraphs[0] if i == 0 else b.add_paragraph()
                x = p.add_run()
                x.text, x.font.size, x.font.name = ("" if k == 0 else "• ") + line, Pt(20), font
        if notes and notes[0]:
            s.notes_slide.notes_text_frame.text = notes[0]
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    d.save(path)


def rtl(d, font="Arial"):
    """A Word file as an Arabic office leaves it: paragraphs from the right, tables turned round."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    ps = list(d.paragraphs) + [p for t in d.tables for r in t.rows for c in r.cells for p in c.paragraphs]
    for p in ps:
        p._p.get_or_add_pPr().insert_element_before(OxmlElement("w:bidi"), "w:adjustRightInd", "w:snapToGrid", "w:spacing", "w:ind", "w:jc", "w:rPr")
        for r in p.runs:
            r.font.name, r.font.rtl = font, True
            r._r.rPr.rFonts.set(qn("w:cs"), font)
            if r.font.size:
                cs = OxmlElement("w:szCs")
                cs.set(qn("w:val"), str(int(r.font.size.pt * 2)))
                r._r.rPr.append(cs)
            if r.bold:
                r.font.cs_bold = True
    for t in d.tables:
        t._tbl.tblPr.append(OxmlElement("w:bidiVisual"))
    return d


AR = str.maketrans("0123456789,.", "٠١٢٣٤٥٦٧٨٩٬٫")


def ar(x, d=0):
    """A number in Arabic digits."""
    s = f"{abs(x):,.{d}f}".translate(AR)
    return f"({s})" if x < 0 else s


# ---- looks: every issuer has a letterhead and small print of its own, and notes by hand are no printed text
LOOKS = [("#0b3d5c", "Liberation Sans", "bar"), ("#7a1f2b", "Liberation Serif", "rule"), ("#1b5e3b", "Carlito", "box"), ("#333", "DejaVu Sans", "plain"), ("#4a3f8f", "Noto Sans", "bar"), ("#8a5a00", "Caladea", "rule"), ("#005a5b", "Bitstream Charter", "box")]


def paper(body, look, foot="", lang="en"):
    """The body with the issuer's head line, colours and foot. look: a number, or None for a plain page."""
    import re
    color, font, kind = LOOKS[look % len(LOOKS)]
    m = re.match(r"\s*<h1>(.*?)</h1>", body, re.S)
    name, rest = (m[1], body[m.end():]) if m else ("", body)
    side = "right" if lang == "ar" else "left"
    mark = "" if lang == "ar" else f"<span class=lg>{''.join(w[0] for w in re.sub('<.*?>', '', name).split() if w[0].isalnum())[:2].upper()}</span>"
    top = f"<div class='top {kind}'>{mark}<b>{name}</b></div>"
    css = (f"body{{font-family:'{font}',Amiri,sans-serif;font-size:{9.6 if font.startswith('DejaVu') else 10.4}pt}}.top{{font-size:17pt;margin:0 0 14pt;color:{color}}}.lg{{display:inline-block;background:{color};color:#fff;font-size:12pt;padding:5pt 7pt;margin-right:9pt;letter-spacing:1pt}}"
           f".bar{{border-bottom:3pt solid {color};padding-bottom:7pt}}.rule{{border-top:1pt solid {color};border-bottom:1pt solid {color};padding:7pt 0;text-align:center}}.box{{background:{color};color:#fff;padding:9pt 12pt}}.box .lg{{background:#fff;color:{color}}}"
           f"h2,h3{{color:{color};break-after:avoid}}th{{border-bottom-color:{color}}}.ft{{margin-top:26pt;border-top:.5pt solid #999;padding-top:5pt;font-size:7.4pt;color:#555;text-align:{side}}}")
    return f"<style>{css}</style>{top}{rest}" + (f"<div class=ft>{foot}</div>" if foot else "")


def hand(html, seed=1, arabic=False):
    """Writing by hand: letters (in Arabic whole words) that sit a little crooked."""
    import html as H
    import random
    import re
    r = random.Random(seed)

    def one(t, wide):
        return "".join(x if not x.strip() else f"<span style='display:inline-block;transform:rotate({r.uniform(-4, 4) * (.5 if wide else 1):.1f}deg) translateY({r.uniform(-1.3, 1.3):.1f}px) scale({r.uniform(.94, 1.07):.2f})'>{H.escape(x)}</span>" for x in (re.split(r"(\s+)", t) if wide else t))
    out = []
    for part in re.split(r"(<[^>]*>)", html):
        if part.startswith("<"):
            out.append(part)
            continue
        part = H.unescape(part)
        out.append(one(part, True) if arabic else "".join(w if not w.strip() else f"<span style='white-space:nowrap'>{one(w, False)}</span>" for w in re.split(r"(\s+)", part)))
    return f"<div style=\"font-family:{'KacstPen,Amiri' if arabic else 'Loma'};font-style:{'normal' if arabic else 'italic'};color:#1d2f6f;line-height:1.75\">" + "".join(out) + "</div>"
