"""The files a person has, for the tests of follow-up edits (test_edits_*.py): a Word proposal, a workbook, helpers."""
from __future__ import annotations

from pathlib import Path

import openpyxl
from docx import Document
from docx.shared import Inches
from openpyxl.styles import Font, PatternFill
from PIL import Image

FEE = "The fee is 100 EGP per month, billed quarterly."


def picture(path: Path, colour: str, size=(120, 60)) -> Path:
    Image.new("RGB", size, colour).save(path)
    return path


def proposal(folder: Path, name: str = "Proposal.docx") -> str:
    """As Word leaves it: curly quotes, a no-break space, a bold amount in a sentence, a table that repeats the amount,
    a logo in the run of its label, a header and a footer."""
    d = Document()
    d.sections[0].header.paragraphs[0].text = "Project Falcon proposal"
    d.sections[0].footer.paragraphs[0].text = "Acme Consulting"
    d.add_heading("Introduction", 1)
    d.add_paragraph("We\u2019re pleased to submit this proposal.")
    p = d.add_paragraph("The fee is ")
    p.add_run("100 EGP").bold = True
    p.add_run(" per month, billed ")
    p.add_run("quarterly").italic = True
    p.add_run(".")
    d.add_paragraph("The \u201cphase one\u201d work ends in\u00a0March \u2013 on time.")
    d.add_heading("Costs", 1)
    t = d.add_table(rows=3, cols=2)
    for r, row in enumerate([("Item", "Cost"), ("Design", "100 EGP"), ("Total", "100 EGP")]):
        for c, v in enumerate(row):
            t.cell(r, c).text = v
    t.cell(2, 1).paragraphs[0].runs[0].bold = True
    r = d.add_paragraph().add_run("Logo: ")
    r.add_picture(str(picture(folder / ".old-logo.png", "red")), width=Inches(1))
    d.add_paragraph("Regards, Sara")
    d.save(folder / name)
    return name


def texts(path: Path) -> list[str]:
    return [p.text for p in Document(path).paragraphs]


def para(path: Path, start: str):
    return next(p for p in Document(path).paragraphs if p.text.startswith(start))


def table(path: Path) -> list[list[str]]:
    return [[c.text for c in r.cells] for r in Document(path).tables[0].rows]


def workbook(folder: Path, name: str = "Sales.xlsx") -> str:
    """Two months and a bold, yellow, tall total row, and a second sheet that reads the total."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sales"
    for row in (("Month", "Amount"), ("January", 100), ("February", 200), ("Total", "=SUM(B2:B3)")):
        ws.append(row)
    for c in (*ws[1], *ws[4]):
        c.font = Font(bold=True)
    ws["A4"].fill = PatternFill("solid", fgColor="FFFFFF00")
    for r in (2, 3, 4):
        ws[f"B{r}"].number_format = "#,##0.00"
    ws.row_dimensions[4].height = 40
    s = wb.create_sheet("Summary")
    s["A1"], s["B1"] = "Total", "=Sales!B4"
    wb.save(folder / name)
    return name


def visible(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir() if not p.name.startswith("."))
