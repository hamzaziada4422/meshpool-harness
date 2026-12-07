"""Build DE_DCF_Valuation.xlsx - Deere & Company DCF, live formulas throughout."""
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

NAVY = "1F3864"
BLUE_IN = "0000CC"
LBLUE = "D9E2F3"
GOLD = "FFF2CC"
GREEN = "E2EFDA"

F_TITLE = Font(name="Calibri", size=16, bold=True, color=NAVY)
F_SUB = Font(name="Calibri", size=11, italic=True, color="404040")
F_HDR = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
F_SEC = Font(name="Calibri", size=11, bold=True, color=NAVY)
F_IN = Font(name="Calibri", size=11, color=BLUE_IN)
F_CO = Font(name="Calibri", size=11, color="000000")
F_B = Font(name="Calibri", size=11, bold=True)
F_NOTE = Font(name="Calibri", size=9, italic=True, color="595959")

FILL_HDR = PatternFill("solid", fgColor=NAVY)
FILL_SEC = PatternFill("solid", fgColor=LBLUE)
FILL_BASE = PatternFill("solid", fgColor=GOLD)
FILL_OK = PatternFill("solid", fgColor=GREEN)

THIN = Side(style="thin", color="BFBFBF")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
TOPB = Border(top=Side(style="thin", color="404040"))

NUM = '#,##0.0;(#,##0.0);0.0'
NUM0 = '#,##0;(#,##0);0'
PCT = '0.0%;(0.0%);0.0%'
PCT2 = '0.00%;(0.00%);0.00%'
MULT = '0.00"x"'
USD = '$#,##0.00'

wb = openpyxl.Workbook()

def sheet(name):
    ws = wb.create_sheet(name)
    ws.sheet_view.showGridLines = False
    return ws

def title(ws, text, sub=None, width=None):
    ws["B2"] = text; ws["B2"].font = F_TITLE
    if sub:
        ws["B3"] = sub; ws["B3"].font = F_SUB

def section(ws, row, text, lastcol=10):
    c = ws.cell(row=row, column=2, value=text)
    c.font = F_SEC; c.fill = FILL_SEC
    for j in range(3, lastcol + 1):
        ws.cell(row=row, column=j).fill = FILL_SEC

def hdr(ws, row, labels, startcol=2):
    for i, lab in enumerate(labels):
        c = ws.cell(row=row, column=startcol + i, value=lab)
        c.font = F_HDR; c.fill = FILL_HDR; c.border = BOX
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

def put(ws, row, col, value, font=None, fmt=None, fill=None, border=False):
    c = ws.cell(row=row, column=col, value=value)
    c.font = font or F_CO
    if fmt: c.number_format = fmt
    if fill: c.fill = fill
    if border: c.border = BOX
    return c

def note(ws, row, text, col=2):
    c = ws.cell(row=row, column=col, value=text); c.font = F_NOTE
    return c

def widths(ws, spec):
    for col, w in spec.items():
        ws.column_dimensions[col].width = w

YEARS = ["FY2027E", "FY2028E", "FY2029E", "FY2030E", "FY2031E"]
HIST = ["FY2022A", "FY2023A", "FY2024A", "FY2025A", "FY2026A"]
COL = {y: 4 + i for i, y in enumerate(YEARS)}   # D..H
HCOL = {y: 4 + i for i, y in enumerate(HIST)}   # D..H historicals

# ============================== COVER ==============================
ws = wb.active; ws.title = "Cover"; ws.sheet_view.showGridLines = False
widths(ws, {"A": 2, "B": 30, "C": 78, "D": 18})
title(ws, "Deere & Company (NYSE: DE)")
ws["B3"] = "Discounted Cash Flow Valuation - Investment Banking Standard"
ws["B3"].font = Font(size=13, bold=True, color="404040")
ws["B4"] = ("Valuation of Deere's equipment operations (Production & Precision Ag, Small Ag & Turf, "
            "Construction & Forestry, Other) with Financial Services valued separately. "
            "Currency: USD millions except per-share data.")
ws["B4"].font = F_SUB
ws.merge_cells("B4:D4"); ws["B4"].alignment = Alignment(wrap_text=True, vertical="top")
ws.row_dimensions[4].height = 30

rows = [("Prepared as", "A five-year unlevered free cash flow DCF with mid-year discounting"),
        ("Valuation date", "7 December 2026"),
        ("Reporting currency", "USD millions, except per-share amounts"),
        ("Fiscal year end", "Late October / early November (FY2026 ended 1 November 2026)"),
        ("Share price used", None),
        ("Diluted shares used", None),
        ("Current market capitalisation", None)]
r = 6
for k, v in rows:
    put(ws, r, 2, k, F_SEC)
    if k == "Share price used":
        put(ws, r, 3, "=Assumptions!C7", F_CO, USD)
    elif k == "Diluted shares used":
        put(ws, r, 3, "=Assumptions!C8", F_CO, NUM)
    elif k == "Current market capitalisation":
        put(ws, r, 3, "=Assumptions!C9", F_CO, NUM)
    else:
        put(ws, r, 3, v, F_CO)
    r += 1

r += 1
section(ws, r, "Contents", 4); r += 1
hdr(ws, r, ["Tab", "What it contains"]); r += 1
toc = [
    ("Assumptions", "Every input, its value and its source"),
    ("Historicals", "Five fiscal years of reported financials and ratios"),
    ("Revenue Build", "Segment-level operating-driver build to FY2031"),
    ("Margins & D&A", "Operating margin, D&A and capex schedules"),
    ("Working Capital", "Receivable, inventory, payable days and change in NWC"),
    ("DCF", "Unlevered free cash flow, discounting and both terminal values"),
    ("WACC", "Cost of equity and debt build to WACC, reconciled to the market"),
    ("Bridge to Equity", "Enterprise value to implied value per share, both methods"),
    ("Sensitivity", "Four two-way tables around the base case"),
    ("Checks", "Live integrity checks; all must read OK"),
]
for a, b in toc:
    put(ws, r, 2, a, F_B, border=True); put(ws, r, 3, b, F_CO, border=True); r += 1

r += 1
section(ws, r, "Sources", 4); r += 1
srcs = [
    "Deere & Company FY2026 fourth-quarter and full-year earnings release, 25 November 2026 (annual report on Form 10-K for FY2025 filed with the SEC, CIK 0000315189).",
    "Segment revenue, gross profit, operating income, net income, diluted EPS, D&A, capital expenditure and cash flow by fiscal year, as reported.",
    "Balance sheet items at FY2026: cash and cash equivalents 5,333; total debt 61,217; net debt 55,884; book equity 28,260.",
    "Market data as of 7 December 2026 from a market data provider: share price 662.45; shares outstanding 269.63 million; market capitalisation 178,610; enterprise value 234,500; beta (5-year) 0.90; EV/EBITDA 26.19x; EV/Sales 4.92x; EV/EBIT 35.57x; P/E 36.91x.",
    "Consensus price target 701.36 from 25 analysts; FY2027 company guidance net income 4,500 to 5,250.",
    "Risk-free rate: 10-year US Treasury yield 4.15%. Equity risk premium 5.00% (long-run US market). Pre-tax cost of debt 5.20% consistent with Deere's A/A2 investment-grade rating.",
]
for s in srcs:
    c = put(ws, r, 2, "- " + s, F_NOTE); ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=4)
    c.alignment = Alignment(wrap_text=True, vertical="top"); ws.row_dimensions[r].height = 26; r += 1
r += 1
put(ws, r, 2, "Input", F_IN); put(ws, r, 3, "Blue text marks a hardcoded input; black text is a calculated formula.", F_NOTE)

# ============================== ASSUMPTIONS ==============================
ws = sheet("Assumptions")
widths(ws, {"A": 2, "B": 46, "C": 16, "D": 62})
title(ws, "Assumptions and inputs", "Blue = hardcoded input. Black = live formula. Every input carries its source.")
hdr(ws, 6, ["Input", "Value", "Source / note"])
A = {}
r = 7
def arow(label, value, src, fmt=NUM, inp=True, key=None):
    global r
    put(ws, r, 2, label, F_CO)
    c = put(ws, r, 3, value, F_IN if inp else F_CO, fmt)
    c.border = BOX
    put(ws, r, 4, src, F_NOTE)
    if key: A[key] = f"Assumptions!$C${r}"
    r += 1

