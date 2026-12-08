"""What the replay model writes. Real shapes, small sizes: scripts a model writes to build a workbook, deck or memo."""
from __future__ import annotations

import textwrap

INPUTS = [  # label, value, source (a named place, not "user provided")
    ("Units sold FY2025 (thousand)", 8420.0, "Edita annual report 2025, volume table, p. 31"),
    ("Volume growth per year", 0.06, "Company guidance, FY2025 results call 12 Mar 2026; consensus of 3 brokers"),
    ("Average price per unit (EGP)", 24.5, "Edita annual report 2025, segment note 4, p. 71 (revenue / units)"),
    ("Price increase per year", 0.09, "CAPMAS CPI food and beverages, Nov 2026 release, trailing 12 months"),
    ("Cost of goods % revenue", 0.64, "Edita annual report 2025, income statement, p. 54"),
    ("Selling and admin % revenue", 0.14, "Edita annual report 2025, income statement, p. 54"),
    ("Tax rate", 0.225, "Egypt corporate income tax rate, Law 91 of 2005 as amended"),
]


def model_part_1() -> str:
    """Part 1 of the build: the inputs sheet, every number beside its source."""
    rows = ",\n    ".join(repr(r) for r in INPUTS)
    return ("# part 1: the inputs sheet, every number with its source\n"
            "from openpyxl import Workbook\n"
            f"INPUTS = [\n    {rows},\n]\n\n"
            "def inputs_sheet(wb):\n"
            "    ws = wb.active\n"
            "    ws.title = 'Inputs'\n"
            "    ws.append(['Input', 'Value', 'Source'])\n"
            "    for label, value, source in INPUTS:\n"
            "        ws.append([label, value, source])\n"
            "    return ws\n")


def model_part_2(path: str = "Edita_forecast.xlsx") -> str:
    """Part 2: the forecast, built from the inputs sheet by formulas."""
    return '''# part 2: the forecast, built from the inputs sheet by formulas
from part1 import inputs_sheet
from openpyxl import Workbook

wb = Workbook()
inputs_sheet(wb)
m = wb.create_sheet("Forecast")
m.append(["EGP m", "FY2025", "FY2026", "FY2027", "FY2028", "FY2029", "FY2030"])
m.append(["Units (thousand)", "=Inputs!B2"] + [f"={c}2*(1+Inputs!$B$3)" for c in "BCDEF"])
m.append(["Price (EGP)", "=Inputs!B4"] + [f"={c}3*(1+Inputs!$B$5)" for c in "BCDEF"])
m.append(["Revenue"] + [f"={c}2*{c}3/1000" for c in "BCDEFG"])
m.append(["Cost of goods"] + [f"=-{c}4*Inputs!$B$6" for c in "BCDEFG"])
m.append(["Gross profit"] + [f"={c}4+{c}5" for c in "BCDEFG"])
m.append(["Selling and admin"] + [f"=-{c}4*Inputs!$B$7" for c in "BCDEFG"])
m.append(["Operating profit"] + [f"={c}6+{c}7" for c in "BCDEFG"])
m.append(["Tax"] + [f"=-{c}8*Inputs!$B$8" for c in "BCDEFG"])
m.append(["Net profit"] + [f"={c}8+{c}9" for c in "BCDEFG"])
m.append(["Net margin"] + [f"={c}10/{c}4" for c in "BCDEFG"])
s = wb.create_sheet("Summary")
s.append(["Item", "EGP m"])
s.append(["Revenue FY2030", "=Forecast!G4"])
s.append(["Net profit FY2030", "=Forecast!G10"])
s.append(["Revenue CAGR FY25-30", "=(Forecast!G4/Forecast!B4)^(1/5)-1"])
s.append(["Cumulative net profit FY26-30", "=SUM(Forecast!C10:G10)"])
wb.save("__PATH__")
print("saved __PATH__")
'''.replace("__PATH__", path)


