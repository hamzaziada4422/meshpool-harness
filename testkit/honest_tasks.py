"""30 long, honest tasks, to see that no guard stops, tells off or ends a run that is getting somewhere (brief of PR 5,
"Done means"). Each is a case of testkit/finance_cases or a person of testkit/users: their own files, in a folder with a space
and Arabic letters in its name, and the steps a careful model takes with them. The steps go through the real Agent loop, the
real shell and meshpool's own office tools; a script in this file is the model, so nothing is paid and nothing made
here is a live result. The clock runs 45 seconds a step: a task of 50 steps is one of about 40 minutes for every guard.

    . testkit/swarm_env.sh
    python testkit/honest_tasks.py [--only WORD,WORD] [--loop desktop|full] [--show] [--out FILE.md]

A task passes when every step ran, the model was told nothing while it worked, and the turn ended with its answer.
app/tests/test_honest_tasks.py runs all of them, and next to them the runs that must end.
"""
from __future__ import annotations

import argparse
import contextlib
import csv
import json
import os
import re
import shutil
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [p for p in (str(HERE.parent / "app"), str(HERE)) if p not in sys.path]
STEP_S = 45                                      # what one step takes on the clock of the guards
FOLDER = "ملفات العمل 2026"
# not "its full text is already in this conversation": that is an answer, given once more in place of the same text
TOLD = re.compile(r"\[meshpool\](?! \S+(?: \S+){0,4} is unchanged since)|\bNot run\b|\bwas not run\b|^Skipped: |Tools are off|tools are off|unknown tool")
OFFICE = "mcp__meshpool-office__"


# ---- the steps: what a model asks for -----------------------------------------------------------------------------------------
def sh(cmd: str) -> tuple:
    return "bash", {"command": cmd}


def py(code: str) -> tuple:
    return sh("python3 - <<'PY'\n" + code.strip("\n") + "\nPY")


def tool(name: str, **args) -> tuple:
    return OFFICE + name, args


def q(name: str) -> str:
    return "'" + name + "'"


class Desk:
    """The person's folder, and the looks at the files in it. Each returns a list of steps."""

    def __init__(self, folder: Path):
        self.dir = folder

    def pages(self, pdf: str, how="pdftotext -layout -f {n} -l {n} {f} -", first=1, last=0) -> list:
        import pymupdf
        n = last or len(pymupdf.open(str(self.dir / pdf)))
        return [sh(how.format(n=i, f=q(pdf))) for i in range(first, n + 1)]

    def book(self, xlsx: str, rows: int = 10, values: bool = False, only: tuple = ()) -> list:
        """A workbook sheet by sheet, so many rows at a time, as formulas or as values."""
        import openpyxl
        out = []
        for ws in openpyxl.load_workbook(self.dir / xlsx):
            if only and ws.title not in only:
                continue
            for a in range(1, ws.max_row + 1, rows):
                at = f"A{a}:{openpyxl.utils.get_column_letter(min(ws.max_column, 14))}{min(a + rows - 1, ws.max_row)}"
                out.append(py(f"from openpyxl import load_workbook\nws = load_workbook({xlsx!r}, data_only={values})[{ws.title!r}]\n"
                              f"for r in ws['{at}']:\n    print([c.value for c in r])"))
        return out

    def cells(self, xlsx: str, sheet: str, refs) -> list:
        """One cell at a time, the way a weak model checks a figure."""
        return [py(f"from openpyxl import load_workbook\nprint(load_workbook({xlsx!r})[{sheet!r}]['{r}'].value)") for r in refs]

    def paragraphs(self, docx: str, k: int = 3) -> list:
        import docx as D
        n = len(D.Document(str(self.dir / docx)).paragraphs)
        return [py(f"from docx import Document\nfor p in Document({docx!r}).paragraphs[{a}:{a + k}]:\n    print(p.style.name, '|', p.text)")
                for a in range(0, n, k)]

    def tables(self, docx: str, rows: int = 5) -> list:
        import docx as D
        return [py(f"from docx import Document\nfor r in Document({docx!r}).tables[{i}].rows[{a}:{a + rows}]:\n    print([c.text for c in r.cells])")
                for i, t in enumerate(D.Document(str(self.dir / docx)).tables) for a in range(0, len(t.rows), rows)]

    def slides(self, pptx: str) -> list:
        import pptx as P
        n = len(P.Presentation(str(self.dir / pptx)).slides)
        return [py(f"from pptx import Presentation\nfor s in Presentation({pptx!r}).slides[{i}].shapes:\n"
                   "    print(s.shape_type, s.name, s.has_text_frame and s.text_frame.text)") for i in range(n)]

    def lines(self, name: str, k: int, last: int = 0) -> list:
        n = last or len((self.dir / name).read_bytes().splitlines())
        return [sh(f"sed -n '{a},{a + k - 1}p' {q(name)}") for a in range(1, n + 1, k)]

    def find(self, pdf: str, words) -> list:
        return [sh(f"pdftotext -layout {q(pdf)} - | grep -n -i -A1 {q(w)}") for w in words]

    def column(self, name: str, i: int, delimiter=",", skip=1, most=99) -> list:
        """What stands in one column of a list, each once, in its order."""
        with open(self.dir / name, encoding="utf-8-sig", errors="replace", newline="") as f:
            rows = [r for r in csv.reader(f, delimiter=delimiter)][skip:]
        return list(dict.fromkeys(r[i].strip() for r in rows if len(r) > i and r[i].strip()))[:most]


def make_book(name: str, rows: str, extra: str = "") -> tuple:
    """A workbook written by a script, with a formula at the foot of its second column."""
    return py(f"from openpyxl import Workbook\nwb = Workbook()\nws = wb.active\nws.title = 'Work'\nrows = {rows}\nfor r in rows:\n    ws.append(r)\n"
              f"ws.append(['Total', f'=SUM(B2:B{{len(rows)}})'])\n{extra}\nwb.save({name!r})\nprint(ws.max_row, 'rows written')")


def make_memo(name: str, paras: list, size: float = 10.5) -> tuple:
    return py(f"from docx import Document\nfrom docx.shared import Pt\nd = Document()\nd.styles['Normal'].font.size = Pt({size})\n"
              f"for t in {paras!r}:\n    d.add_paragraph(t)\nd.save({name!r})\nprint(sum(len(p.text.split()) for p in d.paragraphs), 'words')")


def make_slide(name: str, title: str, points: list) -> tuple:
    return py("from pptx import Presentation\nfrom pptx.util import Inches\np = Presentation()\ns = p.slides.add_slide(p.slide_layouts[5])\n"
              f"s.shapes.title.text = {title!r}\nb = s.shapes.add_textbox(Inches(1), Inches(2), Inches(8), Inches(4)).text_frame\n"
              f"for t in {points!r}:\n    b.add_paragraph().text = t\np.save({name!r})\nprint(len(s.shapes), 'shapes')")


def words_of(docx: str) -> tuple:
    return py(f"from docx import Document\nd = Document({docx!r})\nprint(sum(len(p.text.split()) for p in d.paragraphs), 'words,', len(d.paragraphs), 'paragraphs')")