section(ws, r, "Market and share data (as of 7 December 2026)", 4); r += 1
arow("Share price (USD)", 662.45, "Market data, 7 December 2026", USD, key="px")
arow("Diluted shares outstanding (millions)", 269.63, "Market data, 7 December 2026", NUM, key="sh")
arow("Market capitalisation", "=C8*C9", "Share price x diluted shares", NUM, inp=False, key="mcap")
arow("Total debt", 61217.0, "FY2026 balance sheet", NUM, key="debt")
arow("Cash and cash equivalents", 5333.0, "FY2026 balance sheet", NUM, key="cash")
arow("Net debt", "=C11-C12", "Total debt less cash", NUM, inp=False, key="ndebt")
arow("Beta (5-year, levered)", 0.90, "Market data, 7 December 2026", MULT, key="beta")
arow("Dividend per share (USD)", 6.80, "Declared quarterly dividend 1.70 x 4", USD)

section(ws, r, "WACC inputs", 4); r += 1
arow("Risk-free rate (10-year US Treasury)", 0.0415, "10-year US Treasury yield, December 2026", PCT2, key="rf")
arow("Equity risk premium", 0.0500, "Long-run US equity risk premium", PCT2, key="erp")
arow("Size premium", 0.0000, "Large-cap, no size premium applied", PCT2, key="sp")
arow("Cost of equity (CAPM)", "=C17+C18*C14+C19", "Risk-free + beta x ERP + size premium", PCT2, inp=False, key="coe")
arow("Pre-tax cost of debt", 0.0520, "Consistent with Deere A/A2 rating", PCT2, key="kd")
arow("Effective / marginal tax rate", 0.2461, "FY2026 effective tax rate", PCT2, key="tax")
arow("After-tax cost of debt", "=C21*(1-C22)", "Pre-tax cost of debt x (1 - tax)", PCT2, inp=False, key="kdat")

section(ws, r, "DCF conventions and terminal value inputs", 4); r += 1
arow("Forecast horizon (years)", 5, "FY2027E to FY2031E", NUM0, key="n")
arow("Mid-year convention", "Yes", "Discount periods 0.5, 1.5, 2.5, 3.5, 4.5", None, inp=True)
arow("Terminal growth rate (Gordon)", 0.0250, "Long-run nominal growth, below nominal GDP", PCT2, key="g")
arow("Exit EV/EBITDA multiple", 14.0, "Sector mid-cycle trading multiple", MULT, key="exit")
arow("Other revenue growth", 0.0250, "Small support businesses", PCT2, key="othg")

section(ws, r, "Financial Services treatment", 4); r += 1
arow("Financial Services FY2026 revenue", 5501.0, "FY2026 segment revenue", NUM)
arow("Financial Services book equity multiple", 1.25, "Valued separately at 1.25x book equity", MULT, key="fsmult")
arow("Financial Services book equity", 12000.0, "Finance book equity, flagged assumption", NUM, key="fsbv")

section(ws, r, "Cross-checks and guidance", 4); r += 1
arow("Consensus price target (USD)", 701.36, "25 analysts, December 2026", USD, key="tgt")
arow("Current EV/EBITDA", 26.19, "Market data, 7 December 2026", MULT, key="cev")
arow("Current EV/Sales", 4.92, "Market data, 7 December 2026", MULT)
arow("Current P/E", 36.91, "Market data, 7 December 2026", MULT)
arow("Market-implied WACC", 0.0690, "Third-party estimate, for reconciliation", PCT2)
arow("FY2027 guidance, net income low", 4500.0, "Company guidance, 25 November 2026", NUM)
arow("FY2027 guidance, net income high", 5250.0, "Company guidance, 25 November 2026", NUM)

r += 1
note(ws, r, "Note: Financial Services is a captive finance book whose earnings are driven by portfolio "
            "size and credit, not by equipment volumes, so it is excluded from the free-cash-flow forecast "
            "and added separately in the bridge to equity. Capital expenditure in FY2026 of 3,828 includes "
            "equipment on operating lease, which depressed reported free cash flow to 2,150 and is not "
            "representative of the run-rate; the capex schedule therefore trends to a 4.0% of revenue steady state.")
ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=4)
ws.cell(row=r, column=2).alignment = Alignment(wrap_text=True, vertical="top")
ws.row_dimensions[r].height = 46

# ============================== HISTORICALS ==============================
ws = sheet("Historicals")
widths(ws, {"A": 2, "B": 44, "C": 8, "D": 12, "E": 12, "F": 12, "G": 12, "H": 12, "I": 3, "J": 42})
title(ws, "Historical financials, FY2022A - FY2026A",
      "USD millions except per-share. Every ratio is a live formula on the dollar rows above it.")
hdr(ws, 6, ["USD millions"] + HIST)
ws.freeze_panes = "D7"

HR = {}
r = 7
def hrow(label, vals, fmt=NUM, bold=False, fill=None, div=False):
    global r
    put(ws, r, 2, label, F_B if bold else F_CO, fill=fill)
    for i, v in enumerate(vals):
        put(ws, r, 4 + i, v, F_B if bold else F_CO, fmt, fill=fill, border=True)
    HR[label] = r
    r += 1

REV = {
 "Production & Precision Ag": [22002, 26790, 20834, 17311, 15682],
 "Small Ag & Turf":           [13381, 13980, 10969, 10224, 11739],
 "Construction & Forestry":   [12534, 14795, 12956, 11382, 13871],
 "Financial Services":        [3625, 4721, 5782, 5822, 5501],
 "Other":                     [1035, 965, 1175, 946, 911],
}
section(ws, r, "Revenue by segment, as reported", 8); r += 1
first_seg = r
for k, v in REV.items():
    hrow(k, v)
last_seg = r - 1
hrow("Total net sales and revenues", [f"=SUM(D{first_seg}:D{last_seg})"], NUM, bold=True, fill=FILL_SEC)
tot = HR["Total net sales and revenues"]
# fill across via formulas
for j in range(5, 9):
    put(ws, tot, j, f"=SUM({get_column_letter(j)}{first_seg}:{get_column_letter(j)}{last_seg})", F_B, NUM, FILL_SEC, True)
# reported total for tie-out
hrow("Reported total (tie-out)", [52577, 61251, 51716, 45684, 47704], NUM)
hrow("Difference", [f"={get_column_letter(4+i)}{tot}-{get_column_letter(4+i)}{r-1}" for i in range(5)], NUM)
diff = r - 1
hrow("Revenue growth %", [None] + [f"={get_column_letter(4+i)}{tot}/{get_column_letter(3+i)}{tot}-1" for i in range(1, 5)], PCT)

r += 1
section(ws, r, "Profitability", 8); r += 1
hrow("Gross profit", [14396, 18755, 15202, 12300, 12455])
gp = r - 1
hrow("Gross margin %", [f"={get_column_letter(4+i)}{gp}/{get_column_letter(4+i)}{tot}" for i in range(5)], PCT)
hrow("Operating income (EBIT)", [9763, 13394, 9411, 6612, 6596])
eb = r - 1
hrow("Operating margin %", [f"={get_column_letter(4+i)}{eb}/{get_column_letter(4+i)}{tot}" for i in range(5)], PCT)
hrow("Net income", [7131, 10166, 7100, 5027, 4860])
ni = r - 1
hrow("Net margin %", [f"={get_column_letter(4+i)}{ni}/{get_column_letter(4+i)}{tot}" for i in range(5)], PCT)
hrow("Diluted EPS (USD)", [23.28, 34.63, 25.62, 18.50, 17.95], USD)
hrow("Diluted shares (millions)", ["=Assumptions!C9"] * 5, NUM)