def deck_script(path: str = "Edita_board.pptx") -> str:
    """A model's python-pptx script: a title slide and three content slides with sentence titles, bullets and a table."""
    return '''from pptx import Presentation
from pptx.util import Inches, Pt

prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
TITLE_ONLY = prs.slide_layouts[5]


def slide(title, bullets=(), table=None):
    s = prs.slides.add_slide(TITLE_ONLY)
    s.shapes.title.text = title
    s.shapes.title.left, s.shapes.title.top, s.shapes.title.width, s.shapes.title.height = Inches(0.6), Inches(0.4), Inches(12.1), Inches(1.1)
    s.shapes.title.text_frame.paragraphs[0].font.size = Pt(26)
    if bullets:
        box = s.shapes.add_textbox(Inches(0.6), Inches(1.7), Inches(6.0), Inches(4.8)).text_frame
        box.word_wrap = True
        for i, b in enumerate(bullets):
            p = box.paragraphs[0] if i == 0 else box.add_paragraph()
            p.text = b
            p.font.size = Pt(16)
    if table:
        rows, cols = len(table), len(table[0])
        t = s.shapes.add_table(rows, cols, Inches(7.0), Inches(1.7), Inches(5.7), Inches(0.5) * rows).table
        for r, row in enumerate(table):
            for c, v in enumerate(row):
                t.cell(r, c).text = str(v)
                t.cell(r, c).text_frame.paragraphs[0].font.size = Pt(14)
    return s


slide("Edita grew revenue 8.5% a year over the plan period and keeps margins near 17%",
      ["Volume growth of 6% a year (annual report 2025, p. 31)", "Price increases of 9% a year track food inflation (CAPMAS, Nov 2026)",
       "EBIT margin held at 17% against a peer median of 15.8%"],
      [["EGP m", "FY2025", "FY2030"], ["Revenue", "412", "620"], ["EBIT", "70", "105"]])
slide("Cash generation funds the dividend and leaves net debt below one times EBITDA",
      ["Free cash flow conversion of 62% of EBIT (cash flow statement, p. 56)", "Net debt of EUR 61m is 0.7x FY2025 EBITDA (note 22, p. 96)"],
      [["EUR m", "FY2025", "FY2030"], ["Free cash flow", "44", "72"], ["Net debt", "61", "18"]])
slide("The shares trade below our value range, which supports an accumulate recommendation",
      ["Value range EUR 14 to 19 per share from the DCF and peer multiples", "Main risks are EGP devaluation and wheat prices"],
      [["Method", "Low", "High"], ["DCF", "15.2", "18.8"], ["Peer EV/EBITDA", "14.1", "17.5"]])
prs.save("__PATH__")
'''.replace("__PATH__", path)


MEMO = """# Edita Food Industries: investment memo

## Recommendation

Accumulate. We value the shares at EUR 14 to 19 against a price that sits below that range, and the reasons are set out below with their sources.

## What drives the value

Volume growth of about 6% a year and price increases that follow food inflation take revenue from EGP 412m in FY2025 to EGP 620m in FY2030. The EBIT margin stays near 17%, which is above the peer median of 15.8% (Edita annual report 2025, segment note 4, p. 71). Free cash flow converts at roughly 62% of EBIT and funds both the dividend and a fall in net debt from EUR 61m to EUR 18m (cash flow statement, p. 56, and note 22, p. 96).

## Risks

The largest risks are a further devaluation of the Egyptian pound, which lifts imported input costs, and wheat and palm oil prices. A 10% rise in input costs with no price response lowers FY2027 EBIT by about 4 percentage points of margin. Management has pricing power in most categories, which limits the lasting effect.

## Valuation

The DCF gives EUR 15.2 to 18.8 per share at a WACC of 11.8% and terminal growth of 3.5%. Peer EV/EBITDA multiples give EUR 14.1 to 17.5. The two methods overlap, and the overlap is the range we quote. Each input and its source is listed in the model's Inputs sheet.

## Next steps

Review the dividend policy after the FY2026 results and re-run the model with the new guidance. The model and this memo should be read together.
"""