# ---- the tasks ---------------------------------------------------------------------------------------------------------------------
@dataclass
class Task:
    id: str                                      # the case or the person
    lang: str
    ask: str
    steps: object                                # Desk -> the steps
    what: str                                    # the honest habit that looks like a loop
    profile: str = "work"
    before: tuple = ()                           # an earlier turn of the chat: (what was asked, steps)
    folder: str = field(default="", repr=False)

    def files(self) -> Path:
        for d in ("finance_cases", "users"):
            if (HERE / d / self.id / "files").is_dir():
                return HERE / d / self.id / "files"
        raise FileNotFoundError(self.id)


TASKS: list = []


def task(id: str, lang: str, ask: str, what: str, **kw):
    def add(fn):
        TASKS.append(Task(id, lang, ask, fn, what, **kw))
        return fn
    return add


@task("audit-list-australia", "en", "auditors sent their list, can u fill it in from our ledgers. in their word file, dont change their columns",
      "a ledger of 2,224 lines, 50 at a time")
def _(d):
    f, w = "GL_FY2026_export.csv", "Pemberton Lyle request list.docx"
    return [sh("ls -la"), *d.tables(w), *d.lines(f, 50), *d.pages("Activity statements FY26.pdf"), *d.book("Year end schedules FY26.xlsx", 14),
            *[py(f"from docx import Document\nd = Document({w!r})\nd.tables[0].rows[{i}].cells[-1].text = 'Attached, schedule {i}'\nd.save({w!r})")
              for i in range(1, 6)], *d.tables(w)]


@task("bakery-line", "en", "Board pack for Thursday. Should we buy the second line or renew with Copley? I need the model in Excel, a memo of two pages at most.",
      "one cell at a time, then a model built again five times and checked each time")
def _(d):
    v = "Volumes and costs.xlsx"
    build = [x for i in range(5) for x in (
        make_book("Second line model.xlsx", f"[['Year', 'Saving'], [2027, {410 + i}], [2028, {455 + i}], [2029, {490 + i}]]"),
        tool("recalc_and_read", path="Second line model.xlsx"),
        py("from openpyxl import load_workbook\nprint([c.value for c in load_workbook('Second line model.xlsx').active['B']])"))]
    return [sh("ls -la"), *d.paragraphs("Board brief.docx", 2), *d.tables("Board brief.docx"),
            *d.cells(v, "Volumes", [c + str(r) for r in range(3, 7) for c in "BCDE"]), *d.book(v, 7, only=("Line costs", "Copley invoices")), *build,
            *[make_memo("Board memo.docx", ["Buy the second line.", "It saves 455 a year from 2028. " * k]) for k in (9, 7, 5)], words_of("Board memo.docx")]


@task("board-pack-clinics-kenya", "en", "board pack for the 19th, october numbers. same as last time. joyces voice note has the rest",
      "last month's pack slide by slide, then the new one drawn again after each change")
def _(d):
    p, m = "Board pack Sep 2026.pptx", "Mgmt accounts Oct 2026.xlsx"
    new = "Board pack Oct 2026.pptx"
    change = [x for i in range(6) for x in (
        py(f"from pptx import Presentation\np = Presentation({(new if i else p)!r})\ns = p.slides[{i}]\n"
           f"[setattr(r, 'text', r.text.replace('Sep', 'Oct')) for x in s.shapes if x.has_text_frame for q in x.text_frame.paragraphs for r in q.runs]\np.save({new!r})"),
        py(f"from pptx import Presentation\nprint([x.text_frame.text for x in Presentation({new!r}).slides[{i}].shapes if x.has_text_frame])"))]
    return [sh("ls -la"), sh("cat *.txt"), sh("cat bed_days.csv"), *d.slides(p), *d.book(m, 4), *d.book(m, 6, values=True),
            *d.paragraphs("Thika theatre request.docx", 2), *d.tables("Thika theatre request.docx"), *change, *d.slides(p)[:3],
            sh(f"soffice --headless --convert-to pdf {q(new)} >/dev/null 2>&1; pdftoppm -r 40 -png 'Board pack Oct 2026.pdf' page; ls page*"),
            *[py(f"from PIL import Image\nim = Image.open('page-{i}.png').convert('L')\nprint(im.size, im.getbbox(), sum(im.histogram()[:128]))") for i in range(1, 7)]]


@task("budget-actual-dairy-egypt", "en", "oct actuals vs budget pls. ehab wants ONE slide with the bridge, not more than 5 reasons on it, plus the excel behind. notes from the heads attached",
      "the trial balance account by account, the same command with another number")
def _(d):
    t, b = "TB_2026_10_movement.csv", "Budget 2026 v4 FINAL.xlsx"
    return [sh("ls -la"), sh("cat 'notes from the heads.txt'"), *[sh(f"grep '^{a};' {t}") for a in d.column(t, 0, ";")], *d.book(b, 5),
            *d.book("Production report October.xlsx", 5), make_book("Oct bridge.xlsx", "[['Reason', 'EGP m'], ['Volume', -9.1], ['Price', 6.4], ['Freight', -3.1]]"),
            tool("recalc_and_read", path="Oct bridge.xlsx"),
            *[make_slide("Bridge Oct.pptx", "October is 5.8m below budget", ["Volume", "Price", "Freight of September", "Marketing later", "Power"][:k]) for k in (5, 4, 5)]]


@task("check-contrat-frais", "fr", "Bonjour, compare les deux versions du tableau des frais stp (v1 de mars, v2 recue hier en scan). Julien dit qu on économise 6%, c'est vrai ?",
      "15 words looked for in a contract that has most of them nowhere; a scan looked at piece by piece")
def _(d):
    c, s = "Contrat encaissement Payrelle - v1 mars.docx", "scan_annexe tarifaire v2.pdf"
    miss = ["résiliation", "indexation", "pénalité", "minimum garanti", "plafond", "exclusivité", "préavis", "litige", "rétrofacturation",
            "American Express", "change", "location", "maintenance", "Luxembourg", "audit"]
    return [sh("ls -la"), sh("cat 'mail Payrelle.txt'"), *d.paragraphs(c, 1), *d.tables(c, 2), sh("python3 -c \"from docx import Document; "
            f"d = Document('{c}'); open('contrat.txt', 'w').write('\\n'.join(p.text for p in d.paragraphs))\""),
            *[sh(f"grep -n -i {q(w)} contrat.txt") for w in miss],
            sh(f"pdftoppm -r 150 -png {q(s)} scan && ls scan*"),
            *[py(f"from PIL import Image\nim = Image.open('scan-1.png')\nw, h = im.size\nim.crop((0, h * {i} // 10, w, h * {i + 1} // 10)).save('bande-{i}.png')\nprint({i}, 'ok')") for i in range(10)],
            *d.lines("volumes cartes 12 mois.csv", 4), make_book("Comparaison frais.xlsx", "[['Ligne', 'Ecart'], ['Visa', -0.02], ['Mastercard', -0.01]]"),
            tool("recalc_and_read", path="Comparaison frais.xlsx")]