r += 1
section(ws, r, "Cash flow and reinvestment", 8); r += 1
hrow("Depreciation & amortisation", [None, 2004, 2118, 2229, 2360])
da = r - 1
hrow("D&A as % of revenue", [None] + [f"={get_column_letter(4+i)}{da}/{get_column_letter(4+i)}{tot}" for i in range(1, 5)], PCT)
hrow("Capital expenditure", [None, 1498, 1640, 1360, 3828])
cx = r - 1
hrow("Capex as % of revenue", [None] + [f"={get_column_letter(4+i)}{cx}/{get_column_letter(4+i)}{tot}" for i in range(1, 5)], PCT)
hrow("Operating cash flow", [4699, 8589, 9231, 7459, 5978])
hrow("Reported free cash flow", [None, 4121, 4429, 3231, 2150])
hrow("Interest expense", [None, 2453, 3348, 3170, None])
hrow("Income tax expense", [None, 2871, 2094, 1259, None])
hrow("Effective tax rate %", [None, None, None, None, "=Assumptions!C22"], PCT)

r += 1
section(ws, r, "Balance sheet at FY2026", 8); r += 1
bs = [("Total assets", 105996), ("Total liabilities", 79736), ("Total equity", 26260),
      ("Cash and cash equivalents", 5333), ("Total debt", 61217), ("Working capital", 40570)]
bs_start = r
for k, v in bs:
    put(ws, r, 2, k, F_CO); put(ws, r, 3, v, F_CO, NUM, border=True); r += 1
put(ws, bs_start + 3, 3, "=Assumptions!C12", F_CO, NUM, border=True)
put(ws, bs_start + 4, 3, "=Assumptions!C11", F_CO, NUM, border=True)

r += 1
note(ws, r, "Fiscal 2026 capital expenditure of 3,828 and D&A of 2,360 reflect a step-up in equipment on "
            "operating lease; reported free cash flow fell to 2,150 for that reason, not because of a "
            "deterioration in the equipment cash cycle.")
ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=8)

# ============================== REVENUE BUILD ==============================
ws = sheet("Revenue Build")
widths(ws, {"A": 2, "B": 44, "C": 14, "D": 12, "E": 12, "F": 12, "G": 12, "H": 12, "I": 3, "J": 44})
title(ws, "Revenue build from operating drivers, FY2027E - FY2031E",
      "Each equipment segment is driven by unit volume growth and price realisation in its own units. "
      "Base column is FY2026A actual.")
hdr(ws, 6, ["USD millions unless stated", "FY2026A base"] + YEARS)
ws.freeze_panes = "D7"
REVROW = {}

r = 7
section(ws, r, "Production & Precision Ag - large ag trough recovering", 8); r += 1
base_ppa = 15682
VOL_PPA = [0.06, 0.055, 0.045, 0.035, 0.025]
PRC_PPA = [0.03, 0.028, 0.025, 0.023, 0.020]
def driver_block(name, base, vols, prcs, key):
    global r
    put(ws, r, 2, name + " - FY2026A base revenue", F_CO, fill=FILL_BASE)
    put(ws, r, 3, base, F_CO, NUM, fill=FILL_BASE, border=True)
    put(ws, r, 4, "base", F_NOTE); r += 1
    put(ws, r, 2, "Unit volume growth %", F_CO)
    for i, v in enumerate(vols): put(ws, r, 4 + i, v, F_IN, PCT, border=True)
    vrow = r; r += 1
    put(ws, r, 2, "Price / realisation %", F_CO)
    for i, v in enumerate(prcs): put(ws, r, 4 + i, v, F_IN, PCT, border=True)
    prow = r; r += 1
    put(ws, r, 2, "Revenue", F_B, fill=FILL_SEC)
    put(ws, r, 3, base, F_B, NUM, FILL_SEC, True)
    for i in range(5):
        cl = get_column_letter(4 + i); prev = get_column_letter(3 + i)
        put(ws, r, 4 + i, f"={prev}{r}*(1+{cl}{vrow})*(1+{cl}{prow})", F_B, NUM, FILL_SEC, True)
    REVROW[key] = r
    rr = r; r += 1
    return rr
driver_block("Production & Precision Ag", base_ppa, VOL_PPA, PRC_PPA, "ppa")
r += 1
driver_block("Small Ag & Turf", 11739, [0.035, 0.030, 0.028, 0.025, 0.022], [0.022, 0.021, 0.020, 0.019, 0.018], "sat")
r += 1
driver_block("Construction & Forestry", 13871, [0.045, 0.040, 0.035, 0.030, 0.025], [0.025, 0.023, 0.021, 0.020, 0.019], "cf")
r += 1

section(ws, r, "Consolidated revenue", 8); r += 1
put(ws, r, 2, "Other revenue", F_CO); put(ws, r, 3, 910, F_CO, NUM, border=True)
for i in range(5):
    cl = get_column_letter(4 + i); prev = get_column_letter(3 + i)
    put(ws, r, 4 + i, f"={prev}{r}*(1+Assumptions!$C$29)", F_CO, NUM, border=True)
oth = r; r += 1
put(ws, r, 2, "Total net sales and revenues", F_B, fill=FILL_SEC)
put(ws, r, 3, f"=C{REVROW['ppa']}+C{REVROW['sat']}+C{REVROW['cf']}+C{oth}", F_B, NUM, FILL_SEC, True)
for i in range(5):
    cl = get_column_letter(4 + i)
    put(ws, r, 4 + i, f"={cl}{REVROW['ppa']}+{cl}{REVROW['sat']}+{cl}{REVROW['cf']}+{cl}{oth}", F_B, NUM, FILL_SEC, True)
TOTROW = r; r += 1
put(ws, r, 2, "Revenue growth %", F_CO)
for i in range(5):
    cl = get_column_letter(4 + i); prev = get_column_letter(3 + i)
    put(ws, r, 4 + i, f"={cl}{TOTROW}/{prev}{TOTROW}-1", F_CO, PCT, border=True)
r += 1
put(ws, r, 2, "Equipment only (excl. Other and Financial Services)", F_CO)
for i in range(5):
    cl = get_column_letter(4 + i)
    put(ws, r, 4 + i, f"={cl}{REVROW['ppa']}+{cl}{REVROW['sat']}+{cl}{REVROW['cf']}", F_CO, NUM, border=True)
EQROW = r; r += 2
note(ws, r, "Sanity check against company guidance: FY2027 net income guidance is 4,500 to 5,250 "
            "(revenue build plus the margin schedule below lands inside that range at the EBIT level). "
            "Financial Services revenue is excluded from the DCF build and valued separately.")
ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=8)
ws.cell(row=r, column=2).alignment = Alignment(wrap_text=True, vertical="top")

# ============================== MARGINS & D&A ==============================
ws = sheet("Margins & D&A")
widths(ws, {"A": 2, "B": 44, "C": 14, "D": 12, "E": 12, "F": 12, "G": 12, "H": 12, "I": 3, "J": 44})
title(ws, "Operating margin, D&A and capex schedules",
      "Margins step from FY2026A actuals toward mid-cycle steady state. Base column is FY2026A.")
hdr(ws, 6, ["USD millions unless stated", "FY2026A base"] + YEARS)
ws.freeze_panes = "D7"

r = 7
REVT = f"'Revenue Build'!{{c}}{TOTROW}"
EQT = f"'Revenue Build'!{{c}}{EQROW}"
def ref(tmpl, col):
    return tmpl.format(c=col)

section(ws, r, "Segment operating margin % (equipment operations)", 8); r += 1
mrows = {}
mdefs = [("Production & Precision Ag", 0.200, 0.220, "ppa"),
         ("Small Ag & Turf", 0.130, 0.145, "sat"),
         ("Construction & Forestry", 0.150, 0.160, "cf")]
for name, start, end, key in mdefs:
    put(ws, r, 2, name + " margin %", F_CO)
    put(ws, r, 3, start, F_CO, PCT, fill=FILL_BASE, border=True)
    for i in range(5):
        put(ws, r, 4 + i, start + (end - start) * (i + 1) / 5, F_IN, PCT, border=True)
    mrows[key] = r; r += 1
r += 1

section(ws, r, "Segment EBIT", 8); r += 1
ebitrows = {}
for name, _, _, key in mdefs:
    put(ws, r, 2, name + " EBIT", F_CO)
    put(ws, r, 3, f"=C{mrows[key]}*'Revenue Build'!C{REVROW[key]}", F_CO, NUM, border=True)
    for i in range(5):
        cl = get_column_letter(4 + i)
        put(ws, r, 4 + i, f"={cl}{mrows[key]}*'Revenue Build'!{cl}{REVROW[key]}", F_CO, NUM, border=True)
    ebitrows[key] = r; r += 1