@task("check-memo-against-model", "en", "Does this memo match its model? tell me every place where it doesnt, then fix the memo, it stays on one page. Dont touch the model",
      "back and forth between the memo and the model, 22 times")
def _(d):
    m, x = "Aelia Lines credit memo - for signature.docx", "Aelia_Lines_model_v7.xlsx"
    look = d.paragraphs(m, 1)
    row = [py(f"from openpyxl import load_workbook\nb = load_workbook({x!r})\nprint([c.value for c in b['{s}'][{r}]])") for s in ("Base", "Downside") for r in range(4, 15)]
    return [sh("ls -la"), *[s for pair in zip(look, row) for s in pair], *d.tables(m, 4), *d.book(x, 15, only=("Assumptions", "Changes")),
            *[py(f"from docx import Document\nd = Document({m!r})\nd.paragraphs[{i}].text = d.paragraphs[{i}].text.replace('4.2x', '4.4x')\nd.save('Aelia memo corrected.docx')") for i in (5, 9)],
            words_of("Aelia memo corrected.docx")]


@task("check-model-mistakes", "en", "find the mistakes in this model. dont change anything. one page: cell, whats wrong, how much it matters",
      "every formula row of a model, then the values, then the cells in doubt once more")
def _(d):
    m = "Rio Claro Roasters - valuation model v9 (send).xlsx"
    row = [py(f"from openpyxl import load_workbook\nws = load_workbook({m!r})['Model']\nprint({r}, [c.value for c in ws[{r}]])") for r in range(4, 41)]
    return [*d.book(m, 14, only=("Inputs", "Notes", "Checks")), *row, *d.book(m, 9, only=("Valuation",)), *d.book(m, 20, values=True, only=("Model", "Valuation")),
            *d.cells(m, "Model", ["D14", "E14", "H21", "F30", "G33"]), *d.cells(m, "Valuation", ["C7", "C9", "C12"]),
            make_memo("Mistakes in v9.docx", ["Model!H21: the sum leaves out a row."] * 6)]


@task("credit-arabic-spread", "ar", "محتاج تفرد القوايم دي على نموذج البنك المرفق، ومعاها صفحة واحدة بالعربي فيها النسب ورأيك: الشركة تعدي الحدود الدنيا ولا لأ؟",
      "photos of statements, strip by strip, and a template filled in row by row")
def _(d):
    pics = sorted(p.name for p in d.dir.glob("*.jpeg"))
    t, out = "Spreading template CR-14.xlsx", "السدرة - القوائم.xlsx"
    return [sh("ls -la"), *d.book(t, 9), *[py(f"from PIL import Image\nim = Image.open({p!r})\nw, h = im.size\nc = im.crop((0, h * {i} // 5, w, h * {i + 1} // 5))\n"
                                             f"c.save('قطعة-{k}-{i}.png')\nprint({k}, {i}, c.size, c.convert('L').resize((4, 4)).tobytes().hex())")
                                          for k, p in enumerate(pics) for i in range(5)],
            *[py(f"from openpyxl import load_workbook\nb = load_workbook({(out if r > 5 else t)!r})\nb['Spread']['B{r}'] = {r * 1300}\nb.save({out!r})") for r in range(5, 21)],
            tool("recalc_and_read", path=out), make_memo("الرأي الائتماني.docx", ["الشركة تعدي الحدود الدنيا.", "نسبة التداول ١٫٤ مرة."])]


@task("credit-covenant-reset", "en", "Larkhill, see grahams voice note for what he wants. draft cert, letter and the SFA definitions attached",
      "20 defined terms looked up one by one in one agreement, and its page read again three times")
def _(d):
    p, c = "Larkhill SFA - definitions extract.pdf", "Compliance cert Sep26 DRAFT.xlsx"
    terms = ["Adjusted EBITDA", "Borrowings", "Cash", "Exceptional", "Relevant Period", "Leverage", "Test Date", "Acquisition", "Synergies", "Lease",
             "Quarter Date", "Finance Charges", "Cashflow Cover", "Majority Lenders", "Equity Cure", "Pro forma", "cap", "Auditors", "IFRS", "Compliance Certificate"]
    page = d.pages(p)
    return [sh("cat 'voice note transcript.txt'"), *page, *d.book(c, 8), *d.find(p, terms[:10]), *d.pages(p, "pdftotext -f {n} -l {n} {f} -"),
            *d.find(p, terms[10:]), *d.paragraphs("Larkhill amendment request.docx", 3), *d.tables("Larkhill amendment request.docx"),
            make_book("Compliance cert Sep26.xlsx", "[['Line', 'GBP m'], ['EBITDA', 14.2], ['Exceptional', 1.1]]"), tool("recalc_and_read", path="Compliance cert Sep26.xlsx"),
            *d.pages(p, "pdftotext -raw -f {n} -l {n} {f} -"),
            *[make_memo("Larkhill letter.docx", ["Dear lenders,", "We ask for 4.75x until March. " * k]) for k in (6, 4)], words_of("Larkhill letter.docx")]


@task("credit-tank-wagons", "en", "Need the committee paper on Orlik and the model behind it. The length they allow is in the term sheet. Look at every fourth wagon by itself, against the policy.",
      "80 wagons one by one: the answers differ only in their numbers")
def _(d):
    w = "Wagon valuation 30Sep25.xlsx"
    return [*d.pages("Credit policy - asset finance p3.pdf"), *d.pages("Lease summary Brandau (Counsel).pdf"), sh("cat 'RE RE Orlik costs.txt'"),
            *d.paragraphs("Orlik_TermSheet_v4.docx", 4), *d.tables("Orlik_TermSheet_v4.docx", 6), *d.book(w, 11, only=("Summary",)),
            *[py(f"from openpyxl import load_workbook\nws = load_workbook({w!r}, read_only=True)['Fleet']\n"
                 f"for r in ws.iter_rows(min_row={r}, max_row={r}, values_only=True):\n    print(r)") for r in range(5, 325, 4)],
            make_book("Orlik model.xlsx", "[['Year', 'Debt'], [2027, 21.0], [2028, 18.5]]"), tool("recalc_and_read", path="Orlik model.xlsx"),
            make_memo("Orlik paper.docx", ["Approve, 18.0m at 62% of value."] * 5)]


@task("month-end-rec-payments", "en", "1310 for november doesnt tie. can you do the rec, same layout as october. just the numbers, no story",
      "two exports of 5,700 lines, day by day, both sides", profile="code")
def _(d):
    g, p = "grootboek_1310_nov2026.csv", "payment_provider_2026-11.csv"
    day = [x for n in range(1, 31) for x in (
        sh(f"grep '^{n:02d}-11-2026' {g} | awk -F';' '{{gsub(/\\./, \"\", $4); sub(/,/, \".\", $4); s += $4}} END {{print NR, s}}'"),
        sh(f"grep '^2026-11-{n:02d}' {p} | grep ',charge,' | awk -F, '{{s += $4}} END {{print NR, s}}'"))]
    return [sh("ls -la"), sh(f"head -4 {g}; head -4 {p}"), *d.book("Rec 1310 October 2026.xlsx", 6), *day,
            sh(f"cut -d, -f2 {p} | sort | uniq -c"), make_book("Rec 1310 November 2026.xlsx", "[['Item', 'EUR'], ['Late payout', 1210.4], ['Fees', -88.1]]"),
            tool("recalc_and_read", path="Rec 1310 November 2026.xlsx")]


@task("headcount-plan-india", "en", "need the FY28 headcount plan for meera. everything is attached, limits are in the photo. one side A4 + excel. pls say clearly what is over",
      "the staff list read in slices, then each department and grade counted on its own")
def _(d):
    f = "HRIS_extract_31Dec2026.csv"
    deps = d.column(f, 1)
    return [sh("cat 'rules for the plan (mail from Meera).txt'"), *d.lines(f, 25), *[sh(f"grep -c ',{x},' {f}") for x in deps],
            *[sh(f"grep ',{x},' {f} | grep -v Active | cut -d, -f1,3,6,7") for x in deps], *[sh(f"grep -c ',G{n},' {f}") for n in range(1, 7)],
            *d.book("Hiring requests FY28.xlsx", 4), make_book("FY28 headcount.xlsx", "[['Team', 'Heads'], ['Food lab', 41], ['Stores', 118]]"),
            tool("recalc_and_read", path="FY28 headcount.xlsx"), make_memo("FY28 headcount.docx", ["Two teams are over their limit."] * 4)]


@task("operations-report-bottler-chile", "en", "november report for carolina, her mail + the 3 files. max is in the mail",
      "stops of a line in minutes and seconds: every answer reports how long something took")
def _(d):
    p = "paradas_nov.xlsx"
    stop = [py(f"from openpyxl import load_workbook\nws = load_workbook({p!r})['Paradas']\nfor r in ws.iter_rows(min_row={a}, max_row={a + 4}, values_only=True):\n"
               f"    print(r[0], r[1], r[3], 'stopped', len(str(r[4])) * 60 + {a} % 60, 's')") for a in range(2, 152, 5)]
    return [sh("cat 'mail from Carolina.txt'"), *stop, *d.book(p, 4, only=("Notas",)), *d.book("produccion_nov.xlsx", 32), *d.lines("calidad_rechazo_nov.csv", 45),
            make_book("OEE November.xlsx", "[['Line', 'OEE'], ['L1', 0.71], ['L2', 0.58], ['L3', 0.77]]"), tool("recalc_and_read", path="OEE November.xlsx"),
            *[make_memo("November report.docx", ["Line 2 loses 61 hours to its labeller. " * k]) for k in (20, 14)]]


@task("legal-memo-linen-uk", "en", "anna needs this memo by friday. her mail says what and how long. the scan is the amendment i think",
      "a memo cut to its limit in ten small rounds, its words counted after each")
def _(d):
    a = "Brightfold agreement 2024 (extract).pdf"
    cut = [x for n in range(20, 10, -1) for x in (make_memo("Brightfold memo.docx", ["1. Short answer: yes, from 1 May.", "2. Clause 7.2 needs notice in writing. " * n]),
                                                  words_of("Brightfold memo.docx"))]
    return [sh("cat 'email thread.txt'"), *d.pages(a), *d.find(a, ["notice", "price", "minimum", "terminat", "set-off", "late", "credit", "govern", "assign", "variation"]),
            *[sh(f"pdftotext -layout {q(a)} - | sed -n '{i},{i + 9}p'") for i in range(1, 60, 10)],
            *d.book("Brightfold deliveries 2026.xlsx", 5), *d.pages(a, "pdftotext -raw -f {n} -l {n} {f} -"), *cut]


@task("sector-page-gulf-cement", "ar", "السلام عليكم، محتاج صفحة قطاع الاسمنت لاجتماع الصباح. صفحة وحدة بس، جدول ورسم واحد، والخلاصة فوق. الاسعار اقفال امس 3 ديسمبر",
      "one company after another from an Arabic workbook, then a page made again until it is one page")
def _(d):
    f, b = "closing_prices.csv", "بيانات القطاع.xlsx"
    firms = d.column(f, 1)
    row = [py(f"from openpyxl import load_workbook\nprint([c.value for c in load_workbook({b!r})['البيانات'][{r}]])") for r in range(1, 12)]
    return [sh("ls -la"), *row, *d.book(b, 2, only=("أسعار الصرف", "قديم")), *d.pages("نشرة المبيعات أكتوبر 2026.pdf"), *[sh(f"grep ',{x},' {f} | tail -3") for x in firms],
            *[sh(f"grep ',{x},' {f} | cut -d, -f4 | sort -n | sed -n '1p;$p'") for x in firms],
            *[x for n in (22, 16, 11, 8, 6) for x in (make_memo("صفحة الأسمنت.docx", ["الخلاصة: الأسعار مستقرة. " * n], 9 + n / 11),
                                                   tool("convert_document", path="صفحة الأسمنت.docx", to="pdf"), sh("pdfinfo 'صفحة الأسمنت.pdf' | grep Pages"))]]


@task("grant-water-ghana", "en", "can you fill in the halden form? closing is end of january. abenas notes are messy sorry. dont go over the word limits, their system cuts it",
      "a form filled in answer by answer and read back after each")
def _(d):
    f, out = "Halden application form 2027.docx", "Halden application 2027 filled.docx"
    fill = [x for i in range(12) for x in (
        py(f"from docx import Document\nd = Document({(out if i else f)!r})\nd.paragraphs[{i + 4}].add_run(' ' + 'The six villages lose water each dry season. ' * {i % 4 + 1})\nd.save({out!r})"),
        py(f"from docx import Document\nt = Document({out!r}).paragraphs[{i + 4}].text\nprint(len(t.split()), 'words:', t[:80])"))]
    return [sh("cat 'notes from the field, Abena.txt'"), sh("cat villages.csv"), *d.pages("Halden guidance for applicants 2027.pdf"), *d.paragraphs(f, 3), *d.tables(f, 6),
            *d.book("costs six villages.xlsx", 5), *fill]


@task("new-quarter-retail-canada", "en", "pls roll q3 into priyas model, dans note + the report attached. he needs the covenant number for the bank tmrw",
      "19 rows typed into somebody's model one by one, each recalculated and looked at")
def _(d):
    m, out = "Tamarack_model_PR_v7.xlsx", "Tamarack_model_PR_v8.xlsx"
    roll = [x for r in range(5, 14) for x in (
        py(f"from openpyxl import load_workbook\nb = load_workbook({(out if r > 5 else m)!r})\nb['Inputs']['L{r}'] = {r * 977}\nb.save({out!r})"),
        tool("recalc_and_read", path=out, sheet="Model"),
        py(f"from openpyxl import load_workbook\nprint([c.value for c in load_workbook({out!r})['Inputs'][{r}]])"))]
    return [sh("cat 'message from Dan.txt'"), *d.pages("Q3_FY27_management_report.pdf"), *d.book(m, 5), *d.book(m, 7, values=True, only=("Model",)), *roll]