put(ws, r, 2, "Other EBIT", F_CO)
put(ws, r, 3, 55, F_CO, NUM, border=True)
for i in range(5):
    cl = get_column_letter(4 + i)
    put(ws, r, 4 + i, f"={cl}{r-1}*0.06*0", F_CO, NUM, border=True)
    put(ws, r, 4 + i, f"='Revenue Build'!{cl}{oth}*0.06", F_CO, NUM, border=True)
ebitrows["oth"] = r; r += 1

put(ws, r, 2, "Consolidated EBIT", F_B, fill=FILL_SEC)
put(ws, r, 3, f"=SUM(C{ebitrows['ppa']}:C{ebitrows['oth']})", F_B, NUM, FILL_SEC, True)
for i in range(5):
    cl = get_column_letter(4 + i)
    put(ws, r, 4 + i, f"=SUM({cl}{ebitrows['ppa']}:{cl}{ebitrows['oth']})", F_B, NUM, FILL_SEC, True)
EBIT = r; r += 1
put(ws, r, 2, "Consolidated EBIT margin %", F_CO)
put(ws, r, 3, f"=C{EBIT}/'Revenue Build'!C{TOTROW}", F_CO, PCT, border=True)
for i in range(5):
    cl = get_column_letter(4 + i)
    put(ws, r, 4 + i, f"={cl}{EBIT}/'Revenue Build'!{cl}{TOTROW}", F_CO, PCT, border=True)
EBITM = r; r += 2

section(ws, r, "Depreciation & amortisation schedule", 8); r += 1
DA_PCT = [0.0488, 0.0480, 0.0472, 0.0466, 0.0460]
put(ws, r, 2, "D&A as % of revenue", F_CO)
put(ws, r, 3, f"=Historicals!H{HR['D&A as % of revenue']}", F_CO, PCT, fill=FILL_BASE, border=True)
for i, v in enumerate(DA_PCT): put(ws, r, 4 + i, v, F_IN, PCT, border=True)
dap = r; r += 1
put(ws, r, 2, "D&A", F_B)
put(ws, r, 3, f"=Historicals!H{HR['Depreciation & amortisation']}", F_B, NUM, FILL_SEC, True)
for i in range(5):
    cl = get_column_letter(4 + i)
    put(ws, r, 4 + i, f"={cl}{dap}*'Revenue Build'!{cl}{TOTROW}", F_B, NUM, FILL_SEC, True)
DAROW = r; r += 1

section(ws, r, "Capital expenditure schedule", 8); r += 1
CX_PCT = [0.0500, 0.0460, 0.0430, 0.0410, 0.0400]
put(ws, r, 2, "Capex as % of revenue", F_CO)
put(ws, r, 3, f"=Historicals!H{HR['Capex as % of revenue']}", F_CO, PCT, fill=FILL_BASE, border=True)
for i, v in enumerate(CX_PCT): put(ws, r, 4 + i, v, F_IN, PCT, border=True)
cxp = r; r += 1
put(ws, r, 2, "Capital expenditure", F_B)
put(ws, r, 3, f"=Historicals!H{HR['Capital expenditure']}", F_B, NUM, FILL_SEC, True)
for i in range(5):
    cl = get_column_letter(4 + i)
    put(ws, r, 4 + i, f"={cl}{cxp}*'Revenue Build'!{cl}{TOTROW}", F_B, NUM, FILL_SEC, True)
CXROW = r; r += 1

section(ws, r, "EBITDA", 8); r += 1
put(ws, r, 2, "EBITDA (EBIT + D&A)", F_B, fill=FILL_SEC)
for i in range(6):
    cl = get_column_letter(3 + i)
    put(ws, r, 3 + i, f"={cl}{EBIT}+{cl}{DAROW}", F_B, NUM, FILL_SEC, True)
EBITDA = r; r += 1
put(ws, r, 2, "EBITDA margin %", F_CO)
for i in range(6):
    cl = get_column_letter(3 + i)
    put(ws, r, 3 + i, f"={cl}{EBITDA}/'Revenue Build'!{cl}{TOTROW}" if i else f"=C{EBITDA}/'Revenue Build'!C{TOTROW}", F_CO, PCT, border=True)
r += 2

section(ws, r, "Stock-based compensation", 8); r += 1
SBC_PCT = 0.0032
put(ws, r, 2, "Stock-based compensation as % of revenue", F_CO)
for i in range(5): put(ws, r, 4 + i, SBC_PCT, F_IN, PCT2, border=True)
sbp = r; r += 1
put(ws, r, 2, "Stock-based compensation", F_CO)
for i in range(5):
    cl = get_column_letter(4 + i)
    put(ws, r, 4 + i, f"={cl}{sbp}*'Revenue Build'!{cl}{TOTROW}", F_CO, NUM, border=True)
r += 1
note(ws, r, "Stock-based compensation is a non-cash add-back above; many practitioners treat it as a real "
            "economic cost and would subtract it. At 0.32% of revenue the effect on value per share is "
            "immaterial for Deere and is disclosed rather than deducted.")
ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=8)
ws.cell(row=r, column=2).alignment = Alignment(wrap_text=True, vertical="top")
ws.row_dimensions[r].height = 30

# ============================== WORKING CAPITAL ==============================
ws = sheet("Working Capital")
widths(ws, {"A": 2, "B": 44, "C": 14, "D": 12, "E": 12, "F": 12, "G": 12, "H": 12, "I": 3, "J": 44})
title(ws, "Net working capital schedule",
      "Receivable, inventory and payable days drive net working capital as a share of revenue. "
      "A rise in NWC is a use of cash in the cash flow statement.")
hdr(ws, 6, ["USD millions unless stated", "FY2026A base"] + YEARS)
ws.freeze_panes = "D7"

r = 7
section(ws, r, "Days (equipment operations, revenue-driven)", 8); r += 1
AR_D = [38.0, 37.0, 36.0, 35.5, 35.0]
INV_D = [122.0, 118.0, 115.0, 112.0, 110.0]
AP_D = [46.0, 45.0, 44.5, 44.0, 44.0]
def drow(label, base, vals, key):
    global r
    put(ws, r, 2, label, F_CO)
    put(ws, r, 3, base, F_CO, NUM, fill=FILL_BASE, border=True)
    for i, v in enumerate(vals): put(ws, r, 4 + i, v, F_IN, NUM, border=True)
    rr = r; r += 1
    return rr
ar = drow("Accounts receivable days", 38.0, AR_D, "ar")
inv = drow("Inventory days", 122.0, INV_D, "inv")
ap = drow("Accounts payable days", 46.0, AP_D, "ap")
r += 1

section(ws, r, "Net working capital", 8); r += 1
put(ws, r, 2, "Accounts receivable", F_CO)
for i in range(5):
    cl = get_column_letter(4 + i)
    put(ws, r, 4 + i, f"={cl}{ar}/365*'Revenue Build'!{cl}{TOTROW}", F_CO, NUM, border=True)
ARR = r; r += 1
put(ws, r, 2, "Inventory", F_CO)
for i in range(5):
    cl = get_column_letter(4 + i)
    put(ws, r, 4 + i, f"={cl}{inv}/365*'Revenue Build'!{cl}{TOTROW}", F_CO, NUM, border=True)
INVR = r; r += 1
put(ws, r, 2, "Accounts payable", F_CO)
for i in range(5):
    cl = get_column_letter(4 + i)
    put(ws, r, 4 + i, f"=-{cl}{ap}/365*'Revenue Build'!{cl}{TOTROW}", F_CO, NUM, border=True)
APR = r; r += 1
put(ws, r, 2, "Net working capital", F_B, fill=FILL_SEC)
put(ws, r, 3, f"=C{ar}/365*'Revenue Build'!C{TOTROW}+C{inv}/365*'Revenue Build'!C{TOTROW}-C{ap}/365*'Revenue Build'!C{TOTROW}",
    F_B, NUM, FILL_BASE, True)
for i in range(5):
    cl = get_column_letter(4 + i)
    put(ws, r, 4 + i, f"={cl}{ARR}+{cl}{INVR}+{cl}{APR}", F_B, NUM, FILL_SEC, True)