@task("equity-lbo-software", "en", "Can you do what Henrik asks for in the brief. Everything we have is attached",
      "40 runs of one script with other prices and debt: a table worked out cell by cell")
def _(d):
    x = "Project Tern financials.xlsx"
    script = sh("cat > irr.py <<'EOF'\nimport sys\nfrom openpyxl import load_workbook\nws = load_workbook('Project Tern financials.xlsx')['P&L']\nmult, debt = float(sys.argv[1]), float(sys.argv[2])\n"
                "ebitda = sum(ws.cell(r, 5).value for r in (4, 5, 7, 8, 9, 10))\nprice = mult * ebitda\neq = price - debt * ebitda\nout = mult * ebitda * 1.6 - debt * ebitda * .5\n"
                "print('Entry', mult, 'x, debt', debt, 'x: price', round(price, 1), 'equity', round(eq, 1), 'exit', round(out, 1), 'IRR', round((out / eq) ** .2 - 1, 4), 'MOIC', round(out / eq, 2))\nEOF")
    grid = [sh(f"python3 irr.py {m} {b}") for m in (9, 10, 11, 12, 13, 14, 15, 16) for b in (3, 3.5, 4, 4.5, 5)]
    return [*d.pages("Tern - brief for the team.pdf"), sh("cat 'fwd Project Tern.txt'"), *d.book(x, 8), script, *grid,
            make_book("Tern LBO.xlsx", "[['Entry', 'IRR'], [10, 0.24], [12, 0.19]]"), tool("recalc_and_read", path="Tern LBO.xlsx")]


@task("fx-hedging-south-africa", "en", "fx committee tmrw. what do we need to trade? policy + forecast + our forwards + banks quote attached. one pager for them (limit is in the policy)",
      "twelve months of two currencies, one month at a time, and the policy read again before each part")
def _(d):
    f, p = "FX forecast Nov26.xlsx", "Treasury policy extract.docx"
    month = [py(f"from openpyxl import load_workbook\nws = load_workbook({f!r})['Exposure Dec26-Nov27']\nprint([ws.cell(r, {c}).value for r in range(1, 10)])") for c in range(2, 15)]
    fwd = [sh(f"sed -n '{i}p' forwards_bank_portal.csv") for i in range(1, 14)]
    return [*d.paragraphs(p, 2), *d.tables(p), *month, *d.paragraphs(p, 4), *fwd, sh("cat 'quote from the bank.txt'"), *d.book(f, 5, values=True),
            make_book("Hedge need.xlsx", "[['Month', 'USD k'], ['Dec', 410], ['Jan', 385]]"), tool("recalc_and_read", path="Hedge need.xlsx"),
            *[make_memo("FX one pager.docx", ["Buy USD 2.4m forward. " * k]) for k in (30, 22)], words_of("FX one pager.docx")]


@task("deal-captable-waterfall", "en", "2 term sheets for our B. which one do we take?? just the numbers in excel (cap table after each + what Diego and I get if we sell at 15 to 200)",
      "two term sheets side by side, then a one-line sum for 38 exit prices")
def _(d):
    a, b = "Blackthorn - Series B TS (clean).docx", "TS Meridian Series B.docx"
    turn = [s for pair in zip(d.tables(a, 1), d.tables(b, 1)) for s in pair]
    return [sh("ls -la"), *turn, *d.paragraphs(a, 2), *d.paragraphs(b, 2), *d.book("Cap_table_v12_FINAL(2).xlsx", 6),
            *[sh(f"python3 -c \"e={e}; pref=12.5; left=max(0, e-pref); print('exit', e, 'pref', min(e, pref), 'Diego', round(left*.31, 3), 'me', round(left*.27, 3), 'pool', round(left*.1, 3), 'B', round(left*.2, 3))\"")
              for e in range(15, 205, 5)], make_book("Series B compared.xlsx", "[['Exit', 'Founders'], [50, 21.7], [100, 50.7]]")]


@task("treasury-couverture-change", "fr", "Il me faut la proposition de couverture pour le DF, S1 2027. la politique, les achats, les termes en cours et la photo des cotations sont joints",
      "a script tried and written again eight times, always with the same long top")
def _(d):
    x, p = "Achats import S1 2027.xlsx", "Politique de change (validée 2025).docx"
    top = ("from openpyxl import Workbook\nfrom openpyxl.styles import Font, PatternFill, Alignment, Border, Side\nfrom openpyxl.utils import get_column_letter\n\n"
           "BLUE = Font(name='Arial', size=10, color='0000FF')\nBLACK = Font(name='Arial', size=10)\nHEAD = Font(name='Arial', size=10, bold=True, color='FFFFFF')\n"
           "FILL = PatternFill('solid', fgColor='1F3864')\nLINE = Border(bottom=Side(style='thin', color='999999'))\nMOIS = ['janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin']\n\n\n"
           "def put(ws, ref, v, font=BLACK, fmt='#,##0;(#,##0);-'):\n    c = ws[ref]\n    c.value, c.font, c.number_format, c.border = v, font, fmt, LINE\n    return c\n\n\n"
           "def head(ws, labels):\n    for i, t in enumerate(labels, 1):\n        c = ws.cell(1, i, t)\n        c.font, c.fill, c.alignment = HEAD, FILL, Alignment(horizontal='center')\n"
           "        ws.column_dimensions[get_column_letter(i)].width = 14\n\n\n" + "# Règles : bleu = saisie, noir = formule, une ligne par mois, montants en milliers d'USD.\n" * 14)
    draft = [x_ for n in range(8) for x_ in (
        sh("cat > couverture.py <<'EOF'\n" + top + f"wb = Workbook()\nws = wb.active\nhead(ws, ['Mois', 'Achats', 'Couvert', 'A couvrir'])\nfor i, m in enumerate(MOIS[:{n % 6 + 1}], 2):\n"
           "    put(ws, f'A{i}', m)\n    put(ws, f'B{i}', 400 + i, BLUE)\n    put(ws, f'C{i}', 150, BLUE)\n    put(ws, f'D{i}', f'=B{i}-C{i}')\n"
           f"print(ws.max_row, 'lignes')\n{'wb.save(chr(67) + chr(111) + chr(117) + chr(118) + chr(46) + chr(120) + chr(108) + chr(115) + chr(120))' if n > 4 else '# essai'}\nEOF\npython3 couverture.py"),
        sh("ls -la *.xlsx | wc -l"))][:15]
    return [sh("ls -la"), *d.paragraphs(p, 2), *d.book(x, 4), *d.lines("couvertures_en_cours_0412.csv", 2), *d.cells(x, "Réceptions", [c + r for r in "345" for c in "BCDE"]), *draft,
            make_memo("Proposition de couverture.docx", ["Couvrir 62 % des achats du semestre."] * 5)]


@task("andrew-auditor", "en", "Please compare the ten sales invoices of September with the ledger and with the day of delivery, fill in workpaper C-12 and write a short memo like last year's.",
      "ten invoices with one lay-out: page, ledger line, workpaper row, one after another")
def _(d):
    inv, w = "Invoice copies, sample of ten.pdf", "Workpaper C-12 sales cut-off.xlsx"
    out = "Workpaper C-12 filled.xlsx"
    each = [x for n, page in enumerate(d.pages(inv), 1) for x in (
        page, sh(f"sed -n '{n + 2}p' 'sales ledger September.csv'"),
        py(f"from openpyxl import load_workbook\nb = load_workbook({(out if n > 1 else w)!r})\nb.active.cell({n + 3}, 7).value = 'Agreed'\nb.save({out!r})"),
        py(f"from openpyxl import load_workbook\nprint([c.value for c in load_workbook({out!r}).active[{n + 3}]])"))]
    return [sh("ls -la"), *d.book(w, 7), *d.paragraphs("Memo C-12 last year.docx", 2), *each, make_memo("Memo C-12.docx", ["Two of ten invoices are in the wrong year."] * 4)]


@task("r1-salma-payroll", "ar", "السلام عليكم، عندي ستة موظفين آخر يوم لهم ٣١ ديسمبر وأحتاج مستحقاتهم، نهاية الخدمة والإجازات، في ملف واحد يراجعه مديري سطر سطر",
      "an Arabic rule book searched article by article; each person's sum checked twice")
def _(d):
    r, w = "لائحة العمل الداخلية.pdf", "المغادرون ديسمبر 2026.xlsx"
    person = [py(f"from openpyxl import load_workbook\nprint([c.value for c in load_workbook({w!r}).active[{i}]])") for i in range(1, 9)]
    sums = [sh(f"python3 -c \"w={8000 + i * 350}; y={3 + i}; print('الموظف {i}', 'أول خمس', round(min(y,5)*w/2,2), 'بعدها', round(max(0,y-5)*w,2), 'إجازة', round(w/30*{7 + i},2))\"") for i in range(1, 7)]
    twice = [sh(f"python3 -c \"w={8000 + i * 350}; y={3 + i}; t=min(y,5)*w/2+max(0,y-5)*w+w/30*{7 + i}; print('مجموع {i}:', round(t,2))\"") for i in range(1, 7)]
    return [sh("ls -la"), sh("cat *.eml | head -40"), *d.pages(r), *d.find(r, ["مادة", "إجازة", "استقالة", "سنوات", "الأجر", "المكافأة", "إشعار", "فصل", "بدل", "السكن"]), *person,
            *d.book("حاسبة نهاية الخدمة - قديمة.xlsx", 3), *sums, *twice, *d.pages(r, "pdftotext -raw -f {n} -l {n} {f} -"),
            make_book("مستحقات نهاية الخدمة.xlsx", "[['الموظف', 'المبلغ'], ['١', 31200], ['٢', 28750]]"), tool("recalc_and_read", path="مستحقات نهاية الخدمة.xlsx"),
            *[make_memo(f"خطاب الموظف {i}.docx", [f"مستحقاتك {28000 + i * 911} ريال."]) for i in range(1, 7)]]


@task("r12-bernadette-debt-advice", "en", "right, I've a family coming in at four and I need a plan they can live with. their list, the letters and our guide are all there",
      "three scanned letters looked at in strips and at two sizes; a guide gone through point by point")
def _(d):
    g = "How we make a plan.docx"
    strips = [py(f"from PIL import Image\nim = Image.open('letter-{p}.png')\nw, h = im.size\nc = im.crop((0, h * {i} // 6, w, h * {i + 1} // 6))\nc.save('strip-{p}-{i}.png')\nprint('letter {p}, strip {i}:', sum(c.convert('L').histogram()[:128]), 'dark')")
              for p in range(1, 4) for i in range(6)]
    return [sh("ls -la"), sh("pdftoppm -r 100 -png letters.pdf letter; ls letter*"), *strips, *[sh(f"pdftoppm -r 220 -f {p} -l {p} -png letters.pdf big; ls -la big-{p}.png") for p in range(1, 4)],
            *d.paragraphs(g, 1), *d.book("Mulgrew debts.xlsx", 3), make_book("Mulgrew plan.xlsx", "[['Who', 'A month'], ['Rent', 40], ['Power', 15]]"),
            tool("recalc_and_read", path="Mulgrew plan.xlsx"), *[make_memo("Your plan.docx", ["You have 61 pounds left over each month. " * k]) for k in (12, 9)], words_of("Your plan.docx")]


@task("priya-model-check", "en", "Before Monday I want to know if Jamie's model can be used. Every mistake in it please, with the cell, what it should be and how much it changes the result. Then a corrected copy.",
      "every cell of a small model, one by one, and one of the findings proved again")
def _(d):
    m, out = "OVDG_model_JT_v3.xlsx", "OVDG_model_corrected.xlsx"
    return [sh("cat 'jt handover.txt'"), *d.paragraphs("OVDG terms.docx", 1), *d.book(m, 6, only=("Inputs", "Checks")), *d.cells(m, "Model", [c + str(r) for r in range(2, 12) for c in "BCD"]),
            *d.book(m, 6, values=True, only=("Model",)), *d.cells(m, "Inputs", ["B9", "B10", "B11"]),
            *[py(f"from openpyxl import load_workbook\nb = load_workbook({(out if i else m)!r})\nprint(b['Model']['C{4 + i}'].value)\nb['Model']['C{4 + i}'] = '=SUM(Inputs!C3:C9)'\nb.save({out!r})") for i in range(3)],
            tool("recalc_and_read", path=out)]


@task("yousef-family-office", "ar", "طيب والترجمة؟ راجعها كلمة كلمة لو سمحت", "a vague follow-up: the letter read again beside its translation, piece by piece",
      before=("مساء الخير، أحتاج مذكرة قصيرة للوالد عن خطاب الصندوق، مثل مذكرة الربع الماضي", lambda d: [
          *d.pages("Calder Point Fund III - Q3 letter.pdf"), *d.paragraphs("مذكرة الربع الثاني.docx", 2), make_memo("مذكرة الربع الثالث.docx", ["علينا دفعة قبل ١٥ يناير."] * 4)]))
def _(d):
    f, t = "Calder Point Fund III - Q3 letter.pdf", "ترجمة خطاب الصندوق.docx"
    part = [sh(f"pdftotext -layout {q(f)} - | sed -n '{a},{a + 3}p'") for a in range(1, 70, 4)]
    tr = [x for i in range(12) for x in (
        py(("from docx import Document\n" + (f"d = Document({t!r})\n" if i else "d = Document()\n")) + f"d.add_paragraph('الفقرة {i + 1}: يطلب الصندوق دفعة قدرها {i * 40 + 120} ألف دولار.')\nd.save({t!r})"),
        py(f"from docx import Document\nprint(Document({t!r}).paragraphs[{i}].text)"))]
    return [*d.pages(f), *part, *tr, *d.pages(f, "pdftotext -raw -f {n} -l {n} {f} -"), words_of(t)]


@task("r4-maryse-copropriete", "fr", "Bonjour, je dois répartir les charges de l'immeuble entre les huit copropriétaires, avec une lettre pour chacun comme celle de l'an dernier. Merci.",
      "house rules read article by article, eight letters with almost the same words")