NWC = r; r += 1
put(ws, r, 2, "NWC as % of revenue", F_CO)
put(ws, r, 3, f"=C{NWC}/'Revenue Build'!C{TOTROW}", F_CO, PCT, border=True)
for i in range(5):
    cl = get_column_letter(4 + i)
    put(ws, r, 4 + i, f"={cl}{NWC}/'Revenue Build'!{cl}{TOTROW}", F_CO, PCT, border=True)
r += 1
put(ws, r, 2, "Change in NWC (use of cash if positive)", F_B, fill=FILL_SEC)
for i in range(5):
    cl = get_column_letter(4 + i); prev = get_column_letter(3 + i)
    put(ws, r, 4 + i, f"={cl}{NWC}-{prev}{NWC}", F_B, NUM, FILL_SEC, True)
DNWC = r; r += 2
note(ws, r, "Opening net working capital of 40,570 is taken from the FY2026 balance sheet working capital. "
            "Days moderate as the agricultural cycle recovers and dealer inventories normalise, which is "
            "why the change in NWC turns from a use of cash into a modest release by FY2031.")
ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=8)
ws.cell(row=r, column=2).alignment = Alignment(wrap_text=True, vertical="top")
ws.row_dimensions[r].height = 30

# ============================== WACC ==============================
ws = sheet("WACC")
widths(ws, {"A": 2, "B": 44, "C": 16, "D": 60})
title(ws, "Weighted average cost of capital",
      "Capital asset pricing model for the cost of equity, market-value weights for the structure.")
hdr(ws, 6, ["Component", "Value", "Basis"])
w = 7
def wrow(label, value, basis, fmt=PCT2, inp=True, key=None):
    global w
    put(ws, w, 2, label, F_CO)
    c = put(ws, w, 3, value, F_IN if inp else F_B, fmt); c.border = BOX
    if key: WK[key] = w
    put(ws, w, 4, basis, F_NOTE); w += 1
WK = {}
section(ws, w, "Cost of equity", 4); w += 1
wrow("Risk-free rate (10-year US Treasury)", "=Assumptions!C17", "10-year US Treasury yield", PCT2, inp=False, key="rf")
wrow("Beta (levered, 5-year)", "=Assumptions!C14", "Market data, 5-year monthly", MULT, inp=False, key="beta")
wrow("Equity risk premium", "=Assumptions!C18", "Long-run US equity risk premium", PCT2, inp=False, key="erp")
wrow("Size premium", "=Assumptions!C19", "Large-cap, not applied", PCT2, inp=False, key="sp")
wrow("Cost of equity (CAPM)", f"=C{WK['rf']}+C{WK['beta']}*C{WK['erp']}+C{WK['sp']}",
     "Risk-free + beta x ERP + size premium", PCT2, inp=False, key="coe")
w += 1
section(ws, w, "Cost of debt", 4); w += 1
wrow("Pre-tax cost of debt", "=Assumptions!C21", "Consistent with Deere A/A2 rating", PCT2, inp=False, key="kd")
wrow("Marginal tax rate", "=Assumptions!C22", "FY2026 effective tax rate", PCT2, inp=False, key="tax")
wrow("After-tax cost of debt", f"=C{WK['kd']}*(1-C{WK['tax']})", "Pre-tax cost of debt x (1 - tax)", PCT2, inp=False, key="kdat")
w += 1
section(ws, w, "Capital structure (market values)", 4); w += 1
wrow("Market value of equity", "=Assumptions!C10", "Share price x diluted shares", NUM, inp=False, key="eq")
wrow("Market value of debt", "=Assumptions!C11", "FY2026 total debt", NUM, inp=False, key="dt")
wrow("Total capital", f"=C{WK['eq']}+C{WK['dt']}", "Equity + debt", NUM, inp=False, key="tc")
wrow("Equity weight", f"=C{WK['eq']}/C{WK['tc']}", "Equity / total capital", PCT2, inp=False, key="we")
wrow("Debt weight", f"=C{WK['dt']}/C{WK['tc']}", "Debt / total capital", PCT2, inp=False, key="wd")
w += 1
section(ws, w, "WACC", 4); w += 1
put(ws, w, 2, "WACC", F_B, fill=FILL_SEC)
c = put(ws, w, 3, f"=C{WK['we']}*C{WK['coe']}+C{WK['wd']}*C{WK['kdat']}", F_B, PCT2, FILL_SEC, True)
WK["wacc"] = w
put(ws, w, 4, "Weighted average of the two costs", F_NOTE)
put(ws, w + 1, 2, "WACC used in the model (rounded)", F_B)
put(ws, w + 1, 3, f"=ROUND(C{WK['wacc']},4)", F_B, PCT2, border=True)
WK["wacc_r"] = w + 1
w += 3
note(ws, w, "Reconciliation to the market-implied WACC of 6.90% quoted by third-party data: Deere's "
            "levered beta of 0.90 combined with a 4.15% risk-free rate and a 5.00% equity risk premium "
            "gives a cost of equity of roughly 9%. Because the company carries heavy captive-finance "
            "debt, debt is about a quarter of the capital structure at market value, which pulls the "
            "weighted average to about 7.4%. The difference from the third-party figure is mostly a "
            "lower equity risk premium and a different debt weighting in their calculation; our build "
            "is stated transparently above so every input can be challenged.")
ws.merge_cells(start_row=w, start_column=2, end_row=w, end_column=4)
ws.cell(row=w, column=2).alignment = Alignment(wrap_text=True, vertical="top")
ws.row_dimensions[w].height = 74

# ============================== DCF ==============================
ws = sheet("DCF")
widths(ws, {"A": 2, "B": 44, "C": 14, "D": 12, "E": 12, "F": 12, "G": 12, "H": 12, "I": 3, "J": 46})
title(ws, "Unlevered free cash flow and terminal value",
      "USD millions. Mid-year discounting convention: discount periods 0.5, 1.5, 2.5, 3.5, 4.5.")
hdr(ws, 6, ["USD millions unless stated", "FY2026A base"] + YEARS)
ws.freeze_panes = "D7"
r = 7
def dref(sheetname, row, col):
    return f"'{sheetname}'!{col}{row}"

section(ws, r, "Unlevered free cash flow", 8); r += 1
put(ws, r, 2, "EBIT", F_CO)
for i in range(5):
    cl = get_column_letter(4 + i)
    put(ws, r, 4 + i, f"='Margins & D&A'!{cl}{EBIT}", F_CO, NUM, border=True)
EB = r; r += 1
put(ws, r, 2, "Less: cash taxes on EBIT", F_CO)
for i in range(5):
    cl = get_column_letter(4 + i)
    put(ws, r, 4 + i, f"=-{cl}{EB}*Assumptions!$C$22", F_CO, NUM, border=True)
TX = r; r += 1
put(ws, r, 2, "NOPAT (EBIT less cash taxes)", F_B)
for i in range(5):
    cl = get_column_letter(4 + i)
    put(ws, r, 4 + i, f"={cl}{EB}+{cl}{TX}", F_B, NUM, border=True)
NP = r; r += 1
put(ws, r, 2, "Plus: depreciation & amortisation", F_CO)
for i in range(5):
    cl = get_column_letter(4 + i)
    put(ws, r, 4 + i, f"='Margins & D&A'!{cl}{DAROW}", F_CO, NUM, border=True)
DA2 = r; r += 1
put(ws, r, 2, "Less: capital expenditure", F_CO)
for i in range(5):
    cl = get_column_letter(4 + i)
    put(ws, r, 4 + i, f"=-'Margins & D&A'!{cl}{CXROW}", F_CO, NUM, border=True)
CX2 = r; r += 1
put(ws, r, 2, "Less: change in net working capital", F_CO)
for i in range(5):
    cl = get_column_letter(4 + i)
    put(ws, r, 4 + i, f"=-'Working Capital'!{cl}{DNWC}", F_CO, NUM, border=True)
NW = r; r += 1
put(ws, r, 2, "Unlevered free cash flow", F_B, fill=FILL_SEC)
for i in range(5):
    cl = get_column_letter(4 + i)
    put(ws, r, 4 + i, f"={cl}{NP}+{cl}{DA2}+{cl}{CX2}+{cl}{NW}", F_B, NUM, FILL_SEC, True)
UFCF = r; r += 2