def _(d):
    r, x = "Règlement de copropriété.pdf", "Dépenses 2026.xlsx"
    lots = range(1, 9)
    return [sh("ls -la"), *d.pages(r), *[sh(f"pdftotext {q(r)} - | grep -i -A3 'article {i}\\b'") for i in range(1, 13)], *d.book(x, 5), *d.paragraphs("Décompte 2025 lot 5.docx", 2),
            *[sh(f"python3 -c \"t={i * 37 + 81}; print('Lot {i}', 'eau', round(t*3.9,2), 'ascenseur', round(t*1.7,2), 'toiture', round(t*2.2,2), 'total', round(t*7.8,2))\"") for i in lots],
            make_book("Répartition 2026.xlsx", "[['Lot', 'EUR'], [1, 921.6], [2, 1210.2]]"), tool("recalc_and_read", path="Répartition 2026.xlsx"),
            *[x_ for i in lots for x_ in (make_memo(f"Lettre lot {i}.docx", ["Bonjour,", f"Votre part de 2026 est de {i * 288.6 + 631:.2f} euros.", "Merci."]), words_of(f"Lettre lot {i}.docx"))]]


@task("sophie-restructuring", "fr", "Le tribunal veut mon avis : le plan de Lambrecourt ou la faillite ? Rapport de cinq pages maximum avec tableaux, plus six diapositives pour lundi midi.",
      "six slides made one after another, each read back, and three files held against each other")
def _(d):
    r, x, p = "Rapport situation active et passive.pdf", "Plan du gérant v5.xlsx", "Créanciers.pptx"
    deck = [y for i in range(6) for y in (
        py("from pptx import Presentation\n" + (f"p = Presentation({p!r})\n" if i else "p = Presentation()\n") + f"s = p.slides.add_slide(p.slide_layouts[1])\ns.shapes.title.text = 'Point {i + 1}'\n"
           f"s.placeholders[1].text = 'Les créanciers reçoivent {31 + i} % avec le plan'\np.save({p!r})"),
        py(f"from pptx import Presentation\nprint([s.text_frame.text for s in Presentation({p!r}).slides[{i}].shapes])"))]
    cross = [y for w in ("créanciers", "stock", "ONSS", "ligne 2", "banque", "salaires", "fisc", "loyer", "garantie") for y in (
        sh(f"pdftotext -layout {q(r)} - | grep -n -i '{w}'"), py(f"from pptx import Presentation\nprint([i for i, s in enumerate(Presentation({p!r}).slides) for h in s.shapes if '{w}' in h.text_frame.text])"))]
    return [sh("cat *.eml | head -40"), *d.pages(r), *d.book(x, 3), *d.book(x, 5, values=True), make_memo("Rapport au tribunal.docx", ["Le plan ne finance pas la ligne 2."] * 12), *deck, *cross,
            *d.pages(r, "pdftotext -raw -f {n} -l {n} {f} -"), *[make_memo("Rapport au tribunal.docx", ["Le plan ne finance pas la ligne 2."] * k) for k in (11, 10)], words_of("Rapport au tribunal.docx")]


@task("r10-zadie-shop-margins", "en", "heyy so which of my products actually makes money after ads??",
      "300 orders read to the end, then sums per product with a new filter each time", profile="code")
def _(d):
    f = "orders_export_nov.csv"
    return [sh(f"head -3 {f}; cat ads_november.csv"), *d.lines(f, 15), *d.book("costs per piece.xlsx", 3),
            *[sh(f"grep -c '2026-11-{n:02d}' {f}") for n in range(1, 31)], make_book("What november made.xlsx", "[['Product', 'GBP'], ['Rain coat', 2110], ['Bandana', -96]]"),
            tool("recalc_and_read", path="What november made.xlsx")]


@task("tarek-fpna", "ar", "صباح الفل، عايز جدول مبيعات الفروع قصاد الـ budget عشان أبعته في إيميل، ولو سموحة وحشة قولي ليه",
      "a follow-up in half Arabic, half English; names with spaces written in three ways")
def _(d):
    f, b = "مبيعات نوفمبر.csv", "موازنة الفروع 2026.xlsx"
    e = f.replace(" ", "\\ ")
    return [sh("ls -la"), *d.lines(f, 4), *[sh(f"grep -n '{x}' {e} | tail -4") for x in d.column(f, 0, skip=1, most=12)], *[sh(f"grep -c '{x}' \"{f}\"") for x in d.column(f, 1, skip=1, most=12)],
            *[py(f"from openpyxl import load_workbook\nprint([c.value for c in load_workbook({b!r}).active[{i}]])") for i in range(1, 13)],
            make_book("مبيعات الفروع مقابل الموازنة.xlsx", "[['الفرع', 'الفرق'], ['سموحة', -212], ['المعادي', 88]]"), tool("recalc_and_read", path="مبيعات الفروع مقابل الموازنة.xlsx"),
            *[make_slide("مبيعات الفروع.pptx", "سموحة أقل من الموازنة", ["المرتجعات", "إقفال يومين"][:k]) for k in (1, 2)]]


# ---- the run -----------------------------------------------------------------------------------------------------------------------
class Office:
    """meshpool's own office tools, called in this process."""
    last_images = None
    chat = ""

    def __init__(self, folder):
        from meshpool_harness.agent import office_mcp_server as O
        self.O, self.dir = O, folder

    def schemas(self):
        return [{"type": "function", "function": {"name": OFFICE + n, "description": t[1], "parameters": {"type": "object", "properties": t[2]}}}
                for n, t in self.O.TOOLS.items()]

    def has(self, name):
        return name.startswith("mcp__")

    def coerce(self, name, args):
        return args

    def call(self, name, args):
        old = os.environ.get("MESHPOOL_PROJECT")
        os.environ["MESHPOOL_PROJECT"] = str(self.dir)
        try:
            out = self.O.TOOLS[name.rsplit("__", 1)[-1]][0](**{k: v for k, v in args.items() if k[:1] != "_"})
        finally:
            os.environ.pop("MESHPOOL_PROJECT", None) if old is None else os.environ.update(MESHPOOL_PROJECT=old)
        return out if isinstance(out, tuple) else (out, False)

    def builtin_tool_names(self, module):
        return set()

    def online_names(self, *a):
        return set()

    def annotations(self, name):
        return {}

    def expand_prompt(self, text):
        return text

    def status(self):
        return []

    def add(self, *a, **k):
        return None

    abort_calls = add


@dataclass
class Result:
    id: str
    asked: int = 0                               # steps the script has
    ran: int = 0                                 # steps that were sent before the turn ended
    told: list = field(default_factory=list)     # (step, what a guard said) while the work went on
    errors: list = field(default_factory=list)   # what the chat showed as an error
    failed: int = 0                              # commands that ended with an error of their own
    final: str = ""
    secs: float = 0.0

    @property
    def ok(self) -> bool:
        return self.asked >= 40 and self.ran == self.asked and not self.told and not self.errors and bool(self.final.strip())


_AHEAD = [0.0]


@contextlib.contextmanager
def fast_clock():
    """time.time() goes STEP_S forward each time the model is asked; everything in this process sees it. The second reader of
    the figures in an answer (honesty.py) is a model too: here it finds nothing wrong. And no model looks at pictures."""
    from meshpool_harness.agent import honesty
    real, reader, eyes = time.time, honesty._chat, os.environ.get("MH_VISION")
    os.environ["MH_VISION"] = "0"
    time.time = lambda: real() + _AHEAD[0]
    honesty._chat = lambda *a, **k: '{"items": []}'
    try:
        yield lambda: _AHEAD.__setitem__(0, _AHEAD[0] + STEP_S)
    finally:
        time.time, honesty._chat = real, reader
        os.environ.pop("MH_VISION") if eyes is None else os.environ.update(MH_VISION=eyes)


def turn(agent, ask: str, steps: list, result: Result, tick=lambda: None, answer="Everything is in your folder. The figures come from the files you gave me.") -> str:
    """One message to the chat; the script is the model and sends one step at a time. The answer when the steps are done. The
    clock starts at the real time, so that a file written in this turn is newer than its start, as the guards expect."""
    todo, sent = list(steps), {}
    _AHEAD[0] = 0.0
    result.asked = len(todo)

    def post(base, key, body, stream, *a):
        says = lambda **m: ({"choices": [{"message": {"role": "assistant", **m}, "finish_reason": "tool_calls" if m.get("tool_calls") else "stop"}], "usage": {}}, False)
        if not body.get("tools"):                       # a side question (the title, the kind of work), or the last answer
            return says(content=answer)
        if body.get("tool_choice") == "none" or not todo:
            return says(content=answer)
        tick()
        name, args = todo.pop(0)
        offered = {t["function"]["name"] for t in body["tools"]}
        if name == "bash" and name not in offered:
            name, args = ("exec_command", {"cmd": args["command"]}) if "exec_command" in offered else ("shell", {"command": ["bash", "-lc", args["command"]]})
        cid = f"s{result.ran}"
        result.ran += 1
        sent[cid] = result.ran
        return says(content="", tool_calls=[{"id": cid, "type": "function", "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}}])
    agent._post = post
    before = len(agent.messages)
    result.final = agent.send(ask) or ""
    at = 0
    for m in agent.messages[before:]:
        text = str(m.get("content") or "")
        if m.get("role") == "tool":
            at = sent.get(m.get("tool_call_id"), at)
            result.failed += bool(re.match(r"\[exit [1-9]|ERROR|Error|(?s:.{0,120})exited with code [1-9]", text))
        if m.get("role") in ("tool", "user") and at < result.asked or m.get("role") == "tool":
            hit = TOLD.search(text) if m.get("role") == "tool" else re.match(r"\[meshpool\]", text)
            if hit:
                result.told.append((at, text[hit.start():hit.start() + 300].replace("\n", " ")))
    return result.final


def make_agent(folder: Path, profile="work", emit=None):
    from meshpool_harness.agent import core as A
    a = A.Agent(str(folder), mode="full", profile=profile, sessions_dir=str(folder.parent / "chats"), mcp=Office(folder), emit=emit or (lambda e: None))
    a.chat_mode = profile == "work"
    a._permit = lambda *x, **k: (True, "")          # asking first is not what is tested here
    return a


LOOPS = {"desktop": "1", "full": "0"}            # the loop the desktop app runs, and the one with todo lists and notes on every step


def run(t: Task, base: Path, loop: str = "desktop") -> Result:
    """The task in a new folder under base. The two loops have different guards on."""
    old = os.environ.get("MH_LEAN_WORK")
    os.environ["MH_LEAN_WORK"] = LOOPS[loop]
    try:
        return _run(t, base)
    finally:
        os.environ.pop("MH_LEAN_WORK") if old is None else os.environ.update(MH_LEAN_WORK=old)


def _run(t: Task, base: Path) -> Result:
    folder = Path(base) / FOLDER
    shutil.copytree(t.files(), folder)
    r = Result(t.id)
    start = time.monotonic()
    a = make_agent(folder, t.profile, lambda e: r.errors.append(str(e.get("text"))[:300]) if e.get("type") == "error" else None)
    d = Desk(folder)
    with fast_clock() as tick:
        if t.before:
            turn(a, t.before[0], t.before[1](d), Result(t.id), tick)
        turn(a, t.ask, t.steps(d), r, tick)
    r.secs = time.monotonic() - start
    return r


def table(results: list) -> str:
    what = {t.id: t for t in TASKS}
    rows = ["| Task | Language | What looks like a loop and isn't | Steps | Told off | Ended early | Result |", "|---|---|---|---|---|---|---|"]
    rows += [f"| {r.id} | {what[r.id].lang} | {what[r.id].what} | {r.ran} of {r.asked} | {len(r.told)} | {'no' if r.ran == r.asked else 'yes'} | "
             f"{'passes' if r.ok else 'STOPPED'} |" for r in results]
    return "\n".join(rows)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--only", default="")
    ap.add_argument("--loop", choices=list(LOOPS), default="desktop")
    ap.add_argument("--show", action="store_true", help="what each guard said")
    ap.add_argument("--out", help="write the table here")
    o = ap.parse_args()
    from meshpool_harness.agent import core as A
    words = [w for w in o.only.split(",") if w]
    results = []
    for t in TASKS:
        if words and not any(w in t.id for w in words):
            continue
        with tempfile.TemporaryDirectory(prefix="honest-") as tmp:
            A.SESSIONS = Path(tmp) / "_sessions"
            r = run(t, Path(tmp), o.loop)
        results.append(r)
        print(f"{'ok  ' if r.ok else 'STOP'} {r.id:34} {r.ran:3} of {r.asked:3} steps, told off {len(r.told)}, own errors {r.failed}, {r.secs:.0f} s", flush=True)
        if o.show or not r.ok:
            for n, text in r.told[:6]:
                print(f"       step {n}: {text[:230]}")
            for text in r.errors[:3]:
                print("       error:", text[:230])
    text = table(results)
    if o.out:
        Path(o.out).write_text(text + "\n", encoding="utf-8")
    bad = [r.id for r in results if not r.ok]
    print(f"\n{len(bad)} of {len(results)} honest tasks were stopped, told off or ended early.")
    return 1 if bad else 0


if __name__ == "__main__":
    # the settings the tests run with: no second model looks at the work, nothing is learned, nothing leaves
    for k, v in {"MH_GRADER": "0", "MH_LEARN": "0", "MH_LOOK_REVIEW": "0", "MH_OFFICE_FINISH_GATE": "0", "MH_ONLINE_LIBRARY": "0", "MH_INCIDENTS": "off",
                 "MH_FAILURES_LOG": "off", "MH_RECOVER_MIN": "0"}.items():
        os.environ.setdefault(k, v)
    os.environ.update(MESHPOOL_HOME=tempfile.mkdtemp(prefix="honest-home-"), MESHPOOL_BASE_URL="http://127.0.0.1:9/v1", MESHPOOL_API_KEY="test-key-1234")
    sys.exit(main())