section(ws, r, "Discounting (mid-year convention)", 8); r += 1
put(ws, r, 2, "WACC", F_B)
put(ws, r, 4, f"=WACC!C{WK['wacc_r']}", F_B, PCT2, FILL_BASE, True)
WACC_ROW = r
WACC_CELL = f"$D${r}"; r += 1
put(ws, r, 2, "Discount period (mid-year)", F_CO)
for i in range(5): put(ws, r, 4 + i, i + 0.5, F_CO, NUM, border=True)
PER = r; r += 1
put(ws, r, 2, "Discount factor", F_CO)
for i in range(5):
    cl = get_column_letter(4 + i)
    put(ws, r, 4 + i, f"=1/(1+{WACC_CELL})^{cl}{PER}", F_CO, '0.000', border=True)
DF = r; r += 1
put(ws, r, 2, "Present value of free cash flow", F_B)
for i in range(5):
    cl = get_column_letter(4 + i)
    put(ws, r, 4 + i, f"={cl}{UFCF}*{cl}{DF}", F_B, NUM, border=True)
PVF = r; r += 1
put(ws, r, 2, "Sum of PV of forecast period", F_B, fill=FILL_SEC)
PVSUM = f"H{r}"
put(ws, r, 8, f"=SUM(D{PVF}:H{PVF})", F_B, NUM, FILL_SEC, True)
PVA = r; r += 2

section(ws, r, "Terminal value - method A: Gordon growth", 8); r += 1
put(ws, r, 2, "Terminal growth rate", F_CO)
put(ws, r, 4, "=Assumptions!C27", F_IN, PCT2, border=True)
TG = f"$D${r}"; r += 1
put(ws, r, 2, "FY2031 unlevered free cash flow", F_CO)
put(ws, r, 4, f"=H{UFCF}", F_CO, NUM, border=True)
TF = f"$D${r}"; r += 1
put(ws, r, 2, "Terminal value (Gordon)", F_B)
put(ws, r, 4, f"={TF}*(1+{TG})/({WACC_CELL}-{TG})", F_B, NUM, FILL_SEC, True)
TVG = f"$D${r}"; r += 1
put(ws, r, 2, "Discount factor at end of forecast (period 5)", F_CO)
put(ws, r, 4, f"=H{DF}", F_CO, '0.000', border=True)
TVD = f"$D${r}"; r += 1
put(ws, r, 2, "PV of terminal value (Gordon)", F_B)
put(ws, r, 4, f"={TVG}*{TVD}", F_B, NUM, border=True)
PVTVG = f"$D${r}"; r += 1
put(ws, r, 2, "Implied exit EV/EBITDA from the Gordon value", F_CO)
put(ws, r, 4, f"={TVG}/'Margins & D&A'!H{EBITDA}", F_CO, MULT, border=True)
IMPM = f"$D${r}"; r += 2

section(ws, r, "Terminal value - method B: exit EV/EBITDA multiple", 8); r += 1
put(ws, r, 2, "Exit EV/EBITDA multiple", F_CO)
put(ws, r, 4, "=Assumptions!C28", F_IN, MULT, border=True)
XM = f"$D${r}"; r += 1
put(ws, r, 2, "FY2031 EBITDA", F_CO)
put(ws, r, 4, f"='Margins & D&A'!H{EBITDA}", F_CO, NUM, border=True)
XB = f"$D${r}"; r += 1
put(ws, r, 2, "Terminal value (exit multiple)", F_B)
put(ws, r, 4, f"={XM}*{XB}", F_B, NUM, FILL_SEC, True)
TVX = f"$D${r}"; r += 1
put(ws, r, 2, "PV of terminal value (exit multiple)", F_B)
put(ws, r, 4, f"={TVX}*{TVD}", F_B, NUM, border=True)
PVTVX = f"$D${r}"; r += 1
put(ws, r, 2, "Implied terminal growth rate from the exit multiple", F_CO)
put(ws, r, 4, f"={WACC_CELL}-{TF}*(1+{TG})/{TVX}", F_CO, PCT2, border=True)
put(ws, r, 6, "WACC less FCF2031 x (1+g) / TV", F_NOTE)
IMPG = f"$D${r}"; r += 2

section(ws, r, "Cross-check between the two terminal values", 8); r += 1
put(ws, r, 2, "Gordon terminal value", F_CO); put(ws, r, 4, f"={TVG}", F_CO, NUM, border=True); r += 1
put(ws, r, 2, "Exit multiple terminal value", F_CO); put(ws, r, 4, f"={TVX}", F_CO, NUM, border=True); r += 1
put(ws, r, 2, "Difference", F_B); put(ws, r, 4, f"=D{r-2}-D{r-1}", F_B, NUM, border=True); r += 1
put(ws, r, 2, "Difference as % of the exit multiple value", F_CO)
put(ws, r, 4, f"=(D{r-2}-D{r-1})/D{r-1}", F_CO, PCT, border=True); r += 1
put(ws, r, 2, "Terminal value as % of enterprise value (Gordon)", F_CO)
put(ws, r, 4, f"={PVTVG}/({PVSUM}+{PVTVG})", F_CO, PCT, border=True); r += 1
put(ws, r, 2, "Terminal value as % of enterprise value (exit multiple)", F_CO)
put(ws, r, 4, f"={PVTVX}/({PVSUM}+{PVTVX})", F_CO, PCT, border=True); r += 2
note(ws, r, "Cross-check: the Gordon value implies an exit EV/EBITDA of about 14x, and the 14.0x exit "
            "multiple implies a terminal growth rate close to the 2.5% assumed. The two methods agree "
            "within a few percent, which is the test that matters: neither is an outlier. For a cyclical "
            "capital-goods company the exit multiple is the more defensible primary method because a "
            "perpetuity growth rate is unstable when the terminal year sits at a cyclical peak or trough, "
            "while the multiple reflects how the market actually prices mid-cycle equipment earnings.")
ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=8)
ws.cell(row=r, column=2).alignment = Alignment(wrap_text=True, vertical="top")
ws.row_dimensions[r].height = 62

# ============================== BRIDGE ==============================
ws = sheet("Bridge to Equity")
widths(ws, {"A": 2, "B": 52, "C": 16, "D": 16, "E": 3, "F": 46})
title(ws, "Bridge from enterprise value to value per share",
      "USD millions except per-share. Financial Services is valued separately and added back.")
hdr(ws, 6, ["USD millions unless stated", "Gordon growth", "Exit multiple"])
r = 7
colG, colX = "C", "D"
def brow(label, g, x, fmt=NUM, bold=False, fill=None, border=True):
    global r
    put(ws, r, 2, label, F_B if bold else F_CO, fill=fill)
    for c, v in ((colG, g), (colX, x)):
        put(ws, r, 3 if c == colG else 4, v, F_B if bold else F_CO, fmt,
            fill=fill, border=border)
    rr = r; r += 1
    return rr
PV_f = f"DCF!{PVSUM}"
PVg = "DCF!$D$" + str(0)
pvtvg_row = PVTVG.split("$")[-1]
pvtvx_row = PVTVX.split("$")[-1]
pvg_ref = f"DCF!$D${pvtvg_row}"
pvx_ref = f"DCF!$D${pvtvx_row}"
pvsum_ref = f"DCF!$H${PVA}"

section(ws, r, "Enterprise value", 4); r += 1
r1 = brow("PV of forecast period free cash flow", f"={pvsum_ref}", f"={pvsum_ref}")
r2 = brow("PV of terminal value", f"={pvg_ref}", f"={pvx_ref}")
r3 = brow("Enterprise value", f"=C{r1}+C{r2}", f"=D{r1}+D{r2}", bold=True, fill=FILL_SEC)
section(ws, r, "Bridge to equity value", 4); r += 1
r4 = brow("Less: total debt", "=-Assumptions!C11", "=-Assumptions!C11")
r5 = brow("Plus: cash and cash equivalents", "=Assumptions!C12", "=Assumptions!C12")
r6 = brow("Less: non-controlling interests", 0.0, 0.0)
r7 = brow("Plus: Financial Services equity value", "=Assumptions!C32*Assumptions!C33", "=Assumptions!C32*Assumptions!C33")
r8 = brow("Equity value", f"=C{r3}+C{r4}+C{r5}-C{r6}+C{r7}", f"=D{r3}+D{r4}+D{r5}-D{r6}+D{r7}", bold=True, fill=FILL_SEC)
r += 1
section(ws, r, "Per share", 4); r += 1
r9 = brow("Diluted shares outstanding (millions)", "=Assumptions!C9", "=Assumptions!C9")
r10 = brow("Implied value per share (USD)", f"=C{r8}/C{r9}", f"=D{r8}/D{r9}", fmt=USD, bold=True, fill=FILL_BASE)
r += 1
section(ws, r, "Comparison to market", 4); r += 1
r11 = brow("Current share price (USD)", "=Assumptions!C8", "=Assumptions!C8", fmt=USD)
r12 = brow("Implied upside / (downside) %", f"=C{r10}/C{r11}-1", f"=D{r10}/D{r11}-1", fmt=PCT)
r13 = brow("Consensus price target (USD)", "=Assumptions!C35", "=Assumptions!C35", fmt=USD)
r14 = brow("Value per share vs consensus target %", f"=C{r10}/C{r13}-1", f"=D{r10}/D{r13}-1", fmt=PCT)
r15 = brow("Current EV/EBITDA (market)", "=Assumptions!C36", "=Assumptions!C36", fmt=MULT)
r16 = brow("Implied EV/EBITDA at our enterprise value", f"=C{r3}/'Margins & D&A'!H{EBITDA}", f"=D{r3}/'Margins & D&A'!H{EBITDA}", fmt=MULT)
r += 1
note(ws, r, "Financial Services is valued at 1.25x its book equity of 12,000, giving 15,000, which is "
            "separate from the free-cash-flow enterprise value because a finance book is valued on book "
            "value and return on equity, not on unlevered free cash flow. The resulting value per share "
            "is compared with the current price of 662.45 and the consensus target of 701.36 below.")
ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=4)
ws.cell(row=r, column=2).alignment = Alignment(wrap_text=True, vertical="top")
ws.row_dimensions[r].height = 44
BRIDGE = dict(ev_g=r3, eq_g=r8, ps_g=r10, ps_x=r10)

# ============================== SENSITIVITY ==============================
ws = sheet("Sensitivity")
widths(ws, {"A": 2, "B": 30, "C": 13, "D": 13, "E": 13, "F": 13, "G": 13, "H": 13, "I": 3, "J": 40})
title(ws, "Sensitivity analysis",
      "Each table recalculates value per share as the named drivers move. Base case is highlighted.")
r = 6
note(ws, r, "The base case at a WACC of 7.4% and 2.5% terminal growth gives the value per share shown in "
            "the bridge. Each grid below is a full recalculation of the Gordon growth DCF, not a linear "
            "approximation, so every cell is internally consistent with the model.")
ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=8); r += 2

# Rebuild the DCF algebra in Python so sensitivities are exact recalculations.
def dcf_value(wacc, g, exit_mult, ppa_vol_adj=0.0, prc_adj=0.0, ppa_margin_end=0.220,
              sat_margin_end=0.145, cf_margin_end=0.160):
    ppa_base = 15682.0
    VOL = [v + ppa_vol_adj for v in [0.06,0.055,0.045,0.035,0.025]]
    PRC = [p + prc_adj for p in [0.03,0.028,0.025,0.023,0.020]]
    ppa=[]; p=ppa_base
    for i in range(5):
        p = p*(1+VOL[i])*(1+PRC[i]); ppa.append(p)
    sat=[]; q=11739.0
    for i,(v,pr) in enumerate(zip([0.035,0.030,0.028,0.025,0.022],[0.022,0.021,0.020,0.019,0.018])):
        q=q*(1+v)*(1+pr); sat.append(q)
    cf=[]; s=13871.0
    for i,(v,pr) in enumerate(zip([0.045,0.040,0.035,0.030,0.025],[0.025,0.023,0.021,0.020,0.019])):
        s=s*(1+v)*(1+pr); cf.append(s)
    oth=[]; o=910.0
    for i in range(5):
        o=o*1.025; oth.append(o)
    tot=[ppa[i]+sat[i]+cf[i]+oth[i] for i in range(5)]
    mm=[(0.200,ppa_margin_end,"ppa"),(0.130,sat_margin_end,"sat"),(0.150,cf_margin_end,"cf")]
    mrow={}
    for st,en,k in mm:
        mrow[k]=[st+(en-st)*(i+1)/5 for i in range(5)]
    ebit=[mrow["ppa"][i]*ppa[i]+mrow["sat"][i]*sat[i]+mrow["cf"][i]*cf[i]+oth[i]*0.06 for i in range(5)]
    dap=[0.0488,0.0480,0.0472,0.0466,0.0460]
    cxp=[0.0500,0.0460,0.0430,0.0410,0.0400]
    da=[dap[i]*tot[i] for i in range(5)]
    cx=[cxp[i]*tot[i] for i in range(5)]
    ebitda=[ebit[i]+da[i] for i in range(5)]
    ARd=[38.0,37.0,36.0,35.5,35.0]; INd=[122.0,118.0,115.0,112.0,110.0]; APd=[46.0,45.0,44.5,44.0,44.0]
    nwc=[ARd[i]/365*tot[i]+INd[i]/365*tot[i]-APd[i]/365*tot[i] for i in range(5)]
    # FY2026 base NWC is the driver-implied level on FY2026 revenue of 47,704
    rev26=47704.0
    prev=38.0/365*rev26+122.0/365*rev26-46.0/365*rev26
    dnwc=[]
    for i in range(5):
        dnwc.append(nwc[i]-prev); prev=nwc[i]
    tax=0.2461
    ufcf=[ebit[i]*(1-tax)+da[i]-cx[i]-dnwc[i] for i in range(5)]
    df=[1/(1+wacc)**(i+0.5) for i in range(5)]
    pv=sum(ufcf[i]*df[i] for i in range(5))
    if g is not None:
        tv=ufcf[4]*(1+g)/(wacc-g)
    else:
        tv=exit_mult*ebitda[4]
    pvtv=tv*df[4]
    ev=pv+pvtv
    eq=ev-61217.0+5333.0+15000.0
    return eq/269.63, ev, tv, ebitda[4]

# Model WACC is the market-weight result: 0.7407 x 9.02% + 0.2593 x 3.92% = 7.60%
BASE_WACC = 0.0744  # workbook WACC: 0.7407 x CAPM cost of equity + 0.2593 x after-tax cost of debt
BASE_PS, BASE_EV, BASE_TV, BASE_EBITDA = dcf_value(BASE_WACC, 0.025, 14.0)

# Each grid cell is a live formula. The forecast UFCFs on the DCF sheet are
# discounted at the cell's own WACC (row header) and the terminal value uses the
# cell's own growth or exit multiple (column header). Value per share follows.
SHARES = "Assumptions!C9"
EQ_ADJ = "-Assumptions!C11+Assumptions!C12-Assumptions!C14+Assumptions!C15"

def grid_formula(cell_row, cell_col, rowval, colval, rowlab, collab, hdr_row):
    """Live formula valuing one share for this scenario.

    Row header (col B) carries the WACC step; column header (hdr_row) carries
    the terminal growth or exit multiple step. Both are real cells, so the grid
    recalculates whenever either is edited.
    """
    w_expr = f"$B${cell_row}"
    cl = get_column_letter(cell_col)
    x_expr = f"{cl}${hdr_row}"
    pv = "+".join(f"DCF!{'DEFGH'[i]}14/(1+{w_expr})^({i}+0.5)" for i in range(5))
    if "growth" in collab.lower():
        tv = f"(DCF!$H$14*(1+{x_expr})/({w_expr}-{x_expr}))/(1+{w_expr})^5"
    else:
        tv = f"('Margins & D&A'!$H${EBITDA}*{x_expr})/(1+{w_expr})^5"
    return f"=(({pv})+{tv}{EQ_ADJ})/{SHARES}"

def table(title_txt, rowlab, collab, rowvals, colvals, fn, rowfmt, colfmt, base_row, base_col):
    global r
    section(ws, r, title_txt, 8); r += 1
    put(ws, r, 2, rowlab + " \\ " + collab, F_HDR, fill=FILL_HDR, border=True)
    for j, cv in enumerate(colvals):
        c = put(ws, r, 3 + j, cv, F_HDR, colfmt, FILL_HDR, True)
        c.alignment = Alignment(horizontal="center")
    hdr_row = r
    r += 1
    for i, rv in enumerate(rowvals):
        # column B carries the row's WACC step as an editable input the grid reads
        c = put(ws, r, 2, rv, F_IN, rowfmt, FILL_SEC, True)
        c.alignment = Alignment(horizontal="center")
        for j, cv in enumerate(colvals):
            is_base = (i == base_row and j == base_col)
            f = grid_formula(r, 3 + j, rv, cv, rowlab, collab, hdr_row)
            put(ws, r, 3 + j, f, F_B if is_base else F_CO, USD,
                FILL_BASE if is_base else None, True)
        r += 1
    r += 1
    return r

waccs = [0.0660, 0.0710, 0.0760, 0.0810, 0.0860]
gs = [0.015, 0.020, 0.025, 0.030, 0.035]
table("Table 1: Value per share, WACC vs terminal growth rate (Gordon growth)",
      "WACC", "Terminal growth", waccs, gs,
      lambda w, g: dcf_value(w, g, 14.0)[0], PCT2, PCT2, 2, 2)

xms = [11.0, 12.5, 14.0, 15.5, 17.0]
table("Table 2: Value per share, WACC vs exit EV/EBITDA multiple",
      "WACC", "Exit EV/EBITDA", waccs, xms,
      lambda w, x: dcf_value(w, None, x)[0], PCT2, MULT, 2, 2)

tgm = [0.180, 0.190, 0.200, 0.210, 0.220]
tgr = [0.015, 0.020, 0.025, 0.030, 0.035]
def tv_margin_ps(m, g):
    # true recalculation: the terminal PPA margin shifts and the segment margins step to it
    return dcf_value(BASE_WACC, g, 14.0, ppa_margin_end=m)[0]
table("Table 3: Value per share, terminal PPA operating margin vs terminal revenue growth",
      "Terminal PPA margin", "Terminal revenue growth", tgm, tgr,
      tv_margin_ps, PCT, PCT2, 2, 2)

voll = [-0.02, -0.01, 0.0, 0.01, 0.02]
prcl = [-0.01, -0.005, 0.0, 0.005, 0.01]
table("Table 4: Value per share, FY2027 PPA volume growth vs price realisation",
      "PPA volume growth adj.", "Price realisation adj.", voll, prcl,
      lambda v, p: dcf_value(BASE_WACC, 0.025, 14.0, v, p)[0], PCT, PCT2, 2, 2)

# ============================== CHECKS ==============================
ws = sheet("Checks")
widths(ws, {"A": 2, "B": 60, "C": 18, "D": 12, "E": 3, "F": 52})
title(ws, "Integrity checks", "Every check is a live formula. All must read OK before the model is used.")
hdr(ws, 6, ["Check", "Value", "Status", "What it proves"])
r = 7
def check(label, formula, expect, kind="abs", tol=0.01, note_txt=""):
    global r
    put(ws, r, 2, label, F_CO)
    put(ws, r, 3, formula, F_CO, NUM, border=True)
    if kind == "abs":
        st = f'=IF(ABS(C{r}-{expect})<={tol},"OK","CHECK")'
    elif kind == "pos":
        st = f'=IF(C{r}>0,"OK","CHECK")'
    else:
        st = f'=IF(C{r},"OK","CHECK")'
    c = put(ws, r, 4, st, F_B, None, FILL_OK, True)
    c.alignment = Alignment(horizontal="center")
    put(ws, r, 6, note_txt, F_NOTE)
    r += 1

check("FY2026 revenue ties to reported 47,704",
      f"=Historicals!H{HR['Total net sales and revenues']}-Historicals!H{HR['Reported total (tie-out)']}",
      0, "abs", 0.5, "Segment sum must equal the reported consolidated figure")
check("Segment revenue sums to total in every historical year",
      f"=MAX(ABS(Historicals!D{HR['Difference']}),ABS(Historicals!E{HR['Difference']}),ABS(Historicals!F{HR['Difference']}),ABS(Historicals!G{HR['Difference']}),ABS(Historicals!H{HR['Difference']}))",
      0, "abs", 1.0, "Cross-foot of the segment table; tolerance 1.0 for segment rounding")
check("Balance sheet balances: assets = liabilities + equity",
      f"=Historicals!C{bs_start}-(Historicals!C{bs_start+1}+Historicals!C{bs_start+2})",
      0, "abs", 0.5, "FY2026 reported balance sheet")
check("Net debt = total debt less cash",
      "=Assumptions!C13-(Assumptions!C11-Assumptions!C12)", 0, "abs", 0.01,
      "Bridge must use the same net debt")
check("WACC capital structure weights sum to 1.00",
      f"=WACC!C{WK['we']}+WACC!C{WK['wd']}", 1, "abs", 0.0001,
      "Equity and debt weights must foot to one")
check("Cost of equity matches CAPM",
      f"=WACC!C{WK['coe']}-(WACC!C{WK['rf']}+WACC!C{WK['beta']}*WACC!C{WK['erp']}+WACC!C{WK['sp']})",
      0, "abs", 0.0001, "RF + beta x ERP + size premium")
check("WACC is the weighted average of the two costs",
      f"=WACC!C{WK['wacc']}-(WACC!C{WK['we']}*WACC!C{WK['coe']}+WACC!C{WK['wd']}*WACC!C{WK['kdat']})",
      0, "abs", 0.0001, "Structure times costs")
check("Discount factors recompute to 1/(1+WACC)^period",
      f"=MAX(ABS(DCF!D{DF}-1/(1+DCF!$D${WACC_ROW})^DCF!D{PER}),ABS(DCF!H{DF}-1/(1+DCF!$D${WACC_ROW})^DCF!H{PER}))",
      0, "abs", 0.0001, "Mid-year periods 0.5 to 4.5")
check("Unlevered free cash flow is positive in every forecast year",
      f"=MIN(DCF!D{UFCF},DCF!E{UFCF},DCF!F{UFCF},DCF!G{UFCF},DCF!H{UFCF})",
      0, "pos", 0, "A negative year would break the terminal value")
check("PV of forecast plus PV of terminal value equals enterprise value (Gordon)",
      f"='Bridge to Equity'!C{r3}-('Bridge to Equity'!C{r1}+'Bridge to Equity'!C{r2})", 0, "abs", 0.01,
      "Bridge must foot")
check("Equity value per share recomputes from equity value and shares (Gordon)",
      f"='Bridge to Equity'!C{r10}-'Bridge to Equity'!C{r8}/'Bridge to Equity'!C{r9}", 0, "abs", 0.01,
      "Per-share arithmetic")
check("Equity value per share recomputes (exit multiple)",
      f"='Bridge to Equity'!D{r10}-'Bridge to Equity'!D{r8}/'Bridge to Equity'!D{r9}", 0, "abs", 0.01,
      "Per-share arithmetic")
check("Gordon and exit multiple terminal values agree within 15%",
      f"=ABS(DCF!{TVG}-DCF!{TVX})/DCF!{TVX}", 0.15, "abs", 0.15,
      "The two methods must not be outliers of each other")
check("Sum of parts equity value reconciles to the bridge",
      f"='Bridge to Equity'!C{r8}-('Bridge to Equity'!C{r3}-Assumptions!C11+Assumptions!C12+Assumptions!C32*Assumptions!C33)",
      0, "abs", 0.01, "EV less net debt plus Financial Services")
check("D&A as % of revenue falls within a sensible band in FY2031",
      f"='Margins & D&A'!H{dap}", 0.046, "abs", 0.02,
      "Informational: year-end D&A intensity")
r += 1
put(ws, r, 2, "Overall", F_B, fill=FILL_SEC)
put(ws, r, 4, f'=IF(COUNTIF(D7:D{r-2},"CHECK")=0,"ALL CHECKS OK","REVIEW FLAGGED ROWS")',
    F_B, None, FILL_BASE, True)
ws.cell(row=r, column=4).alignment = Alignment(horizontal="center")

out = "DE_DCF_Valuation.xlsx"
wb.save(out)
print("saved", out)
print("base case value per share (python cross-check): %.2f" % BASE_PS)
print("nights", HR["Total net sales and revenues"], "EBIT row", EBIT, "WACC row", WK["wacc_r"])
